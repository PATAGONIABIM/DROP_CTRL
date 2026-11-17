"""Pruebas unitarias e integracion HTTP para lectura, agregado y edicion de capas L0..L7 y compositor."""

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
from src.xap_hid import (  # noqa: E402
    LED_COUNT,
    OVERLAY_LAYER_COUNT,
    CtrlV2XapClient,
    RgbaPixel,
    format_qmk_keycode,
)
from test_xap_hid import FakeXapTransport  # noqa: E402


class TestMultiLayerApiAndKeymap(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.profiles_dir = Path(self._tmp.name)
        (self.profiles_dir / "system_settings.local.json").write_text(
            json.dumps({"startup_lighting": {"enabled": False}}),
            encoding="utf-8",
        )
        self.transport = FakeXapTransport()
        # Simula capa base L0 con color previo en RAM
        self.transport.overlay_pixels[0][0] = RgbaPixel(255, 59, 48, 255)
        self.transport.layer_enables[0] = True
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

    def _get_json(self, path: str) -> tuple[int, dict]:
        with urlopen(f"http://127.0.0.1:{self.port}{path}", timeout=3.0) as res:
            return res.status, json.loads(res.read().decode("utf-8"))

    def _post_json(self, path: str, body: dict) -> tuple[int, dict]:
        req = Request(
            f"http://127.0.0.1:{self.port}{path}",
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(req, timeout=3.0) as res:
            return res.status, json.loads(res.read().decode("utf-8"))

    def test_format_qmk_keycode_decodes_known_codes(self) -> None:
        self.assertEqual(format_qmk_keycode(0x0000), "NO")
        self.assertEqual(format_qmk_keycode(0x0001), "TRNS")
        self.assertEqual(format_qmk_keycode(0x5221), "MO(1)")
        self.assertEqual(format_qmk_keycode(0x00A8), "MUTE")
        self.assertEqual(format_qmk_keycode(0x7820), "RGB_TOG")
        self.assertEqual(format_qmk_keycode(0x7C00), "QK_BOOT")
        self.assertEqual(format_qmk_keycode(0x7C03), "QK_CLR_EE")
        self.assertEqual(format_qmk_keycode(0x7E00), "RO_TOGG")

    def test_read_all_hardware_layers_and_add_fn_layer_without_clobbering_l0(self) -> None:
        st, layers = self._get_json("/api/layers?scan_keymap=1")
        self.assertEqual(st, 200)
        self.assertTrue(layers["connected"])
        self.assertEqual(len(layers["hardware_layers"]), OVERLAY_LAYER_COUNT)

        l0 = layers["hardware_layers"][0]
        l1 = layers["hardware_layers"][1]
        l2 = layers["hardware_layers"][2]
        self.assertTrue(l0["overlay_enable"])
        self.assertEqual(l0["lit_count"], 1)
        self.assertEqual(l0["mapped_keys_count"], 87)

        self.assertFalse(l1["overlay_enable"])
        self.assertGreaterEqual(l1["mapped_keys_count"], 9)
        l1_names = {entry["keycode_name"] for entry in l1["mapped_keys"]}
        self.assertTrue({"MUTE", "VOLU", "RGB_TOG", "MO(2)", "QK_CLR_EE"}.issubset(l1_names))
        self.assertEqual(l2["mapped_keys_count"], 1)

        # Agrega L1 Fn iluminando sus teclas mapeadas QMK con cian Boost 255
        st, add_res = self._post_json(
            "/api/layers/action",
            {
                "action": "add_overlay_layer",
                "layer": 1,
                "strategy": "mapped_keys",
                "color": "#00dcff",
                "brightness_mode": "BOOST",
                "enable": True,
                "auto_select": True,
            },
        )
        self.assertEqual(st, 200)
        self.assertEqual(add_res["layer"], 1)
        self.assertTrue(self.transport.layer_enables[1])
        # L0 conserva intacto su pixel rojo en LED 0; L1 tiene LEDs mapeados encendidos en RAM
        self.assertEqual(self.transport.overlay_pixels[0][0], RgbaPixel(255, 59, 48, 255))
        self.assertEqual(self.transport.overlay_pixels[1][13], RgbaPixel(0, 220, 255, 255))  # PRTSC=MUTE
        self.assertEqual(self.transport.overlay_pixels[1][0], RgbaPixel(0, 0, 0, 0))  # ESC transparente en L1
        self.assertEqual(self.transport.eeprom_saves, 0)

        # Clona L0 hacia la siguiente capa libre (debe elegir L2 cuando L1 esta activa)
        st, clone_res = self._post_json(
            "/api/layers/action",
            {
                "action": "add_overlay_layer",
                "strategy": "clone",
                "source_layer": 0,
                "enable": True,
                "auto_select": False,
            },
        )
        self.assertEqual(st, 200)
        self.assertEqual(clone_res["layer"], 2)
        self.assertEqual(self.transport.overlay_pixels[2][0], RgbaPixel(255, 59, 48, 255))

        # Toggle y limpieza de L2 en RAM
        st, tog_res = self._post_json(
            "/api/layers/action", {"action": "toggle_overlay_layer", "layer": 2, "enable": False}
        )
        self.assertEqual(st, 200)
        self.assertFalse(tog_res["enable"])
        self.assertFalse(self.transport.layer_enables[2])

        st, clr_res = self._post_json(
            "/api/layers/action", {"action": "clear_overlay_layer", "layer": 2, "disable": True}
        )
        self.assertEqual(st, 200)
        self.assertTrue(all(px.a == 0 for px in self.transport.overlay_pixels[2]))
        self.assertEqual(self.transport.eeprom_saves, 0)

    def test_rgb_layer_and_custom_compositor_layers_ram_only(self) -> None:
        st, res = self._post_json(
            "/api/layers/action",
            {
                "action": "set_rgb_layer",
                "layer": 1,
                "enable": True,
                "mode": 22,
                "hue": 140,
                "sat": 255,
                "val": 255,
            },
        )
        self.assertEqual(st, 200)
        self.assertTrue(res["rgb_layer"]["enable"])
        self.assertEqual(res["rgb_layer"]["mode"], 22)
        self.assertEqual(res["rgb_layer"]["val"], 191)
        self.assertEqual(self.transport.eeprom_saves, 0)

        # Agregar capa logica custom al compositor
        st, add_comp = self._post_json(
            "/api/layers/action",
            {
                "action": "add_compositor_layer",
                "name": "mi_capa_extra",
                "priority": 180,
                "zone": "wasd",
                "color": "#ff9500",
            },
        )
        self.assertEqual(st, 200)
        names = [l["name"] for l in add_comp["layers"]["compositor_layers"]]
        self.assertIn("mi_capa_extra", names)
        # LED 35 = W debe haberse actualizado en L0 en RAM
        self.assertGreater(self.transport.overlay_pixels[0][35].a, 0)

        # Toggle OFF y delete
        st, tog_comp = self._post_json(
            "/api/layers/action",
            {"action": "toggle_compositor_layer", "name": "mi_capa_extra", "enabled": False},
        )
        self.assertEqual(st, 200)
        self.assertEqual(self.transport.overlay_pixels[0][35].a, 0)

        st, del_comp = self._post_json(
            "/api/layers/action",
            {"action": "delete_compositor_layer", "name": "mi_capa_extra"},
        )
        self.assertEqual(st, 200)
        self.assertNotIn("mi_capa_extra", [l["name"] for l in del_comp["layers"]["compositor_layers"]])

        # Proteccion contra borrado de capa base
        with self.assertRaises(HTTPError) as ctx:
            self._post_json(
                "/api/layers/action", {"action": "delete_compositor_layer", "name": "base"}
            )
        self.assertEqual(ctx.exception.code, 400)
        self.assertEqual(self.transport.eeprom_saves, 0)

    def test_lighting_html_multilayer_decoupling_rules(self) -> None:
        html = (PROJECT_ROOT / "web" / "lighting.html").read_text(encoding="utf-8")
        core_js = (PROJECT_ROOT / "web" / "core.js").read_text(encoding="utf-8")
        self.assertNotIn("<style", html.lower())
        self.assertNotIn("style=", html.lower())
        for element_id in (
            "layerStrip",
            "btnScanLayers",
            "btnToggleLayerEnable",
            "btnClearLayer",
            "addLayerTarget",
            "addLayerMode",
            "btnAddLayer",
            "btnSelectMappedKeys",
            "mappedKeysTags",
            "rgbLayerEnable",
            "btnRgbLayerApply",
            "compositorLayersBody",
        ):
            self.assertIn(f'id="{element_id}"', html)
            self.assertIn(element_id, core_js)


if __name__ == "__main__":
    unittest.main(verbosity=2)

