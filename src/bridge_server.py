"""Puente local HTTP + SSE en Python stdlib para CTRL-Studio (loopback 127.0.0.1)."""

from __future__ import annotations

import argparse
from collections import deque
from dataclasses import asdict
from datetime import datetime, timezone
from email.utils import formatdate
import hmac
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
import os
from pathlib import Path
import queue
import threading
import time
from typing import Any, Callable
from urllib.parse import parse_qs, urlparse

from src.compositor import (
    PROFILES_DIR,
    FrameCompositor,
    list_lighting_presets,
    load_lighting_preset,
    save_lighting_preset,
)
from src.config import (
    PROJECT_ROOT,
    AppConfig,
    load_config,
    parse_env_file,
)
from src.xap_hid import (
    KEY_LED_COUNT,
    LED_COUNT,
    LED_REGIONS,
    RGB_MATRIX_MAX_VAL,
    UNDERGLOW_LED_COUNT,
    CtrlV2XapClient,
    OverlaySnapshot,
    RgbMatrixConfig,
    RgbaPixel,
    XapDeviceNotFoundError,
    XapDisconnectedError,
    XapHidError,
    compute_frame_power_ratio,
    enumerate_drop_hid_interfaces,
    find_drop_xap_interface,
    get_physical_layout,
    validate_layer,
    validate_led_index,
)

BRIDGE_VERSION = "0.2.0"
WEB_DIR = (PROJECT_ROOT / "web").resolve()

SUITE_MODULES: tuple[dict[str, str], ...] = (
    {
        "id": "hub",
        "title": "HUB CENTRAL Y TELEMETRIA",
        "stage": "Etapa 2",
        "file": "index.html",
        "role": "Estado HID/XAP, prueba RAM de 119 LEDs, log SSE y directorio de modulos.",
    },
    {
        "id": "lighting",
        "title": "EDITOR VISUAL 119 LEDs",
        "stage": "Etapa 3",
        "file": "lighting.html",
        "role": "Mapa TKL + perimetro RGBA, seleccion por zona/tecla y compositor en RAM.",
    },
    {
        "id": "brightness",
        "title": "MODO BOOST 255 PWM Y ENERGIA",
        "stage": "Etapa 3",
        "file": "brightness.html",
        "role": "Control lineal IS31FL3733 (hasta 255 PWM) con guardia de presupuesto USB.",
    },
    {
        "id": "profiles",
        "title": "PERFILES POR PROGRAMA",
        "stage": "Etapa 4",
        "file": "profiles.html",
        "role": "Cambio automatico de iluminacion segun ventana activa de Windows.",
    },
    {
        "id": "alerts",
        "title": "PROCESOS Y ACCION REQUERIDA",
        "stage": "Etapa 5",
        "file": "alerts.html",
        "role": "Monitoreo de tareas finalizadas, dialogos de sistema y webhook /api/notify.",
    },
    {
        "id": "whatsapp",
        "title": "MONITOR WHATSAPP DESKTOP",
        "stage": "Etapa 6",
        "file": "whatsapp.html",
        "role": "Aviso LED en RAM de mensajes pendientes sin leer cuerpos de chat.",
    },
)


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def read_local_notify_token(env_path: Path | None = None) -> str:
    """Lee el token opcional LOCAL_NOTIFY_TOKEN sin exponerlo en AppConfig."""
    if os.environ.get("LOCAL_NOTIFY_TOKEN"):
        return os.environ["LOCAL_NOTIFY_TOKEN"].strip()
    values = parse_env_file(env_path or (PROJECT_ROOT / ".env"))
    return values.get("LOCAL_NOTIFY_TOKEN", "").strip()


def parse_color_input(raw: Any, default_alpha: int = 255) -> RgbaPixel:
    """Convierte `#RRGGBB`, `#RRGGBBAA`, `{r,g,b,a}` o `[r,g,b,a]` a `RgbaPixel`."""
    if isinstance(raw, RgbaPixel):
        return raw
    if isinstance(raw, dict):
        return RgbaPixel(
            r=int(raw.get("r", 0)),
            g=int(raw.get("g", 0)),
            b=int(raw.get("b", 0)),
            a=int(raw.get("a", default_alpha)),
        )
    if isinstance(raw, (list, tuple)):
        if len(raw) == 3:
            return RgbaPixel(int(raw[0]), int(raw[1]), int(raw[2]), int(default_alpha))
        if len(raw) >= 4:
            return RgbaPixel(int(raw[0]), int(raw[1]), int(raw[2]), int(raw[3]))
        raise ValueError(f"Color secuencial invalido (esperado len 3 o 4): {raw!r}")
    if isinstance(raw, str):
        text = raw.strip().lstrip("#")
        if len(text) == 6:
            return RgbaPixel(
                int(text[0:2], 16),
                int(text[2:4], 16),
                int(text[4:6], 16),
                default_alpha,
            )
        if len(text) == 8:
            return RgbaPixel(
                int(text[0:2], 16),
                int(text[2:4], 16),
                int(text[4:6], 16),
                int(text[6:8], 16),
            )
    raise ValueError(f"Formato de color no soportado: {raw!r}")


def build_diagnostic_frame(
    preset: str = "diagnostic",
    color: RgbaPixel | None = None,
    zone: str = "all",
    base: list[RgbaPixel] | None = None,
) -> list[RgbaPixel]:
    """Genera un patron RGB de 119 LEDs en memoria para pruebas RAM o zonas."""
    base_frame = list(base) if base is not None else [RgbaPixel(0, 0, 0, 255) for _ in range(LED_COUNT)]
    if len(base_frame) != LED_COUNT:
        raise ValueError(f"Se esperaban {LED_COUNT} LEDs en frame base, recibido {len(base_frame)}")

    kind = (preset or "diagnostic").strip().lower()
    if kind == "clear":
        return [RgbaPixel.transparent() for _ in range(LED_COUNT)]

    if kind == "diagnostic":
        frame = [RgbaPixel(14, 14, 16, 255) for _ in range(LED_COUNT)]
        frame[0] = RgbaPixel(255, 255, 255, 255)  # ESC boost
        for idx in (1, 2, 3, 4):
            frame[idx] = RgbaPixel(255, 165, 0, 255)  # F1..F4 ambar
        for idx in LED_REGIONS["wasd"] + LED_REGIONS["arrows"]:
            frame[idx] = RgbaPixel(0, 220, 255, 255)
        for idx in LED_REGIONS["underglow"]:
            frame[idx] = RgbaPixel(0, 120, 255, 255)
        return frame

    accent = color or RgbaPixel(0, 220, 255, 255)
    target_indices = LED_REGIONS.get(zone)
    if target_indices is None:
        raise ValueError(f"Zona desconocida: {zone!r}. Validas: {sorted(LED_REGIONS)}")

    frame = base_frame
    for idx in target_indices:
        frame[idx] = accent
    return frame


class EventBus:
    """Difusor pub/sub hilo-seguro basado en colas por cliente SSE."""

    def __init__(self, max_queue_size: int = 128) -> None:
        self._lock = threading.Lock()
        self._subscribers: dict[int, queue.Queue[dict[str, Any]]] = {}
        self._next_sub_id = 1
        self._next_event_id = 1
        self._max_queue_size = max_queue_size

    @property
    def subscriber_count(self) -> int:
        with self._lock:
            return len(self._subscribers)

    def subscribe(self) -> tuple[int, queue.Queue[dict[str, Any]]]:
        q: queue.Queue[dict[str, Any]] = queue.Queue(maxsize=self._max_queue_size)
        with self._lock:
            sub_id = self._next_sub_id
            self._next_sub_id += 1
            self._subscribers[sub_id] = q
        return sub_id, q

    def unsubscribe(self, sub_id: int) -> None:
        with self._lock:
            self._subscribers.pop(sub_id, None)

    def publish(self, event_type: str, data: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            event_id = self._next_event_id
            self._next_event_id += 1
            envelope = {
                "id": event_id,
                "event": event_type,
                "timestamp_utc": utc_now_iso(),
                "data": data,
            }
            queues = list(self._subscribers.values())

        for q in queues:
            if q.full():
                try:
                    q.get_nowait()
                except queue.Empty:
                    pass
            try:
                q.put_nowait(envelope)
            except queue.Full:
                pass
        return envelope


class BridgeState:
    """Estado compartido del teclado Drop CTRL v2, overlay en RAM y log SSE."""

    def __init__(
        self,
        config: AppConfig | None = None,
        *,
        client_factory: Callable[[], CtrlV2XapClient] | None = None,
        interface_probe: Callable[[int, int, int, int], dict | None] | None = None,
        all_interfaces_probe: Callable[[int], list[dict]] | None = None,
        web_dir: Path | None = None,
        profiles_dir: Path | None = None,
        bus: EventBus | None = None,
    ) -> None:
        self.config = config or load_config()
        self.web_dir = (web_dir or WEB_DIR).resolve()
        self.profiles_dir = (profiles_dir or PROFILES_DIR).resolve()
        self.bus = bus or EventBus()
        self._lock = threading.RLock()
        self._client_factory = client_factory or (
            lambda: CtrlV2XapClient(
                vid=self.config.drop_vid,
                pid=self.config.drop_pid,
            )
        )
        self._interface_probe = interface_probe or find_drop_xap_interface
        self._all_interfaces_probe = all_interfaces_probe or enumerate_drop_hid_interfaces
        self._client: CtrlV2XapClient | None = None
        self._layout = get_physical_layout()

        self.compositor = FrameCompositor(
            brightness_mode=self.config.brightness_mode,
            max_power_budget_pct=self.config.max_power_budget_pct,
        )
        self._brightness_mode = self.config.brightness_mode
        self._max_power_budget_pct = self.config.max_power_budget_pct
        self._active_layer = 0
        self._overlay_cache: dict[int, list[RgbaPixel]] = {
            0: [RgbaPixel.transparent() for _ in range(LED_COUNT)]
        }
        self._overlay_synced_layers: set[int] = set()
        self._pre_edit_snapshot: OverlaySnapshot | None = None
        self._logs: deque[dict[str, str]] = deque(maxlen=200)

        self._last_connected: bool | None = None
        self._last_bootloader: bool | None = None
        self._status_cache: dict[str, Any] = self._build_disconnected_status(False)

        self.append_log(
            "INFO",
            "BRIDGE",
            f"Puente HTTP/SSE inicializado en http://{self.config.host}:{self.config.port}",
        )

    def close(self) -> None:
        with self._lock:
            self._drop_client()

    def _drop_client(self) -> None:
        if self._client is not None:
            try:
                self._client.close()
            except OSError:
                pass
            self._client = None
        self._overlay_synced_layers.clear()

    def append_log(self, level: str, source: str, message: str) -> dict[str, str]:
        entry = {
            "timestamp_utc": utc_now_iso(),
            "level": level.upper(),
            "source": source.upper(),
            "message": message,
        }
        with self._lock:
            self._logs.append(entry)
        self.bus.publish("log", entry)
        return entry

    def get_logs(self) -> list[dict[str, str]]:
        with self._lock:
            return list(self._logs)

    def get_modules_status(self) -> list[dict[str, Any]]:
        modules: list[dict[str, Any]] = []
        for mod in SUITE_MODULES:
            available = (self.web_dir / mod["file"]).is_file()
            modules.append(
                {
                    **mod,
                    "available": available,
                    "status_label": "[ACTIVO]" if available else f"[PENDIENTE {mod['stage'].upper()}]",
                }
            )
        return modules

    def get_layout_payload(self) -> dict[str, Any]:
        return {
            **self._layout,
            "key_led_index": self._layout_key_index(),
        }

    @staticmethod
    def _layout_key_index() -> dict[str, int]:
        from src.xap_hid import KEY_LED_INDEX

        return dict(KEY_LED_INDEX)

    def _build_disconnected_status(self, bootloader_present: bool) -> dict[str, Any]:
        max_pwm = 255 if self._brightness_mode == "BOOST" else RGB_MATRIX_MAX_VAL
        pixels = self._overlay_cache.get(self._active_layer, [])
        est_power = round(compute_frame_power_ratio(pixels) * 100.0, 1)
        return {
            "bridge_version": BRIDGE_VERSION,
            "timestamp_utc": utc_now_iso(),
            "connected": False,
            "bootloader_present": bootloader_present,
            "status_badge": "[BOOTLOADER]" if bootloader_present else "[DESCONECTADO]",
            "interface": None,
            "xap": None,
            "qmk": None,
            "keyboard": {
                "capabilities": None,
                "rgb_overlay_supported": False,
                "rgb_overlay_enabled": False,
                "active_layer": self._active_layer,
                "active_layer_overlay_enabled": False,
            },
            "lighting": {
                "rgb_matrix": None,
                "brightness_mode": self._brightness_mode,
                "max_pwm": max_pwm,
                "hsv_max_pwm": RGB_MATRIX_MAX_VAL,
                "max_power_budget_pct": self._max_power_budget_pct,
                "master_gain": round(self.compositor.master_gain, 3),
                "estimated_power_pct": est_power,
                "power_report": self.compositor.compose()[1].to_dict(),
            },
            "hardware": {
                "led_count": LED_COUNT,
                "key_count": KEY_LED_COUNT,
                "underglow_count": UNDERGLOW_LED_COUNT,
            },
            "modules": self.get_modules_status(),
        }

    def _ensure_client(self) -> CtrlV2XapClient:
        if self._client is None:
            client = self._client_factory()
            client.connect()
            self._client = client
        return self._client

    def refresh_status(self, *, sync_pixels: bool = False, emit_event: bool = False) -> dict[str, Any]:
        """Consulta estado HID/XAP de forma segura ante desconexiones o bootloader."""
        with self._lock:
            prev_connected = self._last_connected
            prev_boot = self._last_bootloader
            try:
                client = self._ensure_client()
                xap_ver = client.get_xap_version()
                qmk_ver = client.get_qmk_version()
                sec_status = client.get_secure_status()
                kb_caps = client.get_keyboard_capabilities()
                ov_supported = bool(kb_caps & (1 << 5))
                ov_enabled = client.get_rgb_overlay_enabled() if ov_supported else False
                layer_en = (
                    client.get_rgb_overlay_layer_enable(self._active_layer)
                    if ov_supported
                    else False
                )
                rgbm = client.get_rgb_matrix_config()

                if ov_supported and (sync_pixels or self._active_layer not in self._overlay_synced_layers):
                    synced = client.get_all_rgb_overlay_leds(self._active_layer)
                    self._overlay_cache[self._active_layer] = synced
                    self._overlay_synced_layers.add(self._active_layer)
                    if all(px.a == 0 for px in self.compositor.get_layer_pixels("base")):
                        self.compositor.set_layer_pixels("base", synced, enabled=True)

                iface_info = None
                try:
                    raw_iface = self._interface_probe(
                        self.config.drop_vid,
                        self.config.drop_pid,
                        0xFF51,
                        0x0058,
                    )
                    if raw_iface:
                        iface_info = {
                            "vid": f"0x{raw_iface['vid']:04X}",
                            "pid": f"0x{raw_iface['pid']:04X}",
                            "version": f"0x{raw_iface['version']:04X}",
                            "usage_page": f"0x{raw_iface['usage_page']:04X}",
                            "usage": f"0x{raw_iface['usage']:04X}",
                        }
                except OSError:
                    iface_info = None

                pixels = self._overlay_cache.get(self._active_layer, [])
                est_power = round(compute_frame_power_ratio(pixels) * 100.0, 1)
                max_pwm = 255 if self._brightness_mode == "BOOST" else RGB_MATRIX_MAX_VAL
                badge = "[BOOST]" if (ov_supported and ov_enabled and layer_en and self._brightness_mode == "BOOST") else (
                    "[ACTIVO]" if (ov_supported and ov_enabled and layer_en) else "[CONECTADO]"
                )
                status = {
                    "bridge_version": BRIDGE_VERSION,
                    "timestamp_utc": utc_now_iso(),
                    "connected": True,
                    "bootloader_present": False,
                    "status_badge": badge,
                    "interface": iface_info,
                    "xap": {"version": xap_ver, "secure_status": sec_status},
                    "qmk": {"version": qmk_ver},
                    "keyboard": {
                        "capabilities": f"0x{kb_caps:x}",
                        "rgb_overlay_supported": ov_supported,
                        "rgb_overlay_enabled": ov_enabled,
                        "active_layer": self._active_layer,
                        "active_layer_overlay_enabled": layer_en,
                    },
                    "lighting": {
                        "rgb_matrix": asdict(rgbm),
                        "brightness_mode": self._brightness_mode,
                        "max_pwm": max_pwm,
                        "hsv_max_pwm": RGB_MATRIX_MAX_VAL,
                        "max_power_budget_pct": self._max_power_budget_pct,
                        "master_gain": round(self.compositor.master_gain, 3),
                        "estimated_power_pct": est_power,
                        "power_report": self.compositor.compose()[1].to_dict(),
                    },
                    "hardware": {
                        "led_count": LED_COUNT,
                        "key_count": KEY_LED_COUNT,
                        "underglow_count": UNDERGLOW_LED_COUNT,
                    },
                    "modules": self.get_modules_status(),
                }
                self._status_cache = status
                self._last_connected = True
                self._last_bootloader = False

                if prev_connected is False or prev_connected is None:
                    self.append_log(
                        "INFO",
                        "HID",
                        f"Drop CTRL v2 conectado (QMK {qmk_ver}, XAP {xap_ver}, Overlay={'SI' if ov_supported else 'NO'})",
                    )
                    emit_event = True
                if emit_event:
                    self.bus.publish("status", status)
                return status

            except (XapDeviceNotFoundError, XapDisconnectedError, XapHidError, OSError) as exc:
                self._drop_client()
                boot = False
                try:
                    ifaces = self._all_interfaces_probe(self.config.drop_vid)
                    boot = any(i.get("pid") == self.config.drop_boot_pid for i in ifaces)
                except OSError:
                    boot = False

                status = self._build_disconnected_status(boot)
                self._status_cache = status
                self._last_connected = False
                self._last_bootloader = boot

                if prev_connected is True or (prev_connected is None) or (prev_boot != boot):
                    kind = "Bootloader TinyUF2 detectado" if boot else f"Teclado desconectado ({exc})"
                    self.append_log("WARN", "HID", kind)
                    emit_event = True
                if emit_event:
                    self.bus.publish("status", status)
                return status

    def get_status(self, *, force_refresh: bool = False) -> dict[str, Any]:
        with self._lock:
            if force_refresh or self._last_connected is None:
                return self.refresh_status(sync_pixels=force_refresh)
            snap = dict(self._status_cache)
            snap["timestamp_utc"] = utc_now_iso()
            snap["modules"] = self.get_modules_status()
            return snap

    def get_overlay_payload(self, layer: int = 0) -> dict[str, Any]:
        validate_layer(layer)
        with self._lock:
            status = self.refresh_status(sync_pixels=layer not in self._overlay_synced_layers)
            if status["connected"] and status["keyboard"]["rgb_overlay_supported"]:
                client = self._ensure_client()
                pixels = client.get_all_rgb_overlay_leds(layer)
                ov_en = client.get_rgb_overlay_enabled()
                layer_en = client.get_rgb_overlay_layer_enable(layer)
                self._overlay_cache[layer] = pixels
                self._overlay_synced_layers.add(layer)
            else:
                pixels = self._overlay_cache.get(
                    layer, [RgbaPixel.transparent() for _ in range(LED_COUNT)]
                )
                ov_en = False
                layer_en = False

            return {
                "layer": layer,
                "connected": status["connected"],
                "overlay_enabled": ov_en,
                "layer_enable": layer_en,
                "estimated_power_pct": round(compute_frame_power_ratio(pixels) * 100.0, 1),
                "pixels": [[px.r, px.g, px.b, px.a] for px in pixels],
            }

    def apply_overlay(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Aplica cambios RGBA en RAM por lotes de 57 B respetando presupuesto USB."""
        layer = validate_layer(int(payload.get("layer", 0)))
        mode = str(payload.get("brightness_mode", self._brightness_mode)).upper()
        if mode not in {"ESTANDAR", "BOOST"}:
            raise ValueError(f"brightness_mode invalido: {mode}")
        budget_pct = int(payload.get("budget_pct", self._max_power_budget_pct))
        if not 10 <= budget_pct <= 100:
            raise ValueError(f"budget_pct fuera de rango [10..100]: {budget_pct}")
        auto_enable = bool(payload.get("auto_enable", True))
        clear_others = bool(payload.get("clear_others", False))

        with self._lock:
            client = self._ensure_client()
            if not client.supports_rgb_overlay():
                raise XapHidError("El firmware conectado no soporta RGBOverlay (requiere 1.1.0).")

            if self._pre_edit_snapshot is None:
                self._pre_edit_snapshot = client.snapshot_overlay((layer,))

            current = self._overlay_cache.get(layer)
            if current is None or layer not in self._overlay_synced_layers:
                current = client.get_all_rgb_overlay_leds(layer)
                self._overlay_cache[layer] = current
                self._overlay_synced_layers.add(layer)

            base = (
                [RgbaPixel.transparent() for _ in range(LED_COUNT)]
                if clear_others
                else list(current)
            )

            if "pixels" in payload:
                raw_pixels = payload["pixels"]
                if not isinstance(raw_pixels, list) or len(raw_pixels) != LED_COUNT:
                    raise ValueError(f"pixels debe ser una lista de longitud {LED_COUNT}")
                target = [parse_color_input(item) for item in raw_pixels]
            elif "updates" in payload:
                target = list(base)
                raw_updates = payload["updates"]
                items = raw_updates.items() if isinstance(raw_updates, dict) else raw_updates
                for entry in items:
                    if isinstance(raw_updates, dict):
                        idx, raw_color = int(entry[0]), entry[1]
                    else:
                        idx, raw_color = int(entry[0]), entry[1:]
                        if len(raw_color) == 1:
                            raw_color = raw_color[0]
                    validate_led_index(idx)
                    target[idx] = parse_color_input(raw_color)
            elif "led" in payload and "color" in payload:
                target = list(base)
                idx = validate_led_index(int(payload["led"]))
                target[idx] = parse_color_input(payload["color"])
            else:
                preset = str(payload.get("preset", "diagnostic"))
                zone = str(payload.get("zone", "all"))
                raw_color = payload.get("color")
                parsed_color = parse_color_input(raw_color) if raw_color is not None else None
                target = build_diagnostic_frame(
                    preset=preset,
                    color=parsed_color,
                    zone=zone,
                    base=base,
                )

            self.compositor.set_brightness_controls(
                brightness_mode=mode,
                max_power_budget_pct=budget_pct,
                master_gain=float(payload["master_gain"]) if "master_gain" in payload else None,
            )
            self.compositor.set_layer_pixels("base", target, enabled=True)
            scaled, report = self.compositor.compose()
            tx_packets = client.set_overlay_frame(
                layer,
                scaled,
                previous=current,
                auto_enable=auto_enable,
            )

            self._active_layer = layer
            self._brightness_mode = mode
            self._max_power_budget_pct = budget_pct
            self._overlay_cache[layer] = scaled

            est_power = round(report.final_power_pct, 1)
            status = self.refresh_status(sync_pixels=False, emit_event=True)
            overlay_payload = {
                "layer": layer,
                "tx_packets": tx_packets,
                "brightness_mode": mode,
                "scale_factor": round(report.scale_factor, 4),
                "estimated_power_pct": est_power,
                "power_report": report.to_dict(),
                "overlay_enabled": status["keyboard"]["rgb_overlay_enabled"],
                "layer_enable": status["keyboard"]["active_layer_overlay_enabled"],
                "pixels": [[px.r, px.g, px.b, px.a] for px in scaled],
            }
            self.bus.publish("overlay_updated", overlay_payload)
            self.append_log(
                "INFO",
                "OVERLAY",
                f"Aplicado en RAM capa={layer} | tramas={tx_packets} | modo={mode} | est={est_power:.1f}%",
            )
            return overlay_payload

    def stop_overlay(self, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        """Restaura snapshot pre-edicion en RAM o apaga capa overlay sin tocar EEPROM."""
        opts = payload or {}
        layer = validate_layer(int(opts.get("layer", self._active_layer)))
        clear_pixels = bool(opts.get("clear", False))

        with self._lock:
            client = self._ensure_client()
            if self._pre_edit_snapshot is not None and not clear_pixels:
                client.restore_overlay(self._pre_edit_snapshot)
                restored_pixels = self._pre_edit_snapshot.pixels_by_layer.get(
                    layer, [RgbaPixel.transparent() for _ in range(LED_COUNT)]
                )
                self._overlay_cache[layer] = list(restored_pixels)
                self._pre_edit_snapshot = None
                action = "restored_snapshot"
            else:
                if clear_pixels:
                    client.clear_rgb_overlay_layer(layer)
                    self._overlay_cache[layer] = [RgbaPixel.transparent() for _ in range(LED_COUNT)]
                client.set_rgb_overlay_layer_enable(layer, False)
                action = "layer_disabled"

            self.compositor.set_layer_pixels("base", self._overlay_cache[layer], enabled=True)
            status = self.refresh_status(sync_pixels=False, emit_event=True)
            pixels = self._overlay_cache.get(
                layer, [RgbaPixel.transparent() for _ in range(LED_COUNT)]
            )
            result = {
                "action": action,
                "layer": layer,
                "overlay_enabled": status["keyboard"]["rgb_overlay_enabled"],
                "layer_enable": status["keyboard"]["active_layer_overlay_enabled"],
                "pixels": [[px.r, px.g, px.b, px.a] for px in pixels],
            }
            self.bus.publish("overlay_stopped", result)
            self.append_log("INFO", "OVERLAY", f"Overlay detenido en RAM ({action}, capa={layer})")
            return result

    def set_matrix_ram(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Actualiza RGB Matrix global (`0x06.0x04.0x04`) en RAM (`confirm_eeprom` opcional)."""
        persist = bool(payload.get("confirm_eeprom", False))
        with self._lock:
            client = self._ensure_client()
            current = client.get_rgb_matrix_config()
            updated = RgbMatrixConfig(
                enable=bool(payload.get("enable", current.enable)),
                mode=int(payload.get("mode", current.mode)),
                hue=int(payload.get("hue", current.hue)),
                sat=int(payload.get("sat", current.sat)),
                val=min(RGB_MATRIX_MAX_VAL, max(0, int(payload.get("val", current.val)))),
                speed=int(payload.get("speed", current.speed)),
                flags=int(payload.get("flags", current.flags)),
            )
            client.set_rgb_matrix_config(updated, persist=persist)
            status = self.refresh_status(sync_pixels=False, emit_event=True)
            self.append_log(
                "WARN" if persist else "INFO",
                "MATRIX",
                f"RGB Matrix {'EEPROM' if persist else 'RAM'}: enable={updated.enable} mode={updated.mode} val={updated.val}",
            )
            return status["lighting"]["rgb_matrix"]

    def get_compositor_payload(self) -> dict[str, Any]:
        """Estado actual del compositor multicapa RGBA, energia USB y presets."""
        with self._lock:
            composed, report = self.compositor.compose()
            base_pixels = self.compositor.get_layer_pixels("base")
            return {
                "active_layer": self._active_layer,
                "layers": self.compositor.describe_layers(),
                "power_report": report.to_dict(),
                "pixels": [[px.r, px.g, px.b, px.a] for px in composed],
                "base_pixels": [[px.r, px.g, px.b, px.a] for px in base_pixels],
                "presets": list_lighting_presets(self.profiles_dir),
            }

    def update_brightness(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Actualiza modo ESTANDAR/BOOST, presupuesto USB y ganancia maestra en RAM."""
        mode = payload.get("brightness_mode")
        budget = payload.get("max_power_budget_pct", payload.get("budget_pct"))
        gain = payload.get("master_gain")
        apply_now = bool(payload.get("apply_now", True))
        auto_enable = bool(payload.get("auto_enable", False))

        with self._lock:
            self.compositor.set_brightness_controls(
                brightness_mode=str(mode) if mode is not None else None,
                max_power_budget_pct=int(budget) if budget is not None else None,
                master_gain=float(gain) if gain is not None else None,
            )
            self._brightness_mode = self.compositor.brightness_mode
            self._max_power_budget_pct = self.compositor.max_power_budget_pct

            composed, report = self.compositor.compose()
            tx_packets = 0
            if apply_now and self._last_connected:
                client = self._ensure_client()
                if client.supports_rgb_overlay():
                    layer_active = client.get_rgb_overlay_layer_enable(self._active_layer)
                    has_lit = any(px.a > 0 for px in self.compositor.get_layer_pixels("base"))
                    if layer_active or auto_enable or has_lit:
                        if self._pre_edit_snapshot is None and (layer_active or auto_enable):
                            self._pre_edit_snapshot = client.snapshot_overlay((self._active_layer,))
                        current = self._overlay_cache.get(self._active_layer)
                        tx_packets = client.set_overlay_frame(
                            self._active_layer,
                            composed,
                            previous=current,
                            auto_enable=layer_active or auto_enable,
                        )
                        self._overlay_cache[self._active_layer] = composed

            status = self.refresh_status(sync_pixels=False, emit_event=True)
            result = {
                "tx_packets": tx_packets,
                "power_report": report.to_dict(),
                "pixels": [[px.r, px.g, px.b, px.a] for px in composed],
                "lighting": status["lighting"],
            }
            self.bus.publish("overlay_updated", result)
            self.append_log(
                "INFO",
                "BRILLO",
                f"Modo={report.brightness_mode} | presupuesto={report.max_power_budget_pct}% | "
                f"gain={report.master_gain:.2f} | max_pwm={report.max_channel_pwm} | est={report.final_power_pct:.1f}%",
            )
            return result

    def list_presets(self) -> dict[str, Any]:
        return list_lighting_presets(self.profiles_dir)

    def save_preset(self, payload: dict[str, Any]) -> dict[str, Any]:
        name = str(payload.get("name", "")).strip()
        if not name:
            raise ValueError("Falta 'name' para guardar el preset.")
        with self._lock:
            if "pixels" in payload:
                raw_pixels = payload["pixels"]
                if not isinstance(raw_pixels, list) or len(raw_pixels) != LED_COUNT:
                    raise ValueError(f"pixels debe tener {LED_COUNT} elementos")
                pixels = [parse_color_input(item) for item in raw_pixels]
            else:
                pixels = self.compositor.get_layer_pixels("base")

            saved_path = save_lighting_preset(
                name,
                pixels,
                brightness_mode=str(payload.get("brightness_mode", self._brightness_mode)),
                max_power_budget_pct=int(payload.get("max_power_budget_pct", self._max_power_budget_pct)),
                master_gain=float(payload.get("master_gain", self.compositor.master_gain)),
                profiles_dir=self.profiles_dir,
            )
            self.append_log("INFO", "PRESET", f"Preset guardado en {saved_path.name}")
            return {
                "id": saved_path.stem,
                "file": saved_path.name,
                "presets": list_lighting_presets(self.profiles_dir),
            }

    def load_preset(self, payload: dict[str, Any]) -> dict[str, Any]:
        preset_id = str(payload.get("id", "")).strip()
        if not preset_id:
            raise ValueError("Falta 'id' de preset a cargar.")
        loaded = load_lighting_preset(preset_id, profiles_dir=self.profiles_dir)
        apply_body: dict[str, Any] = {
            "layer": int(payload.get("layer", self._active_layer)),
            "pixels": [[px.r, px.g, px.b, px.a] for px in loaded["pixels"]],
            "brightness_mode": loaded["brightness_mode"],
            "auto_enable": bool(payload.get("auto_enable", True)),
        }
        if loaded["max_power_budget_pct"] is not None:
            apply_body["budget_pct"] = int(loaded["max_power_budget_pct"])
        if loaded["master_gain"] is not None:
            apply_body["master_gain"] = float(loaded["master_gain"])

        result = self.apply_overlay(apply_body)
        result["preset_id"] = loaded["id"]
        result["preset_title"] = loaded["title"]
        return result

    def commit_overlay_eeprom(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Persiste manualmente RGBOverlay (3817 B) en EEPROM solo bajo confirmacion explicita."""
        if payload.get("confirm") is not True:
            raise ValueError("Se requiere confirm=true explicito para escribir en EEPROM.")
        with self._lock:
            client = self._ensure_client()
            if not client.supports_rgb_overlay():
                raise XapHidError("Firmware sin soporte SaveRGBOverlay (requiere 1.1.0).")
            client.save_rgb_overlay()
            if payload.get("persist_matrix") is True:
                cfg = client.get_rgb_matrix_config()
                client.set_rgb_matrix_config(cfg, persist=True)
            self.append_log(
                "WARN",
                "EEPROM",
                "Guardado manual ejecutado: RGBOverlay persistido en memoria EEPROM (3817 B).",
            )
            return {
                "committed": True,
                "bytes_written": 3817,
                "timestamp_utc": utc_now_iso(),
            }


class CtrlBridgeServer(ThreadingHTTPServer):
    """Servidor ThreadingHTTPServer en loopback con bus SSE y poller HID."""

    daemon_threads = True
    allow_reuse_address = True

    def __init__(
        self,
        state: BridgeState,
        *,
        host: str | None = None,
        port: int | None = None,
        auth_token: str | None = None,
        poll_interval_s: float = 2.0,
    ) -> None:
        self.state = state
        self.auth_token = read_local_notify_token() if auth_token is None else auth_token
        self.poll_interval_s = poll_interval_s
        self._stop_event = threading.Event()
        self._poller_thread: threading.Thread | None = None

        bind_host = host if host is not None else state.config.host
        bind_port = port if port is not None else state.config.port
        super().__init__((bind_host, bind_port), BridgeRequestHandler)

    def start_background_poller(self) -> None:
        if self.poll_interval_s <= 0 or self._poller_thread is not None:
            return
        self._stop_event.clear()
        self._poller_thread = threading.Thread(
            target=self._poll_loop, name="ctrl-hid-poller", daemon=True
        )
        self._poller_thread.start()

    def _poll_loop(self) -> None:
        self.state.refresh_status(sync_pixels=True, emit_event=False)
        while not self._stop_event.wait(self.poll_interval_s):
            self.state.refresh_status(sync_pixels=False, emit_event=False)

    def server_close(self) -> None:
        self._stop_event.set()
        if self._poller_thread is not None:
            self._poller_thread.join(timeout=1.5)
            self._poller_thread = None
        self.state.close()
        super().server_close()


class BridgeRequestHandler(BaseHTTPRequestHandler):
    """Manejador HTTP/SSE estandar para UI estatica (`web/`) y API `/api/*`."""

    protocol_version = "HTTP/1.1"
    server: CtrlBridgeServer

    def log_message(self, format: str, *args: Any) -> None:
        # Evita ruido de stdout por cada recurso o poll de estado.
        return

    def _send_json(self, code: HTTPStatus, data: Any) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def _send_bytes(self, code: HTTPStatus, content_type: str, body: bytes) -> None:
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def _is_authorized_mutation(self) -> bool:
        expected = self.server.auth_token
        if not expected:
            return True
        auth = self.headers.get("Authorization", "")
        token = ""
        if auth.lower().startswith("bearer "):
            token = auth[7:].strip()
        elif self.headers.get("X-Ctrl-Token"):
            token = self.headers.get("X-Ctrl-Token", "").strip()
        return bool(token) and hmac.compare_digest(token, expected)

    def _read_json_body(self) -> dict[str, Any]:
        raw_len = self.headers.get("Content-Length", "0")
        length = int(raw_len)
        if length == 0:
            return {}
        if length < 0 or length > 262_144:
            raise ValueError("Cuerpo JSON fuera de limite")
        raw = self.rfile.read(length)
        if not raw.strip():
            return {}
        parsed = json.loads(raw.decode("utf-8"))
        if not isinstance(parsed, dict):
            raise ValueError("El cuerpo JSON debe ser un objeto")
        return parsed

    def _serve_static(self, req_path: str) -> None:
        rel = "index.html" if req_path in ("", "/") else req_path.lstrip("/")
        web_root = self.server.state.web_dir
        target = (web_root / rel).resolve()
        if not target.is_relative_to(web_root):
            self._send_json(HTTPStatus.FORBIDDEN, {"error": "Acceso denegado fuera de web/"})
            return
        if not target.is_file():
            self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Recurso no encontrado: /{rel}"})
            return

        ctype, _ = mimetypes.guess_type(str(target))
        if target.suffix == ".css":
            ctype = "text/css; charset=utf-8"
        elif target.suffix == ".js":
            ctype = "application/javascript; charset=utf-8"
        elif target.suffix in (".html", ".htm"):
            ctype = "text/html; charset=utf-8"
        elif not ctype:
            ctype = "application/octet-stream"

        self._send_bytes(HTTPStatus.OK, ctype, target.read_bytes())

    def _handle_sse(self) -> None:
        self.close_connection = True
        bus = self.server.state.bus
        sub_id, q = bus.subscribe()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Date", formatdate(usegmt=True))
        self.end_headers()

        last_keepalive = time.monotonic()
        try:
            initial = {
                "bridge_version": BRIDGE_VERSION,
                "status": self.server.state.get_status(force_refresh=False),
                "logs": self.server.state.get_logs(),
            }
            self._write_sse_frame(0, "hello", initial)
            while not self.server._stop_event.is_set():
                try:
                    envelope = q.get(timeout=0.4)
                    self._write_sse_frame(envelope["id"], envelope["event"], envelope["data"])
                    last_keepalive = time.monotonic()
                except queue.Empty:
                    if time.monotonic() - last_keepalive >= 10.0:
                        self.wfile.write(b": keepalive\n\n")
                        self.wfile.flush()
                        last_keepalive = time.monotonic()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            pass
        finally:
            bus.unsubscribe(sub_id)

    def _write_sse_frame(self, event_id: int, event_name: str, data: Any) -> None:
        payload = json.dumps(data, ensure_ascii=False)
        frame = f"id: {event_id}\nevent: {event_name}\ndata: {payload}\n\n".encode("utf-8")
        self.wfile.write(frame)
        self.wfile.flush()

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        route = parsed.path
        params = parse_qs(parsed.query)

        if route == "/api/health":
            st = self.server.state.get_status(force_refresh=False)
            self._send_json(
                HTTPStatus.OK,
                {
                    "status": "ok",
                    "bridge_version": BRIDGE_VERSION,
                    "connected": st["connected"],
                    "timestamp_utc": utc_now_iso(),
                },
            )
            return

        if route == "/api/status":
            refresh = params.get("refresh", ["0"])[0] in ("1", "true", "yes")
            self._send_json(HTTPStatus.OK, self.server.state.get_status(force_refresh=refresh))
            return

        if route == "/api/layout":
            self._send_json(HTTPStatus.OK, self.server.state.get_layout_payload())
            return

        if route == "/api/logs":
            self._send_json(HTTPStatus.OK, {"logs": self.server.state.get_logs()})
            return

        if route == "/api/overlay":
            try:
                layer = int(params.get("layer", ["0"])[0])
                data = self.server.state.get_overlay_payload(layer=layer)
                self._send_json(HTTPStatus.OK, data)
            except ValueError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            return

        if route == "/api/compositor":
            self._send_json(HTTPStatus.OK, self.server.state.get_compositor_payload())
            return

        if route == "/api/presets":
            self._send_json(HTTPStatus.OK, self.server.state.list_presets())
            return

        if route == "/api/events":
            self._handle_sse()
            return

        self._serve_static(route)

    def do_POST(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        route = parsed.path

        if not self._is_authorized_mutation():
            self._send_json(
                HTTPStatus.UNAUTHORIZED,
                {"error": "Token requerido en Authorization: Bearer o X-Ctrl-Token"},
            )
            return

        try:
            body = self._read_json_body()
        except (ValueError, json.JSONDecodeError) as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": f"JSON invalido: {exc}"})
            return

        try:
            if route == "/api/overlay/apply":
                result = self.server.state.apply_overlay(body)
                self._send_json(HTTPStatus.OK, result)
                return

            if route == "/api/overlay/stop":
                result = self.server.state.stop_overlay(body)
                self._send_json(HTTPStatus.OK, result)
                return

            if route == "/api/overlay/commit":
                result = self.server.state.commit_overlay_eeprom(body)
                self._send_json(HTTPStatus.OK, result)
                return

            if route == "/api/brightness":
                result = self.server.state.update_brightness(body)
                self._send_json(HTTPStatus.OK, result)
                return

            if route == "/api/presets/save":
                result = self.server.state.save_preset(body)
                self._send_json(HTTPStatus.OK, result)
                return

            if route == "/api/presets/load":
                result = self.server.state.load_preset(body)
                self._send_json(HTTPStatus.OK, result)
                return

            if route == "/api/matrix":
                result = self.server.state.set_matrix_ram(body)
                self._send_json(HTTPStatus.OK, result)
                return

            self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Endpoint POST desconocido: {route}"})
        except (XapDeviceNotFoundError, XapDisconnectedError) as exc:
            self._send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"error": str(exc)})
        except (ValueError, XapHidError) as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})


def run_server(
    *,
    host: str | None = None,
    port: int | None = None,
    poll_interval_s: float = 2.0,
) -> None:
    cfg = load_config()
    bind_host = host or cfg.host
    bind_port = port if port is not None else cfg.port
    if bind_host not in ("127.0.0.1", "localhost", "::1"):
        print(f"[ADVERTENCIA] Host no loopback configurado ({bind_host}); se recomienda 127.0.0.1.")

    state = BridgeState(config=cfg)
    server = CtrlBridgeServer(state, host=bind_host, port=bind_port, poll_interval_s=poll_interval_s)
    server.start_background_poller()
    print(f"[CTRL-STUDIO] Puente HTTP/SSE activo en http://{bind_host}:{server.server_port}/")
    try:
        server.serve_forever(poll_interval=0.25)
    except KeyboardInterrupt:
        print("\n[CTRL-STUDIO] Cerrando servidor de forma segura...")
    finally:
        server.server_close()


def main() -> int:
    parser = argparse.ArgumentParser(description="Puente local HTTP/SSE para Drop CTRL v2")
    parser.add_argument("--host", default=None, help="Host loopback de escucha (default: .env o 127.0.0.1)")
    parser.add_argument("--port", type=int, default=None, help="Puerto TCP local (default: .env o 18432)")
    parser.add_argument("--poll", type=float, default=2.0, help="Segundos entre sondeos USB (0 desactiva)")
    args = parser.parse_args()
    run_server(host=args.host, port=args.port, poll_interval_s=args.poll)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
