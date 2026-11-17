# Arranque Seguro de Iluminación y Favicon Compartido — Plan de Implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Eliminar el blanco de iluminación del arranque de Windows aplicando una política RAM-only, transaccional y configurable desde la Web, y servir un favicon determinista generado en memoria desde la misma fuente que el icono de bandeja.

**Architecture:** `src/startup_lighting.py` concentra la política, los estados, el snapshot transaccional y la verificación; `BridgeState` reutiliza `load_lighting_preset()`/`apply_overlay()` mediante un helper compartido, bloquea las escrituras HID del motor hasta resolver la política y ejecuta la transacción en el primer HID. `src/icon.py` es la fuente pura del raster RGBA, del DIB de bandeja y del ICO; `BridgeRequestHandler` sirve el ICO desde memoria. La Web reutiliza `/api/system`, `/api/presets` y el evento `system_updated` existente.

**Tech Stack:** Python 3.12 stdlib (`unittest`, `tempfile`, `os.replace`, `ctypes`, `http.server`), QMK XAP `0.3.0` / firmware `1.1.0` (`RGBOverlay`, `RGBMatrix`), HTML5 + CSS3 + Vanilla ES6 (`web/core.js`, `EventSource`, `AbortController`). Cero dependencias externas.

**Spec:** [docs/superpowers/specs/2026-11-16-startup-lighting-favicon-design.md](../specs/2026-11-16-startup-lighting-favicon-design.md)

## Global Constraints

- Cero escrituras EEPROM en la ruta normal: `eeprom_saves` debe permanecer en `0`; `SaveRGBOverlay` solo se invoca desde `POST /api/overlay/commit` con `confirm=true`.
- La política vive en `profiles/system_settings.local.json → startup_lighting` con exactamente `enabled`, `preset`, `neutralize_rgb_matrix`; defaults `True`, `lighting_nec_2_capas`, `False`.
- La lista de presets es abierta: no se permite un `set` cerrado de IDs; se reutilizan `list_lighting_presets()`, `load_lighting_preset()`, `BridgeState.list_presets()`, `GET /api/presets`, `POST /api/presets/load` y `BridgeState.load_preset()`.
- El preset de arranque se aplica solo en la transición `None → True` del primer HID; una reconexión `False → True` solo reproyecta el estado RAM de sesión y nunca recarga el preset.
- La matriz RGB solo se modifica cuando `neutralize_rgb_matrix=true`; se preservan sus seis campos restantes y se fuerza `enable=False`; nunca se usa `persist=True`.
- `volume_f1_f12_osd` conserva `display_mode="always"` y su proyección simultánea sobre `base` y `hardware_layer:1`; este plan no edita `profiles/animations.local.json`.
- Estado `pending` o `error` bloquea las escrituras HID del motor de animaciones; `ready` y `degraded` las desbloquean. Orden de locks obligatorio: `self._lock` antes que `self._anim_lock`, nunca al revés.
- Un `POST /api/system` publica como máximo un `system_updated` y un `status`; la transacción usa `emit_events=False` y el handler publica una sola vez al final.
- Errores HTTP: `ValueError` → `400`, dispositivo ausente/desconectado → `503`, `StartupLightingVerificationError` → `409`, excepción inesperada → `500` sin filtrar trazas en el cuerpo.
- El favicon se sirve desde bytes en memoria con `Content-Type: image/x-icon`; está prohibido generar o commitear archivos `.ico`.
- UI estricta en las seis vistas: cero `<style>`, cero `style=`, cero `<script>` inline, cero emojis, un solo `EventSource`.
- Nunca usar `git add .`: todos los commits enumeran archivos explícitos y excluyen `profiles/*.local.json` y cualquier perfil local del usuario.

---

### Task 1: Política, persistencia segura y error de verificación

**Files:**
- Create: `src/startup_lighting.py`
- Create: `tests/test_startup_lighting.py`
- Modify: `src/bridge_server.py:114-144`

**Interfaces:**
- Consumes: `pathlib.Path`, `json`, `os`, `tempfile`, `dataclasses.replace`.
- Produces:
  - `DEFAULT_STARTUP_PRESET = "lighting_nec_2_capas"`.
  - `StartupLightingPolicy(enabled: bool = True, preset: str = DEFAULT_STARTUP_PRESET, neutralize_rgb_matrix: bool = False)` con `from_dict(raw: object) -> StartupLightingPolicy` y `to_dict() -> dict[str, Any]`.
  - `StartupLightingVerificationError(RuntimeError)`.
  - `load_system_settings_store(profiles_dir: Path | None = None) -> dict[str, Any]` conserva todas las claves raíz y normaliza `startup_lighting`.
  - `save_system_settings_store(settings: dict[str, Any], profiles_dir: Path | None = None) -> Path` usa reemplazo atómico.

- [ ] **Step 1: Escribir la prueba RED de política y persistencia**

```python
import json
import tempfile
import unittest
from pathlib import Path

from src.bridge_server import (
    SYSTEM_SETTINGS_FILENAME,
    load_system_settings_store,
    save_system_settings_store,
)
from src.startup_lighting import DEFAULT_STARTUP_PRESET, StartupLightingPolicy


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
            StartupLightingPolicy.from_dict({"enabled": "true"})
        with self.assertRaises(ValueError):
            StartupLightingPolicy.from_dict({"preset": 123})
        with self.assertRaises(ValueError):
            StartupLightingPolicy.from_dict({"neutralize_rgb_matrix": 1})

    def test_system_settings_roundtrip_preserves_unknown_keys(self) -> None:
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
                        },
                        "otra_clave": {"sin_tocar": True},
                    }
                ),
                encoding="utf-8",
            )

            settings = load_system_settings_store(root)
            self.assertFalse(settings["tray_enabled"])
            self.assertEqual(settings["otra_clave"], {"sin_tocar": True})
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
```

- [ ] **Step 2: Ejecutar la prueba y confirmar el fallo**

Run: `python -m unittest tests.test_startup_lighting.TestStartupLightingPolicyAndPersistence -v`

Expected: FAIL con `ModuleNotFoundError: No module named 'src.startup_lighting'`.

- [ ] **Step 3: Crear `src/startup_lighting.py` con la política y el error**

```python
"""Política de iluminación de arranque, estados y transacción RAM-only."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

DEFAULT_STARTUP_PRESET = "lighting_nec_2_capas"


class StartupLightingVerificationError(RuntimeError):
    """La lectura HID no coincide con el estado RAM comprometido."""


@dataclass(frozen=True)
class StartupLightingPolicy:
    enabled: bool = True
    preset: str = DEFAULT_STARTUP_PRESET
    neutralize_rgb_matrix: bool = False

    @classmethod
    def from_dict(cls, raw: object) -> "StartupLightingPolicy":
        data = raw if isinstance(raw, dict) else {}
        enabled = data.get("enabled", True)
        preset = data.get("preset", DEFAULT_STARTUP_PRESET)
        neutralize = data.get("neutralize_rgb_matrix", False)
        if not isinstance(enabled, bool) or not isinstance(neutralize, bool):
            raise ValueError("startup_lighting.enabled y neutralize_rgb_matrix deben ser booleanos.")
        if not isinstance(preset, str) or not preset.strip():
            raise ValueError("startup_lighting.preset debe ser una cadena no vacía.")
        return cls(enabled=enabled, preset=preset.strip(), neutralize_rgb_matrix=neutralize)

    def to_dict(self) -> dict[str, Any]:
        return {
            "enabled": self.enabled,
            "preset": self.preset,
            "neutralize_rgb_matrix": self.neutralize_rgb_matrix,
        }

    def merged(self, partial: dict[str, Any]) -> "StartupLightingPolicy":
        merged = self.to_dict()
        for key in ("enabled", "preset", "neutralize_rgb_matrix"):
            if key in partial:
                merged[key] = partial[key]
        return StartupLightingPolicy.from_dict(merged)
```

Añadir al final del módulo, cuando Task 3 defina los tipos, los imports y símbolos que allí se crean. En esta tarea el módulo queda limitado a la política y al error.

- [ ] **Step 4: Reemplazar la carga y guardado de `system_settings.local.json`**

```python
def load_system_settings_store(profiles_dir: Path | None = None) -> dict[str, Any]:
    """Carga preferencias locales conservando claves desconocidas."""
    root = (profiles_dir or PROFILES_DIR).resolve()
    target = (root / SYSTEM_SETTINGS_FILENAME).resolve()
    settings: dict[str, Any] = {
        "schema": "ctrl_studio_system_v1",
        "tray_enabled": True,
        "startup_lighting": StartupLightingPolicy().to_dict(),
    }
    if target.is_file():
        try:
            raw = json.loads(target.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return settings
        if isinstance(raw, dict):
            settings.update(raw)
            settings["tray_enabled"] = bool(raw.get("tray_enabled", True))
            settings["startup_lighting"] = StartupLightingPolicy.from_dict(
                raw.get("startup_lighting", {})
            ).to_dict()
    return settings


def save_system_settings_store(
    settings: dict[str, Any],
    profiles_dir: Path | None = None,
) -> Path:
    """Escribe preferencias locales con reemplazo atómico."""
    root = (profiles_dir or PROFILES_DIR).resolve()
    root.mkdir(parents=True, exist_ok=True)
    target = (root / SYSTEM_SETTINGS_FILENAME).resolve()
    payload = dict(settings)
    payload.setdefault("schema", "ctrl_studio_system_v1")
    payload["tray_enabled"] = bool(settings.get("tray_enabled", True))
    payload["startup_lighting"] = StartupLightingPolicy.from_dict(
        settings.get("startup_lighting", {})
    ).to_dict()

    fd, tmp_name = tempfile.mkstemp(prefix=".system_settings.", suffix=".tmp", dir=str(root))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=2, ensure_ascii=False)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, target)
    finally:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
    return target
```

Añadir `from tempfile import mkstemp` o usar `tempfile.mkstemp` con `import tempfile` en la cabecera de `src/bridge_server.py`. No tocar ningún otro archivo de `profiles/`.

- [ ] **Step 5: Ejecutar la prueba y verificar GREEN**

Run: `python -m unittest tests.test_startup_lighting.TestStartupLightingPolicyAndPersistence -v`

Expected: PASS (`Ran 2 tests ... OK`).

- [ ] **Step 6: Commit de la Task 1**

```bash
git add src/startup_lighting.py src/bridge_server.py tests/test_startup_lighting.py
git commit -m "feat(startup): política RAM-only y persistencia atómica de iluminación de arranque"
```

---

### Task 2: Fuente de icono compartida, ICO en memoria, bandeja y favicon HTTP

**Files:**
- Create: `src/icon.py`
- Modify: `src/tray.py:265-316`
- Modify: `src/bridge_server.py:4203-4222`, `src/bridge_server.py:4303-4401`
- Modify: `web/index.html`, `web/lighting.html`, `web/brightness.html`, `web/profiles.html`, `web/alerts.html`, `web/whatsapp.html`
- Modify: `tests/test_startup_lighting.py`

**Interfaces:**
- Consumes: `struct`, `ctypes`, `src.tray._BITMAPINFO`, `_create_badge_icon`.
- Produces:
  - `ICON_SIZE = 16`.
  - `badge_rgba(*, connected: bool) -> tuple[tuple[int, int, int, int], ...]` (256 tuplas RGBA en orden row-major).
  - `badge_bgra_dwords(*, connected: bool) -> tuple[int, ...]` (256 dwords `0xAARRGGBB`).
  - `favicon_ico_bytes(*, connected: bool) -> bytes` (1150 bytes).
  - `GET /favicon.ico` → `200`, `Content-Type: image/x-icon`, sin archivos en disco.

- [ ] **Step 1: Escribir la prueba RED del raster, ICO, bandeja y HTTP**

```python
import ctypes
import struct
import threading
import urllib.request

from src.icon import badge_bgra_dwords, badge_rgba, favicon_ico_bytes
from src.tray import _create_badge_icon


class TestSharedIconAndFavicon(unittest.TestCase):
    def test_shared_raster_geometry_and_dwords(self) -> None:
        rgba = badge_rgba(connected=True)
        self.assertEqual(len(rgba), 256)
        self.assertEqual(rgba[0], (20, 20, 20, 255))
        self.assertEqual(rgba[1 * 16 + 1], (250, 250, 250, 255))
        self.assertEqual(rgba[10 * 16 + 13], (37, 211, 102, 255))
        self.assertEqual(rgba[5 * 16 + 4], (242, 242, 238, 255))
        self.assertEqual(rgba[0 * 16 + 10], (20, 20, 20, 255))

        offline = badge_rgba(connected=False)
        self.assertEqual(offline[1 * 16 + 1], (140, 140, 140, 255))
        self.assertEqual(offline[10 * 16 + 13], (102, 102, 102, 255))

        dwords = badge_bgra_dwords(connected=True)
        self.assertEqual(len(dwords), 256)
        self.assertEqual(dwords[0], 0xFF141414)
        self.assertEqual(dwords[1 * 16 + 1], 0xFFFAFAFA)
        self.assertEqual(dwords[10 * 16 + 13], 0xFF25D366)

    def test_ico_layout_is_exact(self) -> None:
        body = favicon_ico_bytes(connected=True)
        self.assertEqual(len(body), 1150)
        self.assertEqual(body[:6], struct.pack("<HHH", 0, 1, 1))
        self.assertEqual(
            struct.unpack("<BBBBHHII", body[6:22]),
            (16, 16, 0, 0, 1, 32, 1128, 22),
        )
        self.assertEqual(
            struct.unpack("<IiiHHIIiiII", body[22:62]),
            (40, 16, 32, 1, 32, 0, 1024, 0, 0, 0, 0),
        )
        self.assertEqual(body[-64:], b"\x00" * 64)

    def test_tray_icon_consumes_shared_raster(self) -> None:
        class FakeGdi:
            def __init__(self) -> None:
                self.bits = (ctypes.c_uint32 * 256)()

            def CreateDIBSection(self, hdc, bmi, usage, bits_ptr, section, offset):
                ctypes.cast(bits_ptr, ctypes.POINTER(ctypes.c_void_p))[0] = ctypes.addressof(self.bits)
                return 1

            def CreateBitmap(self, width, height, planes, bit_count, bits):
                return 2

            def DeleteObject(self, handle):
                return 1

        class FakeUser32:
            def GetDC(self, hwnd):
                return 1

            def ReleaseDC(self, hwnd, hdc):
                return 1

            def CreateIconIndirect(self, info):
                return 3

        gdi = FakeGdi()
        self.assertEqual(_create_badge_icon(FakeUser32(), gdi, connected=True), 3)
        self.assertEqual(list(gdi.bits), list(badge_bgra_dwords(connected=True)))

    def test_http_favicon_uses_memory_bytes(self) -> None:
        transport = FakeXapTransport()
        with tempfile.TemporaryDirectory() as tmp:
            state = BridgeState(
                client_factory=lambda: CtrlV2XapClient(transport=transport),
                interface_probe=lambda *_args: None,
                all_interfaces_probe=lambda *_args: [],
                profiles_dir=Path(tmp),
            )
            server = CtrlBridgeServer(state, host="127.0.0.1", port=0, auth_token="", poll_interval_s=0.0)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            port = server.server_port
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/favicon.ico", timeout=2.0) as res:
                    self.assertEqual(res.headers.get("Content-Type"), "image/x-icon")
                    self.assertEqual(res.read(), favicon_ico_bytes(connected=False))
            finally:
                state.close()
                server.shutdown()
                server.server_close()
                thread.join(timeout=2.0)

    def test_six_views_link_favicon_without_inline_styles(self) -> None:
        web_dir = Path(__file__).resolve().parents[1] / "web"
        expected = '<link rel="icon" type="image/x-icon" href="/favicon.ico">'
        for name in (
            "index.html",
            "lighting.html",
            "brightness.html",
            "profiles.html",
            "alerts.html",
            "whatsapp.html",
        ):
            raw = (web_dir / name).read_text(encoding="utf-8")
            self.assertIn(expected, raw)
            self.assertLess(raw.index(expected), raw.index("</head>"))
            self.assertNotIn("<style", raw.lower())
            self.assertNotIn("style=", raw.lower())
        self.assertEqual(list(web_dir.glob("*.ico")), [])
```

- [ ] **Step 2: Ejecutar la prueba y confirmar fallo**

Run: `python -m unittest tests.test_startup_lighting.TestSharedIconAndFavicon -v`

Expected: FAIL con `ModuleNotFoundError: No module named 'src.icon'`.

- [ ] **Step 3: Crear `src/icon.py`**

```python
"""Fuente pura del icono compartido: raster RGBA, DWORD BGRA e ICO en memoria."""

from __future__ import annotations

import struct
from typing import Any

ICON_SIZE = 16

_BG = (20, 20, 20, 255)
_BORDER_ON = (250, 250, 250, 255)
_ACCENT_ON = (37, 211, 102, 255)
_INNER_ON = (242, 242, 238, 255)
_BORDER_OFF = (140, 140, 140, 255)
_ACCENT_OFF = (102, 102, 102, 255)
_INNER_OFF = (140, 140, 140, 255)


def badge_rgba(*, connected: bool) -> tuple[tuple[int, int, int, int], ...]:
    border = _BORDER_ON if connected else _BORDER_OFF
    accent = _ACCENT_ON if connected else _ACCENT_OFF
    inner = _INNER_ON if connected else _INNER_OFF
    pixels: list[tuple[int, int, int, int]] = []
    for y in range(ICON_SIZE):
        for x in range(ICON_SIZE):
            value = _BG
            if x in (1, ICON_SIZE - 2) or y in (1, ICON_SIZE - 2):
                value = border
            elif 4 <= x <= 11 and 5 <= y <= 10:
                if x in (4, 5) or y in (5, 10):
                    value = inner
            if 10 <= x <= 13 and 10 <= y <= 13:
                value = accent
            pixels.append(value)
    return tuple(pixels)


def badge_bgra_dwords(*, connected: bool) -> tuple[int, ...]:
    return tuple(
        (alpha << 24) | (red << 16) | (green << 8) | blue
        for red, green, blue, alpha in badge_rgba(connected=connected)
    )


def _ico(connected: bool) -> bytes:
    xor = bytearray()
    for y in reversed(range(ICON_SIZE)):
        for x in range(ICON_SIZE):
            red, green, blue, alpha = badge_rgba(connected=connected)[y * ICON_SIZE + x]
            xor.extend((blue, green, red, alpha))
    dib = struct.pack(
        "<IiiHHIIiiII",
        40,
        ICON_SIZE,
        ICON_SIZE * 2,
        1,
        32,
        0,
        ICON_SIZE * ICON_SIZE * 4,
        0,
        0,
        0,
        0,
    )
    image = dib + bytes(xor) + (b"\x00" * 64)
    return (
        struct.pack("<HHH", 0, 1, 1)
        + struct.pack(
            "<BBBBHHII",
            ICON_SIZE,
            ICON_SIZE,
            0,
            0,
            1,
            32,
            len(image),
            22,
        )
        + image
    )


_FAVICON_CACHE: dict[bool, bytes] = {}


def favicon_ico_bytes(*, connected: bool) -> bytes:
    cached = _FAVICON_CACHE.get(connected)
    if cached is None:
        cached = _ico(connected)
        _FAVICON_CACHE[connected] = cached
    return cached
```

- [ ] **Step 4: Hacer que la bandeja consuma la fuente compartida**

En `src/tray.py:284-301`, reemplazar el bucle que calcula `val` y asigna `pixels[y * size + x] = val` por:

```python
    dwords = badge_bgra_dwords(connected=connected)
    for index, value in enumerate(dwords):
        pixels[index] = value
```

Añadir `from src.icon import badge_bgra_dwords` en la cabecera. Conservar `biHeight = -size`, `biBitCount = 32`, la máscara de 32 bytes y `CreateIconIndirect` sin cambios.

- [ ] **Step 5: Servir el favicon antes de `_serve_static()`**

En `BridgeRequestHandler.do_GET()`, inmediatamente antes de `_serve_static(route)`:

```python
        if route == "/favicon.ico":
            status = self.server.state.get_status(force_refresh=False)
            connected = bool(status.get("connected"))
            self._send_bytes(HTTPStatus.OK, "image/x-icon", favicon_ico_bytes(connected=connected))
            return
```

Añadir `from src.icon import favicon_ico_bytes` a los imports de `src/bridge_server.py`. La ruta no escribe archivos y no consumir `Static` cache.

- [ ] **Step 6: Insertar el favicon en las seis vistas**

Tras la línea `<title>...</title>` de cada uno de los seis archivos, insertar exactamente:

```html
    <link rel="icon" type="image/x-icon" href="/favicon.ico">
```

No modificar ningún otro bloque `<head>` ni añadir estilos inline.

- [ ] **Step 7: Ejecutar la prueba y verificar GREEN**

Run: `python -m unittest tests.test_startup_lighting.TestSharedIconAndFavicon -v && node --check web/core.js`

Expected: PASS (`Ran 5 tests ... OK`) y `node --check` con exit `0`.

- [ ] **Step 8: Commit de la Task 2**

```bash
git add src/icon.py src/tray.py src/bridge_server.py web/index.html web/lighting.html web/brightness.html web/profiles.html web/alerts.html web/whatsapp.html tests/test_startup_lighting.py
git commit -m "feat(icon): fuente compartida bandeja/favicon y GET /favicon.ico en memoria"
```

---

### Task 3: Snapshot transaccional ampliado

**Files:**
- Modify: `src/startup_lighting.py`
- Modify: `tests/test_startup_lighting.py`

**Interfaces:**
- Consumes: `src.xap_hid.RgbaPixel`, `RgbMatrixConfig`, `OverlaySnapshot`, `CtrlV2XapClient`.
- Produces:
  - `CompositorLayerSnapshot(name: str, priority: int, enabled: bool, pixels: tuple[RgbaPixel, ...])`.
  - `StartupLightingSnapshot` con los campos enumerados en la spec, incluyendo `master_gain: float`.
  - `neutralize_matrix_config(cfg: RgbMatrixConfig) -> RgbMatrixConfig`.
  - `capture_startup_lighting_snapshot(state: Any, client: CtrlV2XapClient) -> StartupLightingSnapshot`.
  - `restore_startup_lighting_snapshot(state: Any, client: CtrlV2XapClient, snapshot: StartupLightingSnapshot) -> None`.
  - `verify_startup_lighting(client, layer: int, effective_pixels: Sequence[RgbaPixel], *, matrix_target: RgbMatrixConfig | None = None) -> None`.

- [ ] **Step 1: Escribir la prueba RED de captura, neutralización y restauración**

```python
from src.startup_lighting import (
    capture_startup_lighting_snapshot,
    neutralize_matrix_config,
    restore_startup_lighting_snapshot,
    verify_startup_lighting,
)
from src.xap_hid import RgbMatrixConfig, RgbaPixel


class TestStartupLightingSnapshot(unittest.TestCase):
    def test_neutralize_preserves_all_fields_except_enable(self) -> None:
        cfg = RgbMatrixConfig(enable=True, mode=1, hue=0, sat=0, val=191, speed=7, flags=3)
        neutral = neutralize_matrix_config(cfg)
        self.assertFalse(neutral.enable)
        self.assertEqual(
            (neutral.mode, neutral.hue, neutral.sat, neutral.val, neutral.speed, neutral.flags),
            (1, 0, 0, 191, 7, 3),
        )

    def test_capture_restore_and_verify_against_hid_readback(self) -> None:
        transport = FakeXapTransport()
        client = CtrlV2XapClient(transport=transport)
        client.connect()
        client.set_rgb_matrix_config(
            RgbMatrixConfig(enable=True, mode=1, hue=0, sat=0, val=191, speed=7, flags=3),
            persist=False,
        )
        with tempfile.TemporaryDirectory() as tmp:
            state = BridgeState(
                client_factory=lambda: client,
                interface_probe=lambda *_args: {
                    "vid": 0x359B,
                    "pid": 0x0009,
                    "version": 0x0200,
                    "usage_page": 0xFF51,
                    "usage": 0x0058,
                },
                all_interfaces_probe=lambda *_args: [],
                profiles_dir=Path(tmp),
            )
            try:
                original = [RgbaPixel(0, 0, 255, 255)] + [RgbaPixel.transparent() for _ in range(118)]
                state.apply_overlay({"layer": 0, "pixels": [[p.r, p.g, p.b, p.a] for p in original]})
                snapshot = capture_startup_lighting_snapshot(state, client)
                self.assertTrue(snapshot.matrix_readable)
                self.assertEqual(snapshot.master_gain, state.compositor.master_gain)

                changed = [RgbaPixel(255, 0, 0, 255)] + [RgbaPixel.transparent() for _ in range(118)]
                state.apply_overlay({"layer": 0, "pixels": [[p.r, p.g, p.b, p.a] for p in changed]})
                client.set_rgb_matrix_config(neutralize_matrix_config(client.get_rgb_matrix_config()), persist=False)

                restore_startup_lighting_snapshot(state, client, snapshot)
                self.assertEqual(client.get_all_rgb_overlay_leds(0), original)
                self.assertEqual(client.get_rgb_matrix_config(), snapshot.rgb_matrix)
                verify_startup_lighting(client, 0, original, matrix_target=snapshot.rgb_matrix)
            finally:
                state.close()
                client.close()
```

- [ ] **Step 2: Ejecutar la prueba y confirmar fallo**

Run: `python -m unittest tests.test_startup_lighting.TestStartupLightingSnapshot -v`

Expected: FAIL con `ImportError: cannot import name 'capture_startup_lighting_snapshot'`.

- [ ] **Step 3: Implementar el snapshot y la verificación**

```python
from dataclasses import dataclass, replace
from typing import Any, Sequence

from src.xap_hid import (
    OverlaySnapshot,
    RgbMatrixConfig,
    RgbaPixel,
    XapHidError,
)


@dataclass(frozen=True)
class CompositorLayerSnapshot:
    name: str
    priority: int
    enabled: bool
    pixels: tuple[RgbaPixel, ...]


@dataclass(frozen=True)
class StartupLightingSnapshot:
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
    return replace(cfg, enable=False)


def capture_startup_lighting_snapshot(state: Any, client: Any) -> StartupLightingSnapshot:
    overlay = client.snapshot_overlay(tuple(range(state.overlay_layer_count)))
    try:
        matrix = client.get_rgb_matrix_config()
        readable = True
    except XapHidError:
        matrix = None
        readable = False
    return StartupLightingSnapshot(
        overlay=overlay,
        rgb_matrix=matrix,
        matrix_readable=readable,
        pre_edit_snapshot=getattr(state, "_pre_edit_snapshot", None),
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
        anim_needs_flush=bool(state._anim_needs_flush),
        anim_dirty_gen=int(state._anim_dirty_gen),
        compositor_layers={
            name: CompositorLayerSnapshot(
                name=name,
                priority=int(layer.priority),
                enabled=bool(layer.enabled),
                pixels=tuple(layer.pixels),
            )
            for name, layer in state.compositor.layers.items()
        },
        policy=replace(state._startup_state.policy),
    )


def restore_startup_lighting_snapshot(state: Any, client: Any, snapshot: StartupLightingSnapshot) -> None:
    if snapshot.rgb_matrix is not None:
        client.set_rgb_matrix_config(snapshot.rgb_matrix, persist=False)
    client.restore_overlay(snapshot.overlay)
    state._pre_edit_snapshot = snapshot.pre_edit_snapshot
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
    for name, layer in snapshot.compositor_layers.items():
        state.compositor.set_layer_pixels(
            name,
            list(layer.pixels),
            priority=layer.priority,
            enabled=layer.enabled,
        )
    state._anim_needs_flush = snapshot.anim_needs_flush
    state._anim_dirty_gen = snapshot.anim_dirty_gen


def verify_startup_lighting(
    client: Any,
    layer: int,
    effective_pixels: Sequence[RgbaPixel],
    *,
    matrix_target: RgbMatrixConfig | None = None,
) -> None:
    read_pixels = client.get_all_rgb_overlay_leds(layer)
    if list(read_pixels) != list(effective_pixels):
        raise StartupLightingVerificationError(
            f"Lectura HID de L{layer} no coincide con el frame efectivo aplicado."
        )
    if not client.get_rgb_overlay_enabled():
        raise StartupLightingVerificationError("RGBOverlay global no habilitado tras la transacción.")
    if not client.get_rgb_overlay_layer_enable(layer):
        raise StartupLightingVerificationError(f"Capa L{layer} no habilitada tras la transacción.")
    if matrix_target is not None and client.get_rgb_matrix_config() != matrix_target:
        raise StartupLightingVerificationError("La matriz RGB leída no coincide con el objetivo.")
```

Si `state.overlay_layer_count` no existe, usar `from src.xap_hid import OVERLAY_LAYER_COUNT` y pasar `range(OVERLAY_LAYER_COUNT)`; la interfaz debe quedar fija con esa constante.

- [ ] **Step 4: Ejecutar la prueba y verificar GREEN**

Run: `python -m unittest tests.test_startup_lighting.TestStartupLightingSnapshot -v`

Expected: PASS (`Ran 2 tests ... OK`).

- [ ] **Step 5: Commit de la Task 3**

```bash
git add src/startup_lighting.py tests/test_startup_lighting.py
git commit -m "feat(startup): snapshot transaccional con matriz RGB y master_gain"
```

---

### Task 4: Helper compartido de preset y publicación controlada

**Files:**
- Modify: `src/bridge_server.py:2207-2348`, `src/bridge_server.py:2569-2588`
- Modify: `tests/test_startup_lighting.py`

**Interfaces:**
- Consumes: `load_lighting_preset`, `apply_overlay`, `bus.publish("overlay_updated", ...)`, `refresh_status`.
- Produces:
  - `BridgeState.apply_overlay(payload, *, emit_events: bool = True) -> dict[str, Any]`.
  - `BridgeState._apply_lighting_preset_locked(preset_id: str, *, layer: int, emit_events: bool = True) -> dict[str, Any]`.
  - `BridgeState.load_preset(payload)` delega en el helper con `emit_events=True`.

- [ ] **Step 1: Escribir la prueba RED del helper compartido**

```python
class TestSharedPresetApplication(unittest.TestCase):
    def test_load_preset_and_helper_share_catalog_and_events(self) -> None:
        transport = FakeXapTransport()
        with tempfile.TemporaryDirectory() as tmp:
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
                profiles_dir=Path(tmp),
            )
            events = []
            state.bus.subscribe("overlay_updated", events.append)
            try:
                direct = state.load_preset({"id": "lighting_nec_2_capas", "layer": 0})
                self.assertEqual(direct["preset_id"], "lighting_nec_2_capas")
                self.assertTrue(direct["preset_title"])
                self.assertEqual(len(events), 1)

                events.clear()
                helper = state._apply_lighting_preset_locked(
                    "lighting_nec_2_capas", layer=0, emit_events=False
                )
                self.assertEqual(helper["preset_id"], direct["preset_id"])
                self.assertEqual(helper["pixels"], direct["pixels"])
                self.assertEqual(events, [])
                self.assertEqual(transport.eeprom_saves, 0)
            finally:
                state.close()
```

- [ ] **Step 2: Ejecutar la prueba y confirmar fallo**

Run: `python -m unittest tests.test_startup_lighting.TestSharedPresetApplication -v`

Expected: FAIL con `TypeError: apply_overlay() got an unexpected keyword argument 'emit_events'`.

- [ ] **Step 3: Modificar `apply_overlay()`**

Cambiar la firma a:

```python
    def apply_overlay(
        self,
        payload: dict[str, Any],
        *,
        emit_events: bool = True,
    ) -> dict[str, Any]:
```

Sustituir las dos líneas finales de publicación/estado por:

```python
            status = self.refresh_status(sync_pixels=False, emit_event=emit_events)
            overlay_payload = {
                ...  # idéntico al actual
            }
            if emit_events:
                self.bus.publish("overlay_updated", overlay_payload)
```

El resto del cuerpo no cambia. `refresh_status(emit_event=False)` evita publicar `status` desde la transacción.

- [ ] **Step 4: Añadir el helper y delegar `load_preset()`**

```python
    def _apply_lighting_preset_locked(
        self,
        preset_id: str,
        *,
        layer: int,
        emit_events: bool = True,
    ) -> dict[str, Any]:
        with self._lock:
            loaded = load_lighting_preset(preset_id, profiles_dir=self.profiles_dir)
            apply_body: dict[str, Any] = {
                "layer": int(layer),
                "pixels": [[px.r, px.g, px.b, px.a] for px in loaded["pixels"]],
                "brightness_mode": loaded["brightness_mode"],
                "auto_enable": True,
            }
            if loaded["max_power_budget_pct"] is not None:
                apply_body["budget_pct"] = int(loaded["max_power_budget_pct"])
            if loaded["master_gain"] is not None:
                apply_body["master_gain"] = float(loaded["master_gain"])
            result = self.apply_overlay(apply_body, emit_events=emit_events)
            result["preset_id"] = loaded["id"]
            result["preset_title"] = loaded["title"]
            return result

    def load_preset(self, payload: dict[str, Any]) -> dict[str, Any]:
        preset_id = str(payload.get("id", "")).strip()
        if not preset_id:
            raise ValueError("Falta 'id' de preset a cargar.")
        return self._apply_lighting_preset_locked(
            preset_id,
            layer=int(payload.get("layer", self._active_layer)),
            emit_events=True,
        )
```

- [ ] **Step 5: Ejecutar la prueba y verificar GREEN**

Run: `python -m unittest tests.test_startup_lighting.TestSharedPresetApplication -v && python -m unittest tests.test_compositor -v`

Expected: PASS en ambas suites, `eeprom_saves == 0`.

- [ ] **Step 6: Commit de la Task 4**

```bash
git add src/bridge_server.py tests/test_startup_lighting.py
git commit -m "refactor(startup): helper único de preset y eventos suprimibles en transacción"
```

---

### Task 5: Máquina de estados, transacción RAM, primer HID, reconexión y API

**Files:**
- Modify: `src/startup_lighting.py`
- Modify: `src/bridge_server.py:520-698`, `src/bridge_server.py:1038-1163`, `src/bridge_server.py:1731-1806`, `src/bridge_server.py:1858-1913`, `src/bridge_server.py:1915+`, `src/bridge_server.py:4403-4568`
- Modify: `tests/test_startup_lighting.py`

**Interfaces:**
- Consumes: Task 1 (`StartupLightingPolicy`), Task 3 (snapshot/verify), Task 4 (helper), `FakeXapTransport`, `bus.subscribe`.
- Produces:
  - `StartupLightingState(status, policy, preset_id, preset_title, applied, connected, animation_writes_blocked, reason, last_error, attempts)`.
  - `BridgeState._startup_state`, `BridgeState._startup_light_resolved`.
  - `BridgeState._startup_state_payload() -> dict[str, Any]`.
  - `BridgeState._run_startup_light_transaction_locked(client, policy, *, is_initial: bool, emit_events: bool = True) -> dict[str, Any]`.
  - `BridgeState._resolve_startup_light_locked(client, ov_supported: bool) -> None`.
  - `GET /api/system` con `startup_lighting`.
  - `POST /api/system` con `startup_lighting` parcial y transacción.

- [ ] **Step 1: Escribir la prueba RED de arranque RAM, matriz y estados**

```python
from src.startup_lighting import StartupLightingState
from src.xap_hid import RgbMatrixConfig


class _Harness:
    def __init__(self, root: Path, settings: dict[str, Any] | None = None) -> None:
        self.transport = FakeXapTransport()
        self.state = BridgeState(
            client_factory=lambda: CtrlV2XapClient(transport=self.transport),
            interface_probe=lambda *_args: {
                "vid": 0x359B,
                "pid": 0x0009,
                "version": 0x0200,
                "usage_page": 0xFF51,
                "usage": 0x0058,
            },
            all_interfaces_probe=lambda *_args: [],
            profiles_dir=root,
        )
        if settings is not None:
            save_system_settings_store(settings, root)
            self.state.sys_settings = load_system_settings_store(root)
            self.state._startup_state.policy = StartupLightingPolicy.from_dict(
                settings.get("startup_lighting", {})
            )

    def close(self) -> None:
        self.state.close()


class TestStartupLightingRuntime(unittest.TestCase):
    def make_server(self, harness: _Harness):
        server = CtrlBridgeServer(
            harness.state,
            host="127.0.0.1",
            port=0,
            auth_token="",
            poll_interval_s=0.0,
        )
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        return server, thread

    def test_first_hid_applies_preset_only_in_ram(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            harness = _Harness(Path(tmp))
            try:
                payload = harness.state.get_system_payload(refresh=False)
                self.assertEqual(payload["startup_lighting"]["state"], "pending")
                self.assertTrue(payload["startup_lighting"]["animation_writes_blocked"])

                status = harness.state.refresh_status(sync_pixels=True, emit_event=False)
                self.assertTrue(status["connected"])
                payload = harness.state.get_system_payload(refresh=False)
                self.assertEqual(payload["startup_lighting"]["state"], "ready")
                self.assertTrue(payload["startup_lighting"]["applied"])
                self.assertFalse(payload["startup_lighting"]["animation_writes_blocked"])
                self.assertEqual(payload["startup_lighting"]["preset"], "lighting_nec_2_capas")
                self.assertEqual(harness.transport.eeprom_saves, 0)
            finally:
                harness.close()

    def test_neutralize_matrix_when_requested(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            harness = _Harness(
                root,
                {
                    "schema": "ctrl_studio_system_v1",
                    "tray_enabled": True,
                    "startup_lighting": {
                        "enabled": True,
                        "preset": "lighting_nec_2_capas",
                        "neutralize_rgb_matrix": True,
                    },
                },
            )
            try:
                harness.transport.matrix = RgbMatrixConfig(
                    enable=True, mode=1, hue=0, sat=0, val=191, speed=7, flags=3
                )
                harness.state.refresh_status(sync_pixels=True, emit_event=False)
                cfg = CtrlV2XapClient(transport=harness.transport).get_rgb_matrix_config()
                self.assertFalse(cfg.enable)
                self.assertEqual((cfg.mode, cfg.hue, cfg.sat, cfg.val, cfg.speed, cfg.flags), (1, 0, 0, 191, 7, 3))
                self.assertEqual(harness.transport.eeprom_saves, 0)
            finally:
                harness.close()

    def test_reconnect_restores_session_without_reloading_preset(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            harness = _Harness(Path(tmp))
            calls = {"load": 0}
            original = harness.state.load_preset
            def counted(payload):
                calls["load"] += 1
                return original(payload)
            harness.state.load_preset = counted
            try:
                harness.state.refresh_status(sync_pixels=True, emit_event=False)
                self.assertEqual(calls["load"], 0)
                harness.transport.disconnect()
                harness.state.refresh_status(emit_event=False)
                harness.transport._connected = True
                harness.state.refresh_status(sync_pixels=True, emit_event=False)
                self.assertEqual(calls["load"], 0)
                self.assertEqual(harness.transport.eeprom_saves, 0)
            finally:
                harness.close()
```

- [ ] **Step 2: Ejecutar la prueba y confirmar fallo**

Run: `python -m unittest tests.test_startup_lighting.TestStartupLightingRuntime -v`

Expected: FAIL porque `get_system_payload()` aún no expone `startup_lighting`.

- [ ] **Step 3: Añadir el estado runtime en `BridgeState.__init__`**

Tras cargar `self.sys_settings`:

```python
        self._startup_state = StartupLightingState(
            status="pending" if StartupLightingPolicy.from_dict(
                self.sys_settings.get("startup_lighting", {})
            ).enabled else "ready",
            policy=StartupLightingPolicy.from_dict(
                self.sys_settings.get("startup_lighting", {})
            ),
            preset_id="",
            preset_title="",
            applied=False,
            connected=False,
            animation_writes_blocked=StartupLightingPolicy.from_dict(
                self.sys_settings.get("startup_lighting", {})
            ).enabled,
            reason="esperando_primer_hid" if self.sys_settings.get("startup_lighting", {}).get("enabled", True) else "desactivado",
            last_error="",
            attempts=0,
        )
        self._startup_light_resolved = not self._startup_state.policy.enabled
```

Definir el dataclass en `src/startup_lighting.py`:

```python
@dataclass(frozen=True)
class StartupLightingState:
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
```

- [ ] **Step 4: Implementar la transacción y la resolución del primer HID**

```python
    def _startup_state_payload(self) -> dict[str, Any]:
        state = self._startup_state
        payload = state.policy.to_dict()
        payload.update(
            {
                "state": state.status,
                "applied": bool(state.applied),
                "connected": bool(state.connected),
                "animation_writes_blocked": bool(state.animation_writes_blocked),
                "reason": state.reason,
                "last_error": state.last_error,
                "attempts": int(state.attempts),
            }
        )
        return payload

    def _resolve_startup_light_locked(self, client: Any, ov_supported: bool) -> None:
        policy = self._startup_state.policy
        if not policy.enabled:
            self._startup_state = replace(
                self._startup_state,
                status="ready",
                applied=False,
                connected=False,
                animation_writes_blocked=False,
                reason="desactivado",
                last_error="",
            )
            self._startup_light_resolved = True
            return
        if not ov_supported:
            self._startup_state = replace(
                self._startup_state,
                status="error",
                animation_writes_blocked=True,
                reason="firmware_sin_rgb_overlay",
                last_error="Firmware sin soporte RGBOverlay (requiere 1.1.0).",
            )
            self._startup_light_resolved = False
            return
        try:
            self._run_startup_light_transaction_locked(
                client,
                policy,
                is_initial=True,
                emit_events=True,
            )
        except Exception:
            self._startup_light_resolved = False

    def _run_startup_light_transaction_locked(
        self,
        client: Any,
        policy: StartupLightingPolicy,
        *,
        is_initial: bool,
        emit_events: bool = True,
    ) -> dict[str, Any]:
        with self._lock:
            previous = self._startup_state
            snapshot = capture_startup_lighting_snapshot(self, client)
            degraded = False
            matrix_target: RgbMatrixConfig | None = None
            try:
                if not client.supports_rgb_overlay():
                    raise XapHidError("Firmware sin soporte RGBOverlay (requiere 1.1.0).")
                result = self._apply_lighting_preset_locked(
                    policy.preset,
                    layer=0,
                    emit_events=False,
                )
                effective = [RgbaPixel(*px) for px in result["pixels"]]

                if policy.neutralize_rgb_matrix:
                    if not snapshot.matrix_readable:
                        if is_initial:
                            degraded = True
                        else:
                            raise StartupLightingVerificationError(
                                "No se pudo leer la matriz RGB para neutralizar."
                            )
                    else:
                        current = snapshot.rgb_matrix
                        matrix_target = (
                            neutralize_matrix_config(current)
                            if current.enable
                            else current
                        )
                        if current.enable:
                            client.set_rgb_matrix_config(matrix_target, persist=False)

                verify_startup_lighting(
                    client,
                    0,
                    effective,
                    matrix_target=matrix_target,
                )

                new_status = "degraded" if degraded else "ready"
                self._startup_state = replace(
                    previous,
                    status=new_status,
                    policy=policy,
                    preset_id=result["preset_id"],
                    preset_title=result["preset_title"],
                    applied=True,
                    connected=True,
                    animation_writes_blocked=False,
                    reason="matriz_no_consultable" if degraded else "aplicado_ram",
                    last_error="",
                    attempts=previous.attempts + 1,
                )
                self._startup_light_resolved = True

                if not is_initial:
                    self.sys_settings["startup_lighting"] = policy.to_dict()
                    save_system_settings_store(self.sys_settings, self.profiles_dir)

                payload = self.get_system_payload(refresh=False)
                if emit_events:
                    self.bus.publish("system_updated", payload)
                    self.bus.publish("status", self.get_status(force_refresh=False))
                return payload
            except Exception as exc:
                try:
                    restore_startup_lighting_snapshot(self, client, snapshot)
                except Exception as restore_exc:  # pragma: no cover - diagnóstico
                    self.append_log(
                        "WARN",
                        "STARTUP",
                        f"Fallo parcial del rollback: {restore_exc}",
                    )
                if previous.status in ("ready", "degraded"):
                    self._startup_state = replace(
                        previous,
                        last_error=str(exc),
                        attempts=previous.attempts + 1,
                    )
                else:
                    self._startup_state = replace(
                        previous,
                        status="error",
                        animation_writes_blocked=True,
                        reason="transaccion_fallida",
                        last_error=str(exc),
                        attempts=previous.attempts + 1,
                    )
                self._startup_light_resolved = self._startup_state.status in ("ready", "degraded")
                if emit_events:
                    payload = self.get_system_payload(refresh=False)
                    self.bus.publish("system_updated", payload)
                    self.bus.publish("status", self.get_status(force_refresh=False))
                raise
```

Añadir los imports `replace`, `StartupLightingState`, `capture_startup_lighting_snapshot`, `restore_startup_lighting_snapshot`, `verify_startup_lighting` y `RgbMatrixConfig` donde corresponda. `capture_startup_lighting_snapshot` usa `OVERLAY_LAYER_COUNT` fijo.

- [ ] **Step 5: Conectar la resolución solo al primer HID**

Dentro de `refresh_status()`, en la rama donde `prev_connected is None` y la conexión pasa a `True`, invocar antes de calcular el payload final:

```python
                    self._resolve_startup_light_locked(client, bool(ov_supported))
```

No añadir esa llamada en la rama `False → True`. Esa rama continúa con `_restore_ram_after_reconnect_locked()` existente.

- [ ] **Step 6: Bloquear el motor hasta resolver la política**

En `_flush_animation_frames_to_hid_locked()` y al inicio de la parte que envía frames de `_step_animation_tick()`:

```python
            if self._startup_state.animation_writes_blocked:
                return 0
```

Usar el tipo de retorno real de cada método; si `_step_animation_tick()` devuelve `None`, usar `return`. No marcar `_anim_dirty_gen` ni despertar el motor mientras el estado esté bloqueado.

- [ ] **Step 7: Exponer `startup_lighting` en `GET /api/system`**

En `get_system_payload()`, añadir al diccionario devuelto:

```python
            "startup_lighting": self._startup_state_payload(),
```

Sin incluir catálogo de presets.

- [ ] **Step 8: Integrar `POST /api/system` con una sola publicación**

En `update_system_settings(payload=None)`, después de validar `payload` como dict:

```python
        partial = payload.get("startup_lighting")
        if partial is not None and not isinstance(partial, dict):
            raise ValueError("startup_lighting debe ser un objeto.")
        new_policy = self._startup_state.policy.merged(partial or {})
```

Dentro del `with self._lock` existente, después de aplicar `autostart`/bandeja y antes de publicar:

```python
            if partial is not None:
                if not new_policy.enabled:
                    self._startup_state = replace(
                        self._startup_state,
                        status="ready",
                        policy=new_policy,
                        applied=False,
                        animation_writes_blocked=False,
                        reason="desactivado",
                        last_error="",
                    )
                    self._startup_light_resolved = True
                    self.sys_settings["startup_lighting"] = new_policy.to_dict()
                    save_system_settings_store(self.sys_settings, self.profiles_dir)
                elif self._client is not None and self._last_connected is True:
                    self._run_startup_light_transaction_locked(
                        self._client,
                        new_policy,
                        is_initial=False,
                        emit_events=False,
                    )
                else:
                    self._startup_state = replace(
                        self._startup_state,
                        status="pending",
                        policy=new_policy,
                        applied=False,
                        connected=False,
                        animation_writes_blocked=True,
                        reason="esperando_primer_hid",
                        last_error="",
                    )
                    self._startup_light_resolved = False
                    self.sys_settings["startup_lighting"] = new_policy.to_dict()
                    save_system_settings_store(self.sys_settings, self.profiles_dir)
```

Reemplazar las publicaciones finales existentes por una sola pareja:

```python
        snapshot = self.get_system_payload(refresh=False)
        self.bus.publish("system_updated", snapshot)
        self.bus.publish("status", self.get_status(force_refresh=False))
        return snapshot
```

No dejar otras llamadas a `bus.publish("system_updated", ...)` dentro de `update_system_settings()`.

- [ ] **Step 9: Clasificar los errores HTTP**

En `do_POST()`, en el bloque de excepciones actual, añadir antes de `ValueError`:

```python
                except StartupLightingVerificationError as exc:
                    self._send_json(
                        HTTPStatus.CONFLICT,
                        {"error": "VERIFICACION_FALLIDA", "detail": str(exc)},
                    )
                    return
```

Y al final del bloque:

```python
                except Exception as exc:
                    self.log_error(f"POST {route} falló: {exc!r}")
                    self._send_json(
                        HTTPStatus.INTERNAL_SERVER_ERROR,
                        {"error": "ERROR_INTERNO", "detail": "Fallo inesperado; véase log del puente."},
                    )
                    return
```

Conservar las ramas existentes de `503` y `400` con sus códigos y claves actuales.

- [ ] **Step 10: Añadir pruebas HTTP y rollback transaccional**

```python
class TestStartupLightingHttpAndRollback(unittest.TestCase):
    def post(self, port: int, path: str, body: dict[str, Any]):
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}{path}",
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=3.0) as res:
            return res.status, json.loads(res.read().decode("utf-8"))

    def get(self, port: int, path: str):
        with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=3.0) as res:
            return res.status, json.loads(res.read().decode("utf-8"))

    def test_http_change_is_immediate_and_rollback_preserves_selection(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            harness = _Harness(root)
            server, thread = self.make_server(harness)
            port = server.server_port
            try:
                harness.state.refresh_status(sync_pixels=True, emit_event=False)
                committed = harness.state.get_system_payload(refresh=False)["startup_lighting"]
                self.assertEqual(committed["state"], "ready")

                st, payload = self.post(
                    port,
                    "/api/system",
                    {"startup_lighting": {"preset": "lighting_nec_2_capas", "neutralize_rgb_matrix": True}},
                )
                self.assertEqual(st, 200)
                self.assertTrue(payload["startup_lighting"]["neutralize_rgb_matrix"])

                before = harness.state.get_system_payload(refresh=False)["startup_lighting"]
                harness.transport.fail_route((0x06, 0x04, 0x03), times=1)
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    self.post(
                        port,
                        "/api/system",
                        {"startup_lighting": {"preset": "preset_inexistente"}},
                    )
                self.assertEqual(ctx.exception.code, 400)
                after = harness.state.get_system_payload(refresh=False)["startup_lighting"]
                self.assertEqual(after["preset"], before["preset"])
                self.assertEqual(after["state"], before["state"])
                self.assertEqual(harness.transport.eeprom_saves, 0)
            finally:
                harness.close()
                server.shutdown()
                server.server_close()
                thread.join(timeout=2.0)

    def test_error_codes_validation_device_verification_and_internal(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            harness = _Harness(Path(tmp))
            server, thread = self.make_server(harness)
            port = server.server_port
            try:
                with self.assertRaises(urllib.error.HTTPError) as bad:
                    self.post(port, "/api/system", {"startup_lighting": {"enabled": "si"}})
                self.assertEqual(bad.exception.code, 400)

                harness.transport.disconnect()
                with self.assertRaises(urllib.error.HTTPError) as offline:
                    self.post(port, "/api/system", {"startup_lighting": {"enabled": True}})
                self.assertEqual(offline.exception.code, 503)
            finally:
                harness.close()
                server.shutdown()
                server.server_close()
                thread.join(timeout=2.0)

    def test_single_system_updated_and_status_on_web_change(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            harness = _Harness(Path(tmp))
            events = {"system_updated": [], "status": []}
            harness.state.bus.subscribe("system_updated", events["system_updated"].append)
            harness.state.bus.subscribe("status", events["status"].append)
            server, thread = self.make_server(harness)
            port = server.server_port
            try:
                st, _payload = self.post(
                    port,
                    "/api/system",
                    {"startup_lighting": {"preset": "lighting_nec_2_capas"}},
                )
                self.assertEqual(st, 200)
                self.assertEqual(len(events["system_updated"]), 1)
                self.assertEqual(len(events["status"]), 1)
            finally:
                harness.close()
                server.shutdown()
                server.server_close()
                thread.join(timeout=2.0)
```

Para la rama `409`, inyectar una lectura de píxeles modificada en `FakeXapTransport` mediante `fail_route((0x02, 0x09), times=1)` o un transporte falso derivado que devuelva un píxel distinto en `GET_RGB_OVERLAY_LED`; la aserción debe ser `ctx.exception.code == 409` y el estado comprometido debe permanecer igual.

- [ ] **Step 11: Ejecutar la suite de runtime**

Run: `python -m unittest tests.test_startup_lighting.TestStartupLightingRuntime tests.test_startup_lighting.TestStartupLightingHttpAndRollback -v`

Expected: PASS, con `eeprom_saves == 0` en todos los casos.

- [ ] **Step 12: Commit de la Task 5**

```bash
git add src/startup_lighting.py src/bridge_server.py tests/test_startup_lighting.py
git commit -m "feat(startup): transacción RAM, estados, primer HID, rollback y API /api/system"
```

---

### Task 6: Selector Web de iluminación de arranque

**Files:**
- Modify: `web/index.html`
- Modify: `web/core.js`
- Modify: `tests/test_startup_lighting.py`

**Interfaces:**
- Consumes: `GET /api/system`, `POST /api/system`, `GET /api/presets`, `system_updated`, `apiFetch`, `createSharedController`, `initHubPage`.
- Produces:
  - IDs `#startupLightingEnabled`, `#startupLightingPreset`, `#startupLightingNeutralizeMatrix`, `#startupLightingState`, `#startupLightingApply`.
  - `renderSystem()` refleja `sys.startup_lighting` y conserva un preset comprometido ausente del catálogo como `[PERSONALIZADO] <id>`.
  - El cambio de cualquier control aplica inmediatamente; `#startupLightingApply` reintenta.

- [ ] **Step 1: Escribir la prueba RED del contrato Web**

```python
class TestStartupLightingUiContract(unittest.TestCase):
    def test_hub_exposes_selector_and_reuses_existing_transport(self) -> None:
        web_dir = Path(__file__).resolve().parents[1] / "web"
        index = (web_dir / "index.html").read_text(encoding="utf-8")
        core = (web_dir / "core.js").read_text(encoding="utf-8")
        for control_id in (
            "startupLightingEnabled",
            "startupLightingPreset",
            "startupLightingNeutralizeMatrix",
            "startupLightingState",
            "startupLightingApply",
        ):
            self.assertIn(f'id="{control_id}"', index)
        self.assertIn("/api/presets", core)
        self.assertIn("startup_lighting", core)
        self.assertIn("system_updated", core)
        self.assertEqual(core.count("new EventSource"), 1)
        self.assertNotIn("<style", index.lower())
        self.assertNotIn("style=", index.lower())
```

- [ ] **Step 2: Ejecutar la prueba y confirmar fallo**

Run: `python -m unittest tests.test_startup_lighting.TestStartupLightingUiContract -v`

Expected: FAIL con `AssertionError: id="startupLightingEnabled" not found`.

- [ ] **Step 3: Añadir los controles en `web/index.html`**

Dentro de la tarjeta existente de configuración del sistema, después del grupo de `#trayStatusBadge`, insertar:

```html
      <div class="system-row">
        <label for="startupLightingEnabled">Iluminación de arranque</label>
        <input type="checkbox" id="startupLightingEnabled">
      </div>
      <div class="system-row">
        <label for="startupLightingPreset">Preset RAM</label>
        <select id="startupLightingPreset"></select>
      </div>
      <div class="system-row">
        <label for="startupLightingNeutralizeMatrix">Neutralizar matriz blanca</label>
        <input type="checkbox" id="startupLightingNeutralizeMatrix">
      </div>
      <div class="system-row">
        <span id="startupLightingState" class="badge-status is-muted">[ARRANQUE PENDIENTE]</span>
        <button type="button" id="startupLightingApply">REINTENTAR</button>
      </div>
      <div class="system-row">
        <span id="systemNotice" class="notice"></span>
      </div>
```

Si `#systemNotice` ya existe en la tarjeta, no duplicarlo: conservar el original y solo añadir los cuatro bloques nuevos. No usar estilos inline ni emojis.

- [ ] **Step 4: Implementar el render y las acciones en `web/core.js`**

En `initHubPage()`, ampliar `els` con los cinco IDs nuevos y añadir:

```javascript
    const startupLabels = {
      pending: "[ARRANQUE PENDIENTE]",
      ready: "[ARRANQUE LISTO]",
      degraded: "[ARRANQUE DEGRADADO]",
      error: "[ARRANQUE ERROR]",
    };

    function syncStartupPresetOption(cfg) {
      if (!els.startupLightingPreset || !cfg) return;
      const options = Array.from(els.startupLightingPreset.options || []);
      if (!options.some((opt) => opt.value === cfg.preset)) {
        const opt = document.createElement("option");
        opt.value = cfg.preset;
        opt.textContent = `[PERSONALIZADO] ${cfg.preset}`;
        els.startupLightingPreset.appendChild(opt);
      }
      els.startupLightingPreset.value = cfg.preset;
    }

    function renderStartupLighting(cfg) {
      if (!cfg) return;
      if (els.startupLightingEnabled) els.startupLightingEnabled.checked = Boolean(cfg.enabled);
      if (els.startupLightingNeutralizeMatrix) {
        els.startupLightingNeutralizeMatrix.checked = Boolean(cfg.neutralize_rgb_matrix);
      }
      if (els.startupLightingState) {
        const base = startupLabels[cfg.state] || "[ARRANQUE DESCONOCIDO]";
        els.startupLightingState.textContent = cfg.state === "ready" && !cfg.applied
          ? "[ARRANQUE DESACTIVADO]"
          : base;
        els.startupLightingState.className =
          cfg.state === "ready" || cfg.state === "degraded"
            ? "badge-status is-solid"
            : "badge-status is-muted";
      }
      syncStartupPresetOption(cfg);
    }

    async function loadStartupLightingPresets() {
      try {
        const presets = await apiFetch("/api/presets", null, "startupPresets");
        if (!els.startupLightingPreset || !presets) return;
        els.startupLightingPreset.innerHTML = "";
        for (const p of presets.builtin || []) {
          const opt = document.createElement("option");
          opt.value = p.id;
          opt.textContent = `[BASE] ${p.title}`;
          els.startupLightingPreset.appendChild(opt);
        }
        for (const p of presets.saved || []) {
          const opt = document.createElement("option");
          opt.value = p.id;
          opt.textContent = `[GUARDADO] ${p.title}`;
          els.startupLightingPreset.appendChild(opt);
        }
        const cfg = lastSystem && lastSystem.startup_lighting;
        if (cfg) syncStartupPresetOption(cfg);
      } catch (_err) {
        /* silenciar abortos; renderSystem conserva el preset comprometido */
      }
    }

    function startupLightingBody() {
      return {
        startup_lighting: {
          enabled: Boolean(els.startupLightingEnabled && els.startupLightingEnabled.checked),
          preset: String(els.startupLightingPreset ? els.startupLightingPreset.value : ""),
          neutralize_rgb_matrix: Boolean(
            els.startupLightingNeutralizeMatrix && els.startupLightingNeutralizeMatrix.checked
          ),
        },
      };
    }

    function applyStartupLighting() {
      return updateSystem(startupLightingBody(), "[CONFIGURACIÓN DE ARRANQUE APLICADA]");
    }
```

Declarar `let lastSystem = null;` dentro de `initHubPage()`. En `renderSystem(sys)`, asignar `lastSystem = sys` y llamar `renderStartupLighting(sys.startup_lighting)`. En `loadSystem()`, llamar `loadStartupLightingPresets()` una sola vez tras el primer `GET /api/system?refresh=1`. Registrar listeners:

```javascript
    for (const el of [
      els.startupLightingEnabled,
      els.startupLightingPreset,
      els.startupLightingNeutralizeMatrix,
    ]) {
      if (el) el.addEventListener("change", applyStartupLighting);
    }
    if (els.startupLightingApply) {
      els.startupLightingApply.addEventListener("click", applyStartupLighting);
    }
```

`updateSystem()` ya llama a `loadSystem()` en `catch`, por lo que una respuesta `400/409/503` repinta la selección comprometida sin crear un segundo `EventSource`.

- [ ] **Step 5: Verificar sintaxis y prueba UI**

Run: `python -m unittest tests.test_startup_lighting.TestStartupLightingUiContract -v && node --check web/core.js`

Expected: PASS y exit `0`; `core.count("new EventSource") == 1`.

- [ ] **Step 6: Commit de la Task 6**

```bash
git add web/index.html web/core.js tests/test_startup_lighting.py
git commit -m "feat(ui): selector de iluminación de arranque sobre /api/system y /api/presets"
```

---

### Task 7: Regresión, Plan Maestro y cierre de etapa

**Files:**
- Modify: `docs/PLAN_MAESTRO.md`
- Verify: `docs/superpowers/specs/2026-11-16-startup-lighting-favicon-design.md`
- Verify: `docs/superpowers/plans/2026-11-16-startup-lighting-favicon.md`

**Interfaces:**
- Consumes: todas las tareas anteriores.
- Produces: Plan Maestro reconciliado y criterios de cierre ejecutados.

- [ ] **Step 1: Reconciliar `docs/PLAN_MAESTRO.md`**

Confirmar que los enlaces apuntan a `docs/superpowers/specs/2026-11-16-startup-lighting-favicon-design.md` y `docs/superpowers/plans/2026-11-16-startup-lighting-favicon.md`, que las casillas de especificación y plan están `[x]` y que la casilla de implementación permanece `[ ]` hasta que esta tarea se ejecute. Actualizar la bitácora y el Hallazgo #17 con los resultados reales, sin tocar `volume_f1_f12_osd` ni perfiles locales.

- [ ] **Step 2: Ejecutar regresión completa**

```bash
python -m py_compile src/startup_lighting.py src/icon.py src/tray.py src/bridge_server.py tests/test_startup_lighting.py
python -m unittest tests.test_startup_lighting -v
python -m unittest tests.test_system_controls tests.test_etapa7_e2e tests.test_xap_hid tests.test_compositor -v
node --check web/core.js
python -m unittest discover -s tests -v
```

Expected: todos los comandos con exit `0`; cero fallos, cero EEPROM en las pruebas de arranque y ningún archivo `.ico` nuevo.

- [ ] **Step 3: Auditoría documental y de estado Git**

```bash
git diff --check
git status --short
```

Expected: `git diff --check` sin salida; `git status --short` no muestra cambios en `profiles/` distintos de los ya presentes al inicio de la sesión. Si aparece algún archivo `.ico`, eliminarlo antes de continuar.

- [ ] **Step 4: Commit final y push por etapa**

```bash
git add docs/PLAN_MAESTRO.md
git commit -m "docs: cerrar etapa de arranque seguro de iluminación y favicon compartido"
git push origin main
```

---

## Checklist Self-Review vs Spec

- [x] Configuración `startup_lighting` con defaults y persistencia atómica preservando claves desconocidas: Task 1.
- [x] `lighting_nec_2_capas` como preset inicial con lista abierta y catálogo único: Tasks 1, 4, 5, 6.
- [x] Aplicación RAM-only en el primer HID y cero EEPROM: Tasks 3, 4, 5.
- [x] Neutralización opt-in de matriz, preservando los otros seis campos y verificando por lectura: Tasks 3, 5.
- [x] Transacción validar → aplicar → verificar → conservar selección; rollback completo de HID, compositor, cachés, enablements, matriz, `master_gain`, `_anim_needs_flush`, `_anim_dirty_gen`, política y estado: Tasks 3, 4, 5.
- [x] Estados `pending`/`ready`/`degraded`/`error`, bloqueo del motor y `_startup_light_resolved`: Task 5.
- [x] Reconexión sin recargar preset y proyección de sesión RAM: Task 5.
- [x] `volume_f1_f12_osd` y su proyección dual quedan intactos: Global Constraints y Task 5.
- [x] `GET/POST /api/system`, SSE `system_updated` único y clasificación `400/503/409/500`: Task 5.
- [x] Selector Web con aplicación inmediata, reintento y preset personalizado: Task 6.
- [x] Favicon compartido con bandeja, ICO exacto de 1150 bytes, caché en memoria y hijo de las seis vistas: Task 2.
- [x] Comandos `unittest`, `node --check web/core.js`, `git diff --check`, `git status --short` y commits explícitos sin perfiles: Tasks 1–7.
