"""Smoke test integrado en vivo para Etapa 2 (Bridge HTTP/SSE + Drop CTRL v2 en RAM)."""

from __future__ import annotations

import argparse
import http.client
import json
from pathlib import Path
import sys
import threading
import time
from urllib.request import Request, urlopen

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.bridge_server import BridgeState, CtrlBridgeServer  # noqa: E402
from src.xap_hid import LED_COUNT  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Smoke test live Etapa 2 (Bridge + SSE + Hardware RAM)")
    parser.add_argument("--hold", type=float, default=0.5, help="Segundos mostrando el patron RAM")
    args = parser.parse_args()

    state = BridgeState()
    server = CtrlBridgeServer(state, host="127.0.0.1", port=0, auth_token="", poll_interval_s=0.0)
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    port = server.server_port
    print(f"[BRIDGE] Escuchando temporalmente en http://127.0.0.1:{port}/")

    sse_conn = None
    applied = False
    try:
        with urlopen(f"http://127.0.0.1:{port}/", timeout=3.0) as res:
            assert res.status == 200
            html = res.read().decode("utf-8")
            assert "CTRL-Studio" in html

        with urlopen(f"http://127.0.0.1:{port}/api/status?refresh=1", timeout=5.0) as res:
            status = json.loads(res.read().decode("utf-8"))
        if not status["connected"]:
            print(f"[ERROR] Drop CTRL v2 no conectado (estado={status['status_badge']}).")
            return 2
        if not status["keyboard"]["rgb_overlay_supported"]:
            print("[ERROR] El teclado conectado no soporta RGBOverlay.")
            return 3
        print(
            f"[OK] Hardware via HTTP /api/status: QMK {status['qmk']['version']} | "
            f"caps={status['keyboard']['capabilities']} | {status['status_badge']}"
        )

        with urlopen(f"http://127.0.0.1:{port}/api/layout", timeout=3.0) as res:
            layout = json.loads(res.read().decode("utf-8"))
        assert layout["led_count"] == LED_COUNT and len(layout["leds"]) == LED_COUNT

        sse_conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5.0)
        sse_conn.request("GET", "/api/events")
        sse_resp = sse_conn.getresponse()
        assert sse_resp.status == 200
        seen_hello = False
        for _ in range(15):
            line = sse_resp.fp.readline().decode("utf-8", "replace")
            if line.strip() == "event: hello":
                seen_hello = True
                break
        assert seen_hello, "No se recibio event: hello en SSE"
        print("[OK] Canal SSE /api/events abierto y sincronizado (event: hello).")

        req_apply = Request(
            f"http://127.0.0.1:{port}/api/overlay/apply",
            data=json.dumps({"layer": 0, "preset": "diagnostic", "brightness_mode": "BOOST"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(req_apply, timeout=5.0) as res:
            res_apply = json.loads(res.read().decode("utf-8"))
        applied = True
        assert res_apply["pixels"][0] == [255, 255, 255, 255]

        seen_update = False
        for _ in range(30):
            line = sse_resp.fp.readline().decode("utf-8", "replace")
            if line.strip() == "event: overlay_updated":
                seen_update = True
                break
        assert seen_update, "No se recibio event: overlay_updated en SSE"
        print(
            f"[VERIFICADO] /api/overlay/apply + SSE overlay_updated "
            f"(tramas={res_apply['tx_packets']}, est={res_apply['estimated_power_pct']}%)."
        )

        if args.hold > 0:
            time.sleep(args.hold)
    finally:
        if applied:
            req_stop = Request(
                f"http://127.0.0.1:{port}/api/overlay/stop",
                data=json.dumps({"layer": 0}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urlopen(req_stop, timeout=5.0) as res:
                res_stop = json.loads(res.read().decode("utf-8"))
            print(f"[RESTAURADO] /api/overlay/stop -> {res_stop['action']} (sin escrituras EEPROM).")
        if sse_conn is not None:
            sse_conn.close()
        server.shutdown()
        server.server_close()
        t.join(timeout=2.0)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

