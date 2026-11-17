"""Pruebas unitarias e integracion para Arranque Seguro de Iluminacion y Favicon."""

from __future__ import annotations

import ctypes
import json
from pathlib import Path
import queue
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
from typing import Any
import unittest
import urllib.error
import urllib.request

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
if str(PROJECT_ROOT / "tests") not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT / "tests"))

from src.bridge_server import (  # noqa: E402
    SYSTEM_SETTINGS_FILENAME,
    BridgeState,
    CtrlBridgeServer,
    load_system_settings_store,
    save_system_settings_store,
)
from src.icon import badge_bgra_dwords, badge_rgba, favicon_ico_bytes  # noqa: E402
from src.startup_lighting import (  # noqa: E402
    DEFAULT_STARTUP_PRESET,
    StartupLightingPolicy,
    StartupLightingState,
    StartupLightingVerificationError,
    capture_startup_lighting_snapshot,
    neutralize_matrix_config,
    restore_startup_lighting_snapshot,
    verify_startup_lighting,
)
from src.tray import _create_badge_icon  # noqa: E402
from src.animations import AnimationTrack, built_in_animation_presets, save_animations_store  # noqa: E402
from src.compositor import load_lighting_preset  # noqa: E402
from src.monitors.audio_monitor import AudioVolumeSnapshot, WindowsAudioMonitor  # noqa: E402
from src.xap_hid import (  # noqa: E402
    LED_COUNT,
    OVERLAY_LAYER_COUNT,
    CtrlV2XapClient,
    KeyboardRoute,
    RgbMatrixConfig,
    RgbMatrixRoute,
    RgbaPixel,
    XapDisconnectedError,
    XapStatus,
    XapSubsystem,
)
from test_xap_hid import FakeXapTransport  # noqa: E402


def _seed_default_preset(root: Path) -> Path:
    src_file = PROJECT_ROOT / "profiles" / "lighting_nec_2_capas.json"
    dst_file = root / "lighting_nec_2_capas.json"
    shutil.copyfile(src_file, dst_file)
    return dst_file


class _FakeStartupTransport(FakeXapTransport):
    """Transporte falso ampliado para simular fallos por ruta, desconexión y lectura HID alterada."""

    def __init__(self) -> None:
        super().__init__()
        self.connected = True
        self.route_failures: dict[tuple[int, ...], list[int]] = {}
        self.write_seq = 0
        self.corrupt_overlay_read_once: tuple[int, int, RgbaPixel, int] | None = None

    def disconnect(self) -> None:
        self.connected = False

    def reconnect(self) -> None:
        self.connected = True

    def arm_corrupt_overlay_read_after_write(
        self, layer: int, led_idx: int, pixel: RgbaPixel
    ) -> None:
        self.corrupt_overlay_read_once = (layer, led_idx, pixel, self.write_seq)

    def fail_route(
        self,
        route: tuple[int, ...],
        *,
        status: int = XapStatus.FAILED,
        times: int = 1,
    ) -> None:
        queue = self.route_failures.setdefault(tuple(route), [])
        queue.extend([status] * max(1, times))

    def query_route(
        self,
        routes: tuple[int, ...] | list[int],
        data: bytes = b"",
        timeout_ms: int = 1000,
    ) -> tuple[int, bytes]:
        if not self.connected:
            raise XapDisconnectedError("Dispositivo desconectado simulado.")
        route_key = tuple(routes)
        failures = self.route_failures.get(route_key)
        if failures:
            return failures.pop(0), b""
        st, raw = super().query_route(routes, data=data, timeout_ms=timeout_ms)
        if (
            st == XapStatus.SUCCESS
            and route_key
            in (
                (XapSubsystem.KEYBOARD, KeyboardRoute.SET_MULTIPLE_RGB_OVERLAY_LEDS),
                (XapSubsystem.LIGHTING, 0x04, RgbMatrixRoute.SET_CONFIG),
            )
        ):
            self.write_seq += 1
        if (
            self.corrupt_overlay_read_once is not None
            and route_key == (XapSubsystem.KEYBOARD, KeyboardRoute.GET_MULTIPLE_RGB_OVERLAY_LEDS)
            and st == XapStatus.SUCCESS
        ):
            target_layer, target_idx, fake_px, min_write_seq = self.corrupt_overlay_read_once
            layer, count = data[0], data[1]
            if layer == target_layer and self.write_seq > min_write_seq:
                buf = bytearray(raw)
                for slot in range(count):
                    if data[2 + slot] == target_idx:
                        buf[slot * 4 : (slot + 1) * 4] = fake_px.to_bytes()
                        self.corrupt_overlay_read_once = None
                        break
                raw = bytes(buf)
        return st, raw


class TestStartupLightingPolicyAndPersistence(unittest.TestCase):
    def test_policy_defaults_validation_and_unknown_keys(self) -> None:
        default = StartupLightingPolicy.from_dict({})
        self.assertTrue(default.enabled)
        self.assertEqual(default.preset, DEFAULT_STARTUP_PRESET)
        self.assertFalse(default.neutralize_rgb_matrix)

        parsed = StartupLightingPolicy.from_dict(
            {
                "enabled": False,
                "preset": "lighting_personalizado",
                "neutralize_rgb_matrix": True,
                "clave_futura": 7,
            }
        )
        self.assertFalse(parsed.enabled)
        self.assertEqual(parsed.preset, "lighting_personalizado")
        self.assertTrue(parsed.neutralize_rgb_matrix)
        self.assertEqual(
            parsed.to_dict(),
            {
                "enabled": False,
                "preset": "lighting_personalizado",
                "neutralize_rgb_matrix": True,
            },
        )

        with self.assertRaises(ValueError):
            StartupLightingPolicy.from_dict("no-es-dict")
        with self.assertRaises(ValueError):
            StartupLightingPolicy.from_dict({"enabled": "true"})
        with self.assertRaises(ValueError):
            StartupLightingPolicy.from_dict({"preset": 123})
        with self.assertRaises(ValueError):
            StartupLightingPolicy.from_dict({"preset": "   "})
        with self.assertRaises(ValueError):
            StartupLightingPolicy.from_dict({"neutralize_rgb_matrix": 1})

    def test_system_settings_roundtrip_preserves_unknown_keys_and_handles_corrupt_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / SYSTEM_SETTINGS_FILENAME
            target.write_text(
                json.dumps(
                    {
                        "schema": "ctrl_studio_system_v1",
                        "tray_enabled": False,
                        "startup_lighting": {
                            "enabled": False,
                            "preset": "lighting_nec_2_capas",
                            "neutralize_rgb_matrix": True,
                            "subclave_desconocida": "valor",
                        },
                        "otra_clave": {"sin_tocar": True},
                    }
                ),
                encoding="utf-8",
            )

            settings = load_system_settings_store(root)
            self.assertFalse(settings["tray_enabled"])
            self.assertEqual(settings["otra_clave"], {"sin_tocar": True})
            self.assertEqual(settings["startup_lighting"]["subclave_desconocida"], "valor")
            self.assertEqual(
                StartupLightingPolicy.from_dict(settings["startup_lighting"]).to_dict(),
                {
                    "enabled": False,
                    "preset": "lighting_nec_2_capas",
                    "neutralize_rgb_matrix": True,
                },
            )

            save_system_settings_store(settings, root)
            self.assertEqual(json.loads(target.read_text(encoding="utf-8")), settings)
            self.assertEqual(list(root.glob("*.tmp")), [])
            self.assertEqual(list(root.glob(".system_settings.*.tmp")), [])

            # Fallback seguro si startup_lighting tiene tipo invalido o JSON corrupto
            target.write_text(
                json.dumps({"tray_enabled": True, "startup_lighting": {"enabled": "bad"}}),
                encoding="utf-8",
            )
            fallback_invalid = load_system_settings_store(root)
            self.assertEqual(
                StartupLightingPolicy.from_dict(fallback_invalid["startup_lighting"]).to_dict(),
                StartupLightingPolicy().to_dict(),
            )

            target.write_text("{json_corrupto", encoding="utf-8")
            fallback_corrupt = load_system_settings_store(root)
            self.assertTrue(fallback_corrupt["tray_enabled"])
            self.assertEqual(
                fallback_corrupt["startup_lighting"],
                StartupLightingPolicy().to_dict(),
            )


class TestSharedIconAndFavicon(unittest.TestCase):
    def test_shared_raster_geometry_and_dwords(self) -> None:
        rgba = badge_rgba(connected=True)
        self.assertEqual(len(rgba), 256)
        self.assertEqual(rgba[0], (20, 20, 20, 255))
        self.assertEqual(rgba[1 * 16 + 1], (250, 250, 250, 255))
        self.assertEqual(rgba[10 * 16 + 13], (37, 211, 102, 255))
        self.assertEqual(rgba[5 * 16 + 4], (242, 242, 238, 255))
        self.assertEqual(rgba[0 * 16 + 10], (20, 20, 20, 255))

        offline = badge_rgba(connected=False)
        self.assertEqual(offline[1 * 16 + 1], (140, 140, 140, 255))
        self.assertEqual(offline[10 * 16 + 13], (102, 102, 102, 255))

        dwords = badge_bgra_dwords(connected=True)
        self.assertEqual(len(dwords), 256)
        self.assertEqual(dwords[0], 0xFF141414)
        self.assertEqual(dwords[1 * 16 + 1], 0xFFFAFAFA)
        self.assertEqual(dwords[10 * 16 + 13], 0xFF25D366)

    def test_ico_layout_is_exact(self) -> None:
        body = favicon_ico_bytes(connected=True)
        self.assertEqual(len(body), 1150)
        self.assertEqual(body[:6], struct.pack("<HHH", 0, 1, 1))
        self.assertEqual(
            struct.unpack("<BBBBHHII", body[6:22]),
            (16, 16, 0, 0, 1, 32, 1128, 22),
        )
        self.assertEqual(
            struct.unpack("<IiiHHIIiiII", body[22:62]),
            (40, 16, 32, 1, 32, 0, 1024, 0, 0, 0, 0),
        )
        self.assertEqual(body[-64:], b"\x00" * 64)
        # Verificar filas bottom-up: fila logica y=0 (esquina sup izq) debe ir al final del XOR
        rgba = badge_rgba(connected=True)
        top_left_bgra = bytes((rgba[0][2], rgba[0][1], rgba[0][0], rgba[0][3]))
        bottom_left_bgra = bytes((rgba[15 * 16][2], rgba[15 * 16][1], rgba[15 * 16][0], rgba[15 * 16][3]))
        xor_offset = 6 + 16 + 40
        self.assertEqual(body[xor_offset : xor_offset + 4], bottom_left_bgra)
        self.assertEqual(body[xor_offset + 15 * 64 : xor_offset + 15 * 64 + 4], top_left_bgra)

    def test_tray_icon_consumes_shared_raster(self) -> None:
        class FakeGdi:
            def __init__(self) -> None:
                self.bits = (ctypes.c_uint32 * 256)()

            def CreateDIBSection(self, hdc, bmi, usage, bits_ptr, section, offset):
                ctypes.cast(bits_ptr, ctypes.POINTER(ctypes.c_void_p))[0] = ctypes.addressof(self.bits)
                return 1

            def CreateBitmap(self, width, height, planes, bit_count, bits):
                return 2

            def DeleteObject(self, handle):
                return 1

        class FakeUser32:
            def GetDC(self, hwnd):
                return 1

            def ReleaseDC(self, hwnd, hdc):
                return 1

            def CreateIconIndirect(self, info):
                return 3

        gdi = FakeGdi()
        self.assertEqual(_create_badge_icon(FakeUser32(), gdi, connected=True), 3)
        self.assertEqual(list(gdi.bits), list(badge_bgra_dwords(connected=True)))

    def test_http_favicon_uses_memory_bytes(self) -> None:
        transport = FakeXapTransport()
        with tempfile.TemporaryDirectory() as tmp:
            state = BridgeState(
                client_factory=lambda: CtrlV2XapClient(transport=transport),
                interface_probe=lambda *_args: None,
                all_interfaces_probe=lambda *_args: [],
                profiles_dir=Path(tmp),
            )
            server = CtrlBridgeServer(state, host="127.0.0.1", port=0, auth_token="", poll_interval_s=0.0)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            port = server.server_port
            try:
                calls_before = len(transport.calls)
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/favicon.ico", timeout=2.0) as res:
                    self.assertEqual(res.status, 200)
                    self.assertEqual(res.headers.get("Content-Type"), "image/x-icon")
                    self.assertEqual(res.read(), favicon_ico_bytes(connected=False))
                self.assertEqual(len(transport.calls), calls_before)

                state.refresh_status(sync_pixels=False, emit_event=False)
                calls_after_refresh = len(transport.calls)
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/favicon.ico", timeout=2.0) as res:
                    self.assertEqual(res.status, 200)
                    self.assertEqual(res.headers.get("Content-Type"), "image/x-icon")
                    self.assertEqual(res.read(), favicon_ico_bytes(connected=True))
                self.assertEqual(len(transport.calls), calls_after_refresh)
                self.assertEqual(list(Path(tmp).glob("*.ico")), [])
            finally:
                state.close()
                server.shutdown()
                server.server_close()
                thread.join(timeout=2.0)

    def test_six_views_link_favicon_without_inline_styles(self) -> None:
        web_dir = PROJECT_ROOT / "web"
        expected = '<link rel="icon" type="image/x-icon" href="/favicon.ico">'
        for name in (
            "index.html",
            "lighting.html",
            "brightness.html",
            "profiles.html",
            "alerts.html",
            "whatsapp.html",
        ):
            raw = (web_dir / name).read_text(encoding="utf-8")
            self.assertIn(expected, raw)
            self.assertLess(raw.index(expected), raw.index("</head>"))
            self.assertNotIn("<style", raw.lower())
            self.assertNotIn("style=", raw.lower())
        self.assertEqual(list(web_dir.glob("*.ico")), [])


class TestStartupLightingSnapshot(unittest.TestCase):
    def test_neutralize_preserves_all_fields_except_enable(self) -> None:
        cfg = RgbMatrixConfig(enable=True, mode=1, hue=0, sat=0, val=191, speed=7, flags=3)
        neutral = neutralize_matrix_config(cfg)
        self.assertFalse(neutral.enable)
        self.assertEqual(
            (neutral.mode, neutral.hue, neutral.sat, neutral.val, neutral.speed, neutral.flags),
            (1, 0, 0, 191, 7, 3),
        )

    def test_capture_restore_and_verify_against_hid_readback(self) -> None:
        transport = FakeXapTransport()
        client = CtrlV2XapClient(transport=transport)
        client.connect()
        client.set_rgb_matrix_config(
            RgbMatrixConfig(enable=True, mode=1, hue=0, sat=0, val=191, speed=7, flags=3),
            persist=False,
        )
        with tempfile.TemporaryDirectory() as tmp:
            state = BridgeState(
                client_factory=lambda: client,
                interface_probe=lambda *_args: {
                    "vid": 0x359B,
                    "pid": 0x0009,
                    "version": 0x0200,
                    "usage_page": 0xFF51,
                    "usage": 0x0058,
                },
                all_interfaces_probe=lambda *_args: [],
                profiles_dir=Path(tmp),
            )
            try:
                original = [RgbaPixel(0, 0, 191, 255)] + [
                    RgbaPixel.transparent() for _ in range(LED_COUNT - 1)
                ]
                state.apply_overlay(
                    {
                        "layer": 0,
                        "master_gain": 0.75,
                        "pixels": [[p.r, p.g, p.b, p.a] for p in original],
                    }
                )
                expected = list(client.get_all_rgb_overlay_leds(0))
                snapshot = capture_startup_lighting_snapshot(state, client)
                self.assertTrue(snapshot.matrix_readable)
                self.assertAlmostEqual(snapshot.master_gain, state.compositor.master_gain)

                changed = [RgbaPixel(255, 0, 0, 255)] + [
                    RgbaPixel.transparent() for _ in range(LED_COUNT - 1)
                ]
                state.apply_overlay(
                    {
                        "layer": 0,
                        "brightness_mode": "BOOST",
                        "master_gain": 1.0,
                        "pixels": [[p.r, p.g, p.b, p.a] for p in changed],
                    }
                )
                client.set_rgb_matrix_config(
                    neutralize_matrix_config(client.get_rgb_matrix_config()),
                    persist=False,
                )

                restore_startup_lighting_snapshot(state, client, snapshot)
                self.assertEqual(client.get_all_rgb_overlay_leds(0), expected)
                self.assertEqual(client.get_rgb_matrix_config(), snapshot.rgb_matrix)
                self.assertAlmostEqual(state.compositor.master_gain, snapshot.master_gain)
                self.assertEqual(state._brightness_mode, snapshot.brightness_mode)
                verify_startup_lighting(client, 0, expected, matrix_target=snapshot.rgb_matrix)

                with self.assertRaises(StartupLightingVerificationError):
                    verify_startup_lighting(client, 0, changed, matrix_target=snapshot.rgb_matrix)
                self.assertEqual(transport.eeprom_saves, 0)
            finally:
                state.close()
                client.close()

    def test_capture_handles_unreadable_matrix_gracefully(self) -> None:
        transport = _FakeStartupTransport()
        transport.fail_route(
            (XapSubsystem.LIGHTING, 0x04, RgbMatrixRoute.GET_CONFIG),
            status=XapStatus.FAILED,
            times=1,
        )
        client = CtrlV2XapClient(transport=transport)
        client.connect()
        with tempfile.TemporaryDirectory() as tmp:
            state = BridgeState(
                client_factory=lambda: client,
                interface_probe=lambda *_args: None,
                all_interfaces_probe=lambda *_args: [],
                profiles_dir=Path(tmp),
            )
            try:
                snapshot = capture_startup_lighting_snapshot(state, client)
                self.assertFalse(snapshot.matrix_readable)
                self.assertIsNone(snapshot.rgb_matrix)
            finally:
                state.close()
                client.close()


def _drain_bus(q: queue.Queue) -> list[dict]:
    events: list[dict] = []
    while True:
        try:
            events.append(q.get_nowait())
        except queue.Empty:
            return events


class TestSharedPresetApplication(unittest.TestCase):
    def test_load_preset_and_helper_share_catalog_and_events(self) -> None:
        transport = FakeXapTransport()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_default_preset(root)
            state = BridgeState(
                client_factory=lambda: CtrlV2XapClient(transport=transport),
                interface_probe=lambda *_args: {
                    "vid": 0x359B,
                    "pid": 0x0009,
                    "version": 0x0200,
                    "usage_page": 0xFF51,
                    "usage": 0x0058,
                },
                all_interfaces_probe=lambda *_args: [],
                profiles_dir=root,
            )
            sub_id, bus_q = state.bus.subscribe()
            try:
                direct = state.load_preset({"id": "lighting_nec_2_capas", "layer": 0})
                self.assertEqual(direct["preset_id"], "lighting_nec_2_capas")
                self.assertTrue(direct["preset_title"])
                ev_direct = [e["event"] for e in _drain_bus(bus_q)]
                self.assertIn("overlay_updated", ev_direct)

                helper = state._apply_lighting_preset_locked(
                    "lighting_nec_2_capas",
                    layer=0,
                    emit_events=False,
                )
                self.assertEqual(helper["preset_id"], direct["preset_id"])
                self.assertEqual(helper["preset_title"], direct["preset_title"])
                self.assertEqual(helper["pixels"], direct["pixels"])
                ev_helper = [e["event"] for e in _drain_bus(bus_q)]
                self.assertNotIn("overlay_updated", ev_helper)
                self.assertNotIn("status", ev_helper)
                self.assertEqual(transport.eeprom_saves, 0)
            finally:
                state.bus.unsubscribe(sub_id)
                state.close()


class _FakeAudioBackend:
    def __init__(self, level: float = 0.5, muted: bool = False) -> None:
        self.level = level
        self.muted = muted

    def read_volume(self) -> tuple[float, bool]:
        return self.level, self.muted

    def close(self) -> None:
        return None


class _Harness:
    def __init__(
        self,
        root: Path,
        settings: dict[str, Any] | None = None,
        *,
        seed_preset: bool = True,
        autostart_provider: Any = None,
        tray_controller: Any = None,
        audio_monitor: WindowsAudioMonitor | None = None,
    ) -> None:
        if seed_preset:
            _seed_default_preset(root)
        if settings is not None:
            save_system_settings_store(settings, root)
        self.transport = _FakeStartupTransport()
        self.state = BridgeState(
            client_factory=lambda: CtrlV2XapClient(transport=self.transport),
            interface_probe=lambda *_args: (
                {
                    "vid": 0x359B,
                    "pid": 0x0009,
                    "version": 0x0200,
                    "usage_page": 0xFF51,
                    "usage": 0x0058,
                }
                if self.transport.connected
                else None
            ),
            all_interfaces_probe=lambda *_args: [],
            autostart_provider=autostart_provider,
            tray_controller=tray_controller,
            audio_monitor=audio_monitor,
            profiles_dir=root,
        )

    def close(self) -> None:
        self.state.close()


def _make_server(harness: _Harness) -> tuple[CtrlBridgeServer, threading.Thread]:
    server = CtrlBridgeServer(
        harness.state,
        host="127.0.0.1",
        port=0,
        auth_token="",
        poll_interval_s=0.0,
    )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, thread


class TestStartupLightingRuntime(unittest.TestCase):
    def test_first_hid_applies_preset_only_in_ram(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            harness = _Harness(Path(tmp))
            try:
                payload = harness.state.get_system_payload(refresh=False)
                self.assertEqual(payload["startup_lighting"]["state"], "pending")
                self.assertTrue(payload["startup_lighting"]["animation_writes_blocked"])

                status = harness.state.refresh_status(sync_pixels=True, emit_event=False)
                self.assertTrue(status["connected"])
                payload = harness.state.get_system_payload(refresh=False)
                self.assertEqual(payload["startup_lighting"]["state"], "ready")
                self.assertTrue(payload["startup_lighting"]["applied"])
                self.assertFalse(payload["startup_lighting"]["animation_writes_blocked"])
                self.assertEqual(payload["startup_lighting"]["preset"], "lighting_nec_2_capas")
                self.assertEqual(harness.transport.eeprom_saves, 0)
                loaded = load_lighting_preset("lighting_nec_2_capas", profiles_dir=Path(tmp))
                self.assertEqual(harness.transport.overlay_pixels[0][0], loaded["pixels"][0])
            finally:
                harness.close()

    def test_disabled_policy_starts_ready_without_modifying_hid(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            harness = _Harness(
                Path(tmp),
                {
                    "schema": "ctrl_studio_system_v1",
                    "tray_enabled": True,
                    "startup_lighting": {
                        "enabled": False,
                        "preset": "lighting_nec_2_capas",
                        "neutralize_rgb_matrix": False,
                    },
                },
            )
            try:
                payload = harness.state.get_system_payload(refresh=False)
                self.assertEqual(payload["startup_lighting"]["state"], "ready")
                self.assertFalse(payload["startup_lighting"]["applied"])
                self.assertFalse(payload["startup_lighting"]["animation_writes_blocked"])

                harness.state.refresh_status(sync_pixels=True, emit_event=False)
                self.assertFalse(harness.transport.layer_enables[0])
                self.assertEqual(harness.transport.eeprom_saves, 0)
            finally:
                harness.close()

    def test_neutralize_matrix_when_requested_and_noop_when_already_disabled(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            harness = _Harness(
                root,
                {
                    "schema": "ctrl_studio_system_v1",
                    "tray_enabled": True,
                    "startup_lighting": {
                        "enabled": True,
                        "preset": "lighting_nec_2_capas",
                        "neutralize_rgb_matrix": True,
                    },
                },
            )
            try:
                harness.transport.rgb_matrix = RgbMatrixConfig(
                    enable=True, mode=1, hue=0, sat=0, val=191, speed=7, flags=3
                )
                harness.state.refresh_status(sync_pixels=True, emit_event=False)
                cfg = CtrlV2XapClient(transport=harness.transport).get_rgb_matrix_config()
                self.assertFalse(cfg.enable)
                self.assertEqual(
                    (cfg.mode, cfg.hue, cfg.sat, cfg.val, cfg.speed, cfg.flags),
                    (1, 0, 0, 191, 7, 3),
                )
                self.assertEqual(harness.transport.eeprom_saves, 0)

                # Si la matriz ya está deshabilitada, no debe escribir SET_CONFIG
                harness.transport.calls.clear()
                harness.state.update_system_settings(
                    {"startup_lighting": {"preset": "lighting_nec_2_capas", "neutralize_rgb_matrix": True}}
                )
                set_matrix_calls = [
                    c
                    for c in harness.transport.calls
                    if c[0] == (XapSubsystem.LIGHTING, 0x04, RgbMatrixRoute.SET_CONFIG)
                ]
                self.assertEqual(set_matrix_calls, [])
            finally:
                harness.close()

    def test_unreadable_matrix_marks_initial_startup_degraded(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            harness = _Harness(
                root,
                {
                    "schema": "ctrl_studio_system_v1",
                    "tray_enabled": True,
                    "startup_lighting": {
                        "enabled": True,
                        "preset": "lighting_nec_2_capas",
                        "neutralize_rgb_matrix": True,
                    },
                },
            )
            try:
                # 1a lectura en snapshot + 2a lectura en refresh_status si aplica
                harness.transport.fail_route(
                    (XapSubsystem.LIGHTING, 0x04, RgbMatrixRoute.GET_CONFIG),
                    status=XapStatus.FAILED,
                    times=1,
                )
                harness.state.refresh_status(sync_pixels=True, emit_event=False)
                sl = harness.state.get_system_payload(refresh=False)["startup_lighting"]
                self.assertEqual(sl["state"], "degraded")
                self.assertTrue(sl["applied"])
                self.assertFalse(sl["animation_writes_blocked"])
                self.assertEqual(harness.transport.eeprom_saves, 0)
            finally:
                harness.close()

    def test_reconnect_restores_session_without_reloading_preset(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            harness = _Harness(Path(tmp))
            calls = {"apply_helper": 0}
            orig_helper = harness.state._apply_lighting_preset_locked

            def counted(*args, **kwargs):
                calls["apply_helper"] += 1
                return orig_helper(*args, **kwargs)

            harness.state._apply_lighting_preset_locked = counted  # type: ignore[method-assign]
            try:
                harness.state.refresh_status(sync_pixels=True, emit_event=False)
                self.assertEqual(calls["apply_helper"], 1)

                harness.transport.disconnect()
                harness.state.refresh_status(emit_event=False)
                harness.transport.reconnect()
                harness.state.refresh_status(sync_pixels=True, emit_event=False)
                self.assertEqual(calls["apply_helper"], 1)
                self.assertEqual(harness.transport.eeprom_saves, 0)
            finally:
                harness.close()

    def test_animation_writes_blocked_while_pending_and_preserves_volume_osd_dual_layer(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            vol_dict = dict(built_in_animation_presets()["volume_f1_f12_osd"])
            vol_dict["params"] = {**vol_dict["params"], "display_mode": "always"}
            vol_track = AnimationTrack.from_dict(vol_dict)
            save_animations_store(
                [vol_track],
                touch_reactive_enabled=True,
                target_fps=30,
                profiles_dir=root,
            )
            audio = WindowsAudioMonitor(backend=_FakeAudioBackend(level=0.5, muted=False))
            harness = _Harness(root, audio_monitor=audio)
            try:
                # Mientras está pending, _step_animation_tick no debe escribir en HID
                harness.transport.calls.clear()
                harness.state._sample_audio_into_engine()
                harness.state._step_animation_tick(time.monotonic(), emit_sse=False)
                hid_writes_while_pending = [
                    c
                    for c in harness.transport.calls
                    if c[0]
                    in (
                        (XapSubsystem.KEYBOARD, KeyboardRoute.SET_MULTIPLE_RGB_OVERLAY_LEDS),
                        (XapSubsystem.KEYBOARD, KeyboardRoute.SET_RGB_OVERLAY_LAYER_ENABLE),
                    )
                ]
                self.assertEqual(hid_writes_while_pending, [])

                # Al resolver el primer HID, se aplica el preset y luego se desbloquea el OSD dual L0+L1
                harness.state.refresh_status(sync_pixels=True, emit_event=False)
                sl = harness.state.get_system_payload(refresh=False)["startup_lighting"]
                self.assertEqual(sl["state"], "ready")
                self.assertFalse(sl["animation_writes_blocked"])

                harness.state._sample_audio_into_engine()
                harness.state._step_animation_tick(time.monotonic(), emit_sse=False)
                self.assertTrue(harness.transport.layer_enables[0])
                self.assertTrue(harness.transport.layer_enables[1])
                self.assertGreater(harness.transport.overlay_pixels[1][1].a, 0)
                self.assertEqual(harness.transport.eeprom_saves, 0)
            finally:
                harness.close()


class TestStartupLightingHttpAndRollback(unittest.TestCase):
    def post(self, port: int, path: str, body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}{path}",
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=3.0) as res:
            return res.status, json.loads(res.read().decode("utf-8"))

    def get(self, port: int, path: str) -> tuple[int, dict[str, Any]]:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=3.0) as res:
            return res.status, json.loads(res.read().decode("utf-8"))

    def test_http_change_is_immediate_and_rollback_preserves_selection(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            harness = _Harness(root)
            server, thread = _make_server(harness)
            port = server.server_port
            try:
                harness.state.refresh_status(sync_pixels=True, emit_event=False)
                committed = harness.state.get_system_payload(refresh=False)["startup_lighting"]
                self.assertEqual(committed["state"], "ready")

                st, payload = self.post(
                    port,
                    "/api/system",
                    {
                        "startup_lighting": {
                            "preset": "lighting_nec_2_capas",
                            "neutralize_rgb_matrix": True,
                        }
                    },
                )
                self.assertEqual(st, 200)
                self.assertTrue(payload["startup_lighting"]["neutralize_rgb_matrix"])
                self.assertFalse(harness.transport.rgb_matrix.enable)

                before = harness.state.get_system_payload(refresh=False)["startup_lighting"]
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    self.post(
                        port,
                        "/api/system",
                        {"startup_lighting": {"preset": "preset_inexistente"}},
                    )
                self.assertEqual(ctx.exception.code, 400)
                ctx.exception.close()

                after = harness.state.get_system_payload(refresh=False)["startup_lighting"]
                self.assertEqual(after["preset"], before["preset"])
                self.assertEqual(after["state"], before["state"])
                self.assertEqual(harness.transport.eeprom_saves, 0)
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=2.0)

    def test_error_codes_validation_offline_disconnect_verification_and_internal(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            autostart_state = {"installed": False}

            def fake_auto(action: str) -> dict[str, Any]:
                if action == "install":
                    autostart_state["installed"] = True
                elif action == "uninstall":
                    autostart_state["installed"] = False
                return {"installed": autostart_state["installed"], "method": "Shortcut", "supported": True}

            harness = _Harness(root, autostart_provider=fake_auto)
            server, thread = _make_server(harness)
            port = server.server_port
            try:
                # 400 por tipo inválido
                with self.assertRaises(urllib.error.HTTPError) as bad:
                    self.post(port, "/api/system", {"startup_lighting": {"enabled": "si"}})
                self.assertEqual(bad.exception.code, 400)
                bad.exception.close()

                # Conectar HID -> estado comprometido "ready", luego verificar fallo 409 con rollback total
                harness.state.refresh_status(sync_pixels=True, emit_event=False)
                harness.transport.rgb_matrix = RgbMatrixConfig(
                    enable=True, mode=2, hue=120, sat=255, val=191, speed=128, flags=255
                )
                harness.transport.arm_corrupt_overlay_read_after_write(0, 0, RgbaPixel(1, 2, 3, 255))
                with self.assertRaises(urllib.error.HTTPError) as conflict:
                    self.post(
                        port,
                        "/api/system",
                        {
                            "autostart": True,
                            "tray_enabled": False,
                            "startup_lighting": {"neutralize_rgb_matrix": True},
                        },
                    )
                self.assertEqual(conflict.exception.code, 409)
                conflict.exception.close()
                # Rollback restauró autostart, tray_enabled, matriz y selección
                self.assertFalse(autostart_state["installed"])
                sys_after_409 = harness.state.get_system_payload(refresh=False)
                self.assertTrue(sys_after_409["tray_enabled"])
                self.assertFalse(sys_after_409["startup_lighting"]["neutralize_rgb_matrix"])
                self.assertTrue(harness.transport.rgb_matrix.enable)
                self.assertEqual(sys_after_409["startup_lighting"]["state"], "ready")
                self.assertTrue(sys_after_409["startup_lighting"]["last_error"])

                # 503 si el teclado estaba conectado y se desconecta durante la transacción
                harness.transport.disconnect()
                with self.assertRaises(urllib.error.HTTPError) as offline:
                    self.post(port, "/api/system", {"startup_lighting": {"enabled": True}})
                self.assertEqual(offline.exception.code, 503)
                offline.exception.close()

                # Si el teclado ya estaba desconectado, guardar enabled=True devuelve 200 con state="pending" (Spec 8.3)
                harness.state.refresh_status(emit_event=False)
                st_off, off_payload = self.post(
                    port,
                    "/api/system",
                    {"startup_lighting": {"enabled": True, "preset": "lighting_nec_2_capas"}},
                )
                self.assertEqual(st_off, 200)
                self.assertEqual(off_payload["startup_lighting"]["state"], "pending")

                # 500 ante excepción inesperada sin filtrar trazas
                harness.transport.reconnect()
                harness.state.refresh_status(sync_pixels=True, emit_event=False)
                orig_apply = harness.state._apply_lighting_preset_locked
                harness.state._apply_lighting_preset_locked = lambda *_a, **_kw: (_ for _ in ()).throw(
                    RuntimeError("secret_internal_trace_boom")
                )  # type: ignore[method-assign]
                try:
                    with self.assertRaises(urllib.error.HTTPError) as internal:
                        self.post(port, "/api/system", {"startup_lighting": {"enabled": True}})
                    self.assertEqual(internal.exception.code, 500)
                    err_body = json.loads(internal.exception.read().decode("utf-8"))
                    self.assertEqual(err_body["error"], "ERROR_INTERNO")
                    self.assertNotIn("Traceback", json.dumps(err_body))
                    self.assertNotIn("secret_internal_trace_boom", json.dumps(err_body))
                finally:
                    harness.state._apply_lighting_preset_locked = orig_apply  # type: ignore[method-assign]
                self.assertEqual(harness.transport.eeprom_saves, 0)
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=2.0)

    def test_single_system_updated_and_status_on_web_change(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            harness = _Harness(Path(tmp))
            harness.state.refresh_status(sync_pixels=True, emit_event=False)
            sub_id, bus_q = harness.state.bus.subscribe()
            server, thread = _make_server(harness)
            port = server.server_port
            try:
                _drain_bus(bus_q)
                st, _payload = self.post(
                    port,
                    "/api/system",
                    {"startup_lighting": {"preset": "lighting_nec_2_capas", "neutralize_rgb_matrix": True}},
                )
                self.assertEqual(st, 200)
                events = [e["event"] for e in _drain_bus(bus_q)]
                self.assertEqual(events.count("system_updated"), 1)
                self.assertEqual(events.count("status"), 1)
                self.assertEqual(events.count("overlay_updated"), 0)
            finally:
                harness.state.bus.unsubscribe(sub_id)
                server.shutdown()
                server.server_close()
                thread.join(timeout=2.0)


class TestStartupLightingUiContract(unittest.TestCase):
    def test_hub_exposes_selector_and_reuses_existing_transport(self) -> None:
        web_dir = PROJECT_ROOT / "web"
        index = (web_dir / "index.html").read_text(encoding="utf-8")
        core = (web_dir / "core.js").read_text(encoding="utf-8")
        for control_id in (
            "startupLightingEnabled",
            "startupLightingPreset",
            "startupLightingNeutralizeMatrix",
            "startupLightingState",
            "startupLightingApply",
        ):
            self.assertIn(f'id="{control_id}"', index)
            self.assertIn(control_id, core)
        self.assertEqual(index.count('id="systemNotice"'), 1)
        self.assertIn("/api/presets", core)
        self.assertIn("/api/system", core)
        self.assertIn("startup_lighting", core)
        self.assertIn("system_updated", core)
        self.assertEqual(core.count("new EventSource"), 1)
        self.assertNotIn("<style", index.lower())
        self.assertNotIn("style=", index.lower())
        self.assertFalse(re.search(r"[\U0001F300-\U0001FAFF]", index))

    def test_core_js_startup_lighting_dom_behavior_via_node(self) -> None:
        core_path = (PROJECT_ROOT / "web" / "core.js").resolve()
        node_script = f"""
const assert = require("assert");
const fs = require("fs");
const vm = require("vm");

function makeEl(tag, id, extra) {{
  const listeners = new Map();
  const children = [];
  const el = Object.assign({{
    tagName: tag,
    id: id || "",
    className: "",
    textContent: "",
    value: "",
    checked: false,
    disabled: false,
    dataset: {{}},
    style: {{ setProperty() {{}} }},
    classList: {{
      add() {{}},
      remove() {{}},
      toggle() {{}},
    }},
    get options() {{ return children; }},
    set innerHTML(val) {{
      if (val === "") children.length = 0;
    }},
    get innerHTML() {{ return ""; }},
    appendChild(ch) {{ children.push(ch); return ch; }},
    prepend(ch) {{ children.unshift(ch); }},
    append(...items) {{ children.push(...items); }},
    querySelector() {{ return null; }},
    querySelectorAll() {{ return []; }},
    addEventListener(type, fn) {{
      if (!listeners.has(type)) listeners.set(type, []);
      listeners.get(type).push(fn);
    }},
    async dispatchEvent(ev) {{
      const list = listeners.get(ev.type) || [];
      for (const fn of list) await fn(ev);
    }},
  }}, extra || {{}});
  return el;
}}

const byId = new Map([
  ["startupLightingEnabled", makeEl("INPUT", "startupLightingEnabled")],
  ["startupLightingPreset", makeEl("SELECT", "startupLightingPreset")],
  ["startupLightingNeutralizeMatrix", makeEl("INPUT", "startupLightingNeutralizeMatrix")],
  ["startupLightingState", makeEl("SPAN", "startupLightingState")],
  ["startupLightingApply", makeEl("BUTTON", "startupLightingApply")],
  ["systemNotice", makeEl("P", "systemNotice")],
  ["trayStatusBadge", makeEl("SPAN", "trayStatusBadge")],
]);

let failNextPost = false;
const posts = [];
let committedSystem = {{
  autostart_installed: false,
  tray_enabled: true,
  tray_visible: false,
  startup_lighting: {{
    enabled: true,
    preset: "lighting_custom_keep",
    neutralize_rgb_matrix: false,
    state: "ready",
    applied: true,
    connected: true,
    animation_writes_blocked: false,
    reason: "aplicado_ram",
    last_error: "",
    attempts: 1,
  }},
}};

const context = {{
  console,
  Map,
  Set,
  Array,
  Object,
  Number,
  String,
  Boolean,
  JSON,
  Error,
  AbortController: class {{
    constructor() {{ this.signal = {{ aborted: false }}; }}
    abort() {{ this.signal.aborted = true; }}
  }},
  EventSource: class {{
    constructor() {{}}
    addEventListener() {{}}
    close() {{}}
  }},
  document: {{
    getElementById(id) {{ return byId.get(id) || null; }},
    createElement(tag) {{ return makeEl(tag, ""); }},
    querySelectorAll() {{ return []; }},
  }},
  fetch: async (url, opts) => {{
    if (url === "/api/presets") {{
      return {{
        ok: true,
        status: 200,
        statusText: "OK",
        text: async () => JSON.stringify({{
          builtin: [{{ id: "diagnostic_boost", title: "Diag" }}],
          saved: [{{ id: "lighting_nec_2_capas", title: "nec 2 capas" }}],
        }}),
      }};
    }}
    if (url.startsWith("/api/system") && (!opts || opts.method !== "POST")) {{
      return {{
        ok: true,
        status: 200,
        statusText: "OK",
        text: async () => JSON.stringify(committedSystem),
      }};
    }}
    if (url === "/api/system" && opts && opts.method === "POST") {{
      const parsed = JSON.parse(opts.body);
      posts.push(parsed);
      if (failNextPost) {{
        failNextPost = false;
        committedSystem = Object.assign({{}}, committedSystem, {{
          startup_lighting: Object.assign({{}}, committedSystem.startup_lighting, {{
            last_error: "Lectura HID no coincide",
          }}),
        }});
        return {{
          ok: false,
          status: 409,
          statusText: "Conflict",
          text: async () => JSON.stringify({{
            error: "VERIFICACION_FALLIDA",
            detail: "Lectura HID no coincide",
          }}),
        }};
      }}
      committedSystem = Object.assign({{}}, committedSystem, {{
        startup_lighting: Object.assign({{}}, committedSystem.startup_lighting, parsed.startup_lighting),
      }});
      return {{
        ok: true,
        status: 200,
        statusText: "OK",
        text: async () => JSON.stringify(committedSystem),
      }};
    }}
    return {{ ok: true, status: 200, statusText: "OK", text: async () => "{{}}" }};
  }},
}};
context.window = context;

vm.runInNewContext(fs.readFileSync({json.dumps(str(core_path))}, "utf8"), context);

(async () => {{
  context.CtrlStudio.initHubPage();
  for (let i = 0; i < 12; i++) await Promise.resolve();

  const sel = byId.get("startupLightingPreset");
  assert.strictEqual(sel.value, "lighting_custom_keep");
  assert(sel.options.some((o) => o.textContent === "[PERSONALIZADO] lighting_custom_keep"));
  assert.strictEqual(byId.get("startupLightingState").textContent, "[ARRANQUE LISTO]");

  // Seleccionar otro preset y simular fallo 409 -> debe revertir al preset comprometido
  sel.value = "lighting_nec_2_capas";
  failNextPost = true;
  await sel.dispatchEvent({{ type: "change" }});
  for (let i = 0; i < 12; i++) await Promise.resolve();

  assert.strictEqual(posts.length, 1);
  assert.strictEqual(sel.value, "lighting_custom_keep");
  assert(byId.get("startupLightingState").textContent.includes("Lectura HID no coincide"));
}})().catch((err) => {{
  console.error(err);
  process.exit(1);
}});
"""
        proc = subprocess.run(
            ["node", "-e", node_script],
            capture_output=True,
            text=True,
            timeout=10,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr or proc.stdout)


if __name__ == "__main__":
    unittest.main()
