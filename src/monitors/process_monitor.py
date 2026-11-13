"""Monitor de procesos finalizados, dialogos de accion requerida y alertas webhook en RAM (0 deps)."""

from __future__ import annotations

import copy
import ctypes
from ctypes import wintypes
from dataclasses import dataclass, field
from datetime import datetime, timezone
import fnmatch
import json
from pathlib import Path
import re
import sys
import threading
import time
from typing import Any, Callable, Sequence

from src.compositor import (
    PROFILES_DIR,
    normalize_rule_animation_spec,
    sanitize_preset_slug,
)
from src.xap_hid import LED_COUNT, LED_REGIONS, RgbaPixel

DEFAULT_ALERTS_FILENAME = "process_alerts.json"

_SPLIT_PATTERNS_RE = re.compile(r"[,;|]+")
_TH32CS_SNAPPROCESS = 0x00000002
_INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value
_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
_STILL_ACTIVE = 259
_GW_OWNER = 4
_GWL_STYLE = -16
_GWL_EXSTYLE = -20
_WS_POPUP = 0x80000000
_WS_DLGFRAME = 0x00400000
_WS_EX_DLGMODALFRAME = 0x00000001
_WS_EX_TOPMOST = 0x00000008

VALID_TRIGGER_TYPES = {"process_exit", "action_required", "webhook"}
VALID_EXIT_FILTERS = {"any", "zero", "nonzero"}
VALID_SEVERITIES = {"info", "success", "warning", "error", "action_required"}

SEVERITY_DEFAULT_COLORS: dict[str, list[int]] = {
    "info": [0, 220, 255, 255],
    "success": [0, 230, 118, 255],
    "warning": [255, 165, 0, 255],
    "error": [255, 59, 48, 255],
    "action_required": [255, 59, 48, 255],
}


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _parse_rgba(raw: Any) -> list[int]:
    if isinstance(raw, RgbaPixel):
        return [raw.r, raw.g, raw.b, raw.a]
    if isinstance(raw, str):
        text = raw.strip().lstrip("#")
        if len(text) == 6:
            return [int(text[0:2], 16), int(text[2:4], 16), int(text[4:6], 16), 255]
        if len(text) == 8:
            return [
                int(text[0:2], 16),
                int(text[2:4], 16),
                int(text[4:6], 16),
                int(text[6:8], 16),
            ]
        raise ValueError(f"Color hex invalido en alerta: {raw!r}")
    if isinstance(raw, (list, tuple)) and len(raw) in (3, 4):
        a = int(raw[3]) if len(raw) == 4 else 255
        px = RgbaPixel(int(raw[0]), int(raw[1]), int(raw[2]), a)
        return [px.r, px.g, px.b, px.a]
    raise ValueError(f"Color RGBA invalido en alerta: {raw!r}")


def _matches_process_pattern(proc_name: str, pattern_expr: str) -> bool:
    proc_text = (proc_name or "").strip().lower()
    raw_procs = [p.strip().lower() for p in _SPLIT_PATTERNS_RE.split(pattern_expr or "") if p.strip()]
    if not raw_procs:
        return True
    if not proc_text:
        return False
    for pat in raw_procs:
        if pat == "*":
            return True
        has_wild = "*" in pat or "?" in pat
        if has_wild and fnmatch.fnmatchcase(proc_text, pat):
            return True
        if not has_wild and (proc_text == pat or proc_text == f"{pat}.exe"):
            return True
    return False


def _matches_title_pattern(window_title: str, title_expr: str) -> bool:
    raw_titles = [t.strip().lower() for t in (title_expr or "").split("|") if t.strip()]
    if not raw_titles:
        return True
    title_text = (window_title or "").strip().lower()
    if not title_text:
        return False
    return any(fragment in title_text for fragment in raw_titles)


@dataclass(frozen=True)
class RunningProcessInfo:
    """Instantanea de un proceso activo del sistema operativo."""

    pid: int
    ppid: int
    process_name: str
    exe_path: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "pid": self.pid,
            "ppid": self.ppid,
            "process_name": self.process_name,
            "exe_path": self.exe_path,
        }


@dataclass(frozen=True)
class ActionDialogInfo:
    """Ventana o cuadro de dialogo visible susceptible de requerir accion del usuario."""

    hwnd: int
    pid: int
    process_name: str
    class_name: str
    window_title: str
    is_modal_or_dialog: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "hwnd": self.hwnd,
            "pid": self.pid,
            "process_name": self.process_name,
            "class_name": self.class_name,
            "window_title": self.window_title,
            "is_modal_or_dialog": self.is_modal_or_dialog,
        }


@dataclass(frozen=True)
class ProcessAlertRule:
    """Regla declarativa para disparar alertas visuales en la capa `alert` (prioridad 300)."""

    id: str
    name: str
    enabled: bool = True
    priority: int = 300
    trigger_type: str = "process_exit"
    process_match: str = ""
    title_contains: str = ""
    event_key: str = ""
    exit_code_filter: str = "any"
    severity: str = "info"
    zone_colors: dict[str, list[int]] = field(default_factory=dict)
    led_indices: list[int] = field(default_factory=list)
    led_color: list[int] | None = None
    brightness_mode: str | None = None
    ttl_seconds: int = 0
    auto_clear_on_focus: bool = True
    animation: dict[str, Any] | None = None

    def __post_init__(self) -> None:
        clean_id = sanitize_preset_slug(self.id or self.name)
        object.__setattr__(self, "id", clean_id)

        ttype = (self.trigger_type or "process_exit").strip().lower()
        if ttype not in VALID_TRIGGER_TYPES:
            raise ValueError(f"trigger_type invalido en regla '{clean_id}': {ttype}")
        object.__setattr__(self, "trigger_type", ttype)

        efilter = (self.exit_code_filter or "any").strip().lower()
        if efilter not in VALID_EXIT_FILTERS:
            raise ValueError(f"exit_code_filter invalido en regla '{clean_id}': {efilter}")
        object.__setattr__(self, "exit_code_filter", efilter)

        sev = (self.severity or "info").strip().lower()
        if sev not in VALID_SEVERITIES:
            raise ValueError(f"severity invalida en regla '{clean_id}': {sev}")
        object.__setattr__(self, "severity", sev)

        if self.brightness_mode is not None and self.brightness_mode != "":
            bmode = str(self.brightness_mode).strip().upper()
            if bmode not in {"ESTANDAR", "BOOST"}:
                raise ValueError(f"brightness_mode invalido en regla '{clean_id}': {bmode}")
            object.__setattr__(self, "brightness_mode", bmode)
        else:
            object.__setattr__(self, "brightness_mode", None)

        normalized_zones: dict[str, list[int]] = {}
        for zone_name, raw_color in (self.zone_colors or {}).items():
            if zone_name not in LED_REGIONS:
                raise ValueError(f"Zona desconocida en regla '{clean_id}': {zone_name}")
            normalized_zones[zone_name] = _parse_rgba(raw_color)
        object.__setattr__(self, "zone_colors", normalized_zones)

        cleaned_leds: list[int] = []
        for raw_idx in self.led_indices or []:
            idx = int(raw_idx)
            if not 0 <= idx < LED_COUNT:
                raise ValueError(f"Indice LED fuera de rango (0..118) en '{clean_id}': {idx}")
            if idx not in cleaned_leds:
                cleaned_leds.append(idx)
        object.__setattr__(self, "led_indices", cleaned_leds)

        if self.led_color is not None:
            object.__setattr__(self, "led_color", _parse_rgba(self.led_color))
        elif cleaned_leds:
            object.__setattr__(
                self,
                "led_color",
                list(SEVERITY_DEFAULT_COLORS.get(sev, SEVERITY_DEFAULT_COLORS["info"])),
            )

        ttl = max(0, min(3600, int(self.ttl_seconds or 0)))
        object.__setattr__(self, "ttl_seconds", ttl)

        if ttype == "process_exit" and not self.process_match.strip():
            raise ValueError(f"Regla '{clean_id}' (process_exit) requiere process_match.")
        if ttype == "action_required" and not (
            self.process_match.strip() or self.title_contains.strip()
        ):
            raise ValueError(
                f"Regla '{clean_id}' (action_required) requiere process_match o title_contains."
            )
        if ttype == "webhook" and not self.event_key.strip():
            raise ValueError(f"Regla '{clean_id}' (webhook) requiere event_key.")

        object.__setattr__(self, "animation", normalize_rule_animation_spec(self.animation))

    def matches_process_exit(self, process_name: str, exit_code: int | None = 0) -> bool:
        if not self.enabled or self.trigger_type != "process_exit":
            return False
        if not _matches_process_pattern(process_name, self.process_match):
            return False
        code = 0 if exit_code is None else int(exit_code)
        if self.exit_code_filter == "zero" and code != 0:
            return False
        if self.exit_code_filter == "nonzero" and code == 0:
            return False
        return True

    def matches_action_dialog(self, dialog: ActionDialogInfo) -> bool:
        if not self.enabled or self.trigger_type != "action_required":
            return False
        if not _matches_process_pattern(dialog.process_name, self.process_match):
            return False
        if self.title_contains.strip():
            return _matches_title_pattern(dialog.window_title, self.title_contains)
        return dialog.is_modal_or_dialog

    def matches_webhook(self, event_key: str) -> bool:
        if not self.enabled or self.trigger_type != "webhook":
            return False
        expected = self.event_key.strip().lower()
        actual = (event_key or "").strip().lower()
        return bool(expected and expected == actual)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "enabled": self.enabled,
            "priority": self.priority,
            "trigger_type": self.trigger_type,
            "process_match": self.process_match,
            "title_contains": self.title_contains,
            "event_key": self.event_key,
            "exit_code_filter": self.exit_code_filter,
            "severity": self.severity,
            "zone_colors": {k: list(v) for k, v in self.zone_colors.items()},
            "led_indices": list(self.led_indices),
            "led_color": list(self.led_color) if self.led_color else None,
            "brightness_mode": self.brightness_mode,
            "ttl_seconds": self.ttl_seconds,
            "auto_clear_on_focus": self.auto_clear_on_focus,
            "animation": copy.deepcopy(self.animation) if self.animation is not None else None,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ProcessAlertRule:
        if not isinstance(data, dict):
            raise ValueError("La regla de alerta debe ser un objeto JSON.")
        name = str(data.get("name", "")).strip()
        if not name:
            raise ValueError("El campo 'name' de la regla de alerta es obligatorio.")
        raw_id = str(data.get("id", "")).strip() or name
        return cls(
            id=raw_id,
            name=name,
            enabled=bool(data.get("enabled", True)),
            priority=int(data.get("priority", 300)),
            trigger_type=str(data.get("trigger_type", "process_exit")),
            process_match=str(data.get("process_match", "")).strip(),
            title_contains=str(data.get("title_contains", "")).strip(),
            event_key=str(data.get("event_key", "")).strip(),
            exit_code_filter=str(data.get("exit_code_filter", "any")).strip(),
            severity=str(data.get("severity", "info")).strip(),
            zone_colors=dict(data.get("zone_colors") or {}),
            led_indices=list(data.get("led_indices") or []),
            led_color=data.get("led_color"),
            brightness_mode=data.get("brightness_mode"),
            ttl_seconds=int(data.get("ttl_seconds", 0) or 0),
            auto_clear_on_focus=bool(data.get("auto_clear_on_focus", True)),
            animation=data.get("animation"),
        )


@dataclass(frozen=True)
class WatchedProcessTarget:
    """Vigilancia puntual (one-shot) de un proceso o PID activo hasta su finalizacion."""

    watch_id: str
    pid: int
    process_name: str
    label: str
    severity: str = "success"
    zone_colors: dict[str, list[int]] = field(default_factory=dict)
    brightness_mode: str | None = "BOOST"
    ttl_seconds: int = 0
    created_utc: str = field(default_factory=_utc_now_iso)
    animation: dict[str, Any] | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "animation", normalize_rule_animation_spec(self.animation))

    def to_dict(self) -> dict[str, Any]:
        return {
            "watch_id": self.watch_id,
            "pid": self.pid,
            "process_name": self.process_name,
            "label": self.label,
            "severity": self.severity,
            "zone_colors": {k: list(v) for k, v in self.zone_colors.items()},
            "brightness_mode": self.brightness_mode,
            "ttl_seconds": self.ttl_seconds,
            "created_utc": self.created_utc,
            "animation": copy.deepcopy(self.animation) if self.animation is not None else None,
        }


@dataclass
class AlertEvent:
    """Evento de alerta activo o historico proyectable sobre la capa `alert` (119 LEDs)."""

    alert_id: str
    rule_id: str | None
    source: str
    trigger_type: str
    severity: str
    title: str
    message: str
    process_name: str = ""
    pid: int = 0
    hwnd: int = 0
    exit_code: int | None = None
    zone_colors: dict[str, list[int]] = field(default_factory=dict)
    led_indices: list[int] = field(default_factory=list)
    led_color: list[int] | None = None
    brightness_mode: str | None = None
    ttl_seconds: int = 0
    auto_clear_on_focus: bool = True
    created_utc: str = field(default_factory=_utc_now_iso)
    expires_epoch: float | None = None
    acknowledged: bool = False
    animation: dict[str, Any] | None = None

    def __post_init__(self) -> None:
        self.animation = normalize_rule_animation_spec(self.animation)

    def is_expired(self, now_epoch: float | None = None) -> bool:
        if self.expires_epoch is None:
            return False
        now = time.time() if now_epoch is None else now_epoch
        return now >= self.expires_epoch

    def resolve_pixels(self) -> list[RgbaPixel]:
        """Genera los 119 pixeles RGBA de la capa `alert` (alpha=0 donde no pinta)."""
        pixels = [RgbaPixel.transparent() for _ in range(LED_COUNT)]
        default_rgba = SEVERITY_DEFAULT_COLORS.get(self.severity, SEVERITY_DEFAULT_COLORS["info"])

        if not self.zone_colors and not self.led_indices:
            # Fallback predeterminado: fila F y underglow en el color de severidad
            px = RgbaPixel(*default_rgba)
            for idx in LED_REGIONS["f_row"] + LED_REGIONS["underglow"]:
                pixels[idx] = px
            return pixels

        for zone_name, rgba in self.zone_colors.items():
            if zone_name in LED_REGIONS:
                px = RgbaPixel(*_parse_rgba(rgba))
                for idx in LED_REGIONS[zone_name]:
                    pixels[idx] = px

        if self.led_indices:
            raw_led_color = self.led_color or default_rgba
            px_led = RgbaPixel(*_parse_rgba(raw_led_color))
            for idx in self.led_indices:
                if 0 <= idx < LED_COUNT:
                    pixels[idx] = px_led

        return pixels

    def to_dict(self) -> dict[str, Any]:
        return {
            "alert_id": self.alert_id,
            "rule_id": self.rule_id,
            "source": self.source,
            "trigger_type": self.trigger_type,
            "severity": self.severity,
            "title": self.title,
            "message": self.message,
            "process_name": self.process_name,
            "pid": self.pid,
            "hwnd": self.hwnd,
            "exit_code": self.exit_code,
            "zone_colors": {k: list(v) for k, v in self.zone_colors.items()},
            "led_indices": list(self.led_indices),
            "led_color": list(self.led_color) if self.led_color else None,
            "brightness_mode": self.brightness_mode,
            "ttl_seconds": self.ttl_seconds,
            "auto_clear_on_focus": self.auto_clear_on_focus,
            "created_utc": self.created_utc,
            "expires_epoch": self.expires_epoch,
            "acknowledged": self.acknowledged,
            "animation": copy.deepcopy(self.animation) if self.animation is not None else None,
        }


def default_process_alert_rules() -> list[ProcessAlertRule]:
    """Catalogo inicial de reglas para procesos finalizados, dialogos modales y webhook."""
    return [
        ProcessAlertRule(
            id="render_build_done",
            name="Render / Compilacion Finalizada (OK)",
            enabled=True,
            priority=320,
            trigger_type="process_exit",
            process_match="blender.exe,ffmpeg.exe,handbrakecli.exe,7z.exe,robocopy.exe",
            exit_code_filter="zero",
            severity="success",
            zone_colors={
                "f_row": [0, 230, 118, 255],
                "underglow": [0, 230, 118, 255],
            },
            brightness_mode="BOOST",
            ttl_seconds=0,
            auto_clear_on_focus=False,
        ),
        ProcessAlertRule(
            id="cli_process_failed",
            name="Fallo en Proceso o Build (Exit != 0)",
            enabled=True,
            priority=360,
            trigger_type="process_exit",
            process_match="blender.exe,ffmpeg.exe,pytest.exe,cargo.exe,npm.cmd",
            exit_code_filter="nonzero",
            severity="error",
            zone_colors={
                "f_row": [255, 59, 48, 255],
                "underglow": [255, 59, 48, 255],
            },
            led_indices=[0],
            led_color=[255, 59, 48, 255],
            brightness_mode="BOOST",
            ttl_seconds=0,
            auto_clear_on_focus=False,
        ),
        ProcessAlertRule(
            id="modal_action_required",
            name="Dialogo / Accion Requerida del Usuario",
            enabled=True,
            priority=350,
            trigger_type="action_required",
            process_match="*",
            title_contains="Confirmar|Guardar cambios|Error|Advertencia|Action Required|Reintentar|Sobrescribir",
            severity="action_required",
            zone_colors={
                "f_row": [255, 165, 0, 255],
                "indicators": [255, 59, 48, 255],
                "underglow": [255, 165, 0, 255],
            },
            led_indices=[0],
            led_color=[255, 59, 48, 255],
            brightness_mode="BOOST",
            ttl_seconds=0,
            auto_clear_on_focus=True,
        ),
        ProcessAlertRule(
            id="webhook_task_done",
            name="Webhook Externo (/api/notify task_done)",
            enabled=True,
            priority=340,
            trigger_type="webhook",
            event_key="task_done",
            severity="info",
            zone_colors={
                "f_row": [0, 220, 255, 255],
                "underglow": [0, 230, 118, 255],
            },
            brightness_mode="BOOST",
            ttl_seconds=30,
            auto_clear_on_focus=False,
        ),
    ]


def load_process_alerts_store(
    profiles_dir: Path | None = None,
) -> tuple[dict[str, Any], list[ProcessAlertRule]]:
    """Carga `profiles/process_alerts.json` o inicializa el catalogo por defecto."""
    target_dir = (profiles_dir or PROFILES_DIR).resolve()
    target_dir.mkdir(parents=True, exist_ok=True)
    path = target_dir / DEFAULT_ALERTS_FILENAME
    if not path.is_file():
        rules = default_process_alert_rules()
        cfg = {"auto_enabled": False}
        save_process_alerts_store(rules, auto_enabled=False, profiles_dir=target_dir)
        return cfg, rules

    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        auto_enabled = bool(raw.get("auto_enabled", False))
        rules_raw = raw.get("rules", [])
        rules = [ProcessAlertRule.from_dict(item) for item in rules_raw if isinstance(item, dict)]
        return {"auto_enabled": auto_enabled}, rules
    except (OSError, ValueError, json.JSONDecodeError):
        rules = default_process_alert_rules()
        return {"auto_enabled": False}, rules


def save_process_alerts_store(
    rules: Sequence[ProcessAlertRule],
    *,
    auto_enabled: bool,
    profiles_dir: Path | None = None,
) -> Path:
    """Guarda atomicamente `profiles/process_alerts.json`."""
    target_dir = (profiles_dir or PROFILES_DIR).resolve()
    target_dir.mkdir(parents=True, exist_ok=True)
    path = target_dir / DEFAULT_ALERTS_FILENAME
    payload = {
        "schema": "ctrl_studio.process_alerts.v1",
        "updated_utc": _utc_now_iso(),
        "auto_enabled": bool(auto_enabled),
        "rules": [r.to_dict() for r in rules],
    }
    tmp_path = path.with_suffix(".json.tmp")
    tmp_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp_path.replace(path)
    return path


class _PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("cntUsage", wintypes.DWORD),
        ("th32ProcessID", wintypes.DWORD),
        ("th32DefaultHeapID", ctypes.c_size_t),
        ("th32ModuleID", wintypes.DWORD),
        ("cntThreads", wintypes.DWORD),
        ("th32ParentProcessID", wintypes.DWORD),
        ("pcPriClassBase", wintypes.LONG),
        ("dwFlags", wintypes.DWORD),
        ("szExeFile", wintypes.WCHAR * 260),
    ]


def _query_exe_path_win32(kernel32: Any, pid: int) -> str:
    if pid <= 4:
        return ""
    handle = kernel32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return ""
    try:
        buf_len = wintypes.DWORD(1024)
        buf = ctypes.create_unicode_buffer(1024)
        if kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(buf_len)):
            return buf.value
        return ""
    finally:
        kernel32.CloseHandle(handle)


def enumerate_running_processes_win32(max_entries: int = 160) -> list[RunningProcessInfo]:
    """Lista procesos en ejecucion usando `CreateToolhelp32Snapshot` sin permisos de administrador."""
    if sys.platform != "win32":
        return []

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    kernel32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_PROCESSENTRY32W)]
    kernel32.Process32FirstW.restype = wintypes.BOOL
    kernel32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_PROCESSENTRY32W)]
    kernel32.Process32NextW.restype = wintypes.BOOL
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.QueryFullProcessImageNameW.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        wintypes.LPWSTR,
        ctypes.POINTER(wintypes.DWORD),
    ]
    kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL

    snap = kernel32.CreateToolhelp32Snapshot(_TH32CS_SNAPPROCESS, 0)
    if not snap or snap == _INVALID_HANDLE_VALUE:
        return []

    results: list[RunningProcessInfo] = []
    try:
        entry = _PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(_PROCESSENTRY32W)
        ok = kernel32.Process32FirstW(snap, ctypes.byref(entry))
        while ok:
            pid = int(entry.th32ProcessID)
            ppid = int(entry.th32ParentProcessID)
            name = (entry.szExeFile or "").strip()
            if pid > 4 and name and name.lower() not in {"svchost.exe", "conhost.exe", "fontdrvhost.exe"}:
                results.append(
                    RunningProcessInfo(
                        pid=pid,
                        ppid=ppid,
                        process_name=name,
                        exe_path="",
                    )
                )
                if len(results) >= max_entries:
                    break
            ok = kernel32.Process32NextW(snap, ctypes.byref(entry))
    finally:
        kernel32.CloseHandle(snap)

    results.sort(key=lambda item: (item.process_name.lower(), item.pid))
    return results


def query_process_exit_code_win32(pid: int) -> tuple[bool, int | None]:
    """Consulta si `pid` sigue vivo y su codigo de salida si el handle sigue accesible."""
    if sys.platform != "win32" or pid <= 0:
        return (False, 0)

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    kernel32.GetExitCodeProcess.restype = wintypes.BOOL
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL

    handle = kernel32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
    if not handle:
        return (False, 0)
    try:
        code = wintypes.DWORD(0)
        if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
            return (False, 0)
        if int(code.value) == _STILL_ACTIVE:
            return (True, None)
        return (False, int(code.value))
    finally:
        kernel32.CloseHandle(handle)


def enumerate_action_dialogs_win32(max_entries: int = 50) -> list[ActionDialogInfo]:
    """Enumera ventanas y cuadros de dialogo visibles (`#32770` o modales) en Win32."""
    if sys.platform != "win32":
        return []

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    enum_proc_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.EnumWindows.argtypes = [enum_proc_type, wintypes.LPARAM]
    user32.EnumWindows.restype = wintypes.BOOL
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.IsWindowVisible.restype = wintypes.BOOL
    user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    user32.GetWindowTextLengthW.restype = ctypes.c_int
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetWindowTextW.restype = ctypes.c_int
    user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetClassNameW.restype = ctypes.c_int
    user32.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
    user32.GetWindow.restype = wintypes.HWND
    user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.GetWindowLongW.restype = wintypes.LONG
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD

    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.QueryFullProcessImageNameW.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        wintypes.LPWSTR,
        ctypes.POINTER(wintypes.DWORD),
    ]
    kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL

    dialogs: list[ActionDialogInfo] = []

    def _on_window(hwnd: int, _lparam: int) -> bool:
        if len(dialogs) >= max_entries:
            return False
        if not user32.IsWindowVisible(hwnd):
            return True
        tlen = user32.GetWindowTextLengthW(hwnd)
        if tlen <= 0:
            return True
        tbuf = ctypes.create_unicode_buffer(tlen + 2)
        user32.GetWindowTextW(hwnd, tbuf, tlen + 1)
        title = tbuf.value.strip()
        if not title:
            return True

        cbuf = ctypes.create_unicode_buffer(128)
        user32.GetClassNameW(hwnd, cbuf, 127)
        class_name = cbuf.value.strip()

        owner = int(user32.GetWindow(hwnd, _GW_OWNER) or 0)
        style = int(user32.GetWindowLongW(hwnd, _GWL_STYLE) or 0) & 0xFFFFFFFF
        exstyle = int(user32.GetWindowLongW(hwnd, _GWL_EXSTYLE) or 0) & 0xFFFFFFFF
        is_modal = bool(
            class_name == "#32770"
            or "Dialog" in class_name
            or owner != 0
            or (style & _WS_POPUP and style & _WS_DLGFRAME)
            or (exstyle & _WS_EX_DLGMODALFRAME)
            or (exstyle & _WS_EX_TOPMOST and owner != 0)
        )

        pid_val = wintypes.DWORD(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid_val))
        pid = int(pid_val.value)
        exe_path = _query_exe_path_win32(kernel32, pid)
        proc_name = Path(exe_path).name.lower() if exe_path else ""

        dialogs.append(
            ActionDialogInfo(
                hwnd=int(hwnd),
                pid=pid,
                process_name=proc_name,
                class_name=class_name,
                window_title=title,
                is_modal_or_dialog=is_modal,
            )
        )
        return True

    cb = enum_proc_type(_on_window)
    user32.EnumWindows(cb, 0)
    return dialogs


class ProcessMonitor:
    """Observador en segundo plano de procesos finalizados y dialogos que requieren accion."""

    def __init__(
        self,
        on_alert: Callable[[AlertEvent], None],
        *,
        on_expired: Callable[[AlertEvent], None] | None = None,
        processes_provider: Callable[[int], list[RunningProcessInfo]] | None = None,
        dialogs_provider: Callable[[int], list[ActionDialogInfo]] | None = None,
        exit_code_provider: Callable[[int], tuple[bool, int | None]] | None = None,
        poll_interval_s: float = 1.0,
    ) -> None:
        self._on_alert = on_alert
        self._on_expired = on_expired
        self._processes_provider = processes_provider or enumerate_running_processes_win32
        self._dialogs_provider = dialogs_provider or enumerate_action_dialogs_win32
        self._exit_code_provider = exit_code_provider or query_process_exit_code_win32
        self.poll_interval_s = max(0.1, float(poll_interval_s))

        self._lock = threading.RLock()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._seq = 0
        self._known_processes: dict[int, RunningProcessInfo] | None = None
        self._dismissed_dialogs: set[tuple[int, str]] = set()
        self._watched_targets: dict[str, WatchedProcessTarget] = {}

    @property
    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def next_alert_id(self, prefix: str = "alrt") -> str:
        with self._lock:
            self._seq += 1
            return f"{prefix}_{int(time.time() * 1000)}_{self._seq}"

    def list_watches(self) -> list[WatchedProcessTarget]:
        with self._lock:
            return list(self._watched_targets.values())

    def add_watch(
        self,
        *,
        pid: int = 0,
        process_name: str = "",
        label: str = "",
        severity: str = "success",
        zone_colors: dict[str, list[int]] | None = None,
        brightness_mode: str | None = "BOOST",
        ttl_seconds: int = 0,
        animation: dict[str, Any] | None = None,
    ) -> WatchedProcessTarget:
        clean_proc = (process_name or "").strip().lower()
        clean_pid = int(pid or 0)
        if clean_pid <= 0 and not clean_proc:
            raise ValueError("Debe indicar un PID (>0) o nombre de proceso (.exe) a vigilar.")
        sev = (severity or "success").strip().lower()
        if sev not in VALID_SEVERITIES:
            raise ValueError(f"Severidad invalida: {sev}")

        norm_zones: dict[str, list[int]] = {}
        if zone_colors:
            for zname, rgba in zone_colors.items():
                if zname not in LED_REGIONS:
                    raise ValueError(f"Zona desconocida en vigilancia: {zname}")
                norm_zones[zname] = _parse_rgba(rgba)
        else:
            default_col = SEVERITY_DEFAULT_COLORS[sev]
            norm_zones = {"f_row": list(default_col), "underglow": list(default_col)}

        watch_id = f"watch_{clean_pid or sanitize_preset_slug(clean_proc)}_{int(time.time() * 1000)}"
        target = WatchedProcessTarget(
            watch_id=watch_id,
            pid=clean_pid,
            process_name=clean_proc,
            label=label.strip() or (f"{clean_proc} (PID {clean_pid})" if clean_pid else clean_proc),
            severity=sev,
            zone_colors=norm_zones,
            brightness_mode=brightness_mode,
            ttl_seconds=max(0, int(ttl_seconds or 0)),
            animation=animation,
        )
        with self._lock:
            self._watched_targets[watch_id] = target
            if clean_pid > 0 and self._known_processes is not None and clean_pid not in self._known_processes:
                self._known_processes[clean_pid] = RunningProcessInfo(
                    pid=clean_pid,
                    ppid=0,
                    process_name=clean_proc or f"pid_{clean_pid}",
                )
        return target

    def remove_watch(self, watch_id: str) -> bool:
        with self._lock:
            return self._watched_targets.pop(watch_id, None) is not None

    def clear_dismissed_dialogs(self) -> None:
        with self._lock:
            self._dismissed_dialogs.clear()

    def mark_dialog_acknowledged(self, hwnd: int, window_title: str) -> None:
        if hwnd > 0:
            with self._lock:
                self._dismissed_dialogs.add((int(hwnd), (window_title or "").strip()))

    def reset_baseline(self, processes: Sequence[RunningProcessInfo] | None = None) -> None:
        """Sincroniza la linea base de procesos activos sin disparar falsas salidas iniciales."""
        procs = list(processes) if processes is not None else self._processes_provider(200)
        with self._lock:
            self._known_processes = {p.pid: p for p in procs}

    def sample_once(
        self,
        rules: Sequence[ProcessAlertRule],
        *,
        active_alert: AlertEvent | None = None,
    ) -> list[AlertEvent]:
        """Ejecuta un ciclo de deteccion de procesos terminados, dialogos y expiracion TTL."""
        now = time.time()
        if active_alert is not None and active_alert.is_expired(now):
            if self._on_expired is not None:
                self._on_expired(active_alert)

        current_procs = self._processes_provider(200)
        current_map = {p.pid: p for p in current_procs}
        fired: list[AlertEvent] = []

        with self._lock:
            if self._known_processes is None:
                self._known_processes = current_map
                exited_procs: list[RunningProcessInfo] = []
            else:
                exited_procs = [
                    prev_info
                    for pid, prev_info in self._known_processes.items()
                    if pid not in current_map
                ]
                self._known_processes = dict(current_map)

            # 1. Evaluar vigilancias one-shot (WatchedProcessTarget)
            completed_watches: list[str] = []
            for watch_id, target in list(self._watched_targets.items()):
                matched_exit: RunningProcessInfo | None = None
                if target.pid > 0:
                    if target.pid not in current_map:
                        matched_exit = RunningProcessInfo(
                            pid=target.pid,
                            ppid=0,
                            process_name=target.process_name or f"pid_{target.pid}",
                        )
                elif target.process_name:
                    for ex in exited_procs:
                        if _matches_process_pattern(ex.process_name, target.process_name):
                            matched_exit = ex
                            break
                if matched_exit is not None:
                    completed_watches.append(watch_id)
                    _alive, exit_code = self._exit_code_provider(matched_exit.pid)
                    code = 0 if exit_code is None else int(exit_code)
                    sev = "error" if code != 0 else target.severity
                    zones = dict(target.zone_colors)
                    if code != 0:
                        zones = {k: list(SEVERITY_DEFAULT_COLORS["error"]) for k in zones}
                    evt = AlertEvent(
                        alert_id=self.next_alert_id("watch"),
                        rule_id=watch_id,
                        source="WATCH",
                        trigger_type="process_exit",
                        severity=sev,
                        title=f"Proceso finalizado: {target.label}",
                        message=f"{matched_exit.process_name} (PID {matched_exit.pid}) termino con codigo {code}",
                        process_name=matched_exit.process_name,
                        pid=matched_exit.pid,
                        exit_code=code,
                        zone_colors=zones,
                        brightness_mode=target.brightness_mode,
                        ttl_seconds=target.ttl_seconds,
                        auto_clear_on_focus=False,
                        expires_epoch=(now + target.ttl_seconds) if target.ttl_seconds > 0 else None,
                        animation=target.animation,
                    )
                    fired.append(evt)

            for wid in completed_watches:
                self._watched_targets.pop(wid, None)

            # 2. Evaluar reglas persistentes de process_exit
            sorted_rules = sorted(
                (r for r in rules if r.enabled),
                key=lambda r: r.priority,
                reverse=True,
            )
            for ex in exited_procs:
                _alive, exit_code = self._exit_code_provider(ex.pid)
                code = 0 if exit_code is None else int(exit_code)
                for rule in sorted_rules:
                    if rule.matches_process_exit(ex.process_name, code):
                        evt = self.build_event_from_rule(
                            rule,
                            source="PROCESS_EXIT",
                            title=f"{rule.name}: {ex.process_name}",
                            message=f"Proceso {ex.process_name} (PID {ex.pid}) finalizo (exit={code})",
                            process_name=ex.process_name,
                            pid=ex.pid,
                            exit_code=code,
                            now_epoch=now,
                        )
                        fired.append(evt)
                        break

            # 3. Evaluar dialogos que requieren accion del usuario
            action_rules = [r for r in sorted_rules if r.trigger_type == "action_required"]
            if action_rules:
                dialogs = self._dialogs_provider(50)
                active_keys = {(d.hwnd, d.window_title.strip()) for d in dialogs}
                self._dismissed_dialogs.intersection_update(active_keys)

                for dlg in dialogs:
                    dkey = (dlg.hwnd, dlg.window_title.strip())
                    if dkey in self._dismissed_dialogs:
                        continue
                    for rule in action_rules:
                        if rule.matches_action_dialog(dlg):
                            self._dismissed_dialogs.add(dkey)
                            evt = self.build_event_from_rule(
                                rule,
                                source="ACTION_REQUIRED",
                                title=f"Accion requerida: {dlg.window_title[:48]}",
                                message=f"Ventana '{dlg.window_title}' en {dlg.process_name or 'sistema'} (HWND {dlg.hwnd})",
                                process_name=dlg.process_name,
                                pid=dlg.pid,
                                hwnd=dlg.hwnd,
                                now_epoch=now,
                            )
                            fired.append(evt)
                            break

        for evt in fired:
            self._on_alert(evt)
        return fired

    def build_event_from_rule(
        self,
        rule: ProcessAlertRule,
        *,
        source: str,
        title: str,
        message: str,
        process_name: str = "",
        pid: int = 0,
        hwnd: int = 0,
        exit_code: int | None = None,
        now_epoch: float | None = None,
    ) -> AlertEvent:
        now = time.time() if now_epoch is None else now_epoch
        return AlertEvent(
            alert_id=self.next_alert_id("rule"),
            rule_id=rule.id,
            source=source,
            trigger_type=rule.trigger_type,
            severity=rule.severity,
            title=title,
            message=message,
            process_name=process_name,
            pid=pid,
            hwnd=hwnd,
            exit_code=exit_code,
            zone_colors={k: list(v) for k, v in rule.zone_colors.items()},
            led_indices=list(rule.led_indices),
            led_color=list(rule.led_color) if rule.led_color else None,
            brightness_mode=rule.brightness_mode,
            ttl_seconds=rule.ttl_seconds,
            auto_clear_on_focus=rule.auto_clear_on_focus,
            expires_epoch=(now + rule.ttl_seconds) if rule.ttl_seconds > 0 else None,
            animation=rule.animation,
        )

    def start(self, rules_getter: Callable[[], tuple[bool, Sequence[ProcessAlertRule], AlertEvent | None]]) -> None:
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._stop_event.clear()

            def _loop() -> None:
                while not self._stop_event.wait(self.poll_interval_s):
                    try:
                        auto_en, rules, active_alert = rules_getter()
                        if active_alert is not None and active_alert.is_expired():
                            if self._on_expired is not None:
                                self._on_expired(active_alert)
                        if auto_en or self.list_watches():
                            self.sample_once(rules, active_alert=active_alert)
                    except Exception:
                        pass

            self._thread = threading.Thread(
                target=_loop,
                name="ctrl-process-monitor",
                daemon=True,
            )
            self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        thread = self._thread
        if thread is not None:
            thread.join(timeout=1.5)
            self._thread = None

