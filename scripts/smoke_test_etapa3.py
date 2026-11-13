"""Smoke test en RAM viva (sin EEPROM) para Etapa 3 sobre Drop CTRL v2 real."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import threading
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.bridge_server import BridgeState, CtrlBridgeServer  # noqa: E402
from src.xap_hid import RGB_MATRIX_MAX_VAL  # noqa: E402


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
    parser = argparse.ArgumentParser(description="Prueba viva Etapa 3 (solo RAM, 0 EEPROM) en Drop CTRL v2.")
    parser.add_argument("--hold", type=float, default=0.3, help="Segundos totales para observar LEDs en RAM.")
    parser.add_argument("--budget", type=int, default=75, help="Presupuesto USB maximo en porcentaje (10..100).")
    args = parser.parse_args()

    state = BridgeState()
    server = CtrlBridgeServer(state, host="127.0.0.1", port=0, auth_token="", poll_interval_s=0.0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    port = server.server_port
    applied_overlay = False

    try:
        status = http_get_json(port, "/api/status?refresh=1")
        if not status.get("connected"):
            print(f"[SKIP/FAIL] Teclado no conectado: {status.get('error')}")
            return 1
        print(
            f"[OK] Teclado conectado: {status['status_badge']} "
            f"(QMK {status['qmk']['version']}, caps={status['keyboard']['capabilities']})"
        )

        for route in ("/lighting.html", "/brightness.html"):
            html = http_get_text(port, route)
            assert "<style" not in html.lower() and "style=" not in html.lower(), f"Estilo inline detectado en {route}"
        print("[OK] Vistas /lighting.html y /brightness.html servidas sin estilos inline.")

        comp_init = http_get_json(port, "/api/compositor")
        assert len(comp_init["pixels"]) == 119
        presets = http_get_json(port, "/api/presets")
        assert len(presets["builtin"]) >= 4

        # 1. Prueba comparativa A/B (F1..F4 = 191 HSV vs F5..F8 = 255 Boost)
        applied_overlay = True
        ab_res = http_post_json(port, "/api/presets/load", {"id": "compare_191_vs_255", "layer": 0})
        rep_boost = ab_res["power_report"]
        assert rep_boost["brightness_mode"] == "BOOST"
        assert rep_boost["max_channel_pwm"] == 255, f"Esperado 255 PWM, obtenido {rep_boost['max_channel_pwm']}"
        assert rep_boost["boosted_led_count"] >= 5
        print(
            f"[OK] Preset compare_191_vs_255 en RAM: tx={ab_res['tx_packets']}, "
            f"max_pwm={rep_boost['max_channel_pwm']}, boosted={rep_boost['boosted_led_count']}, "
            f"power={rep_boost['final_power_pct']}%"
        )
        time.sleep(max(0.05, args.hold / 2.0))

        # 2. Alterna a ESTANDAR: debe limitar PWM a 191 sin tocar EEPROM
        std_res = http_post_json(
            port,
            "/api/brightness",
            {
                "brightness_mode": "ESTANDAR",
                "max_power_budget_pct": args.budget,
                "master_gain": 1.0,
                "apply_now": True,
            },
        )
        rep_std = std_res["power_report"]
        assert rep_std["brightness_mode"] == "ESTANDAR"
        assert rep_std["max_channel_pwm"] <= RGB_MATRIX_MAX_VAL
        assert rep_std["boosted_led_count"] == 0
        print(
            f"[OK] Modo ESTANDAR en RAM: tx={std_res['tx_packets']}, "
            f"max_pwm={rep_std['max_channel_pwm']} (<=191), boosted={rep_std['boosted_led_count']}"
        )

        # 3. Regresa a BOOST bajo presupuesto USB configurado
        boost_res = http_post_json(
            port,
            "/api/brightness",
            {
                "brightness_mode": "BOOST",
                "max_power_budget_pct": args.budget,
                "master_gain": 1.0,
                "apply_now": True,
            },
        )
        assert boost_res["power_report"]["max_channel_pwm"] == 255
        print(f"[OK] Retorno BOOST 255 PWM completado: est={boost_res['power_report']['estimated_ma']} mA")
        time.sleep(max(0.05, args.hold / 2.0))

        # 4. Verifica candado EEPROM: confirm=false debe devolver HTTP 400 (0 escrituras en flash)
        req_reject = Request(
            f"http://127.0.0.1:{port}/api/overlay/commit",
            data=json.dumps({"confirm": False}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            urlopen(req_reject, timeout=5.0)
            raise AssertionError("POST /api/overlay/commit con confirm=false no fue bloqueado")
        except HTTPError as err:
            assert err.code == 400, f"Se esperaba HTTP 400 y se obtuvo {err.code}"
            err.close()
        print("[OK] Candado EEPROM verificado (confirm=false rechazado con HTTP 400; 0 escrituras EEPROM).")
        return 0
    finally:
        if applied_overlay:
            try:
                stopped = http_post_json(port, "/api/overlay/stop", {"layer": 0})
                print(f"[RESTORE] Snapshot RAM restaurado ({stopped.get('action')}, layer_enable={stopped.get('layer_enable')}).")
            except Exception as exc:  # pragma: no cover - defensa de hardware en vivo
                print(f"[WARN] No se pudo restaurar snapshot via HTTP: {exc}")
        server.shutdown()
        server.server_close()
        thread.join(timeout=2.0)


if __name__ == "__main__":
    raise SystemExit(main())
