"""Pruebas unitarias offline para `src/xap_hid.py` (protocolo HID/XAP y RGBOverlay)."""

from __future__ import annotations

from pathlib import Path
import struct
import sys
import unittest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.xap_hid import (  # noqa: E402
    KEY_LED_COUNT,
    KEY_LED_INDEX,
    LED_COUNT,
    LED_REGIONS,
    OVERLAY_GET_MULTI_BYTES,
    OVERLAY_LAYER_COUNT,
    OVERLAY_MAX_LEDS_PER_PACKET,
    OVERLAY_SET_MULTI_BYTES,
    RGB_MATRIX_MAX_VAL,
    TKL_KEY_GEOMETRY,
    UNDERGLOW_LED_COUNT,
    CtrlV2XapClient,
    KeyboardRoute,
    RgbLayerConfig,
    RgbMatrixConfig,
    RgbMatrixRoute,
    RgbaPixel,
    XapCommandError,
    XapHidError,
    XapStatus,
    XapSubsystem,
    compute_frame_power_ratio,
    format_qmk_version,
    pack_get_multiple_overlay_leds,
    pack_set_multiple_overlay_leds,
    scale_pixels_for_budget,
)


class FakeXapTransport:
    """Simulador en memoria del firmware Drop CTRL v2 (XAP + RGBOverlay)."""

    def __init__(self) -> None:
        self.closed = False
        self.calls: list[tuple[tuple[int, ...], bytes]] = []
        self.eeprom_saves = 0
        self.capabilities = 0x00039FFF
        self.overlay_enabled = True
        self.layer_enables = {layer: False for layer in range(OVERLAY_LAYER_COUNT)}
        self.overlay_pixels = {
            layer: [RgbaPixel.transparent() for _ in range(LED_COUNT)]
            for layer in range(OVERLAY_LAYER_COUNT)
        }
        self.rgb_matrix = RgbMatrixConfig(
            enable=True, mode=2, hue=120, sat=255, val=191, speed=128, flags=0xFF
        )
        self.rgb_layers = {
            layer: RgbLayerConfig(layer=layer, enable=False, mode=1, hue=0, sat=255, val=191)
            for layer in range(OVERLAY_LAYER_COUNT)
        }
        self.keycodes: dict[tuple[int, int, int], int] = {}
        for idx, (_led, label, *_geom, (row, col)) in enumerate(TKL_KEY_GEOMETRY):
            self.keycodes[(0, row, col)] = 0x0004 + (idx % 26)
        self.keycodes[(0, 5, 5)] = 0x5221  # FN -> MO(1)
        for row, col, kc in (
            (6, 5, 0x00A8),  # PRTSC -> MUTE
            (7, 6, 0x00AE),  # INS -> MPLY
            (7, 7, 0x00AD),  # HOME -> MSTP
            (9, 7, 0x00A9),  # PGUP -> VOLU
            (2, 1, 0x7820),  # Q -> RGB_TOG
            (2, 2, 0x7827),  # W -> RGB_VAI
            (3, 1, 0x7821),  # A -> RGB_MOD
            (5, 0, 0x5222),  # LCTL -> MO(2)
            (5, 3, 0x7C03),  # SPC -> QK_CLR_EE
        ):
            self.keycodes[(1, row, col)] = kc
        self.keycodes[(2, 7, 5)] = 0x7C00  # BSPC -> QK_BOOT
        self.fail_next_route: tuple[tuple[int, ...], int] | None = None
        self.truncate_next = False

    def close(self) -> None:
        self.closed = True

    def query(self, subsystem: int, route: int, data: bytes = b"", timeout_ms: int = 1000) -> tuple[int, bytes]:
        return self.query_route((subsystem, route), data=data, timeout_ms=timeout_ms)

    def query_route(
        self, routes: tuple[int, ...] | list[int], data: bytes = b"", timeout_ms: int = 1000
    ) -> tuple[int, bytes]:
        route_key = tuple(routes)
        self.calls.append((route_key, data))

        if self.fail_next_route is not None:
            bad_route, status = self.fail_next_route
            self.fail_next_route = None
            if bad_route == route_key:
                return status, b""

        if self.truncate_next:
            self.truncate_next = False
            return XapStatus.SUCCESS, b"\x01"

        if route_key == (XapSubsystem.XAP, 0x00):
            return XapStatus.SUCCESS, bytes((0x00, 0x00, 0x03, 0x00))
        if route_key == (XapSubsystem.XAP, 0x03):
            return XapStatus.SUCCESS, bytes((0,))
        if route_key == (XapSubsystem.QMK, 0x00):
            return XapStatus.SUCCESS, bytes((0x17, 0x00, 0x25, 0x00))
        if route_key == (XapSubsystem.KEYMAP, 0x02):
            return XapStatus.SUCCESS, bytes((OVERLAY_LAYER_COUNT,))

        if route_key == (XapSubsystem.KEYMAP, 0x03):
            if len(data) < 3:
                return XapStatus.FAILED, b""
            lyr, row, col = data[0], data[1], data[2]
            kc = self.keycodes.get((lyr, row, col), 0x0001 if lyr > 0 else 0x0000)
            return XapStatus.SUCCESS, struct.pack("<H", kc)

        if route_key == (XapSubsystem.KEYBOARD, KeyboardRoute.CAPABILITIES):
            return XapStatus.SUCCESS, struct.pack("<I", self.capabilities)

        if route_key == (XapSubsystem.KEYBOARD, KeyboardRoute.GET_RGB_LAYER):
            layer = data[0]
            return XapStatus.SUCCESS, self.rgb_layers[layer].to_bytes()[1:]

        if route_key == (XapSubsystem.KEYBOARD, KeyboardRoute.SET_RGB_LAYER):
            cfg = RgbLayerConfig.from_bytes(data[0], data[1:])
            self.rgb_layers[cfg.layer] = cfg
            return XapStatus.SUCCESS, bytes((1,))

        if route_key == (XapSubsystem.KEYBOARD, KeyboardRoute.SAVE_RGB_LAYERS):
            self.eeprom_saves += 1
            return XapStatus.SUCCESS, bytes((1,))

        if route_key == (XapSubsystem.KEYBOARD, KeyboardRoute.GET_RGB_OVERLAY_ENABLED):
            return XapStatus.SUCCESS, bytes((1 if self.overlay_enabled else 0,))

        if route_key == (XapSubsystem.KEYBOARD, KeyboardRoute.SET_RGB_OVERLAY_ENABLED):
            self.overlay_enabled = bool(data[0])
            return XapStatus.SUCCESS, bytes((1,))

        if route_key == (XapSubsystem.KEYBOARD, KeyboardRoute.GET_RGB_OVERLAY_LAYER_ENABLE):
            return XapStatus.SUCCESS, bytes((1 if self.layer_enables[data[0]] else 0,))

        if route_key == (XapSubsystem.KEYBOARD, KeyboardRoute.SET_RGB_OVERLAY_LAYER_ENABLE):
            self.layer_enables[data[0]] = bool(data[1])
            return XapStatus.SUCCESS, bytes((1,))

        if route_key == (XapSubsystem.KEYBOARD, KeyboardRoute.GET_RGB_OVERLAY_LED):
            return XapStatus.SUCCESS, self.overlay_pixels[data[0]][data[1]].to_bytes()

        if route_key == (XapSubsystem.KEYBOARD, KeyboardRoute.SET_RGB_OVERLAY_LED):
            self.overlay_pixels[data[0]][data[1]] = RgbaPixel.from_bytes(data[2:6])
            return XapStatus.SUCCESS, bytes((1,))

        if route_key == (XapSubsystem.KEYBOARD, KeyboardRoute.GET_MULTIPLE_RGB_OVERLAY_LEDS):
            if len(data) != OVERLAY_GET_MULTI_BYTES:
                return XapStatus.FAILED, b""
            layer, count = data[0], data[1]
            if layer >= OVERLAY_LAYER_COUNT or not 1 <= count <= OVERLAY_MAX_LEDS_PER_PACKET:
                return XapStatus.FAILED, b""
            out = bytearray(OVERLAY_MAX_LEDS_PER_PACKET * 4)
            for slot in range(count):
                idx = data[2 + slot]
                out[slot * 4 : (slot + 1) * 4] = self.overlay_pixels[layer][idx].to_bytes()
            return XapStatus.SUCCESS, bytes(out)

        if route_key == (XapSubsystem.KEYBOARD, KeyboardRoute.SET_MULTIPLE_RGB_OVERLAY_LEDS):
            if len(data) != OVERLAY_SET_MULTI_BYTES:
                return XapStatus.FAILED, b""
            layer, count = data[0], data[1]
            if layer >= OVERLAY_LAYER_COUNT or not 1 <= count <= OVERLAY_MAX_LEDS_PER_PACKET:
                return XapStatus.FAILED, b""
            for slot in range(count):
                idx = data[2 + slot]
                px = RgbaPixel.from_bytes(data[13 + slot * 4 : 17 + slot * 4])
                self.overlay_pixels[layer][idx] = px
            return XapStatus.SUCCESS, bytes((1,))

        if route_key == (XapSubsystem.KEYBOARD, KeyboardRoute.SAVE_RGB_OVERLAY):
            self.eeprom_saves += 1
            return XapStatus.SUCCESS, bytes((1,))

        if route_key == (XapSubsystem.LIGHTING, 0x04, RgbMatrixRoute.GET_CONFIG):
            return XapStatus.SUCCESS, self.rgb_matrix.to_bytes()

        if route_key == (XapSubsystem.LIGHTING, 0x04, RgbMatrixRoute.SET_CONFIG):
            self.rgb_matrix = RgbMatrixConfig.from_bytes(data)
            return XapStatus.SUCCESS, bytes((1,))

        if route_key == (XapSubsystem.LIGHTING, 0x04, RgbMatrixRoute.SAVE):
            self.eeprom_saves += 1
            return XapStatus.SUCCESS, bytes((1,))

        return XapStatus.FAILED, b""


class TestXapHidModelsAndPackets(unittest.TestCase):
    def test_rgba_pixel_bounds_and_bytes(self) -> None:
        px = RgbaPixel(255, 128, 0, 255)
        self.assertEqual(px.to_bytes(), b"\xff\x80\x00\xff")
        self.assertEqual(RgbaPixel.from_bytes(px.to_bytes()), px)
        self.assertEqual(RgbaPixel.transparent(), RgbaPixel(0, 0, 0, 0))
        with self.assertRaises(ValueError):
            RgbaPixel(-1, 0, 0, 255)
        with self.assertRaises(ValueError):
            RgbaPixel(0, 256, 0, 255)
        with self.assertRaises(ValueError):
            RgbaPixel.from_bytes(b"\x01\x02\x03")

    def test_rgb_configs_clamp_max_val(self) -> None:
        mat = RgbMatrixConfig(enable=True, mode=4, hue=10, sat=250, val=255, speed=100, flags=255)
        raw_mat = mat.to_bytes()
        self.assertEqual(len(raw_mat), 7)
        self.assertEqual(raw_mat[4], RGB_MATRIX_MAX_VAL)
        self.assertEqual(RgbMatrixConfig.from_bytes(raw_mat).val, RGB_MATRIX_MAX_VAL)

        lay = RgbLayerConfig(layer=2, enable=True, mode=1, hue=20, sat=255, val=240)
        raw_lay = lay.to_bytes()
        self.assertEqual(len(raw_lay), 6)
        self.assertEqual(raw_lay[5], RGB_MATRIX_MAX_VAL)
        parsed = RgbLayerConfig.from_bytes(2, raw_lay[1:])
        self.assertEqual(parsed.layer, 2)
        self.assertTrue(parsed.enable)
        self.assertEqual(parsed.val, RGB_MATRIX_MAX_VAL)

    def test_geometry_constants_match_tkl(self) -> None:
        self.assertEqual(LED_COUNT, 119)
        self.assertEqual(KEY_LED_COUNT, 87)
        self.assertEqual(UNDERGLOW_LED_COUNT, 32)
        self.assertEqual(len(KEY_LED_INDEX), KEY_LED_COUNT)
        self.assertEqual(set(KEY_LED_INDEX.values()), set(range(KEY_LED_COUNT)))
        self.assertEqual(LED_REGIONS["all"], tuple(range(LED_COUNT)))
        self.assertEqual(
            set(LED_REGIONS["underglow"]),
            set(LED_REGIONS["underglow_front"])
            | set(LED_REGIONS["underglow_left"])
            | set(LED_REGIONS["underglow_back"])
            | set(LED_REGIONS["underglow_right"]),
        )

    def test_pack_get_multiple_overlay_leds_fixed_13b(self) -> None:
        pkt = pack_get_multiple_overlay_leds(3, [0, 35, 118])
        self.assertEqual(len(pkt), OVERLAY_GET_MULTI_BYTES)
        self.assertEqual(pkt[0], 3)
        self.assertEqual(pkt[1], 3)
        self.assertEqual(list(pkt[2:5]), [0, 35, 118])
        self.assertEqual(pkt[5:], b"\x00" * 8)

        with self.assertRaises(ValueError):
            pack_get_multiple_overlay_leds(0, [])
        with self.assertRaises(ValueError):
            pack_get_multiple_overlay_leds(0, list(range(12)))
        with self.assertRaises(ValueError):
            pack_get_multiple_overlay_leds(8, [0])
        with self.assertRaises(ValueError):
            pack_get_multiple_overlay_leds(0, [LED_COUNT])

    def test_pack_set_multiple_overlay_leds_57b_chunks(self) -> None:
        updates = [(i, RgbaPixel(i, 255 - i, (i * 3) % 256, 255)) for i in range(LED_COUNT)]
        packets = pack_set_multiple_overlay_leds(0, updates)
        self.assertEqual(len(packets), 11)
        for p_idx, pkt in enumerate(packets):
            self.assertEqual(len(pkt), OVERLAY_SET_MULTI_BYTES)
            expected_count = 9 if p_idx == 10 else OVERLAY_MAX_LEDS_PER_PACKET
            self.assertEqual(pkt[0], 0)
            self.assertEqual(pkt[1], expected_count)
        self.assertEqual(packets[0][2], 0)
        self.assertEqual(packets[0][13:17], updates[0][1].to_bytes())
        self.assertEqual(packets[-1][2 + 8], 118)
        self.assertEqual(packets[-1][13 + 8 * 4 : 17 + 8 * 4], updates[118][1].to_bytes())

    def test_power_budget_scaling(self) -> None:
        transparent = [RgbaPixel.transparent() for _ in range(LED_COUNT)]
        self.assertEqual(compute_frame_power_ratio(transparent), 0.0)

        full_white = [RgbaPixel(255, 255, 255, 255) for _ in range(LED_COUNT)]
        self.assertAlmostEqual(compute_frame_power_ratio(full_white), 1.0, places=5)
        scaled, factor = scale_pixels_for_budget(full_white, 70)
        self.assertLess(factor, 0.71)
        self.assertLessEqual(compute_frame_power_ratio(scaled), 0.705)
        self.assertTrue(all(px.a == 255 for px in scaled))

    def test_format_qmk_version(self) -> None:
        self.assertEqual(format_qmk_version(bytes((0x17, 0x00, 0x25, 0x00))), "0.25.17")
        self.assertEqual(format_qmk_version(bytes((0x00, 0x00, 0x03, 0x00))), "0.3.0")


class TestCtrlV2XapClient(unittest.TestCase):
    def setUp(self) -> None:
        self.transport = FakeXapTransport()
        self.client = CtrlV2XapClient(transport=self.transport)

    def test_basic_queries(self) -> None:
        self.assertEqual(self.client.get_qmk_version(), "0.25.17")
        self.assertEqual(self.client.get_xap_version(), "0.3.0")
        self.assertTrue(self.client.supports_rgb_overlay())
        self.assertEqual(self.client.get_layer_count(), 8)
        self.assertEqual(self.client.get_rgb_matrix_config().val, 191)

    def test_overlay_frame_diff_and_ram_safety(self) -> None:
        frame1 = [RgbaPixel(10, 20, 30, 255) for _ in range(LED_COUNT)]
        sent1 = self.client.set_overlay_frame(0, frame1, auto_enable=True)
        self.assertEqual(sent1, 11)
        self.assertEqual(self.transport.eeprom_saves, 0)
        self.assertTrue(self.client.get_rgb_overlay_enabled())
        self.assertTrue(self.client.get_rgb_overlay_layer_enable(0))
        self.assertEqual(self.client.get_all_rgb_overlay_leds(0), frame1)

        # Diff update: solamente 3 LEDs modificados -> 1 trama XAP
        frame2 = list(frame1)
        frame2[0] = RgbaPixel(255, 255, 255, 255)
        frame2[35] = RgbaPixel(0, 255, 255, 255)
        frame2[118] = RgbaPixel(255, 80, 0, 255)
        self.transport.calls.clear()
        sent2 = self.client.set_overlay_frame(0, frame2, previous=frame1, auto_enable=False)
        self.assertEqual(sent2, 1)
        multi_calls = [
            c
            for c in self.transport.calls
            if c[0] == (XapSubsystem.KEYBOARD, KeyboardRoute.SET_MULTIPLE_RGB_OVERLAY_LEDS)
        ]
        self.assertEqual(len(multi_calls), 1)
        self.assertEqual(multi_calls[0][1][1], 3)
        self.assertEqual(self.transport.eeprom_saves, 0)

    def test_snapshot_and_restore(self) -> None:
        initial_pixel = RgbaPixel(12, 34, 56, 200)
        self.transport.overlay_enabled = False
        self.transport.layer_enables[0] = False
        self.transport.overlay_pixels[0][0] = initial_pixel

        snap = self.client.snapshot_overlay((0,))
        self.client.set_overlay_frame(
            0,
            {0: RgbaPixel(255, 0, 0, 255), 50: RgbaPixel(0, 255, 0, 255)},
            auto_enable=True,
        )
        self.assertTrue(self.transport.overlay_enabled)
        self.assertTrue(self.transport.layer_enables[0])

        self.client.restore_overlay(snap)
        self.assertFalse(self.transport.overlay_enabled)
        self.assertFalse(self.transport.layer_enables[0])
        self.assertEqual(self.client.get_rgb_overlay_led(0, 0), initial_pixel)
        self.assertEqual(self.client.get_rgb_overlay_led(0, 50), RgbaPixel.transparent())
        self.assertEqual(self.transport.eeprom_saves, 0)

    def test_error_handling_status_and_short_payload(self) -> None:
        self.transport.fail_next_route = (
            (XapSubsystem.KEYBOARD, KeyboardRoute.CAPABILITIES),
            XapStatus.ERROR_SECURE,
        )
        with self.assertRaises(XapCommandError):
            self.client.get_keyboard_capabilities()

        self.transport.truncate_next = True
        with self.assertRaises(XapHidError):
            self.client.get_keyboard_capabilities()


if __name__ == "__main__":
    unittest.main()
