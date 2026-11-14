"""Compositor multicapa RGBA, control de brillo lineal 255 PWM y guardia de presupuesto USB."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
import copy
from dataclasses import dataclass, field
import json
import math
from pathlib import Path
import re
from typing import Any

from src.config import PROJECT_ROOT
from src.xap_hid import (
    LED_COUNT,
    LED_REGIONS,
    RGB_MATRIX_MAX_VAL,
    RgbaPixel,
    compute_frame_power_ratio,
    scale_pixels_for_budget,
)

PROFILES_DIR = (PROJECT_ROOT / "profiles").resolve()
LIGHTING_FILE_PREFIX = "lighting_"
_SLUG_RE = re.compile(r"[^a-zA-Z0-9_-]+")

DEFAULT_LAYER_PRIORITIES: dict[str, int] = {
    "base": 100,
    "app_profile": 200,
    "alert": 300,
    "whatsapp": 400,
}

VALID_ANIMATION_EFFECTS: tuple[str, ...] = (
    "fade_in_out",
    "on_off",
    "color_shift",
    "touch_reactive",
    "volume_meter",
)
VALID_ANIMATION_BLEND_MODES: tuple[str, ...] = ("alpha", "additive")
_ANIMATION_TIMING_FLOAT_FIELDS: tuple[str, ...] = (
    "period_ms",
    "on_ms",
    "off_ms",
    "fade_in_ms",
    "hold_ms",
    "fade_out_ms",
    "edge_ms",
    "attack_ms",
    "speed",
    "ripple_speed_px_s",
    "ripple_width_px",
)


@dataclass(frozen=True)
class CompositorLayer:
    """Capa logica ordenada por prioridad (mayor prioridad sobrescribe/mezcla sobre menor)."""

    name: str
    priority: int
    enabled: bool
    pixels: list[RgbaPixel]

    def __post_init__(self) -> None:
        if len(self.pixels) != LED_COUNT:
            raise ValueError(
                f"Capa '{self.name}' debe contener exactamente {LED_COUNT} pixeles, no {len(self.pixels)}"
            )


@dataclass(frozen=True)
class PowerBudgetReport:
    """Telemetria de consumo estimado y recorte/escalado por presupuesto USB."""

    brightness_mode: str
    max_power_budget_pct: int
    master_gain: float
    raw_power_pct: float
    final_power_pct: float
    scale_factor: float
    budget_clamped: bool
    max_channel_pwm: int
    active_led_count: int
    boosted_led_count: int
    estimated_ma: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "brightness_mode": self.brightness_mode,
            "max_power_budget_pct": self.max_power_budget_pct,
            "master_gain": round(self.master_gain, 3),
            "raw_power_pct": round(self.raw_power_pct, 1),
            "final_power_pct": round(self.final_power_pct, 1),
            "scale_factor": round(self.scale_factor, 4),
            "budget_clamped": self.budget_clamped,
            "max_channel_pwm": self.max_channel_pwm,
            "active_led_count": self.active_led_count,
            "boosted_led_count": self.boosted_led_count,
            "estimated_ma": round(self.estimated_ma, 1),
        }


def blend_rgba(bottom: RgbaPixel, top: RgbaPixel) -> RgbaPixel:
    """Combina `top` sobre `bottom` preservando alpha=0 para transparencia sobre animacion base."""
    if top.a == 0:
        return bottom
    if top.a == 255 or bottom.a == 0:
        return top
    inv_a = 255 - top.a
    r = (top.a * top.r + inv_a * bottom.r + 127) // 255
    g = (top.a * top.g + inv_a * bottom.g + 127) // 255
    b = (top.a * top.b + inv_a * bottom.b + 127) // 255
    a = max(bottom.a, top.a)
    return RgbaPixel(r=min(255, r), g=min(255, g), b=min(255, b), a=min(255, a))


def blend_additive(bottom: RgbaPixel, top: RgbaPixel) -> RgbaPixel:
    """Combina `top` sobre `bottom` mediante suma aditiva escalada por `top.a / 255`."""
    if top.a == 0:
        return bottom
    if bottom.a == 0:
        return top
    r = min(255, bottom.r + (top.r * top.a + 127) // 255)
    g = min(255, bottom.g + (top.g * top.a + 127) // 255)
    b = min(255, bottom.b + (top.b * top.a + 127) // 255)
    return RgbaPixel(r=r, g=g, b=b, a=min(255, max(bottom.a, top.a)))


def _coerce_int_no_bool(raw: Any, name: str) -> int:
    if isinstance(raw, bool):
        raise ValueError(f"{name} invalido (bool): {raw}")
    if isinstance(raw, float):
        if not math.isfinite(raw) or not raw.is_integer():
            raise ValueError(f"{name} debe ser entero finito: {raw}")
        return int(raw)
    if isinstance(raw, int):
        return raw
    try:
        return int(raw)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} entero invalido: {raw!r}") from exc


def _validate_non_negative_number(
    raw: Any,
    name: str,
    *,
    integer_only: bool = False,
    minimum: float = 0.0,
    strictly_positive: bool = False,
) -> int | float:
    if isinstance(raw, bool):
        raise ValueError(f"{name} invalido (bool): {raw}")
    try:
        num = float(raw)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f"{name} numerico invalido: {raw!r}") from exc
    if not math.isfinite(num) or num < minimum or (strictly_positive and num <= 0.0):
        op = ">" if strictly_positive and minimum == 0.0 else ">="
        bound = 0 if strictly_positive and minimum == 0.0 else minimum
        raise ValueError(f"{name} debe ser un numero finito {op} {bound}: {raw!r}")
    if integer_only:
        if not num.is_integer():
            raise ValueError(f"{name} debe ser entero >= {int(minimum)}: {raw!r}")
        return int(num)
    if isinstance(raw, int):
        return raw
    return 0.0 if num == 0.0 else num


def _timing_bounds_for_field(field_name: str, effect: str) -> tuple[float, bool]:
    """Devuelve `(minimum, strictly_positive)` para un campo temporal segun `effect`."""
    if field_name == "period_ms":
        return (20.0 if effect == "color_shift" else 10.0, False)
    if field_name in ("on_ms", "off_ms"):
        return (10.0, False)
    if field_name == "fade_out_ms":
        return (10.0 if effect == "touch_reactive" else 0.0, False)
    if field_name == "speed":
        return (0.0, True)
    if field_name in ("ripple_speed_px_s", "ripple_width_px"):
        return (1.0, False) if effect == "touch_reactive" else (0.0, True)
    return (0.0, False)


def _clone_spec_value(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {k: _clone_spec_value(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_clone_spec_value(item) for item in value]
    if isinstance(value, tuple):
        return tuple(_clone_spec_value(item) for item in value)
    return copy.copy(value)


def _normalize_animation_timing_fields(target: dict[str, Any], *, effect: str) -> None:
    for field_name in _ANIMATION_TIMING_FLOAT_FIELDS:
        if field_name in target:
            val = target[field_name]
            if val is None:
                target.pop(field_name)
            else:
                minimum, strictly_positive = _timing_bounds_for_field(field_name, effect)
                target[field_name] = _validate_non_negative_number(
                    val,
                    field_name,
                    minimum=minimum,
                    strictly_positive=strictly_positive,
                )
    if "repeat_count" in target:
        val = target["repeat_count"]
        if val is None:
            target.pop("repeat_count")
        else:
            target["repeat_count"] = _validate_non_negative_number(
                val, "repeat_count", integer_only=True
            )


def normalize_rule_animation_spec(raw: Any) -> dict[str, Any] | None:
    """Valida y normaliza una especificacion declarativa `animation` sin mutar la entrada."""
    if raw is None:
        return None
    if not isinstance(raw, Mapping):
        raise ValueError("El campo 'animation' debe ser un objeto JSON.")
    if len(raw) == 0:
        return None

    raw_effect = raw.get("effect")
    if raw_effect is not None and not isinstance(raw_effect, str):
        raise ValueError(f"effect invalido en animation: {raw_effect!r}")
    effect = ("" if raw_effect is None else raw_effect).strip().lower()
    if effect in ("", "static", "none"):
        return None
    if effect not in VALID_ANIMATION_EFFECTS:
        raise ValueError(f"effect invalido en animation: {raw_effect!r}")

    normalized: dict[str, Any] = _clone_spec_value(raw)
    normalized["effect"] = effect

    if "blend_mode" in normalized:
        raw_blend = normalized["blend_mode"]
        if raw_blend is None:
            normalized.pop("blend_mode")
        else:
            if not isinstance(raw_blend, str):
                raise ValueError(f"blend_mode invalido en animation: {raw_blend!r}")
            blend_mode = raw_blend.strip().lower()
            if blend_mode not in VALID_ANIMATION_BLEND_MODES:
                raise ValueError(f"blend_mode invalido en animation: {raw_blend!r}")
            normalized["blend_mode"] = blend_mode

    _normalize_animation_timing_fields(normalized, effect=effect)
    raw_params = normalized.get("params")
    if raw_params is not None:
        if not isinstance(raw_params, Mapping):
            raise ValueError("El subcampo 'animation.params' debe ser un objeto JSON.")
        params_copy = dict(raw_params)
        _normalize_animation_timing_fields(params_copy, effect=effect)
        normalized["params"] = params_copy

    return normalized


def sanitize_preset_slug(name: str) -> str:
    """Normaliza un identificador seguro de archivo bajo `profiles/lighting_<slug>.json`."""
    cleaned = _SLUG_RE.sub("_", (name or "").strip().lower()).strip("_-")
    if not cleaned:
        raise ValueError("El nombre del preset debe incluir caracteres alfanumericos validos.")
    return cleaned[:48]


def built_in_lighting_presets() -> dict[str, dict[str, Any]]:
    """Catalogo base de presets seguros listos para probar sin hardware previo."""
    blank = [[0, 0, 0, 0] for _ in range(LED_COUNT)]

    diag = [[14, 14, 16, 255] for _ in range(LED_COUNT)]
    diag[0] = [255, 255, 255, 255]
    for idx in (1, 2, 3, 4):
        diag[idx] = [255, 165, 0, 255]
    for idx in LED_REGIONS["wasd"] + LED_REGIONS["arrows"]:
        diag[idx] = [0, 220, 255, 255]
    for idx in LED_REGIONS["underglow"]:
        diag[idx] = [0, 120, 255, 255]

    prod = [[0, 0, 0, 0] for _ in range(LED_COUNT)]
    for idx in LED_REGIONS["f_row"]:
        prod[idx] = [180, 210, 255, 255]
    for idx in LED_REGIONS["underglow"]:
        prod[idx] = [60, 130, 220, 255]
    prod[0] = [255, 255, 255, 255]

    gaming = [[12, 12, 14, 255] for _ in range(LED_COUNT)]
    for idx in LED_REGIONS["wasd"]:
        gaming[idx] = [0, 255, 200, 255]
    for idx in LED_REGIONS["arrows"]:
        gaming[idx] = [255, 120, 0, 255]
    for idx in LED_REGIONS["underglow"]:
        gaming[idx] = [0, 160, 255, 255]

    ab_boost = [[18, 18, 20, 255] for _ in range(LED_COUNT)]
    for idx in (1, 2, 3, 4):  # F1..F4 limite HSV 191
        ab_boost[idx] = [191, 191, 191, 255]
    for idx in (5, 6, 7, 8):  # F5..F8 Boost lineal 255
        ab_boost[idx] = [255, 255, 255, 255]
    ab_boost[0] = [255, 255, 255, 255]

    return {
        "diagnostic_boost": {
            "id": "diagnostic_boost",
            "title": "DIAGNOSTICO BOOST",
            "description": "ESC en 255 PWM, F1..F4 ambar, WASD/flechas cian y perimetro azul.",
            "brightness_mode": "BOOST",
            "pixels": diag,
        },
        "productivity_cool": {
            "id": "productivity_cool",
            "title": "PRODUCTIVIDAD FRIA",
            "description": "Fila F + perimetro blanco frio y alfa 0 en teclas alfanumericas.",
            "brightness_mode": "ESTANDAR",
            "pixels": prod,
        },
        "gaming_wasd": {
            "id": "gaming_wasd",
            "title": "ENFOQUE WASD + FLECHAS",
            "description": "Destaca bloque WASD y flechas con bajo consumo base.",
            "brightness_mode": "BOOST",
            "pixels": gaming,
        },
        "compare_191_vs_255": {
            "id": "compare_191_vs_255",
            "title": "COMPARATIVA A/B (191 VS 255)",
            "description": "F1..F4 fijadas al tope HSV 191 vs F5..F8 en Boost directo 255 PWM.",
            "brightness_mode": "BOOST",
            "pixels": ab_boost,
        },
        "transparent_clear": {
            "id": "transparent_clear",
            "title": "TRANSPARENTE (ANIMACION QMK)",
            "description": "Deja las 119 celdas en RGBA(0,0,0,0) para ceder paso a RGB Matrix.",
            "brightness_mode": "ESTANDAR",
            "pixels": blank,
        },
    }


def apply_brightness_and_budget(
    pixels: Sequence[RgbaPixel],
    *,
    brightness_mode: str = "ESTANDAR",
    max_power_budget_pct: int = 75,
    master_gain: float = 1.0,
) -> tuple[list[RgbaPixel], PowerBudgetReport]:
    """Aplica tope PWM, ganancia maestra y presupuesto USB a un frame de 119 LEDs."""
    mode = str(brightness_mode).strip().upper()
    if mode not in {"ESTANDAR", "BOOST"}:
        raise ValueError(f"brightness_mode invalido: {brightness_mode}")
    budget = int(max_power_budget_pct)
    if not 10 <= budget <= 100:
        raise ValueError(f"max_power_budget_pct fuera de rango [10..100]: {budget}")
    gain = float(master_gain)
    if not 0.0 <= gain <= 1.0:
        raise ValueError(f"master_gain fuera de rango [0.0..1.0]: {gain}")

    gained: list[RgbaPixel] = []
    channel_cap = 255 if mode == "BOOST" else RGB_MATRIX_MAX_VAL
    for px in pixels:
        if px.a == 0:
            gained.append(px)
            continue
        r = min(channel_cap, int(round(px.r * gain)))
        g = min(channel_cap, int(round(px.g * gain)))
        b = min(channel_cap, int(round(px.b * gain)))
        gained.append(RgbaPixel(r=r, g=g, b=b, a=px.a))

    raw_ratio = compute_frame_power_ratio(gained)
    scaled, scale_factor = scale_pixels_for_budget(gained, budget)
    final_ratio = compute_frame_power_ratio(scaled)

    active_count = sum(1 for px in scaled if px.a > 0 and (px.r > 0 or px.g > 0 or px.b > 0))
    boosted_count = sum(
        1
        for px in scaled
        if px.a > 0 and max(px.r, px.g, px.b) > RGB_MATRIX_MAX_VAL
    )
    max_pwm = max((max(px.r, px.g, px.b) for px in scaled if px.a > 0), default=0)
    estimated_ma = 80.0 + (final_ratio * 760.0)

    report = PowerBudgetReport(
        brightness_mode=mode,
        max_power_budget_pct=budget,
        master_gain=gain,
        raw_power_pct=raw_ratio * 100.0,
        final_power_pct=final_ratio * 100.0,
        scale_factor=scale_factor,
        budget_clamped=scale_factor < 0.9999,
        max_channel_pwm=max_pwm,
        active_led_count=active_count,
        boosted_led_count=boosted_count,
        estimated_ma=estimated_ma,
    )
    return scaled, report


@dataclass
class FrameCompositor:
    """Compositor determinista de capas RGBA + pipeline de brillo y energia USB."""

    brightness_mode: str = "ESTANDAR"
    max_power_budget_pct: int = 75
    master_gain: float = 1.0
    layers: dict[str, CompositorLayer] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.set_brightness_controls(
            brightness_mode=self.brightness_mode,
            max_power_budget_pct=self.max_power_budget_pct,
            master_gain=self.master_gain,
        )
        if "base" not in self.layers:
            self.layers["base"] = CompositorLayer(
                name="base",
                priority=DEFAULT_LAYER_PRIORITIES["base"],
                enabled=True,
                pixels=[RgbaPixel.transparent() for _ in range(LED_COUNT)],
            )

    def set_brightness_controls(
        self,
        *,
        brightness_mode: str | None = None,
        max_power_budget_pct: int | None = None,
        master_gain: float | None = None,
    ) -> None:
        if brightness_mode is not None:
            mode = brightness_mode.strip().upper()
            if mode not in {"ESTANDAR", "BOOST"}:
                raise ValueError(f"brightness_mode invalido: {brightness_mode}")
            self.brightness_mode = mode
        if max_power_budget_pct is not None:
            budget = int(max_power_budget_pct)
            if not 10 <= budget <= 100:
                raise ValueError(f"max_power_budget_pct fuera de rango [10..100]: {budget}")
            self.max_power_budget_pct = budget
        if master_gain is not None:
            gain = float(master_gain)
            if not 0.0 <= gain <= 1.0:
                raise ValueError(f"master_gain fuera de rango [0.0..1.0]: {gain}")
            self.master_gain = gain

    def set_layer_pixels(
        self,
        name: str,
        pixels: Sequence[RgbaPixel],
        *,
        priority: int | None = None,
        enabled: bool = True,
    ) -> None:
        prio = (
            priority
            if priority is not None
            else self.layers[name].priority
            if name in self.layers
            else DEFAULT_LAYER_PRIORITIES.get(name, 150)
        )
        self.layers[name] = CompositorLayer(
            name=name,
            priority=prio,
            enabled=enabled,
            pixels=list(pixels),
        )

    def get_layer_pixels(self, name: str) -> list[RgbaPixel]:
        if name not in self.layers:
            return [RgbaPixel.transparent() for _ in range(LED_COUNT)]
        return list(self.layers[name].pixels)

    def set_layer_enabled(self, name: str, enabled: bool) -> None:
        if name in self.layers:
            cur = self.layers[name]
            self.layers[name] = CompositorLayer(
                name=cur.name,
                priority=cur.priority,
                enabled=enabled,
                pixels=list(cur.pixels),
            )

    def remove_layer(self, name: str) -> bool:
        """Elimina una capa logica personalizada (protege 'base')."""
        if name == "base" or name not in self.layers:
            return False
        del self.layers[name]
        return True

    def compose_with_extras(
        self,
        extra_layers: Sequence[tuple[tuple[int, int], Sequence[RgbaPixel], str]] = (),
    ) -> tuple[list[RgbaPixel], PowerBudgetReport]:
        """Fusiona capas estaticas habilitadas y overlays temporales sin mutar `self.layers`."""
        render_queue: list[tuple[tuple[int, int], str, Sequence[RgbaPixel]]] = [
            ((layer.priority, 0), "alpha", layer.pixels)
            for layer in self.layers.values()
            if layer.enabled
        ]

        if extra_layers is None:
            raw_extras: Iterable[Any] = ()
        elif isinstance(extra_layers, (str, bytes, Mapping)) or not isinstance(extra_layers, Iterable):
            raise ValueError(
                "extra_layers debe ser una secuencia de (prio_pair, pixels, blend_mode)."
            )
        else:
            raw_extras = extra_layers

        for idx, entry in enumerate(raw_extras):
            if (
                isinstance(entry, (str, bytes, Mapping))
                or not isinstance(entry, Sequence)
                or len(entry) != 3
            ):
                raise ValueError(
                    f"Capa extra #{idx} invalida: se esperaba (prio_pair, pixels, blend_mode)."
                )
            prio_pair, pixels, blend_mode = entry
            if (
                isinstance(prio_pair, (str, bytes, Mapping))
                or not isinstance(prio_pair, Sequence)
                or len(prio_pair) != 2
            ):
                raise ValueError(f"prio_pair invalido en capa extra #{idx}: {prio_pair!r}")
            prio_key = (
                _coerce_int_no_bool(prio_pair[0], "prio_group"),
                _coerce_int_no_bool(prio_pair[1], "prio_sub"),
            )
            if isinstance(pixels, (str, bytes, Mapping)) or not isinstance(pixels, Sequence):
                raise ValueError(f"pixels invalido en capa extra #{idx}")
            if len(pixels) != LED_COUNT:
                raise ValueError(
                    f"Capa extra #{idx} debe contener exactamente {LED_COUNT} pixeles, no {len(pixels)}"
                )
            if not isinstance(blend_mode, str):
                raise ValueError(f"blend_mode invalido en capa extra #{idx}: {blend_mode!r}")
            mode = blend_mode.strip().lower()
            if mode not in VALID_ANIMATION_BLEND_MODES:
                raise ValueError(f"blend_mode invalido en capa extra #{idx}: {blend_mode!r}")
            render_queue.append((prio_key, mode, pixels))

        render_queue.sort(key=lambda item: item[0])

        merged = [RgbaPixel.transparent() for _ in range(LED_COUNT)]
        for _, mode, layer_pixels in render_queue:
            blender = blend_additive if mode == "additive" else blend_rgba
            for led_idx, px in enumerate(layer_pixels):
                if px.a == 0:
                    continue
                merged[led_idx] = blender(merged[led_idx], px)

        return apply_brightness_and_budget(
            merged,
            brightness_mode=self.brightness_mode,
            max_power_budget_pct=self.max_power_budget_pct,
            master_gain=self.master_gain,
        )

    def compose(self) -> tuple[list[RgbaPixel], PowerBudgetReport]:
        """Fusiona capas activas, aplica ganancia/modo de brillo y guardia USB."""
        return self.compose_with_extras(())

    def describe_layers(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for layer in sorted(self.layers.values(), key=lambda l: l.priority):
            lit = sum(1 for px in layer.pixels if px.a > 0)
            out.append(
                {
                    "name": layer.name,
                    "priority": layer.priority,
                    "enabled": layer.enabled,
                    "custom": layer.name not in DEFAULT_LAYER_PRIORITIES,
                    "non_transparent_leds": lit,
                }
            )
        return out


def list_lighting_presets(profiles_dir: Path | None = None) -> dict[str, Any]:
    """Enumera presets incorporados y guardados en disco (`profiles/lighting_*.json`)."""
    root = (profiles_dir or PROFILES_DIR).resolve()
    saved: list[dict[str, Any]] = []
    if root.is_dir():
        for path in sorted(root.glob(f"{LIGHTING_FILE_PREFIX}*.json")):
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
                saved.append(
                    {
                        "id": path.stem,
                        "file": path.name,
                        "title": str(raw.get("title", path.stem)),
                        "brightness_mode": str(raw.get("brightness_mode", "ESTANDAR")).upper(),
                    }
                )
            except (OSError, json.JSONDecodeError):
                continue

    builtin = [
        {
            "id": p["id"],
            "title": p["title"],
            "description": p["description"],
            "brightness_mode": p["brightness_mode"],
        }
        for p in built_in_lighting_presets().values()
    ]
    return {"builtin": builtin, "saved": saved}


def save_lighting_preset(
    name: str,
    pixels: Sequence[RgbaPixel],
    *,
    brightness_mode: str = "ESTANDAR",
    max_power_budget_pct: int = 75,
    master_gain: float = 1.0,
    profiles_dir: Path | None = None,
) -> Path:
    """Guarda un preset visual JSON de 119 LEDs en `profiles/lighting_<slug>.json`."""
    if len(pixels) != LED_COUNT:
        raise ValueError(f"El preset debe tener {LED_COUNT} LEDs.")
    slug = sanitize_preset_slug(name)
    root = (profiles_dir or PROFILES_DIR).resolve()
    root.mkdir(parents=True, exist_ok=True)
    target = (root / f"{LIGHTING_FILE_PREFIX}{slug}.json").resolve()
    if not target.is_relative_to(root):
        raise ValueError("Ruta de preset fuera de profiles/.")

    payload = {
        "schema": "ctrl_studio_lighting_v1",
        "title": name.strip() or slug,
        "brightness_mode": brightness_mode.upper(),
        "max_power_budget_pct": int(max_power_budget_pct),
        "master_gain": float(master_gain),
        "pixels": [[px.r, px.g, px.b, px.a] for px in pixels],
    }
    target.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return target


def load_lighting_preset(
    preset_id: str,
    profiles_dir: Path | None = None,
) -> dict[str, Any]:
    """Carga un preset incorporado o guardado desde `profiles/lighting_*.json`."""
    builtins = built_in_lighting_presets()
    if preset_id in builtins:
        item = builtins[preset_id]
        return {
            "id": item["id"],
            "title": item["title"],
            "brightness_mode": item["brightness_mode"],
            "pixels": [RgbaPixel(*px) for px in item["pixels"]],
            "max_power_budget_pct": None,
            "master_gain": None,
        }

    root = (profiles_dir or PROFILES_DIR).resolve()
    stem = preset_id if preset_id.startswith(LIGHTING_FILE_PREFIX) else f"{LIGHTING_FILE_PREFIX}{sanitize_preset_slug(preset_id)}"
    target = (root / f"{stem}.json").resolve()
    if not target.is_relative_to(root) or not target.is_file():
        raise ValueError(f"Preset no encontrado: {preset_id}")

    raw = json.loads(target.read_text(encoding="utf-8"))
    raw_pixels = raw.get("pixels", [])
    if len(raw_pixels) != LED_COUNT:
        raise ValueError(f"Preset corrupto ({len(raw_pixels)} LEDs en lugar de {LED_COUNT}).")

    pixels = [RgbaPixel(int(p[0]), int(p[1]), int(p[2]), int(p[3])) for p in raw_pixels]
    return {
        "id": target.stem,
        "title": str(raw.get("title", target.stem)),
        "brightness_mode": str(raw.get("brightness_mode", "ESTANDAR")).upper(),
        "max_power_budget_pct": raw.get("max_power_budget_pct"),
        "master_gain": raw.get("master_gain"),
        "pixels": pixels,
    }

