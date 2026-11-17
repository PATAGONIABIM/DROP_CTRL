"""Pruebas unitarias del motor puro de animaciones (Task 1)."""

from __future__ import annotations

import json
from pathlib import Path
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from typing import Any
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
if str(PROJECT_ROOT / "tests") not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT / "tests"))

from src.animations import (  # noqa: E402
    ANIMATIONS_FILENAME,
    LED_COORDINATES,
    AnimationEngine,
    AnimationTrack,
    TouchPulseEvent,
    VolumeSample,
    blend_animation_pixel,
    built_in_animation_presets,
    eval_color_shift,
    interpolate_rgba,
    load_animations_store,
    resolve_target_leds,
    save_animations_store,
)
from src.compositor import (  # noqa: E402
    FrameCompositor,
    blend_additive,
    compute_frame_power_ratio,
    normalize_rule_animation_spec,
)
from src.monitors.process_monitor import (  # noqa: E402
    ActionDialogInfo,
    ProcessAlertRule,
    ProcessMonitor,
    RunningProcessInfo,
    load_process_alerts_store,
    save_process_alerts_store,
)
from src.monitors.raw_input import (  # noqa: E402
    HID_USAGE_CONSUMER_MUTE,
    HID_USAGE_CONSUMER_VOLUME_DOWN,
    HID_USAGE_CONSUMER_VOLUME_UP,
    HID_USAGE_PAGE_CONSUMER,
    RI_KEY_BREAK,
    RI_KEY_E0,
    RI_KEY_E1,
    VK_VOLUME_DOWN,
    VK_VOLUME_MUTE,
    VK_VOLUME_UP,
    DropCtrlRawInputMonitor,
    RawKeyEvent,
    is_drop_ctrl_device_name,
    is_volume_control_vkey,
    map_raw_keyboard_to_led,
)
from src.monitors.audio_monitor import (  # noqa: E402
    AudioVolumeSnapshot,
    WasapiVolumeBackend,
    WindowsAudioMonitor,
)
from src.monitors.usb_watcher import UsbDeviceWatcher  # noqa: E402
from src.monitors.whatsapp_monitor import (  # noqa: E402
    WhatsappMonitorConfig,
    load_whatsapp_config_store,
    save_whatsapp_config_store,
)
from src.monitors.window_monitor import (  # noqa: E402
    WindowRule,
    load_window_profiles_store,
    save_window_profiles_store,
)
from src.bridge_server import BridgeState, CtrlBridgeServer  # noqa: E402
from src.tray import ID_STOP_ANIMATIONS, ID_TOGGLE_TOUCH_REACTIVE, Win32TrayIcon  # noqa: E402
from src.xap_hid import (  # noqa: E402
    KEY_LED_COUNT,
    KEY_LED_INDEX,
    LED_COUNT,
    LED_REGIONS,
    OVERLAY_LAYER_COUNT,
    CtrlV2XapClient,
    RgbaPixel,
    XapDisconnectedError,
)
from test_xap_hid import FakeXapTransport  # noqa: E402


class _FakeAudioBackend:
    """Backend simulado de audio para pruebas deterministas y reutilizacion."""

    def __init__(self) -> None:
        self.calls = 0
        self.level = 0.20
        self.muted = False
        self.fail_once = False
        self.close_calls = 0

    def read_volume(self) -> tuple[float, bool]:
        self.calls += 1
        if self.fail_once:
            self.fail_once = False
            raise OSError("Device invalidated")
        return self.level, self.muted

    def close(self) -> None:
        self.close_calls += 1


class TestAnimationEngineMathAndModels(unittest.TestCase):
    def test_track_validation_targets_and_presets(self) -> None:
        t_single = AnimationTrack(
            id="esc_pulse",
            name="ESC Pulse",
            scope="compositor_layer",
            scope_id="base",
            target_mode="single_key",
            leds=[0],
            effect="fade_in_out",
            params={"color": [0, 220, 255, 255], "period_ms": 1000},
        )
        self.assertEqual(t_single.resolved_leds(), [0])

        t_body = AnimationTrack(
            id="body_glow",
            name="Cuerpo",
            scope="compositor_layer",
            scope_id="base",
            target_mode="chassis_all",
            leds=[],
            effect="fade_in_out",
        )
        self.assertEqual(t_body.resolved_leds(), list(LED_REGIONS["underglow"]))

        t_all = AnimationTrack(
            id="all_keys_wave",
            name="Todas",
            scope="hardware_layer",
            scope_id="1",
            target_mode="all_keys",
            leds=[],
            effect="color_shift",
        )
        self.assertEqual(len(t_all.resolved_leds()), KEY_LED_COUNT)

        presets = built_in_animation_presets()
        self.assertIn("volume_f1_f12_osd", presets)
        self.assertEqual(presets["volume_f1_f12_osd"]["leds"], list(LED_REGIONS["f_row"]))

    def test_fade_in_out_and_on_off_finite_repeat(self) -> None:
        engine = AnimationEngine()
        track_on_off = AnimationTrack(
            id="blink_twice",
            name="Alert Blink",
            scope="alert_rule",
            scope_id="alert",
            target_mode="single_key",
            leds=[0],
            effect="on_off",
            params={
                "color_on": [255, 0, 0, 255],
                "color_off": [0, 0, 0, 0],
                "on_ms": 100,
                "off_ms": 100,
                "edge_ms": 0,
                "repeat_count": 2,
            },
        )
        engine.upsert_track(track_on_off, start_time=10.0)
        f_on = engine.evaluate_track_pixels(track_on_off, now_mono=10.05)
        f_off = engine.evaluate_track_pixels(track_on_off, now_mono=10.15)
        f_done = engine.evaluate_track_pixels(track_on_off, now_mono=10.45)
        self.assertEqual(f_on[0], RgbaPixel(255, 0, 0, 255))
        self.assertEqual(f_off[0].a, 0)
        self.assertEqual(f_done[0].a, 0)

    def test_volume_meter_f1_f12_bar_and_color_shift_osd(self) -> None:
        engine = AnimationEngine()
        preset = built_in_animation_presets()["volume_f1_f12_osd"]
        track = AnimationTrack.from_dict(preset)
        engine.upsert_track(track, start_time=1.0)

        # En reposo inicial OSD debe estar transparente (alpha=0)
        engine.update_audio_sample(VolumeSample(level=0.5, muted=False, last_change_mono=0.0))
        idle = engine.evaluate_track_pixels(track, now_mono=10.0)
        self.assertTrue(all(px.a == 0 for px in idle))

        # Cambio de volumen (ej. Fn+PgUp) -> aparece F1..F12 con color bajo -> alto
        engine.update_audio_sample(VolumeSample(level=0.25, muted=False, last_change_mono=10.0))
        low_frame = engine.evaluate_track_pixels(track, now_mono=10.15)
        self.assertGreater(low_frame[1].a, 200)   # F1 encendido
        self.assertEqual(low_frame[12].a, 0)      # F12 apagado a 25%

        engine.update_audio_sample(VolumeSample(level=1.0, muted=False, last_change_mono=10.2))
        high_frame = engine.evaluate_track_pixels(track, now_mono=10.35)
        self.assertGreater(high_frame[12].a, 200) # F12 encendido a 100%
        self.assertGreater(high_frame[1].r, low_frame[1].r) # Color cambia al subir

        # Despues de hold_ms + fade_out_ms regresa a transparente
        expired = engine.evaluate_track_pixels(track, now_mono=15.0)
        self.assertTrue(all(px.a == 0 for px in expired))

    def test_touch_reactive_ripple_and_persistence_roundtrip(self) -> None:
        engine = AnimationEngine()
        ripple = AnimationTrack(
            id="ripple_all",
            name="Ripple Tacto",
            scope="compositor_layer",
            scope_id="base",
            target_mode="region",
            region="all",
            leds=[],
            effect="touch_reactive",
            params={"submode": "ripple", "color": [0, 220, 255, 255], "fade_out_ms": 600},
        )
        engine.upsert_track(ripple, start_time=1.0)
        engine.record_touch(led_index=35, pressed=True, now_mono=2.0)  # W
        active = engine.evaluate_track_pixels(ripple, now_mono=2.05)
        self.assertTrue(any(px.a > 0 for px in active))
        decayed = engine.evaluate_track_pixels(ripple, now_mono=3.2)
        self.assertTrue(all(px.a == 0 for px in decayed))

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            save_animations_store([ripple], touch_reactive_enabled=True, target_fps=30, profiles_dir=root)
            enabled, fps, loaded = load_animations_store(root)
            self.assertTrue(enabled)
            self.assertEqual(fps, 30)
            self.assertEqual(len(loaded), 1)
            self.assertEqual(loaded[0].id, "ripple_all")


class TestAnimationEngineExtended(unittest.TestCase):
    def test_coordinates_cover_all_119_leds_and_target_resolution(self) -> None:
        self.assertEqual(len(LED_COORDINATES), LED_COUNT)
        self.assertEqual(set(LED_COORDINATES.keys()), set(range(LED_COUNT)))

        self.assertEqual(resolve_target_leds("custom_order", [5, 1, 5, 3]), [5, 1, 3])
        self.assertEqual(resolve_target_leds("multi_key", [], region="wasd"), list(LED_REGIONS["wasd"]))
        with self.assertRaises(ValueError):
            resolve_target_leds("single_key", [LED_COUNT])
        with self.assertRaises(ValueError):
            resolve_target_leds("region", [], region="nonexistent_zone")

    def test_scope_normalization_hex_colors_and_blend_modes(self) -> None:
        l0_norm = AnimationTrack(
            id="hw_l0",
            name="HW L0",
            scope="hardware_layer",
            scope_id="L0",
            target_mode="single_key",
            leds=[0],
            effect="fade_in_out",
            params={"color": "#00dcff", "once": True, "fade_in_ms": 100, "hold_ms": 100, "fade_out_ms": 100},
        )
        self.assertEqual(l0_norm.scope, "compositor_layer")
        self.assertEqual(l0_norm.scope_id, "base")
        self.assertEqual(l0_norm.params["color"], [0, 220, 255, 255])

        l5_norm = AnimationTrack(
            id="hw_l5",
            name="HW L5",
            scope="hardware_layer",
            scope_id="l5",
            target_mode="single_key",
            leds=[1],
            effect="fade_in_out",
        )
        self.assertEqual(l5_norm.scope, "hardware_layer")
        self.assertEqual(l5_norm.scope_id, "5")

        bottom = RgbaPixel(20, 40, 80, 255)
        top = RgbaPixel(100, 100, 100, 128)
        alpha_blended = blend_animation_pixel(bottom, top, "alpha")
        add_blended = blend_animation_pixel(bottom, top, "additive")
        self.assertGreater(add_blended.r, alpha_blended.r)
        self.assertEqual(interpolate_rgba([[0, 0, 0, 255], [200, 100, 50, 255]], 0.5), RgbaPixel(100, 50, 25, 255))

    def test_fade_once_color_shift_touch_modes_and_evaluate_targets(self) -> None:
        engine = AnimationEngine()

        fade_once = AnimationTrack(
            id="once_fx",
            name="Once",
            scope="compositor_layer",
            scope_id="base",
            target_mode="single_key",
            leds=[0],
            effect="fade_in_out",
            priority=5,
            params={"color": [0, 200, 255, 255], "once": True, "fade_in_ms": 100, "hold_ms": 100, "fade_out_ms": 100},
        )
        engine.upsert_track(fade_once, start_time=0.0)
        self.assertGreater(engine.evaluate_track_pixels(fade_once, now_mono=0.15)[0].a, 250)
        self.assertEqual(engine.evaluate_track_pixels(fade_once, now_mono=0.35)[0].a, 0)

        wave = AnimationTrack(
            id="wave_keys",
            name="Wave",
            scope="compositor_layer",
            scope_id="base",
            target_mode="custom_order",
            leds=[1, 6, 12],
            effect="color_shift",
            priority=20,
            blend_mode="additive",
            params={
                "submode": "spatial_wave",
                "axis": "order",
                "colors": [[255, 0, 0, 255], [0, 0, 255, 255]],
                "period_ms": 1000,
            },
        )
        engine.upsert_track(wave, start_time=0.0)
        wave_px = engine.evaluate_track_pixels(wave, now_mono=0.1)
        self.assertNotEqual(wave_px[1], wave_px[6])

        spec = AnimationTrack(
            id="spec_l2",
            name="Spectrum",
            scope="hardware_layer",
            scope_id="l2",
            target_mode="single_key",
            leds=[2],
            effect="color_shift",
            params={"submode": "spectrum", "period_ms": 1000},
        )
        engine.upsert_track(spec, start_time=0.0)
        spec_px = engine.evaluate_track_pixels(spec, now_mono=0.0)
        self.assertEqual(spec_px[2], RgbaPixel(255, 0, 0, 255))

        burst = AnimationTrack(
            id="chassis_burst",
            name="Burst",
            scope="compositor_layer",
            scope_id="base",
            target_mode="chassis_all",
            leds=[],
            effect="touch_reactive",
            priority=15,
            params={"submode": "target_burst", "color": [255, 180, 0, 255], "fade_out_ms": 400},
        )
        engine.upsert_track(burst, start_time=0.0)
        self.assertTrue(engine.has_touch_tracks())
        self.assertTrue(engine.has_continuous_work(now_mono=0.1))  # wave is continuous
        engine.record_touch(led_index=35, pressed=True, now_mono=1.0)
        burst_px = engine.evaluate_track_pixels(burst, now_mono=1.1)
        self.assertTrue(all(burst_px[i].a > 0 for i in LED_REGIONS["underglow"]))

        targets = engine.evaluate_targets(now_mono=1.1)
        self.assertIn(("compositor_layer", "base"), targets)
        self.assertIn(("hardware_layer", "2"), targets)
        base_entries = targets[("compositor_layer", "base")]
        self.assertEqual([prio for prio, _, _ in base_entries], [15, 20])
        self.assertEqual(base_entries[1][1], "additive")

    def test_volume_variants_on_off_edge_and_default_store(self) -> None:
        engine = AnimationEngine()
        vol_grad = AnimationTrack(
            id="vol_grad",
            name="Vol Grad",
            scope="compositor_layer",
            scope_id="base",
            target_mode="region",
            region="f_row",
            effect="volume_meter",
            params={
                "submode": "bar_gradient",
                "display_mode": "always",
                "colors": [[0, 255, 0, 255], [255, 0, 0, 255]],
                "mute_color": [255, 20, 20, 255],
            },
        )
        engine.upsert_track(vol_grad, start_time=0.0)
        self.assertTrue(engine.has_volume_tracks())
        self.assertTrue(engine.has_continuous_work(now_mono=5.0))
        engine.update_audio_sample(VolumeSample(level=0.5, muted=False, last_change_mono=1.0))
        grad_px = engine.evaluate_track_pixels(vol_grad, now_mono=5.0)
        self.assertGreater(grad_px[1].g, grad_px[1].r)
        self.assertEqual(grad_px[12].a, 0)

        engine.update_audio_sample(VolumeSample(level=0.5, muted=True, last_change_mono=5.0))
        muted_px = engine.evaluate_track_pixels(vol_grad, now_mono=5.1)
        self.assertEqual(muted_px[1], RgbaPixel(255, 20, 20, 255))

        # Suavizado sub-pixel en LED frontera: 0.29 * 12 = 3.48 -> F1..F3=255, F4~122, F5=0
        engine.update_audio_sample(VolumeSample(level=0.29, muted=False, last_change_mono=5.0))
        sub_px = engine.evaluate_track_pixels(vol_grad, now_mono=5.1)
        self.assertEqual(sub_px[3].a, 255)
        self.assertTrue(100 <= sub_px[4].a <= 145)
        self.assertEqual(sub_px[5].a, 0)

        vol_uniform = AnimationTrack(
            id="vol_uni",
            name="Vol Uniform",
            scope="compositor_layer",
            scope_id="base",
            target_mode="region",
            region="f_row",
            effect="volume_meter",
            params={"submode": "uniform_color_shift", "display_mode": "always"},
        )
        uni_px = engine.evaluate_track_pixels(vol_uniform, now_mono=5.1)
        self.assertEqual(uni_px[1], uni_px[12])
        self.assertEqual(uni_px[1].a, 255)

        blink_edge = AnimationTrack(
            id="blink_edge",
            name="Blink Edge",
            scope="alert_rule",
            scope_id="alert",
            target_mode="single_key",
            leds=[0],
            effect="on_off",
            params={"color_on": [200, 0, 0, 200], "color_off": [0, 0, 0, 0], "on_ms": 100, "off_ms": 100, "edge_ms": 50},
        )
        engine.upsert_ephemeral_track(blink_edge, start_time=0.0)
        mid_edge = engine.evaluate_track_pixels(blink_edge, now_mono=0.025)
        self.assertTrue(75 <= mid_edge[0].a <= 125)
        self.assertTrue(engine.remove_ephemeral_track("blink_edge"))

        key_fade = AnimationTrack(
            id="wasd_fade",
            name="WASD Key Fade",
            scope="compositor_layer",
            scope_id="base",
            target_mode="region",
            region="wasd",
            effect="touch_reactive",
            params={"submode": "key_fade", "color": "#00dcff", "fade_out_ms": 400},
        )
        engine.upsert_track(key_fade, start_time=0.0)
        engine.record_touch(35, pressed=True, now_mono=1.0)  # W in WASD
        engine.record_touch(0, pressed=True, now_mono=1.0)   # ESC outside WASD
        kf_px = engine.evaluate_track_pixels(key_fade, now_mono=1.1)
        self.assertGreater(kf_px[35].a, 150)
        self.assertEqual(kf_px[0].a, 0)

        # None-tolerant from_dict and all built-in presets roundtrip cleanly
        minimal = AnimationTrack.from_dict({"id": "m1", "name": None, "region": None, "leds": None, "target_mode": "all_keys"})
        self.assertEqual(minimal.id, "m1")
        for preset in built_in_animation_presets().values():
            parsed = AnimationTrack.from_dict(preset)
            self.assertEqual(parsed.id, preset["id"])

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            enabled, fps, tracks = load_animations_store(root)
            self.assertTrue(enabled)
            self.assertEqual(fps, 30)
            self.assertEqual(tracks, [])
            out_path = save_animations_store([vol_grad], touch_reactive_enabled=False, target_fps=45, profiles_dir=root)
            self.assertEqual(out_path.name, ANIMATIONS_FILENAME)
            enabled2, fps2, tracks2 = load_animations_store(root)
            self.assertFalse(enabled2)
            self.assertEqual(fps2, 45)
            self.assertEqual(len(tracks2), 1)

    def test_fade_continuous_color_shift_axes_and_reverse_wave_direction(self) -> None:
        engine = AnimationEngine()
        # Continuous fade_in_out with min_alpha and finite repeat_count
        breath = AnimationTrack(
            id="breath_rep",
            name="Breath",
            scope="compositor_layer",
            scope_id="base",
            target_mode="single_key",
            leds=[0],
            effect="fade_in_out",
            params={
                "color": [0, 200, 255, 255],
                "min_alpha": 40,
                "period_ms": 1000,
                "curve": "ease_in_out",
                "once": False,
                "repeat_count": 2,
            },
        )
        engine.upsert_track(breath, start_time=0.0)
        self.assertEqual(engine.evaluate_track_pixels(breath, now_mono=0.0)[0].a, 40)
        self.assertEqual(engine.evaluate_track_pixels(breath, now_mono=0.5)[0].a, 255)
        self.assertTrue(engine.has_continuous_work(now_mono=1.5))
        self.assertEqual(engine.evaluate_track_pixels(breath, now_mono=2.1)[0].a, 0)
        self.assertFalse(engine.has_continuous_work(now_mono=2.1))

        # sync_palette with repeat_count > 0
        sync_track = AnimationTrack(
            id="sync_pal",
            name="Sync",
            scope="compositor_layer",
            scope_id="base",
            target_mode="single_key",
            leds=[1],
            effect="color_shift",
            params={
                "submode": "sync_palette",
                "colors": [[255, 0, 0, 255], [0, 0, 255, 255]],
                "period_ms": 1000,
                "repeat_count": 1,
            },
        )
        engine.upsert_track(sync_track, start_time=0.0)
        self.assertEqual(engine.evaluate_track_pixels(sync_track, now_mono=0.0)[1], RgbaPixel(255, 0, 0, 255))
        self.assertEqual(engine.evaluate_track_pixels(sync_track, now_mono=0.5)[1], RgbaPixel(0, 0, 255, 255))
        self.assertEqual(engine.evaluate_track_pixels(sync_track, now_mono=1.1)[1].a, 0)

        # Spatial wave propagation: LED 99 (qx=0, left), LED 95 (qx=75), LED 90 (qx=167), LED 87 (qx=224, right)
        fwd_wave = AnimationTrack(
            id="fwd_wave",
            name="Forward Wave",
            scope="compositor_layer",
            scope_id="base",
            target_mode="custom_order",
            leds=[99, 95, 90, 87],
            effect="color_shift",
            params={
                "submode": "spatial_wave",
                "axis": "x",
                "colors": [[255, 0, 0, 255], [0, 0, 255, 255]],
                "period_ms": 1000,
                "wave_cycles": 1.0,
                "reverse": False,
            },
        )
        rev_wave = AnimationTrack(
            id="rev_wave",
            name="Reverse Wave",
            scope="compositor_layer",
            scope_id="base",
            target_mode="custom_order",
            leds=[99, 95, 90, 87],
            effect="color_shift",
            params={
                "submode": "spatial_wave",
                "axis": "x",
                "colors": [[255, 0, 0, 255], [0, 0, 255, 255]],
                "period_ms": 1000,
                "wave_cycles": 1.0,
                "reverse": True,
            },
        )
        engine.upsert_track(fwd_wave, start_time=0.0)
        engine.upsert_track(rev_wave, start_time=0.0)
        # Forward: red peak (local_phase~0) moves left->right (qx=75 at t=0.33s -> qx=167 at t=0.75s)
        f_early = engine.evaluate_track_pixels(fwd_wave, now_mono=0.33)
        f_late = engine.evaluate_track_pixels(fwd_wave, now_mono=0.75)
        self.assertGreater(f_early[95].r, f_early[90].r)
        self.assertGreater(f_late[90].r, f_late[95].r)
        # Reverse: red peak moves right->left (qx=167 at t=0.25s -> qx=75 at t=0.67s)
        r_early = engine.evaluate_track_pixels(rev_wave, now_mono=0.25)
        r_late = engine.evaluate_track_pixels(rev_wave, now_mono=0.67)
        self.assertGreater(r_early[90].r, r_early[95].r)
        self.assertGreater(r_late[95].r, r_late[90].r)

        # Verify rtl, y, radial spatial axes produce distinct outputs across geometry
        for axis in ("rtl", "y", "radial"):
            ax_track = AnimationTrack(
                id=f"ax_{axis}",
                name=axis,
                scope="compositor_layer",
                scope_id="base",
                target_mode="region",
                region="all",
                effect="color_shift",
                params={"submode": "spatial_wave", "axis": axis, "period_ms": 1000},
            )
            px = engine.evaluate_track_pixels(ax_track, now_mono=0.2)
            self.assertNotEqual(px[0], px[87])

    def test_engine_lifecycle_touch_edges_and_identity_resolution(self) -> None:
        engine = AnimationEngine()
        touch_track = AnimationTrack(
            id="t_touch",
            name="Touch",
            scope="compositor_layer",
            scope_id="base",
            target_mode="region",
            region="all",
            effect="touch_reactive",
            params={"submode": "key_fade", "fade_out_ms": 200},
        )
        engine.upsert_track(touch_track, start_time=0.0)
        # Idle touch track does not keep continuous work active
        self.assertFalse(engine.has_continuous_work(now_mono=1.0))

        # Key release (pressed=False) does not trigger a pulse
        self.assertFalse(engine.record_touch(35, pressed=False, now_mono=1.0))
        self.assertFalse(engine.has_continuous_work(now_mono=1.0))

        # Key press activates touch work, then decays back to idle
        self.assertTrue(engine.record_touch(35, pressed=True, now_mono=1.0))
        self.assertTrue(engine.has_continuous_work(now_mono=1.05))
        self.assertFalse(engine.has_continuous_work(now_mono=1.3))

        # set_touch_reactive_enabled(False) clears and suppresses touches
        self.assertTrue(engine.record_touch(35, pressed=True, now_mono=2.0))
        engine.set_touch_reactive_enabled(False)
        self.assertFalse(engine.has_continuous_work(now_mono=2.05))
        self.assertFalse(engine.record_touch(35, pressed=True, now_mono=2.1))

        # set_track_enabled restarts timer cleanly on re-enable
        blink = AnimationTrack(
            id="t_blink",
            name="Blink",
            scope="compositor_layer",
            scope_id="base",
            target_mode="single_key",
            leds=[0],
            effect="on_off",
            params={"on_ms": 100, "off_ms": 100, "repeat_count": 1},
        )
        engine.upsert_track(blink, start_time=0.0)
        self.assertTrue(engine.has_continuous_work(now_mono=0.1))
        self.assertFalse(engine.has_continuous_work(now_mono=0.3))
        self.assertTrue(engine.set_track_enabled("t_blink", False))
        self.assertFalse(engine.has_continuous_work(now_mono=0.3))
        self.assertTrue(engine.set_track_enabled("t_blink", True, now_mono=5.0))
        self.assertTrue(engine.has_continuous_work(now_mono=5.05))

        # Identity check in _resolve_start_time distinguishes persistent vs ephemeral with same id
        p_same = AnimationTrack(
            id="shared_id",
            name="P",
            scope="compositor_layer",
            scope_id="base",
            target_mode="single_key",
            leds=[0],
            effect="on_off",
            params={"on_ms": 100, "off_ms": 100, "repeat_count": 1},
        )
        e_same = AnimationTrack(
            id="shared_id",
            name="E",
            scope="alert_rule",
            scope_id="alert",
            target_mode="single_key",
            leds=[0],
            effect="on_off",
            params={"on_ms": 100, "off_ms": 100, "repeat_count": 1},
        )
        engine.upsert_track(p_same, start_time=0.0)
        engine.upsert_ephemeral_track(e_same, start_time=10.0)
        self.assertEqual(engine.evaluate_track_pixels(p_same, now_mono=10.05)[0].a, 0)
        self.assertEqual(engine.evaluate_track_pixels(e_same, now_mono=10.05)[0].a, 255)

        # replace_persistent_tracks, clear_ephemeral_tracks, clear_tracks
        engine.replace_persistent_tracks([blink], now_mono=20.0)
        self.assertEqual([t.id for t in engine.list_tracks()], ["t_blink"])
        self.assertEqual([t.id for t in engine.list_tracks(include_ephemeral=True)], ["t_blink", "shared_id"])
        engine.clear_ephemeral_tracks()
        self.assertEqual([t.id for t in engine.list_tracks(include_ephemeral=True)], ["t_blink"])
        engine.clear_tracks()
        self.assertEqual(engine.list_tracks(include_ephemeral=True), [])

    def test_validation_null_params_bool_nan_signed_hex_and_corrupt_store(self) -> None:
        # JSON null optional params fall back to defaults safely
        null_fade = AnimationTrack.from_dict(
            {
                "id": "null_fade",
                "effect": "fade_in_out",
                "target_mode": "single_key",
                "leds": [0],
                "params": {
                    "color": None,
                    "color_b": None,
                    "curve": None,
                    "min_alpha": None,
                    "period_ms": None,
                    "once": None,
                    "fade_in_ms": None,
                    "hold_ms": None,
                    "fade_out_ms": None,
                    "repeat_count": None,
                },
            }
        )
        self.assertEqual(null_fade.params["curve"], "sine")
        self.assertEqual(null_fade.params["min_alpha"], 0)

        null_shift = AnimationTrack.from_dict(
            {
                "id": "null_shift",
                "effect": "color_shift",
                "target_mode": "single_key",
                "leds": [0],
                "params": {
                    "submode": None,
                    "axis": None,
                    "direction": None,
                    "colors": None,
                    "saturation": None,
                    "value": None,
                    "alpha": None,
                    "period_ms": None,
                    "wave_cycles": None,
                    "reverse": None,
                    "spectrum": None,
                    "repeat_count": None,
                },
            }
        )
        self.assertEqual(null_shift.params["submode"], "sync_palette")
        self.assertEqual(null_shift.params["axis"], "x")
        self.assertEqual(null_shift.params["alpha"], 255)

        null_vol = AnimationTrack.from_dict(
            {
                "id": "null_vol",
                "effect": "volume_meter",
                "target_mode": "region",
                "region": "f_row",
                "params": {"submode": None, "mode": None, "display_mode": None, "osd": False},
            }
        )
        self.assertEqual(null_vol.params["submode"], "bar_and_color_shift")
        self.assertEqual(null_vol.params["display_mode"], "always")

        # Reject bools, NaN/inf, and malformed hex colors
        bad_cases = [
            {"id": "b_prio", "target_mode": "all_keys", "priority": True},
            {"id": "b_alpha", "target_mode": "all_keys", "effect": "fade_in_out", "params": {"min_alpha": True}},
            {"id": "b_rep", "target_mode": "all_keys", "effect": "on_off", "params": {"repeat_count": False}},
            {"id": "b_c_alpha", "target_mode": "all_keys", "effect": "color_shift", "params": {"alpha": True}},
            {"id": "nan_per", "target_mode": "all_keys", "effect": "fade_in_out", "params": {"period_ms": float("nan")}},
            {"id": "inf_hold", "target_mode": "all_keys", "effect": "fade_in_out", "params": {"hold_ms": float("inf")}},
            {"id": "nan_sat", "target_mode": "all_keys", "effect": "color_shift", "params": {"saturation": float("nan")}},
            {"id": "signed_hex", "target_mode": "all_keys", "effect": "fade_in_out", "params": {"color": "+1+2+3"}},
            {"id": "multi_hash", "target_mode": "all_keys", "effect": "fade_in_out", "params": {"color": "###00ff00"}},
            {"id": "bool_chan", "target_mode": "all_keys", "effect": "fade_in_out", "params": {"color": [True, 0, 0, 255]}},
        ]
        for payload in bad_cases:
            with self.subTest(case=payload["id"]):
                with self.assertRaises(ValueError):
                    AnimationTrack.from_dict(payload)

        # Malformed store payloads rejected cleanly
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / ANIMATIONS_FILENAME
            for bad_text in ("{not json", "[]", json.dumps({"tracks": "bad"}), json.dumps({"tracks": [123]})):
                target.write_text(bad_text, encoding="utf-8")
                with self.assertRaises(ValueError):
                    load_animations_store(root)

    def test_color_shift_palette_honors_alpha_and_is_track_active(self) -> None:
        # color_shift sync_palette y spatial_wave deben respetar params["alpha"]
        sync_half = AnimationTrack(
            id="cs_sync_half",
            name="Sync Half Alpha",
            scope="compositor_layer",
            scope_id="base",
            target_mode="single_key",
            leds=[0],
            effect="color_shift",
            params={
                "submode": "sync_palette",
                "colors": [[200, 100, 50, 255], [0, 100, 200, 255]],
                "period_ms": 1000,
                "alpha": 128,
            },
        )
        px_half, active_half = eval_color_shift(sync_half, 0.0, 0.0)
        self.assertTrue(active_half)
        self.assertEqual(px_half[0], RgbaPixel(200, 100, 50, 128))

        sync_single = AnimationTrack(
            id="cs_sync_single",
            name="Sync Single Color Alpha",
            scope="compositor_layer",
            scope_id="base",
            target_mode="single_key",
            leds=[0],
            effect="color_shift",
            params={
                "submode": "sync_palette",
                "colors": [[200, 100, 50, 200]],
                "period_ms": 1000,
                "alpha": 128,
            },
        )
        px_single, _ = eval_color_shift(sync_single, 0.0, 0.0)
        self.assertEqual(px_single[0], RgbaPixel(200, 100, 50, 100))

        sync_zero = AnimationTrack(
            id="cs_sync_zero",
            name="Sync Zero Alpha",
            scope="compositor_layer",
            scope_id="base",
            target_mode="single_key",
            leds=[0],
            effect="color_shift",
            params={
                "submode": "sync_palette",
                "colors": [[255, 0, 0, 255], [0, 0, 255, 255]],
                "period_ms": 1000,
                "alpha": 0,
            },
        )
        px_zero, active_zero = eval_color_shift(sync_zero, 0.0, 0.25)
        self.assertTrue(active_zero)
        self.assertEqual(px_zero[0], RgbaPixel.transparent())

        wave_half = AnimationTrack(
            id="cs_wave_half",
            name="Wave Half Alpha",
            scope="compositor_layer",
            scope_id="base",
            target_mode="custom_order",
            leds=[1, 6, 12],
            effect="color_shift",
            params={
                "submode": "spatial_wave",
                "axis": "order",
                "colors": [[255, 0, 0, 255], [0, 0, 255, 255]],
                "period_ms": 1000,
                "alpha": 128,
            },
        )
        wave_px, wave_active = eval_color_shift(wave_half, 0.0, 0.1)
        self.assertTrue(wave_active)
        for idx in (1, 6, 12):
            self.assertEqual(wave_px[idx].a, 128)
        self.assertNotEqual(wave_px[1], wave_px[6])

        wave_zero = AnimationTrack(
            id="cs_wave_zero",
            name="Wave Zero Alpha",
            scope="compositor_layer",
            scope_id="base",
            target_mode="custom_order",
            leds=[1, 6, 12],
            effect="color_shift",
            params={
                "submode": "spatial_wave",
                "axis": "order",
                "colors": [[255, 0, 0, 255], [0, 0, 255, 255]],
                "period_ms": 1000,
                "alpha": 0,
            },
        )
        wave_zero_px, _ = eval_color_shift(wave_zero, 0.0, 0.1)
        for idx in (1, 6, 12):
            self.assertEqual(wave_zero_px[idx].a, 0)

        # AnimationEngine.is_track_active coincide con evaluate_all() en ciclos finitos y persist/ephemeral
        engine = AnimationEngine()
        self.assertFalse(engine.is_track_active("missing", ephemeral=False, now_mono=0.0))
        self.assertFalse(engine.is_track_active("missing", ephemeral=True, now_mono=0.0))

        ephem_blink = AnimationTrack(
            id="shared_finite",
            name="Ephem Blink",
            scope="alert_rule",
            scope_id="alert",
            target_mode="single_key",
            leds=[0],
            effect="on_off",
            params={"on_ms": 100, "off_ms": 100, "repeat_count": 1},
        )
        persist_once = AnimationTrack(
            id="shared_finite",
            name="Persist Once",
            scope="compositor_layer",
            scope_id="base",
            target_mode="single_key",
            leds=[1],
            effect="fade_in_out",
            params={"once": True, "fade_in_ms": 50, "hold_ms": 50, "fade_out_ms": 50},
        )
        engine.upsert_ephemeral_track(ephem_blink, start_time=10.0)
        engine.upsert_track(persist_once, start_time=10.0, ephemeral=False)

        self.assertTrue(engine.is_track_active("shared_finite", ephemeral=True, now_mono=10.05))
        self.assertTrue(engine.is_track_active("shared_finite", ephemeral=True, now_mono=10.15))
        self.assertFalse(engine.is_track_active("shared_finite", ephemeral=True, now_mono=10.25))
        self.assertTrue(engine.is_track_active("shared_finite", ephemeral=False, now_mono=10.10))
        self.assertFalse(engine.is_track_active("shared_finite", ephemeral=False, now_mono=10.20))

        engine.set_track_enabled("shared_finite", False)
        self.assertFalse(engine.is_track_active("shared_finite", ephemeral=False, now_mono=10.05))
        self.assertTrue(engine.is_track_active("shared_finite", ephemeral=True, now_mono=10.05))

    def test_also_fn_layer_projects_to_hardware_l1_and_roundtrips(self) -> None:
        presets = built_in_animation_presets()
        vol_preset = AnimationTrack.from_dict(dict(presets["volume_f1_f12_osd"]))
        self.assertTrue(vol_preset.also_fn_layer)
        self.assertEqual(vol_preset.scope, "compositor_layer")
        self.assertEqual(vol_preset.scope_id, "base")

        roundtrip = AnimationTrack.from_dict(vol_preset.to_dict())
        self.assertTrue(roundtrip.also_fn_layer)
        default_track = AnimationTrack(
            id="plain",
            name="Plain",
            target_mode="single_key",
            leds=[0],
            effect="fade_in_out",
        )
        self.assertFalse(default_track.also_fn_layer)

        engine = AnimationEngine()
        engine.update_audio_sample(VolumeSample(level=0.5, muted=False, last_change_mono=1.0))
        engine.upsert_track(vol_preset, start_time=0.0)
        grouped, active = engine.evaluate_all(now_mono=1.2)
        self.assertTrue(active)
        self.assertIn(("compositor_layer", "base"), grouped)
        self.assertIn(("hardware_layer", "1"), grouped)
        l0_pixels = grouped[("compositor_layer", "base")][0][2]
        l1_pixels = grouped[("hardware_layer", "1")][0][2]
        self.assertEqual(l0_pixels, l1_pixels)
        self.assertGreater(l1_pixels[1].a, 0)
        self.assertGreater(l1_pixels[6].a, 0)


class TestRawInputFilterAndMapping(unittest.TestCase):
    def test_hardware_filter_accepts_only_drop_ctrl(self) -> None:
        self.assertTrue(
            is_drop_ctrl_device_name(r"\\?\HID#VID_359B&PID_0009&MI_00#7&1234&0&0000#{884b96c3}")
        )
        self.assertTrue(
            is_drop_ctrl_device_name(r"\\?\hid#vid_359b&pid_0009&mi_01&col02#7&1234&0&0000#{4d1e55b2}")
        )
        self.assertFalse(
            is_drop_ctrl_device_name(r"\\?\HID#VID_359B&PID_0008&MI_00#7&1234&0&0000#{884b96c3}")
        )
        self.assertFalse(
            is_drop_ctrl_device_name(r"\\?\HID#VID_359B&PID_00091&MI_00#7&1234&0&0000#{884b96c3}")
        )
        self.assertFalse(
            is_drop_ctrl_device_name(r"\\?\HID#VID_046D&PID_C52B&MI_01#7&abcd&0&0000#{884b96c3}")
        )
        self.assertFalse(is_drop_ctrl_device_name(""))

    def test_scancode_mapping_standard_e0_and_volume_vkeys(self) -> None:
        # ESC (scancode 0x01) -> LED 0
        self.assertEqual(map_raw_keyboard_to_led(0x01, 0, 0x1B), 0)
        # W (scancode 0x11) -> LED 35
        self.assertEqual(map_raw_keyboard_to_led(0x11, 0, ord("W")), 35)
        # UP arrow (E0 + 0x48) -> LED 75, RALT (E0 + 0x38) -> LED 80
        self.assertEqual(map_raw_keyboard_to_led(0x48, RI_KEY_E0, 0x26), 75)
        self.assertEqual(map_raw_keyboard_to_led(0x38, RI_KEY_E0, 0xA5), 80)
        # Distinguish standard vs E0 modifiers and prevent E0+0x30 (VolUp) from lighting B
        self.assertEqual(map_raw_keyboard_to_led(0x1D, 0, 0xA2), KEY_LED_INDEX["LCTL"])
        self.assertEqual(map_raw_keyboard_to_led(0x1D, RI_KEY_E0, 0xA3), KEY_LED_INDEX["RCTL"])
        self.assertEqual(map_raw_keyboard_to_led(0x38, 0, 0xA4), KEY_LED_INDEX["LALT"])
        self.assertEqual(map_raw_keyboard_to_led(0x30, 0, ord("B")), KEY_LED_INDEX["B"])
        self.assertIsNone(map_raw_keyboard_to_led(0x30, RI_KEY_E0, VK_VOLUME_UP))
        self.assertIsNone(map_raw_keyboard_to_led(0x2A, RI_KEY_E0, 0x10))
        self.assertIsNone(map_raw_keyboard_to_led(0xFF, 0, 0xFF))
        # Pause / Break representations and Windows dummy 0x45/0xFF suppression
        self.assertEqual(map_raw_keyboard_to_led(0x1D, RI_KEY_E1, 0x13), KEY_LED_INDEX["PAUSE"])
        self.assertEqual(map_raw_keyboard_to_led(0x45, RI_KEY_E1, 0x13), KEY_LED_INDEX["PAUSE"])
        self.assertIsNone(map_raw_keyboard_to_led(0x45, 0, 0xFF))
        self.assertEqual(map_raw_keyboard_to_led(0x46, RI_KEY_E0, 0x03), KEY_LED_INDEX["PAUSE"])

        # Complete 86 physical key coverage (all keys except firmware-only FN=81)
        expected_86 = [
            ("ESC", 0x01, 0, 0x1B),
            ("F1", 0x3B, 0, 0x70), ("F2", 0x3C, 0, 0x71), ("F3", 0x3D, 0, 0x72), ("F4", 0x3E, 0, 0x73),
            ("F5", 0x3F, 0, 0x74), ("F6", 0x40, 0, 0x75), ("F7", 0x41, 0, 0x76), ("F8", 0x42, 0, 0x77),
            ("F9", 0x43, 0, 0x78), ("F10", 0x44, 0, 0x79), ("F11", 0x57, 0, 0x7A), ("F12", 0x58, 0, 0x7B),
            ("PRTSC", 0x37, RI_KEY_E0, 0x2C), ("SCRLK", 0x46, 0, 0x91), ("PAUSE", 0x1D, RI_KEY_E1, 0x13),
            ("GRV", 0x29, 0, 0xC0), ("1", 0x02, 0, ord("1")), ("2", 0x03, 0, ord("2")), ("3", 0x04, 0, ord("3")),
            ("4", 0x05, 0, ord("4")), ("5", 0x06, 0, ord("5")), ("6", 0x07, 0, ord("6")), ("7", 0x08, 0, ord("7")),
            ("8", 0x09, 0, ord("8")), ("9", 0x0A, 0, ord("9")), ("0", 0x0B, 0, ord("0")), ("MINS", 0x0C, 0, 0xBD),
            ("EQL", 0x0D, 0, 0xBB), ("BSPC", 0x0E, 0, 0x08),
            ("INS", 0x52, RI_KEY_E0, 0x2D), ("HOME", 0x47, RI_KEY_E0, 0x24), ("PGUP", 0x49, RI_KEY_E0, 0x21),
            ("TAB", 0x0F, 0, 0x09), ("Q", 0x10, 0, ord("Q")), ("W", 0x11, 0, ord("W")), ("E", 0x12, 0, ord("E")),
            ("R", 0x13, 0, ord("R")), ("T", 0x14, 0, ord("T")), ("Y", 0x15, 0, ord("Y")), ("U", 0x16, 0, ord("U")),
            ("I", 0x17, 0, ord("I")), ("O", 0x18, 0, ord("O")), ("P", 0x19, 0, ord("P")), ("LBRC", 0x1A, 0, 0xDB),
            ("RBRC", 0x1B, 0, 0xDD), ("BSLS", 0x2B, 0, 0xDC),
            ("DEL", 0x53, RI_KEY_E0, 0x2E), ("END", 0x4F, RI_KEY_E0, 0x23), ("PGDN", 0x51, RI_KEY_E0, 0x22),
            ("CAPS", 0x3A, 0, 0x14), ("A", 0x1E, 0, ord("A")), ("S", 0x1F, 0, ord("S")), ("D", 0x20, 0, ord("D")),
            ("F", 0x21, 0, ord("F")), ("G", 0x22, 0, ord("G")), ("H", 0x23, 0, ord("H")), ("J", 0x24, 0, ord("J")),
            ("K", 0x25, 0, ord("K")), ("L", 0x26, 0, ord("L")), ("SCLN", 0x27, 0, 0xBA), ("QUOT", 0x28, 0, 0xDE),
            ("ENT", 0x1C, 0, 0x0D),
            ("LSFT", 0x2A, 0, 0xA0), ("Z", 0x2C, 0, ord("Z")), ("X", 0x2D, 0, ord("X")), ("C", 0x2E, 0, ord("C")),
            ("V", 0x2F, 0, ord("V")), ("B", 0x30, 0, ord("B")), ("N", 0x31, 0, ord("N")), ("M", 0x32, 0, ord("M")),
            ("COMM", 0x33, 0, 0xBC), ("DOT", 0x34, 0, 0xBE), ("SLSH", 0x35, 0, 0xBF), ("RSFT", 0x36, 0, 0xA1),
            ("UP", 0x48, RI_KEY_E0, 0x26),
            ("LCTL", 0x1D, 0, 0xA2), ("LGUI", 0x5B, RI_KEY_E0, 0x5B), ("LALT", 0x38, 0, 0xA4),
            ("SPC", 0x39, 0, 0x20), ("RALT", 0x38, RI_KEY_E0, 0xA5), ("APP", 0x5D, RI_KEY_E0, 0x5D),
            ("RCTL", 0x1D, RI_KEY_E0, 0xA3), ("LEFT", 0x4B, RI_KEY_E0, 0x25), ("DOWN", 0x50, RI_KEY_E0, 0x28),
            ("RGHT", 0x4D, RI_KEY_E0, 0x27),
        ]
        seen_leds = set()
        for key_name, make_code, flags, vkey in expected_86:
            mapped = map_raw_keyboard_to_led(make_code, flags, vkey)
            self.assertEqual(mapped, KEY_LED_INDEX[key_name], msg=f"key={key_name}")
            seen_leds.add(mapped)
        self.assertEqual(len(seen_leds), KEY_LED_COUNT - 1)
        self.assertEqual(seen_leds, set(range(KEY_LED_COUNT)) - {KEY_LED_INDEX["FN"]})

        # Volume keys from Fn+PgUp / Fn+PgDn / Mute trigger wakeup flag without logging text
        self.assertTrue(is_volume_control_vkey(VK_VOLUME_UP))
        self.assertTrue(is_volume_control_vkey(VK_VOLUME_DOWN))
        self.assertTrue(is_volume_control_vkey(VK_VOLUME_MUTE))
        self.assertFalse(is_volume_control_vkey(ord("W")))

    def test_monitor_start_stop_and_autorepeat_dedup(self) -> None:
        received: list[RawKeyEvent] = []
        mon = DropCtrlRawInputMonitor(on_event=received.append)
        self.assertEqual(mon.device_filter, "VID=0x359B PID=0x0009")
        mon.start()
        try:
            self.assertTrue(mon.is_running)
            mon.handle_decoded_keyboard(device_is_drop=False, make_code=0x11, flags=0, vkey=ord("W"))
            self.assertEqual(len(received), 0)  # Teclado ajeno ignorado

            # Dos eventos MAKE seguidos (auto-repeat de Windows) solo disparan 1 flanco inicial
            mon.handle_decoded_keyboard(device_is_drop=True, make_code=0x11, flags=0, vkey=ord("W"))
            mon.handle_decoded_keyboard(device_is_drop=True, make_code=0x11, flags=0, vkey=ord("W"))
            self.assertEqual(len(received), 1)
            self.assertEqual(received[0].led_index, 35)
            self.assertTrue(received[0].pressed)
            self.assertFalse(received[0].is_volume_key)

            # BREAK libera para permitir nuevo flanco
            mon.handle_decoded_keyboard(device_is_drop=True, make_code=0x11, flags=RI_KEY_BREAK, vkey=ord("W"))
            self.assertEqual(len(received), 2)
            self.assertFalse(received[1].pressed)

            # Positional call and explicit monotonic timestamp
            mon.handle_decoded_keyboard(True, 0x1E, 0, ord("A"), 42.5)
            self.assertEqual(len(received), 3)
            self.assertEqual(received[2].led_index, 51)
            self.assertEqual(received[2].timestamp_mono, 42.5)

            # Windows volume vkeys on Drop device set is_volume_key=True and ignore foreign devices
            mon.handle_decoded_keyboard(device_is_drop=False, make_code=0x30, flags=RI_KEY_E0, vkey=VK_VOLUME_UP)
            mon.handle_decoded_keyboard(device_is_drop=True, make_code=0x30, flags=RI_KEY_E0, vkey=VK_VOLUME_UP)
            mon.handle_decoded_keyboard(device_is_drop=True, make_code=0x2E, flags=RI_KEY_E0, vkey=VK_VOLUME_DOWN)
            mon.handle_decoded_keyboard(device_is_drop=True, make_code=0x20, flags=RI_KEY_E0, vkey=VK_VOLUME_MUTE)
            self.assertEqual(len(received), 6)
            self.assertEqual(
                [(ev.vkey, ev.is_volume_key, ev.led_index, ev.pressed) for ev in received[3:6]],
                [
                    (VK_VOLUME_UP, True, None, True),
                    (VK_VOLUME_DOWN, True, None, True),
                    (VK_VOLUME_MUTE, True, None, True),
                ],
            )

            # HID Consumer Control page 0x0C volume usages (0xE2 / 0xE9 / 0xEA)
            mon.handle_decoded_consumer_hid(
                device_is_drop=False,
                usage_page=HID_USAGE_PAGE_CONSUMER,
                usages=[HID_USAGE_CONSUMER_VOLUME_UP],
            )
            mon.handle_decoded_consumer_hid(
                device_is_drop=True,
                usage_page=0x01,
                usages=[HID_USAGE_CONSUMER_VOLUME_UP],
            )
            self.assertEqual(len(received), 6)

            mon.handle_decoded_consumer_hid(
                device_is_drop=True,
                usage_page=HID_USAGE_PAGE_CONSUMER,
                usages=[HID_USAGE_CONSUMER_VOLUME_UP],
                now_mono=100.0,
            )
            mon.handle_decoded_consumer_hid(
                device_is_drop=True,
                usage_page=HID_USAGE_PAGE_CONSUMER,
                usages=[],
                now_mono=100.1,
            )
            mon.handle_decoded_consumer_hid(
                device_is_drop=True,
                usage_page=HID_USAGE_PAGE_CONSUMER,
                usages=[HID_USAGE_CONSUMER_VOLUME_DOWN, HID_USAGE_CONSUMER_MUTE],
                now_mono=100.2,
            )
            self.assertEqual(
                [(ev.vkey, ev.pressed, ev.is_volume_key, ev.led_index) for ev in received[6:]],
                [
                    (VK_VOLUME_UP, True, True, None),
                    (VK_VOLUME_UP, False, True, None),
                    (VK_VOLUME_MUTE, True, True, None),
                    (VK_VOLUME_DOWN, True, True, None),
                ],
            )

            # inject_event delivers simulated events and validates LED range
            mon.inject_event(35, pressed=True)
            mon.inject_event(None, pressed=True, is_volume_key=True)
            self.assertEqual(received[-2].led_index, 35)
            self.assertFalse(received[-2].is_volume_key)
            self.assertIsNone(received[-1].led_index)
            self.assertTrue(received[-1].is_volume_key)
            with self.assertRaises(ValueError):
                mon.inject_event(LED_COUNT, pressed=True)
            with self.assertRaises(ValueError):
                mon.inject_event(None, pressed=True, is_volume_key=False)
        finally:
            mon.stop()
            self.assertFalse(mon.is_running)

        # stop() clears _pressed_leds so next press of A is not suppressed
        received.clear()
        mon.handle_decoded_keyboard(True, 0x1E, 0, ord("A"), 200.0)
        self.assertEqual(len(received), 1)
        self.assertEqual(received[0].led_index, 51)

    @unittest.skipUnless(sys.platform == "win32", "Win32 HWND message loop test requires Windows")
    def test_coexists_with_usb_watcher_without_windll_collision(self) -> None:
        for watcher_first in (True, False):
            watcher = UsbDeviceWatcher(on_usb_event=lambda _ev: None)
            mon = DropCtrlRawInputMonitor(on_event=lambda _ev: None)
            try:
                if watcher_first:
                    watcher.start()
                    mon.start()
                else:
                    mon.start()
                    watcher.start()
                self.assertTrue(watcher.is_running)
                self.assertTrue(mon.is_running)
                self.assertIsNotNone(watcher._hwnd)
                self.assertIsNotNone(mon._hwnd)
            finally:
                mon.stop()
                watcher.stop()
                self.assertFalse(mon.is_running)
                self.assertFalse(watcher.is_running)

    def test_device_cache_failure_and_non_consumer_preparsed(self) -> None:
        from src.monitors.raw_input import _HIDP_STATUS_SUCCESS, RIDI_DEVICENAME, RIDI_PREPARSEDDATA

        class _FakeUser32:
            def __init__(self, fail_second_devname: bool = False) -> None:
                self.fail_second_devname = fail_second_devname

            def GetRawInputDeviceInfoW(self, _hdev, command, pdata, pcbsize):
                size_obj = pcbsize._obj if hasattr(pcbsize, "_obj") else pcbsize
                if command == RIDI_DEVICENAME:
                    if pdata is None:
                        if not self.fail_second_devname:
                            return 0xFFFFFFFF
                        size_obj.value = 32
                        return 0
                    return 0xFFFFFFFF
                if command == RIDI_PREPARSEDDATA:
                    if pdata is None:
                        size_obj.value = 16
                        return 0
                    return 16
                return 0xFFFFFFFF

        class _FakeHid:
            def HidP_GetCaps(self, _preparsed, caps_ref):
                caps_obj = caps_ref._obj if hasattr(caps_ref, "_obj") else caps_ref
                caps_obj.UsagePage = 0x01
                return _HIDP_STATUS_SUCCESS

        mon = DropCtrlRawInputMonitor(on_event=lambda _ev: None)
        self.assertFalse(mon._is_drop_device_handle(_FakeUser32(fail_second_devname=False), 1234))
        self.assertNotIn(1234, mon._device_filter_cache)
        self.assertFalse(mon._is_drop_device_handle(_FakeUser32(fail_second_devname=True), 1235))
        self.assertNotIn(1235, mon._device_filter_cache)

        fake_hid = _FakeHid()
        self.assertIsNone(mon._get_consumer_hid_preparsed(_FakeUser32(), fake_hid, 5678))
        self.assertEqual(mon._preparsed_cache.get(5678), (None, 0x01, 0))


class TestWindowsAudioMonitor(unittest.TestCase):
    def test_simulated_override_delta_detection_and_invalidation_recovery(self) -> None:
        fake = _FakeAudioBackend()
        mon = WindowsAudioMonitor(backend=fake)
        s1 = mon.sample()
        self.assertTrue(s1.available)
        self.assertFalse(s1.simulated)
        self.assertEqual(s1.error, "")
        self.assertAlmostEqual(s1.level, 0.20, places=3)
        self.assertEqual(s1.to_sample(), VolumeSample(level=0.20, muted=False, last_change_mono=s1.last_change_mono))
        self.assertEqual(s1.to_dict()["percent"], 20)
        t1 = s1.last_change_mono

        # Cambio real de volumen actualiza last_change_mono
        fake.level = 0.65
        s2 = mon.sample()
        self.assertAlmostEqual(s2.level, 0.65, places=3)
        self.assertGreater(s2.last_change_mono, t1)

        # Cambio de mute tambien actualiza last_change_mono, sin cambios lo conserva
        fake.muted = True
        s3 = mon.sample()
        self.assertTrue(s3.muted)
        self.assertGreaterEqual(s3.last_change_mono, s2.last_change_mono)
        fake.muted = False
        s4 = mon.sample()
        self.assertFalse(s4.muted)
        s_idle = mon.sample()
        self.assertEqual(s_idle.last_change_mono, s4.last_change_mono)

        # Simulacion UI no toca hardware/OS real y regresa limpio al limpiar
        calls_before_sim = fake.calls
        mon.set_simulated_state(0.90, True)
        s_sim = mon.sample()
        self.assertTrue(s_sim.simulated)
        self.assertTrue(s_sim.available)
        self.assertAlmostEqual(s_sim.level, 0.90, places=3)
        self.assertTrue(s_sim.muted)
        self.assertEqual(fake.calls, calls_before_sim)

        mon.set_simulated_state(None, None)
        fake.fail_once = True
        s_rec = mon.sample()
        self.assertFalse(s_rec.available)
        self.assertNotEqual(s_rec.error, "")
        self.assertAlmostEqual(s_rec.level, 0.65, places=3)

        s_ok = mon.sample()
        self.assertTrue(s_ok.available)
        self.assertEqual(s_ok.error, "")
        self.assertAlmostEqual(s_ok.level, 0.65, places=3)

        # close() es idempotente y evita llamadas posteriores al backend
        last_ts_before_close = s_ok.last_change_mono
        mon.close()
        mon.close()
        self.assertEqual(fake.close_calls, 1)
        self.assertEqual(mon.bump_wakeup(), last_ts_before_close)
        mon.set_simulated_state(0.11, True)
        s_closed = mon.sample()
        self.assertFalse(s_closed.available)
        self.assertFalse(s_closed.simulated)
        self.assertEqual(s_closed.last_change_mono, last_ts_before_close)
        self.assertEqual(fake.calls, calls_before_sim + 2)

    def test_validation_clamping_wakeup_and_com_release_recovery(self) -> None:
        snap_low = AudioVolumeSnapshot(
            level=-0.5,
            muted=False,
            available=True,
            simulated=False,
            last_change_mono=1.5,
        )
        snap_high = AudioVolumeSnapshot(
            level=1.75,
            muted=True,
            available=True,
            simulated=True,
            last_change_mono=2.5,
            error="",
        )
        self.assertEqual(snap_low.level, 0.0)
        self.assertEqual(snap_high.level, 1.0)
        self.assertEqual(
            snap_high.to_dict(),
            {
                "level": 1.0,
                "percent": 100,
                "muted": True,
                "available": True,
                "simulated": True,
                "last_change_mono": 2.5,
                "error": "",
            },
        )

        for bad_lvl in (True, False, float("nan"), float("inf"), float("-inf")):
            with self.assertRaises(ValueError):
                AudioVolumeSnapshot(
                    level=bad_lvl,
                    muted=False,
                    available=True,
                    simulated=False,
                    last_change_mono=0.0,
                )

        fake = _FakeAudioBackend()
        mon = WindowsAudioMonitor(backend=fake)
        try:
            for bad_lvl in (True, False, float("nan"), float("inf")):
                with self.assertRaises(ValueError):
                    mon.set_simulated_state(bad_lvl, False)

            mon.set_simulated_state(1.5, False)
            self.assertEqual(mon.sample().level, 1.0)
            mon.set_simulated_state(-0.2, False)
            self.assertEqual(mon.sample().level, 0.0)
            mon.set_simulated_state(None, None)

            s0 = mon.sample()
            woke_ts = mon.bump_wakeup()
            s1 = mon.sample()
            self.assertGreaterEqual(woke_ts, s0.last_change_mono)
            self.assertEqual(s1.last_change_mono, woke_ts)

            # En monitor recien iniciado, bump_wakeup() despierta desde el baseline inactivo
            fresh_mon = WindowsAudioMonitor(backend=_FakeAudioBackend())
            try:
                s_init = fresh_mon.sample()
                woke_fresh = fresh_mon.bump_wakeup()
                self.assertGreater(woke_fresh, s_init.last_change_mono)
                self.assertEqual(fresh_mon.sample().last_change_mono, woke_fresh)
            finally:
                fresh_mon.close()

            # Concurrencia basica thread-safe entre muestreo y override simulado
            import threading

            errors: list[BaseException] = []

            def _worker(idx: int) -> None:
                try:
                    for step in range(40):
                        if idx % 2 == 0:
                            mon.sample()
                        else:
                            mon.set_simulated_state((step % 10) / 10.0 if step % 3 else None, None)
                            mon.bump_wakeup()
                except BaseException as exc:  # pragma: no cover
                    errors.append(exc)

            threads = [threading.Thread(target=_worker, args=(i,)) for i in range(4)]
            for th in threads:
                th.start()
            for th in threads:
                th.join(timeout=5.0)
            self.assertEqual(errors, [])
            mon.set_simulated_state(None, None)

            # Valor no finito retornado por backend se degrada limpiamente a available=False
            fake.level = float("nan")
            s_bad = mon.sample()
            self.assertFalse(s_bad.available)
            self.assertNotEqual(s_bad.error, "")
            fake.level = 0.40
            s_good = mon.sample()
            self.assertTrue(s_good.available)
            self.assertAlmostEqual(s_good.level, 0.40, places=3)
        finally:
            mon.close()

    @unittest.skipUnless(sys.platform == "win32", "Requiere ctypes WINFUNCTYPE de Windows")
    def test_wasapi_backend_com_hresult_cleanup_and_reacquire(self) -> None:
        import ctypes
        from ctypes import wintypes

        release_proto = ctypes.WINFUNCTYPE(wintypes.ULONG, ctypes.c_void_p)
        get_ep_proto = ctypes.WINFUNCTYPE(
            ctypes.c_long,
            ctypes.c_void_p,
            ctypes.c_uint,
            ctypes.c_uint,
            ctypes.POINTER(ctypes.c_void_p),
        )
        activate_proto = ctypes.WINFUNCTYPE(
            ctypes.c_long,
            ctypes.c_void_p,
            ctypes.c_void_p,
            wintypes.DWORD,
            ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_void_p),
        )
        get_lvl_proto = ctypes.WINFUNCTYPE(
            ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(ctypes.c_float)
        )
        get_mute_proto = ctypes.WINFUNCTYPE(
            ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(wintypes.BOOL)
        )

        state = {
            "coinit_hr": 0x80010106,  # RPC_E_CHANGED_MODE
            "coinit_calls": 0,
            "couninit_calls": 0,
            "activate_fail_once": False,
            "read_fail_once": False,
            "enum_acquired": 0,
            "enum_released": 0,
            "dev_acquired": 0,
            "dev_released": 0,
            "vol_acquired": 0,
            "vol_released": 0,
        }

        def _enum_release(_this):
            state["enum_released"] += 1
            return 0

        def _dev_release(_this):
            state["dev_released"] += 1
            return 0

        def _vol_release(_this):
            state["vol_released"] += 1
            return 0

        def _get_default_endpoint(_this, _flow, _role, pp_dev):
            state["dev_acquired"] += 1
            ctypes.cast(pp_dev, ctypes.POINTER(ctypes.c_void_p))[0] = ctypes.addressof(dev_obj)
            return 0

        def _activate(_this, _iid, _clsctx, _params, pp_vol):
            if state["activate_fail_once"]:
                state["activate_fail_once"] = False
                return -2147467259  # E_FAIL (0x80004005)
            state["vol_acquired"] += 1
            ctypes.cast(pp_vol, ctypes.POINTER(ctypes.c_void_p))[0] = ctypes.addressof(vol_obj)
            return 0

        def _get_lvl(_this, pf_lvl):
            if state["read_fail_once"]:
                state["read_fail_once"] = False
                return -2004287484  # AUDCLNT_E_DEVICE_INVALIDATED (0x88890004)
            ctypes.cast(pf_lvl, ctypes.POINTER(ctypes.c_float))[0] = 0.72
            return 0

        def _get_mute(_this, pb_mute):
            ctypes.cast(pb_mute, ctypes.POINTER(wintypes.BOOL))[0] = 1
            return 0

        cb_enum_rel = release_proto(_enum_release)
        cb_dev_rel = release_proto(_dev_release)
        cb_vol_rel = release_proto(_vol_release)
        cb_get_ep = get_ep_proto(_get_default_endpoint)
        cb_activate = activate_proto(_activate)
        cb_get_lvl = get_lvl_proto(_get_lvl)
        cb_get_mute = get_mute_proto(_get_mute)

        def _fn_addr(cb):
            return ctypes.cast(cb, ctypes.c_void_p).value

        enum_vt = (ctypes.c_void_p * 8)()
        enum_vt[2] = _fn_addr(cb_enum_rel)
        enum_vt[4] = _fn_addr(cb_get_ep)
        enum_obj = ctypes.c_void_p(ctypes.addressof(enum_vt))

        dev_vt = (ctypes.c_void_p * 8)()
        dev_vt[2] = _fn_addr(cb_dev_rel)
        dev_vt[3] = _fn_addr(cb_activate)
        dev_obj = ctypes.c_void_p(ctypes.addressof(dev_vt))

        vol_vt = (ctypes.c_void_p * 16)()
        vol_vt[2] = _fn_addr(cb_vol_rel)
        vol_vt[9] = _fn_addr(cb_get_lvl)
        vol_vt[15] = _fn_addr(cb_get_mute)
        vol_obj = ctypes.c_void_p(ctypes.addressof(vol_vt))

        class _FakeOle32:
            def CoInitializeEx(self, _reserved, _coinit):
                state["coinit_calls"] += 1
                return state["coinit_hr"]

            def CoUninitialize(self):
                state["couninit_calls"] += 1

            def CoCreateInstance(self, _clsid, _outer, _ctx, _iid, ppv):
                state["enum_acquired"] += 1
                ppv_obj = ppv._obj if hasattr(ppv, "_obj") else ppv
                ppv_obj.value = ctypes.addressof(enum_obj)
                return 0

        # 1) RPC_E_CHANGED_MODE no falla y no llama CoUninitialize; Activate falla y libera enum+dev
        backend = WasapiVolumeBackend(ole32=_FakeOle32())
        state["activate_fail_once"] = True
        with self.assertRaises(OSError):
            backend.read_volume()
        self.assertEqual(state["enum_acquired"], 1)
        self.assertEqual(state["enum_released"], 1)
        self.assertEqual(state["dev_acquired"], 1)
        self.assertEqual(state["dev_released"], 1)
        self.assertEqual(state["vol_acquired"], 0)

        # 2) Re-adquisicion exitosa + invalidacion en lectura libera todo y recupera
        lvl, muted = backend.read_volume()
        self.assertAlmostEqual(lvl, 0.72, places=3)
        self.assertTrue(muted)
        state["read_fail_once"] = True
        with self.assertRaises(OSError):
            backend.read_volume()
        self.assertEqual(state["enum_released"], 2)
        self.assertEqual(state["dev_released"], 2)
        self.assertEqual(state["vol_released"], 1)

        lvl2, muted2 = backend.read_volume()
        self.assertAlmostEqual(lvl2, 0.72, places=3)
        self.assertTrue(muted2)
        backend.close()
        self.assertEqual(state["couninit_calls"], 0)  # RPC_E_CHANGED_MODE no llama CoUninitialize
        self.assertEqual(state["enum_released"], state["enum_acquired"])
        self.assertEqual(state["dev_released"], state["dev_acquired"])
        self.assertEqual(state["vol_released"], state["vol_acquired"])

        # 3) S_FALSE (1) si llama CoUninitialize una vez en close()
        state["coinit_hr"] = 1
        backend2 = WasapiVolumeBackend(ole32=_FakeOle32())
        backend2.read_volume()
        backend2.close()
        backend2.close()
        self.assertEqual(state["couninit_calls"], 1)

    @unittest.skipUnless(sys.platform == "win32", "Requiere ctypes WINFUNCTYPE de Windows")
    def test_wasapi_backend_cross_thread_mta_affinity_and_signed_hresults(self) -> None:
        import ctypes
        from ctypes import wintypes
        import threading

        release_proto = ctypes.WINFUNCTYPE(wintypes.ULONG, ctypes.c_void_p)
        get_ep_proto = ctypes.WINFUNCTYPE(
            ctypes.c_long,
            ctypes.c_void_p,
            ctypes.c_uint,
            ctypes.c_uint,
            ctypes.POINTER(ctypes.c_void_p),
        )
        activate_proto = ctypes.WINFUNCTYPE(
            ctypes.c_long,
            ctypes.c_void_p,
            ctypes.c_void_p,
            wintypes.DWORD,
            ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_void_p),
        )
        get_lvl_proto = ctypes.WINFUNCTYPE(
            ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(ctypes.c_float)
        )
        get_mute_proto = ctypes.WINFUNCTYPE(
            ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(wintypes.BOOL)
        )

        def _make_harness(coinit_hr: int, lvl_val: float = 0.55):
            st: dict[str, Any] = {
                "coinit_hr": coinit_hr,
                "tids": set(),
                "thread_names": set(),
                "events": [],
                "couninit_calls": 0,
                "cocreate_calls": 0,
                "enum_acquired": 0,
                "enum_released": 0,
                "dev_acquired": 0,
                "dev_released": 0,
                "vol_acquired": 0,
                "vol_released": 0,
                "lvl_val": lvl_val,
            }

            def _rec(tag: str) -> None:
                st["tids"].add(threading.get_ident())
                st["thread_names"].add(threading.current_thread().name)
                st["events"].append(tag)

            def _enum_rel(_this):
                _rec("enum_rel")
                st["enum_released"] += 1
                return 0

            def _dev_rel(_this):
                _rec("dev_rel")
                st["dev_released"] += 1
                return 0

            def _vol_rel(_this):
                _rec("vol_rel")
                st["vol_released"] += 1
                return 0

            def _get_ep(_this, _flow, _role, pp_dev):
                _rec("get_ep")
                st["dev_acquired"] += 1
                ctypes.cast(pp_dev, ctypes.POINTER(ctypes.c_void_p))[0] = ctypes.addressof(dev_obj)
                return 0

            def _activate(_this, _iid, _clsctx, _params, pp_vol):
                _rec("activate")
                st["vol_acquired"] += 1
                ctypes.cast(pp_vol, ctypes.POINTER(ctypes.c_void_p))[0] = ctypes.addressof(vol_obj)
                return 0

            def _get_lvl(_this, pf_lvl):
                _rec("get_lvl")
                ctypes.cast(pf_lvl, ctypes.POINTER(ctypes.c_float))[0] = st["lvl_val"]
                return 0

            def _get_mute(_this, pb_mute):
                _rec("get_mute")
                ctypes.cast(pb_mute, ctypes.POINTER(wintypes.BOOL))[0] = 0
                return 0

            cbs = [
                release_proto(_enum_rel),
                release_proto(_dev_rel),
                release_proto(_vol_rel),
                get_ep_proto(_get_ep),
                activate_proto(_activate),
                get_lvl_proto(_get_lvl),
                get_mute_proto(_get_mute),
            ]
            enum_vt = (ctypes.c_void_p * 8)()
            enum_vt[2] = ctypes.cast(cbs[0], ctypes.c_void_p).value
            enum_vt[4] = ctypes.cast(cbs[3], ctypes.c_void_p).value
            enum_obj = ctypes.c_void_p(ctypes.addressof(enum_vt))

            dev_vt = (ctypes.c_void_p * 8)()
            dev_vt[2] = ctypes.cast(cbs[1], ctypes.c_void_p).value
            dev_vt[3] = ctypes.cast(cbs[4], ctypes.c_void_p).value
            dev_obj = ctypes.c_void_p(ctypes.addressof(dev_vt))

            vol_vt = (ctypes.c_void_p * 16)()
            vol_vt[2] = ctypes.cast(cbs[2], ctypes.c_void_p).value
            vol_vt[9] = ctypes.cast(cbs[5], ctypes.c_void_p).value
            vol_vt[15] = ctypes.cast(cbs[6], ctypes.c_void_p).value
            vol_obj = ctypes.c_void_p(ctypes.addressof(vol_vt))

            class _Ole32:
                def CoInitializeEx(self, _reserved, _coinit):
                    _rec("coinit")
                    return st["coinit_hr"]

                def CoUninitialize(self):
                    _rec("couninit")
                    st["couninit_calls"] += 1

                def CoCreateInstance(self, _clsid, _outer, _ctx, _iid, ppv):
                    _rec("cocreate")
                    st["cocreate_calls"] += 1
                    st["enum_acquired"] += 1
                    ppv_obj = ppv._obj if hasattr(ppv, "_obj") else ppv
                    ppv_obj.value = ctypes.addressof(enum_obj)
                    return 0

            st["_keepalive"] = (cbs, enum_vt, enum_obj, dev_vt, dev_obj, vol_vt, vol_obj)
            return _Ole32(), st

        # A) S_OK (0): llamadas desde Thread A y Thread B, close() desde Thread C
        ole_ok, st_ok = _make_harness(coinit_hr=0)
        backend = WasapiVolumeBackend(ole32=ole_ok)
        caller_tids: set[int] = {threading.get_ident()}
        results: list[tuple[float, bool]] = []
        errors: list[BaseException] = []

        def _call_read() -> None:
            try:
                caller_tids.add(threading.get_ident())
                results.append(backend.read_volume())
            except BaseException as exc:  # pragma: no cover
                errors.append(exc)

        def _call_close() -> None:
            try:
                caller_tids.add(threading.get_ident())
                backend.close()
            except BaseException as exc:  # pragma: no cover
                errors.append(exc)

        ta = threading.Thread(target=_call_read, name="caller-A")
        tb = threading.Thread(target=_call_read, name="caller-B")
        ta.start()
        tb.start()
        ta.join(timeout=5.0)
        tb.join(timeout=5.0)
        tc = threading.Thread(target=_call_close, name="closer-C")
        tc.start()
        tc.join(timeout=5.0)

        self.assertEqual(errors, [])
        self.assertEqual(len(results), 2)
        self.assertEqual(len(st_ok["tids"]), 1)
        self.assertTrue(st_ok["tids"].isdisjoint(caller_tids))
        self.assertEqual(st_ok["thread_names"], {"ctrl-wasapi-com"})
        self.assertEqual(st_ok["enum_acquired"], st_ok["enum_released"])
        self.assertEqual(st_ok["dev_acquired"], st_ok["dev_released"])
        self.assertEqual(st_ok["vol_acquired"], st_ok["vol_released"])
        self.assertEqual(st_ok["couninit_calls"], 1)
        self.assertEqual(st_ok["events"][-4:], ["vol_rel", "dev_rel", "enum_rel", "couninit"])
        with self.assertRaises(OSError):
            backend.read_volume()

        # B) Signed RPC_E_CHANGED_MODE (-2147417850) opera en hilo MTA sin llamar CoUninitialize
        ole_chg, st_chg = _make_harness(coinit_hr=-2147417850)
        backend_chg = WasapiVolumeBackend(ole32=ole_chg)
        t_read = threading.Thread(target=backend_chg.read_volume)
        t_read.start()
        t_read.join(timeout=5.0)
        backend_chg.close()
        self.assertEqual(len(st_chg["tids"]), 1)
        self.assertEqual(st_chg["couninit_calls"], 0)
        self.assertEqual(st_chg["enum_acquired"], st_chg["enum_released"])
        self.assertEqual(st_chg["dev_acquired"], st_chg["dev_released"])
        self.assertEqual(st_chg["vol_acquired"], st_chg["vol_released"])

        # C) Fallo en CoInitializeEx (-2147467259 E_FAIL) falla limpio sin CoUninitialize ni crash
        ole_fail, st_fail = _make_harness(coinit_hr=-2147467259)
        backend_fail = WasapiVolumeBackend(ole32=ole_fail)
        with self.assertRaises(OSError):
            backend_fail.read_volume()
        backend_fail.close()
        self.assertEqual(st_fail["cocreate_calls"], 0)
        self.assertEqual(st_fail["couninit_calls"], 0)

        # D) Float NaN devuelto por COM limpia los 3 punteros COM en el worker
        ole_nan, st_nan = _make_harness(coinit_hr=0, lvl_val=float("nan"))
        backend_nan = WasapiVolumeBackend(ole32=ole_nan)
        with self.assertRaises(ValueError):
            backend_nan.read_volume()
        self.assertEqual(st_nan["enum_acquired"], 1)
        self.assertEqual(st_nan["enum_released"], 1)
        self.assertEqual(st_nan["dev_released"], 1)
        self.assertEqual(st_nan["vol_released"], 1)
        backend_nan.close()
        self.assertEqual(st_nan["couninit_calls"], 1)

    @unittest.skipUnless(sys.platform == "win32", "Requiere Windows WASAPI")
    def test_live_wasapi_readonly_smoke(self) -> None:
        import threading

        mon = WindowsAudioMonitor()
        bg_snaps: list[AudioVolumeSnapshot] = []
        bg_errors: list[BaseException] = []

        def _bg_sample() -> None:
            try:
                bg_snaps.append(mon.sample())
            except BaseException as exc:  # pragma: no cover
                bg_errors.append(exc)

        try:
            snap = mon.sample()
            self.assertTrue(snap.available)
            self.assertGreaterEqual(snap.level, 0.0)
            self.assertLessEqual(snap.level, 1.0)

            bg = threading.Thread(target=_bg_sample)
            bg.start()
            bg.join(timeout=5.0)
            self.assertEqual(bg_errors, [])
            self.assertEqual(len(bg_snaps), 1)
            self.assertTrue(bg_snaps[0].available)
            self.assertGreaterEqual(bg_snaps[0].level, 0.0)
            self.assertLessEqual(bg_snaps[0].level, 1.0)
        finally:
            mon.close()


class TestCompositorAndRuleAnimationSchema(unittest.TestCase):
    def test_compose_with_extras_preserves_static_base_and_layer_order(self) -> None:
        comp = FrameCompositor(brightness_mode="BOOST", max_power_budget_pct=100)
        base = [RgbaPixel.transparent() for _ in range(LED_COUNT)]
        base[0] = RgbaPixel(0, 100, 200, 255)
        base[2] = RgbaPixel(10, 20, 30, 255)
        comp.set_layer_pixels("base", base, enabled=True)

        alert = [RgbaPixel.transparent() for _ in range(LED_COUNT)]
        alert[0] = RgbaPixel(255, 0, 0, 255)
        comp.set_layer_pixels("alert", alert, priority=300, enabled=True)

        disabled_layer = [RgbaPixel(99, 99, 99, 255) for _ in range(LED_COUNT)]
        comp.set_layer_pixels("app_profile", disabled_layer, priority=200, enabled=False)

        # Track animado en base (100, 10) debe quedar DEBAJO de alert (300, 0) en LED 0
        anim_base = [RgbaPixel.transparent() for _ in range(LED_COUNT)]
        anim_base[0] = RgbaPixel(0, 255, 0, 255)
        anim_base[1] = RgbaPixel(0, 255, 0, 255)

        # Track con subprioridad negativa (100, -1) queda DEBAJO de static base (100, 0) en LED 2
        under_base = [RgbaPixel.transparent() for _ in range(LED_COUNT)]
        under_base[2] = RgbaPixel(250, 250, 250, 255)
        under_base[3] = RgbaPixel(120, 40, 200, 255)

        composed, report = comp.compose_with_extras(
            [
                ((100, 10), anim_base, "alpha"),
                ((100, -1), under_base, "alpha"),
            ]
        )
        self.assertEqual(composed[0], RgbaPixel(255, 0, 0, 255))
        self.assertEqual(composed[1], RgbaPixel(0, 255, 0, 255))
        self.assertEqual(composed[2], RgbaPixel(10, 20, 30, 255))
        self.assertEqual(composed[3], RgbaPixel(120, 40, 200, 255))
        self.assertEqual(report.active_led_count, 4)

        # Static layers intactas tras composicion con extras
        self.assertEqual(comp.get_layer_pixels("base")[1].a, 0)
        self.assertEqual(comp.get_layer_pixels("base")[3].a, 0)
        plain, _ = comp.compose()
        self.assertEqual(plain[0], RgbaPixel(255, 0, 0, 255))
        self.assertEqual(plain[1].a, 0)

    def test_compose_with_extras_additive_blend_and_validation(self) -> None:
        samples = [
            (RgbaPixel(20, 40, 80, 255), RgbaPixel(100, 100, 100, 128)),
            (RgbaPixel(200, 200, 200, 255), RgbaPixel(150, 100, 100, 255)),
            (RgbaPixel.transparent(), RgbaPixel(40, 80, 120, 128)),
            (RgbaPixel(40, 80, 120, 200), RgbaPixel(255, 0, 0, 0)),
        ]
        for bottom, top in samples:
            self.assertEqual(
                blend_additive(bottom, top),
                blend_animation_pixel(bottom, top, "additive"),
            )

        comp = FrameCompositor(brightness_mode="BOOST", max_power_budget_pct=100)
        base = [RgbaPixel.transparent() for _ in range(LED_COUNT)]
        base[0] = RgbaPixel(20, 40, 80, 255)
        comp.set_layer_pixels("base", base, enabled=True)

        glow = [RgbaPixel.transparent() for _ in range(LED_COUNT)]
        glow[0] = RgbaPixel(100, 100, 100, 128)
        composed, _ = comp.compose_with_extras([((100, 5), glow, "additive")])
        self.assertEqual(composed[0], blend_animation_pixel(base[0], glow[0], "additive"))

        valid_frame = [RgbaPixel.transparent() for _ in range(LED_COUNT)]
        bad_extras: list[Any] = [
            [((100,), valid_frame, "alpha")],
            [((100, 1, 2), valid_frame, "alpha")],
            [((True, 0), valid_frame, "alpha")],
            [((100, 0), valid_frame[:10], "alpha")],
            [((100, 0), valid_frame, "multiply")],
            [((100, 0), valid_frame, "")],
            [("bad_entry",)],
        ]
        for extras in bad_extras:
            with self.subTest(extras=extras):
                with self.assertRaises(ValueError):
                    comp.compose_with_extras(extras)

    def test_rules_preserve_backward_compat_and_roundtrip_animation_field(self) -> None:
        # Compatibilidad hacia atras cuando se omite "animation"
        w_legacy = WindowRule.from_dict({"name": "Legacy", "process_match": "notepad.exe"})
        self.assertIsNone(w_legacy.animation)
        self.assertIsNone(w_legacy.to_dict()["animation"])

        a_legacy = ProcessAlertRule.from_dict(
            {"name": "LegacyAlert", "trigger_type": "process_exit", "process_match": "notepad.exe"}
        )
        self.assertIsNone(a_legacy.animation)
        self.assertIsNone(a_legacy.to_dict()["animation"])

        wa_legacy = WhatsappMonitorConfig.from_dict({"auto_enabled": False})
        self.assertIsNone(wa_legacy.animation)
        self.assertIsNone(wa_legacy.to_dict()["animation"])

        # Roundtrip y normalizacion sin mutar entrada
        w_input_anim = {"effect": "fade_in_out", "period_ms": 1800}
        w = WindowRule.from_dict({
            "name": "Dev",
            "process_match": "code.exe",
            "zone_colors": {"wasd": "#00dcff"},
            "animation": w_input_anim,
        })
        self.assertEqual(w.to_dict()["animation"]["effect"], "fade_in_out")

        a = ProcessAlertRule.from_dict({
            "name": "Render",
            "trigger_type": "process_exit",
            "process_match": "blender.exe",
            "animation": {"effect": "on_off", "on_ms": 250, "off_ms": 250, "repeat_count": 6},
        })
        self.assertEqual(a.to_dict()["animation"]["repeat_count"], 6)

        wa = WhatsappMonitorConfig.from_dict({
            "auto_enabled": True,
            "animation": {"effect": "fade_in_out", "period_ms": 1200},
        })
        self.assertEqual(wa.to_dict()["animation"]["effect"], "fade_in_out")

        # Case-insensitive y no mutacion del dict fuente o copia to_dict()
        raw_spec: dict[str, Any] = {
            "effect": "FADE_IN_OUT",
            "blend_mode": "ADDITIVE",
            "period_ms": 1500,
            "colors": [[0, 220, 255, 255]],
        }
        w_norm = WindowRule.from_dict(
            {"name": "Norm", "process_match": "code.exe", "animation": raw_spec}
        )
        self.assertEqual(raw_spec["effect"], "FADE_IN_OUT")
        self.assertEqual(raw_spec["blend_mode"], "ADDITIVE")
        dumped = w_norm.to_dict()
        self.assertEqual(dumped["animation"]["effect"], "fade_in_out")
        self.assertEqual(dumped["animation"]["blend_mode"], "additive")
        dumped["animation"]["effect"] = "tampered"
        dumped["animation"]["colors"][0][0] = 999
        self.assertEqual(w_norm.animation["effect"], "fade_in_out")
        self.assertEqual(w_norm.animation["colors"][0][0], 0)

        # Static / none / empty -> None
        for empty_spec in (None, {}, {"effect": ""}, {"effect": "static"}, {"effect": "NONE"}):
            self.assertIsNone(normalize_rule_animation_spec(empty_spec))

        # Validacion estricta de campos invalidos
        invalid_specs: list[Any] = [
            "fade_in_out",
            123,
            {"effect": "invalid_fx"},
            {"effect": "fade_in_out", "blend_mode": "multiply"},
            {"effect": "fade_in_out", "period_ms": True},
            {"effect": "fade_in_out", "repeat_count": False},
            {"effect": "fade_in_out", "period_ms": float("nan")},
            {"effect": "fade_in_out", "speed": float("inf")},
            {"effect": "fade_in_out", "period_ms": -100},
            {"effect": "on_off", "on_ms": -1},
            {"effect": "on_off", "off_ms": -1},
            {"effect": "fade_in_out", "fade_in_ms": -1},
            {"effect": "fade_in_out", "hold_ms": -1},
            {"effect": "fade_in_out", "fade_out_ms": -1},
            {"effect": "fade_in_out", "repeat_count": -1},
            {"effect": "touch_reactive", "speed": -0.5},
        ]
        for bad in invalid_specs:
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    normalize_rule_animation_spec(bad)
                with self.assertRaises(ValueError):
                    WindowRule.from_dict({"name": "Bad", "process_match": "a.exe", "animation": bad})

        # Persistencia en tiendas temporales (sin tocar profiles/*.json)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            save_window_profiles_store([w, w_legacy], auto_enabled=True, profiles_dir=root)
            _, w_loaded = load_window_profiles_store(root)
            self.assertEqual(w_loaded[0].animation["effect"], "fade_in_out")
            self.assertIsNone(w_loaded[1].animation)

            save_process_alerts_store([a, a_legacy], auto_enabled=True, profiles_dir=root)
            _, a_loaded = load_process_alerts_store(root)
            self.assertEqual(a_loaded[0].animation["repeat_count"], 6)
            self.assertIsNone(a_loaded[1].animation)

            save_whatsapp_config_store(wa, profiles_dir=root)
            wa_loaded = load_whatsapp_config_store(root)
            self.assertEqual(wa_loaded.animation["period_ms"], 1200)

    def test_compose_with_extras_none_and_strict_rule_timing_validation(self) -> None:
        comp = FrameCompositor(brightness_mode="BOOST", max_power_budget_pct=100)
        base = [RgbaPixel.transparent() for _ in range(LED_COUNT)]
        base[0] = RgbaPixel(12, 34, 56, 255)
        comp.set_layer_pixels("base", base, enabled=True)
        alert = [RgbaPixel.transparent() for _ in range(LED_COUNT)]
        alert[1] = RgbaPixel(200, 10, 20, 255)
        comp.set_layer_pixels("alert", alert, priority=300, enabled=True)

        composed_none, report_none = comp.compose_with_extras(None)  # type: ignore[arg-type]
        composed_plain, report_plain = comp.compose()
        self.assertEqual(composed_none, composed_plain)
        self.assertEqual(report_none.active_led_count, report_plain.active_led_count)
        self.assertEqual(composed_none[0], RgbaPixel(12, 34, 56, 255))
        self.assertEqual(composed_none[1], RgbaPixel(200, 10, 20, 255))

        invalid_timing_specs: list[dict[str, Any]] = [
            {"effect": "on_off", "on_ms": 0},
            {"effect": "on_off", "params": {"on_ms": 0}},
            {"effect": "on_off", "off_ms": 0},
            {"effect": "on_off", "params": {"off_ms": 0}},
            {"effect": "on_off", "on_ms": 9},
            {"effect": "on_off", "params": {"off_ms": 9}},
            {"effect": "fade_in_out", "period_ms": 5},
            {"effect": "fade_in_out", "params": {"period_ms": 5}},
            {"effect": "color_shift", "period_ms": 15},
            {"effect": "color_shift", "params": {"period_ms": 15}},
            {"effect": "fade_in_out", "speed": 0},
            {"effect": "fade_in_out", "params": {"speed": 0}},
            {"effect": "touch_reactive", "fade_out_ms": 0},
            {"effect": "touch_reactive", "params": {"fade_out_ms": 0}},
            {"effect": "touch_reactive", "ripple_speed_px_s": 0},
            {"effect": "touch_reactive", "params": {"ripple_speed_px_s": 0}},
            {"effect": "touch_reactive", "ripple_width_px": 0},
            {"effect": "touch_reactive", "params": {"ripple_width_px": 0}},
            {"effect": "on_off", "edge_ms": -1},
            {"effect": "touch_reactive", "params": {"attack_ms": -1}},
            {"effect": "fade_in_out", "period_ms": 10**400},
            {"effect": "fade_in_out", "params": {"period_ms": 10**400}},
            {"effect": "on_off", "repeat_count": 10**400},
            {"effect": "on_off", "params": {"repeat_count": 10**400}},
            {"effect": "fade_in_out", "speed": 10**400},
        ]
        for bad in invalid_timing_specs:
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    normalize_rule_animation_spec(bad)
                with self.assertRaises(ValueError):
                    WindowRule.from_dict({"name": "BadTiming", "process_match": "a.exe", "animation": bad})
                with self.assertRaises(ValueError):
                    ProcessAlertRule.from_dict(
                        {
                            "name": "BadAlertTiming",
                            "trigger_type": "process_exit",
                            "process_match": "a.exe",
                            "animation": bad,
                        }
                    )

        # Limites validos exactos deben aceptarse en ambos niveles
        valid_edge_specs: list[dict[str, Any]] = [
            {"effect": "fade_in_out", "period_ms": 10, "fade_out_ms": 0},
            {"effect": "color_shift", "params": {"period_ms": 20}},
            {"effect": "on_off", "params": {"on_ms": 10, "off_ms": 10, "edge_ms": 0}},
            {"effect": "touch_reactive", "params": {"fade_out_ms": 10, "attack_ms": 0, "ripple_speed_px_s": 1, "ripple_width_px": 1}},
        ]
        for good in valid_edge_specs:
            with self.subTest(good=good):
                self.assertIsNotNone(normalize_rule_animation_spec(good))

    def test_process_monitor_propagates_animation_to_alert_event(self) -> None:
        current_procs = [
            RunningProcessInfo(pid=100, ppid=1, process_name="blender.exe"),
            RunningProcessInfo(pid=200, ppid=1, process_name="python.exe"),
        ]
        current_dialogs: list[ActionDialogInfo] = []
        fired: list[Any] = []
        mon = ProcessMonitor(
            fired.append,
            processes_provider=lambda _max: list(current_procs),
            dialogs_provider=lambda _max: list(current_dialogs),
            exit_code_provider=lambda _pid: (False, 0),
        )
        rules = [
            ProcessAlertRule(
                id="blender_anim",
                name="Blender Anim",
                trigger_type="process_exit",
                process_match="blender.exe",
                exit_code_filter="zero",
                severity="success",
                animation={"effect": "on_off", "on_ms": 200, "off_ms": 200, "repeat_count": 4},
            ),
            ProcessAlertRule(
                id="dlg_anim",
                name="Dialog Anim",
                trigger_type="action_required",
                process_match="revit.exe",
                title_contains="Confirmar",
                severity="action_required",
                animation={"effect": "fade_in_out", "period_ms": 900},
            ),
        ]

        # Baseline
        self.assertEqual(mon.sample_once(rules), [])
        watch = mon.add_watch(
            pid=200,
            process_name="python.exe",
            severity="success",
            animation={"effect": "color_shift", "period_ms": 1500, "blend_mode": "additive"},
        )
        self.assertEqual(watch.to_dict()["animation"]["blend_mode"], "additive")

        current_procs.clear()
        current_dialogs.append(
            ActionDialogInfo(
                hwnd=888,
                pid=300,
                process_name="revit.exe",
                class_name="#32770",
                window_title="Confirmar cambios",
                is_modal_or_dialog=True,
            )
        )
        batch = mon.sample_once(rules)
        self.assertEqual(len(batch), 3)

        by_source = {evt.source: evt for evt in batch}
        self.assertEqual(by_source["WATCH"].animation["effect"], "color_shift")
        self.assertEqual(by_source["WATCH"].to_dict()["animation"]["blend_mode"], "additive")
        self.assertEqual(by_source["PROCESS_EXIT"].animation["repeat_count"], 4)
        self.assertEqual(by_source["ACTION_REQUIRED"].animation["period_ms"], 900)

        # Copia independiente en to_dict() de AlertEvent
        evt_dict = by_source["PROCESS_EXIT"].to_dict()
        evt_dict["animation"]["repeat_count"] = 99
        self.assertEqual(by_source["PROCESS_EXIT"].animation["repeat_count"], 4)
        self.assertEqual(rules[0].animation["repeat_count"], 4)


class _DisconnectableAnimationTransport(FakeXapTransport):
    """Fake XAP transport capaz de emular desconexion y reconexion USB."""

    def __init__(self) -> None:
        super().__init__()
        self.usb_unplugged = False

    def unplug_and_lose_ram(self) -> None:
        self.usb_unplugged = True
        self.overlay_enabled = False
        self.layer_enables = {layer: False for layer in range(OVERLAY_LAYER_COUNT)}
        self.overlay_pixels = {
            layer: [RgbaPixel.transparent() for _ in range(LED_COUNT)]
            for layer in range(OVERLAY_LAYER_COUNT)
        }

    def replug_usb(self) -> None:
        self.usb_unplugged = False

    def query_route(
        self, routes: tuple[int, ...] | list[int], data: bytes = b"", timeout_ms: int = 1000
    ) -> tuple[int, bytes]:
        if self.usb_unplugged:
            raise XapDisconnectedError("USB desenchufado simulado.")
        return super().query_route(routes, data=data, timeout_ms=timeout_ms)


def _http_get_json(port: int, path: str) -> tuple[int, dict[str, Any]]:
    with urlopen(f"http://127.0.0.1:{port}{path}", timeout=3.0) as res:
        return res.status, json.loads(res.read().decode("utf-8"))


def _http_post_json(port: int, path: str, body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    req = Request(
        f"http://127.0.0.1:{port}{path}",
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urlopen(req, timeout=3.0) as res:
            return res.status, json.loads(res.read().decode("utf-8"))
    except HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))


def _wait_until(predicate, *, timeout_s: float = 1.5, step_s: float = 0.02) -> bool:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(step_s)
    return bool(predicate())


class TestBridgeAnimationsHttpAndTray(unittest.TestCase):
    """Pruebas de integracion para bucle RAM en BridgeState, /api/animations, SSE y Tray."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.profiles_dir = Path(self._tmp.name)
        (self.profiles_dir / "system_settings.local.json").write_text(
            json.dumps({"startup_lighting": {"enabled": False}}),
            encoding="utf-8",
        )
        self.transport = _DisconnectableAnimationTransport()
        self.audio_backend = _FakeAudioBackend()
        self.audio_monitor = WindowsAudioMonitor(backend=self.audio_backend)
        self.raw_monitor = DropCtrlRawInputMonitor(on_event=lambda _evt: None)
        self.state = self._make_state()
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

    def _make_state(self) -> BridgeState:
        return BridgeState(
            client_factory=lambda: CtrlV2XapClient(transport=self.transport),
            interface_probe=lambda *_args: (
                None
                if self.transport.usb_unplugged
                else {
                    "vid": 0x359B,
                    "pid": 0x0009,
                    "version": 0x0200,
                    "usage_page": 0xFF51,
                    "usage": 0x0058,
                }
            ),
            all_interfaces_probe=lambda *_args: [],
            audio_monitor=self.audio_monitor,
            raw_input_monitor=self.raw_monitor,
            profiles_dir=self.profiles_dir,
        )

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2.0)
        self.state.close()
        self._tmp.cleanup()

    def test_tray_exposes_touch_and_stop_animation_ids(self) -> None:
        self.assertEqual(ID_TOGGLE_TOUCH_REACTIVE, 1023)
        self.assertEqual(ID_STOP_ANIMATIONS, 1024)
        self.assertTrue(callable(Win32TrayIcon.update_state))

        called: list[str] = []
        icon = Win32TrayIcon(
            base_url=f"http://127.0.0.1:{self.port}",
            status_getter=self.state.get_status,
            on_reconnect=lambda: called.append("reconnect"),
            on_stop_overlay=lambda: called.append("stop_overlay"),
            on_exit=lambda: called.append("exit"),
            on_toggle_touch_reactive=lambda: self.state.handle_animation_action(
                {
                    "action": "set_touch_reactive",
                    "enabled": not bool(self.state.get_animations_payload()["touch_reactive_enabled"]),
                }
            ),
            on_stop_animations=lambda: self.state.handle_animation_action({"action": "stop_all"}),
        )
        icon.update_state(self.state.get_status())
        self.assertIsNotNone(icon._on_toggle_touch_reactive)
        self.assertIsNotNone(icon._on_stop_animations)

        icon._on_toggle_touch_reactive()
        self.assertFalse(self.state.get_animations_payload()["touch_reactive_enabled"])
        icon._on_stop_animations()
        self.assertEqual(self.transport.eeprom_saves, 0)

    def test_animations_crud_presets_touch_volume_and_zero_eeprom(self) -> None:
        st, initial = _http_get_json(self.port, "/api/animations")
        self.assertEqual(st, 200)
        self.assertIn("touch_reactive_enabled", initial)
        self.assertIn("target_fps", initial)
        self.assertIn("touch_backend", initial)
        self.assertIn("audio", initial)
        self.assertIn("engine", initial)
        self.assertIn("tracks", initial)
        self.assertIn("presets", initial)
        self.assertIn("volume_f1_f12_osd", initial["presets"])
        self.assertIn("touch_ripple_all", initial["presets"])

        # add_track
        st, added = _http_post_json(
            self.port,
            "/api/animations",
            {
                "action": "add_track",
                "track": {
                    "id": "custom_pulse",
                    "name": "Pulso ESC",
                    "scope": "compositor_layer",
                    "scope_id": "base",
                    "target_mode": "multi_key",
                    "leds": [0],
                    "effect": "fade_in_out",
                    "params": {"period_ms": 300, "color": [0, 255, 255, 255], "min_alpha": 51},
                    "enabled": True,
                },
            },
        )
        self.assertEqual(st, 200)
        ids = [t["id"] for t in added["tracks"]]
        self.assertIn("custom_pulse", ids)

        # update_track + toggle_track
        st, updated = _http_post_json(
            self.port,
            "/api/animations",
            {
                "action": "update_track",
                "track": {
                    "id": "custom_pulse",
                    "name": "Pulso ESC v2",
                    "scope": "compositor_layer",
                    "scope_id": "base",
                    "target_mode": "multi_key",
                    "leds": [0],
                    "effect": "on_off",
                    "params": {"on_ms": 150, "off_ms": 150, "color_on": [255, 128, 0, 255]},
                    "enabled": True,
                },
            },
        )
        self.assertEqual(st, 200)
        track_row = next(t for t in updated["tracks"] if t["id"] == "custom_pulse")
        self.assertEqual(track_row["effect"], "on_off")

        st, toggled = _http_post_json(
            self.port,
            "/api/animations",
            {"action": "toggle_track", "id": "custom_pulse", "enabled": False},
        )
        self.assertEqual(st, 200)
        track_row = next(t for t in toggled["tracks"] if t["id"] == "custom_pulse")
        self.assertFalse(track_row["enabled"])

        # Persistencia en animations.local.json al recargar estado
        touch_on, fps, loaded_tracks = load_animations_store(self.profiles_dir)
        self.assertTrue(touch_on)
        self.assertEqual(fps, 30)
        self.assertTrue(any(t.id == "custom_pulse" and not t.enabled for t in loaded_tracks))

        # Errores de validacion devuelven HTTP 400
        st, bad_err = _http_post_json(
            self.port,
            "/api/animations",
            {"action": "unknown_verb"},
        )
        self.assertEqual(st, 400)
        self.assertIn("error", bad_err)

        st, bad_track = _http_post_json(
            self.port,
            "/api/animations",
            {"action": "add_track", "track": {"id": "bad", "name": "Bad", "effect": "nope"}},
        )
        self.assertEqual(st, 400)

        # delete_track
        st, deleted = _http_post_json(
            self.port,
            "/api/animations",
            {"action": "delete_track", "id": "custom_pulse"},
        )
        self.assertEqual(st, 200)
        self.assertNotIn("custom_pulse", [t["id"] for t in deleted["tracks"]])

        # load_preset volume_f1_f12_osd + simulate_volume
        st, preset_res = _http_post_json(
            self.port,
            "/api/animations",
            {"action": "load_preset", "preset_id": "volume_f1_f12_osd"},
        )
        self.assertEqual(st, 200)
        self.assertTrue(any(t["id"] == "volume_f1_f12_osd" and t["enabled"] for t in preset_res["tracks"]))

        st, sim_vol = _http_post_json(
            self.port,
            "/api/animations",
            {"action": "simulate_volume", "level": 0.75, "muted": False},
        )
        self.assertEqual(st, 200)
        self.assertAlmostEqual(sim_vol["audio"]["level"], 0.75, places=2)

        f1_idx = KEY_LED_INDEX["F1"]
        f9_idx = KEY_LED_INDEX["F9"]
        f12_idx = KEY_LED_INDEX["F12"]
        ok_vol = _wait_until(
            lambda: self.transport.overlay_pixels[0][f1_idx].a > 0
            and self.transport.overlay_pixels[0][f9_idx].a > 0
        )
        self.assertTrue(ok_vol)
        self.assertEqual(self.transport.overlay_pixels[0][f12_idx], RgbaPixel.transparent())

        # simulate_volume reset a None restaura lectura real
        st, sim_reset = _http_post_json(
            self.port,
            "/api/animations",
            {"action": "simulate_volume", "level": None},
        )
        self.assertEqual(st, 200)
        self.assertFalse(sim_reset["audio"]["simulated"])

        # load_preset touch_ripple_all + simulate_touch + set_touch_reactive
        st, _ = _http_post_json(
            self.port,
            "/api/animations",
            {"action": "load_preset", "preset_id": "touch_ripple_all"},
        )
        self.assertEqual(st, 200)
        space_idx = KEY_LED_INDEX["SPC"]
        st, _ = _http_post_json(
            self.port,
            "/api/animations",
            {"action": "simulate_touch", "led_index": space_idx, "pressed": True},
        )
        self.assertEqual(st, 200)
        self.assertTrue(_wait_until(lambda: self.transport.overlay_pixels[0][space_idx].a > 0))

        st, touch_off = _http_post_json(
            self.port,
            "/api/animations",
            {"action": "set_touch_reactive", "enabled": False},
        )
        self.assertEqual(st, 200)
        self.assertFalse(touch_off["touch_reactive_enabled"])
        _, full_status = _http_get_json(self.port, "/api/status")
        self.assertFalse(full_status["touch_reactive_enabled"])

        # Con touch_reactive deshabilitado, ni simulate_touch ni inject_event iluminan teclas
        key_suppressed = KEY_LED_INDEX["J"]
        self.assertEqual(self.transport.overlay_pixels[0][key_suppressed], RgbaPixel.transparent())
        st, _ = _http_post_json(
            self.port,
            "/api/animations",
            {"action": "simulate_touch", "led_index": key_suppressed, "pressed": True},
        )
        self.assertEqual(st, 200)
        self.raw_monitor.inject_event(key_suppressed, pressed=True)
        time.sleep(0.08)
        self.assertEqual(self.transport.overlay_pixels[0][key_suppressed], RgbaPixel.transparent())

        # Al rehabilitar touch_reactive vuelve a responder ante eventos crudos
        st, touch_on = _http_post_json(
            self.port,
            "/api/animations",
            {"action": "set_touch_reactive", "enabled": True},
        )
        self.assertEqual(st, 200)
        self.assertTrue(touch_on["touch_reactive_enabled"])
        self.raw_monitor.inject_event(key_suppressed, pressed=True)
        self.assertTrue(_wait_until(lambda: self.transport.overlay_pixels[0][key_suppressed].a > 0))

        # stop_all detiene animaciones en RAM con 0 escrituras EEPROM
        st, stopped = _http_post_json(self.port, "/api/animations", {"action": "stop_all"})
        self.assertEqual(st, 200)
        self.assertTrue(all(not t["enabled"] for t in stopped["tracks"]))
        self.assertTrue(
            _wait_until(lambda: all(px == RgbaPixel.transparent() for px in self.transport.overlay_pixels[0]))
        )
        _, status_after_stop = _http_get_json(self.port, "/api/status")
        self.assertEqual(status_after_stop["animations"]["active_track_count"], 0)
        self.assertEqual(self.transport.eeprom_saves, 0)

    def test_audio_monitor_sampling_in_anim_loop_real_time(self) -> None:
        self.audio_backend.level = 0.20
        st, _ = _http_post_json(
            self.port,
            "/api/animations",
            {"action": "load_preset", "preset_id": "volume_f1_f12_osd"},
        )
        self.assertEqual(st, 200)

        f1_idx = KEY_LED_INDEX["F1"]
        f10_idx = KEY_LED_INDEX["F10"]
        # Esperar baseline inicial del muestreo de audio y luego simular cambio real de volumen
        self.assertTrue(_wait_until(lambda: self.audio_backend.calls >= 1))
        self.audio_backend.level = 0.25
        self.assertTrue(_wait_until(lambda: self.transport.overlay_pixels[0][f1_idx].a > 0))

        # Sube volumen real en backend sin HTTP simulate_volume; el bucle debe muestrearlo
        self.audio_backend.level = 0.90
        self.assertTrue(_wait_until(lambda: self.transport.overlay_pixels[0][f10_idx].a > 0))
        self.assertEqual(self.transport.eeprom_saves, 0)

    def _start_sse_collector(
        self,
    ) -> tuple[queue.Queue[tuple[str, float, dict[str, Any]]], threading.Event, threading.Thread]:
        received: queue.Queue[tuple[str, float, dict[str, Any]]] = queue.Queue()
        stop_sse = threading.Event()

        def _sse_reader() -> None:
            with urlopen(f"http://127.0.0.1:{self.port}/api/events", timeout=5.0) as resp:
                evt_name = ""
                data_lines: list[str] = []
                while not stop_sse.is_set():
                    raw = resp.readline()
                    if not raw:
                        break
                    line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
                    if line.startswith("event:"):
                        evt_name = line[6:].strip()
                    elif line.startswith("data:"):
                        data_lines.append(line[5:].strip())
                    elif line == "" and evt_name:
                        try:
                            payload = json.loads("\n".join(data_lines) or "{}")
                        except json.JSONDecodeError:
                            payload = {}
                        received.put((evt_name, time.monotonic(), payload))
                        evt_name = ""
                        data_lines = []

        sse_thread = threading.Thread(target=_sse_reader, daemon=True)
        sse_thread.start()
        saw_initial = False
        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline:
            try:
                ev, _, _ = received.get(timeout=0.5)
                if ev in ("hello", "status"):
                    saw_initial = True
                    break
            except queue.Empty:
                pass
        self.assertTrue(saw_initial)
        return received, stop_sse, sse_thread

    def test_sse_emits_animations_updated_and_throttled_animation_frame(self) -> None:
        received, stop_sse, sse_thread = self._start_sse_collector()
        try:
            # Activar pista continua para generar animations_updated y multiples animation_frame
            st, _ = _http_post_json(
                self.port,
                "/api/animations",
                {
                    "action": "add_track",
                    "track": {
                        "id": "sse_breathe",
                        "name": "SSE Breathe",
                        "scope": "compositor_layer",
                        "scope_id": "base",
                        "target_mode": "multi_key",
                        "leds": [0, 1],
                        "effect": "fade_in_out",
                        "params": {"period_ms": 220, "color": [0, 200, 255, 255]},
                        "enabled": True,
                    },
                },
            )
            self.assertEqual(st, 200)

            saw_updated = False
            frame_times: list[float] = []
            last_frame_payload: dict[str, Any] = {}
            collect_until = time.monotonic() + 0.65
            while time.monotonic() < collect_until:
                try:
                    ev, ts, pl = received.get(timeout=0.1)
                except queue.Empty:
                    continue
                if ev == "animations_updated":
                    saw_updated = True
                elif ev == "animation_frame":
                    frame_times.append(ts)
                    last_frame_payload = pl
                    if saw_updated and len(frame_times) >= 3:
                        break

            self.assertTrue(saw_updated)
            self.assertGreaterEqual(len(frame_times), 3)
            self.assertEqual(len(last_frame_payload.get("pixels", [])), LED_COUNT)
            self.assertIn("audio", last_frame_payload)
            self.assertIn("engine", last_frame_payload)

            # Verificar throttle >= ~80ms (margen de jitter scheduler 65ms)
            gaps = [b - a for a, b in zip(frame_times, frame_times[1:])]
            for gap in gaps:
                self.assertGreaterEqual(gap, 0.065)
        finally:
            stop_sse.set()
            _http_post_json(self.port, "/api/animations", {"action": "stop_all"})
            sse_thread.join(timeout=1.5)

    def test_sse_finite_animation_completion_emits_final_settle_frame_and_single_idle_update(self) -> None:
        st, _ = _http_post_json(
            self.port,
            "/api/overlay/apply",
            {
                "layer": 0,
                "auto_enable": True,
                "updates": {"0": [0, 40, 160, 255]},
            },
        )
        self.assertEqual(st, 200)
        self.assertEqual(self.transport.overlay_pixels[0][0], RgbaPixel(0, 40, 160, 255))

        received, stop_sse, sse_thread = self._start_sse_collector()
        try:
            st, _ = _http_post_json(
                self.port,
                "/api/animations",
                {
                    "action": "add_track",
                    "track": {
                        "id": "finite_once",
                        "name": "Finite Once",
                        "scope": "compositor_layer",
                        "scope_id": "base",
                        "target_mode": "single_key",
                        "leds": [0],
                        "effect": "fade_in_out",
                        "params": {
                            "color": [255, 0, 0, 255],
                            "fade_in_ms": 35,
                            "hold_ms": 35,
                            "fade_out_ms": 50,
                            "once": True,
                        },
                        "blend_mode": "alpha",
                        "enabled": True,
                    },
                },
            )
            self.assertEqual(st, 200)

            active_updates: list[dict[str, Any]] = []
            idle_updates: list[dict[str, Any]] = []
            settle_frames: list[dict[str, Any]] = []
            idle_seen_at: float | None = None
            deadline = time.monotonic() + 1.5
            while time.monotonic() < deadline:
                if idle_seen_at is not None and (time.monotonic() - idle_seen_at) >= 0.25:
                    break
                try:
                    ev, ts, pl = received.get(timeout=0.05)
                except queue.Empty:
                    continue
                if ev == "animations_updated":
                    has_work = bool((pl.get("engine") or {}).get("has_work"))
                    if has_work:
                        active_updates.append(pl)
                    elif active_updates:
                        idle_updates.append(pl)
                        if idle_seen_at is None:
                            idle_seen_at = ts
                elif ev == "animation_frame":
                    eng = pl.get("engine") or {}
                    if not eng.get("has_work"):
                        settle_frames.append(pl)

            self.assertGreaterEqual(len(active_updates), 1)
            self.assertEqual(len(idle_updates), 1, f"Se esperaba 1 animations_updated de cierre, got {len(idle_updates)}")
            self.assertGreaterEqual(len(settle_frames), 1, "Falta animation_frame final al completar pista finita")
            self.assertEqual(settle_frames[-1]["pixels"][0], [0, 40, 160, 255])
            self.assertEqual(self.transport.overlay_pixels[0][0], RgbaPixel(0, 40, 160, 255))
        finally:
            stop_sse.set()
            _http_post_json(self.port, "/api/animations", {"action": "stop_all"})
            sse_thread.join(timeout=1.5)

    def test_notify_animation_blinks_without_wiping_base_and_cleans_up_on_ack_and_ttl(self) -> None:
        esc_idx = KEY_LED_INDEX["ESC"]
        other_idx = KEY_LED_INDEX["A"]

        # Fijar capa base L0 en dos teclas: ESC azul, A verde
        st, _ = _http_post_json(
            self.port,
            "/api/overlay/apply",
            {
                "layer": 0,
                "auto_enable": True,
                "updates": {
                    str(esc_idx): [0, 0, 120, 255],
                    str(other_idx): [0, 120, 0, 255],
                },
            },
        )
        self.assertEqual(st, 200)
        self.assertEqual(self.transport.overlay_pixels[0][esc_idx], RgbaPixel(0, 0, 120, 255))
        self.assertEqual(self.transport.overlay_pixels[0][other_idx], RgbaPixel(0, 120, 0, 255))

        # Especificaciones de animacion invalidas en /api/notify devuelven HTTP 400 (sin HTTP 500)
        bad_specs: list[dict[str, Any]] = [
            {"effect": "on_off", "on_ms": 0},
            {"effect": "on_off", "leds": 123},
            {"effect": "on_off", "leds": ["not_an_int"]},
            {"effect": "on_off", "priority": None},
        ]
        for bad_anim in bad_specs:
            st, bad_notify = _http_post_json(
                self.port,
                "/api/notify",
                {
                    "title": "Bad anim",
                    "led_indices": [esc_idx],
                    "color": [255, 0, 0, 255],
                    "animation": bad_anim,
                },
            )
            self.assertEqual(st, 400, f"Se esperaba HTTP 400 para {bad_anim!r}")
            self.assertIn("error", bad_notify)

        # Alerta con animacion on_off parpadeante en ESC
        st, notify_res = _http_post_json(
            self.port,
            "/api/notify",
            {
                "title": "Build fallo",
                "led_indices": [esc_idx],
                "color": [255, 0, 0, 255],
                "ttl_seconds": 5,
                "animation": {"effect": "on_off", "on_ms": 110, "off_ms": 110, "blend_mode": "alpha"},
            },
        )
        self.assertEqual(st, 200)
        self.assertIsNotNone(notify_res.get("active_alert"))
        self.assertTrue(
            any(t["id"] == "ephem_alert" and t.get("ephemeral") for t in self.state.get_animations_payload()["tracks"])
        )

        # Observar fase ON (rojo) y fase OFF (azul de base intacto) mientras tecla A sigue verde
        saw_on = False
        saw_off = False
        deadline = time.monotonic() + 0.8
        while time.monotonic() < deadline and not (saw_on and saw_off):
            px_esc = self.transport.overlay_pixels[0][esc_idx]
            px_a = self.transport.overlay_pixels[0][other_idx]
            self.assertEqual(px_a, RgbaPixel(0, 120, 0, 255))
            if px_esc.r >= 180 and px_esc.b < 40:
                saw_on = True
            elif px_esc.b >= 100 and px_esc.r < 40:
                saw_off = True
            time.sleep(0.025)
        self.assertTrue(saw_on)
        self.assertTrue(saw_off)

        # ACK limpia ephem_alert y restaura base inmediatamente
        st, _ = _http_post_json(self.port, "/api/alerts/ack", {})
        self.assertEqual(st, 200)
        self.assertFalse(
            any(t["id"] == "ephem_alert" for t in self.state.get_animations_payload()["tracks"])
        )
        self.assertTrue(_wait_until(lambda: self.transport.overlay_pixels[0][esc_idx] == RgbaPixel(0, 0, 120, 255)))

        # Segunda alerta con TTL corto debe limpiar ephem_alert al caducar
        st, _ = _http_post_json(
            self.port,
            "/api/notify",
            {
                "title": "TTL Test",
                "led_indices": [esc_idx],
                "color": [255, 80, 0, 255],
                "ttl_seconds": 1,
                "animation": {"effect": "fade_in_out", "period_ms": 180},
            },
        )
        self.assertEqual(st, 200)
        self.assertTrue(
            any(t["id"] == "ephem_alert" for t in self.state.get_animations_payload()["tracks"])
        )
        self.assertTrue(
            _wait_until(
                lambda: not any(t["id"] == "ephem_alert" for t in self.state.get_animations_payload()["tracks"]),
                timeout_s=2.0,
            )
        )
        self.assertTrue(_wait_until(lambda: self.transport.overlay_pixels[0][esc_idx] == RgbaPixel(0, 0, 120, 255)))
        self.assertEqual(self.transport.eeprom_saves, 0)

    def test_window_rule_and_whatsapp_rule_ephemeral_animations(self) -> None:
        # Guardar regla de ventana con animacion y habilitar auto_enabled
        rule = WindowRule(
            id="code_anim",
            name="VS Code Pulse",
            enabled=True,
            priority=500,
            process_match="code.exe",
            zone_colors={"wasd": [0, 255, 180, 255]},
            animation={"effect": "fade_in_out", "period_ms": 220, "min_alpha": 51},
        )
        st, _ = _http_post_json(self.port, "/api/profiles/config", {"auto_enabled": True})
        self.assertEqual(st, 200)
        st, _ = _http_post_json(self.port, "/api/profiles/rule", rule.to_dict())
        self.assertEqual(st, 200)

        st, _ = _http_post_json(
            self.port,
            "/api/profiles/evaluate",
            {"process_name": "Code.exe", "window_title": "DROP_CTRL", "exe_path": "C:/Code.exe"},
        )
        self.assertEqual(st, 200)
        anim_data = self.state.get_animations_payload()
        self.assertTrue(any(t["id"] == "ephem_profile" and t.get("ephemeral") for t in anim_data["tracks"]))

        # No debe persistir pistas efimeras en animations.local.json
        _, _, disk_tracks = load_animations_store(self.profiles_dir)
        self.assertFalse(any(t.id == "ephem_profile" for t in disk_tracks))

        # Simular cambio a ventana sin regla limpia ephem_profile
        st, _ = _http_post_json(
            self.port,
            "/api/profiles/evaluate",
            {"process_name": "notepad.exe", "window_title": "Notas", "exe_path": "C:/notepad.exe"},
        )
        self.assertEqual(st, 200)
        anim_data = self.state.get_animations_payload()
        self.assertFalse(any(t["id"] == "ephem_profile" for t in anim_data["tracks"]))

        # WhatsApp visual test con animacion on_off
        st, _ = _http_post_json(
            self.port,
            "/api/whatsapp/config",
            {
                "auto_enabled": True,
                "zone_colors": {"f_row": [37, 211, 102, 255]},
                "animation": {"effect": "on_off", "on_ms": 120, "off_ms": 120},
            },
        )
        self.assertEqual(st, 200)
        st, _ = _http_post_json(self.port, "/api/whatsapp/evaluate", {"action": "test_visual"})
        self.assertEqual(st, 200)
        self.assertTrue(
            any(t["id"] == "ephem_whatsapp" and t.get("ephemeral") for t in self.state.get_animations_payload()["tracks"])
        )

        st, _ = _http_post_json(self.port, "/api/whatsapp/evaluate", {"action": "clear"})
        self.assertEqual(st, 200)
        self.assertFalse(
            any(t["id"] == "ephem_whatsapp" for t in self.state.get_animations_payload()["tracks"])
        )
        self.assertEqual(self.transport.eeprom_saves, 0)

    def test_hardware_overlay_layer_animation_budget_and_cleanup(self) -> None:
        # Presupuesto ESTANDAR escala blanco puro en capa L2
        st, _ = _http_post_json(
            self.port,
            "/api/brightness",
            {"brightness_mode": "ESTANDAR", "max_power_budget_pct": 15, "master_gain": 1.0},
        )
        self.assertEqual(st, 200)

        st, _ = _http_post_json(
            self.port,
            "/api/animations",
            {
                "action": "add_track",
                "track": {
                    "id": "hw_l2_pulse",
                    "name": "Hardware L2",
                    "scope": "hardware_layer",
                    "scope_id": "2",
                    "target_mode": "region",
                    "region": "all",
                    "leds": [],
                    "effect": "fade_in_out",
                    "params": {"period_ms": 200, "color": [255, 255, 255, 255], "min_alpha": 102},
                    "enabled": True,
                },
            },
        )
        self.assertEqual(st, 200)

        self.assertTrue(
            _wait_until(lambda: self.transport.layer_enables.get(2, False) and self.transport.overlay_pixels[2][0].a > 0)
        )
        px = self.transport.overlay_pixels[2][0]
        self.assertGreater(px.r, 0)
        self.assertLessEqual(px.r, 140)
        self.assertLessEqual(compute_frame_power_ratio(self.transport.overlay_pixels[2]), 0.16)

        # Escritura estatica y cambio de brillo sobre L2 no deben borrar la animacion ni provocar flicker
        st, _ = _http_post_json(
            self.port,
            "/api/overlay/apply",
            {
                "layer": 2,
                "led": 5,
                "color": [0, 200, 0, 255],
                "auto_enable": False,
                "brightness_mode": "ESTANDAR",
                "budget_pct": 15,
            },
        )
        self.assertEqual(st, 200)
        self.assertGreater(self.transport.overlay_pixels[2][0].a, 0)
        self.assertGreater(self.transport.overlay_pixels[2][5].g, self.transport.overlay_pixels[2][5].r)
        st, _ = _http_post_json(
            self.port,
            "/api/brightness",
            {"brightness_mode": "ESTANDAR", "max_power_budget_pct": 15, "master_gain": 0.9, "apply_now": True},
        )
        self.assertEqual(st, 200)
        self.assertGreater(self.transport.overlay_pixels[2][0].a, 0)
        self.assertGreater(self.transport.overlay_pixels[2][5].g, self.transport.overlay_pixels[2][5].r)

        # Al borrar pista de hardware_layer se limpia la capa L2
        st, _ = _http_post_json(
            self.port,
            "/api/animations",
            {"action": "delete_track", "id": "hw_l2_pulse"},
        )
        self.assertEqual(st, 200)
        self.assertTrue(
            _wait_until(
                lambda: self.transport.overlay_pixels[2][0] == RgbaPixel.transparent()
                and not self.transport.layer_enables.get(2, False)
            )
        )
        self.assertEqual(self.transport.eeprom_saves, 0)

    def test_anim_loop_survives_usb_disconnect_and_resumes_on_reconnect(self) -> None:
        st, _ = _http_post_json(
            self.port,
            "/api/animations",
            {
                "action": "add_track",
                "track": {
                    "id": "usb_resilient",
                    "name": "USB Resilient",
                    "scope": "compositor_layer",
                    "scope_id": "base",
                    "target_mode": "multi_key",
                    "leds": [0],
                    "effect": "fade_in_out",
                    "params": {"period_ms": 200, "color": [0, 255, 255, 255], "min_alpha": 76},
                    "enabled": True,
                },
            },
        )
        self.assertEqual(st, 200)
        self.assertTrue(_wait_until(lambda: self.transport.overlay_pixels[0][0].a > 0))
        self.assertTrue(self.state._anim_thread is not None and self.state._anim_thread.is_alive())

        # Desconectar USB no debe matar _anim_thread
        self.transport.unplug_and_lose_ram()
        self.state.refresh_status()
        time.sleep(0.15)
        self.assertTrue(self.state._anim_thread.is_alive())

        # Reconectar y restaurar RAM de animaciones sin escribir EEPROM
        self.transport.replug_usb()
        st, _ = _http_post_json(self.port, "/api/reconnect", {})
        self.assertEqual(st, 200)
        self.assertTrue(_wait_until(lambda: self.transport.overlay_pixels[0][0].a > 0))
        self.assertEqual(self.transport.eeprom_saves, 0)

    def test_on_off_usb_reconnect_during_off_phase_resumes_lighting(self) -> None:
        # Pistas on_off sincronizadas en L0 (base) y L2 (hardware_layer) con ventana OFF amplia
        st, _ = _http_post_json(
            self.port,
            "/api/animations",
            {
                "action": "add_track",
                "track": {
                    "id": "blink_l0",
                    "name": "Blink L0",
                    "scope": "compositor_layer",
                    "scope_id": "base",
                    "target_mode": "multi_key",
                    "leds": [0],
                    "effect": "on_off",
                    "params": {
                        "on_ms": 110,
                        "off_ms": 260,
                        "color_on": [255, 40, 0, 255],
                        "color_off": [0, 0, 0, 0],
                    },
                    "enabled": True,
                },
            },
        )
        self.assertEqual(st, 200)
        st, _ = _http_post_json(
            self.port,
            "/api/animations",
            {
                "action": "add_track",
                "track": {
                    "id": "blink_l2",
                    "name": "Blink L2",
                    "scope": "hardware_layer",
                    "scope_id": "2",
                    "target_mode": "multi_key",
                    "leds": [1],
                    "effect": "on_off",
                    "params": {
                        "on_ms": 110,
                        "off_ms": 260,
                        "color_on": [0, 200, 255, 255],
                        "color_off": [0, 0, 0, 0],
                    },
                    "enabled": True,
                },
            },
        )
        self.assertEqual(st, 200)

        # Confirmar fase ON en hardware antes de desconectar
        self.assertTrue(
            _wait_until(
                lambda: self.transport.overlay_pixels[0][0].r >= 180
                and self.transport.overlay_pixels[2][1].b >= 180,
                timeout_s=1.0,
            )
        )

        # Desconectar y perder RAM cuando cache aun conserva pixeles ON
        self.transport.unplug_and_lose_ram()
        self.state.refresh_status()

        def _both_in_off_phase() -> bool:
            with self.state._anim_lock:
                frame = self.state._anim_engine.evaluate_targets(time.monotonic())
            return (
                ("compositor_layer", "base") not in frame
                and ("hardware_layer", "2") not in frame
            )

        # Esperar inicio de fase OFF y reconectar mientras ambas pistas estan en OFF
        self.assertTrue(_wait_until(_both_in_off_phase, timeout_s=1.0, step_s=0.008))
        self.transport.replug_usb()
        st, _ = _http_post_json(self.port, "/api/reconnect", {})
        self.assertEqual(st, 200)

        # Al entrar en la siguiente fase ON, ambas capas deben volver a iluminarse en RAM
        self.assertTrue(
            _wait_until(
                lambda: self.transport.overlay_pixels[0][0].r >= 180
                and self.transport.overlay_pixels[2][1].b >= 180,
                timeout_s=1.0,
            )
        )
        self.assertEqual(self.transport.eeprom_saves, 0)

    def test_finite_ephemeral_rule_animations_suppress_while_active_and_fallback_to_static(self) -> None:
        esc_idx = KEY_LED_INDEX["ESC"]
        w_idx = KEY_LED_INDEX["W"]

        # Base azul en ESC
        st, _ = _http_post_json(
            self.port,
            "/api/overlay/apply",
            {
                "layer": 0,
                "auto_enable": True,
                "updates": {str(esc_idx): [0, 0, 120, 255]},
            },
        )
        self.assertEqual(st, 200)
        self.assertEqual(self.transport.overlay_pixels[0][esc_idx], RgbaPixel(0, 0, 120, 255))

        # 1) ephem_alert finito (repeat_count=1): rojo ON -> transparente OFF (suprime alerta amarilla -> muestra base azul) -> finaliza y vuelve a alerta amarilla estatica
        st, _ = _http_post_json(
            self.port,
            "/api/notify",
            {
                "title": "Finite Alert",
                "led_indices": [esc_idx],
                "color": [180, 180, 0, 255],
                "ttl_seconds": 5,
                "animation": {
                    "effect": "on_off",
                    "on_ms": 90,
                    "off_ms": 90,
                    "color_on": [180, 0, 0, 255],
                    "color_off": [0, 0, 0, 0],
                    "repeat_count": 1,
                },
            },
        )
        self.assertEqual(st, 200)
        self.assertTrue(
            any(t["id"] == "ephem_alert" and t.get("ephemeral") for t in self.state.get_animations_payload()["tracks"])
        )

        # Verificacion determinista de supresion en ON, OFF activo y fallback tras completar
        with self.state._lock:
            with self.state._anim_lock:
                alert_start = self.state._anim_engine._start_times[
                    self.state._anim_engine._track_key("ephem_alert", True)
                ]
            g_on, anim_on, _, _, _, sup_on = self.state._evaluate_engine_snapshot(alert_start + 0.04)
            px_on, _ = self.state._compose_l0_with_animations_locked(grouped=g_on, suppressed_layers=sup_on)
            g_off, anim_off, _, _, _, sup_off = self.state._evaluate_engine_snapshot(alert_start + 0.13)
            px_off, _ = self.state._compose_l0_with_animations_locked(grouped=g_off, suppressed_layers=sup_off)
            g_done, anim_done, _, _, _, sup_done = self.state._evaluate_engine_snapshot(alert_start + 0.25)
            px_done, _ = self.state._compose_l0_with_animations_locked(grouped=g_done, suppressed_layers=sup_done)

        self.assertTrue(anim_on)
        self.assertIn("alert", sup_on)
        self.assertEqual(px_on[esc_idx], RgbaPixel(180, 0, 0, 255))
        self.assertTrue(anim_off)
        self.assertIn("alert", sup_off)
        self.assertEqual(px_off[esc_idx], RgbaPixel(0, 0, 120, 255))
        self.assertFalse(anim_done)
        self.assertNotIn("alert", sup_done)
        self.assertEqual(px_done[esc_idx], RgbaPixel(180, 180, 0, 255))

        # En vivo el bucle _anim_loop debe terminar asentando el color estatico de la regla en RAM
        self.assertTrue(
            _wait_until(
                lambda: self.transport.overlay_pixels[0][esc_idx] == RgbaPixel(180, 180, 0, 255),
                timeout_s=2.0,
            )
        )
        st, _ = _http_post_json(self.port, "/api/alerts/ack", {})
        self.assertEqual(st, 200)

        # 2) ephem_profile finito (once=True): suprime capa estatica app_profile mientras dura y restaura color estatico al terminar
        rule = WindowRule(
            id="code_once",
            name="VS Code Once",
            enabled=True,
            priority=500,
            process_match="code.exe",
            zone_colors={"wasd": [0, 180, 120, 255]},
            animation={
                "effect": "fade_in_out",
                "once": True,
                "color": [180, 40, 0, 255],
                "fade_in_ms": 50,
                "hold_ms": 60,
                "fade_out_ms": 50,
            },
        )
        st, _ = _http_post_json(self.port, "/api/profiles/config", {"auto_enabled": True})
        self.assertEqual(st, 200)
        st, _ = _http_post_json(self.port, "/api/profiles/rule", rule.to_dict())
        self.assertEqual(st, 200)
        st, _ = _http_post_json(
            self.port,
            "/api/profiles/evaluate",
            {"process_name": "Code.exe", "window_title": "DROP_CTRL", "exe_path": "C:/Code.exe"},
        )
        self.assertEqual(st, 200)

        with self.state._lock:
            with self.state._anim_lock:
                prof_start = self.state._anim_engine._start_times[
                    self.state._anim_engine._track_key("ephem_profile", True)
                ]
            g_act, anim_act, _, _, _, sup_act = self.state._evaluate_engine_snapshot(prof_start + 0.08)
            px_act, _ = self.state._compose_l0_with_animations_locked(grouped=g_act, suppressed_layers=sup_act)
            g_end, anim_end, _, _, _, sup_end = self.state._evaluate_engine_snapshot(prof_start + 0.25)
            px_end, _ = self.state._compose_l0_with_animations_locked(grouped=g_end, suppressed_layers=sup_end)

        self.assertTrue(anim_act)
        self.assertIn("app_profile", sup_act)
        self.assertEqual(px_act[w_idx], RgbaPixel(180, 40, 0, 255))
        self.assertFalse(anim_end)
        self.assertNotIn("app_profile", sup_end)
        self.assertEqual(px_end[w_idx], RgbaPixel(0, 180, 120, 255))

        self.assertTrue(
            _wait_until(
                lambda: self.transport.overlay_pixels[0][w_idx] == RgbaPixel(0, 180, 120, 255),
                timeout_s=2.0,
            )
        )

        # APIs de guardado de reglas deben rechazar tiempos invalidos y overflow con HTTP 400
        for bad_anim in (
            {"effect": "on_off", "params": {"on_ms": 0}},
            {"effect": "fade_in_out", "period_ms": 10**400},
        ):
            st_p, err_p = _http_post_json(
                self.port,
                "/api/profiles/rule",
                {"id": "bad_p", "name": "Bad P", "process_match": "code.exe", "animation": bad_anim},
            )
            self.assertEqual(st_p, 400)
            self.assertIn("error", err_p)
            st_a, err_a = _http_post_json(
                self.port,
                "/api/alerts/rule",
                {
                    "id": "bad_a",
                    "name": "Bad A",
                    "trigger_type": "process_exit",
                    "process_match": "code.exe",
                    "animation": bad_anim,
                },
            )
            self.assertEqual(st_a, 400)
            self.assertIn("error", err_a)
            st_w, err_w = _http_post_json(
                self.port,
                "/api/whatsapp/config",
                {"auto_enabled": False, "animation": bad_anim},
            )
            self.assertEqual(st_w, 400)
            self.assertIn("error", err_w)

        self.assertEqual(self.transport.eeprom_saves, 0)

    def test_volume_osd_also_fn_layer_syncs_l1_preserves_cyan_and_clears_simulated(self) -> None:
        # Estado estatico preexistente en hardware L1 (capa Fn) dentro del tope ESTANDAR
        cyan = RgbaPixel(0, 165, 191, 255)
        black_fn = RgbaPixel(0, 0, 0, 255)
        self.transport.overlay_enabled = True
        self.transport.layer_enables[1] = True
        self.transport.overlay_pixels[1][51] = cyan
        for led in range(1, 13):
            self.transport.overlay_pixels[1][led] = black_fn

        self.audio_backend.level = 0.55
        self.audio_backend.muted = False

        # Simula estado de prueba residual que debe limpiarse al activar volumen F1..F12
        st, sim_snap = _http_post_json(
            self.port,
            "/api/animations",
            {"action": "simulate_volume", "level": 0.25, "muted": False},
        )
        self.assertEqual(st, 200)
        self.assertTrue(sim_snap["audio"]["simulated"])

        st, load_snap = _http_post_json(
            self.port,
            "/api/animations",
            {"action": "load_preset", "preset_id": "volume_f1_f12_osd", "replace": True},
        )
        self.assertEqual(st, 200)
        self.assertFalse(load_snap["audio"]["simulated"])
        vol_tracks = [t for t in load_snap["tracks"] if t["id"] == "volume_f1_f12_osd"]
        self.assertEqual(len(vol_tracks), 1)
        self.assertTrue(vol_tracks[0]["also_fn_layer"])

        self.assertTrue(
            _wait_until(
                lambda: (
                    self.transport.overlay_pixels[0][1].a == 255
                    and self.transport.overlay_pixels[0][1].g > 0
                    and self.transport.overlay_pixels[1][1] == self.transport.overlay_pixels[0][1]
                    and self.transport.overlay_pixels[1][51] == cyan
                ),
                timeout_s=2.0,
            )
        )

        # update_track tambien limpia simulate_volume previo y restaura L1 limpio al expirar OSD
        st, _ = _http_post_json(
            self.port,
            "/api/animations",
            {"action": "simulate_volume", "level": 0.35, "muted": False},
        )
        self.assertEqual(st, 200)
        updated_track = dict(vol_tracks[0])
        updated_track["params"] = {
            **updated_track["params"],
            "fade_in_ms": 20,
            "hold_ms": 50,
            "fade_out_ms": 20,
        }
        st, upd_snap = _http_post_json(
            self.port,
            "/api/animations",
            {"action": "update_track", "id": "volume_f1_f12_osd", "track": updated_track},
        )
        self.assertEqual(st, 200)
        self.assertFalse(upd_snap["audio"]["simulated"])
        self.assertTrue(
            _wait_until(
                lambda: (
                    self.transport.overlay_pixels[0][1] == RgbaPixel(0, 0, 0, 0)
                    and self.transport.overlay_pixels[1][1] == black_fn
                    and self.transport.overlay_pixels[1][51] == cyan
                    and self.transport.layer_enables[1] is True
                ),
                timeout_s=2.5,
            )
        )
        self.assertEqual(self.transport.eeprom_saves, 0)

    def test_raw_input_stays_active_for_volume_keys_when_touch_disabled(self) -> None:
        self.audio_backend.level = 0.65
        self.audio_backend.muted = False
        st, _ = _http_post_json(
            self.port,
            "/api/animations",
            {"action": "set_touch_reactive", "enabled": False},
        )
        self.assertEqual(st, 200)
        self.state.start_raw_input_monitor()
        self.assertFalse(self.raw_monitor.is_running)

        track = {
            "id": "vol_raw_wake",
            "name": "Vol Wake",
            "scope": "compositor_layer",
            "scope_id": "base",
            "target_mode": "custom_order",
            "leds": list(range(1, 13)),
            "region": "f_row",
            "effect": "volume_meter",
            "params": {
                "submode": "bar_and_color_shift",
                "display_mode": "osd",
                "fade_in_ms": 20,
                "hold_ms": 120,
                "fade_out_ms": 20,
            },
            "blend_mode": "alpha",
            "priority": 50,
            "enabled": True,
            "also_fn_layer": True,
        }
        st, add_snap = _http_post_json(self.port, "/api/animations", {"action": "add_track", "track": track})
        self.assertEqual(st, 200)
        self.assertFalse(add_snap["touch_reactive_enabled"])
        self.assertTrue(add_snap["touch_backend"]["running"])
        self.assertTrue(self.raw_monitor.is_running)

        # Esperar a que arranque y luego termine el preview OSD inicial
        self.assertTrue(
            _wait_until(
                lambda: self.transport.overlay_pixels[0][1].a > 0 and self.transport.layer_enables[1] is True,
                timeout_s=2.0,
            )
        )
        self.assertTrue(
            _wait_until(
                lambda: (
                    self.transport.overlay_pixels[0][1] == RgbaPixel(0, 0, 0, 0)
                    and self.transport.layer_enables[1] is False
                ),
                timeout_s=2.5,
            )
        )

        # Desactivar pista apaga raw_input si tacto tambien esta apagado
        st, off_snap = _http_post_json(
            self.port,
            "/api/animations",
            {"action": "toggle_track", "id": "vol_raw_wake", "enabled": False},
        )
        self.assertEqual(st, 200)
        self.assertFalse(off_snap["touch_backend"]["running"])
        self.assertFalse(self.raw_monitor.is_running)

        st, on_snap = _http_post_json(
            self.port,
            "/api/animations",
            {"action": "toggle_track", "id": "vol_raw_wake", "enabled": True},
        )
        self.assertEqual(st, 200)
        self.assertTrue(on_snap["touch_backend"]["running"])
        self.assertTrue(self.raw_monitor.is_running)
        self.assertTrue(
            _wait_until(
                lambda: self.transport.overlay_pixels[0][1].a > 0 and self.transport.layer_enables[1] is True,
                timeout_s=2.0,
            )
        )
        self.assertTrue(
            _wait_until(
                lambda: (
                    self.transport.overlay_pixels[0][1] == RgbaPixel(0, 0, 0, 0)
                    and self.transport.layer_enables[1] is False
                ),
                timeout_s=2.5,
            )
        )

        # Tecla normal no despierta ni volumen ni tacto cuando tacto esta apagado
        self.raw_monitor.inject_event(35, pressed=True, is_volume_key=False)
        time.sleep(0.08)
        self.assertEqual(self.transport.overlay_pixels[0][1], RgbaPixel(0, 0, 0, 0))
        self.assertEqual(self.transport.overlay_pixels[0][35], RgbaPixel(0, 0, 0, 0))

        # Evento HID Consumer (Fn+PgUp / Fn+PgDn) despierta barra en L0 y L1
        self.raw_monitor.inject_event(None, pressed=True, is_volume_key=True)
        self.assertTrue(
            _wait_until(
                lambda: (
                    self.transport.overlay_pixels[0][1].a == 255
                    and self.transport.overlay_pixels[0][1].g > 0
                    and self.transport.overlay_pixels[1][1] == self.transport.overlay_pixels[0][1]
                    and self.transport.layer_enables[1] is True
                ),
                timeout_s=2.0,
            )
        )
        self.assertEqual(self.transport.eeprom_saves, 0)


class TestAnimationsUiDecouplingContract(unittest.TestCase):
    def test_html_views_expose_animation_controls_with_strict_decoupling(self) -> None:
        web_dir = PROJECT_ROOT / "web"
        emoji_re = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]")
        inline_event_re = re.compile(r"\bon[a-z]+\s*=", re.IGNORECASE)
        script_re = re.compile(r"<script\b[^>]*>(.*?)</script>", re.IGNORECASE | re.DOTALL)

        for fname in (
            "index.html",
            "lighting.html",
            "profiles.html",
            "alerts.html",
            "whatsapp.html",
            "brightness.html",
        ):
            raw = (web_dir / fname).read_text(encoding="utf-8")
            self.assertNotIn("<style", raw.lower(), f"<style> detectado en {fname}")
            self.assertNotIn("style=", raw.lower(), f"style= inline detectado en {fname}")
            self.assertIsNone(
                inline_event_re.search(raw),
                f"Handler inline on*= detectado en {fname}",
            )
            self.assertIsNone(emoji_re.search(raw), f"Emoji detectado en {fname}")

            scripts = script_re.findall(raw)
            self.assertEqual(len(scripts), 2, f"Scripts inesperados en {fname}")
            self.assertEqual(scripts[0].strip(), "")
            self.assertIn("DOMContentLoaded", scripts[1])
            self.assertIn("window.CtrlStudio.init", scripts[1])
            self.assertLessEqual(len(scripts[1].strip().splitlines()), 3)

        lighting = (web_dir / "lighting.html").read_text(encoding="utf-8")
        alerts = (web_dir / "alerts.html").read_text(encoding="utf-8")
        whatsapp = (web_dir / "whatsapp.html").read_text(encoding="utf-8")
        profiles = (web_dir / "profiles.html").read_text(encoding="utf-8")
        style_css = (web_dir / "style.css").read_text(encoding="utf-8")
        core_js = (web_dir / "core.js").read_text(encoding="utf-8")

        self.assertIsNone(emoji_re.search(style_css), "Emoji detectado en web/style.css")
        self.assertIsNone(emoji_re.search(core_js), "Emoji detectado en web/core.js")

        for req_id in (
            "animationsCardTitle",
            "animTouchReactiveCheck",
            "animVolumeVal",
            "animEngineBadge",
            "animEngineStat",
            "animScopeSelect",
            "animTargetModeSelect",
            "animEffectSelect",
            "animFadeMinAlphaInput",
            "btnAnimUseSelection",
            "btnSaveAnimationTrack",
            "btnAnimPresetVolume",
            "btnStopAllAnimations",
            "btnSimTouch",
            "btnTestVol25",
            "btnTestVol85",
            "animTracksBody",
            "animSimWarning",
            "btnAnimExitSim",
            "quickVolBadge",
            "quickVolStyleSelect",
            "quickVolDisplaySelect",
            "quickVolTargetSelect",
            "quickVolColorLowInput",
            "quickVolColorMidInput",
            "quickVolColorHighInput",
            "quickVolAlsoFnCheck",
            "btnQuickVolApply",
            "btnQuickVolDisable",
            "animAdvancedDetails",
            "animAlsoFnLayerCheck",
        ):
            self.assertIn(f'id="{req_id}"', lighting, f"Falta id={req_id} en lighting.html")

        for chip_label in ("TECLA ACTUAL", "TODAS (87)", "PERIMETRO (32)", "F1..F12 VOLUMEN"):
            self.assertIn(chip_label, lighting)

        for req_id in (
            "alertAnimEffectSelect",
            "alertAnimColorBInput",
            "alertAnimSpeedInput",
            "alertAnimRepeatInput",
        ):
            self.assertIn(f'id="{req_id}"', alerts, f"Falta id={req_id} en alerts.html")

        for req_id in (
            "waAnimEffectSelect",
            "waAnimColorBInput",
            "waAnimSpeedInput",
            "waAnimRepeatInput",
        ):
            self.assertIn(f'id="{req_id}"', whatsapp, f"Falta id={req_id} en whatsapp.html")

        for req_id in (
            "ruleAnimEffectSelect",
            "ruleAnimColorBInput",
            "ruleAnimSpeedInput",
            "ruleAnimRepeatInput",
        ):
            self.assertIn(f'id="{req_id}"', profiles, f"Falta id={req_id} en profiles.html")

        for css_cls in (".anim-bar", ".anim-grid", ".anim-preset-row", ".anim-subgrid"):
            self.assertIn(css_cls, style_css)

        for js_marker in (
            "/api/animations",
            "animations_updated",
            "animation_frame",
            "onAnimationsUpdated",
            "onAnimationFrame",
            "Array.from(selected)",
            "min_alpha",
            "syncQuickVolumePanel",
            "also_fn_layer",
            "btnQuickVolApply",
        ):
            self.assertIn(js_marker, core_js)

        for chk_id in ("animEnabledCheck", "animFadeOnceCheck", "animShiftReverseCheck", "quickVolAlsoFnCheck", "animAlsoFnLayerCheck"):
            self.assertEqual(
                len(re.findall(rf'<label[^>]+for="{chk_id}"', lighting)),
                1,
                f"Se esperaba un unico <label for={chk_id}> en lighting.html",
            )
        self.assertIn(".swatch:disabled", style_css)
        self.assertIn(".field-caption", style_css)
        self.assertIn(".anim-sim-warning", style_css)
        self.assertIn(".anim-quick-grid", style_css)
        self.assertIn(".anim-advanced", style_css)

        node_bin = shutil.which("node")
        if node_bin:
            proc = subprocess.run(
                [node_bin, "--check", str(web_dir / "core.js")],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, f"node --check fallo: {proc.stderr}")

    def test_core_js_dom_runtime_behavior(self) -> None:
        node_bin = shutil.which("node")
        self.assertIsNotNone(node_bin, "Node.js requerido para validar runtime DOM de web/core.js")
        core_js_path = (PROJECT_ROOT / "web" / "core.js").as_posix()
        script = f"""
const fs = require("fs");
const vm = require("vm");
const assert = require("assert");

const coreCode = fs.readFileSync({json.dumps(core_js_path)}, "utf8");
const flushMicrotasks = async () => {{
  for (let i = 0; i < 12; i += 1) {{
    await new Promise((r) => setImmediate(r));
  }}
}};

function makeClassList(owner) {{
  const set = new Set();
  const sync = () => {{ owner._className = Array.from(set).join(" "); }};
  return {{
    _resetFrom(val) {{
      set.clear();
      for (const tok of String(val || "").split(/\\s+/).filter(Boolean)) set.add(tok);
    }},
    add(...args) {{ for (const a of args) set.add(a); sync(); }},
    remove(...args) {{ for (const a of args) set.delete(a); sync(); }},
    contains(c) {{ return set.has(c); }},
    toggle(c, force) {{
      const next = force === undefined ? !set.has(c) : Boolean(force);
      if (next) set.add(c); else set.delete(c);
      sync();
      return next;
    }},
  }};
}}

function makeEl(tag, id) {{
  const el = {{
    tagName: String(tag || "DIV").toUpperCase(),
    id: id || "",
    _className: "",
    _innerHTML: "",
    textContent: "",
    value: "",
    checked: false,
    disabled: false,
    type: "",
    title: "",
    colSpan: 1,
    dataset: {{}},
    children: [],
    listeners: {{}},
    style: {{ setProperty(k, v) {{ this[k] = v; }} }},
  }};
  el.classList = makeClassList(el);
  Object.defineProperty(el, "className", {{
    get() {{ return el._className; }},
    set(v) {{ el._className = String(v || ""); el.classList._resetFrom(el._className); }},
  }});
  Object.defineProperty(el, "innerHTML", {{
    get() {{ return el._innerHTML; }},
    set(v) {{ el._innerHTML = String(v || ""); el.children = []; }},
  }});
  Object.defineProperty(el, "options", {{
    get() {{ return el.children; }},
  }});
  Object.defineProperty(el, "lastElementChild", {{
    get() {{ return el.children.length ? el.children[el.children.length - 1] : null; }},
  }});
  el.appendChild = (c) => {{ el.children.push(c); return c; }};
  el.append = (...args) => {{ for (const a of args) el.children.push(a); }};
  el.prepend = (c) => {{ el.children.unshift(c); return c; }};
  el.removeChild = (c) => {{
    const idx = el.children.indexOf(c);
    if (idx >= 0) el.children.splice(idx, 1);
  }};
  el.addEventListener = (type, fn) => {{
    if (!el.listeners[type]) el.listeners[type] = [];
    el.listeners[type].push(fn);
  }};
  el.dispatchEvent = async (ev) => {{
    const list = el.listeners[ev.type] || [];
    for (const fn of list) await fn(ev);
  }};
  el.click = () => el.dispatchEvent({{ type: "click" }});
  el.querySelectorAll = (sel) => {{
    const out = [];
    const walk = (node) => {{
      for (const ch of node.children || []) {{
        if (sel === ".led-cell" && ch.classList && ch.classList.contains("led-cell")) out.push(ch);
        else if (sel === "td[colspan]" && ch.tagName === "TD" && Number(ch.colSpan) > 1) out.push(ch);
        walk(ch);
      }}
    }};
    walk(el);
    return out;
  }};
  el.querySelector = (sel) => el.querySelectorAll(sel)[0] || null;
  return el;
}}

function createEnv(pageIds, queryGroups, fetchHandler) {{
  const byId = new Map();
  for (const [id, tag, init] of pageIds) {{
    const el = makeEl(tag || "DIV", id);
    if (init) Object.assign(el, init);
    byId.set(id, el);
  }}
  const qMap = queryGroups || {{}};
  let lastEs = null;
  class MockES {{
    constructor(url) {{
      this.url = url;
      this.listeners = {{}};
      this.closed = false;
      lastEs = this;
    }}
    addEventListener(name, fn) {{
      if (!this.listeners[name]) this.listeners[name] = [];
      this.listeners[name].push(fn);
    }}
    close() {{ this.closed = true; }}
    emit(name, data) {{
      const ev = {{ data: JSON.stringify(data) }};
      for (const fn of this.listeners[name] || []) fn(ev);
    }}
  }}
  const document = {{
    activeElement: null,
    getElementById: (id) => byId.get(id) || null,
    createElement: (tag) => makeEl(tag, ""),
    querySelectorAll: (sel) => qMap[sel] || [],
  }};
  const windowObj = {{}};
  const sandbox = {{
    window: windowObj,
    document,
    EventSource: MockES,
    fetch: fetchHandler,
    AbortController,
    URL,
    Blob,
    Set,
    Map,
    Array,
    Object,
    Number,
    String,
    Boolean,
    Math,
    JSON,
    Promise,
    Error,
    setTimeout,
    clearTimeout,
    console,
  }};
  vm.createContext(sandbox);
  vm.runInContext(coreCode, sandbox);
  return {{
    CtrlStudio: windowObj.CtrlStudio,
    byId,
    qMap,
    getEventSource: () => lastEs,
  }};
}}

const layoutPayload = {{
  width: 15,
  height: 6,
  leds: Array.from({{ length: 119 }}, (_, i) => ({{
    led: i,
    label: i === 0 ? "ESC" : `K${{i}}`,
    x: (i % 15) * 18,
    y: Math.floor(i / 15) * 18,
    w: 16,
    h: 16,
    zone: i < 87 ? "key" : "underglow",
  }})),
  regions: {{
    keys: Array.from({{ length: 87 }}, (_, i) => i),
    underglow: Array.from({{ length: 32 }}, (_, i) => 87 + i),
  }},
}};

const emptyPixels = () => Array.from({{ length: 119 }}, () => [0, 0, 0, 0]);

async function testHubStaticRestoreAndRaceGuard() {{
  let overlayPixels = emptyPixels();
  overlayPixels[0] = [10, 20, 30, 255];
  let holdResolve = null;
  let holdNextOverlay = false;

  const env = createEnv(
    [["kbdGrid", "DIV"], ["inspector", "DIV"], ["statusBadge", "SPAN"], ["actionNotice", "DIV"]],
    {{}},
    async (url) => {{
      let body = {{}};
      if (url === "/api/layout") body = layoutPayload;
      else if (url.startsWith("/api/status")) body = {{ connected: true, active_layer: 0, keyboard: {{ rgb_overlay_supported: true }}, bridge_mode: "live" }};
      else if (url.startsWith("/api/overlay")) {{
        if (holdNextOverlay) {{
          holdNextOverlay = false;
          await new Promise((res) => {{ holdResolve = res; }});
        }}
        body = {{ layer: 0, pixels: overlayPixels }};
      }}
      return {{ ok: true, status: 200, statusText: "OK", text: async () => JSON.stringify(body) }};
    }}
  );
  env.CtrlStudio.initHubPage();
  await flushMicrotasks();

  const es = env.getEventSource();
  assert(es, "Hub debe abrir SSE");

  // 1) Animacion activa pinta azul->rojo, luego al finalizar animations_updated restaura L0 estatico
  const animPixels = emptyPixels();
  animPixels[0] = [255, 0, 0, 255];
  es.emit("animation_frame", {{
    pixels: animPixels,
    engine: {{ has_work: true, active_track_count: 1 }},
  }});
  const cell0 = env.byId.get("kbdGrid").querySelectorAll(".led-cell")[0];
  assert.strictEqual(cell0.dataset.rgba, "255,0,0,255");

  overlayPixels = emptyPixels();
  overlayPixels[0] = [0, 40, 160, 255];
  es.emit("animations_updated", {{
    tracks: [],
    engine: {{ has_work: false, active_track_count: 0 }},
  }});
  await flushMicrotasks();
  assert.strictEqual(cell0.dataset.rgba, "0,40,160,255");

  // 2) Si llega un animation_frame activo mientras el GET L0 esta en vuelo, NO debe pisar la animacion nueva
  holdNextOverlay = true;
  overlayPixels = emptyPixels();
  overlayPixels[0] = [1, 1, 1, 255];
  es.emit("animations_updated", {{ tracks: [], engine: {{ has_work: false, active_track_count: 0 }} }});
  await new Promise((r) => setImmediate(r));
  const newerAnim = emptyPixels();
  newerAnim[0] = [9, 9, 9, 255];
  es.emit("animation_frame", {{
    pixels: newerAnim,
    engine: {{ has_work: true, active_track_count: 1 }},
  }});
  assert(holdResolve, "La peticion L0 debe quedar pendiente para probar carrera");
  holdResolve();
  await flushMicrotasks();
  assert.strictEqual(cell0.dataset.rgba, "9,9,9,255");
}}

async function testLightingPageBehaviors() {{
  const posts = [];
  const overlayPixels = emptyPixels();
  const btnNone = makeEl("BUTTON", "");
  btnNone.dataset.selectZone = "none";

  const env = createEnv(
    [
      ["kbdGrid", "DIV"],
      ["inspector", "DIV"],
      ["selectionCount", "SPAN"],
      ["btnAnimUseSelection", "BUTTON"],
      ["toolMode", "SELECT", {{ value: "select" }}],
      ["rInput", "INPUT", {{ value: "12" }}],
      ["gInput", "INPUT", {{ value: "34" }}],
      ["bInput", "INPUT", {{ value: "56" }}],
      ["alphaRange", "INPUT", {{ value: "255" }}],
      ["brightnessSelect", "SELECT", {{ value: "BOOST" }}],
      ["autoLiveCheck", "INPUT", {{ checked: false }}],
      ["btnPaintSelected", "BUTTON"],
      ["btnApply", "BUTTON"],
      ["animTrackIdInput", "INPUT", {{ value: "" }}],
      ["animTrackNameInput", "INPUT", {{ value: "Pista" }}],
      ["animScopeSelect", "SELECT", {{ value: "compositor_layer" }}],
      ["animScopeIdSelect", "SELECT", {{ value: "base" }}],
      ["animTargetModeSelect", "SELECT", {{ value: "region" }}],
      ["animRegionWrap", "DIV"],
      ["animRegionSelect", "SELECT", {{ value: "underglow" }}],
      ["animLedOrderWrap", "DIV"],
      ["animLedOrderText", "INPUT", {{ value: "" }}],
      ["animLedOrderPreview", "DIV"],
      ["animEffectSelect", "SELECT", {{ value: "fade_in_out" }}],
      ["animBlendSelect", "SELECT", {{ value: "alpha" }}],
      ["animPriorityInput", "INPUT", {{ value: "200" }}],
      ["animEnabledCheck", "INPUT", {{ checked: true }}],
      ["animFadeColorInput", "INPUT", {{ value: "#00dcff" }}],
      ["animFadePeriodInput", "INPUT", {{ value: "2200" }}],
      ["animFadeMinAlphaInput", "INPUT", {{ value: "24" }}],
      ["animFadeCurveSelect", "SELECT", {{ value: "sine" }}],
      ["animFadeRepeatInput", "INPUT", {{ value: "0" }}],
      ["animFadeInMsInput", "INPUT", {{ value: "" }}],
      ["animFadeHoldMsInput", "INPUT", {{ value: "" }}],
      ["animFadeOutMsInput", "INPUT", {{ value: "" }}],
      ["animFadeOnceCheck", "INPUT", {{ checked: false }}],
      ["animSimWarning", "DIV", {{ className: "anim-sim-warning is-hidden" }}],
      ["animVolumeVal", "SPAN"],
      ["animEngineStat", "SPAN"],
      ["animEngineBadge", "SPAN"],
      ["btnAnimExitSim", "BUTTON"],
      ["quickVolBadge", "SPAN"],
      ["quickVolStyleSelect", "SELECT", {{ value: "bar_and_color_shift", children: [{{ value: "bar_and_color_shift" }}, {{ value: "bar_gradient" }}, {{ value: "uniform_color_shift" }}] }}],
      ["quickVolDisplaySelect", "SELECT", {{ value: "osd", children: [{{ value: "osd" }}, {{ value: "always" }}] }}],
      ["quickVolTargetSelect", "SELECT", {{ value: "f_row", children: [{{ value: "f_row" }}, {{ value: "selection" }}] }}],
      ["quickVolColorLowInput", "INPUT", {{ value: "#00dc8c" }}],
      ["quickVolColorMidInput", "INPUT", {{ value: "#ffc800" }}],
      ["quickVolColorHighInput", "INPUT", {{ value: "#ff2d2d" }}],
      ["quickVolAlsoFnCheck", "INPUT", {{ checked: true }}],
      ["btnQuickVolApply", "BUTTON"],
      ["btnQuickVolDisable", "BUTTON"],
      ["animAdvancedDetails", "DETAILS", {{ open: false }}],
      ["animAlsoFnLayerCheck", "INPUT", {{ checked: false }}],
      ["btnSaveAnimationTrack", "BUTTON"],
      ["btnResetAnimationForm", "BUTTON"],
      ["animActionNotice", "DIV"],
      ["animTracksBody", "TBODY"],
    ],
    {{ "[data-select-zone]": [btnNone] }},
    async (url, opts) => {{
      const parsedBody = opts && opts.body ? JSON.parse(opts.body) : null;
      if (opts && opts.method === "POST") posts.push({{ url, body: parsedBody }});
      let res = {{}};
      if (url === "/api/layout") res = layoutPayload;
      else if (url.startsWith("/api/status")) res = {{ connected: true, active_layer: 0, keyboard: {{ rgb_overlay_supported: true }}, bridge_mode: "live" }};
      else if (url.startsWith("/api/overlay/apply")) res = {{ pixels: parsedBody.pixels, tx_packets: 1, estimated_power_pct: 5 }};
      else if (url.startsWith("/api/overlay")) res = {{ layer: 0, pixels: overlayPixels }};
      else if (url === "/api/layers") res = {{ hardware_layers: [{{ layer: 0, enabled: true }}], compositor_layers: [{{ name: "base" }}] }};
      else if (url === "/api/compositor") res = {{ presets: {{ builtin: [], saved: [] }} }};
      else if (url === "/api/animations") {{
        res = opts && opts.method === "POST"
          ? {{ tracks: parsedBody && parsedBody.track ? [parsedBody.track] : [], engine: {{ has_work: false }}, audio: {{}}, touch_reactive_enabled: false }}
          : {{ tracks: [], engine: {{ has_work: false }}, audio: {{}}, touch_reactive_enabled: false }};
      }}
      return {{ ok: true, status: 200, statusText: "OK", text: async () => JSON.stringify(res) }};
    }}
  );
  env.CtrlStudio.initLightingPage();
  await flushMicrotasks();

  const scopeSel = env.byId.get("animScopeSelect");
  const scopeIdSel = env.byId.get("animScopeIdSelect");
  const modeSel = env.byId.get("animTargetModeSelect");
  const regSel = env.byId.get("animRegionSelect");
  const orderText = env.byId.get("animLedOrderText");
  const orderPrev = env.byId.get("animLedOrderPreview");
  const saveBtn = env.byId.get("btnSaveAnimationTrack");
  const notice = env.byId.get("animActionNotice");

  // 1) syncAnimScopeIds no filtra scope_id anterior al cambiar scope
  scopeSel.value = "hardware_layer";
  await scopeSel.dispatchEvent({{ type: "change" }});
  assert.deepStrictEqual(scopeIdSel.options.map((o) => o.value), ["1", "2", "3", "4", "5", "6", "7"]);
  assert.strictEqual(scopeIdSel.value, "1");
  scopeIdSel.value = "3";

  scopeSel.value = "alert_rule";
  await scopeSel.dispatchEvent({{ type: "change" }});
  assert.deepStrictEqual(scopeIdSel.options.map((o) => o.value), ["alert"]);
  assert.strictEqual(scopeIdSel.value, "alert");

  scopeSel.value = "whatsapp_rule";
  await scopeSel.dispatchEvent({{ type: "change" }});
  assert.deepStrictEqual(scopeIdSel.options.map((o) => o.value), ["whatsapp"]);
  assert.strictEqual(scopeIdSel.value, "whatsapp");

  scopeSel.value = "hardware_layer";
  await scopeSel.dispatchEvent({{ type: "change" }});
  scopeIdSel.value = "3";
  scopeSel.value = "compositor_layer";
  await scopeSel.dispatchEvent({{ type: "change" }});
  assert(!scopeIdSel.options.some((o) => o.value === "3"), "No debe filtrar scope_id 3 de hardware_layer");
  assert.strictEqual(scopeIdSel.value, "base");

  // 2) custom_order + region=f_row no es sombreado por selected=[0]
  modeSel.value = "custom_order";
  await modeSel.dispatchEvent({{ type: "change" }});
  regSel.value = "f_row";
  await regSel.dispatchEvent({{ type: "change" }});
  orderText.value = "";
  assert(orderPrev.textContent.includes("Orden por region f_row"), orderPrev.textContent);
  posts.length = 0;
  await saveBtn.click();
  assert.strictEqual(posts.length, 1);
  assert.strictEqual(posts[0].body.track.target_mode, "custom_order");
  assert.strictEqual(posts[0].body.track.region, "f_row");
  assert.deepStrictEqual(posts[0].body.track.leds, []);

  // 3) multi_key con seleccion vacia avisa en UI y no envia POST invalido
  modeSel.value = "multi_key";
  await modeSel.dispatchEvent({{ type: "change" }});
  await btnNone.click();
  posts.length = 0;
  await saveBtn.click();
  assert.strictEqual(posts.length, 0);
  assert(notice.textContent.includes("Selecciona teclas en el lienzo"), notice.textContent);

  // 4) multi_key preserva orden exacto de clic [42, 7, 19, 3] y clampInt("", ...) usa fallback
  const cells = env.byId.get("kbdGrid").querySelectorAll(".led-cell");
  await cells[42].dispatchEvent({{ type: "click", shiftKey: false, ctrlKey: false, metaKey: false }});
  for (const idx of [7, 19, 3]) {{
    await cells[idx].dispatchEvent({{ type: "click", shiftKey: false, ctrlKey: true, metaKey: false }});
  }}
  env.byId.get("animFadeMinAlphaInput").value = "";
  env.byId.get("animPriorityInput").value = "";
  posts.length = 0;
  await saveBtn.click();
  assert.strictEqual(posts.length, 1);
  assert.deepStrictEqual(posts[0].body.track.leds, [42, 7, 19, 3]);
  assert.strictEqual(posts[0].body.track.region, "");
  assert.strictEqual(posts[0].body.track.params.min_alpha, 24);
  assert.strictEqual(posts[0].body.track.priority, 200);

  // 5) draftDirty protege borrador sin guardar cuando animations_updated sincroniza L0 tras detener
  await cells[5].dispatchEvent({{ type: "click", shiftKey: false, ctrlKey: false, metaKey: false }});
  await env.byId.get("btnPaintSelected").click();
  const es = env.getEventSource();
  es.emit("animations_updated", {{ tracks: [], engine: {{ has_work: false, active_track_count: 0 }} }});
  await flushMicrotasks();
  posts.length = 0;
  await env.byId.get("btnApply").click();
  const applyReq = posts.find((p) => p.url === "/api/overlay/apply");
  assert(applyReq, "Debe enviar apply");
  assert.deepStrictEqual(applyReq.body.pixels[5], [12, 34, 56, 255]);

  // 4) Tarjeta rapida F1..F12 + aviso modo simulado + detalles avanzados al editar
  const simWarn = env.byId.get("animSimWarning");
  const volVal = env.byId.get("animVolumeVal");
  es.emit("animations_updated", {{
    tracks: [],
    audio: {{ level: 0.25, muted: false, available: true, simulated: true }},
    engine: {{ has_work: false, active_track_count: 0, fps: 45, tx_packets: 0 }},
  }});
  await flushMicrotasks();
  assert(!simWarn.classList.contains("is-hidden"), "Debe mostrar alerta cuando volumen es simulado");
  assert(volVal.textContent.includes("SIMULADO"), "Encabezado debe indicar SIMULADO");

  posts.length = 0;
  await env.byId.get("btnAnimExitSim").click();
  const exitSimReq = posts.find((p) => p.url === "/api/animations" && p.body.action === "simulate_volume");
  assert(exitSimReq && exitSimReq.body.level === null && exitSimReq.body.muted === null, "Debe volver a audio real Windows");

  env.byId.get("quickVolStyleSelect").value = "uniform_color_shift";
  env.byId.get("quickVolAlsoFnCheck").checked = true;
  env.byId.get("quickVolColorLowInput").value = "#00ff88";
  posts.length = 0;
  await env.byId.get("btnQuickVolApply").click();
  const quickReq = posts.find((p) => p.url === "/api/animations" && p.body.action === "add_track");
  assert(quickReq, "Tarjeta rapida debe crear pista volume_f1_f12_osd");
  assert.strictEqual(quickReq.body.track.id, "volume_f1_f12_osd");
  assert.strictEqual(quickReq.body.track.also_fn_layer, true);
  assert.strictEqual(quickReq.body.track.params.submode, "uniform_color_shift");
  assert.deepStrictEqual(quickReq.body.track.leds, [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12]);
  assert.deepStrictEqual(quickReq.body.track.params.colors[0], [0, 255, 136, 255]);

  es.emit("animations_updated", {{
    tracks: [quickReq.body.track],
    audio: {{ level: 0.6, muted: false, available: true, simulated: false }},
    engine: {{ has_work: true, active_track_count: 1, fps: 45, tx_packets: 12 }},
  }});
  await flushMicrotasks();
  assert(simWarn.classList.contains("is-hidden"), "Alerta simulada debe ocultarse con audio real");
  assert.strictEqual(env.byId.get("quickVolBadge").textContent, "[ACTIVA · L0 + Fn (L1)]");

  const advDetails = env.byId.get("animAdvancedDetails");
  advDetails.open = false;
  const tracksBody = env.byId.get("animTracksBody");
  const findBtn = (node, label) => {{
    if (!node) return null;
    if (node.tagName === "BUTTON" && node.textContent === label) return node;
    for (const ch of node.children || []) {{
      const found = findBtn(ch, label);
      if (found) return found;
    }}
    return null;
  }};
  const editTrackBtn = findBtn(tracksBody, "EDITAR");
  assert(editTrackBtn, "Tabla debe renderizar boton EDITAR");
  await editTrackBtn.click();
  assert.strictEqual(advDetails.open, true, "Editar pista debe abrir detalles avanzados");
  assert.strictEqual(env.byId.get("animAlsoFnLayerCheck").checked, true);
}}

async function testAlertsRuleAnimationRoundTrip() {{
  const posts = [];
  const rules = [
    {{
      id: "r_nested",
      name: "Nested Fade",
      trigger_type: "process_exit",
      process_match: "pytest.exe",
      priority: 310,
      enabled: true,
      animation: {{
        effect: "fade_in_out",
        params: {{ period_ms: 1450, color_b: [17, 34, 51, 255], min_alpha: 0, curve: "sine", repeat_count: 3 }},
      }},
    }},
    {{
      id: "r_flat",
      name: "Flat OnOff",
      trigger_type: "process_exit",
      process_match: "build.exe",
      priority: 305,
      enabled: true,
      animation: {{
        effect: "on_off",
        on_ms: 250,
        off_ms: 350,
        color_off: [68, 85, 102, 255],
        repeat_count: 2,
      }},
    }},
  ];

  const env = createEnv(
    [
      ["alertRuleIdInput", "INPUT"],
      ["alertRuleNameInput", "INPUT"],
      ["alertTriggerSelect", "SELECT", {{ value: "process_exit" }}],
      ["alertProcessInput", "INPUT"],
      ["alertTitleInput", "INPUT"],
      ["alertEventKeyInput", "INPUT"],
      ["alertExitFilterSelect", "SELECT", {{ value: "any" }}],
      ["alertSeveritySelect", "SELECT", {{ value: "info" }}],
      ["alertPriorityInput", "INPUT", {{ value: "320" }}],
      ["alertTtlInput", "INPUT", {{ value: "0" }}],
      ["alertBrightnessSelect", "SELECT", {{ value: "" }}],
      ["alertAutoClearCheck", "INPUT", {{ checked: true }}],
      ["alertEnabledCheck", "INPUT", {{ checked: true }}],
      ["alertAnimEffectSelect", "SELECT", {{ value: "" }}],
      ["alertAnimUseColorBCheck", "INPUT", {{ checked: false }}],
      ["alertAnimColorBInput", "INPUT", {{ value: "#ff9500" }}],
      ["alertAnimSpeedInput", "INPUT", {{ value: "900" }}],
      ["alertAnimRepeatInput", "INPUT", {{ value: "0" }}],
      ["btnSaveAlertRule", "BUTTON"],
      ["alertRulesTableBody", "TBODY"],
    ],
    {{}},
    async (url, opts) => {{
      const parsedBody = opts && opts.body ? JSON.parse(opts.body) : null;
      if (opts && opts.method === "POST") posts.push({{ url, body: parsedBody }});
      let res = {{}};
      if (url === "/api/layout") res = layoutPayload;
      else if (url.startsWith("/api/status")) res = {{ connected: true, active_layer: 0, keyboard: {{ rgb_overlay_supported: true }}, bridge_mode: "live" }};
      else if (url.startsWith("/api/overlay")) res = {{ layer: 0, pixels: emptyPixels() }};
      else if (url.startsWith("/api/alerts/rule")) res = {{ enabled: true, rules, saved_rule: parsedBody || rules[0], watches: [], history: [], processes: [], active_alert: null }};
      else if (url.startsWith("/api/alerts")) res = {{ enabled: true, rules, watches: [], history: [], processes: [], active_alert: null }};
      return {{ ok: true, status: 200, statusText: "OK", text: async () => JSON.stringify(res) }};
    }}
  );
  env.CtrlStudio.initAlertsPage();
  await flushMicrotasks();

  const rows = env.byId.get("alertRulesTableBody").children;
  assert.strictEqual(rows.length, 2);
  const findEditBtn = (row) => row.children[4].children[0].children.find((b) => b.textContent === "EDITAR");

  // Nested params round-trip
  await findEditBtn(rows[0]).click();
  assert.strictEqual(env.byId.get("alertAnimEffectSelect").value, "fade_in_out");
  assert.strictEqual(env.byId.get("alertAnimSpeedInput").value, "1450");
  assert.strictEqual(env.byId.get("alertAnimRepeatInput").value, "3");
  assert.strictEqual(env.byId.get("alertAnimColorBInput").value, "#112233");
  posts.length = 0;
  await env.byId.get("btnSaveAlertRule").click();
  assert.strictEqual(posts[0].url, "/api/alerts/rule");
  assert.deepStrictEqual(posts[0].body.animation, {{
    effect: "fade_in_out",
    period_ms: 1450,
    min_alpha: 0,
    curve: "sine",
    repeat_count: 3,
    color_b: [17, 34, 51, 255],
  }});

  // Flat spec round-trip
  await findEditBtn(rows[1]).click();
  assert.strictEqual(env.byId.get("alertAnimEffectSelect").value, "on_off");
  assert.strictEqual(env.byId.get("alertAnimSpeedInput").value, "600");
  assert.strictEqual(env.byId.get("alertAnimRepeatInput").value, "2");
  assert.strictEqual(env.byId.get("alertAnimColorBInput").value, "#445566");
  posts.length = 0;
  await env.byId.get("btnSaveAlertRule").click();
  assert.deepStrictEqual(posts[0].body.animation, {{
    effect: "on_off",
    on_ms: 300,
    off_ms: 300,
    edge_ms: 20,
    repeat_count: 2,
    color_off: [68, 85, 102, 255],
  }});
}}

(async () => {{
  await testHubStaticRestoreAndRaceGuard();
  await testLightingPageBehaviors();
  await testAlertsRuleAnimationRoundTrip();
  process.stdout.write("CORE_JS_RUNTIME_OK\\n");
}})().catch((err) => {{
  console.error(err);
  process.exit(1);
}});
"""
        proc = subprocess.run(
            [node_bin, "-"],
            input=script,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(
            proc.returncode,
            0,
            f"Runtime core.js fallo:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}",
        )
        self.assertIn("CORE_JS_RUNTIME_OK", proc.stdout)


if __name__ == "__main__":
    unittest.main()
