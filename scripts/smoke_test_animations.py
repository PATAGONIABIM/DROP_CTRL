"""Smoke test en vivo (solo RAM, 0 EEPROM) para el motor de animaciones en Drop CTRL v2."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import sys
import tempfile
import threading
import time
from typing import Any, Callable, Sequence
from urllib.request import Request, urlopen

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.bridge_server import BridgeState, CtrlBridgeServer  # noqa: E402
from src.xap_hid import (  # noqa: E402
    KEY_LED_INDEX,
    LED_REGIONS,
    OVERLAY_LAYER_COUNT,
    CtrlV2XapClient,
    KeyboardRoute,
    RgbMatrixRoute,
    XapDeviceNotFoundError,
    XapDisconnectedError,
    XapHidError,
    XapSubsystem,
)

_EEPROM_SAVE_ROUTES: frozenset[tuple[int, ...]] = frozenset(
    {
        (int(XapSubsystem.KEYBOARD), int(KeyboardRoute.SAVE_RGB_OVERLAY)),
        (int(XapSubsystem.KEYBOARD), int(KeyboardRoute.SAVE_RGB_LAYERS)),
        (int(XapSubsystem.LIGHTING), 0x04, int(RgbMatrixRoute.SAVE)),
    }
)
_SET_MULTI_OVERLAY_ROUTE: tuple[int, int] = (
    int(XapSubsystem.KEYBOARD),
    int(KeyboardRoute.SET_MULTIPLE_RGB_OVERLAY_LEDS),
)
_EXPECTED_PRESETS: tuple[str, ...] = (
    "volume_f1_f12_osd",
    "touch_ripple_all",
    "touch_chassis_burst",
    "chassis_wave_cyan_magenta",
    "keys_breathing_cyan",
)


@dataclass
class _LiveXapAuditStats:
    """Contadores de tramas XAP reales enviadas por HID durante la sonda."""

    eeprom_saves: int = 0
    ram_overlay_tx_packets: int = 0
    xap_queries: int = 0


class _AuditedChannelProxy:
    """Proxy transparente sobre WinXapChannel para contar TX RAM y bloquear EEPROM."""

    def __init__(self, inner: Any, stats: _LiveXapAuditStats) -> None:
        self._inner = inner
        self._stats = stats

    @property
    def is_open(self) -> bool:
        return bool(self._inner.is_open)

    def close(self) -> None:
        self._inner.close()

    def query_route(
        self,
        routes: Sequence[int],
        data: bytes = b"",
        timeout_ms: int = 1000,
    ) -> tuple[int, bytes]:
        route_key = tuple(int(b) for b in routes)
        self._stats.xap_queries += 1
        if route_key in _EEPROM_SAVE_ROUTES:
            self._stats.eeprom_saves += 1
            raise AssertionError(
                f"Escritura EEPROM prohibida detectada en ruta XAP {route_key!r}"
            )
        if route_key == _SET_MULTI_OVERLAY_ROUTE:
            self._stats.ram_overlay_tx_packets += 1
        return self._inner.query_route(routes, data=data, timeout_ms=timeout_ms)

    def query(
        self,
        subsystem: int,
        route: int,
        data: bytes = b"",
        timeout_ms: int = 1000,
    ) -> tuple[int, bytes]:
        return self.query_route((subsystem, route), data=data, timeout_ms=timeout_ms)


class _AuditedCtrlClient(CtrlV2XapClient):
    """CtrlV2XapClient instrumentado con estadisticas `.stats` en hardware real."""

    def __init__(
        self,
        *,
        stats: _LiveXapAuditStats | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(**kwargs)
        self.stats = stats if stats is not None else _LiveXapAuditStats()

    def connect(self) -> _AuditedCtrlClient:
        super().connect()
        if self._transport is not None and not isinstance(
            self._transport, _AuditedChannelProxy
        ):
            self._transport = _AuditedChannelProxy(self._transport, self.stats)
        return self


def http_get_json(port: int, path: str) -> dict[str, Any]:
    with urlopen(f"http://127.0.0.1:{port}{path}", timeout=5.0) as res:
        assert res.status == 200, f"GET {path} devolvio {res.status}"
        return json.loads(res.read().decode("utf-8"))


def http_post_json(port: int, path: str, body: dict[str, Any]) -> dict[str, Any]:
    req = Request(
        f"http://127.0.0.1:{port}{path}",
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urlopen(req, timeout=12.0) as res:
        assert res.status == 200, f"POST {path} devolvio {res.status}"
        return json.loads(res.read().decode("utf-8"))


def wait_until(
    predicate: Callable[[], bool],
    *,
    timeout_s: float = 2.0,
    interval_s: float = 0.03,
    description: str = "condicion",
) -> None:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(interval_s)
    raise AssertionError(f"Timeout ({timeout_s:.2f}s) esperando: {description}")


def run_smoke(hold_s: float = 0.25) -> int:
    audit_stats = _LiveXapAuditStats()
    try:
        with _AuditedCtrlClient(stats=audit_stats) as hw:
            initial = hw.snapshot_overlay(range(OVERLAY_LAYER_COUNT))
            assert hw.stats.eeprom_saves == 0, (
                f"Se esperaban 0 escrituras EEPROM tras snapshot, obtenido {hw.stats.eeprom_saves}"
            )
    except (
        XapDeviceNotFoundError,
        XapDisconnectedError,
        XapHidError,
        OSError,
        TimeoutError,
    ) as exc:
        print(f"[FAIL] Teclado Drop CTRL v2 no conectado o fallo snapshot L0..L7: {exc}")
        return 1

    with tempfile.TemporaryDirectory() as tmp_dir:
        state: BridgeState | None = None
        server: CtrlBridgeServer | None = None
        thread: threading.Thread | None = None
        try:
            state = BridgeState(
                profiles_dir=Path(tmp_dir),
                client_factory=lambda: _AuditedCtrlClient(stats=audit_stats),
            )
            server = CtrlBridgeServer(
                state,
                host="127.0.0.1",
                port=0,
                auth_token="",
                poll_interval_s=0.0,
            )
            port = server.server_port
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()

            health = http_get_json(port, "/api/health")
            assert health.get("status") == "ok", f"/api/health inesperado: {health}"

            status = http_get_json(port, "/api/status?refresh=1")
            if not status.get("connected"):
                print(
                    f"[FAIL] Teclado Drop CTRL v2 no conectado en puente: {status.get('error')}"
                )
                return 1
            assert status["keyboard"]["rgb_overlay_supported"] is True
            assert status["animations"]["engine_running"] is True
            assert audit_stats.eeprom_saves == 0
            print(
                f"[OK] Hardware conectado: {status['status_badge']} "
                f"(QMK {status['qmk']['version']}) | eeprom_saves={audit_stats.eeprom_saves}"
            )

            # Partir de un lienzo base L0 limpio en RAM (el snapshot inicial se restaura en finally)
            cleared = http_post_json(port, "/api/overlay/stop", {"layer": 0, "clear": True})
            assert cleared["action"] == "layer_disabled"
            assert audit_stats.eeprom_saves == 0

            anim_init = http_get_json(port, "/api/animations")
            presets = anim_init.get("presets", {})
            for preset_id in _EXPECTED_PRESETS:
                assert preset_id in presets, f"Falta preset esperado: {preset_id}"
            assert anim_init["engine"]["running"] is True
            assert audit_stats.eeprom_saves == 0
            print(
                f"[OK] GET /api/animations activo (presets={len(presets)}, "
                f"target_fps={anim_init['target_fps']}, audio_available={anim_init['audio']['available']})."
            )

            # 1. Preset volume_f1_f12_osd + simulate_volume (0.25, 0.85, None)
            vol_loaded = http_post_json(
                port,
                "/api/animations",
                {
                    "action": "load_preset",
                    "preset_id": "volume_f1_f12_osd",
                    "replace": True,
                },
            )
            assert any(
                t["id"] == "volume_f1_f12_osd" and t["enabled"]
                for t in vol_loaded["tracks"]
            )

            tx_before_vol = audit_stats.ram_overlay_tx_packets
            sim25 = http_post_json(
                port,
                "/api/animations",
                {"action": "simulate_volume", "level": 0.25, "muted": False},
            )
            assert sim25["audio"]["simulated"] is True
            assert abs(float(sim25["audio"]["level"]) - 0.25) < 0.02

            f1_idx = KEY_LED_INDEX["F1"]
            f3_idx = KEY_LED_INDEX["F3"]
            f4_idx = KEY_LED_INDEX["F4"]
            f10_idx = KEY_LED_INDEX["F10"]
            f12_idx = KEY_LED_INDEX["F12"]

            def _vol25_visible() -> bool:
                if audit_stats.ram_overlay_tx_packets <= tx_before_vol:
                    return False
                px = http_get_json(port, "/api/overlay")["pixels"]
                return px[f1_idx][3] > 0 and px[f3_idx][3] > 0 and px[f4_idx][3] == 0 and px[f12_idx][3] == 0

            wait_until(
                _vol25_visible,
                timeout_s=2.0,
                description="barra volumen F1..F3 al 25% en RAM HW",
            )

            sim85 = http_post_json(
                port,
                "/api/animations",
                {"action": "simulate_volume", "level": 0.85, "muted": False},
            )
            assert abs(float(sim85["audio"]["level"]) - 0.85) < 0.02

            def _vol85_visible() -> bool:
                px = http_get_json(port, "/api/overlay")["pixels"]
                return px[f10_idx][3] > 0 and px[f12_idx][3] == 0

            wait_until(
                _vol85_visible,
                timeout_s=2.0,
                description="barra volumen F1..F11 al 85% en RAM HW",
            )

            sim_live = http_post_json(
                port,
                "/api/animations",
                {"action": "simulate_volume", "level": None, "muted": None},
            )
            assert sim_live["audio"]["simulated"] is False
            assert audit_stats.eeprom_saves == 0
            print(
                f"[OK] volume_f1_f12_osd verificado (0.25 -> F1..F3, 0.85 -> F1..F10+, "
                f"None -> audio real={sim_live['audio']['percent']}%)."
            )

            # 2. Animacion continua chassis_wave_cyan_magenta + keys_breathing_cyan
            wave_res = http_post_json(
                port,
                "/api/animations",
                {
                    "action": "load_preset",
                    "preset_id": "chassis_wave_cyan_magenta",
                    "replace": True,
                },
            )
            tx_before_wave = audit_stats.ram_overlay_tx_packets
            seq_before_wave = int(wave_res["engine"]["frame_seq"])
            if hold_s > 0:
                time.sleep(hold_s)
            wait_until(
                lambda: (
                    audit_stats.ram_overlay_tx_packets >= tx_before_wave + 3
                    and int(http_get_json(port, "/api/animations")["engine"]["frame_seq"])
                    > seq_before_wave + 2
                ),
                timeout_s=2.0,
                description="avance de tramas RAM en chassis_wave_cyan_magenta",
            )
            status_mid = http_get_json(port, "/api/status")
            assert status_mid["connected"] is True
            ov_wave = http_get_json(port, "/api/overlay")
            assert any(
                ov_wave["pixels"][idx][3] > 0 for idx in LED_REGIONS["underglow"]
            ), "No se observaron LEDs de chasis iluminados en chassis_wave_cyan_magenta"
            tx_wave_delta = audit_stats.ram_overlay_tx_packets - tx_before_wave

            http_post_json(
                port,
                "/api/animations",
                {
                    "action": "load_preset",
                    "preset_id": "keys_breathing_cyan",
                    "replace": True,
                },
            )
            tx_before_breath = audit_stats.ram_overlay_tx_packets
            if hold_s > 0:
                time.sleep(hold_s)
            wait_until(
                lambda: audit_stats.ram_overlay_tx_packets >= tx_before_breath + 2,
                timeout_s=2.0,
                description="avance de tramas RAM en keys_breathing_cyan",
            )
            ov_breath = http_get_json(port, "/api/overlay")
            assert any(
                ov_breath["pixels"][idx][3] > 0 for idx in LED_REGIONS["keys"]
            ), "No se observaron teclas iluminadas en keys_breathing_cyan"
            tx_breath_delta = audit_stats.ram_overlay_tx_packets - tx_before_breath
            assert audit_stats.eeprom_saves == 0
            print(
                f"[OK] Animaciones continuas verificadas: chassis_wave tx+={tx_wave_delta}, "
                f"keys_breathing tx+={tx_breath_delta} | eeprom_saves=0."
            )

            # 3. Tacto reactivo touch_ripple_all + touch_chassis_burst + stop_all
            touch_en = http_post_json(
                port,
                "/api/animations",
                {"action": "set_touch_reactive", "enabled": True},
            )
            assert touch_en["touch_reactive_enabled"] is True
            http_post_json(
                port,
                "/api/animations",
                {
                    "action": "load_preset",
                    "preset_id": "touch_ripple_all",
                    "replace": True,
                },
            )
            http_post_json(
                port,
                "/api/animations",
                {
                    "action": "load_preset",
                    "preset_id": "touch_chassis_burst",
                    "replace": False,
                },
            )

            tx_before_touch = audit_stats.ram_overlay_tx_packets
            http_post_json(
                port,
                "/api/animations",
                {"action": "simulate_touch", "led_index": KEY_LED_INDEX["W"], "pressed": True},
            )
            http_post_json(
                port,
                "/api/animations",
                {"action": "simulate_touch", "led_index": KEY_LED_INDEX["SPC"], "pressed": True},
            )
            def _touch_frames_visible() -> bool:
                if audit_stats.ram_overlay_tx_packets <= tx_before_touch:
                    return False
                px = http_get_json(port, "/api/overlay")["pixels"]
                keys_lit = any(px[idx][3] > 0 for idx in LED_REGIONS["keys"])
                chassis_lit = any(px[idx][3] > 0 for idx in LED_REGIONS["underglow"])
                return keys_lit and chassis_lit

            wait_until(
                _touch_frames_visible,
                timeout_s=1.5,
                description="pulso tactil vivo (ripple teclas + burst chasis) en RAM HW",
            )
            tx_touch_delta = audit_stats.ram_overlay_tx_packets - tx_before_touch
            print(
                f"[OK] Tacto reactivo verificado (touch_ripple_all + touch_chassis_burst, "
                f"tx+={tx_touch_delta})."
            )

            stopped = http_post_json(port, "/api/animations", {"action": "stop_all"})
            assert all(not t["enabled"] for t in stopped["tracks"])
            blank = [0, 0, 0, 0]
            wait_until(
                lambda: (
                    not http_get_json(port, "/api/animations")["engine"]["has_work"]
                    and all(
                        px == blank
                        for px in http_get_json(port, "/api/overlay")["pixels"]
                    )
                ),
                timeout_s=2.0,
                description="stop_all limpia L0 RAM",
            )
            assert audit_stats.eeprom_saves == 0
            print(
                f"[OK] stop_all dejo L0 transparente y en reposo | "
                f"TX RAM total={audit_stats.ram_overlay_tx_packets} | eeprom_saves=0."
            )
            return 0
        finally:
            if server is not None:
                if thread is not None and thread.is_alive():
                    server.shutdown()
                server.server_close()
            if state is not None:
                state.close()
            if thread is not None and thread.is_alive():
                thread.join(timeout=2.0)

            restore_stats = _LiveXapAuditStats()
            with _AuditedCtrlClient(stats=restore_stats) as hw:
                hw.restore_overlay(initial)
                assert hw.stats.eeprom_saves == 0, (
                    f"Escrituras EEPROM durante restore_overlay: {hw.stats.eeprom_saves}"
                )
            assert audit_stats.eeprom_saves == 0, (
                f"Escrituras EEPROM detectadas durante la sonda: {audit_stats.eeprom_saves}"
            )
            print(
                f"[RESTORE] Snapshot RAM L0..L7 restaurado exactamente "
                f"(restore_eeprom_saves={restore_stats.eeprom_saves}, total_eeprom_saves=0)."
            )


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Smoke test en vivo (solo RAM, 0 EEPROM) del motor de animaciones en Drop CTRL v2."
    )
    parser.add_argument(
        "--hold",
        type=float,
        default=0.25,
        help="Segundos de observacion por efecto continuo en RAM.",
    )
    args = parser.parse_args()
    return run_smoke(hold_s=max(0.0, float(args.hold)))


if __name__ == "__main__":
    raise SystemExit(main())
