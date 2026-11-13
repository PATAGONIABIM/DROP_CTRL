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
import subprocess
import sys
import threading
import time
from typing import Any, Callable
from urllib.parse import parse_qs, urlparse
import webbrowser

from src.compositor import (
    DEFAULT_LAYER_PRIORITIES,
    PROFILES_DIR,
    FrameCompositor,
    apply_brightness_and_budget,
    list_lighting_presets,
    load_lighting_preset,
    save_lighting_preset,
)
from src.monitors.process_monitor import (
    ActionDialogInfo,
    AlertEvent,
    ProcessAlertRule,
    ProcessMonitor,
    RunningProcessInfo,
    SEVERITY_DEFAULT_COLORS,
    VALID_SEVERITIES,
    enumerate_action_dialogs_win32,
    enumerate_running_processes_win32,
    load_process_alerts_store,
    query_process_exit_code_win32,
    save_process_alerts_store,
)
from src.monitors.usb_watcher import UsbDeviceWatcher
from src.monitors.window_monitor import (
    ForegroundWindowInfo,
    WindowMonitor,
    WindowRule,
    enumerate_open_windows_win32,
    load_window_profiles_store,
    save_window_profiles_store,
    select_matching_rule,
)
from src.monitors.whatsapp_monitor import (
    WhatsappMonitor,
    WhatsappMonitorConfig,
    WhatsappNotificationSnapshot,
    get_wpn_database_path,
    is_whatsapp_window,
    list_whatsapp_handlers_sqlite_ro,
    load_whatsapp_config_store,
    save_whatsapp_config_store,
)
from src.config import (
    PROJECT_ROOT,
    AppConfig,
    load_config,
    parse_env_file,
)
from src.xap_hid import (
    HARDWARE_LAYER_NAMES,
    KEY_LED_COUNT,
    LED_COUNT,
    LED_REGIONS,
    OVERLAY_LAYER_COUNT,
    RGB_MATRIX_MAX_VAL,
    UNDERGLOW_LED_COUNT,
    CtrlV2XapClient,
    OverlaySnapshot,
    RgbLayerConfig,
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
SYSTEM_SETTINGS_FILENAME = "system_settings.local.json"


def load_system_settings_store(profiles_dir: Path | None = None) -> dict[str, Any]:
    """Carga preferencias locales de bandeja/sistema (archivo gitignorado)."""
    root = (profiles_dir or PROFILES_DIR).resolve()
    target = (root / SYSTEM_SETTINGS_FILENAME).resolve()
    settings: dict[str, Any] = {"tray_enabled": True}
    if target.is_file():
        try:
            raw = json.loads(target.read_text(encoding="utf-8"))
            if isinstance(raw, dict) and "tray_enabled" in raw:
                settings["tray_enabled"] = bool(raw["tray_enabled"])
        except (OSError, json.JSONDecodeError):
            pass
    return settings


def save_system_settings_store(
    settings: dict[str, Any],
    profiles_dir: Path | None = None,
) -> Path:
    root = (profiles_dir or PROFILES_DIR).resolve()
    root.mkdir(parents=True, exist_ok=True)
    target = (root / SYSTEM_SETTINGS_FILENAME).resolve()
    payload = {
        "schema": "ctrl_studio_system_v1",
        "tray_enabled": bool(settings.get("tray_enabled", True)),
    }
    target.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return target


def default_autostart_provider(action: str) -> dict[str, Any]:
    """Consulta, instala o desinstala el autoarranque silencioso mediante install_autostart.ps1."""
    normalized = str(action or "status").strip().lower()
    action_map = {"status": "Status", "install": "Install", "uninstall": "Uninstall"}
    if normalized not in action_map:
        raise ValueError(f"Accion de autoarranque invalida: {action}")
    if sys.platform != "win32":
        return {"installed": False, "method": "Shortcut", "supported": False}
    script_path = (PROJECT_ROOT / "scripts" / "install_autostart.ps1").resolve()
    if not script_path.is_file():
        raise ValueError(f"Script no encontrado: {script_path}")
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    proc = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(script_path),
            "-Action",
            action_map[normalized],
            "-Method",
            "Shortcut",
            "-Json",
        ],
        capture_output=True,
        text=True,
        timeout=12.0,
        creationflags=flags,
    )
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or f"codigo {proc.returncode}").strip()
        raise ValueError(f"Error configurando autoarranque Windows: {err}")
    parsed = json.loads(proc.stdout)
    return {
        "installed": bool(parsed.get("installed", False)),
        "method": str(parsed.get("method", "Shortcut")),
        "shortcut_path": str(parsed.get("shortcut_path", "")),
        "supported": True,
    }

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
        foreground_provider: Callable[[], ForegroundWindowInfo | None] | None = None,
        open_windows_provider: Callable[[int], list[dict[str, Any]]] | None = None,
        processes_provider: Callable[[int], list[RunningProcessInfo]] | None = None,
        dialogs_provider: Callable[[int], list[ActionDialogInfo]] | None = None,
        exit_code_provider: Callable[[int], tuple[bool, int | None]] | None = None,
        whatsapp_winrt_provider: Callable[[str, bool], WhatsappNotificationSnapshot] | None = None,
        whatsapp_sqlite_provider: Callable[[str, bool], WhatsappNotificationSnapshot] | None = None,
        whatsapp_handlers_provider: Callable[[], list[dict[str, Any]]] | None = None,
        autostart_provider: Callable[[str], dict[str, Any]] | None = None,
        tray_controller: Any | None = None,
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
        self._open_windows_provider = open_windows_provider or enumerate_open_windows_win32
        self._processes_provider = processes_provider or enumerate_running_processes_win32
        self._dialogs_provider = dialogs_provider or enumerate_action_dialogs_win32
        self._exit_code_provider = exit_code_provider or query_process_exit_code_win32
        self._whatsapp_handlers_provider = (
            whatsapp_handlers_provider or list_whatsapp_handlers_sqlite_ro
        )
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
            l: [RgbaPixel.transparent() for _ in range(LED_COUNT)]
            for l in range(OVERLAY_LAYER_COUNT)
        }
        self._overlay_layer_enables: dict[int, bool] = {
            l: False for l in range(OVERLAY_LAYER_COUNT)
        }
        self._rgb_layers_cache: dict[int, RgbLayerConfig] = {}
        self._keymap_cache: dict[int, list[dict[str, Any]]] = {}
        self._overlay_synced_layers: set[int] = set()
        self._pre_edit_snapshot: OverlaySnapshot | None = None
        self._logs: deque[dict[str, str]] = deque(maxlen=200)

        profile_cfg, initial_rules = load_window_profiles_store(self.profiles_dir)
        self._window_auto_enabled: bool = bool(profile_cfg.get("auto_enabled", False))
        self._window_rules: list[WindowRule] = list(initial_rules)
        self._active_rule_id: str | None = None
        self._current_window: ForegroundWindowInfo | None = None
        self._window_monitor = WindowMonitor(
            self._on_window_changed,
            foreground_provider=foreground_provider,
            poll_interval_s=0.35,
        )

        alerts_cfg, initial_alert_rules = load_process_alerts_store(self.profiles_dir)
        self._alerts_auto_enabled: bool = bool(alerts_cfg.get("auto_enabled", False))
        self._alert_rules: list[ProcessAlertRule] = list(initial_alert_rules)
        self._active_alert: AlertEvent | None = None
        self._alert_history: deque[AlertEvent] = deque(maxlen=60)
        self._process_monitor = ProcessMonitor(
            self._on_process_alert,
            on_expired=self._on_alert_expired,
            processes_provider=self._processes_provider,
            dialogs_provider=self._dialogs_provider,
            exit_code_provider=self._exit_code_provider,
            poll_interval_s=1.0,
        )

        self._whatsapp_config: WhatsappMonitorConfig = load_whatsapp_config_store(
            self.profiles_dir,
            default_aumid=self.config.whatsapp_aumid,
            default_poll_s=self.config.whatsapp_poll_seconds,
        )
        self._whatsapp_monitor = WhatsappMonitor(
            self._on_whatsapp_state_change,
            winrt_provider=whatsapp_winrt_provider,
            sqlite_provider=whatsapp_sqlite_provider,
        )
        self._whatsapp_require_device: bool = False
        self._whatsapp_preview_config: WhatsappMonitorConfig | None = None
        self._last_whatsapp_sync: dict[str, Any] = {"tx_packets": 0}

        self._last_connected: bool | None = None
        self._last_bootloader: bool | None = None
        self._reconnect_count: int = 0
        self._disconnect_count: int = 0
        self._last_connected_utc: str | None = None
        self._last_disconnected_utc: str | None = None
        self._last_reconnect_utc: str | None = None
        self._last_reconnect_tx_packets: int = 0
        self._session_ram_layers: set[int] = set()
        self._usb_watcher = UsbDeviceWatcher(self._on_usb_device_change)

        self._autostart_provider = autostart_provider or default_autostart_provider
        self._tray_controller = tray_controller
        self._tray_cli_disabled: bool = False
        sys_settings = load_system_settings_store(self.profiles_dir)
        self._tray_enabled: bool = bool(sys_settings.get("tray_enabled", True))
        self._autostart_cache: dict[str, Any] | None = None

        self._status_cache: dict[str, Any] = self._build_disconnected_status(False)

        self.append_log(
            "INFO",
            "BRIDGE",
            f"Puente HTTP/SSE inicializado en http://{self.config.host}:{self.config.port}",
        )

    def start_window_monitor(self) -> None:
        self._window_monitor.start()

    def stop_window_monitor(self) -> None:
        self._window_monitor.stop()

    def start_process_monitor(self) -> None:
        self._process_monitor.start(
            lambda: (self._alerts_auto_enabled, list(self._alert_rules), self._active_alert)
        )

    def stop_process_monitor(self) -> None:
        self._process_monitor.stop()

    def start_whatsapp_monitor(self) -> None:
        self._whatsapp_monitor.start(lambda: self._whatsapp_config)

    def stop_whatsapp_monitor(self) -> None:
        self._whatsapp_monitor.stop()

    def start_usb_watcher(self) -> None:
        self._usb_watcher.start()

    def stop_usb_watcher(self) -> None:
        self._usb_watcher.stop()

    def _on_usb_device_change(self, event_code: int) -> None:
        with self._lock:
            was_connected = self._last_connected
            if was_connected is True:
                # Valida si el enlace actual sigue vivo o cayo; solo fuerza drop si falla refresh.
                st = self.refresh_status(sync_pixels=False, emit_event=True)
                if not st.get("connected"):
                    return
            self.refresh_status(sync_pixels=(was_connected is not True), emit_event=True)

    def _usb_summary(self) -> dict[str, Any]:
        return {
            "reconnect_count": self._reconnect_count,
            "disconnect_count": self._disconnect_count,
            "last_connected_utc": self._last_connected_utc,
            "last_disconnected_utc": self._last_disconnected_utc,
            "last_reconnect_utc": self._last_reconnect_utc,
            "last_reconnect_tx_packets": self._last_reconnect_tx_packets,
            "watcher_running": self._usb_watcher.is_running,
        }

    def close(self) -> None:
        self.stop_usb_watcher()
        self.stop_window_monitor()
        self.stop_process_monitor()
        self.stop_whatsapp_monitor()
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
        self._rgb_layers_cache.clear()
        self._keymap_cache.clear()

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

    def _profiles_summary(self) -> dict[str, Any]:
        return {
            "auto_enabled": self._window_auto_enabled,
            "active_rule_id": self._active_rule_id,
            "rule_count": len(self._window_rules),
            "monitor_running": self._window_monitor.is_running,
            "current_window": self._current_window.to_dict() if self._current_window else None,
        }

    def set_tray_controller(self, controller: Any | None, *, cli_disabled: bool = False) -> None:
        with self._lock:
            self._tray_controller = controller
            self._tray_cli_disabled = bool(cli_disabled)

    def _query_autostart_info(self, *, refresh: bool = False) -> dict[str, Any]:
        if not refresh:
            if self._autostart_cache is not None and self._autostart_provider is not default_autostart_provider:
                return dict(self._autostart_cache)
            if self._autostart_provider is default_autostart_provider:
                if sys.platform != "win32":
                    return {"installed": False, "method": "Shortcut", "supported": False}
                appdata = os.environ.get("APPDATA", "")
                lnk_path = (
                    Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup" / "CTRL-Studio.lnk"
                    if appdata
                    else None
                )
                return {
                    "installed": bool(lnk_path and lnk_path.is_file()),
                    "method": "Shortcut",
                    "shortcut_path": str(lnk_path) if lnk_path else "",
                    "supported": True,
                }
        try:
            res = dict(self._autostart_provider("status"))
        except Exception as exc:
            res = {
                "installed": False,
                "method": "Shortcut",
                "supported": sys.platform == "win32",
                "error": str(exc),
            }
        self._autostart_cache = res
        return dict(res)

    def get_system_payload(self, *, refresh: bool = False) -> dict[str, Any]:
        with self._lock:
            auto = self._query_autostart_info(refresh=refresh)
            ctrl = self._tray_controller
            tray_visible = bool(getattr(ctrl, "is_visible", False)) if ctrl is not None else False
            tray_supported = (
                bool(ctrl.is_supported()) if (ctrl is not None and hasattr(ctrl, "is_supported")) else (sys.platform == "win32")
            )
            return {
                "autostart_installed": bool(auto.get("installed", False)),
                "autostart_method": str(auto.get("method", "Shortcut")),
                "autostart_supported": bool(auto.get("supported", sys.platform == "win32")),
                "shortcut_path": str(auto.get("shortcut_path", "")),
                "tray_supported": tray_supported,
                "tray_enabled": self._tray_enabled and not self._tray_cli_disabled,
                "tray_visible": tray_visible,
                "tray_disabled_by_cli": self._tray_cli_disabled,
                "bridge_url": f"http://{self.config.host}:{self.config.port}/",
            }

    def update_system_settings(self, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        """Habilita o deshabilita el autoarranque Windows y el icono de bandeja sin cerrar el puente."""
        opts = payload or {}
        if not isinstance(opts, dict):
            raise ValueError("Payload de sistema debe ser un objeto JSON.")

        controller_to_start = None
        controller_to_stop = None
        log_messages: list[str] = []

        with self._lock:
            if "autostart" in opts:
                want_auto = bool(opts["autostart"])
                res = dict(self._autostart_provider("install" if want_auto else "uninstall"))
                self._autostart_cache = res
                actual = bool(res.get("installed", want_auto))
                log_messages.append(
                    f"Autoarranque silencioso Windows {'ACTIVADO' if actual else 'DESACTIVADO'}"
                )

            want_tray: bool | None = None
            if opts.get("hide_tray") is True:
                want_tray = False
            elif "tray_enabled" in opts:
                want_tray = bool(opts["tray_enabled"])

            if want_tray is not None:
                self._tray_enabled = want_tray
                save_system_settings_store(
                    {"tray_enabled": self._tray_enabled},
                    profiles_dir=self.profiles_dir,
                )
                if self._tray_controller is not None and not self._tray_cli_disabled:
                    if want_tray:
                        controller_to_start = self._tray_controller
                    else:
                        controller_to_stop = self._tray_controller
                log_messages.append(
                    "Icono System Tray HABILITADO"
                    if want_tray
                    else "Icono System Tray OCULTADO (puente HTTP/RAM activo)"
                )

        if controller_to_stop is not None:
            controller_to_stop.stop()
        if controller_to_start is not None:
            controller_to_start.start()
            controller_to_start.notify_status_changed(self.get_status(force_refresh=False))

        for msg in log_messages:
            self.append_log("INFO", "SYSTEM", msg)

        snapshot = self.get_system_payload(refresh=False)
        self.bus.publish("system_updated", snapshot)
        self.bus.publish("status", self.get_status(force_refresh=False))
        return snapshot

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
            "profiles": self._profiles_summary(),
            "usb": self._usb_summary(),
            "system": self.get_system_payload(refresh=False),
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

    def _restore_ram_after_reconnect_locked(
        self,
        client: CtrlV2XapClient,
        *,
        ov_supported: bool,
    ) -> tuple[int, bool]:
        """Re-proyecta capas activas en RAM tras reconexion USB sin tocar EEPROM."""
        if not ov_supported:
            return 0, False

        tx_total = 0
        restored_l0 = False
        composed, _ = self.compositor.compose()
        has_lit_l0 = any(px.a > 0 for px in composed)
        if has_lit_l0:
            hw_l0 = client.get_all_rgb_overlay_leds(0)
            tx_total += client.set_overlay_frame(0, composed, previous=hw_l0, auto_enable=True)
            self._overlay_cache[0] = composed
            self._overlay_layer_enables[0] = True
            self._overlay_synced_layers.add(0)
            restored_l0 = True

        for lyr in sorted(self._session_ram_layers):
            if lyr <= 0 or not self._overlay_layer_enables.get(lyr):
                continue
            cached = self._overlay_cache.get(lyr)
            if not cached or not any(px.a > 0 for px in cached):
                continue
            hw_lyr = client.get_all_rgb_overlay_leds(lyr)
            tx_total += client.set_overlay_frame(lyr, cached, previous=hw_lyr, auto_enable=True)
            self._overlay_synced_layers.add(lyr)

        return tx_total, restored_l0

    def refresh_status(
        self,
        *,
        sync_pixels: bool = False,
        emit_event: bool = False,
        force_reconnect_resync: bool = False,
    ) -> dict[str, Any]:
        """Consulta estado HID/XAP de forma segura ante desconexiones, reconexion USB o bootloader."""
        with self._lock:
            prev_connected = self._last_connected
            prev_boot = self._last_bootloader
            just_reconnected = prev_connected is False
            try:
                client = self._ensure_client()
                xap_ver = client.get_xap_version()
                qmk_ver = client.get_qmk_version()
                sec_status = client.get_secure_status()
                kb_caps = client.get_keyboard_capabilities()
                ov_supported = bool(kb_caps & (1 << 5))

                resync_tx = 0
                restored_l0 = False
                if ov_supported and (just_reconnected or force_reconnect_resync):
                    resync_tx, restored_l0 = self._restore_ram_after_reconnect_locked(
                        client, ov_supported=ov_supported
                    )

                ov_enabled = client.get_rgb_overlay_enabled() if ov_supported else False
                layer_en = (
                    client.get_rgb_overlay_layer_enable(self._active_layer)
                    if ov_supported
                    else False
                )
                rgbm = client.get_rgb_matrix_config()

                if ov_supported:
                    self._overlay_layer_enables[self._active_layer] = layer_en
                    if not (restored_l0 and self._active_layer == 0):
                        if sync_pixels or self._active_layer not in self._overlay_synced_layers:
                            synced = client.get_all_rgb_overlay_leds(self._active_layer)
                            self._overlay_cache[self._active_layer] = synced
                            self._overlay_synced_layers.add(self._active_layer)
                            if self._active_layer == 0 and all(
                                px.a == 0 for px in self.compositor.get_layer_pixels("base")
                            ):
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

                self._last_connected_utc = utc_now_iso()
                if just_reconnected or force_reconnect_resync:
                    self._reconnect_count += 1
                    self._last_reconnect_utc = self._last_connected_utc
                    self._last_reconnect_tx_packets = resync_tx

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
                    "profiles": self._profiles_summary(),
                    "usb": self._usb_summary(),
                    "system": self.get_system_payload(refresh=False),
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

                if just_reconnected or force_reconnect_resync:
                    self.append_log(
                        "INFO",
                        "HID",
                        (
                            f"Reconexion USB automatica #{self._reconnect_count} "
                            f"(QMK {qmk_ver}, tramas RAM={resync_tx})"
                        ),
                    )
                    self.bus.publish(
                        "usb_reconnected",
                        {
                            "reconnect_count": self._reconnect_count,
                            "tx_packets": resync_tx,
                            "restored_ram": restored_l0,
                            "timestamp_utc": self._last_reconnect_utc,
                        },
                    )
                    if resync_tx > 0:
                        self.bus.publish(
                            "overlay_updated",
                            {
                                "layer": self._active_layer,
                                "tx_packets": resync_tx,
                                "overlay_enabled": ov_enabled,
                                "layer_enable": layer_en,
                                "pixels": [[px.r, px.g, px.b, px.a] for px in pixels],
                            },
                        )
                    emit_event = True
                elif prev_connected is None:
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
                if prev_connected is True:
                    self._disconnect_count += 1
                    self._last_disconnected_utc = utc_now_iso()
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

    def reconnect_usb(self, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        """Reabre el canal HID XAP y resincroniza las capas activas en RAM."""
        opts = payload or {}
        require_device = bool(opts.get("require_device", False))
        with self._lock:
            self._drop_client()
            st = self.refresh_status(
                sync_pixels=True,
                emit_event=True,
                force_reconnect_resync=True,
            )
            if require_device and not st.get("connected"):
                raise XapDeviceNotFoundError(
                    "Drop CTRL v2 no detectado durante reconexion USB manual."
                )
            return st

    def get_status(self, *, force_refresh: bool = False) -> dict[str, Any]:
        with self._lock:
            if force_refresh or self._last_connected is None:
                return self.refresh_status(sync_pixels=force_refresh)
            snap = dict(self._status_cache)
            snap["timestamp_utc"] = utc_now_iso()
            snap["modules"] = self.get_modules_status()
            snap["usb"] = self._usb_summary()
            snap["system"] = self.get_system_payload(refresh=False)
            return snap

    def _capture_snapshot_if_missing(self, client: CtrlV2XapClient, layer: int) -> None:
        if self._pre_edit_snapshot is None:
            self._pre_edit_snapshot = client.snapshot_overlay((layer,))
            return
        if layer in self._pre_edit_snapshot.pixels_by_layer:
            return
        enables = dict(self._pre_edit_snapshot.layer_enables)
        pixels_by_layer = dict(self._pre_edit_snapshot.pixels_by_layer)
        enables[layer] = client.get_rgb_overlay_layer_enable(layer)
        pixels_by_layer[layer] = client.get_all_rgb_overlay_leds(layer)
        self._pre_edit_snapshot = OverlaySnapshot(
            overlay_enabled=self._pre_edit_snapshot.overlay_enabled,
            layer_enables=enables,
            pixels_by_layer=pixels_by_layer,
        )

    def _mapped_keys_for_layer(self, layer: int) -> list[dict[str, Any]]:
        entries = self._keymap_cache.get(layer)
        if not entries:
            return []
        return [
            {
                "led": item["led"],
                "label": item["label"],
                "keycode_hex": item["keycode_hex"],
                "keycode_name": item["keycode_name"],
            }
            for item in entries
            if item.get("is_mapped")
        ]

    def get_overlay_payload(self, layer: int | None = None) -> dict[str, Any]:
        target_layer = validate_layer(self._active_layer if layer is None else layer)
        with self._lock:
            status = self.refresh_status(sync_pixels=target_layer not in self._overlay_synced_layers)
            if status["connected"] and status["keyboard"]["rgb_overlay_supported"]:
                client = self._ensure_client()
                pixels = client.get_all_rgb_overlay_leds(target_layer)
                ov_en = client.get_rgb_overlay_enabled()
                layer_en = client.get_rgb_overlay_layer_enable(target_layer)
                self._overlay_cache[target_layer] = pixels
                self._overlay_layer_enables[target_layer] = layer_en
                self._overlay_synced_layers.add(target_layer)
                if target_layer not in self._rgb_layers_cache:
                    self._rgb_layers_cache[target_layer] = client.get_rgb_layer(target_layer)
            else:
                pixels = self._overlay_cache.get(
                    target_layer, [RgbaPixel.transparent() for _ in range(LED_COUNT)]
                )
                ov_en = False
                layer_en = self._overlay_layer_enables.get(target_layer, False)

            rl = self._rgb_layers_cache.get(target_layer)
            return {
                "layer": target_layer,
                "active_layer": self._active_layer,
                "layer_name": HARDWARE_LAYER_NAMES.get(target_layer, f"CAPA L{target_layer}"),
                "connected": status["connected"],
                "overlay_enabled": ov_en,
                "layer_enable": layer_en,
                "estimated_power_pct": round(compute_frame_power_ratio(pixels) * 100.0, 1),
                "pixels": [[px.r, px.g, px.b, px.a] for px in pixels],
                "mapped_keys": self._mapped_keys_for_layer(target_layer),
                "keymap_scanned": target_layer in self._keymap_cache,
                "rgb_layer": asdict(rl) if rl is not None else None,
            }

    def apply_overlay(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Aplica cambios RGBA en RAM por lotes de 57 B respetando presupuesto USB."""
        layer = validate_layer(int(payload.get("layer", self._active_layer)))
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

            self._capture_snapshot_if_missing(client, layer)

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

            gain_val = float(payload["master_gain"]) if "master_gain" in payload else None
            self.compositor.set_brightness_controls(
                brightness_mode=mode,
                max_power_budget_pct=budget_pct,
                master_gain=gain_val,
            )
            if layer == 0:
                self.compositor.set_layer_pixels("base", target, enabled=True)
                scaled, report = self.compositor.compose()
            else:
                scaled, report = apply_brightness_and_budget(
                    target,
                    brightness_mode=self.compositor.brightness_mode,
                    max_power_budget_pct=self.compositor.max_power_budget_pct,
                    master_gain=self.compositor.master_gain,
                )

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
            self._session_ram_layers.add(layer)
            if auto_enable:
                self._overlay_layer_enables[layer] = True

            est_power = round(report.final_power_pct, 1)
            status = self.refresh_status(sync_pixels=False, emit_event=True)
            overlay_payload = {
                "layer": layer,
                "layer_name": HARDWARE_LAYER_NAMES.get(layer, f"CAPA L{layer}"),
                "tx_packets": tx_packets,
                "brightness_mode": mode,
                "scale_factor": round(report.scale_factor, 4),
                "estimated_power_pct": est_power,
                "power_report": report.to_dict(),
                "overlay_enabled": status["keyboard"]["rgb_overlay_enabled"],
                "layer_enable": status["keyboard"]["active_layer_overlay_enabled"],
                "pixels": [[px.r, px.g, px.b, px.a] for px in scaled],
                "mapped_keys": self._mapped_keys_for_layer(layer),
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
                for snap_lyr, snap_px in self._pre_edit_snapshot.pixels_by_layer.items():
                    self._overlay_cache[snap_lyr] = list(snap_px)
                for snap_lyr, snap_en in self._pre_edit_snapshot.layer_enables.items():
                    self._overlay_layer_enables[snap_lyr] = snap_en
                self._pre_edit_snapshot = None
                action = "restored_snapshot"
            else:
                if clear_pixels:
                    client.clear_rgb_overlay_layer(layer)
                    self._overlay_cache[layer] = [RgbaPixel.transparent() for _ in range(LED_COUNT)]
                client.set_rgb_overlay_layer_enable(layer, False)
                self._overlay_layer_enables[layer] = False
                action = "layer_disabled"

            self._window_auto_enabled = False
            self._active_rule_id = None
            self.compositor.set_layer_pixels(
                "app_profile",
                [RgbaPixel.transparent() for _ in range(LED_COUNT)],
                priority=200,
                enabled=False,
            )
            self.compositor.set_layer_pixels(
                "whatsapp",
                [RgbaPixel.transparent() for _ in range(LED_COUNT)],
                priority=400,
                enabled=False,
            )
            self._session_ram_layers.clear()
            self.compositor.set_layer_pixels("base", self._overlay_cache[0], enabled=True)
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
            self.bus.publish("profiles_updated", self.get_profiles_payload(include_open_windows=False))
            self.bus.publish("whatsapp_updated", self.get_whatsapp_payload(include_handlers=False))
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
            target_layer = self._active_layer
            out_pixels = composed
            if target_layer > 0:
                base_layer_px = self._overlay_cache.get(
                    target_layer, [RgbaPixel.transparent() for _ in range(LED_COUNT)]
                )
                out_pixels, report = apply_brightness_and_budget(
                    base_layer_px,
                    brightness_mode=self.compositor.brightness_mode,
                    max_power_budget_pct=self.compositor.max_power_budget_pct,
                    master_gain=self.compositor.master_gain,
                )

            tx_packets = 0
            if apply_now and self._last_connected:
                client = self._ensure_client()
                if client.supports_rgb_overlay():
                    layer_active = client.get_rgb_overlay_layer_enable(target_layer)
                    has_lit = any(px.a > 0 for px in out_pixels)
                    if layer_active or auto_enable or has_lit:
                        if layer_active or auto_enable:
                            self._capture_snapshot_if_missing(client, target_layer)
                        current = self._overlay_cache.get(target_layer)
                        tx_packets = client.set_overlay_frame(
                            target_layer,
                            out_pixels,
                            previous=current,
                            auto_enable=layer_active or auto_enable,
                        )
                        self._overlay_cache[target_layer] = out_pixels
                        if layer_active or auto_enable:
                            self._overlay_layer_enables[target_layer] = True

            status = self.refresh_status(sync_pixels=False, emit_event=True)
            result = {
                "layer": target_layer,
                "tx_packets": tx_packets,
                "power_report": report.to_dict(),
                "pixels": [[px.r, px.g, px.b, px.a] for px in out_pixels],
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
            elif self._active_layer > 0:
                pixels = self._overlay_cache.get(
                    self._active_layer, [RgbaPixel.transparent() for _ in range(LED_COUNT)]
                )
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
            if payload.get("persist_rgb_layers") is True:
                last_cfg = client.get_rgb_layer(OVERLAY_LAYER_COUNT - 1)
                client.set_rgb_layer(last_cfg, persist=True)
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

    def get_layers_payload(
        self,
        *,
        scan_keymap: bool = False,
        include_pixels: bool = False,
    ) -> dict[str, Any]:
        """Lee estado de todas las capas hardware L0..L7 (RGBOverlay, RGBLayer y Keymap) y compositor."""
        with self._lock:
            status = self.refresh_status(sync_pixels=False)
            connected = bool(status["connected"])
            ov_supported = bool(status["keyboard"]["rgb_overlay_supported"])
            ov_enabled = bool(status["keyboard"]["rgb_overlay_enabled"])
            layer_count = OVERLAY_LAYER_COUNT

            if connected and ov_supported:
                client = self._ensure_client()
                try:
                    layer_count = min(OVERLAY_LAYER_COUNT, max(1, client.get_layer_count()))
                except (XapHidError, OSError):
                    layer_count = OVERLAY_LAYER_COUNT

                for lyr in range(OVERLAY_LAYER_COUNT):
                    self._overlay_layer_enables[lyr] = client.get_rgb_overlay_layer_enable(lyr)
                    if lyr not in self._overlay_synced_layers or lyr == self._active_layer or include_pixels:
                        self._overlay_cache[lyr] = client.get_all_rgb_overlay_leds(lyr)
                        self._overlay_synced_layers.add(lyr)
                    elif scan_keymap:
                        self._overlay_cache[lyr] = client.get_all_rgb_overlay_leds(lyr)
                        self._overlay_synced_layers.add(lyr)
                    self._rgb_layers_cache[lyr] = client.get_rgb_layer(lyr)
                    if scan_keymap or (lyr in (1, 2) and lyr not in self._keymap_cache):
                        if lyr < layer_count:
                            self._keymap_cache[lyr] = client.get_layer_keymap_entries(lyr)

            hw_layers: list[dict[str, Any]] = []
            for lyr in range(OVERLAY_LAYER_COUNT):
                pixels = self._overlay_cache.get(
                    lyr, [RgbaPixel.transparent() for _ in range(LED_COUNT)]
                )
                rl = self._rgb_layers_cache.get(lyr)
                mapped = self._keymap_cache.get(lyr)
                mapped_only = self._mapped_keys_for_layer(lyr) if mapped is not None else []
                entry: dict[str, Any] = {
                    "layer": lyr,
                    "name": HARDWARE_LAYER_NAMES.get(lyr, f"CAPA L{lyr}"),
                    "overlay_enable": bool(self._overlay_layer_enables.get(lyr, False)),
                    "lit_count": sum(1 for px in pixels if px.a > 0),
                    "estimated_power_pct": round(compute_frame_power_ratio(pixels) * 100.0, 1),
                    "rgb_layer": asdict(rl) if rl is not None else None,
                    "keymap_scanned": mapped is not None,
                    "mapped_keys_count": len(mapped_only) if mapped is not None else None,
                    "mapped_keys": mapped_only,
                }
                if include_pixels:
                    entry["pixels"] = [[px.r, px.g, px.b, px.a] for px in pixels]
                hw_layers.append(entry)

            return {
                "connected": connected,
                "rgb_overlay_supported": ov_supported,
                "overlay_enabled": ov_enabled,
                "layer_count": layer_count,
                "active_layer": self._active_layer,
                "hardware_layers": hw_layers,
                "compositor_layers": self.compositor.describe_layers(),
            }

    def _next_free_hardware_layer(self) -> int:
        for lyr in range(1, OVERLAY_LAYER_COUNT):
            if not self._overlay_layer_enables.get(lyr, False) and all(
                px.a == 0 for px in self._overlay_cache.get(lyr, [])
            ):
                return lyr
        return 1

    def _build_layer_seed_pixels(
        self,
        client: CtrlV2XapClient | None,
        layer: int,
        strategy: str,
        payload: dict[str, Any],
    ) -> list[RgbaPixel]:
        if strategy == "clone":
            src = validate_layer(int(payload.get("source_layer", 0)))
            if client is not None and src not in self._overlay_synced_layers:
                self._overlay_cache[src] = client.get_all_rgb_overlay_leds(src)
                self._overlay_synced_layers.add(src)
            return list(self._overlay_cache.get(src, [RgbaPixel.transparent() for _ in range(LED_COUNT)]))

        if strategy == "mapped_keys":
            if layer not in self._keymap_cache:
                if client is None:
                    raise XapDeviceNotFoundError("Se requiere teclado conectado para leer keymap de la capa.")
                self._keymap_cache[layer] = client.get_layer_keymap_entries(layer)
            color = parse_color_input(payload.get("color", [0, 220, 255, 255]))
            frame = [RgbaPixel.transparent() for _ in range(LED_COUNT)]
            for item in self._mapped_keys_for_layer(layer):
                frame[item["led"]] = color
            return frame

        if strategy == "fill":
            color = parse_color_input(payload.get("color", [0, 220, 255, 255]))
            return [color for _ in range(LED_COUNT)]

        if strategy == "blank":
            return [RgbaPixel.transparent() for _ in range(LED_COUNT)]

        raise ValueError(f"Estrategia de capa desconocida: {strategy}")

    def handle_layer_action(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Ejecuta acciones sobre capas hardware L0..L7 y capas logicas del compositor."""
        action = str(payload.get("action", "")).strip().lower()
        handlers: dict[str, Callable[[dict[str, Any]], dict[str, Any]]] = {
            "select": self._layer_act_select,
            "toggle_overlay_layer": self._layer_act_toggle,
            "add_overlay_layer": self._layer_act_add,
            "clear_overlay_layer": self._layer_act_clear,
            "set_rgb_layer": self._layer_act_set_rgb_layer,
            "add_compositor_layer": self._layer_act_comp_add,
            "toggle_compositor_layer": self._layer_act_comp_toggle,
            "delete_compositor_layer": self._layer_act_comp_delete,
        }
        fn = handlers.get(action)
        if fn is None:
            raise ValueError(f"Accion de capa desconocida: {action}")
        return fn(payload)

    def _publish_layers_update(self, scan_keymap: bool = False) -> dict[str, Any]:
        layers_payload = self.get_layers_payload(scan_keymap=scan_keymap, include_pixels=False)
        self.bus.publish("layers_updated", layers_payload)
        return layers_payload

    def _layer_act_select(self, payload: dict[str, Any]) -> dict[str, Any]:
        layer = validate_layer(int(payload.get("layer", 0)))
        scan = bool(payload.get("scan_keymap", True))
        with self._lock:
            self._active_layer = layer
            if scan and layer not in self._keymap_cache and self._last_connected is not False:
                try:
                    client = self._ensure_client()
                    self._keymap_cache[layer] = client.get_layer_keymap_entries(layer)
                except (XapDeviceNotFoundError, XapDisconnectedError, XapHidError, OSError):
                    pass
            overlay = self.get_overlay_payload(layer)
            layers_data = self._publish_layers_update(scan_keymap=False)
            self.bus.publish("overlay_updated", overlay)
            self.append_log("INFO", "CAPA", f"Editor enfocado en {overlay['layer_name']}")
            return {"action": "select", "overlay": overlay, "layers": layers_data}

    def _layer_act_toggle(self, payload: dict[str, Any]) -> dict[str, Any]:
        layer = validate_layer(int(payload.get("layer", self._active_layer)))
        enable = bool(payload.get("enable", True))
        with self._lock:
            client = self._ensure_client()
            if not client.supports_rgb_overlay():
                raise XapHidError("Firmware sin soporte RGBOverlay (requiere 1.1.0).")
            self._capture_snapshot_if_missing(client, layer)
            if enable:
                client.set_rgb_overlay_enabled(True)
            client.set_rgb_overlay_layer_enable(layer, enable)
            self._overlay_layer_enables[layer] = enable
            if enable:
                self._session_ram_layers.add(layer)
            else:
                self._session_ram_layers.discard(layer)
            self.refresh_status(sync_pixels=False, emit_event=True)
            layers_data = self._publish_layers_update(scan_keymap=False)
            overlay = self.get_overlay_payload(self._active_layer)
            self.append_log(
                "INFO",
                "CAPA",
                f"RGBOverlay capa L{layer} {'habilitada' if enable else 'deshabilitada'} en RAM",
            )
            return {"action": "toggle_overlay_layer", "layer": layer, "enable": enable, "overlay": overlay, "layers": layers_data}

    def _layer_act_add(self, payload: dict[str, Any]) -> dict[str, Any]:
        strategy = str(payload.get("strategy", "mapped_keys")).strip().lower()
        enable = bool(payload.get("enable", True))
        auto_select = bool(payload.get("auto_select", True))
        with self._lock:
            client = self._ensure_client()
            if not client.supports_rgb_overlay():
                raise XapHidError("Firmware sin soporte RGBOverlay (requiere 1.1.0).")
            if "layer" in payload and payload["layer"] is not None:
                layer = validate_layer(int(payload["layer"]))
            else:
                # Sincroniza enables antes de buscar siguiente capa libre L1..L7
                for lyr in range(1, OVERLAY_LAYER_COUNT):
                    self._overlay_layer_enables[lyr] = client.get_rgb_overlay_layer_enable(lyr)
                    if lyr not in self._overlay_synced_layers:
                        self._overlay_cache[lyr] = client.get_all_rgb_overlay_leds(lyr)
                        self._overlay_synced_layers.add(lyr)
                layer = self._next_free_hardware_layer()

            seed = self._build_layer_seed_pixels(client, layer, strategy, payload)
            prev_active = self._active_layer
            res = self.apply_overlay(
                {
                    "layer": layer,
                    "pixels": [[px.r, px.g, px.b, px.a] for px in seed],
                    "brightness_mode": payload.get("brightness_mode", self._brightness_mode),
                    "auto_enable": enable,
                }
            )
            if not auto_select:
                self._active_layer = prev_active
            layers_data = self._publish_layers_update(scan_keymap=False)
            self.append_log(
                "INFO",
                "CAPA",
                f"Capa L{layer} preparada en RAM ({strategy}, {sum(1 for p in seed if p.a > 0)} LEDs)",
            )
            return {"action": "add_overlay_layer", "layer": layer, "overlay": res, "layers": layers_data}

    def _layer_act_clear(self, payload: dict[str, Any]) -> dict[str, Any]:
        layer = validate_layer(int(payload.get("layer", self._active_layer)))
        disable = bool(payload.get("disable", False))
        with self._lock:
            client = self._ensure_client()
            if not client.supports_rgb_overlay():
                raise XapHidError("Firmware sin soporte RGBOverlay (requiere 1.1.0).")
            self._capture_snapshot_if_missing(client, layer)
            client.clear_rgb_overlay_layer(layer)
            blank = [RgbaPixel.transparent() for _ in range(LED_COUNT)]
            self._overlay_cache[layer] = blank
            if layer == 0:
                self.compositor.set_layer_pixels("base", blank, enabled=True)
            if disable:
                client.set_rgb_overlay_layer_enable(layer, False)
                self._overlay_layer_enables[layer] = False
                self._session_ram_layers.discard(layer)
            self.refresh_status(sync_pixels=False, emit_event=True)
            overlay = self.get_overlay_payload(self._active_layer)
            self.bus.publish("overlay_updated", overlay)
            layers_data = self._publish_layers_update(scan_keymap=False)
            self.append_log("INFO", "CAPA", f"Capa L{layer} limpia en RAM (disable={disable})")
            return {"action": "clear_overlay_layer", "layer": layer, "overlay": overlay, "layers": layers_data}

    def _layer_act_set_rgb_layer(self, payload: dict[str, Any]) -> dict[str, Any]:
        layer = validate_layer(int(payload.get("layer", self._active_layer)))
        with self._lock:
            client = self._ensure_client()
            current = client.get_rgb_layer(layer)
            updated = RgbLayerConfig(
                layer=layer,
                enable=bool(payload.get("enable", current.enable)),
                mode=int(payload.get("mode", 1 if current.mode == 255 else current.mode)),
                hue=int(payload.get("hue", current.hue)),
                sat=int(payload.get("sat", current.sat)),
                val=min(RGB_MATRIX_MAX_VAL, max(0, int(payload.get("val", current.val or 159)))),
            )
            client.set_rgb_layer(updated, persist=False)
            self._rgb_layers_cache[layer] = client.get_rgb_layer(layer)
            layers_data = self._publish_layers_update(scan_keymap=False)
            self.append_log(
                "INFO",
                "CAPA",
                f"RGBLayer L{layer} RAM: enable={updated.enable} mode={updated.mode} val={updated.val}",
            )
            return {
                "action": "set_rgb_layer",
                "rgb_layer": asdict(self._rgb_layers_cache[layer]),
                "layers": layers_data,
            }

    def _layer_act_comp_add(self, payload: dict[str, Any]) -> dict[str, Any]:
        name = str(payload.get("name", "")).strip()
        if not name or name in DEFAULT_LAYER_PRIORITIES:
            raise ValueError("Ingresa un nombre valido distinto a base/app_profile/alert/whatsapp.")
        priority = int(payload.get("priority", 150))
        enabled = bool(payload.get("enabled", True))
        if "pixels" in payload:
            raw_px = payload["pixels"]
            if not isinstance(raw_px, list) or len(raw_px) != LED_COUNT:
                raise ValueError(f"pixels debe tener {LED_COUNT} elementos")
            pixels = [parse_color_input(item) for item in raw_px]
        else:
            zone = str(payload.get("zone", "wasd"))
            color = parse_color_input(payload.get("color", [0, 220, 255, 255]))
            pixels = build_diagnostic_frame(
                preset="zone",
                color=color,
                zone=zone,
                base=[RgbaPixel.transparent() for _ in range(LED_COUNT)],
            )
        with self._lock:
            self.compositor.set_layer_pixels(name, pixels, priority=priority, enabled=enabled)
            sync_res = self._sync_composed_to_ram(
                auto_enable=True,
                require_device=bool(payload.get("require_device", False)),
                log_source="CAPA",
                log_message=f"Capa compositor '{name}' (prio={priority}) agregada en RAM",
            )
            layers_data = self._publish_layers_update(scan_keymap=False)
            return {"action": "add_compositor_layer", "overlay": sync_res, "layers": layers_data}

    def _layer_act_comp_toggle(self, payload: dict[str, Any]) -> dict[str, Any]:
        name = str(payload.get("name", "")).strip()
        if not name or name == "base" or name not in self.compositor.layers:
            raise ValueError(f"Capa compositor no conmutable: {name}")
        enabled = bool(payload.get("enabled", True))
        with self._lock:
            self.compositor.set_layer_enabled(name, enabled)
            sync_res = self._sync_composed_to_ram(
                auto_enable=True,
                require_device=bool(payload.get("require_device", False)),
                log_source="CAPA",
                log_message=f"Capa compositor '{name}' -> {'ON' if enabled else 'OFF'}",
            )
            layers_data = self._publish_layers_update(scan_keymap=False)
            return {"action": "toggle_compositor_layer", "overlay": sync_res, "layers": layers_data}

    def _layer_act_comp_delete(self, payload: dict[str, Any]) -> dict[str, Any]:
        name = str(payload.get("name", "")).strip()
        if not name or name in DEFAULT_LAYER_PRIORITIES:
            raise ValueError(f"No se puede eliminar capa reservada: {name}")
        with self._lock:
            removed = self.compositor.remove_layer(name)
            if not removed:
                raise ValueError(f"Capa compositor no encontrada: {name}")
            sync_res = self._sync_composed_to_ram(
                auto_enable=True,
                require_device=bool(payload.get("require_device", False)),
                log_source="CAPA",
                log_message=f"Capa compositor '{name}' eliminada en RAM",
            )
            layers_data = self._publish_layers_update(scan_keymap=False)
            return {"action": "delete_compositor_layer", "overlay": sync_res, "layers": layers_data}

    def _sync_composed_to_ram(
        self,
        *,
        auto_enable: bool,
        require_device: bool,
        log_source: str,
        log_message: str,
    ) -> dict[str, Any]:
        """Recompone capas activas y sincroniza el frame final en RAM (capa base 0) sin tocar EEPROM."""
        composed, report = self.compositor.compose()
        has_lit_pixels = any(px.a > 0 for px in composed)
        tx_packets = 0

        if require_device or self._last_connected is not False:
            try:
                client = self._ensure_client()
                if not client.supports_rgb_overlay():
                    if require_device:
                        raise XapHidError("El firmware conectado no soporta RGBOverlay (requiere 1.1.0).")
                else:
                    layer = 0
                    current = self._overlay_cache.get(layer)
                    if current is None or layer not in self._overlay_synced_layers:
                        current = client.get_all_rgb_overlay_leds(layer)
                        self._overlay_cache[layer] = current
                        self._overlay_synced_layers.add(layer)
                    layer_active = client.get_rgb_overlay_layer_enable(layer)
                    if has_lit_pixels and auto_enable:
                        self._capture_snapshot_if_missing(client, layer)
                        tx_packets = client.set_overlay_frame(
                            layer,
                            composed,
                            previous=current,
                            auto_enable=True,
                        )
                        self._overlay_cache[layer] = composed
                        self._overlay_layer_enables[layer] = True
                    elif layer_active and not has_lit_pixels:
                        tx_packets = client.set_overlay_frame(
                            layer,
                            composed,
                            previous=current,
                            auto_enable=False,
                        )
                        client.set_rgb_overlay_layer_enable(layer, False)
                        self._overlay_cache[layer] = composed
                        self._overlay_layer_enables[layer] = False
            except (XapDeviceNotFoundError, XapDisconnectedError, XapHidError, OSError) as exc:
                if require_device:
                    raise
                self.append_log("WARN", log_source, f"Sin envio HID en RAM: {exc}")

        status = self.refresh_status(sync_pixels=False, emit_event=True)
        overlay_payload = {
            "layer": 0,
            "tx_packets": tx_packets,
            "brightness_mode": report.brightness_mode,
            "scale_factor": round(report.scale_factor, 4),
            "estimated_power_pct": round(report.final_power_pct, 1),
            "power_report": report.to_dict(),
            "overlay_enabled": status["keyboard"]["rgb_overlay_enabled"],
            "layer_enable": self._overlay_layer_enables.get(0, False),
            "pixels": [[px.r, px.g, px.b, px.a] for px in composed],
        }
        self.bus.publish("overlay_updated", overlay_payload)
        self.append_log("INFO", log_source, f"{log_message} | tramas={tx_packets}")
        return overlay_payload

    def _maybe_clear_alert_on_focus_locked(
        self,
        info: ForegroundWindowInfo | None,
        *,
        require_device: bool = False,
    ) -> bool:
        cleared = False
        if (
            info is not None
            and self._whatsapp_config.auto_clear_on_focus
            and is_whatsapp_window(info)
        ):
            prev_req = self._whatsapp_require_device
            self._whatsapp_require_device = require_device
            try:
                res = self._whatsapp_monitor.mark_seen_and_clear(
                    reason=f"WhatsApp enfocado ({info.process_name or 'WhatsApp'})"
                )
            finally:
                self._whatsapp_require_device = prev_req
            if res.get("changed"):
                cleared = True
        if (
            info is None
            or self._active_alert is None
            or not self._active_alert.auto_clear_on_focus
        ):
            return cleared
        focus_matches_hwnd = self._active_alert.hwnd > 0 and info.hwnd == self._active_alert.hwnd
        focus_matches_proc = bool(
            self._active_alert.process_name
            and info.process_name
            and info.process_name.lower() == self._active_alert.process_name.lower()
        )
        if not (focus_matches_hwnd or focus_matches_proc):
            return cleared
        self._clear_active_alert_locked(
            reason=f"Alerta limpiada al enfocar {info.process_name or info.hwnd}",
            require_device=require_device,
        )
        return True

    def _on_window_changed(self, info: ForegroundWindowInfo | None) -> None:
        with self._lock:
            self._current_window = info
            self.bus.publish(
                "window_changed",
                {
                    "window": info.to_dict() if info else None,
                    "auto_enabled": self._window_auto_enabled,
                    "active_rule_id": self._active_rule_id,
                    "timestamp_utc": utc_now_iso(),
                },
            )
            self._maybe_clear_alert_on_focus_locked(info, require_device=False)
            if self._window_auto_enabled:
                self._apply_window_evaluation(info, force=False, require_device=False)

    def _apply_window_evaluation(
        self,
        info: ForegroundWindowInfo | None,
        *,
        force: bool = False,
        require_device: bool = False,
    ) -> dict[str, Any]:
        if not self._window_auto_enabled:
            cleared = self._active_rule_id is not None
            if cleared:
                self._active_rule_id = None
                self.compositor.set_layer_pixels(
                    "app_profile",
                    [RgbaPixel.transparent() for _ in range(LED_COUNT)],
                    priority=200,
                    enabled=False,
                )
                overlay_res = self._sync_composed_to_ram(
                    auto_enable=True,
                    require_device=require_device,
                    log_source="PERFIL",
                    log_message="Monitor de perfiles detenido; capa app_profile desactivada",
                )
            else:
                overlay_res = {"tx_packets": 0}
            return {"matched_rule": None, "changed": cleared, **overlay_res}

        matched = select_matching_rule(self._window_rules, info)
        if matched is None:
            if self._active_rule_id is not None:
                prev_id = self._active_rule_id
                self._active_rule_id = None
                self.compositor.set_layer_pixels(
                    "app_profile",
                    [RgbaPixel.transparent() for _ in range(LED_COUNT)],
                    priority=200,
                    enabled=False,
                )
                overlay_res = self._sync_composed_to_ram(
                    auto_enable=True,
                    require_device=require_device,
                    log_source="PERFIL",
                    log_message=f"Sin coincidencia activa (salio de '{prev_id}'); capa app_profile limpia",
                )
                self.bus.publish("profiles_updated", self.get_profiles_payload(include_open_windows=False))
                return {"matched_rule": None, "changed": True, **overlay_res}
            return {"matched_rule": None, "changed": False, "tx_packets": 0}

        if self._active_rule_id == matched.id and not force:
            return {"matched_rule": matched.to_dict(), "changed": False, "tx_packets": 0}

        pixels, suggested_bmode = matched.resolve_pixels(self.profiles_dir)
        self.compositor.set_layer_pixels("app_profile", pixels, priority=200, enabled=True)
        if suggested_bmode:
            self.compositor.set_brightness_controls(brightness_mode=suggested_bmode)
            self._brightness_mode = self.compositor.brightness_mode

        self._active_rule_id = matched.id
        proc_label = info.process_name if info else "?"
        overlay_res = self._sync_composed_to_ram(
            auto_enable=True,
            require_device=require_device,
            log_source="PERFIL",
            log_message=f"Perfil '{matched.name}' activado en RAM para {proc_label}",
        )
        self.bus.publish("profiles_updated", self.get_profiles_payload(include_open_windows=False))
        return {"matched_rule": matched.to_dict(), "changed": True, **overlay_res}

    def get_profiles_payload(self, *, include_open_windows: bool = True) -> dict[str, Any]:
        with self._lock:
            if self._current_window is None:
                try:
                    self._current_window = self._window_monitor.sample_once(force_notify=False)
                except OSError:
                    self._current_window = None
            open_windows: list[dict[str, Any]] = []
            if include_open_windows:
                try:
                    open_windows = self._open_windows_provider(40)
                except OSError:
                    open_windows = []
            composed, report = self.compositor.compose()
            return {
                "auto_enabled": self._window_auto_enabled,
                "active_rule_id": self._active_rule_id,
                "monitor_running": self._window_monitor.is_running,
                "current_window": self._current_window.to_dict() if self._current_window else None,
                "open_windows": open_windows,
                "rules": [rule.to_dict() for rule in self._window_rules],
                "layers": self.compositor.describe_layers(),
                "power_report": report.to_dict(),
                "pixels": [[px.r, px.g, px.b, px.a] for px in composed],
                "presets": list_lighting_presets(self.profiles_dir),
            }

    def update_profiles_config(self, payload: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            if "auto_enabled" in payload:
                self._window_auto_enabled = bool(payload["auto_enabled"])
            save_window_profiles_store(
                self._window_rules,
                auto_enabled=self._window_auto_enabled,
                profiles_dir=self.profiles_dir,
            )
            if self._window_auto_enabled and self._current_window is None:
                self._current_window = self._window_monitor.sample_once(force_notify=False)
            eval_res = self._apply_window_evaluation(
                self._current_window,
                force=self._window_auto_enabled,
                require_device=False,
            )
            snapshot = self.get_profiles_payload(include_open_windows=False)
            self.bus.publish("profiles_updated", snapshot)
            return {**snapshot, "tx_packets": eval_res.get("tx_packets", 0)}

    def save_window_rule(self, payload: dict[str, Any]) -> dict[str, Any]:
        rule = WindowRule.from_dict(payload)
        with self._lock:
            updated_rules: list[WindowRule] = []
            replaced = False
            for existing in self._window_rules:
                if existing.id == rule.id:
                    updated_rules.append(rule)
                    replaced = True
                else:
                    updated_rules.append(existing)
            if not replaced:
                updated_rules.append(rule)
            self._window_rules = updated_rules
            save_window_profiles_store(
                self._window_rules,
                auto_enabled=self._window_auto_enabled,
                profiles_dir=self.profiles_dir,
            )
            self.append_log("INFO", "PERFIL", f"Regla guardada: '{rule.name}' ({rule.process_match})")
            eval_res = self._apply_window_evaluation(
                self._current_window,
                force=True,
                require_device=False,
            )
            snapshot = self.get_profiles_payload(include_open_windows=False)
            self.bus.publish("profiles_updated", snapshot)
            return {"saved_rule": rule.to_dict(), "tx_packets": eval_res.get("tx_packets", 0), **snapshot}

    def delete_window_rule(self, payload: dict[str, Any]) -> dict[str, Any]:
        target_id = str(payload.get("id", "")).strip()
        if not target_id:
            raise ValueError("Falta 'id' de regla a eliminar.")
        with self._lock:
            filtered = [r for r in self._window_rules if r.id != target_id]
            if len(filtered) == len(self._window_rules):
                raise ValueError(f"Regla no encontrada: {target_id}")
            self._window_rules = filtered
            save_window_profiles_store(
                self._window_rules,
                auto_enabled=self._window_auto_enabled,
                profiles_dir=self.profiles_dir,
            )
            self.append_log("INFO", "PERFIL", f"Regla eliminada: {target_id}")
            eval_res = self._apply_window_evaluation(
                self._current_window,
                force=self._active_rule_id == target_id,
                require_device=False,
            )
            snapshot = self.get_profiles_payload(include_open_windows=False)
            self.bus.publish("profiles_updated", snapshot)
            return {"deleted_id": target_id, "tx_packets": eval_res.get("tx_packets", 0), **snapshot}

    def test_window_rule(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Previsualiza una regla en la capa `app_profile` en RAM sin escribir EEPROM."""
        clear = bool(payload.get("clear", False))
        with self._lock:
            if clear:
                self._active_rule_id = None
                self.compositor.set_layer_pixels(
                    "app_profile",
                    [RgbaPixel.transparent() for _ in range(LED_COUNT)],
                    priority=200,
                    enabled=False,
                )
                overlay_res = self._sync_composed_to_ram(
                    auto_enable=True,
                    require_device=bool(payload.get("require_device", False)),
                    log_source="PERFIL",
                    log_message="Vista previa de capa app_profile limpia en RAM",
                )
                snapshot = self.get_profiles_payload(include_open_windows=False)
                return {**snapshot, "tx_packets": overlay_res["tx_packets"]}

            if "rule" in payload and isinstance(payload["rule"], dict):
                rule = WindowRule.from_dict(payload["rule"])
            else:
                target_id = str(payload.get("id", "")).strip()
                rule = next((r for r in self._window_rules if r.id == target_id), None)
                if rule is None:
                    raise ValueError(f"Regla no encontrada para prueba: {target_id}")

            pixels, suggested_bmode = rule.resolve_pixels(self.profiles_dir)
            self.compositor.set_layer_pixels("app_profile", pixels, priority=200, enabled=True)
            if suggested_bmode:
                self.compositor.set_brightness_controls(brightness_mode=suggested_bmode)
                self._brightness_mode = self.compositor.brightness_mode
            self._active_rule_id = rule.id
            overlay_res = self._sync_composed_to_ram(
                auto_enable=True,
                require_device=bool(payload.get("require_device", True)),
                log_source="PERFIL",
                log_message=f"Prueba RAM de regla '{rule.name}'",
            )
            snapshot = self.get_profiles_payload(include_open_windows=False)
            self.bus.publish("profiles_updated", snapshot)
            return {**snapshot, **overlay_res}

    def evaluate_foreground_window(self, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        """Evalua manualmente o con ventana simulada las reglas activas en RAM."""
        opts = payload or {}
        with self._lock:
            if "process_name" in opts or "window_title" in opts:
                info = ForegroundWindowInfo(
                    hwnd=int(opts.get("hwnd", 1)),
                    pid=int(opts.get("pid", 1000)),
                    process_name=str(opts.get("process_name", "")).strip().lower(),
                    exe_path=str(opts.get("exe_path", "")),
                    window_title=str(opts.get("window_title", "")),
                )
                self._current_window = info
                self.bus.publish(
                    "window_changed",
                    {
                        "window": info.to_dict(),
                        "auto_enabled": self._window_auto_enabled,
                        "active_rule_id": self._active_rule_id,
                        "timestamp_utc": utc_now_iso(),
                    },
                )
                self._maybe_clear_alert_on_focus_locked(
                    info,
                    require_device=bool(opts.get("require_device", False)),
                )
            else:
                info = self._window_monitor.sample_once(force_notify=False)
                self._current_window = info

            if "auto_enabled" in opts:
                self._window_auto_enabled = bool(opts["auto_enabled"])

            eval_res = self._apply_window_evaluation(
                self._current_window,
                force=bool(opts.get("force", False)),
                require_device=bool(opts.get("require_device", False)),
            )
            snapshot = self.get_profiles_payload(include_open_windows=False)
            return {**snapshot, **eval_res}

    def _on_process_alert(self, evt: AlertEvent) -> None:
        with self._lock:
            self._activate_alert_locked(evt, require_device=False)

    def _on_alert_expired(self, evt: AlertEvent) -> None:
        with self._lock:
            if self._active_alert is not None and self._active_alert.alert_id == evt.alert_id:
                self._clear_active_alert_locked(
                    reason=f"TTL expirado para alerta '{evt.title}'",
                    require_device=False,
                )

    def _activate_alert_locked(
        self,
        evt: AlertEvent,
        *,
        require_device: bool = False,
    ) -> dict[str, Any]:
        self._active_alert = evt
        self._alert_history.appendleft(evt)
        pixels = evt.resolve_pixels()
        self.compositor.set_layer_pixels("alert", pixels, priority=300, enabled=True)
        if evt.brightness_mode:
            self.compositor.set_brightness_controls(brightness_mode=evt.brightness_mode)
            self._brightness_mode = self.compositor.brightness_mode

        overlay_res = self._sync_composed_to_ram(
            auto_enable=True,
            require_device=require_device,
            log_source="ALERTA",
            log_message=f"[{evt.severity.upper()}] {evt.title} — {evt.message}",
        )
        alert_dict = evt.to_dict()
        self.bus.publish(
            "alert_triggered",
            {
                "alert": alert_dict,
                "tx_packets": overlay_res.get("tx_packets", 0),
                "timestamp_utc": utc_now_iso(),
            },
        )
        snapshot = self.get_alerts_payload(include_processes=False)
        self.bus.publish("alerts_updated", snapshot)
        return {"alert": alert_dict, **overlay_res, **snapshot}

    def _clear_active_alert_locked(
        self,
        *,
        reason: str = "Alerta reconocida por usuario",
        clear_history: bool = False,
        require_device: bool = False,
    ) -> dict[str, Any]:
        prev_alert = self._active_alert
        if prev_alert is not None:
            prev_alert.acknowledged = True
            if prev_alert.hwnd > 0:
                self._process_monitor.mark_dialog_acknowledged(prev_alert.hwnd, prev_alert.title)
            self._active_alert = None

        if clear_history:
            self._alert_history.clear()

        self.compositor.set_layer_pixels(
            "alert",
            [RgbaPixel.transparent() for _ in range(LED_COUNT)],
            priority=300,
            enabled=False,
        )
        overlay_res = self._sync_composed_to_ram(
            auto_enable=True,
            require_device=require_device,
            log_source="ALERTA",
            log_message=reason,
        )
        self.bus.publish(
            "alert_cleared",
            {
                "cleared_alert_id": prev_alert.alert_id if prev_alert else None,
                "reason": reason,
                "tx_packets": overlay_res.get("tx_packets", 0),
                "timestamp_utc": utc_now_iso(),
            },
        )
        snapshot = self.get_alerts_payload(include_processes=False)
        self.bus.publish("alerts_updated", snapshot)
        return {
            "cleared": prev_alert is not None,
            "cleared_alert": prev_alert.to_dict() if prev_alert else None,
            **overlay_res,
            **snapshot,
        }

    def get_alerts_payload(self, *, include_processes: bool = True) -> dict[str, Any]:
        with self._lock:
            if self._active_alert is not None and self._active_alert.is_expired():
                self._clear_active_alert_locked(
                    reason=f"TTL expirado para alerta '{self._active_alert.title}'",
                    require_device=False,
                )

            running_procs: list[dict[str, Any]] = []
            open_dialogs: list[dict[str, Any]] = []
            if include_processes:
                try:
                    running_procs = [p.to_dict() for p in self._processes_provider(140)]
                except OSError:
                    running_procs = []
                try:
                    open_dialogs = [d.to_dict() for d in self._dialogs_provider(40)]
                except OSError:
                    open_dialogs = []

            composed, report = self.compositor.compose()
            return {
                "auto_enabled": self._alerts_auto_enabled,
                "monitor_running": self._process_monitor.is_running,
                "active_alert": self._active_alert.to_dict() if self._active_alert else None,
                "history": [evt.to_dict() for evt in self._alert_history],
                "rules": [rule.to_dict() for rule in self._alert_rules],
                "watched_targets": [w.to_dict() for w in self._process_monitor.list_watches()],
                "running_processes": running_procs,
                "open_dialogs": open_dialogs,
                "layers": self.compositor.describe_layers(),
                "power_report": report.to_dict(),
                "pixels": [[px.r, px.g, px.b, px.a] for px in composed],
            }

    def update_alerts_config(self, payload: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            if "auto_enabled" in payload:
                self._alerts_auto_enabled = bool(payload["auto_enabled"])
                if self._alerts_auto_enabled:
                    self._process_monitor.reset_baseline()
            save_process_alerts_store(
                self._alert_rules,
                auto_enabled=self._alerts_auto_enabled,
                profiles_dir=self.profiles_dir,
            )
            snapshot = self.get_alerts_payload(include_processes=False)
            self.bus.publish("alerts_updated", snapshot)
            return snapshot

    def save_alert_rule(self, payload: dict[str, Any]) -> dict[str, Any]:
        rule = ProcessAlertRule.from_dict(payload)
        with self._lock:
            updated: list[ProcessAlertRule] = []
            replaced = False
            for existing in self._alert_rules:
                if existing.id == rule.id:
                    updated.append(rule)
                    replaced = True
                else:
                    updated.append(existing)
            if not replaced:
                updated.append(rule)
            self._alert_rules = updated
            save_process_alerts_store(
                self._alert_rules,
                auto_enabled=self._alerts_auto_enabled,
                profiles_dir=self.profiles_dir,
            )
            self.append_log("INFO", "ALERTA", f"Regla de alerta guardada: '{rule.name}' ({rule.trigger_type})")
            snapshot = self.get_alerts_payload(include_processes=False)
            self.bus.publish("alerts_updated", snapshot)
            return {"saved_rule": rule.to_dict(), **snapshot}

    def delete_alert_rule(self, payload: dict[str, Any]) -> dict[str, Any]:
        target_id = str(payload.get("id", "")).strip()
        if not target_id:
            raise ValueError("Falta 'id' de regla de alerta a eliminar.")
        with self._lock:
            filtered = [r for r in self._alert_rules if r.id != target_id]
            if len(filtered) == len(self._alert_rules):
                raise ValueError(f"Regla de alerta no encontrada: {target_id}")
            self._alert_rules = filtered
            save_process_alerts_store(
                self._alert_rules,
                auto_enabled=self._alerts_auto_enabled,
                profiles_dir=self.profiles_dir,
            )
            self.append_log("INFO", "ALERTA", f"Regla de alerta eliminada: {target_id}")
            snapshot = self.get_alerts_payload(include_processes=False)
            self.bus.publish("alerts_updated", snapshot)
            return {"deleted_id": target_id, **snapshot}

    def manage_process_watch(self, payload: dict[str, Any]) -> dict[str, Any]:
        action = str(payload.get("action", "add")).strip().lower()
        with self._lock:
            if action == "remove":
                watch_id = str(payload.get("watch_id", "")).strip()
                if not watch_id:
                    raise ValueError("Falta 'watch_id' para cancelar vigilancia.")
                removed = self._process_monitor.remove_watch(watch_id)
                if not removed:
                    raise ValueError(f"Vigilancia no encontrada: {watch_id}")
                self.append_log("INFO", "ALERTA", f"Vigilancia de proceso cancelada: {watch_id}")
                snapshot = self.get_alerts_payload(include_processes=False)
                self.bus.publish("alerts_updated", snapshot)
                return {"removed_watch_id": watch_id, **snapshot}

            zones: dict[str, list[int]] | None = None
            if isinstance(payload.get("zone_colors"), dict) and payload["zone_colors"]:
                zones = dict(payload["zone_colors"])
            elif payload.get("zones") or payload.get("color"):
                raw_zones = payload.get("zones") or ["f_row", "underglow"]
                px = parse_color_input(payload.get("color", "#00e676"))
                zones = {
                    str(z): [px.r, px.g, px.b, px.a]
                    for z in raw_zones
                    if str(z) in LED_REGIONS
                }

            target = self._process_monitor.add_watch(
                pid=int(payload.get("pid", 0) or 0),
                process_name=str(payload.get("process_name", "")).strip(),
                label=str(payload.get("label", "")).strip(),
                severity=str(payload.get("severity", "success")).strip(),
                zone_colors=zones,
                brightness_mode=payload.get("brightness_mode", "BOOST"),
                ttl_seconds=int(payload.get("ttl_seconds", 0) or 0),
            )
            self.append_log("INFO", "ALERTA", f"Vigilando proceso hasta finalizar: {target.label}")
            snapshot = self.get_alerts_payload(include_processes=False)
            self.bus.publish("alerts_updated", snapshot)
            return {"watch": target.to_dict(), **snapshot}

    def acknowledge_alert(self, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        opts = payload or {}
        with self._lock:
            return self._clear_active_alert_locked(
                reason=str(opts.get("reason") or "Alerta reconocida y limpia en RAM"),
                clear_history=bool(opts.get("clear_history", False)),
                require_device=bool(opts.get("require_device", False)),
            )

    def trigger_notify_webhook(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Dispara una alerta en la capa `alert` (prioridad 300) desde `/api/notify` en RAM."""
        if not isinstance(payload, dict):
            raise ValueError("El cuerpo de /api/notify debe ser un objeto JSON.")

        with self._lock:
            if payload.get("clear") is True or str(payload.get("action", "")).lower() == "clear":
                return self._clear_active_alert_locked(
                    reason="Alerta limpiada via /api/notify",
                    require_device=bool(payload.get("require_device", False)),
                )

            event_key = str(payload.get("event_key", "")).strip()
            matched_rule: ProcessAlertRule | None = None
            if event_key:
                for rule in sorted(self._alert_rules, key=lambda r: r.priority, reverse=True):
                    if rule.matches_webhook(event_key):
                        matched_rule = rule
                        break

            sev = str(
                payload.get("severity")
                or (matched_rule.severity if matched_rule else "info")
            ).strip().lower()
            if sev not in VALID_SEVERITIES:
                raise ValueError(f"Severidad invalida en /api/notify: {sev}")

            title = str(
                payload.get("title")
                or (matched_rule.name if matched_rule else f"Notificacion ({event_key or sev.upper()})")
            ).strip()
            message = str(
                payload.get("message")
                or (f"Evento webhook '{event_key}'" if event_key else "Disparo directo /api/notify")
            ).strip()

            zone_colors: dict[str, list[int]] = {}
            if matched_rule:
                zone_colors = {k: list(v) for k, v in matched_rule.zone_colors.items()}
            if isinstance(payload.get("zone_colors"), dict) and payload["zone_colors"]:
                zone_colors = {}
                for zname, raw_col in payload["zone_colors"].items():
                    if zname not in LED_REGIONS:
                        raise ValueError(f"Zona desconocida en /api/notify: {zname}")
                    px = parse_color_input(raw_col)
                    zone_colors[zname] = [px.r, px.g, px.b, px.a]
            elif payload.get("zones") or payload.get("color"):
                raw_zones = payload.get("zones") or ["f_row", "underglow"]
                default_rgba = SEVERITY_DEFAULT_COLORS.get(sev, SEVERITY_DEFAULT_COLORS["info"])
                px = (
                    parse_color_input(payload["color"])
                    if payload.get("color")
                    else RgbaPixel(*default_rgba)
                )
                zone_colors = {}
                for zname in raw_zones:
                    if str(zname) not in LED_REGIONS:
                        raise ValueError(f"Zona desconocida en /api/notify: {zname}")
                    zone_colors[str(zname)] = [px.r, px.g, px.b, px.a]

            led_indices = (
                [validate_led_index(int(i)) for i in payload["led_indices"]]
                if isinstance(payload.get("led_indices"), list)
                else (list(matched_rule.led_indices) if matched_rule else [])
            )
            led_color: list[int] | None = None
            if payload.get("led_color") is not None:
                px_l = parse_color_input(payload["led_color"])
                led_color = [px_l.r, px_l.g, px_l.b, px_l.a]
            elif payload.get("color") is not None and led_indices:
                px_l = parse_color_input(payload["color"])
                led_color = [px_l.r, px_l.g, px_l.b, px_l.a]
            elif matched_rule and matched_rule.led_color:
                led_color = list(matched_rule.led_color)

            ttl = int(
                payload.get("ttl_seconds")
                if payload.get("ttl_seconds") is not None
                else (matched_rule.ttl_seconds if matched_rule else 0)
            )
            ttl = max(0, min(3600, ttl))
            bmode = payload.get("brightness_mode") or (
                matched_rule.brightness_mode if matched_rule else None
            )
            if bmode is not None and str(bmode).strip():
                bmode = str(bmode).strip().upper()
                if bmode not in {"ESTANDAR", "BOOST"}:
                    raise ValueError(f"brightness_mode invalido: {bmode}")
            else:
                bmode = None

            now = time.time()
            evt = AlertEvent(
                alert_id=self._process_monitor.next_alert_id("whk"),
                rule_id=matched_rule.id if matched_rule else None,
                source=str(payload.get("source") or "WEBHOOK").upper(),
                trigger_type="webhook",
                severity=sev,
                title=title,
                message=message,
                process_name=str(payload.get("process_name", "")).strip(),
                pid=int(payload.get("pid", 0) or 0),
                hwnd=int(payload.get("hwnd", 0) or 0),
                exit_code=int(payload["exit_code"]) if payload.get("exit_code") is not None else None,
                zone_colors=zone_colors,
                led_indices=led_indices,
                led_color=led_color,
                brightness_mode=bmode,
                ttl_seconds=ttl,
                auto_clear_on_focus=bool(
                    payload.get(
                        "auto_clear_on_focus",
                        matched_rule.auto_clear_on_focus if matched_rule else False,
                    )
                ),
                expires_epoch=(now + ttl) if ttl > 0 else None,
            )
            return self._activate_alert_locked(
                evt,
                require_device=bool(payload.get("require_device", False)),
            )

    def evaluate_alerts(self, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        """Evalua o simula reglas de procesos/dialogos en la capa `alert` en RAM."""
        opts = payload or {}
        action = str(opts.get("action", "poll")).strip().lower()
        require_device = bool(opts.get("require_device", False))

        with self._lock:
            if action == "clear":
                return self._clear_active_alert_locked(
                    reason="Prueba de alerta limpiada en RAM",
                    require_device=require_device,
                )

            if action == "test_rule":
                if isinstance(opts.get("rule"), dict):
                    rule = ProcessAlertRule.from_dict(opts["rule"])
                else:
                    target_id = str(opts.get("id", "")).strip()
                    rule = next((r for r in self._alert_rules if r.id == target_id), None)
                    if rule is None:
                        raise ValueError(f"Regla de alerta no encontrada: {target_id}")
                evt = self._process_monitor.build_event_from_rule(
                    rule,
                    source="TEST_RAM",
                    title=f"Prueba RAM: {rule.name}",
                    message=f"Previsualizacion de regla '{rule.id}' ({rule.trigger_type})",
                    process_name=rule.process_match.split(",")[0].strip() if rule.process_match else "",
                )
                return self._activate_alert_locked(evt, require_device=require_device)

            if action == "simulate_exit":
                proc_name = str(opts.get("process_name", "blender.exe")).strip()
                pid = int(opts.get("pid", 4242) or 4242)
                exit_code = int(opts.get("exit_code", 0) or 0)
                sorted_rules = sorted(
                    (r for r in self._alert_rules if r.enabled),
                    key=lambda r: r.priority,
                    reverse=True,
                )
                matched_rule = next(
                    (r for r in sorted_rules if r.matches_process_exit(proc_name, exit_code)),
                    None,
                )
                if matched_rule is None:
                    snapshot = self.get_alerts_payload(include_processes=False)
                    return {"matched": False, "tx_packets": 0, **snapshot}
                evt = self._process_monitor.build_event_from_rule(
                    matched_rule,
                    source="SIM_PROCESS_EXIT",
                    title=f"{matched_rule.name}: {proc_name}",
                    message=f"Proceso {proc_name} (PID {pid}) finalizo con codigo {exit_code}",
                    process_name=proc_name,
                    pid=pid,
                    exit_code=exit_code,
                )
                res = self._activate_alert_locked(evt, require_device=require_device)
                return {"matched": True, "matched_rule": matched_rule.to_dict(), **res}

            if action == "simulate_dialog":
                dlg = ActionDialogInfo(
                    hwnd=int(opts.get("hwnd", 9001) or 9001),
                    pid=int(opts.get("pid", 3100) or 3100),
                    process_name=str(opts.get("process_name", "acad.exe")).strip().lower(),
                    class_name=str(opts.get("class_name", "#32770")).strip(),
                    window_title=str(opts.get("window_title", "Confirmar - Guardar cambios")).strip(),
                    is_modal_or_dialog=bool(opts.get("is_modal_or_dialog", True)),
                )
                sorted_rules = sorted(
                    (r for r in self._alert_rules if r.enabled and r.trigger_type == "action_required"),
                    key=lambda r: r.priority,
                    reverse=True,
                )
                matched_rule = next((r for r in sorted_rules if r.matches_action_dialog(dlg)), None)
                if matched_rule is None:
                    snapshot = self.get_alerts_payload(include_processes=False)
                    return {"matched": False, "tx_packets": 0, **snapshot}
                evt = self._process_monitor.build_event_from_rule(
                    matched_rule,
                    source="SIM_ACTION_REQUIRED",
                    title=f"Accion requerida: {dlg.window_title[:48]}",
                    message=f"Dialogo '{dlg.window_title}' en {dlg.process_name} (HWND {dlg.hwnd})",
                    process_name=dlg.process_name,
                    pid=dlg.pid,
                    hwnd=dlg.hwnd,
                )
                res = self._activate_alert_locked(evt, require_device=require_device)
                return {"matched": True, "matched_rule": matched_rule.to_dict(), **res}

            fired = self._process_monitor.sample_once(
                self._alert_rules,
                active_alert=self._active_alert,
            )
            snapshot = self.get_alerts_payload(include_processes=False)
            return {"fired_count": len(fired), **snapshot}

    def _on_whatsapp_state_change(self, event_payload: dict[str, Any]) -> None:
        with self._lock:
            pending = bool(event_payload.get("pending", False))
            event_name = str(event_payload.get("event", "triggered"))
            unread = int(event_payload.get("unread_count", 0) or 0)
            source_tag = str(event_payload.get("source", "MONITOR"))
            if pending:
                msg = f"WhatsApp: {unread} aviso(s) pendiente(s) [{source_tag}]"
            else:
                msg = str(event_payload.get("reason", "Aviso WhatsApp despejado"))
            sync_res = self._sync_whatsapp_layer_locked(
                pending=pending,
                require_device=self._whatsapp_require_device,
                log_message=msg,
                config_override=self._whatsapp_preview_config,
            )
            self._last_whatsapp_sync = {"tx_packets": int(sync_res.get("tx_packets", 0))}
            self.bus.publish(
                "whatsapp_notification",
                {
                    "event": event_name,
                    "pending": pending,
                    "unread_count": unread,
                    "backend_active": event_payload.get("backend_active", "idle"),
                    "tx_packets": sync_res.get("tx_packets", 0),
                    "timestamp_utc": utc_now_iso(),
                },
            )

    def _sync_whatsapp_layer_locked(
        self,
        *,
        pending: bool,
        require_device: bool = False,
        log_message: str = "",
        config_override: WhatsappMonitorConfig | None = None,
    ) -> dict[str, Any]:
        cfg = config_override or self._whatsapp_config
        if pending:
            pixels = cfg.resolve_pixels()
            self.compositor.set_layer_pixels("whatsapp", pixels, priority=400, enabled=True)
            if cfg.brightness_mode:
                self.compositor.set_brightness_controls(brightness_mode=cfg.brightness_mode)
                self._brightness_mode = self.compositor.brightness_mode
            msg = log_message or "Capa whatsapp activada en RAM"
        else:
            self.compositor.set_layer_pixels(
                "whatsapp",
                [RgbaPixel.transparent() for _ in range(LED_COUNT)],
                priority=400,
                enabled=False,
            )
            msg = log_message or "Capa whatsapp desactivada en RAM"

        overlay_res = self._sync_composed_to_ram(
            auto_enable=True,
            require_device=require_device,
            log_source="WHATSAPP",
            log_message=msg,
        )
        snapshot = self.get_whatsapp_payload(include_handlers=False)
        self.bus.publish("whatsapp_updated", snapshot)
        return {**overlay_res, **snapshot}

    def get_whatsapp_payload(self, *, include_handlers: bool = True) -> dict[str, Any]:
        with self._lock:
            runtime = self._whatsapp_monitor.get_runtime_state()
            cfg = self._whatsapp_config.to_dict()
            wa_layer = self.compositor.layers.get("whatsapp")
            layer_state = {
                "enabled": bool(wa_layer.enabled) if wa_layer else False,
                "priority": (
                    wa_layer.priority
                    if wa_layer
                    else DEFAULT_LAYER_PRIORITIES["whatsapp"]
                ),
                "lit_count": sum(1 for px in wa_layer.pixels if px.a > 0) if wa_layer else 0,
            }
            current_window = self._current_window.to_dict() if self._current_window else None
        handlers = self._whatsapp_handlers_provider() if include_handlers else []
        return {
            "config": cfg,
            "runtime": runtime,
            "layer": layer_state,
            "handlers": handlers,
            "current_window": current_window,
            "wpn_db_path": str(get_wpn_database_path()),
            "privacy_mode": "metadata_only",
        }

    def update_whatsapp_config(self, payload: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(payload, dict):
            raise ValueError("El payload de configuracion WhatsApp debe ser JSON objeto.")
        require_device = bool(payload.get("require_device", False))
        with self._lock:
            merged = self._whatsapp_config.to_dict()
            for key in (
                "auto_enabled",
                "backend_mode",
                "aumid",
                "include_any_whatsapp",
                "poll_interval_s",
                "auto_clear_on_focus",
                "ttl_seconds",
                "brightness_mode",
                "led_indices",
                "led_color",
            ):
                if key in payload:
                    merged[key] = payload[key]
            if "zone_colors" in payload:
                merged["zone_colors"] = dict(payload.get("zone_colors") or {})

            new_cfg = WhatsappMonitorConfig.from_dict(merged)
            self._whatsapp_config = new_cfg
            save_whatsapp_config_store(new_cfg, self.profiles_dir)

            runtime = self._whatsapp_monitor.get_runtime_state()
            sync_info: dict[str, Any] = {"tx_packets": 0}
            if not new_cfg.auto_enabled and runtime.get("pending"):
                prev_req = self._whatsapp_require_device
                self._whatsapp_require_device = require_device
                self._last_whatsapp_sync = {"tx_packets": 0}
                try:
                    self._whatsapp_monitor.mark_seen_and_clear(
                        reason="Monitor WhatsApp desactivado"
                    )
                    sync_info = dict(self._last_whatsapp_sync)
                finally:
                    self._whatsapp_require_device = prev_req
            elif new_cfg.auto_enabled and runtime.get("pending"):
                sync_res = self._sync_whatsapp_layer_locked(
                    pending=True,
                    require_device=require_device,
                    log_message="Capa whatsapp actualizada tras guardar configuracion",
                )
                sync_info = {"tx_packets": int(sync_res.get("tx_packets", 0))}
            else:
                self.append_log(
                    "INFO",
                    "WHATSAPP",
                    (
                        f"Config WhatsApp guardada (auto={'ON' if new_cfg.auto_enabled else 'OFF'}, "
                        f"backend={new_cfg.backend_mode}, poll={new_cfg.poll_interval_s}s)"
                    ),
                )

            snapshot = self.get_whatsapp_payload(include_handlers=False)
            self.bus.publish("whatsapp_updated", snapshot)
            return {**sync_info, **snapshot}

    def acknowledge_whatsapp(self, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        opts = payload or {}
        reason = (
            str(opts.get("reason", "Aviso WhatsApp reconocido por usuario")).strip()
            or "Aviso WhatsApp reconocido por usuario"
        )
        require_device = bool(opts.get("require_device", False))
        with self._lock:
            prev_req = self._whatsapp_require_device
            self._whatsapp_require_device = require_device
            self._last_whatsapp_sync = {"tx_packets": 0}
            try:
                clear_res = self._whatsapp_monitor.mark_seen_and_clear(reason=reason)
                sync_info = dict(self._last_whatsapp_sync)
            finally:
                self._whatsapp_require_device = prev_req

            wa_layer = self.compositor.layers.get("whatsapp")
            if not clear_res.get("changed") and wa_layer is not None and wa_layer.enabled:
                layer_sync = self._sync_whatsapp_layer_locked(
                    pending=False,
                    require_device=require_device,
                    log_message=reason,
                )
                sync_info = {"tx_packets": int(layer_sync.get("tx_packets", 0))}
            else:
                snapshot = self.get_whatsapp_payload(include_handlers=False)
                self.bus.publish("whatsapp_updated", snapshot)

            return {
                "cleared": bool(clear_res.get("changed", False)),
                **sync_info,
                **self.get_whatsapp_payload(include_handlers=False),
            }

    def evaluate_whatsapp(self, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        """Consulta WinRT/SQLite RO o simula aviso WhatsApp en capa `whatsapp` (RAM)."""
        opts = payload or {}
        action = str(opts.get("action", "poll")).strip().lower()
        require_device = bool(opts.get("require_device", False))

        if action == "clear":
            return self.acknowledge_whatsapp(
                {
                    "reason": str(opts.get("reason", "Prueba WhatsApp limpiada en RAM")),
                    "require_device": require_device,
                }
            )

        if action == "probe_winrt":
            with self._lock:
                cfg = self._whatsapp_config
            snap = self._whatsapp_monitor.probe_winrt(cfg)
            self.append_log(
                "INFO" if snap.ok else "WARN",
                "WHATSAPP",
                (
                    f"Sondeo WinRT: access={snap.access_status}, "
                    f"whatsapp={snap.unread_count}, total_toast={snap.total_system_toasts}"
                ),
            )
            snapshot = self.get_whatsapp_payload(include_handlers=False)
            self.bus.publish("whatsapp_updated", snapshot)
            return {"action": "probe_winrt", "snapshot": snap.to_dict(), **snapshot}

        if action == "probe_sqlite":
            with self._lock:
                cfg = self._whatsapp_config
            snap = self._whatsapp_monitor.probe_sqlite(cfg)
            self.append_log(
                "INFO" if snap.ok else "WARN",
                "WHATSAPP",
                (
                    f"Sondeo SQLite RO: access={snap.access_status}, "
                    f"whatsapp={snap.unread_count}, total_toast={snap.total_system_toasts}"
                ),
            )
            snapshot = self.get_whatsapp_payload(include_handlers=False)
            self.bus.publish("whatsapp_updated", snapshot)
            return {"action": "probe_sqlite", "snapshot": snap.to_dict(), **snapshot}

        if action in {"simulate", "test_visual"}:
            with self._lock:
                cfg = self._whatsapp_config
                if isinstance(opts.get("config"), dict):
                    merged = cfg.to_dict()
                    raw_ov = opts["config"]
                    for key in (
                        "auto_enabled",
                        "backend_mode",
                        "aumid",
                        "include_any_whatsapp",
                        "poll_interval_s",
                        "auto_clear_on_focus",
                        "ttl_seconds",
                        "brightness_mode",
                        "led_indices",
                        "led_color",
                    ):
                        if key in raw_ov:
                            merged[key] = raw_ov[key]
                    if "zone_colors" in raw_ov:
                        merged["zone_colors"] = dict(raw_ov.get("zone_colors") or {})
                    cfg = WhatsappMonitorConfig.from_dict(merged)
                count = int(opts.get("count", 1) or 1)
                prev_req = self._whatsapp_require_device
                prev_preview = self._whatsapp_preview_config
                self._whatsapp_require_device = require_device
                self._whatsapp_preview_config = cfg
                self._last_whatsapp_sync = {"tx_packets": 0}
                try:
                    sim_res = self._whatsapp_monitor.simulate_notification(cfg, count=count)
                    sync_info = dict(self._last_whatsapp_sync)
                finally:
                    self._whatsapp_require_device = prev_req
                    self._whatsapp_preview_config = prev_preview
                return {
                    "action": action,
                    **sim_res,
                    **sync_info,
                    **self.get_whatsapp_payload(include_handlers=False),
                }

        if action == "poll":
            with self._lock:
                cfg = self._whatsapp_config
            sample_res = self._whatsapp_monitor.sample_once(
                cfg,
                force_notify=bool(opts.get("force", False)),
            )
            snapshot = self.get_whatsapp_payload(include_handlers=False)
            if not sample_res.get("changed"):
                self.bus.publish("whatsapp_updated", snapshot)
            return {"action": "poll", **sample_res, **snapshot}

        raise ValueError(f"Accion WhatsApp desconocida: {action}")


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
        self.state.start_usb_watcher()
        self.state.start_window_monitor()
        self.state.start_process_monitor()
        self.state.start_whatsapp_monitor()

    def request_shutdown(self) -> None:
        self._stop_event.set()
        try:
            self.shutdown()
        except Exception:
            pass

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
                raw_lyr = params.get("layer", [None])[0]
                layer = int(raw_lyr) if raw_lyr is not None else None
                data = self.server.state.get_overlay_payload(layer=layer)
                self._send_json(HTTPStatus.OK, data)
            except ValueError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            return

        if route == "/api/layers":
            scan_km = params.get("scan_keymap", ["0"])[0] in ("1", "true", "yes")
            inc_px = params.get("include_pixels", ["0"])[0] in ("1", "true", "yes")
            self._send_json(
                HTTPStatus.OK,
                self.server.state.get_layers_payload(scan_keymap=scan_km, include_pixels=inc_px),
            )
            return

        if route == "/api/compositor":
            self._send_json(HTTPStatus.OK, self.server.state.get_compositor_payload())
            return

        if route == "/api/presets":
            self._send_json(HTTPStatus.OK, self.server.state.list_presets())
            return

        if route == "/api/profiles":
            include_win = params.get("windows", ["1"])[0] not in ("0", "false", "no")
            self._send_json(
                HTTPStatus.OK,
                self.server.state.get_profiles_payload(include_open_windows=include_win),
            )
            return

        if route == "/api/alerts":
            include_procs = params.get("processes", ["1"])[0] not in ("0", "false", "no")
            self._send_json(
                HTTPStatus.OK,
                self.server.state.get_alerts_payload(include_processes=include_procs),
            )
            return

        if route == "/api/whatsapp":
            include_handlers = params.get("handlers", ["1"])[0] not in ("0", "false", "no")
            self._send_json(
                HTTPStatus.OK,
                self.server.state.get_whatsapp_payload(include_handlers=include_handlers),
            )
            return

        if route == "/api/system":
            refresh = params.get("refresh", ["1"])[0] not in ("0", "false", "no")
            self._send_json(
                HTTPStatus.OK,
                self.server.state.get_system_payload(refresh=refresh),
            )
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

            if route == "/api/layers/action":
                result = self.server.state.handle_layer_action(body)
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

            if route == "/api/profiles/config":
                result = self.server.state.update_profiles_config(body)
                self._send_json(HTTPStatus.OK, result)
                return

            if route == "/api/profiles/rule":
                result = self.server.state.save_window_rule(body)
                self._send_json(HTTPStatus.OK, result)
                return

            if route == "/api/profiles/delete":
                result = self.server.state.delete_window_rule(body)
                self._send_json(HTTPStatus.OK, result)
                return

            if route == "/api/profiles/test":
                result = self.server.state.test_window_rule(body)
                self._send_json(HTTPStatus.OK, result)
                return

            if route == "/api/profiles/evaluate":
                result = self.server.state.evaluate_foreground_window(body)
                self._send_json(HTTPStatus.OK, result)
                return

            if route == "/api/notify":
                result = self.server.state.trigger_notify_webhook(body)
                self._send_json(HTTPStatus.OK, result)
                return

            if route == "/api/alerts/config":
                result = self.server.state.update_alerts_config(body)
                self._send_json(HTTPStatus.OK, result)
                return

            if route == "/api/alerts/rule":
                result = self.server.state.save_alert_rule(body)
                self._send_json(HTTPStatus.OK, result)
                return

            if route == "/api/alerts/delete":
                result = self.server.state.delete_alert_rule(body)
                self._send_json(HTTPStatus.OK, result)
                return

            if route == "/api/alerts/watch":
                result = self.server.state.manage_process_watch(body)
                self._send_json(HTTPStatus.OK, result)
                return

            if route == "/api/alerts/ack":
                result = self.server.state.acknowledge_alert(body)
                self._send_json(HTTPStatus.OK, result)
                return

            if route == "/api/alerts/evaluate":
                result = self.server.state.evaluate_alerts(body)
                self._send_json(HTTPStatus.OK, result)
                return

            if route == "/api/whatsapp/config":
                result = self.server.state.update_whatsapp_config(body)
                self._send_json(HTTPStatus.OK, result)
                return

            if route == "/api/whatsapp/ack":
                result = self.server.state.acknowledge_whatsapp(body)
                self._send_json(HTTPStatus.OK, result)
                return

            if route == "/api/whatsapp/evaluate":
                result = self.server.state.evaluate_whatsapp(body)
                self._send_json(HTTPStatus.OK, result)
                return

            if route == "/api/reconnect":
                result = self.server.state.reconnect_usb(body)
                self._send_json(HTTPStatus.OK, result)
                return

            if route == "/api/system":
                result = self.server.state.update_system_settings(body)
                self._send_json(HTTPStatus.OK, result)
                return

            if route == "/api/shutdown":
                self._send_json(
                    HTTPStatus.OK,
                    {"shutting_down": True, "timestamp_utc": utc_now_iso()},
                )
                threading.Thread(
                    target=self.server.request_shutdown,
                    name="ctrl-shutdown-worker",
                    daemon=True,
                ).start()
                return

            self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Endpoint POST desconocido: {route}"})
        except (XapDeviceNotFoundError, XapDisconnectedError) as exc:
            self._send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"error": str(exc)})
        except (ValueError, XapHidError) as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})


def _configure_stdio_streams(log_file: str | None) -> Any:
    """Redirige stdout/stderr para ejecutarse sin consola (pythonw.exe) o hacia archivo de log."""
    handle = None
    if log_file:
        target = Path(log_file).expanduser().resolve()
        target.parent.mkdir(parents=True, exist_ok=True)
        handle = target.open("a", encoding="utf-8", buffering=1)
        sys.stdout = handle
        sys.stderr = handle
        return handle
    if sys.stdout is None or sys.stderr is None:
        handle = open(os.devnull, "w", encoding="utf-8")
        if sys.stdout is None:
            sys.stdout = handle
        if sys.stderr is None:
            sys.stderr = handle
    return handle


def _is_bridge_already_running(host: str, port: int) -> bool:
    from urllib.request import urlopen

    try:
        with urlopen(f"http://{host}:{port}/api/health", timeout=1.2) as res:
            return res.status == 200
    except OSError:
        return False


def run_server(
    *,
    host: str | None = None,
    port: int | None = None,
    poll_interval_s: float = 2.0,
    tray: bool = False,
    open_browser: bool = False,
    quiet: bool = False,
    log_file: str | None = None,
) -> None:
    log_handle = _configure_stdio_streams(log_file)
    tray_app = None
    bus_sub_id: int | None = None
    server: CtrlBridgeServer | None = None
    state: BridgeState | None = None

    try:
        cfg = load_config()
        bind_host = host or cfg.host
        bind_port = port if port is not None else cfg.port
        if not quiet and bind_host not in ("127.0.0.1", "localhost", "::1"):
            print(f"[ADVERTENCIA] Host no loopback configurado ({bind_host}); se recomienda 127.0.0.1.")

        state = BridgeState(config=cfg)
        try:
            server = CtrlBridgeServer(
                state,
                host=bind_host,
                port=bind_port,
                poll_interval_s=poll_interval_s,
            )
        except OSError:
            state.close()
            if bind_port > 0 and _is_bridge_already_running(bind_host, bind_port):
                url = f"http://{bind_host}:{bind_port}/"
                if not quiet:
                    print(f"[CTRL-STUDIO] Instancia ya activa en {url}")
                if open_browser:
                    webbrowser.open(url)
                return
            raise

        server.start_background_poller()
        url = f"http://{bind_host}:{server.server_port}/"

        if tray:
            from src.tray import Win32TrayIcon

            if Win32TrayIcon.is_supported():
                tray_app = Win32TrayIcon(
                    base_url=url,
                    status_getter=lambda: state.get_status(force_refresh=False),
                    on_reconnect=lambda: state.reconnect_usb(),
                    on_stop_overlay=lambda: state.stop_overlay({}),
                    on_exit=server.request_shutdown,
                    on_toggle_autostart=lambda: state.update_system_settings(
                        {
                            "autostart": not bool(
                                state.get_system_payload(refresh=True).get("autostart_installed")
                            )
                        }
                    ),
                    on_hide_tray=lambda: state.update_system_settings({"tray_enabled": False}),
                )
                state.set_tray_controller(tray_app, cli_disabled=False)
                bus_sub_id, bus_q = state.bus.subscribe()

                def _tray_sync_loop() -> None:
                    while server is not None and not server._stop_event.is_set():
                        try:
                            env = bus_q.get(timeout=0.5)
                            if env.get("event") in {"status", "usb_reconnected", "overlay_updated", "system_updated"}:
                                tray_app.notify_status_changed(state.get_status(force_refresh=False))
                        except queue.Empty:
                            continue
                        except Exception:
                            break

                threading.Thread(
                    target=_tray_sync_loop,
                    name="ctrl-tray-sync",
                    daemon=True,
                ).start()
                if state.get_system_payload(refresh=False).get("tray_enabled", True):
                    tray_app.start()
        else:
            state.set_tray_controller(None, cli_disabled=True)

        if not quiet:
            print(f"[CTRL-STUDIO] Puente HTTP/SSE activo en {url}")
        if open_browser:
            webbrowser.open(url)
        try:
            server.serve_forever(poll_interval=0.25)
        except KeyboardInterrupt:
            if not quiet:
                print("\n[CTRL-STUDIO] Cerrando servidor de forma segura...")
    finally:
        if tray_app is not None:
            tray_app.stop()
        if state is not None and bus_sub_id is not None:
            state.bus.unsubscribe(bus_sub_id)
        if server is not None:
            server.server_close()
        if log_handle is not None:
            try:
                log_handle.close()
            except OSError:
                pass


def main() -> int:
    parser = argparse.ArgumentParser(description="Puente local HTTP/SSE para Drop CTRL v2")
    parser.add_argument("--host", default=None, help="Host loopback de escucha (default: .env o 127.0.0.1)")
    parser.add_argument("--port", type=int, default=None, help="Puerto TCP local (default: .env o 18432)")
    parser.add_argument("--poll", type=float, default=2.0, help="Segundos entre sondeos USB (0 desactiva)")
    parser.add_argument("--tray", action="store_true", help="Mostrar icono en la bandeja del sistema Windows")
    parser.add_argument("--open-browser", action="store_true", help="Abrir el Hub en el navegador al iniciar")
    parser.add_argument("--quiet", action="store_true", help="Reducir salida por consola")
    parser.add_argument("--log-file", default=None, help="Ruta de archivo para stdout/stderr (recomendado con pythonw)")
    args = parser.parse_args()
    run_server(
        host=args.host,
        port=args.port,
        poll_interval_s=args.poll,
        tray=args.tray,
        open_browser=args.open_browser,
        quiet=args.quiet,
        log_file=args.log_file,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
