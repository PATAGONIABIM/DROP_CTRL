"""Smoke test en vivo (solo RAM, 0 EEPROM) para Etapa 4 sobre Drop CTRL v2 + Win32."""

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
from src.xap_hid import KEY_LED_INDEX  # noqa: E402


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
    parser = argparse.ArgumentParser(description="Smoke test Etapa 4: Win32 WindowMonitor + Drop CTRL v2 RAM.")
    parser.add_argument("--hold", type=float, default=0.35, help="Segundos mostrando perfil simulado en RAM.")
    args = parser.parse_args()

    with tempfile.TemporaryDirectory() as tmp_profiles:
        state = BridgeState(profiles_dir=Path(tmp_profiles))
        server = CtrlBridgeServer(state, host="127.0.0.1", port=0, auth_token="", poll_interval_s=0.0)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        port = server.server_port
        applied_ram = False

        try:
            status = http_get_json(port, "/api/status?refresh=1")
            if not status.get("connected"):
                print(f"[FAIL] Teclado Drop CTRL v2 no conectado: {status.get('error')}")
                return 1
            print(f"[OK] Hardware conectado: {status['status_badge']} (QMK {status['qmk']['version']})")

            html = http_get_text(port, "/profiles.html")
            assert "<style" not in html.lower() and "style=" not in html.lower(), "Estilo inline prohibido"
            assert "initProfilesPage" in html
            print("[OK] Vista /profiles.html servida sin estilos inline.")

            prof = http_get_json(port, "/api/profiles?windows=1")
            cur_win = prof.get("current_window") or {}
            open_cnt = len(prof.get("open_windows") or [])
            print(
                f"[OK] Win32 foreground detectado: proc={cur_win.get('process_name') or '<entorno aislado>'} | "
                f"ventanas visibles={open_cnt}"
            )

            init_overlay = http_get_json(port, "/api/overlay?layer=0")
            initial_w = init_overlay["pixels"][KEY_LED_INDEX["W"]]
            test_wasd = [255, 19, 173, 255] if initial_w != [255, 19, 173, 255] else [19, 255, 111, 255]

            # Crea regla de prueba aislada en tmp_profiles y evalua cambio de ventana en RAM real
            http_post_json(
                port,
                "/api/profiles/rule",
                {
                    "id": "smoke_etapa4",
                    "name": "Smoke Etapa 4",
                    "enabled": True,
                    "priority": 500,
                    "process_match": "ctrl_smoke_target.exe",
                    "lighting_mode": "zones",
                    "zone_colors": {
                        "wasd": test_wasd,
                        "underglow": [255, 165, 0, 255],
                    },
                    "brightness_mode": "BOOST",
                },
            )
            http_post_json(port, "/api/profiles/config", {"auto_enabled": True})

            applied_ram = True
            matched = http_post_json(
                port,
                "/api/profiles/evaluate",
                {
                    "process_name": "ctrl_smoke_target.exe",
                    "window_title": "CTRL-Studio Etapa 4 Smoke",
                    "require_device": True,
                },
            )
            assert matched["active_rule_id"] == "smoke_etapa4"
            assert matched["tx_packets"] > 0
            assert matched["pixels"][KEY_LED_INDEX["W"]] == test_wasd
            print(
                f"[OK] Perfil activado en RAM para ventana simulada: tx={matched['tx_packets']}, "
                f"power={matched['power_report']['final_power_pct']}%, 0 EEPROM."
            )
            time.sleep(max(0.05, args.hold / 2.0))

            cleared = http_post_json(
                port,
                "/api/profiles/evaluate",
                {
                    "process_name": "explorer.exe",
                    "window_title": "Escritorio",
                    "require_device": True,
                },
            )
            assert cleared["active_rule_id"] is None
            assert cleared["pixels"][KEY_LED_INDEX["W"]] == initial_w
            print(
                f"[OK] Cambio a ventana sin regla limpio capa app_profile y preservo capa base en RAM: "
                f"tx={cleared['tx_packets']}, layer_enable={cleared['layer_enable']}."
            )
            time.sleep(max(0.05, args.hold / 2.0))
            return 0
        finally:
            if applied_ram:
                try:
                    stopped = http_post_json(port, "/api/overlay/stop", {"layer": 0})
                    print(
                        f"[RESTORE] Snapshot RAM restaurado ({stopped.get('action')}, "
                        f"layer_enable={stopped.get('layer_enable')})."
                    )
                except Exception as exc:  # pragma: no cover
                    print(f"[WARN] No se pudo restaurar snapshot via HTTP: {exc}")
            server.shutdown()
            server.server_close()
            thread.join(timeout=2.0)


if __name__ == "__main__":
    raise SystemExit(main())
