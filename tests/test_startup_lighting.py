"""Pruebas unitarias e integracion para Arranque Seguro de Iluminacion y Favicon."""

from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
if str(PROJECT_ROOT / "tests") not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT / "tests"))

from src.bridge_server import (  # noqa: E402
    SYSTEM_SETTINGS_FILENAME,
    load_system_settings_store,
    save_system_settings_store,
)
from src.startup_lighting import DEFAULT_STARTUP_PRESET, StartupLightingPolicy  # noqa: E402


class TestStartupLightingPolicyAndPersistence(unittest.TestCase):
    def test_policy_defaults_validation_and_unknown_keys(self) -> None:
        default = StartupLightingPolicy.from_dict({})
        self.assertTrue(default.enabled)
        self.assertEqual(default.preset, DEFAULT_STARTUP_PRESET)
        self.assertFalse(default.neutralize_rgb_matrix)

        parsed = StartupLightingPolicy.from_dict(
            {
                "enabled": False,
                "preset": "lighting_personalizado",
                "neutralize_rgb_matrix": True,
                "clave_futura": 7,
            }
        )
        self.assertFalse(parsed.enabled)
        self.assertEqual(parsed.preset, "lighting_personalizado")
        self.assertTrue(parsed.neutralize_rgb_matrix)
        self.assertEqual(
            parsed.to_dict(),
            {
                "enabled": False,
                "preset": "lighting_personalizado",
                "neutralize_rgb_matrix": True,
            },
        )

        with self.assertRaises(ValueError):
            StartupLightingPolicy.from_dict("no-es-dict")
        with self.assertRaises(ValueError):
            StartupLightingPolicy.from_dict({"enabled": "true"})
        with self.assertRaises(ValueError):
            StartupLightingPolicy.from_dict({"preset": 123})
        with self.assertRaises(ValueError):
            StartupLightingPolicy.from_dict({"preset": "   "})
        with self.assertRaises(ValueError):
            StartupLightingPolicy.from_dict({"neutralize_rgb_matrix": 1})

    def test_system_settings_roundtrip_preserves_unknown_keys_and_handles_corrupt_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / SYSTEM_SETTINGS_FILENAME
            target.write_text(
                json.dumps(
                    {
                        "schema": "ctrl_studio_system_v1",
                        "tray_enabled": False,
                        "startup_lighting": {
                            "enabled": False,
                            "preset": "lighting_nec_2_capas",
                            "neutralize_rgb_matrix": True,
                            "subclave_desconocida": "valor",
                        },
                        "otra_clave": {"sin_tocar": True},
                    }
                ),
                encoding="utf-8",
            )

            settings = load_system_settings_store(root)
            self.assertFalse(settings["tray_enabled"])
            self.assertEqual(settings["otra_clave"], {"sin_tocar": True})
            self.assertEqual(settings["startup_lighting"]["subclave_desconocida"], "valor")
            self.assertEqual(
                StartupLightingPolicy.from_dict(settings["startup_lighting"]).to_dict(),
                {
                    "enabled": False,
                    "preset": "lighting_nec_2_capas",
                    "neutralize_rgb_matrix": True,
                },
            )

            save_system_settings_store(settings, root)
            self.assertEqual(json.loads(target.read_text(encoding="utf-8")), settings)
            self.assertEqual(list(root.glob("*.tmp")), [])
            self.assertEqual(list(root.glob(".system_settings.*.tmp")), [])

            # Fallback seguro si startup_lighting tiene tipo invalido o JSON corrupto
            target.write_text(
                json.dumps({"tray_enabled": True, "startup_lighting": {"enabled": "bad"}}),
                encoding="utf-8",
            )
            fallback_invalid = load_system_settings_store(root)
            self.assertEqual(
                StartupLightingPolicy.from_dict(fallback_invalid["startup_lighting"]).to_dict(),
                StartupLightingPolicy().to_dict(),
            )

            target.write_text("{json_corrupto", encoding="utf-8")
            fallback_corrupt = load_system_settings_store(root)
            self.assertTrue(fallback_corrupt["tray_enabled"])
            self.assertEqual(
                fallback_corrupt["startup_lighting"],
                StartupLightingPolicy().to_dict(),
            )


if __name__ == "__main__":
    unittest.main()
