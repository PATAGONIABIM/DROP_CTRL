"""Smoke test en vivo (solo RAM, 0 EEPROM) para Etapa 7 sobre Drop CTRL v2."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
from urllib.request import Request, urlopen

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.bridge_server import BridgeState, CtrlBridgeServer  # noqa: E402
from src.xap_hid import (  # noqa: E402
    KEY_LED_INDEX,
    LED_COUNT,
    LED_REGIONS,
    OVERLAY_LAYER_COUNT,
    CtrlV2XapClient,
)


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
    with urlopen(req, timeout=12.0) as res:
        assert res.status == 200, f"POST {path} devolvio {res.status}"
        return json.loads(res.read().decode("utf-8"))


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Smoke test Etapa 7: USB watcher, reconexion RAM, Hub y /api/shutdown."
    )
    parser.add_argument(
        "--hold",
        type=float,
        default=0.35,
        help="Segundos manteniendo la proyeccion compuesta antes de reconectar.",
    )
    args = parser.parse_args()

    with CtrlV2XapClient() as cli:
        snap = cli.snapshot_overlay(layers=tuple(range(OVERLAY_LAYER_COUNT)))

    with tempfile.TemporaryDirectory() as tmp_profiles:
        state = BridgeState(profiles_dir=Path(tmp_profiles))
        server = CtrlBridgeServer(
            state,
            host="127.0.0.1",
            port=0,
            auth_token="",
            poll_interval_s=0.5,
        )
        server.start_background_poller()
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        port = server.server_port
        shut_down_cleanly = False

        try:
            health = http_get_json(port, "/api/health")
            assert health.get("status") == "ok"
            status = http_get_json(port, "/api/status?refresh=1")
            if not status.get("connected"):
                print(f"[FAIL] Teclado Drop CTRL v2 no conectado: {status.get('error')}")
                return 1
            assert "usb" in status, "Falta objeto usb en /api/status"
            print(
                f"[OK] Hardware conectado: {status['status_badge']} (QMK {status['qmk']['version']}) "
                f"| usb.watcher_running={status['usb']['watcher_running']}"
            )

            hub_html = http_get_text(port, "/index.html")
            assert "<style" not in hub_html.lower() and "style=" not in hub_html.lower()
            assert 'id="btnReconnectUsb"' in hub_html
            print("[OK] /index.html servido sin estilos inline y con #btnReconnectUsb.")

            # Proyectar capa base L0 (azul en ESC) + capa whatsapp (400) en RAM
            esc_idx = KEY_LED_INDEX["ESC"]
            caps_idx = LED_REGIONS["indicators"][0]
            base_pixels = [[0, 0, 0, 0] for _ in range(LED_COUNT)]
            base_pixels[esc_idx] = [10, 90, 255, 255]
            http_post_json(
                port,
                "/api/overlay/apply",
                {"layer": 0, "pixels": base_pixels, "brightness_mode": "BOOST"},
            )
            wa_res = http_post_json(
                port,
                "/api/whatsapp/evaluate",
                {"action": "test_visual", "count": 1, "require_device": True},
            )
            assert wa_res["runtime"]["pending"] is True

            if args.hold > 0:
                time.sleep(args.hold)

            # Reconexion manual /api/reconnect debe re-proyectar RAM compuesta (0 EEPROM)
            rec_status = http_post_json(port, "/api/reconnect", {"require_device": True})
            usb_info = rec_status["usb"]
            assert usb_info["reconnect_count"] >= 1
            assert usb_info["last_reconnect_tx_packets"] >= 0
            assert rec_status["keyboard"]["rgb_overlay_enabled"] is True

            overlay_now = http_get_json(port, "/api/overlay?refresh=1")
            assert overlay_now["pixels"][caps_idx][:3] == [37, 211, 102], overlay_now["pixels"][caps_idx]
            assert overlay_now["pixels"][esc_idx][:3] == [10, 90, 255], overlay_now["pixels"][esc_idx]
            print(
                f"[OK] /api/reconnect #{usb_info['reconnect_count']} preservo composicion RAM "
                f"(tx={usb_info['last_reconnect_tx_packets']}, ESC azul, CAPS WhatsApp #25D366)."
            )

            # Verificar scripts/install_autostart.ps1 -Action Status -Json (solo lectura)
            ps_res = subprocess.run(
                [
                    "powershell",
                    "-NoProfile",
                    "-ExecutionPolicy",
                    "Bypass",
                    "-File",
                    str(PROJECT_ROOT / "scripts" / "install_autostart.ps1"),
                    "-Action",
                    "Status",
                    "-Json",
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            ps_json = json.loads(ps_res.stdout)
            assert "installed" in ps_json
            print(
                f"[OK] install_autostart.ps1 Status valido: installed={ps_json['installed']} "
                f"| method={ps_json['method']}"
            )

            # Verificar apagado limpio via /api/shutdown
            shut_res = http_post_json(port, "/api/shutdown", {})
            assert shut_res.get("shutting_down") is True
            thread.join(timeout=4.0)
            assert not thread.is_alive(), "El servidor efimero no finalizo tras /api/shutdown"
            shut_down_cleanly = True
            print("[OK] POST /api/shutdown detuvo el servidor efimero limpiamente.")
            return 0
        finally:
            if not shut_down_cleanly:
                server.request_shutdown()
            server.server_close()
            if thread.is_alive():
                thread.join(timeout=2.0)
            with CtrlV2XapClient() as cli:
                cli.restore_overlay(snap)
            print("[RESTORE] Snapshot RAM L0..L7 restaurado exactamente (0 escrituras EEPROM).")


if __name__ == "__main__":
    raise SystemExit(main())

