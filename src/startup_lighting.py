"""Política de iluminación de arranque, estados y transacción RAM-only."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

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
