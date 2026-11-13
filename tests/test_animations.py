"""Pruebas unitarias del motor puro de animaciones (Task 1)."""

from __future__ import annotations

from pathlib import Path
import sys
import tempfile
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
from src.xap_hid import KEY_LED_COUNT, LED_COUNT, LED_REGIONS, RgbaPixel  # noqa: E402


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


if __name__ == "__main__":
    unittest.main()
