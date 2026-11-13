"""Pruebas unitarias del motor puro de animaciones (Task 1)."""

from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
from typing import Any
import unittest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.animations import (  # noqa: E402
    ANIMATIONS_FILENAME,
    LED_COORDINATES,
    AnimationEngine,
    AnimationTrack,
    TouchPulseEvent,
    VolumeSample,
    blend_animation_pixel,
    built_in_animation_presets,
    interpolate_rgba,
    load_animations_store,
    resolve_target_leds,
    save_animations_store,
)
from src.compositor import (  # noqa: E402
    FrameCompositor,
    blend_additive,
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
from src.xap_hid import KEY_LED_COUNT, KEY_LED_INDEX, LED_COUNT, LED_REGIONS, RgbaPixel  # noqa: E402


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


if __name__ == "__main__":
    unittest.main()
