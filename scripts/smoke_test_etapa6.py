"""Smoke test en vivo (solo RAM, 0 EEPROM) para Etapa 6 sobre Drop CTRL v2 + WinRT/SQLite RO."""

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
from src.xap_hid import CtrlV2XapClient, LED_REGIONS, OVERLAY_LAYER_COUNT  # noqa: E402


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
        description="Smoke test Etapa 6: WhatsappMonitor WinRT/SQLite RO + Drop CTRL v2 RAM."
    )
    parser.add_argument(
        "--hold",
        type=float,
        default=0.35,
        help="Segundos mostrando indicador WhatsApp simulado en RAM.",
    )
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

            html = http_get_text(port, "/whatsapp.html")
            assert "<style" not in html.lower() and "style=" not in html.lower(), "Estilo inline prohibido"
            assert "initWhatsappPage" in html
            print("[OK] Vista /whatsapp.html servida sin estilos inline.")

            wa_info = http_get_json(port, "/api/whatsapp?handlers=1")
            assert wa_info.get("privacy_mode") == "metadata_only"
            handlers = wa_info.get("handlers") or []
            print(
                f"[OK] Politica={wa_info['privacy_mode']} | handlers *WhatsApp* en wpndatabase.db={len(handlers)}"
            )
            for h in handlers:
                print(f"     - Handler #{h['record_id']}: {h['aumid']} ({h['handler_type']})")

            # 1. Sondeo WinRT vivo (sin leer Payload/Visual)
            winrt_res = http_post_json(port, "/api/whatsapp/evaluate", {"action": "probe_winrt"})
            wsnap = winrt_res["snapshot"]
            assert "access_status" in wsnap
            print(
                f"[OK] Sondeo WinRT vivo: access={wsnap['access_status']} | "
                f"whatsapp_toasts={wsnap['unread_count']} | total_system_toasts={wsnap['total_system_toasts']}"
            )

            # 2. Sondeo SQLite RO vivo sobre wpndatabase.db
            sql_res = http_post_json(port, "/api/whatsapp/evaluate", {"action": "probe_sqlite"})
            ssnap = sql_res["snapshot"]
            assert ssnap.get("ok") is True, f"Fallo SQLite RO: {ssnap.get('error')}"
            print(
                f"[OK] Sondeo SQLite RO vivo: access={ssnap['access_status']} | "
                f"whatsapp_toasts={ssnap['unread_count']} | total_system_toasts={ssnap['total_system_toasts']}"
            )

            # 3. Prueba visual en RAM de la capa whatsapp (prioridad 400)
            sim_res = http_post_json(
                port,
                "/api/whatsapp/evaluate",
                {"action": "test_visual", "count": 1, "require_device": True},
            )
            assert sim_res["runtime"]["pending"] is True
            assert sim_res["layer"]["enabled"] is True
            assert sim_res.get("tx_packets", 0) > 0
            caps_idx = LED_REGIONS["indicators"][0]
            overlay_now = http_get_json(port, "/api/overlay?refresh=1")
            assert overlay_now["pixels"][caps_idx][:3] == [37, 211, 102]
            comp_px = state.compositor.compose()[0][caps_idx]
            assert [comp_px.r, comp_px.g, comp_px.b] == [37, 211, 102]
            print(
                f"[OK] Capa whatsapp (400) proyectada en RAM: tx={sim_res.get('tx_packets')}, "
                f"CAPS=#{caps_idx} #25D366, 0 EEPROM."
            )
            if args.hold > 0:
                time.sleep(args.hold)

            # 4. Auto-clear al enfocar ventana WhatsApp.exe
            http_post_json(
                port,
                "/api/profiles/evaluate",
                {
                    "process_name": "WhatsApp.exe",
                    "window_title": "WhatsApp",
                    "require_device": True,
                },
            )
            after_focus = http_get_json(port, "/api/whatsapp?handlers=0")
            assert after_focus["runtime"]["pending"] is False
            assert after_focus["layer"]["enabled"] is False
            print("[OK] Auto-clear al enfocar WhatsApp.exe limpio capa whatsapp en RAM.")
            return 0
        finally:
            server.shutdown()
            server.server_close()
            with CtrlV2XapClient() as cli:
                cli.restore_overlay(snap)
            print("[RESTORE] Snapshot RAM L0..L7 restaurado exactamente (0 escrituras EEPROM).")


if __name__ == "__main__":
    raise SystemExit(main())
