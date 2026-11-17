"""Pruebas unitarias e integracion para Arranque Seguro de Iluminacion y Favicon."""

from __future__ import annotations

import ctypes
import json
from pathlib import Path
import struct
import sys
import tempfile
import threading
import unittest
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
from src.startup_lighting import DEFAULT_STARTUP_PRESET, StartupLightingPolicy  # noqa: E402
from src.tray import _create_badge_icon  # noqa: E402
from src.xap_hid import CtrlV2XapClient  # noqa: E402
from test_xap_hid import FakeXapTransport  # noqa: E402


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


if __name__ == "__main__":
    unittest.main()
