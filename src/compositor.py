"""Compositor multicapa RGBA, control de brillo lineal 255 PWM y guardia de presupuesto USB."""

from __future__ import annotations

from dataclasses import dataclass, field
import json
from pathlib import Path
import re
from typing import Any, Sequence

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

    def compose(self) -> tuple[list[RgbaPixel], PowerBudgetReport]:
        """Fusiona capas activas, aplica ganancia/modo de brillo y guardia USB."""
        merged = [RgbaPixel.transparent() for _ in range(LED_COUNT)]
        ordered = sorted(self.layers.values(), key=lambda layer: layer.priority)
        for layer in ordered:
            if not layer.enabled:
                continue
            for idx, px in enumerate(layer.pixels):
                merged[idx] = blend_rgba(merged[idx], px)

        return apply_brightness_and_budget(
            merged,
            brightness_mode=self.brightness_mode,
            max_power_budget_pct=self.max_power_budget_pct,
            master_gain=self.master_gain,
        )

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

