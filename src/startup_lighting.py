"""Política de iluminación de arranque, estados y transacción RAM-only."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any, Sequence

from src.xap_hid import (
    OVERLAY_LAYER_COUNT,
    OverlaySnapshot,
    RgbMatrixConfig,
    RgbaPixel,
    XapHidError,
)

DEFAULT_STARTUP_PRESET = "lighting_nec_2_capas"


class StartupLightingVerificationError(RuntimeError):
    """La lectura HID no coincide con el estado RAM comprometido."""


@dataclass(frozen=True)
class StartupLightingPolicy:
    """Política declarativa de iluminación inicial aplicada únicamente en RAM."""

    enabled: bool = True
    preset: str = DEFAULT_STARTUP_PRESET
    neutralize_rgb_matrix: bool = False

    @classmethod
    def from_dict(cls, raw: object) -> "StartupLightingPolicy":
        if not isinstance(raw, dict):
            raise ValueError("startup_lighting debe ser un objeto.")
        enabled = raw.get("enabled", True)
        preset = raw.get("preset", DEFAULT_STARTUP_PRESET)
        neutralize = raw.get("neutralize_rgb_matrix", False)
        if not isinstance(enabled, bool) or not isinstance(neutralize, bool):
            raise ValueError(
                "startup_lighting.enabled y neutralize_rgb_matrix deben ser booleanos."
            )
        if not isinstance(preset, str) or not preset.strip():
            raise ValueError("startup_lighting.preset debe ser una cadena no vacía.")
        return cls(
            enabled=enabled,
            preset=preset.strip(),
            neutralize_rgb_matrix=neutralize,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "enabled": self.enabled,
            "preset": self.preset,
            "neutralize_rgb_matrix": self.neutralize_rgb_matrix,
        }

    def merged(self, partial: dict[str, Any]) -> "StartupLightingPolicy":
        if not isinstance(partial, dict):
            raise ValueError("startup_lighting debe ser un objeto.")
        merged = self.to_dict()
        for key in ("enabled", "preset", "neutralize_rgb_matrix"):
            if key in partial:
                merged[key] = partial[key]
        return StartupLightingPolicy.from_dict(merged)


@dataclass(frozen=True)
class StartupLightingState:
    """Estado runtime observable de la política de iluminación de arranque."""

    status: str
    policy: StartupLightingPolicy
    preset_id: str = ""
    preset_title: str = ""
    applied: bool = False
    connected: bool = False
    animation_writes_blocked: bool = False
    reason: str = ""
    last_error: str = ""
    attempts: int = 0


@dataclass(frozen=True)
class CompositorLayerSnapshot:
    """Copia inmutable de una capa lógica del FrameCompositor."""

    name: str
    priority: int
    enabled: bool
    pixels: tuple[RgbaPixel, ...]


@dataclass(frozen=True)
class StartupLightingSnapshot:
    """Instantánea completa de estado HID + BridgeState para rollback transaccional."""

    overlay: OverlaySnapshot
    rgb_matrix: RgbMatrixConfig | None
    matrix_readable: bool
    pre_edit_snapshot: OverlaySnapshot | None
    active_layer: int
    brightness_mode: str
    max_power_budget_pct: int
    master_gain: float
    overlay_cache: dict[int, tuple[RgbaPixel, ...]]
    overlay_layer_enables: dict[int, bool]
    overlay_synced_layers: frozenset[int]
    session_ram_layers: frozenset[int]
    static_overlay_cache: dict[int, tuple[RgbaPixel, ...]]
    static_layer_enables: dict[int, bool]
    static_synced_layers: frozenset[int]
    hw_anim_active_layers: frozenset[int]
    anim_needs_flush: bool
    anim_dirty_gen: int
    compositor_layers: dict[str, CompositorLayerSnapshot]
    policy: StartupLightingPolicy


def neutralize_matrix_config(cfg: RgbMatrixConfig) -> RgbMatrixConfig:
    """Desactiva `enable` preservando los otros seis campos de la matriz RGB."""
    return replace(cfg, enable=False)


def _clone_overlay_snapshot(snap: OverlaySnapshot | None) -> OverlaySnapshot | None:
    if snap is None:
        return None
    return OverlaySnapshot(
        overlay_enabled=bool(snap.overlay_enabled),
        layer_enables=dict(snap.layer_enables),
        pixels_by_layer={k: list(v) for k, v in snap.pixels_by_layer.items()},
    )


def capture_startup_lighting_snapshot(state: Any, client: Any) -> StartupLightingSnapshot:
    """Captura todo el estado mutable antes de ejecutar la transacción RAM."""
    overlay = client.snapshot_overlay(tuple(range(OVERLAY_LAYER_COUNT)))
    try:
        matrix = client.get_rgb_matrix_config()
        readable = True
    except XapHidError:
        matrix = None
        readable = False

    with state._anim_lock:
        anim_needs_flush = bool(state._anim_needs_flush)
        anim_dirty_gen = int(state._anim_dirty_gen)

    startup_state = getattr(state, "_startup_state", None)
    policy = (
        replace(startup_state.policy)
        if startup_state is not None
        else StartupLightingPolicy()
    )

    return StartupLightingSnapshot(
        overlay=overlay,
        rgb_matrix=matrix,
        matrix_readable=readable,
        pre_edit_snapshot=_clone_overlay_snapshot(getattr(state, "_pre_edit_snapshot", None)),
        active_layer=int(state._active_layer),
        brightness_mode=str(state._brightness_mode),
        max_power_budget_pct=int(state._max_power_budget_pct),
        master_gain=float(state.compositor.master_gain),
        overlay_cache={k: tuple(v) for k, v in state._overlay_cache.items()},
        overlay_layer_enables=dict(state._overlay_layer_enables),
        overlay_synced_layers=frozenset(state._overlay_synced_layers),
        session_ram_layers=frozenset(state._session_ram_layers),
        static_overlay_cache={k: tuple(v) for k, v in state._static_overlay_cache.items()},
        static_layer_enables=dict(state._static_layer_enables),
        static_synced_layers=frozenset(state._static_synced_layers),
        hw_anim_active_layers=frozenset(state._hw_anim_active_layers),
        anim_needs_flush=anim_needs_flush,
        anim_dirty_gen=anim_dirty_gen,
        compositor_layers={
            name: CompositorLayerSnapshot(
                name=name,
                priority=int(layer.priority),
                enabled=bool(layer.enabled),
                pixels=tuple(layer.pixels),
            )
            for name, layer in state.compositor.layers.items()
        },
        policy=policy,
    )


def restore_startup_lighting_snapshot(
    state: Any,
    client: Any,
    snapshot: StartupLightingSnapshot,
) -> None:
    """Restaura en RAM hardware y BridgeState a partir de la instantánea capturada."""
    if snapshot.rgb_matrix is not None:
        client.set_rgb_matrix_config(snapshot.rgb_matrix, persist=False)
    client.restore_overlay(snapshot.overlay)

    state._pre_edit_snapshot = _clone_overlay_snapshot(snapshot.pre_edit_snapshot)
    state._overlay_cache = {k: list(v) for k, v in snapshot.overlay_cache.items()}
    state._overlay_layer_enables = dict(snapshot.overlay_layer_enables)
    state._overlay_synced_layers = set(snapshot.overlay_synced_layers)
    state._session_ram_layers = set(snapshot.session_ram_layers)
    state._static_overlay_cache = {k: list(v) for k, v in snapshot.static_overlay_cache.items()}
    state._static_layer_enables = dict(snapshot.static_layer_enables)
    state._static_synced_layers = set(snapshot.static_synced_layers)
    state._hw_anim_active_layers = set(snapshot.hw_anim_active_layers)
    state._active_layer = snapshot.active_layer
    state._brightness_mode = snapshot.brightness_mode
    state._max_power_budget_pct = snapshot.max_power_budget_pct
    state.compositor.set_brightness_controls(
        brightness_mode=snapshot.brightness_mode,
        max_power_budget_pct=snapshot.max_power_budget_pct,
        master_gain=snapshot.master_gain,
    )
    for extra_name in list(state.compositor.layers.keys()):
        if extra_name not in snapshot.compositor_layers:
            del state.compositor.layers[extra_name]
    for name, layer in snapshot.compositor_layers.items():
        state.compositor.set_layer_pixels(
            name,
            list(layer.pixels),
            priority=layer.priority,
            enabled=layer.enabled,
        )
    with state._anim_lock:
        state._anim_needs_flush = snapshot.anim_needs_flush
        state._anim_dirty_gen = snapshot.anim_dirty_gen


def verify_startup_lighting(
    client: Any,
    layer: int,
    effective_pixels: Sequence[RgbaPixel],
    *,
    matrix_target: RgbMatrixConfig | None = None,
) -> None:
    """Verifica mediante lectura HID que los LEDs, flags y matriz coinciden."""
    read_pixels = client.get_all_rgb_overlay_leds(layer)
    if list(read_pixels) != list(effective_pixels):
        raise StartupLightingVerificationError(
            f"Lectura HID de L{layer} no coincide con el frame efectivo aplicado."
        )
    if not client.get_rgb_overlay_enabled():
        raise StartupLightingVerificationError(
            "RGBOverlay global no habilitado tras la transacción."
        )
    if not client.get_rgb_overlay_layer_enable(layer):
        raise StartupLightingVerificationError(
            f"Capa L{layer} no habilitada tras la transacción."
        )
    if matrix_target is not None and client.get_rgb_matrix_config() != matrix_target:
        raise StartupLightingVerificationError(
            "La matriz RGB leída no coincide con el objetivo."
        )
