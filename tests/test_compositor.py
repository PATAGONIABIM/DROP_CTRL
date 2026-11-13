"""Pruebas unitarias y HTTP de composicion multicapa, brillo 255 PWM, presets y EEPROM guard."""

from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
if str(PROJECT_ROOT / "tests") not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT / "tests"))

from src.bridge_server import BridgeState, CtrlBridgeServer  # noqa: E402
from src.compositor import (  # noqa: E402
    FrameCompositor,
    blend_rgba,
    list_lighting_presets,
    load_lighting_preset,
    sanitize_preset_slug,
    save_lighting_preset,
)
from src.xap_hid import (  # noqa: E402
    LED_COUNT,
    RGB_MATRIX_MAX_VAL,
    CtrlV2XapClient,
    RgbaPixel,
)
from test_xap_hid import FakeXapTransport  # noqa: E402


class TestFrameCompositor(unittest.TestCase):
    def test_blend_rgba_preserves_transparent_bottom_and_blends_alpha(self) -> None:
        bottom = RgbaPixel(20, 40, 80, 255)
        self.assertEqual(blend_rgba(bottom, RgbaPixel(255, 0, 0, 0)), bottom)
        opaque = RgbaPixel(255, 10, 0, 255)
        self.assertEqual(blend_rgba(bottom, opaque), opaque)

        half = RgbaPixel(220, 240, 0, 128)
        blended = blend_rgba(bottom, half)
        self.assertGreater(blended.r, bottom.r)
        self.assertLess(blended.r, half.r)
        self.assertEqual(blended.a, 255)

    def test_layer_priority_enable_and_restore(self) -> None:
        comp = FrameCompositor(brightness_mode="BOOST", max_power_budget_pct=100)
        base_px = [RgbaPixel.transparent() for _ in range(LED_COUNT)]
        base_px[0] = RgbaPixel(0, 100, 255, 255)
        comp.set_layer_pixels("base", base_px)

        alert_px = [RgbaPixel.transparent() for _ in range(LED_COUNT)]
        alert_px[0] = RgbaPixel(255, 0, 0, 255)
        alert_px[5] = RgbaPixel(255, 255, 0, 255)
        comp.set_layer_pixels("alert", alert_px)

        merged, _ = comp.compose()
        self.assertEqual(merged[0], RgbaPixel(255, 0, 0, 255))
        self.assertEqual(merged[5], RgbaPixel(255, 255, 0, 255))
        self.assertEqual(merged[1], RgbaPixel.transparent())

        comp.set_layer_enabled("alert", False)
        restored, _ = comp.compose()
        self.assertEqual(restored[0], RgbaPixel(0, 100, 255, 255))
        self.assertEqual(restored[5], RgbaPixel.transparent())

    def test_standard_vs_boost_cap_and_usb_power_budget_guard(self) -> None:
        white_255 = [RgbaPixel(255, 255, 255, 255) for _ in range(LED_COUNT)]
        comp = FrameCompositor(brightness_mode="ESTANDAR", max_power_budget_pct=100)
        comp.set_layer_pixels("base", white_255)

        std_pixels, std_report = comp.compose()
        self.assertEqual(std_pixels[0], RgbaPixel(RGB_MATRIX_MAX_VAL, RGB_MATRIX_MAX_VAL, RGB_MATRIX_MAX_VAL, 255))
        self.assertEqual(std_report.max_channel_pwm, RGB_MATRIX_MAX_VAL)
        self.assertEqual(std_report.boosted_led_count, 0)

        comp.set_brightness_controls(brightness_mode="BOOST", max_power_budget_pct=40, master_gain=1.0)
        guarded_pixels, guarded_report = comp.compose()
        self.assertTrue(guarded_report.budget_clamped)
        self.assertLess(guarded_report.scale_factor, 1.0)
        self.assertLessEqual(guarded_report.final_power_pct, 40.5)
        self.assertEqual(guarded_pixels[0].a, 255)
        self.assertLess(guarded_pixels[0].r, 255)

    def test_master_gain_validation_and_preset_persistence_roundtrip(self) -> None:
        comp = FrameCompositor()
        with self.assertRaises(ValueError):
            comp.set_brightness_controls(brightness_mode="TURBO")
        with self.assertRaises(ValueError):
            comp.set_brightness_controls(max_power_budget_pct=5)
        with self.assertRaises(ValueError):
            comp.set_brightness_controls(master_gain=1.5)
        self.assertEqual(sanitize_preset_slug("../../../etc/passwd"), "etc_passwd")

        # Pure punctuation resolves cleanly to failure when no alphanumerics remain.
        with self.assertRaises(ValueError):
            sanitize_preset_slug("...///...")

        pixels = [RgbaPixel(10, 20, 30, 255) for _ in range(LED_COUNT)]
        pixels[0] = RgbaPixel(255, 180, 0, 255)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            saved = save_lighting_preset(
                "Mi Escritorio Boost!",
                pixels,
                brightness_mode="BOOST",
                max_power_budget_pct=85,
                master_gain=0.9,
                profiles_dir=root,
            )
            self.assertEqual(saved.name, "lighting_mi_escritorio_boost.json")
            catalog = list_lighting_presets(root)
            self.assertEqual(len(catalog["saved"]), 1)
            self.assertEqual(catalog["saved"][0]["id"], "lighting_mi_escritorio_boost")

            loaded = load_lighting_preset("lighting_mi_escritorio_boost", profiles_dir=root)
            self.assertEqual(loaded["brightness_mode"], "BOOST")
            self.assertEqual(loaded["max_power_budget_pct"], 85)
            self.assertAlmostEqual(loaded["master_gain"], 0.9, places=3)
            self.assertEqual(loaded["pixels"][0], RgbaPixel(255, 180, 0, 255))


class TestStage3HttpIntegration(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.profiles_dir = Path(self._tmp.name)
        self.transport = FakeXapTransport()
        self.state = BridgeState(
            client_factory=lambda: CtrlV2XapClient(transport=self.transport),
            interface_probe=lambda *_args: {
                "vid": 0x359B,
                "pid": 0x0009,
                "version": 0x0200,
                "usage_page": 0xFF51,
                "usage": 0x0058,
            },
            all_interfaces_probe=lambda *_args: [],
            profiles_dir=self.profiles_dir,
        )
        self.server = CtrlBridgeServer(
            self.state,
            host="127.0.0.1",
            port=0,
            auth_token="",
            poll_interval_s=0.0,
        )
        self.port = self.server.server_port
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2.0)
        self._tmp.cleanup()

    def _get_text(self, path: str) -> tuple[int, str, str]:
        with urlopen(f"http://127.0.0.1:{self.port}{path}", timeout=3.0) as res:
            return res.status, res.headers["Content-Type"], res.read().decode("utf-8")

    def _get_json(self, path: str) -> tuple[int, dict]:
        status, _, body = self._get_text(path)
        return status, json.loads(body)

    def _post_json(self, path: str, body: dict) -> tuple[int, dict]:
        req = Request(
            f"http://127.0.0.1:{self.port}{path}",
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(req, timeout=3.0) as res:
            return res.status, json.loads(res.read().decode("utf-8"))

    def test_stage3_html_views_follow_strict_decoupling_rules(self) -> None:
        expected_tokens = {
            "/lighting.html": (
                "initLightingPage",
                "toolMode",
                "colorPicker",
                "rInput",
                "gInput",
                "bInput",
                "alphaRange",
                "brightnessSelect",
                "autoLiveCheck",
                "paletteRow",
                "presetSelect",
                "btnLoadPreset",
                "presetNameInput",
                "btnSavePreset",
                "btnExportJson",
                "importJsonInput",
                "btnImportJson",
                "matrixEnable",
                "matrixMode",
                "btnMatrixApply",
                "btnEepromPrep",
                "eepromConfirmBox",
                "btnEepromConfirm",
                "btnEepromCancel",
                "btnApply",
                "btnStop",
                "kbdGrid",
            ),
            "/brightness.html": (
                "initBrightnessPage",
                "brightnessModeSelect",
                "budgetRange",
                "budgetVal",
                "gainRange",
                "gainVal",
                "rawPowerVal",
                "finalPowerVal",
                "scaleFactorVal",
                "estimatedMaVal",
                "boostedCountVal",
                "budgetMeterFill",
                "data-usb-budget",
                "btnCompareAB",
                "btnDiagWhite",
                "btnApply",
                "btnStop",
                "kbdGrid",
            ),
        }
        for route, tokens in expected_tokens.items():
            status, ctype, html = self._get_text(route)
            self.assertEqual(status, 200)
            self.assertIn("text/html", ctype)
            self.assertNotIn("<style", html.lower())
            self.assertNotIn("style=", html.lower())
            for token in tokens:
                self.assertIn(token, html, f"Falta '{token}' en {route}")

    def test_compositor_presets_brightness_and_guarded_eeprom_commit(self) -> None:
        code, comp_state = self._get_json("/api/compositor")
        self.assertEqual(code, 200)
        self.assertEqual(len(comp_state["pixels"]), LED_COUNT)
        self.assertEqual(comp_state["layers"][0]["name"], "base")

        code, presets = self._get_json("/api/presets")
        self.assertEqual(code, 200)
        builtin_ids = {item["id"] for item in presets["builtin"]}
        self.assertIn("compare_191_vs_255", builtin_ids)

        # Carga preset A/B (F1..F4=191 vs F5..F8=255)
        code, loaded = self._post_json("/api/presets/load", {"id": "compare_191_vs_255", "layer": 0})
        self.assertEqual(code, 200)
        self.assertEqual(loaded["preset_id"], "compare_191_vs_255")
        self.assertGreaterEqual(loaded["power_report"]["boosted_led_count"], 5)
        self.assertEqual(loaded["pixels"][5], [255, 255, 255, 255])
        self.assertEqual(self.transport.eeprom_saves, 0)

        # Cambia a ESTANDAR: topa a 191 PWM en RAM sin tocar EEPROM
        code, std_res = self._post_json(
            "/api/brightness",
            {"brightness_mode": "ESTANDAR", "max_power_budget_pct": 100, "master_gain": 1.0, "apply_now": True},
        )
        self.assertEqual(code, 200)
        self.assertEqual(std_res["power_report"]["max_channel_pwm"], RGB_MATRIX_MAX_VAL)
        self.assertEqual(std_res["power_report"]["boosted_led_count"], 0)
        self.assertEqual(std_res["pixels"][5], [RGB_MATRIX_MAX_VAL, RGB_MATRIX_MAX_VAL, RGB_MATRIX_MAX_VAL, 255])
        self.assertEqual(self.transport.eeprom_saves, 0)

        # Guarda y recarga un preset propio en TemporaryDirectory
        custom_pixels = [[0, 220, 255, 255] if i < 10 else [0, 0, 0, 0] for i in range(LED_COUNT)]
        code, saved = self._post_json(
            "/api/presets/save",
            {
                "name": "Test Custom CI",
                "brightness_mode": "BOOST",
                "max_power_budget_pct": 75,
                "master_gain": 1.0,
                "pixels": custom_pixels,
            },
        )
        self.assertEqual(code, 200)
        self.assertEqual(saved["id"], "lighting_test_custom_ci")
        self.assertTrue((self.profiles_dir / "lighting_test_custom_ci.json").is_file())

        code, reloaded = self._post_json("/api/presets/load", {"id": "lighting_test_custom_ci"})
        self.assertEqual(code, 200)
        self.assertEqual(reloaded["pixels"][0], [0, 220, 255, 255])
        self.assertEqual(self.transport.eeprom_saves, 0)

        # Commit EEPROM sin confirm=true DEBE rechazarse con 400
        req_reject = Request(
            f"http://127.0.0.1:{self.port}/api/overlay/commit",
            data=json.dumps({"confirm": False}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with self.assertRaises(HTTPError) as ctx:
            urlopen(req_reject, timeout=3.0)
        self.assertEqual(ctx.exception.code, 400)
        ctx.exception.close()
        self.assertEqual(self.transport.eeprom_saves, 0)

        # Commit EEPROM con confirm=true se ejecuta estrictamente en mock transport
        code, committed = self._post_json("/api/overlay/commit", {"confirm": True})
        self.assertEqual(code, 200)
        self.assertTrue(committed["committed"])
        self.assertEqual(committed["bytes_written"], 3817)
        self.assertEqual(self.transport.eeprom_saves, 1)


if __name__ == "__main__":
    unittest.main()
