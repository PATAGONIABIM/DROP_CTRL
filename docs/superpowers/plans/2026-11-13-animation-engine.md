# Motor de Animaciones en Tiempo Real, Tacto Hibrido y Barra de Volumen — Plan de Implementacion

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implementar un motor de animaciones en tiempo real exclusivamente en RAM (`0` escrituras EEPROM) aplicable por capas (`base`/`app_profile`/`alert`/`whatsapp`/custom en `L0` y hardware `L1..L7`) y avisos, seleccionando tecla unica, varias teclas, todas las teclas o perimetro del teclado, con efectos fade-in/out, encendido/apagado, cambio de color, respuesta al tacto hibrida (`WM_INPUT` + QMK `alpha=0`) y medidor reactivo de volumen Windows (`F1..F12` para `Fn+PgUp`/`Fn+PgDn`).

**Architecture:** Un motor puro (`src/animations.py`) evalua pistas apilables declarativas y las fusiona de forma no destructiva sobre capas estaticas de `FrameCompositor` (`L0`) o capas hardware `L1..L7` dentro de un unico arbiter en `BridgeState` (~30 FPS bajo demanda, 0% CPU en reposo). Las entradas nativas (`src/monitors/raw_input.py` via `WM_INPUT` filtrado por `vid_359b&pid_0009` sin guardar texto, y `src/monitors/audio_monitor.py` via Core Audio `WASAPI` `ctypes`) alimentan estelas tactiles y la barra de volumen con modo `OSD` o `always`. Las 6 vistas actuales (`web/*.html`, `web/style.css`, `web/core.js`) conservan desacoplamiento estricto sin estilos ni scripts inline ni emojis.

**Tech Stack:** Python 3.12 stdlib (`ctypes` Win32/HID/WASAPI COM, `threading`, `math`, `json`, `unittest`), QMK XAP `0.3.0` (`RGBOverlay` `119` LEDs en RAM), HTML5 + CSS3 (`web/style.css`) + Vanilla ES6 (`web/core.js`, `EventSource`).

**Spec:** [docs/superpowers/specs/2026-11-13-animation-engine-design.md](file:///d:/DROP_CTRL/docs/superpowers/specs/2026-11-13-animation-engine-design.md)

## Global Constraints

- Cero escrituras EEPROM en animaciones: prohibido invocar `save_rgb_overlay()` o `save_rgb_layers()` desde motor, monitores, rutas `/api/animations` o bandeja.
- Presupuesto USB y techo PWM obligatorios via `apply_brightness_and_budget()` (`ESTANDAR` 75% / tope 191 HSV vs `BOOST` 100% / 255 PWM).
- Privacidad absoluta HID: `DropCtrlRawInputMonitor` filtra estrictamente `vid_359b` y `pid_0009`, solo guarda `(led_index, pressed, monotonic_ts)` efimeros en RAM, jamas convierte a caracteres ni escribe log de pulsaciones.
- Cero dependencias externas (`requirements` puro stdlib Python + vanilla JS/CSS).
- UI estricta en las 6 vistas de `web/`: cero `<style>`, cero atributos `style="..."`, cero `<script>` inline, cero emojis.
- Antes de cerrar etapa: ejecutar `unittest discover`, `node --check web/core.js`, sonda en hardware real (`0` EEPROM), `python -m graphify update .`, actualizar `docs/PLAN_MAESTRO.md` y push atomico.

---

### Task 1: Motor Puro de Animaciones, Evaluadores Matematicos, Presets y Persistencia (`src/animations.py`)

**Files:**
- Create: `src/animations.py`
- Test: `tests/test_animations.py`

**Interfaces:**
- Consumes: `src.compositor` (`PROFILES_DIR`, `sanitize_preset_slug`), `src.xap_hid` (`LED_COUNT`, `KEY_LED_COUNT`, `LED_REGIONS`, `TKL_KEY_GEOMETRY`, `UNDERGLOW_GEOMETRY`, `RgbaPixel`)
- Produces:
  - Constantes: `ANIMATIONS_FILENAME = "animations.local.json"`, `VALID_ANIMATION_SCOPES`, `VALID_TARGET_MODES`, `VALID_EFFECTS`, `LED_COORDINATES`
  - Clases: `TouchPulseEvent(led_index: int, timestamp: float, pressed: bool)`, `VolumeSample(level: float, muted: bool, last_change_mono: float)`, `AnimationTrack`, `AnimationEngine`
  - Helpers: `resolve_target_leds(target_mode: str, leds: Sequence[int], region: str = "") -> list[int]`, `interpolate_rgba(colors: Sequence[list[int]], t: float) -> RgbaPixel`, `blend_animation_pixel(bottom: RgbaPixel, top: RgbaPixel, blend_mode: str) -> RgbaPixel`, `built_in_animation_presets() -> dict[str, dict[str, Any]]`, `load_animations_store(profiles_dir: Path | None = None) -> tuple[bool, int, list[AnimationTrack]]`, `save_animations_store(tracks: Sequence[AnimationTrack], *, touch_reactive_enabled: bool = True, target_fps: int = 30, profiles_dir: Path | None = None) -> Path`

- [ ] **Step 1: Escribir pruebas unitarias iniciales en `tests/test_animations.py`**

```python
import tempfile
import unittest
from pathlib import Path

from src.animations import (
    AnimationEngine,
    AnimationTrack,
    VolumeSample,
    built_in_animation_presets,
    load_animations_store,
    save_animations_store,
)
from src.xap_hid import KEY_LED_COUNT, LED_COUNT, LED_REGIONS, RgbaPixel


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
```

- [ ] **Step 2: Ejecutar prueba inicial y confirmar fallo por modulo faltante**

Run: `python -m unittest tests.test_animations.TestAnimationEngineMathAndModels -v`
Expected: FAIL (`ModuleNotFoundError: No module named 'src.animations'`)

- [ ] **Step 3: Implementar `src/animations.py`**

Implementar completo `src/animations.py` cumpliendo exactamente todas las firmas de **Interfaces**:
- Construir `LED_COORDINATES: dict[int, tuple[float, float]]` desde `TKL_KEY_GEOMETRY` `(qx, qy)` (`0..86`) y `UNDERGLOW_GEOMETRY` `(qx, qy)` (`87..118`) al cargar el modulo.
- `resolve_target_leds(target_mode, leds, region)`:
  - `"single_key"`: `[leds[0]]` validando `0 <= idx < LED_COUNT`.
  - `"multi_key"` / `"custom_order"`: limpia duplicados preservando orden de `leds`; si llega vacia pero hay `region`, usa `LED_REGIONS[region]`.
  - `"all_keys"`: `list(range(KEY_LED_COUNT))`.
  - `"chassis_all"`: `list(LED_REGIONS["underglow"])`.
  - `"region"`: `list(LED_REGIONS[region])`.
- Validar y normalizar `AnimationTrack.__post_init__`: normalizar `scope == "hardware_layer"` con `scope_id in ("0", "L0", "base")` -> `scope="compositor_layer"`, `scope_id="base"`; normalizar `"l1".."l7"` -> `"1".."7"`; parsear colores hex/RGBA (`[r, g, b, a]`); validar rangos de tiempos y modos (`bar_and_color_shift`, `bar_gradient`, `uniform_color_shift`, `osd`, `always`).
- Implementar evaluadores deterministas puros (`eval_fade_in_out`, `eval_on_off`, `eval_color_shift`, `eval_touch_reactive`, `eval_volume_meter`) con retorno de lista de `LED_COUNT` (`119`) `RgbaPixel` + bandera booleana `is_still_animating` dentro de `AnimationEngine.evaluate_all(now_mono)`:
  - `eval_fade_in_out`: soporta `once=True` (`fade_in_ms -> hold_ms -> fade_out_ms`, tras completar retorna `alpha=0` y `still_active=False`) y bucle continuo (`sine` / `ease_in_out` / `triangle` entre `min_alpha` y `color.a`).
  - `eval_on_off`: soporta `on_ms`, `off_ms`, `edge_ms` y `repeat_count` (`0` infinito; `N > 0` concluye en `alpha=0` tras `N` ciclos).
  - `eval_color_shift`: `sync_palette` (interpola paleta circularmente), `spectrum` (`colorsys.hsv_to_rgb`), `spatial_wave` (desfase segun `qx`, distancia centro `112, 32` o posicion ordenada en `leds`).
  - `eval_touch_reactive`: mantiene deque acotado (`maxlen=128`) de `TouchPulseEvent`; auto-purga pulsos con `age > total_ms`; soporta `key_fade` (tecla en `target_leds`), `ripple` (frente de onda radial sobre `LED_COORDINATES` con `ripple_speed_px_s` y `ripple_width_px`) y `target_burst` (cualquier pulsacion ilumina el target completo, ej. chasis `87..118`).
  - `eval_volume_meter`: lee `VolumeSample(level, muted, last_change_mono)`; calcula envolvente `osd` (`fade_in_ms=80`, `hold_ms=1800`, `fade_out_ms=450` desde `last_change_mono`); en `muted=True` usa `mute_color`; calcula fraccion llena `fill_leds = level * N` con suavizado sub-pixel del LED frontera; en `bar_and_color_shift` interpola `colors` con `t = level` y aplica ese color a todos los LEDs encendidos de la barra; en `bar_gradient` asigna `colors` segun posicion `i / max(1, N - 1)`; en `uniform_color_shift` pinta todos los LEDs con el color correspondiente a `level`.
- `AnimationEngine` mantiene `_tracks` (persistentes), `_ephemeral_tracks` (reglas activas alertas/whatsapp/perfiles), `touch_reactive_enabled`, `target_fps`, `_touch_events`, `_audio_sample`, metodos `has_continuous_work()`, `has_volume_tracks()`, `evaluate_targets(now_mono)` devolviendo overlays agrupados por `(scope, scope_id)` con `priority` y `blend_mode`.
- `load_animations_store()` / `save_animations_store()` lectura/escritura atomica JSON sobre `profiles/animations.local.json`.

- [ ] **Step 4: Ejecutar pruebas de `Task 1` y verificar que pasen**

Run: `python -m unittest tests.test_animations.TestAnimationEngineMathAndModels -v`
Expected: PASS (`Ran 4 tests ... OK`)

- [ ] **Step 5: Commit de `Task 1`**

```bash
git add src/animations.py tests/test_animations.py
git commit -m "feat(anim): motor puro de pistas apilables, tacto y barra volumen F1..F12"
```

---

### Task 2: Monitor Táctil `WM_INPUT` Filtrado por Hardware (`src/monitors/raw_input.py`)

**Files:**
- Create: `src/monitors/raw_input.py`
- Modify: `tests/test_animations.py`

**Interfaces:**
- Consumes: `src.xap_hid` (`DROP_VID`, `DROP_PID`, `KEY_LED_INDEX`, `KEY_LED_COUNT`)
- Produces:
  - `RawKeyEvent(led_index: int | None, vkey: int, pressed: bool, is_volume_key: bool, timestamp_mono: float)`
  - `is_drop_ctrl_device_name(device_name: str) -> bool`
  - `is_volume_control_vkey(vkey: int) -> bool`
  - `map_raw_keyboard_to_led(make_code: int, flags: int, vkey: int) -> int | None`
  - `DropCtrlRawInputMonitor(on_event: Callable[[RawKeyEvent], None])` con `.start()`, `.stop()`, `.is_running`, `.device_filter`, `.inject_event(led_index: int, pressed: bool = True, is_volume_key: bool = False)`

- [ ] **Step 1: Agregar pruebas unitarias de filtrado HID y mapeo scancode en `tests/test_animations.py`**

```python
from src.monitors.raw_input import (
    DropCtrlRawInputMonitor,
    RI_KEY_BREAK,
    RI_KEY_E0,
    VK_VOLUME_DOWN,
    VK_VOLUME_MUTE,
    VK_VOLUME_UP,
    is_drop_ctrl_device_name,
    is_volume_control_vkey,
    map_raw_keyboard_to_led,
)


class TestRawInputFilterAndMapping(unittest.TestCase):
    def test_hardware_filter_accepts_only_drop_ctrl(self) -> None:
        self.assertTrue(
            is_drop_ctrl_device_name(r"\\?\HID#VID_359B&PID_0009&MI_00#7&1234&0&0000#{884b96c3}")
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
        # Volume keys from Fn+PgUp / Fn+PgDn / Mute trigger wakeup flag without logging text
        self.assertTrue(is_volume_control_vkey(VK_VOLUME_UP))
        self.assertTrue(is_volume_control_vkey(VK_VOLUME_DOWN))
        self.assertTrue(is_volume_control_vkey(VK_VOLUME_MUTE))

    def test_monitor_start_stop_and_autorepeat_dedup(self) -> None:
        received = []
        mon = DropCtrlRawInputMonitor(on_event=received.append)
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

            # BREAK libera para permitir nuevo flanco
            mon.handle_decoded_keyboard(device_is_drop=True, make_code=0x11, flags=RI_KEY_BREAK, vkey=ord("W"))
            self.assertEqual(len(received), 2)
            self.assertFalse(received[1].pressed)
        finally:
            mon.stop()
            self.assertFalse(mon.is_running)
```

- [ ] **Step 2: Ejecutar pruebas de `Task 2` y confirmar fallo**

Run: `python -m unittest tests.test_animations.TestRawInputFilterAndMapping -v`
Expected: FAIL (`ModuleNotFoundError: No module named 'src.monitors.raw_input'`)

- [ ] **Step 3: Implementar `src/monitors/raw_input.py`**

Implementar modulo Win32 `ctypes` siguiendo exactamente el patrón del repo (`src/monitors/usb_watcher.py` para `HWND_MESSAGE` + `WNDCLASSEXW` + `PostMessageW(WM_CLOSE)` al detener):
- Estructuras `ctypes` completas (`RAWINPUTHEADER`, `RAWKEYBOARD`, `RAWHID`, `RAWINPUTDEVICE`, `WNDCLASSEXW`, `MSG`).
- Tabla completa AT Set-1 -> `KEY_LED_INDEX` (`86` teclas reales enviables por HID; `FN` HW se maneja en firmware):
  - Fila F: `0x01:ESC(0)`, `0x3B..0x44:F1..F10(1..10)`, `0x57:F11(11)`, `0x58:F12(12)`, `E0+0x37:PRTSC(13)`, `0x46:SCRLK(14)`, `E1/0x45:PAUSE(15)`.
  - Numeros: `0x29:GRV(16)`, `0x02..0x0D:1..EQL(17..28)`, `0x0E:BSPC(29)`, `E0+0x52:INS(30)`, `E0+0x47:HOME(31)`, `E0+0x49:PGUP(32)`.
  - QWERTY: `0x0F:TAB(33)`, `0x10..0x1B:Q..RBRC(34..45)`, `0x2B:BSLS(46)`, `E0+0x53:DEL(47)`, `E0+0x4F:END(48)`, `E0+0x51:PGDN(49)`.
  - Home row: `0x3A:CAPS(50)`, `0x1E..0x28:A..QUOT(51..61)`, `0x1C:ENT(62)`.
  - Shift row: `0x2A:LSFT(63)`, `0x2C..0x35:Z..SLSH(64..73)`, `0x36:RSFT(74)`, `E0+0x48:UP(75)`.
  - Mod/Space row: `0x1D:LCTL(76)`, `E0+0x5B:LGUI(77)`, `0x38:LALT(78)`, `0x39:SPC(79)`, `E0+0x38:RALT(80)`, `E0+0x5D:APP(82)`, `E0+0x1D:RCTL(83)`, `E0+0x4B:LEFT(84)`, `E0+0x50:DOWN(85)`, `E0+0x4D:RGHT(86)`.
- Filtrar handles con caché `_device_filter_cache[hdevice] = is_drop_ctrl_device_name(...)`; manejar teclas de volumen (`VK_VOLUME_MUTE=0xAD`, `VK_VOLUME_DOWN=0xAE`, `VK_VOLUME_UP=0xAF`, mas `RAWHID` consumer page `0x0C` usages `0xE9/0xEA/0xE2` si el device path coincide con Drop CTRL `vid_359b&pid_0009`).
- De-duplicar autorepeat usando `_pressed_leds: set[int]` antes de invocar `on_event`, y limpiar `_pressed_leds` al hacer `stop()`.

- [ ] **Step 4: Ejecutar pruebas de `Task 2`**

Run: `python -m unittest tests.test_animations.TestRawInputFilterAndMapping -v`
Expected: PASS (`Ran 3 tests ... OK`)

- [ ] **Step 5: Commit de `Task 2`**

```bash
git add src/monitors/raw_input.py tests/test_animations.py
git commit -m "feat(input): receptor WM_INPUT filtrado por VID_359B&PID_0009 para tacto en RAM"
```

---

### Task 3: Monitor de Audio Nativo Windows WASAPI (`src/monitors/audio_monitor.py`)

**Files:**
- Create: `src/monitors/audio_monitor.py`
- Modify: `tests/test_animations.py`

**Interfaces:**
- Consumes: `ctypes`, `uuid`, `src.animations.VolumeSample`
- Produces:
  - `AudioVolumeSnapshot(level: float, muted: bool, available: bool, simulated: bool, last_change_mono: float, error: str = "")` con `.to_sample() -> VolumeSample` y `.to_dict() -> dict[str, Any]`
  - `WasapiVolumeBackend()` (lectura COM `IMMDeviceEnumerator` + `IAudioEndpointVolume` con re-adquisicion ante invalidacion)
  - `WindowsAudioMonitor(backend: Any | None = None)` con `.sample() -> AudioVolumeSnapshot`, `.bump_wakeup()`, `.set_simulated_state(level: float | None, muted: bool | None)`, `.close()`

- [ ] **Step 1: Agregar pruebas en `tests/test_animations.py` para WASAPI real + backend simulado/invalidado**

```python
import sys
from src.monitors.audio_monitor import WindowsAudioMonitor


class _FakeAudioBackend:
    def __init__(self) -> None:
        self.calls = 0
        self.level = 0.20
        self.muted = False
        self.fail_once = False

    def read_volume(self) -> tuple[float, bool]:
        self.calls += 1
        if self.fail_once:
            self.fail_once = False
            raise OSError("Device invalidated")
        return self.level, self.muted

    def close(self) -> None:
        pass


class TestWindowsAudioMonitor(unittest.TestCase):
    def test_simulated_override_delta_detection_and_invalidation_recovery(self) -> None:
        fake = _FakeAudioBackend()
        mon = WindowsAudioMonitor(backend=fake)
        s1 = mon.sample()
        self.assertTrue(s1.available)
        self.assertAlmostEqual(s1.level, 0.20, places=3)
        t1 = s1.last_change_mono

        # Cambio real de volumen actualiza last_change_mono
        fake.level = 0.65
        s2 = mon.sample()
        self.assertAlmostEqual(s2.level, 0.65, places=3)
        self.assertGreaterEqual(s2.last_change_mono, t1)

        # Simulacion UI no toca hardware/OS real y regresa limpio al limpiar
        mon.set_simulated_state(0.90, True)
        s_sim = mon.sample()
        self.assertTrue(s_sim.simulated)
        self.assertAlmostEqual(s_sim.level, 0.90, places=3)
        self.assertTrue(s_sim.muted)

        mon.set_simulated_state(None, None)
        fake.fail_once = True
        s_rec = mon.sample()
        self.assertFalse(s_rec.available)
        s_ok = mon.sample()
        self.assertTrue(s_ok.available)
        self.assertAlmostEqual(s_ok.level, 0.65, places=3)

    @unittest.skipUnless(sys.platform == "win32", "Requiere Windows WASAPI")
    def test_live_wasapi_readonly_smoke(self) -> None:
        mon = WindowsAudioMonitor()
        try:
            snap = mon.sample()
            self.assertTrue(snap.available)
            self.assertGreaterEqual(snap.level, 0.0)
            self.assertLessEqual(snap.level, 1.0)
        finally:
            mon.close()
```

- [ ] **Step 2: Ejecutar prueba y confirmar fallo**

Run: `python -m unittest tests.test_animations.TestWindowsAudioMonitor -v`
Expected: FAIL (`ModuleNotFoundError: No module named 'src.monitors.audio_monitor'`)

- [ ] **Step 3: Implementar `src/monitors/audio_monitor.py`**

Implementar `WasapiVolumeBackend` con `ctypes` puro (`ole32.CoInitializeEx(None, 0)` con manejo de `RPC_E_CHANGED_MODE = 0x80010106`, `CLSID_MMDeviceEnumerator`, `IID_IMMDeviceEnumerator`, `IID_IAudioEndpointVolume`, vtable slots `GetDefaultAudioEndpoint=4`, `Activate=3`, `GetMasterVolumeLevelScalar=9`, `GetMute=15`, `Release=2`) con limpieza segura de punteros si `HRESULT != 0`. Implementar `WindowsAudioMonitor` thread-safe con `.sample()`, `.bump_wakeup()`, `.set_simulated_state()` y `.close()`.

- [ ] **Step 4: Ejecutar pruebas de `Task 3`**

Run: `python -m unittest tests.test_animations.TestWindowsAudioMonitor -v`
Expected: PASS (`Ran 2 tests ... OK`)

- [ ] **Step 5: Commit de `Task 3`**

```bash
git add src/monitors/audio_monitor.py tests/test_animations.py
git commit -m "feat(audio): monitor WASAPI Core Audio en ctypes para barra reactiva de volumen"
```

---

### Task 4: Compositor No Destructivo e Integracion en Modelos de Reglas (`compositor.py`, `process_monitor.py`, `whatsapp_monitor.py`, `window_monitor.py`)

**Files:**
- Modify: `src/compositor.py:80-100`, `src/compositor.py:325-356`
- Modify: `src/monitors/process_monitor.py:143-163`, `src/monitors/process_monitor.py:255-395`
- Modify: `src/monitors/whatsapp_monitor.py:112-135`, `src/monitors/whatsapp_monitor.py:198-237`
- Modify: `src/monitors/window_monitor.py:83-100`, `src/monitors/window_monitor.py:172-202`
- Modify: `tests/test_animations.py`

**Interfaces:**
- Consumes: `src.xap_hid.RgbaPixel`, `src.animations.blend_animation_pixel` (o helpers compatibles de mezcla sin crear ciclo de import)
- Produces:
  - En `src/compositor.py`: `FrameCompositor.compose_with_extras(extra_layers: Sequence[tuple[tuple[int, int], Sequence[RgbaPixel], str]] = ()) -> tuple[list[RgbaPixel], PowerBudgetReport]`
  - Campo opcional `animation: dict[str, Any] | None = None` en `ProcessAlertRule`, `WatchedProcessTarget`, `AlertEvent`, `WhatsappMonitorConfig` y `WindowRule` (validado y serializado en `to_dict()` / `from_dict()` preservando `None` si no se configura).

- [ ] **Step 1: Agregar pruebas en `tests/test_animations.py`**

```python
from src.compositor import FrameCompositor
from src.monitors.process_monitor import ProcessAlertRule
from src.monitors.whatsapp_monitor import WhatsappMonitorConfig
from src.monitors.window_monitor import WindowRule


class TestCompositorAndRuleAnimationSchema(unittest.TestCase):
    def test_compose_with_extras_preserves_static_base_and_layer_order(self) -> None:
        comp = FrameCompositor(brightness_mode="BOOST", max_power_budget_pct=100)
        base = [RgbaPixel.transparent() for _ in range(LED_COUNT)]
        base[0] = RgbaPixel(0, 100, 200, 255)
        comp.set_layer_pixels("base", base, enabled=True)

        alert = [RgbaPixel.transparent() for _ in range(LED_COUNT)]
        alert[0] = RgbaPixel(255, 0, 0, 255)
        comp.set_layer_pixels("alert", alert, priority=300, enabled=True)

        # Track animado en base (100, 10) debe quedar DEBAJO de alert (300, 0) en LED 0
        anim_base = [RgbaPixel.transparent() for _ in range(LED_COUNT)]
        anim_base[0] = RgbaPixel(0, 255, 0, 255)
        anim_base[1] = RgbaPixel(0, 255, 0, 255)

        composed, _ = comp.compose_with_extras([((100, 10), anim_base, "alpha")])
        self.assertEqual(composed[0], RgbaPixel(255, 0, 0, 255))
        self.assertEqual(composed[1], RgbaPixel(0, 255, 0, 255))
        # Static layer base intacta tras composicion
        self.assertEqual(comp.get_layer_pixels("base")[1].a, 0)

    def test_rules_preserve_backward_compat_and_roundtrip_animation_field(self) -> None:
        w = WindowRule.from_dict({
            "name": "Dev",
            "process_match": "code.exe",
            "zone_colors": {"wasd": "#00dcff"},
            "animation": {"effect": "fade_in_out", "period_ms": 1800},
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
```

- [ ] **Step 2: Ejecutar prueba y confirmar fallo**

Run: `python -m unittest tests.test_animations.TestCompositorAndRuleAnimationSchema -v`
Expected: FAIL (`AttributeError: 'FrameCompositor' object has no attribute 'compose_with_extras'`)

- [ ] **Step 3: Implementar cambios en `src/compositor.py`, `process_monitor.py`, `whatsapp_monitor.py`, `window_monitor.py`**

- En `src/compositor.py`: agregar helper `blend_additive(bottom, top)` y `FrameCompositor.compose_with_extras(extra_layers)` ordenando capas estaticas habilitadas `(layer.priority, 0)` junto a `extra_layers` `((prio_group, prio_sub), pixels, blend_mode)`, fusionando sin modificar `self.layers` y aplicando `apply_brightness_and_budget(...)`. Actualizar `compose()` para delegar a `compose_with_extras(())`.
- En `process_monitor.py`, `whatsapp_monitor.py`, `window_monitor.py`: agregar helper compartido ligero `_normalize_animation_spec(raw: Any) -> dict[str, Any] | None` (validando `effect` cuando no es `None` y manteniendo compatibilidad `None` si no viene o si `effect == "static"`/`"none"`), añadir `animation: dict[str, Any] | None = None` a `ProcessAlertRule`, `WatchedProcessTarget`, `AlertEvent`, `WhatsappMonitorConfig`, `WindowRule`, pasarlo cuando `ProcessMonitor` instancia `AlertEvent` desde regla o watch, e incluirlo en `to_dict()` / `from_dict()`.

- [ ] **Step 4: Ejecutar pruebas de `Task 4` y regression checks de monitores existentes**

Run: `python -m unittest tests.test_animations tests.test_compositor tests.test_process_monitor tests.test_whatsapp_monitor tests.test_window_monitor -v`
Expected: PASS (`0` failures)

- [ ] **Step 5: Commit de `Task 4`**

```bash
git add src/compositor.py src/monitors/process_monitor.py src/monitors/whatsapp_monitor.py src/monitors/window_monitor.py tests/test_animations.py
git commit -m "feat(compositor): mezcla no destructiva y campo animation en reglas de perfiles/alertas/whatsapp"
```

---

### Task 5: Bucle en Tiempo Real en `BridgeState`, Endpoints `/api/animations`, SSE y Bandeja (`src/bridge_server.py`, `src/tray.py`)

**Files:**
- Modify: `src/bridge_server.py` (init `BridgeState`, `_anim_loop`, `_sync_composed_to_ram`, rule/alert/whatsapp hooks, `get_animations_payload`, `handle_animation_action`, `GET/POST /api/animations`, `close()`, `run_server` tray wiring)
- Modify: `src/tray.py:45-55`, `src/tray.py:445-510` (añadir `ID_TOGGLE_TOUCH_REACTIVE = 1023`, `ID_STOP_ANIMATIONS = 1024`)
- Modify: `tests/test_animations.py`

**Interfaces:**
- Consumes: `src.animations` (Task 1), `src.monitors.raw_input` (Task 2), `src.monitors.audio_monitor` (Task 3), `src.compositor.FrameCompositor.compose_with_extras` (Task 4)
- Produces:
  - `BridgeState.get_animations_payload()`, `BridgeState.handle_animation_action(payload)`
  - HTTP `GET /api/animations`, `POST /api/animations`
  - SSE `"animations_updated"`, `"animation_frame"` (throttled max 12.5 Hz)
  - `Win32TrayIcon`: `ID_TOGGLE_TOUCH_REACTIVE`, `ID_STOP_ANIMATIONS`, `on_toggle_touch_reactive`, `on_stop_animations`, `touch_reactive_enabled: bool` en estado del tray

- [ ] **Step 1: Agregar pruebas HTTP, SSE, ciclo de alertas animadas y menú tray en `tests/test_animations.py`**

```python
from src.tray import ID_STOP_ANIMATIONS, ID_TOGGLE_TOUCH_REACTIVE, Win32TrayIcon


class TestBridgeAnimationsHttpAndTray(unittest.TestCase):
    def test_tray_defines_touch_reactive_and_stop_animation_ids(self) -> None:
        self.assertEqual(ID_TOGGLE_TOUCH_REACTIVE, 1023)
        self.assertEqual(ID_STOP_ANIMATIONS, 1024)
        self.assertTrue(callable(Win32TrayIcon.update_state))

    def test_http_animations_crud_volume_f1_f12_and_alert_restore(self) -> None:
        transport = FakeXapTransport()
        audio_fake = _FakeAudioBackend()
        with tempfile.TemporaryDirectory() as tmp:
            profiles_dir = Path(tmp)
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
                audio_monitor=WindowsAudioMonitor(backend=audio_fake),
                profiles_dir=profiles_dir,
            )
            server = CtrlBridgeServer(state, host="127.0.0.1", port=0, auth_token="", poll_interval_s=0.0)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            port = server.server_port
            try:
                base_pixels = [[0, 0, 255, 255]] + [[0, 0, 0, 0] for _ in range(LED_COUNT - 1)]
                post(port, "/api/overlay/apply", {"layer": 0, "pixels": base_pixels})

                st_code, anims = get_json(port, "/api/animations")
                self.assertEqual(st_code, 200)
                self.assertIn("volume_f1_f12_osd", anims["presets"])

                post(port, "/api/animations", {"action": "load_preset", "preset_id": "volume_f1_f12_osd"})
                res_vol = post(port, "/api/animations", {"action": "simulate_volume", "level": 0.5, "muted": False})
                self.assertGreater(res_vol["audio"]["percent"], 45)

                post(port, "/api/animations", {"action": "stop_all"})
                self.assertEqual(transport.eeprom_saves, 0)
            finally:
                state.close()
                server.shutdown()
                server.server_close()
                thread.join(timeout=2.0)
```

- [ ] **Step 2: Ejecutar prueba y confirmar fallo**

Run: `python -m unittest tests.test_animations.TestBridgeAnimationsHttpAndTray -v`
Expected: FAIL (`ImportError: cannot import name 'ID_TOGGLE_TOUCH_REACTIVE' from 'src.tray'`)

- [ ] **Step 3: Implementar `src/tray.py` y `src/bridge_server.py`**

1. **`src/tray.py`**:
   - Añadir `ID_TOGGLE_TOUCH_REACTIVE = 1023`, `ID_STOP_ANIMATIONS = 1024`, parámetros `on_toggle_touch_reactive`, `on_stop_animations` en `Win32TrayIcon.__init__`.
   - Mostrar en menú: `"Desactivar Tacto Hibrido (WM_INPUT)"` / `"Activar Tacto Hibrido (WM_INPUT)"` y `"Detener Animaciones RAM"`.
   - Despachar en `WM_COMMAND`.
2. **`src/bridge_server.py`**:
   - En `BridgeState.__init__`: aceptar `audio_monitor` y `raw_input_monitor` inyectables para testing; cargar `load_animations_store(self.profiles_dir)` en `self._anim_engine`; inicializar `_anim_lock`, `_anim_wakeup = threading.Event()`, `_anim_stop_event = threading.Event()`, `_anim_thread`.
   - Helper `_sync_ephemeral_rule_animations_locked()`: vincula pista efímera `"ephem_alert"` cuando `_active_alert.animation` existe (y limpia al hacer ack/TTL); `"ephem_whatsapp"` cuando alerta WhatsApp activa + `cfg.animation` existe; `"ephem_profile"` cuando `_active_rule_id` tiene `rule.animation`.
   - Actualizar `_sync_composed_to_ram(...)` para llamar `self._compose_l0_with_animations()` (`self.compositor.compose_with_extras(l0_extras)`) de modo que cualquier cambio HTTP manual nunca pierda temporalmente animaciones activas.
   - `_anim_loop()`:
     - Evalua en cada tick si existe trabajo continuo, pulso tactil activo, o `has_volume_tracks()` (muestrea `_audio_monitor.sample()` cada 40ms si hay pistas volumen); evalúa frames (`L0` extras + `L1..L7` extras); empuja solo deltas HID si hay teclado conectado y cambiaron píxeles; en capas `L1..L7` animadas aplica `scale_pixels_for_budget` y `set_overlay_frame(lyr, ..., previous=cache)`.
     - Emite `"animation_frame"` SSE throttled (`>= 80ms`) cuando `self.bus.subscriber_count() > 0` y hubo actualización de píxeles o estado volumen.
     - Captura excepciones HID de desconexión limpiamente sin matar el hilo (`self.append_log` una sola vez / drop client hasta `usb_watcher`).
   - Iniciar/detener `_anim_thread`, `_raw_input_monitor` (solo si `touch_reactive_enabled`) y `_audio_monitor` en `start_monitors` / `close()` / `run_server()`.
   - Añadir rutas `GET /api/animations` y `POST /api/animations` en `BridgeRequestHandler`.
   - Conectar callbacks `on_toggle_touch_reactive` y `on_stop_animations` en `run_server()`.

- [ ] **Step 4: Ejecutar `tests.test_animations` completo**

Run: `python -m unittest tests.test_animations -v`
Expected: PASS (`0` failures)

- [ ] **Step 5: Commit de `Task 5`**

```bash
git add src/tray.py src/bridge_server.py tests/test_animations.py
git commit -m "feat(bridge): bucle 30fps en RAM, endpoints /api/animations, SSE y acciones tray"
```

---

### Task 6: Interfaz Web Desacoplada (`web/lighting.html`, `alerts.html`, `whatsapp.html`, `profiles.html`, `style.css`, `core.js`)

**Files:**
- Modify: `web/lighting.html` (añadir tarjeta `#animationsCardTitle` con chips rápidos `TECLA ACTUAL`, `TODAS (87)`, `PERIMETRO (32)`, `F1..F12 VOLUMEN`, interruptor `#animTouchReactiveCheck`, indicador `#animVolumeVal`, constructor de pistas por destino/efecto/colores/velocidad/modo OSD y tabla `#animTracksBody`)
- Modify: `web/alerts.html` (añadir selector compacto de animación en regla: `#alertAnimEffectSelect`, `#alertAnimColorBInput`, `#alertAnimSpeedInput`, `#alertAnimRepeatInput`)
- Modify: `web/whatsapp.html` (añadir selector `#waAnimEffectSelect`, `#waAnimColorBInput`, `#waAnimSpeedInput`, `#waAnimRepeatInput`)
- Modify: `web/profiles.html` (añadir selector `#ruleAnimEffectSelect`, `#ruleAnimColorBInput`, `#ruleAnimSpeedInput`)
- Modify: `web/style.css` (clases semánticas limpias `.anim-bar`, `.anim-grid` siguiendo sistema monocromático Barlow)
- Modify: `web/core.js`:
  - Listener `animations_updated` y `animation_frame` en `connectEvents()` y `createSharedController()` (`onAnimationFrame` actualiza `#kbdGrid` en vivo)
  - Controlador completo en `initLightingPage()` conservando `Array.from(selected)` en orden de clic, acciones `add_track`/`toggle_track`/`delete_track`/`load_preset`/`simulate_touch`/`simulate_volume`/`set_touch_reactive`/`stop_all`
  - Lectura y serialización del campo `animation` en `initAlertsPage()`, `initWhatsappPage()` e `initProfilesPage()`
- Modify: `tests/test_animations.py` (añadir test de contrato estricto HTML/CSS/JS en las 6 vistas)

**Interfaces:**
- Consumes: `GET/POST /api/animations`, SSE `animations_updated` & `animation_frame`, campos `animation` en `/api/alerts/*`, `/api/whatsapp/*`, `/api/profiles/*`
- Produces: Controles UI completos en las 4 vistas sin alterar las 6 páginas del Hub

- [ ] **Step 1: Agregar test de contrato HTML/CSS/JS UI en `tests/test_animations.py`**

```python
class TestAnimationsUiDecouplingContract(unittest.TestCase):
    def test_html_views_expose_animation_controls_with_strict_decoupling(self) -> None:
        web_dir = Path(__file__).resolve().parents[1] / "web"
        lighting = (web_dir / "lighting.html").read_text(encoding="utf-8")
        alerts = (web_dir / "alerts.html").read_text(encoding="utf-8")
        whatsapp = (web_dir / "whatsapp.html").read_text(encoding="utf-8")
        profiles = (web_dir / "profiles.html").read_text(encoding="utf-8")

        for fname in ("index.html", "lighting.html", "profiles.html", "alerts.html", "whatsapp.html", "brightness.html"):
            raw = (web_dir / fname).read_text(encoding="utf-8")
            self.assertNotIn("<style", raw.lower())
            self.assertNotIn("style=", raw.lower())

        for req_id in ("animTouchReactiveCheck", "animEffectSelect", "btnSaveAnimationTrack", "btnAnimPresetVolume", "animTracksBody"):
            self.assertIn(req_id, lighting)
        self.assertIn("alertAnimEffectSelect", alerts)
        self.assertIn("waAnimEffectSelect", whatsapp)
        self.assertIn("ruleAnimEffectSelect", profiles)
```

- [ ] **Step 2: Ejecutar prueba UI y confirmar fallo**

Run: `python -m unittest tests.test_animations.TestAnimationsUiDecouplingContract -v`
Expected: FAIL (`AssertionError: 'animTouchReactiveCheck' not found in lighting`)

- [ ] **Step 3: Editar `web/lighting.html`, `web/alerts.html`, `web/whatsapp.html`, `web/profiles.html`, `web/style.css` y `web/core.js`**

- Añadir en `lighting.html` (dentro `.side-stack` o bloque ancho debajo de capas) la tarjeta `MOTOR DE ANIMACIONES EN RAM (CAPAS, CUERPO, TACTO Y VOLUMEN)` con todos los IDs claros y cero estilos inline.
- Añadir selects de animación en reglas de `alerts.html`, `whatsapp.html`, `profiles.html`.
- Añadir soporte en `web/core.js` y verificar sintaxis JS (`node --check web/core.js`).

- [ ] **Step 4: Validar pruebas UI y sintaxis JS**

Run: `python -m unittest tests.test_animations -v && node --check web/core.js`
Expected: PASS + exit `0`

- [ ] **Step 5: Commit de `Task 6`**

```bash
git add web/lighting.html web/alerts.html web/whatsapp.html web/profiles.html web/style.css web/core.js tests/test_animations.py
git commit -m "feat(ui): controles de animaciones por capa/alerta, tacto hibrido y volumen F1..F12"
```

---

### Task 7: Sonda en Hardware Real (`scripts/smoke_test_animations.py`), Plan Maestro y Cierre de Etapa

**Files:**
- Create: `scripts/smoke_test_animations.py`
- Modify: `docs/PLAN_MAESTRO.md`

**Interfaces:**
- Consumes: `src.xap_hid`, `src.bridge_server` (`CtrlBridgeServer`, `BridgeState`, `AppConfig`)
- Produces: Script ejecutable `scripts/smoke_test_animations.py` verificando en vivo Drop CTRL v2 con `0` escrituras EEPROM + actualizacion `docs/PLAN_MAESTRO.md` + `graphify`

- [ ] **Step 1: Crear `scripts/smoke_test_animations.py`**

```python
def run_smoke() -> int:
    with CtrlV2XapClient() as hw:
        initial = hw.snapshot_overlay(range(OVERLAY_LAYER_COUNT))
    with tempfile.TemporaryDirectory() as tmp:
        state = BridgeState(profiles_dir=Path(tmp))
        server = CtrlBridgeServer(state, host="127.0.0.1", port=0, auth_token="", poll_interval_s=0.0)
        port = server.server_port
        t = threading.Thread(target=server.serve_forever, daemon=True)
        t.start()
        try:
            http_post_json(port, "/api/animations", {"action": "load_preset", "preset_id": "volume_f1_f12_osd"})
            http_post_json(port, "/api/animations", {"action": "simulate_volume", "level": 0.25, "muted": False})
            time.sleep(0.15)
            http_post_json(port, "/api/animations", {"action": "simulate_volume", "level": 0.85, "muted": False})
            time.sleep(0.15)
            http_post_json(port, "/api/animations", {"action": "simulate_volume", "level": None, "muted": None})
            http_post_json(port, "/api/animations", {"action": "load_preset", "preset_id": "chassis_breathe_cyan"})
            time.sleep(0.25)
            http_post_json(port, "/api/animations", {"action": "simulate_touch", "led_index": KEY_LED_INDEX["W"], "pressed": True})
            time.sleep(0.15)
            http_post_json(port, "/api/animations", {"action": "stop_all"})
        finally:
            state.close()
            server.shutdown()
            server.server_close()
            t.join(timeout=2.0)
            with CtrlV2XapClient() as hw:
                hw.restore_overlay(initial)
    return 0
```

- [ ] **Step 2: Ejecutar regresion completa y sonda hardware**

Run:
```bash
python -m py_compile src/animations.py src/monitors/raw_input.py src/monitors/audio_monitor.py src/compositor.py src/bridge_server.py src/tray.py tests/test_animations.py scripts/smoke_test_animations.py
node --check web/core.js
python -m unittest discover -s tests -v
python scripts/smoke_test_animations.py
python scripts/smoke_test_etapa7.py --hold 0.35
```
Expected: Todos exit `0`, cero fallos ni omisiones, `0` EEPROM.

- [ ] **Step 3: Actualizar `docs/PLAN_MAESTRO.md` y grafo Graphify**

Actualizar Hallazgo #15 / Bitacora / Checklist en `docs/PLAN_MAESTRO.md` resumiendo el Motor de Animaciones en RAM, captura híbrida `WM_INPUT`, WASAPI volumen `F1..F12` e integración UI.
Run: `python -m graphify update .`

- [ ] **Step 4: Commit y Push final de Bloque 2**

```bash
git add scripts/smoke_test_animations.py docs/PLAN_MAESTRO.md graphify-out/
git commit -m "feat(anim): sonda hardware real motor animaciones RAM, Plan Maestro y graphify"
git push origin main
```

---

## Checklist Self-Review vs Spec (`docs/superpowers/specs/2026-11-13-animation-engine-design.md`)

- [x] Múltiples pistas apilables por destino (`base`, `app_profile`, `alert`, `whatsapp`, custom `L0`, hardware `L1..L7`, reglas): Tasks 1, 4, 5, 6.
- [x] Granularidad de LEDs (`single_key`, `multi_key`, `all_keys`, `chassis_all`, `region`, `custom_order` preservando orden): Tasks 1, 6.
- [x] Efectos completos (`fade_in_out`, `on_off`, `color_shift`, `touch_reactive` híbrido, `volume_meter` `F1..F12` con `Fn+PgUp/PgDn` y `OSD`/`always`): Tasks 1, 2, 3, 5, 6.
- [x] Seguridad privacidad HID (`VID=0x359B&PID=0x0009` estricto, 0 texto), 0 deps externas, 0 EEPROM, 6 vistas desacopladas, 0 emojis: Tasks 1–7.
- [x] Sonda hardware real + regresión `unittest` + `graphify` + `git push`: Task 7.
