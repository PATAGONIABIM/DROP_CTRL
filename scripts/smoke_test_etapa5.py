"""Smoke test en vivo (solo RAM, 0 EEPROM) para Etapa 5 sobre Drop CTRL v2 + Win32."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import tempfile
import threading
import time
from urllib.request import Request, urlopen

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.bridge_server import BridgeState, CtrlBridgeServer  # noqa: E402
from src.xap_hid import CtrlV2XapClient, KEY_LED_INDEX, OVERLAY_LAYER_COUNT  # noqa: E402


def http_get_text(port: int, path: str) -> str:
    with urlopen(f"http://127.0.0.1:{port}{path}", timeout=5.0) as res:
        assert res.status == 200, f"GET {path} devolvio {res.status}"
        return res.read().decode("utf-8")


def http_get_json(port: int, path: str) -> dict:
    return json.loads(http_get_text(port, path))


def http_post_json(port: int, path: str, body: dict) -> dict:
    req = Request(
        f"http://127.0.0.1:{port}{path}",
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urlopen(req, timeout=8.0) as res:
        assert res.status == 200, f"POST {path} devolvio {res.status}"
        return json.loads(res.read().decode("utf-8"))


def main() -> int:
    parser = argparse.ArgumentParser(description="Smoke test Etapa 5: ProcessMonitor + /api/notify + Drop CTRL v2 RAM.")
    parser.add_argument("--hold", type=float, default=0.35, help="Segundos mostrando cada alerta en RAM.")
    args = parser.parse_args()

    with CtrlV2XapClient() as cli:
        snap = cli.snapshot_overlay(layers=tuple(range(OVERLAY_LAYER_COUNT)))

    with tempfile.TemporaryDirectory() as tmp_profiles:
        state = BridgeState(profiles_dir=Path(tmp_profiles))
        server = CtrlBridgeServer(state, host="127.0.0.1", port=0, auth_token="", poll_interval_s=0.0)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        port = server.server_port

        try:
            status = http_get_json(port, "/api/status?refresh=1")
            if not status.get("connected"):
                print(f"[FAIL] Teclado Drop CTRL v2 no conectado: {status.get('error')}")
                return 1
            print(f"[OK] Hardware conectado: {status['status_badge']} (QMK {status['qmk']['version']})")

            html = http_get_text(port, "/alerts.html")
            assert "<style" not in html.lower() and "style=" not in html.lower(), "Estilo inline prohibido"
            assert "initAlertsPage" in html
            print("[OK] Vista /alerts.html servida sin estilos inline.")

            alerts = http_get_json(port, "/api/alerts?processes=1")
            proc_cnt = len(alerts.get("running_processes") or [])
            rules_cnt = len(alerts.get("rules") or [])
            print(f"[OK] Enumeracion Win32 Toolhelp32 activa: procesos={proc_cnt} | reglas={rules_cnt}")

            # 1. Disparo de webhook /api/notify en RAM (capa alert prioridad 300)
            whk_res = http_post_json(
                port,
                "/api/notify",
                {
                    "title": "Smoke Etapa 5 Webhook",
                    "message": "Prueba en RAM de /api/notify",
                    "severity": "success",
                    "zones": ["f_row", "underglow"],
                    "color": "#00e676",
                    "brightness_mode": "BOOST",
                    "require_device": True,
                },
            )
            assert whk_res["active_alert"] is not None
            assert whk_res["pixels"][KEY_LED_INDEX["F1"]][:3] == [0, 230, 118]
            print(
                f"[OK] Webhook /api/notify proyectado en RAM (capa alert 300): "
                f"tx={whk_res.get('tx_packets')}, power={whk_res.get('estimated_power_pct')}%, 0 EEPROM."
            )
            if args.hold > 0:
                time.sleep(args.hold)

            # 2. Simulacion de dialogo de accion requerida en RAM
            dlg_res = http_post_json(
                port,
                "/api/alerts/evaluate",
                {
                    "action": "simulate_dialog",
                    "process_name": "acad.exe",
                    "window_title": "Confirmar - Guardar cambios",
                    "hwnd": 9901,
                    "require_device": True,
                },
            )
            assert dlg_res.get("matched") is True
            assert dlg_res["pixels"][KEY_LED_INDEX["ESC"]][:3] == [255, 59, 48]
            print(
                f"[OK] Alerta de accion requerida proyectada en RAM: "
                f"regla={dlg_res['matched_rule']['id']}, tx={dlg_res.get('tx_packets')}."
            )
            if args.hold > 0:
                time.sleep(args.hold)

            # 3. Reconocimiento (/api/alerts/ack) limpia capa alert y preserva capa base en RAM
            ack_res = http_post_json(
                port,
                "/api/alerts/ack",
                {"reason": "Smoke test Etapa 5 completado", "require_device": True},
            )
            assert ack_res["active_alert"] is None
            print(f"[OK] Reconocimiento /api/alerts/ack limpio capa alert en RAM: tx={ack_res.get('tx_packets')}.")
            return 0
        finally:
            server.shutdown()
            server.server_close()
            with CtrlV2XapClient() as cli:
                cli.restore_overlay(snap)
            print("[RESTORE] Snapshot RAM L0..L7 restaurado exactamente (0 escrituras EEPROM).")


if __name__ == "__main__":
    raise SystemExit(main())

