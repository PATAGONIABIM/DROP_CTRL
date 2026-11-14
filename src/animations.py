"""Motor puro de animaciones en RAM para Drop CTRL v2 (119 LEDs RGBA)."""

from __future__ import annotations

from collections import deque
import colorsys
from dataclasses import dataclass, field
import json
import math
import os
from pathlib import Path
import re
import tempfile
import time
from typing import Any, Mapping, Sequence

from src.xap_hid import (
    KEY_LED_COUNT,
    LED_COUNT,
    LED_REGIONS,
    TKL_KEY_GEOMETRY,
    UNDERGLOW_GEOMETRY,
    RgbaPixel,
)

ANIMATIONS_FILENAME = "animations.local.json"

VALID_ANIMATION_SCOPES: tuple[str, ...] = (
    "compositor_layer",
    "hardware_layer",
    "alert_rule",
    "whatsapp_rule",
    "window_rule",
)
VALID_TARGET_MODES: tuple[str, ...] = (
    "single_key",
    "multi_key",
    "custom_order",
    "all_keys",
    "chassis_all",
    "region",
)
VALID_EFFECTS: tuple[str, ...] = (
    "fade_in_out",
    "on_off",
    "color_shift",
    "touch_reactive",
    "volume_meter",
)
VALID_BLEND_MODES: tuple[str, ...] = ("alpha", "additive")

_VALID_CURVES = frozenset({"sine", "ease_in_out", "triangle", "linear"})
_VALID_COLOR_SHIFT_SUBMODES = frozenset({"sync_palette", "spectrum", "spatial_wave"})
_VALID_SPATIAL_AXES = frozenset({"x", "ltr", "rtl", "y", "radial", "order"})
_VALID_TOUCH_SUBMODES = frozenset({"key_fade", "ripple", "target_burst"})
_VALID_VOLUME_SUBMODES = frozenset({"bar_and_color_shift", "bar_gradient", "uniform_color_shift"})
_VALID_VOLUME_DISPLAY_MODES = frozenset({"osd", "always"})

_DEFAULT_COLOR = (0, 220, 255, 255)
_DEFAULT_PALETTE: tuple[tuple[int, int, int, int], ...] = (
    (0, 220, 255, 255),
    (255, 60, 180, 255),
)
_DEFAULT_VOLUME_PALETTE: tuple[tuple[int, int, int, int], ...] = (
    (0, 220, 140, 255),
    (255, 200, 0, 255),
    (255, 45, 45, 255),
)
_DEFAULT_MUTE_COLOR = (255, 40, 40, 255)
_KEYBOARD_CENTER_X = 112.0
_KEYBOARD_CENTER_Y = 32.0
_KEYBOARD_MAX_X = 224.0
_KEYBOARD_MAX_Y = 64.0
_KEYBOARD_MAX_RADIUS = math.hypot(_KEYBOARD_CENTER_X, _KEYBOARD_CENTER_Y)
_MAX_TOUCH_EVENTS = 128
_HEX_COLOR_RE = re.compile(r"^#?(?:[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$")


def _build_led_coordinates() -> dict[int, tuple[float, float]]:
    coords: dict[int, tuple[float, float]] = {}
    for row in TKL_KEY_GEOMETRY:
        coords[int(row[0])] = (float(row[5]), float(row[6]))
    for row in UNDERGLOW_GEOMETRY:
        coords[int(row[0])] = (float(row[1]), float(row[2]))
    return coords


LED_COORDINATES: dict[int, tuple[float, float]] = _build_led_coordinates()


def _compositor_profiles_dir() -> Path:
    from src.compositor import PROFILES_DIR

    return PROFILES_DIR


def _sanitize_slug(name: str) -> str:
    from src.compositor import sanitize_preset_slug

    return sanitize_preset_slug(name)


def _clamp_u8(value: float) -> int:
    return max(0, min(255, int(round(value))))


def _validate_led_index(raw: Any) -> int:
    if isinstance(raw, bool) or (isinstance(raw, float) and not math.isfinite(raw)):
        raise ValueError(f"Indice LED invalido: {raw}")
    idx = int(raw)
    if not 0 <= idx < LED_COUNT:
        raise ValueError(f"Indice LED fuera de rango [0..{LED_COUNT - 1}]: {idx}")
    return idx


def _validate_fps(raw: Any) -> int:
    if isinstance(raw, bool) or (isinstance(raw, float) and not math.isfinite(raw)):
        raise ValueError(f"target_fps invalido: {raw}")
    fps = int(raw)
    if not 1 <= fps <= 60:
        raise ValueError(f"target_fps fuera de rango [1..60]: {fps}")
    return fps


def _parse_hex_color(raw: str) -> RgbaPixel:
    stripped = raw.strip()
    if not _HEX_COLOR_RE.match(stripped):
        raise ValueError(f"Color hex invalido: {raw!r}")
    hex_str = stripped[1:] if stripped.startswith("#") else stripped
    if len(hex_str) == 6:
        r = int(hex_str[0:2], 16)
        g = int(hex_str[2:4], 16)
        b = int(hex_str[4:6], 16)
        return RgbaPixel(r, g, b, 255)
    r = int(hex_str[0:2], 16)
    g = int(hex_str[2:4], 16)
    b = int(hex_str[4:6], 16)
    a = int(hex_str[6:8], 16)
    return RgbaPixel(r, g, b, a)


def _coerce_channel(raw: Any) -> int:
    if isinstance(raw, bool) or (isinstance(raw, float) and not math.isfinite(raw)):
        raise ValueError(f"Canal RGBA invalido: {raw!r}")
    return int(raw)


def _coerce_rgba(raw: Any, default: RgbaPixel | None = None) -> RgbaPixel:
    if raw is None:
        if default is not None:
            return default
        raise ValueError("Color RGBA requerido")
    if isinstance(raw, RgbaPixel):
        return raw
    if isinstance(raw, str):
        return _parse_hex_color(raw)
    if isinstance(raw, Mapping):
        raw_a = raw.get("a")
        return RgbaPixel(
            _coerce_channel(raw["r"]),
            _coerce_channel(raw["g"]),
            _coerce_channel(raw["b"]),
            255 if raw_a is None else _coerce_channel(raw_a),
        )
    if isinstance(raw, (list, tuple)):
        if len(raw) == 3:
            return RgbaPixel(
                _coerce_channel(raw[0]),
                _coerce_channel(raw[1]),
                _coerce_channel(raw[2]),
                255,
            )
        if len(raw) == 4:
            return RgbaPixel(
                _coerce_channel(raw[0]),
                _coerce_channel(raw[1]),
                _coerce_channel(raw[2]),
                _coerce_channel(raw[3]),
            )
    raise ValueError(f"Formato de color RGBA invalido: {raw!r}")


def _rgba_to_list(px: RgbaPixel) -> list[int]:
    return [px.r, px.g, px.b, px.a]


def _coerce_color_list(
    raw: Any,
    default: Sequence[Sequence[int]],
) -> list[list[int]]:
    source = default if raw is None else raw
    if not isinstance(source, (list, tuple)) or len(source) == 0:
        raise ValueError("La paleta de colores debe incluir al menos un color RGBA.")
    return [_rgba_to_list(_coerce_rgba(item)) for item in source]


def interpolate_rgba(colors: Sequence[Any], t: float) -> RgbaPixel:
    """Interpola linealmente una secuencia de colores RGBA para `t` en `[0.0, 1.0]`."""
    if not colors:
        return RgbaPixel.transparent()
    parsed = [_coerce_rgba(c) for c in colors]
    if len(parsed) == 1:
        return parsed[0]
    u = max(0.0, min(1.0, float(t)))
    scaled = u * (len(parsed) - 1)
    idx = min(len(parsed) - 2, int(scaled))
    local_t = scaled - idx
    c0 = parsed[idx]
    c1 = parsed[idx + 1]
    return RgbaPixel(
        r=_clamp_u8(c0.r + (c1.r - c0.r) * local_t),
        g=_clamp_u8(c0.g + (c1.g - c0.g) * local_t),
        b=_clamp_u8(c0.b + (c1.b - c0.b) * local_t),
        a=_clamp_u8(c0.a + (c1.a - c0.a) * local_t),
    )


def blend_animation_pixel(
    bottom: RgbaPixel,
    top: RgbaPixel,
    blend_mode: str = "alpha",
) -> RgbaPixel:
    """Combina `top` sobre `bottom` en modo `alpha` o `additive`."""
    mode = str(blend_mode or "alpha").strip().lower()
    if mode not in VALID_BLEND_MODES:
        raise ValueError(f"blend_mode invalido: {blend_mode}")
    if top.a == 0:
        return bottom
    if bottom.a == 0:
        return top
    if mode == "additive":
        r = min(255, bottom.r + (top.r * top.a + 127) // 255)
        g = min(255, bottom.g + (top.g * top.a + 127) // 255)
        b = min(255, bottom.b + (top.b * top.a + 127) // 255)
        return RgbaPixel(r=r, g=g, b=b, a=min(255, max(bottom.a, top.a)))
    if top.a == 255:
        return top
    inv_a = 255 - top.a
    r = (top.a * top.r + inv_a * bottom.r + 127) // 255
    g = (top.a * top.g + inv_a * bottom.g + 127) // 255
    b = (top.a * top.b + inv_a * bottom.b + 127) // 255
    return RgbaPixel(r=min(255, r), g=min(255, g), b=min(255, b), a=min(255, max(bottom.a, top.a)))


def _ease_01(u: float, curve: str = "linear") -> float:
    clamped = max(0.0, min(1.0, float(u)))
    if curve == "sine":
        return 0.5 * (1.0 - math.cos(math.pi * clamped))
    if curve == "ease_in_out":
        return clamped * clamped * (3.0 - 2.0 * clamped)
    return clamped


def _envelope_trapezoid(
    age_ms: float,
    fade_in_ms: float,
    hold_ms: float,
    fade_out_ms: float,
    curve: str = "linear",
) -> float:
    total_ms = fade_in_ms + hold_ms + fade_out_ms
    if age_ms < 0.0 or total_ms <= 0.0 or age_ms >= total_ms:
        return 0.0
    if fade_in_ms > 0.0 and age_ms < fade_in_ms:
        return _ease_01(age_ms / fade_in_ms, curve)
    if age_ms < fade_in_ms + hold_ms:
        return 1.0
    if fade_out_ms > 0.0:
        return max(0.0, 1.0 - _ease_01((age_ms - fade_in_ms - hold_ms) / fade_out_ms, curve))
    return 0.0


def resolve_target_leds(
    target_mode: str,
    leds: Sequence[int],
    region: str = "",
) -> list[int]:
    """Resuelve y valida la lista ordenada de LEDs destino segun `target_mode`."""
    mode = str(target_mode or "").strip().lower()
    if mode not in VALID_TARGET_MODES:
        raise ValueError(f"target_mode invalido: {target_mode}")
    reg = str(region or "").strip().lower()

    if mode == "single_key":
        if not leds:
            raise ValueError("target_mode='single_key' requiere al menos un LED en `leds`.")
        return [_validate_led_index(leds[0])]

    if mode in ("multi_key", "custom_order"):
        if leds:
            return list(dict.fromkeys(_validate_led_index(idx) for idx in leds))
        if reg:
            if reg not in LED_REGIONS:
                raise ValueError(f"Region LED desconocida: {region}")
            return list(LED_REGIONS[reg])
        raise ValueError(f"target_mode={mode!r} requiere `leds` o `region`.")

    if mode == "all_keys":
        return list(range(KEY_LED_COUNT))

    if mode == "chassis_all":
        return list(LED_REGIONS["underglow"])

    if reg not in LED_REGIONS:
        raise ValueError(f"Region LED desconocida: {region}")
    return list(LED_REGIONS[reg])


def _normalize_scope(scope: str, scope_id: str) -> tuple[str, str]:
    norm_scope = str(scope or "").strip().lower()
    raw_sid = str(scope_id or "").strip()
    if norm_scope not in VALID_ANIMATION_SCOPES:
        raise ValueError(f"scope invalido: {scope}")
    if norm_scope == "hardware_layer":
        sid_low = raw_sid.lower()
        if sid_low in ("0", "l0", "base", ""):
            return "compositor_layer", "base"
        if sid_low.startswith("l") and sid_low[1:] in {"1", "2", "3", "4", "5", "6", "7"}:
            return "hardware_layer", sid_low[1:]
        if sid_low in {"1", "2", "3", "4", "5", "6", "7"}:
            return "hardware_layer", sid_low
        raise ValueError(f"scope_id de hardware_layer invalido: {scope_id!r}")

    defaults = {
        "compositor_layer": "base",
        "alert_rule": "alert",
        "whatsapp_rule": "whatsapp",
        "window_rule": "app_profile",
    }
    return norm_scope, raw_sid or defaults[norm_scope]


def _opt_str(raw: Mapping[str, Any], key: str, default: str) -> str:
    val = raw.get(key)
    return default if val is None else str(val).strip().lower()


def _opt_bool(raw: Mapping[str, Any], key: str, default: bool) -> bool:
    val = raw.get(key)
    return default if val is None else bool(val)


def _require_float(raw: Any, name: str, default: float) -> float:
    candidate = default if raw is None else raw
    if isinstance(candidate, bool):
        raise ValueError(f"{name} invalido (bool): {candidate}")
    val = float(candidate)
    if not math.isfinite(val):
        raise ValueError(f"{name} debe ser un numero finito: {candidate}")
    return val


def _require_non_negative(raw: Any, name: str, default: float) -> float:
    val = _require_float(raw, name, default)
    if val < 0.0:
        raise ValueError(f"{name} debe ser >= 0: {val}")
    return val


def _require_positive(raw: Any, name: str, default: float, minimum: float = 0.0) -> float:
    val = _require_float(raw, name, default)
    if val <= 0.0 or val < minimum:
        raise ValueError(f"{name} fuera de rango minimo ({minimum}): {val}")
    return val


def _require_unit_float(raw: Any, name: str, default: float) -> float:
    val = _require_float(raw, name, default)
    if not 0.0 <= val <= 1.0:
        raise ValueError(f"{name} fuera de rango [0.0..1.0]: {val}")
    return val


def _require_int_bounded(
    raw: Any,
    name: str,
    default: int,
    *,
    min_val: int | None = None,
    max_val: int | None = None,
) -> int:
    candidate = default if raw is None else raw
    if isinstance(candidate, bool) or (isinstance(candidate, float) and not math.isfinite(candidate)):
        raise ValueError(f"{name} invalido: {candidate}")
    val = int(candidate)
    if min_val is not None and val < min_val:
        raise ValueError(f"{name} debe ser >= {min_val}: {val}")
    if max_val is not None and val > max_val:
        raise ValueError(f"{name} debe ser <= {max_val}: {val}")
    return val


def _require_non_negative_int(raw: Any, name: str, default: int) -> int:
    return _require_int_bounded(raw, name, default, min_val=0)


def _normalize_fade_params(raw: Mapping[str, Any], _target_mode: str) -> dict[str, Any]:
    curve = _opt_str(raw, "curve", "sine")
    if curve not in _VALID_CURVES:
        raise ValueError(f"curve invalida para fade_in_out: {curve}")
    min_alpha = _require_int_bounded(raw.get("min_alpha"), "min_alpha", 0, min_val=0, max_val=255)
    out: dict[str, Any] = {
        "color": _rgba_to_list(_coerce_rgba(raw.get("color"), RgbaPixel(*_DEFAULT_COLOR))),
        "period_ms": _require_positive(raw.get("period_ms"), "period_ms", 1500.0, minimum=10.0),
        "curve": curve,
        "min_alpha": min_alpha,
        "once": _opt_bool(raw, "once", False),
        "fade_in_ms": _require_non_negative(raw.get("fade_in_ms"), "fade_in_ms", 300.0),
        "hold_ms": _require_non_negative(raw.get("hold_ms"), "hold_ms", 400.0),
        "fade_out_ms": _require_non_negative(raw.get("fade_out_ms"), "fade_out_ms", 400.0),
        "repeat_count": _require_non_negative_int(raw.get("repeat_count"), "repeat_count", 0),
    }
    if raw.get("color_b") is not None:
        out["color_b"] = _rgba_to_list(_coerce_rgba(raw.get("color_b")))
    return out


def _normalize_on_off_params(raw: Mapping[str, Any], _target_mode: str) -> dict[str, Any]:
    default_on = _coerce_rgba(raw.get("color"), RgbaPixel(255, 60, 60, 255))
    default_off = _coerce_rgba(raw.get("color_b"), RgbaPixel.transparent())
    return {
        "color_on": _rgba_to_list(_coerce_rgba(raw.get("color_on"), default_on)),
        "color_off": _rgba_to_list(_coerce_rgba(raw.get("color_off"), default_off)),
        "on_ms": _require_positive(raw.get("on_ms"), "on_ms", 300.0, minimum=10.0),
        "off_ms": _require_positive(raw.get("off_ms"), "off_ms", 300.0, minimum=10.0),
        "edge_ms": _require_non_negative(raw.get("edge_ms"), "edge_ms", 0.0),
        "repeat_count": _require_non_negative_int(raw.get("repeat_count"), "repeat_count", 0),
    }


def _normalize_color_shift_params(raw: Mapping[str, Any], target_mode: str) -> dict[str, Any]:
    submode = _opt_str(raw, "submode", "sync_palette")
    if submode not in _VALID_COLOR_SHIFT_SUBMODES:
        raise ValueError(f"submode invalido para color_shift: {submode}")
    default_axis = "order" if target_mode == "custom_order" else "x"
    if raw.get("axis") is not None:
        axis = _opt_str(raw, "axis", default_axis)
    elif raw.get("direction") is not None:
        axis = _opt_str(raw, "direction", default_axis)
    else:
        axis = default_axis
    if axis not in _VALID_SPATIAL_AXES:
        raise ValueError(f"axis invalido para color_shift: {axis}")
    raw_colors = raw.get("colors")
    if raw_colors is None and (raw.get("color") is not None or raw.get("color_b") is not None):
        c1 = _rgba_to_list(_coerce_rgba(raw.get("color"), RgbaPixel(*_DEFAULT_COLOR)))
        c2 = _rgba_to_list(_coerce_rgba(raw.get("color_b"), RgbaPixel(*_DEFAULT_PALETTE[1])))
        colors = [c1, c2]
    else:
        colors = _coerce_color_list(raw_colors, _DEFAULT_PALETTE)
    sat = _require_unit_float(raw.get("saturation"), "saturation", 1.0)
    val = _require_unit_float(raw.get("value"), "value", 1.0)
    alpha = _require_int_bounded(raw.get("alpha"), "alpha", 255, min_val=0, max_val=255)
    return {
        "submode": submode,
        "colors": colors,
        "period_ms": _require_positive(raw.get("period_ms"), "period_ms", 3000.0, minimum=20.0),
        "axis": axis,
        "wave_cycles": _require_positive(raw.get("wave_cycles"), "wave_cycles", 1.0),
        "reverse": _opt_bool(raw, "reverse", False),
        "spectrum": _opt_bool(raw, "spectrum", False),
        "saturation": sat,
        "value": val,
        "alpha": alpha,
        "repeat_count": _require_non_negative_int(raw.get("repeat_count"), "repeat_count", 0),
    }


def _normalize_touch_params(raw: Mapping[str, Any], _target_mode: str) -> dict[str, Any]:
    submode = _opt_str(raw, "submode", "key_fade")
    if submode not in _VALID_TOUCH_SUBMODES:
        raise ValueError(f"submode invalido para touch_reactive: {submode}")
    curve = _opt_str(raw, "curve", "linear")
    if curve not in _VALID_CURVES:
        raise ValueError(f"curve invalida para touch_reactive: {curve}")
    attack = raw.get("attack_ms") if raw.get("attack_ms") is not None else raw.get("fade_in_ms")
    out: dict[str, Any] = {
        "submode": submode,
        "color": _rgba_to_list(_coerce_rgba(raw.get("color"), RgbaPixel(*_DEFAULT_COLOR))),
        "attack_ms": _require_non_negative(attack, "attack_ms", 0.0),
        "hold_ms": _require_non_negative(raw.get("hold_ms"), "hold_ms", 0.0),
        "fade_out_ms": _require_positive(raw.get("fade_out_ms"), "fade_out_ms", 600.0, minimum=10.0),
        "ripple_speed_px_s": _require_positive(
            raw.get("ripple_speed_px_s"), "ripple_speed_px_s", 260.0, minimum=1.0
        ),
        "ripple_width_px": _require_positive(
            raw.get("ripple_width_px"), "ripple_width_px", 50.0, minimum=1.0
        ),
        "curve": curve,
    }
    if raw.get("color_b") is not None:
        out["color_b"] = _rgba_to_list(_coerce_rgba(raw.get("color_b")))
    return out


def _normalize_volume_params(raw: Mapping[str, Any], _target_mode: str) -> dict[str, Any]:
    if raw.get("submode") is not None:
        submode = _opt_str(raw, "submode", "bar_and_color_shift")
    elif raw.get("mode") is not None:
        submode = _opt_str(raw, "mode", "bar_and_color_shift")
    else:
        submode = "bar_and_color_shift"
    if submode not in _VALID_VOLUME_SUBMODES:
        raise ValueError(f"submode invalido para volume_meter: {submode}")
    default_display = "always" if raw.get("osd") is False else "osd"
    display_mode = _opt_str(raw, "display_mode", default_display)
    if display_mode not in _VALID_VOLUME_DISPLAY_MODES:
        raise ValueError(f"display_mode invalido para volume_meter: {display_mode}")
    raw_colors = raw.get("colors")
    if raw_colors is None and (raw.get("color") is not None or raw.get("color_b") is not None):
        c1 = _rgba_to_list(_coerce_rgba(raw.get("color"), RgbaPixel(*_DEFAULT_VOLUME_PALETTE[0])))
        c2 = _rgba_to_list(_coerce_rgba(raw.get("color_b"), RgbaPixel(*_DEFAULT_VOLUME_PALETTE[-1])))
        colors = [c1, c2]
    else:
        colors = _coerce_color_list(raw_colors, _DEFAULT_VOLUME_PALETTE)
    return {
        "submode": submode,
        "display_mode": display_mode,
        "colors": colors,
        "mute_color": _rgba_to_list(
            _coerce_rgba(raw.get("mute_color"), RgbaPixel(*_DEFAULT_MUTE_COLOR))
        ),
        "fade_in_ms": _require_non_negative(raw.get("fade_in_ms"), "fade_in_ms", 80.0),
        "hold_ms": _require_non_negative(raw.get("hold_ms"), "hold_ms", 1800.0),
        "fade_out_ms": _require_non_negative(raw.get("fade_out_ms"), "fade_out_ms", 450.0),
    }


_PARAM_NORMALIZERS = {
    "fade_in_out": _normalize_fade_params,
    "on_off": _normalize_on_off_params,
    "color_shift": _normalize_color_shift_params,
    "touch_reactive": _normalize_touch_params,
    "volume_meter": _normalize_volume_params,
}


@dataclass(frozen=True)
class TouchPulseEvent:
    """Pulso tactil capturado desde el teclado fisico Drop CTRL v2."""

    led_index: int
    timestamp: float
    pressed: bool = True

    def __post_init__(self) -> None:
        idx = _validate_led_index(self.led_index)
        ts = _require_float(self.timestamp, "timestamp", 0.0)
        object.__setattr__(self, "led_index", idx)
        object.__setattr__(self, "timestamp", ts)
        object.__setattr__(self, "pressed", bool(self.pressed))


@dataclass(frozen=True)
class VolumeSample:
    """Instantanea normalizada del volumen maestro Windows para pistas OSD."""

    level: float = 0.0
    muted: bool = False
    last_change_mono: float = -1e9

    def __post_init__(self) -> None:
        lvl = _require_float(self.level, "level", 0.0)
        clamped = max(0.0, min(1.0, lvl))
        last_mono = _require_float(self.last_change_mono, "last_change_mono", -1e9)
        object.__setattr__(self, "level", clamped)
        object.__setattr__(self, "muted", bool(self.muted))
        object.__setattr__(self, "last_change_mono", last_mono)


@dataclass
class AnimationTrack:
    """Pista de animacion apilable vinculada a una capa, regla o destino fisico."""

    id: str
    name: str
    scope: str = "compositor_layer"
    scope_id: str = "base"
    target_mode: str = "region"
    leds: list[int] = field(default_factory=list)
    region: str = ""
    effect: str = "fade_in_out"
    params: dict[str, Any] = field(default_factory=dict)
    blend_mode: str = "alpha"
    priority: int = 10
    enabled: bool = True
    also_fn_layer: bool = False

    def __post_init__(self) -> None:
        raw_name = str(self.name or "").strip()
        raw_id = str(self.id or "").strip()
        if not raw_id:
            if not raw_name:
                raise ValueError("AnimationTrack requiere `id` o `name`.")
            raw_id = _sanitize_slug(raw_name)
        self.id = raw_id
        self.name = raw_name or raw_id

        self.scope, self.scope_id = _normalize_scope(self.scope, self.scope_id)

        mode = str(self.target_mode or "").strip().lower()
        if mode not in VALID_TARGET_MODES:
            raise ValueError(f"target_mode invalido: {self.target_mode}")
        self.target_mode = mode
        self.region = str(self.region or "").strip().lower()
        resolved = resolve_target_leds(self.target_mode, self.leds, self.region)
        if self.target_mode in ("single_key", "multi_key", "custom_order"):
            self.leds = resolved
        else:
            self.leds = [_validate_led_index(i) for i in self.leds]

        eff = str(self.effect or "").strip().lower()
        if eff not in VALID_EFFECTS:
            raise ValueError(f"effect invalido: {self.effect}")
        self.effect = eff

        blend = str(self.blend_mode or "alpha").strip().lower()
        if blend not in VALID_BLEND_MODES:
            raise ValueError(f"blend_mode invalido: {self.blend_mode}")
        self.blend_mode = blend

        self.priority = _require_int_bounded(self.priority, "priority", 10)
        self.enabled = bool(self.enabled)
        self.also_fn_layer = bool(self.also_fn_layer)

        raw_params = dict(self.params) if self.params else {}
        self.params = _PARAM_NORMALIZERS[self.effect](raw_params, self.target_mode)

    def resolved_leds(self) -> list[int]:
        """Devuelve la lista ordenada de indices LED `[0..118]` afectados."""
        return resolve_target_leds(self.target_mode, self.leds, self.region)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "scope": self.scope,
            "scope_id": self.scope_id,
            "target_mode": self.target_mode,
            "leds": list(self.leds),
            "region": self.region,
            "effect": self.effect,
            "params": json.loads(json.dumps(self.params)),
            "blend_mode": self.blend_mode,
            "priority": self.priority,
            "enabled": self.enabled,
            "also_fn_layer": self.also_fn_layer,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> AnimationTrack:
        if not isinstance(raw, Mapping):
            raise ValueError("AnimationTrack requiere un objeto JSON.")
        raw_id = raw.get("id")
        raw_name = raw.get("name")
        raw_scope = raw.get("scope")
        raw_scope_id = raw.get("scope_id")
        raw_target_mode = raw.get("target_mode")
        raw_leds = raw.get("leds")
        if raw_leds is not None and not isinstance(raw_leds, (list, tuple)):
            raise ValueError("`leds` debe ser una lista de indices LED.")
        raw_region = raw.get("region")
        raw_effect = raw.get("effect")
        raw_params = raw.get("params")
        if raw_params is not None and not isinstance(raw_params, Mapping):
            raise ValueError("`params` debe ser un objeto JSON.")
        raw_blend = raw.get("blend_mode")
        raw_priority = _require_int_bounded(raw.get("priority"), "priority", 10)
        raw_enabled = raw.get("enabled")
        return cls(
            id=str(raw_id or ""),
            name=str(raw_name if raw_name is not None else (raw_id or "")),
            scope=str(raw_scope or "compositor_layer"),
            scope_id=str("base" if raw_scope_id is None else raw_scope_id),
            target_mode=str(raw_target_mode or "region"),
            leds=list(raw_leds or []),
            region=str(raw_region or ""),
            effect=str(raw_effect or "fade_in_out"),
            params=dict(raw_params or {}),
            blend_mode=str(raw_blend or "alpha"),
            priority=raw_priority,
            enabled=bool(True if raw_enabled is None else raw_enabled),
            also_fn_layer=bool(raw.get("also_fn_layer", False)),
        )


def _blank_frame() -> list[RgbaPixel]:
    return [RgbaPixel.transparent() for _ in range(LED_COUNT)]


def _paint_uniform(target_leds: Sequence[int], pixel: RgbaPixel) -> list[RgbaPixel]:
    frame = _blank_frame()
    if pixel.a == 0:
        return frame
    for idx in target_leds:
        frame[idx] = pixel
    return frame


def _modulate_color(
    color: RgbaPixel,
    factor: float,
    *,
    min_alpha: int = 0,
    color_b: RgbaPixel | None = None,
) -> RgbaPixel:
    u = max(0.0, min(1.0, float(factor)))
    if color_b is not None:
        return interpolate_rgba((color_b, color), u)
    alpha = _clamp_u8(min_alpha + (color.a - min_alpha) * u)
    return RgbaPixel(color.r, color.g, color.b, alpha)


def eval_fade_in_out(
    track: AnimationTrack,
    start_time: float,
    now_mono: float,
    target_leds: Sequence[int] | None = None,
) -> tuple[list[RgbaPixel], bool]:
    """Evaluador determinista de respiracion continua o pulso unico `fade_in_out`."""
    leds = track.resolved_leds() if target_leds is None else target_leds
    p = track.params
    color = _coerce_rgba(p["color"])
    color_b = _coerce_rgba(p["color_b"]) if "color_b" in p else None
    curve = str(p["curve"])
    min_alpha = int(p["min_alpha"])
    elapsed_ms = max(0.0, (now_mono - start_time) * 1000.0)

    if p["once"]:
        fade_in_ms = float(p["fade_in_ms"])
        hold_ms = float(p["hold_ms"])
        fade_out_ms = float(p["fade_out_ms"])
        total_ms = fade_in_ms + hold_ms + fade_out_ms
        if total_ms <= 0.0 or elapsed_ms >= total_ms:
            return _blank_frame(), False
        factor = _envelope_trapezoid(elapsed_ms, fade_in_ms, hold_ms, fade_out_ms, curve)
        px = _modulate_color(color, factor, min_alpha=min_alpha, color_b=color_b)
        return _paint_uniform(leds, px), True

    period_ms = float(p["period_ms"])
    repeat_count = int(p["repeat_count"])
    if repeat_count > 0 and elapsed_ms >= repeat_count * period_ms:
        return _blank_frame(), False
    phase = (elapsed_ms % period_ms) / period_ms
    ping_pong = 1.0 - abs(2.0 * phase - 1.0)
    factor = _ease_01(ping_pong, curve)
    px = _modulate_color(color, factor, min_alpha=min_alpha, color_b=color_b)
    return _paint_uniform(leds, px), True


def eval_on_off(
    track: AnimationTrack,
    start_time: float,
    now_mono: float,
    target_leds: Sequence[int] | None = None,
) -> tuple[list[RgbaPixel], bool]:
    """Evaluador determinista de parpadeo `on_off` con flanco opcional y repeticiones."""
    leds = track.resolved_leds() if target_leds is None else target_leds
    p = track.params
    on_ms = float(p["on_ms"])
    off_ms = float(p["off_ms"])
    edge_ms = float(p["edge_ms"])
    repeat_count = int(p["repeat_count"])
    cycle_ms = on_ms + off_ms
    elapsed_ms = max(0.0, (now_mono - start_time) * 1000.0)

    if repeat_count > 0 and elapsed_ms >= repeat_count * cycle_ms:
        return _blank_frame(), False

    color_on = _coerce_rgba(p["color_on"])
    color_off = _coerce_rgba(p["color_off"])
    t_cyc = elapsed_ms % cycle_ms

    if edge_ms <= 0.0:
        px = color_on if t_cyc < on_ms else color_off
        return _paint_uniform(leds, px), True

    edge_up = min(edge_ms, on_ms)
    edge_down = min(edge_ms, off_ms)
    if t_cyc < on_ms:
        mix = t_cyc / edge_up if edge_up > 0.0 and t_cyc < edge_up else 1.0
    else:
        t_off = t_cyc - on_ms
        mix = max(0.0, 1.0 - t_off / edge_down) if edge_down > 0.0 and t_off < edge_down else 0.0
    return _paint_uniform(leds, interpolate_rgba((color_off, color_on), mix)), True


def _spatial_phase_offset(led_idx: int, order_pos: int, total_count: int, axis: str) -> float:
    if axis == "order":
        return order_pos / max(1, total_count)
    qx, qy = LED_COORDINATES.get(led_idx, (_KEYBOARD_CENTER_X, _KEYBOARD_CENTER_Y))
    if axis in ("x", "ltr"):
        return qx / _KEYBOARD_MAX_X
    if axis == "rtl":
        return 1.0 - (qx / _KEYBOARD_MAX_X)
    if axis == "y":
        return qy / _KEYBOARD_MAX_Y
    return math.hypot(qx - _KEYBOARD_CENTER_X, qy - _KEYBOARD_CENTER_Y) / _KEYBOARD_MAX_RADIUS


def _sample_cycle_color(
    palette_loop: Sequence[RgbaPixel],
    phase: float,
    *,
    use_spectrum: bool,
    saturation: float,
    value: float,
    alpha: int,
) -> RgbaPixel:
    p = phase % 1.0
    target_alpha = _clamp_u8(alpha)
    if use_spectrum or not palette_loop:
        r_f, g_f, b_f = colorsys.hsv_to_rgb(p, saturation, value)
        return RgbaPixel(_clamp_u8(r_f * 255.0), _clamp_u8(g_f * 255.0), _clamp_u8(b_f * 255.0), target_alpha)
    base_px = palette_loop[0] if len(palette_loop) == 1 else interpolate_rgba(palette_loop, p)
    if target_alpha == 255:
        return base_px
    return RgbaPixel(
        base_px.r,
        base_px.g,
        base_px.b,
        _clamp_u8(base_px.a * (target_alpha / 255.0)),
    )


def eval_color_shift(
    track: AnimationTrack,
    start_time: float,
    now_mono: float,
    target_leds: Sequence[int] | None = None,
) -> tuple[list[RgbaPixel], bool]:
    """Evaluador determinista de transicion cromatica sincronizada, espectro y onda espacial."""
    leds = track.resolved_leds() if target_leds is None else target_leds
    p = track.params
    period_ms = float(p["period_ms"])
    repeat_count = int(p["repeat_count"])
    elapsed_ms = max(0.0, (now_mono - start_time) * 1000.0)
    if repeat_count > 0 and elapsed_ms >= repeat_count * period_ms:
        return _blank_frame(), False

    phase = (elapsed_ms % period_ms) / period_ms
    if p["reverse"]:
        phase = (1.0 - phase) % 1.0

    palette = [_coerce_rgba(c) for c in p["colors"]]
    palette_loop = palette + [palette[0]] if len(palette) > 1 else palette
    submode = str(p["submode"])
    sat = float(p["saturation"])
    val = float(p["value"])
    alpha = int(p["alpha"])

    if submode != "spatial_wave":
        px = _sample_cycle_color(
            palette_loop,
            phase,
            use_spectrum=(submode == "spectrum" or bool(p["spectrum"])),
            saturation=sat,
            value=val,
            alpha=alpha,
        )
        return _paint_uniform(leds, px), True

    frame = _blank_frame()
    axis = str(p["axis"])
    wave_cycles = float(p["wave_cycles"])
    total_count = len(leds)
    use_spectrum = bool(p["spectrum"])
    for order_pos, idx in enumerate(leds):
        offset = _spatial_phase_offset(idx, order_pos, total_count, axis)
        local_phase = (phase - offset * wave_cycles) % 1.0
        frame[idx] = _sample_cycle_color(
            palette_loop,
            local_phase,
            use_spectrum=use_spectrum,
            saturation=sat,
            value=val,
            alpha=alpha,
        )
    return frame, True


def _touch_total_ms(params: Mapping[str, Any]) -> float:
    return float(params["attack_ms"]) + float(params["hold_ms"]) + float(params["fade_out_ms"])


def _collect_active_touch_pulses(
    events: Sequence[TouchPulseEvent],
    now_mono: float,
    params: Mapping[str, Any],
    allowed_leds: set[int] | None = None,
) -> tuple[list[tuple[TouchPulseEvent, float, float]], bool]:
    attack_ms = float(params["attack_ms"])
    hold_ms = float(params["hold_ms"])
    fade_out_ms = float(params["fade_out_ms"])
    total_ms = attack_ms + hold_ms + fade_out_ms
    curve = str(params["curve"])
    active: list[tuple[TouchPulseEvent, float, float]] = []
    any_active = False
    for ev in events:
        if not ev.pressed:
            continue
        if allowed_leds is not None and ev.led_index not in allowed_leds:
            continue
        age_ms = (now_mono - ev.timestamp) * 1000.0
        if not 0.0 <= age_ms < total_ms:
            continue
        any_active = True
        env = _envelope_trapezoid(age_ms, attack_ms, hold_ms, fade_out_ms, curve)
        if env > 0.0:
            active.append((ev, age_ms, env))
    return active, any_active


def eval_touch_reactive(
    track: AnimationTrack,
    events: Sequence[TouchPulseEvent],
    now_mono: float,
    *,
    touch_enabled: bool = True,
    target_leds: Sequence[int] | None = None,
) -> tuple[list[RgbaPixel], bool]:
    """Evaluador determinista de pulsos tactiles (`key_fade`, `ripple`, `target_burst`)."""
    if not touch_enabled:
        return _blank_frame(), False

    leds = track.resolved_leds() if target_leds is None else target_leds
    if not leds:
        return _blank_frame(), False

    p = track.params
    submode = str(p["submode"])
    color = _coerce_rgba(p["color"])
    color_b = _coerce_rgba(p["color_b"]) if "color_b" in p else None

    pulses, any_active = _collect_active_touch_pulses(
        events,
        now_mono,
        p,
        allowed_leds=set(leds) if submode == "key_fade" else None,
    )
    intensities: dict[int, float] = {}

    if submode == "key_fade":
        for ev, _, env in pulses:
            if env > intensities.get(ev.led_index, 0.0):
                intensities[ev.led_index] = env
    elif submode == "target_burst":
        max_env = max((env for _, _, env in pulses), default=0.0)
        if max_env > 0.0:
            for idx in leds:
                intensities[idx] = max_env
    else:  # ripple
        speed = float(p["ripple_speed_px_s"])
        half_width = max(1.0, float(p["ripple_width_px"]) * 0.5)
        for ev, age_ms, env in pulses:
            ox, oy = LED_COORDINATES.get(ev.led_index, (_KEYBOARD_CENTER_X, _KEYBOARD_CENTER_Y))
            radius = speed * (age_ms / 1000.0)
            for idx in leds:
                lx, ly = LED_COORDINATES.get(idx, (_KEYBOARD_CENTER_X, _KEYBOARD_CENTER_Y))
                ring = 1.0 - abs(math.hypot(lx - ox, ly - oy) - radius) / half_width
                if ring > 0.0:
                    val = ring * env
                    if val > intensities.get(idx, 0.0):
                        intensities[idx] = val

    if not intensities:
        return _blank_frame(), any_active

    frame = _blank_frame()
    for idx, intensity in intensities.items():
        if intensity <= 0.0:
            continue
        frame[idx] = _modulate_color(color, intensity, color_b=color_b)
    return frame, any_active


def eval_volume_meter(
    track: AnimationTrack,
    sample: VolumeSample,
    now_mono: float,
    target_leds: Sequence[int] | None = None,
) -> tuple[list[RgbaPixel], bool]:
    """Evaluador determinista de barra/indicador de volumen con OSD auto-ocultable."""
    leds = track.resolved_leds() if target_leds is None else target_leds
    if not leds:
        return _blank_frame(), False

    p = track.params
    display_mode = str(p["display_mode"])
    if display_mode == "always":
        osd_factor = 1.0
        still_active = True
    else:
        fade_in_ms = float(p["fade_in_ms"])
        hold_ms = float(p["hold_ms"])
        fade_out_ms = float(p["fade_out_ms"])
        total_ms = fade_in_ms + hold_ms + fade_out_ms
        age_ms = (now_mono - sample.last_change_mono) * 1000.0
        if not 0.0 <= age_ms < total_ms:
            return _blank_frame(), False
        osd_factor = _envelope_trapezoid(age_ms, fade_in_ms, hold_ms, fade_out_ms)
        still_active = True

    if osd_factor <= 0.0:
        return _blank_frame(), still_active

    submode = str(p["submode"])
    colors = p["colors"]
    mute_color = _coerce_rgba(p["mute_color"])
    frame = _blank_frame()

    if submode == "uniform_color_shift":
        col = mute_color if sample.muted else interpolate_rgba(colors, sample.level)
        px = RgbaPixel(col.r, col.g, col.b, _clamp_u8(col.a * osd_factor))
        return _paint_uniform(leds, px), still_active

    total_leds = len(leds)
    fill_leds = sample.level * total_leds
    if sample.muted and fill_leds < 1.0:
        fill_leds = 1.0

    shared_col = mute_color if sample.muted else (
        interpolate_rgba(colors, sample.level) if submode == "bar_and_color_shift" else None
    )
    for pos, idx in enumerate(leds):
        led_fill = max(0.0, min(1.0, fill_leds - pos))
        if led_fill <= 0.0:
            continue
        base_col = shared_col if shared_col is not None else interpolate_rgba(
            colors, pos / max(1, total_leds - 1)
        )
        alpha = _clamp_u8(base_col.a * led_fill * osd_factor)
        if alpha > 0:
            frame[idx] = RgbaPixel(base_col.r, base_col.g, base_col.b, alpha)
    return frame, still_active


class AnimationEngine:
    """Gestor de pistas apilables, pulsos tactiles, muestras de audio y evaluacion RAM."""

    def __init__(
        self,
        *,
        touch_reactive_enabled: bool = True,
        target_fps: int = 30,
    ) -> None:
        self.touch_reactive_enabled: bool = bool(touch_reactive_enabled)
        self.target_fps: int = _validate_fps(target_fps)
        self._tracks: dict[str, AnimationTrack] = {}
        self._ephemeral_tracks: dict[str, AnimationTrack] = {}
        self._start_times: dict[str, float] = {}
        self._touch_events: deque[TouchPulseEvent] = deque(maxlen=_MAX_TOUCH_EVENTS)
        self._audio_sample: VolumeSample = VolumeSample()

    @staticmethod
    def _track_key(track_id: str, ephemeral: bool) -> str:
        prefix = "ephem" if ephemeral else "persist"
        return f"{prefix}:{track_id}"

    def _iter_track_entries(self, *, enabled_only: bool = False) -> list[tuple[str, AnimationTrack]]:
        entries: list[tuple[str, AnimationTrack]] = []
        for tid, track in self._tracks.items():
            if not enabled_only or track.enabled:
                entries.append((self._track_key(tid, False), track))
        for tid, track in self._ephemeral_tracks.items():
            if not enabled_only or track.enabled:
                entries.append((self._track_key(tid, True), track))
        return entries

    def upsert_track(
        self,
        track: AnimationTrack,
        start_time: float | None = None,
        *,
        ephemeral: bool = False,
        reset_start: bool = False,
    ) -> AnimationTrack:
        store = self._ephemeral_tracks if ephemeral else self._tracks
        key = self._track_key(track.id, ephemeral)
        store[track.id] = track
        if start_time is not None:
            self._start_times[key] = float(start_time)
        elif reset_start or key not in self._start_times:
            self._start_times[key] = time.monotonic()
        return track

    def upsert_ephemeral_track(
        self,
        track: AnimationTrack,
        start_time: float | None = None,
        *,
        reset_start: bool = True,
    ) -> AnimationTrack:
        return self.upsert_track(track, start_time=start_time, ephemeral=True, reset_start=reset_start)

    def remove_track(self, track_id: str, *, ephemeral: bool | None = None) -> bool:
        removed = False
        if ephemeral in (None, False) and track_id in self._tracks:
            del self._tracks[track_id]
            self._start_times.pop(self._track_key(track_id, False), None)
            removed = True
        if ephemeral in (None, True) and track_id in self._ephemeral_tracks:
            del self._ephemeral_tracks[track_id]
            self._start_times.pop(self._track_key(track_id, True), None)
            removed = True
        return removed

    def remove_ephemeral_track(self, track_id: str) -> bool:
        return self.remove_track(track_id, ephemeral=True)

    def get_track(self, track_id: str, *, ephemeral: bool = False) -> AnimationTrack | None:
        store = self._ephemeral_tracks if ephemeral else self._tracks
        return store.get(track_id)

    def list_tracks(self, *, include_ephemeral: bool = False) -> list[AnimationTrack]:
        items = list(self._tracks.values())
        if include_ephemeral:
            items.extend(self._ephemeral_tracks.values())
        return items

    def set_track_enabled(
        self,
        track_id: str,
        enabled: bool,
        *,
        now_mono: float | None = None,
    ) -> bool:
        track = self._tracks.get(track_id)
        if track is None:
            return False
        was_enabled = track.enabled
        track.enabled = bool(enabled)
        if track.enabled and not was_enabled:
            self._start_times[self._track_key(track_id, False)] = (
                time.monotonic() if now_mono is None else float(now_mono)
            )
        return True

    def replace_persistent_tracks(
        self,
        tracks: Sequence[AnimationTrack],
        *,
        now_mono: float | None = None,
    ) -> None:
        ts = time.monotonic() if now_mono is None else float(now_mono)
        for tid in list(self._tracks.keys()):
            self._start_times.pop(self._track_key(tid, False), None)
        self._tracks.clear()
        for track in tracks:
            self.upsert_track(track, start_time=ts, ephemeral=False)

    def clear_ephemeral_tracks(self) -> None:
        for tid in list(self._ephemeral_tracks.keys()):
            self._start_times.pop(self._track_key(tid, True), None)
        self._ephemeral_tracks.clear()

    def clear_tracks(self, *, include_ephemeral: bool = True) -> None:
        for tid in list(self._tracks.keys()):
            self._start_times.pop(self._track_key(tid, False), None)
        self._tracks.clear()
        if include_ephemeral:
            self.clear_ephemeral_tracks()

    def clear_touch_events(self) -> None:
        self._touch_events.clear()

    def set_touch_reactive_enabled(self, enabled: bool) -> None:
        self.touch_reactive_enabled = bool(enabled)
        if not self.touch_reactive_enabled:
            self._touch_events.clear()

    def set_target_fps(self, target_fps: int) -> None:
        self.target_fps = _validate_fps(target_fps)

    def record_touch(
        self,
        led_index: int,
        pressed: bool = True,
        now_mono: float | None = None,
    ) -> bool:
        idx = _validate_led_index(led_index)
        if not self.touch_reactive_enabled or not pressed:
            return False
        ts = time.monotonic() if now_mono is None else float(now_mono)
        self._touch_events.append(TouchPulseEvent(led_index=idx, timestamp=ts, pressed=True))
        return True

    def update_audio_sample(self, sample: VolumeSample) -> None:
        self._audio_sample = sample

    @property
    def audio_sample(self) -> VolumeSample:
        return self._audio_sample

    def has_touch_tracks(self) -> bool:
        return any(
            track.effect == "touch_reactive"
            for _, track in self._iter_track_entries(enabled_only=True)
        )

    def has_volume_tracks(self) -> bool:
        return any(
            track.effect == "volume_meter"
            for _, track in self._iter_track_entries(enabled_only=True)
        )

    def _purge_expired_touch_events(
        self,
        now_mono: float,
        extra_track: AnimationTrack | None = None,
    ) -> None:
        if not self._touch_events:
            return
        ceilings = [
            _touch_total_ms(track.params)
            for _, track in self._iter_track_entries(enabled_only=True)
            if track.effect == "touch_reactive"
        ]
        if extra_track is not None and extra_track.effect == "touch_reactive":
            ceilings.append(_touch_total_ms(extra_track.params))
        max_total_ms = max(ceilings, default=5000.0)
        kept = [
            ev
            for ev in self._touch_events
            if (now_mono - ev.timestamp) * 1000.0 <= max_total_ms
        ]
        if len(kept) != len(self._touch_events):
            self._touch_events = deque(kept, maxlen=_MAX_TOUCH_EVENTS)

    def _resolve_start_time(self, track: AnimationTrack, fallback_mono: float) -> float:
        if self._tracks.get(track.id) is track:
            p_key = self._track_key(track.id, False)
            if p_key in self._start_times:
                return self._start_times[p_key]
        if self._ephemeral_tracks.get(track.id) is track:
            e_key = self._track_key(track.id, True)
            if e_key in self._start_times:
                return self._start_times[e_key]
        p_key = self._track_key(track.id, False)
        if p_key in self._start_times:
            return self._start_times[p_key]
        e_key = self._track_key(track.id, True)
        if e_key in self._start_times:
            return self._start_times[e_key]
        return fallback_mono

    def _eval_single(
        self,
        track: AnimationTrack,
        start_time: float,
        now_mono: float,
    ) -> tuple[list[RgbaPixel], bool]:
        if not track.enabled:
            return _blank_frame(), False
        if track.effect == "fade_in_out":
            return eval_fade_in_out(track, start_time, now_mono)
        if track.effect == "on_off":
            return eval_on_off(track, start_time, now_mono)
        if track.effect == "color_shift":
            return eval_color_shift(track, start_time, now_mono)
        if track.effect == "touch_reactive":
            return eval_touch_reactive(
                track,
                self._touch_events,
                now_mono,
                touch_enabled=self.touch_reactive_enabled,
            )
        return eval_volume_meter(track, self._audio_sample, now_mono)

    def has_continuous_work(self, now_mono: float | None = None) -> bool:
        ts = time.monotonic() if now_mono is None else float(now_mono)
        self._purge_expired_touch_events(ts)
        for key, track in self._iter_track_entries(enabled_only=True):
            start_t = self._start_times.get(key, ts)
            if track.effect == "touch_reactive":
                if not self.touch_reactive_enabled:
                    continue
                total_ms = _touch_total_ms(track.params)
                if any(
                    0.0 <= (ts - ev.timestamp) * 1000.0 < total_ms
                    for ev in self._touch_events
                    if ev.pressed
                ):
                    return True
                continue
            _, active = self._eval_single(track, start_t, ts)
            if active:
                return True
        return False

    def evaluate_track_pixels(
        self,
        track: AnimationTrack,
        now_mono: float | None = None,
    ) -> list[RgbaPixel]:
        """Evalua una pista individual y devuelve un frame completo de 119 `RgbaPixel`."""
        ts = time.monotonic() if now_mono is None else float(now_mono)
        self._purge_expired_touch_events(ts, extra_track=track)
        start_t = self._resolve_start_time(track, ts)
        pixels, _ = self._eval_single(track, start_t, ts)
        return pixels

    def is_track_active(
        self,
        track_id: str,
        *,
        ephemeral: bool = False,
        now_mono: float | None = None,
    ) -> bool:
        """Devuelve True si la pista indicada esta habilitada y activa en `now_mono`."""
        track = self.get_track(track_id, ephemeral=ephemeral)
        if track is None or not track.enabled:
            return False
        ts = time.monotonic() if now_mono is None else float(now_mono)
        if track.effect == "touch_reactive":
            self._purge_expired_touch_events(ts, extra_track=track)
        key = self._track_key(track_id, ephemeral)
        start_t = self._start_times.get(key, ts)
        _, track_active = self._eval_single(track, start_t, ts)
        return bool(track_active)

    def evaluate_all(
        self,
        now_mono: float | None = None,
    ) -> tuple[dict[tuple[str, str], list[tuple[int, str, list[RgbaPixel]]]], bool]:
        """Evalua todas las pistas activas agrupadas por `(scope, scope_id)`."""
        ts = time.monotonic() if now_mono is None else float(now_mono)
        self._purge_expired_touch_events(ts)
        grouped_raw: dict[tuple[str, str], list[tuple[int, int, str, list[RgbaPixel]]]] = {}
        still_animating = False

        for order_idx, (key, track) in enumerate(self._iter_track_entries(enabled_only=True)):
            start_t = self._start_times.get(key, ts)
            pixels, track_active = self._eval_single(track, start_t, ts)
            if track_active:
                still_animating = True
            if any(px.a > 0 for px in pixels):
                bucket = grouped_raw.setdefault((track.scope, track.scope_id), [])
                bucket.append((track.priority, order_idx, track.blend_mode, pixels))
                # Proyeccion opcional sobre capa Fn (L1) para que siga visible al mantener Fn.
                if track.also_fn_layer and track.scope == "compositor_layer":
                    fn_bucket = grouped_raw.setdefault(("hardware_layer", "1"), [])
                    fn_bucket.append((track.priority, order_idx, track.blend_mode, pixels))

        grouped: dict[tuple[str, str], list[tuple[int, str, list[RgbaPixel]]]] = {}
        for target_key, entries in grouped_raw.items():
            entries.sort(key=lambda item: (item[0], item[1]))
            grouped[target_key] = [(prio, blend, px) for prio, _, blend, px in entries]
        return grouped, still_animating

    def evaluate_targets(
        self,
        now_mono: float | None = None,
    ) -> dict[tuple[str, str], list[tuple[int, str, list[RgbaPixel]]]]:
        """Devuelve overlays evaluados por `(scope, scope_id)` ordenados por prioridad."""
        grouped, _ = self.evaluate_all(now_mono=now_mono)
        return grouped


def built_in_animation_presets() -> dict[str, dict[str, Any]]:
    """Catalogo de presets de animacion en RAM listos para cargar o editar."""
    return {
        "volume_f1_f12_osd": {
            "id": "volume_f1_f12_osd",
            "name": "Volumen F1..F12 OSD",
            "scope": "compositor_layer",
            "scope_id": "base",
            "target_mode": "custom_order",
            "leds": list(LED_REGIONS["f_row"]),
            "region": "f_row",
            "effect": "volume_meter",
            "params": {
                "submode": "bar_and_color_shift",
                "display_mode": "osd",
                "colors": [[0, 220, 140, 255], [255, 200, 0, 255], [255, 45, 45, 255]],
                "mute_color": [255, 40, 40, 255],
                "fade_in_ms": 80,
                "hold_ms": 1800,
                "fade_out_ms": 450,
            },
            "blend_mode": "alpha",
            "priority": 50,
            "enabled": True,
            "also_fn_layer": True,
        },
        "touch_ripple_all": {
            "id": "touch_ripple_all",
            "name": "Onda Tactil Completa",
            "scope": "compositor_layer",
            "scope_id": "base",
            "target_mode": "region",
            "leds": [],
            "region": "all",
            "effect": "touch_reactive",
            "params": {
                "submode": "ripple",
                "color": [0, 220, 255, 255],
                "fade_out_ms": 650,
                "ripple_speed_px_s": 260,
                "ripple_width_px": 50,
            },
            "blend_mode": "additive",
            "priority": 30,
            "enabled": True,
        },
        "touch_chassis_burst": {
            "id": "touch_chassis_burst",
            "name": "Destello Chasis al Pulsar",
            "scope": "compositor_layer",
            "scope_id": "base",
            "target_mode": "chassis_all",
            "leds": [],
            "region": "underglow",
            "effect": "touch_reactive",
            "params": {
                "submode": "target_burst",
                "color": [0, 220, 255, 255],
                "fade_out_ms": 420,
            },
            "blend_mode": "alpha",
            "priority": 25,
            "enabled": True,
        },
        "chassis_wave_cyan_magenta": {
            "id": "chassis_wave_cyan_magenta",
            "name": "Onda Perimetro Cyan/Magenta",
            "scope": "compositor_layer",
            "scope_id": "base",
            "target_mode": "chassis_all",
            "leds": [],
            "region": "underglow",
            "effect": "color_shift",
            "params": {
                "submode": "spatial_wave",
                "axis": "x",
                "colors": [[0, 220, 255, 255], [255, 60, 180, 255]],
                "period_ms": 3200,
                "wave_cycles": 1.0,
            },
            "blend_mode": "alpha",
            "priority": 10,
            "enabled": True,
        },
        "keys_breathing_cyan": {
            "id": "keys_breathing_cyan",
            "name": "Respiracion Teclas Cyan",
            "scope": "compositor_layer",
            "scope_id": "base",
            "target_mode": "all_keys",
            "leds": [],
            "region": "keys",
            "effect": "fade_in_out",
            "params": {
                "color": [0, 220, 255, 255],
                "period_ms": 2400,
                "curve": "sine",
                "min_alpha": 24,
            },
            "blend_mode": "alpha",
            "priority": 10,
            "enabled": True,
        },
    }


def _resolve_store_path(profiles_dir: Path | None = None) -> tuple[Path, Path]:
    root = (profiles_dir or _compositor_profiles_dir()).resolve()
    target = (root / ANIMATIONS_FILENAME).resolve()
    if not target.is_relative_to(root):
        raise ValueError("Ruta de animaciones fuera de profiles/.")
    return root, target


def load_animations_store(
    profiles_dir: Path | None = None,
) -> tuple[bool, int, list[AnimationTrack]]:
    """Carga estado y pistas persistentes desde `profiles/animations.local.json`."""
    _, target = _resolve_store_path(profiles_dir)
    if not target.is_file():
        return True, 30, []
    raw = json.loads(target.read_text(encoding="utf-8"))
    if not isinstance(raw, Mapping):
        raise ValueError("Archivo de animaciones corrupto: se esperaba un objeto JSON.")
    touch_enabled = bool(raw.get("touch_reactive_enabled", True))
    target_fps = _validate_fps(raw.get("target_fps", 30))
    raw_tracks = raw.get("tracks", [])
    if not isinstance(raw_tracks, list):
        raise ValueError("Archivo de animaciones corrupto: `tracks` debe ser una lista.")
    tracks = [AnimationTrack.from_dict(item) for item in raw_tracks]
    return touch_enabled, target_fps, tracks


def save_animations_store(
    tracks: Sequence[AnimationTrack],
    *,
    touch_reactive_enabled: bool = True,
    target_fps: int = 30,
    profiles_dir: Path | None = None,
) -> Path:
    """Guarda de forma atomica pistas y ajustes globales en `profiles/animations.local.json`."""
    root, target = _resolve_store_path(profiles_dir)
    root.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema": "ctrl_studio_animations_v1",
        "touch_reactive_enabled": bool(touch_reactive_enabled),
        "target_fps": _validate_fps(target_fps),
        "tracks": [track.to_dict() for track in tracks],
    }
    encoded = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    tmp_path: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=root,
            prefix=".animations_",
            suffix=".tmp",
            delete=False,
        ) as handle:
            tmp_path = handle.name
            handle.write(encoded)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, target)
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
    return target
