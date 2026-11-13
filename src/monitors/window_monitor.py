"""Motor de perfiles automaticos por ventana activa usando Win32 ctypes (0 deps)."""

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
from typing import Any, Callable, Sequence

from src.compositor import (
    PROFILES_DIR,
    load_lighting_preset,
    normalize_rule_animation_spec,
    sanitize_preset_slug,
)
from src.xap_hid import LED_COUNT, LED_REGIONS, RgbaPixel

DEFAULT_PROFILES_FILENAME = "app_profiles.json"

_SPLIT_PATTERNS_RE = re.compile(r"[,;|]+")
_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
_EVENT_SYSTEM_FOREGROUND = 0x0003
_WINEVENT_OUTOFCONTEXT = 0x0000
_QS_ALLINPUT = 0x04FF
_PM_REMOVE = 0x0001
_WAIT_TIMEOUT = 0x00000102
_WAIT_FAILED = 0xFFFFFFFF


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
        raise ValueError(f"Color hex invalido en regla: {raw!r}")
    if isinstance(raw, (list, tuple)) and len(raw) in (3, 4):
        a = int(raw[3]) if len(raw) == 4 else 255
        px = RgbaPixel(int(raw[0]), int(raw[1]), int(raw[2]), a)
        return [px.r, px.g, px.b, px.a]
    raise ValueError(f"Color RGBA invalido en regla: {raw!r}")


@dataclass(frozen=True)
class ForegroundWindowInfo:
    """Instantanea inmutable de la ventana que posee el foco en el sistema."""

    hwnd: int
    pid: int
    process_name: str
    exe_path: str
    window_title: str
    timestamp_utc: str = field(default_factory=_utc_now_iso)

    def identity_key(self) -> tuple[int, int, str, str]:
        return (self.hwnd, self.pid, self.process_name.lower(), self.window_title)

    def to_dict(self) -> dict[str, Any]:
        return {
            "hwnd": self.hwnd,
            "pid": self.pid,
            "process_name": self.process_name,
            "exe_path": self.exe_path,
            "window_title": self.window_title,
            "timestamp_utc": self.timestamp_utc,
        }


@dataclass(frozen=True)
class WindowRule:
    """Regla declarativa que mapea una ventana/proceso activo a iluminacion RGBA en RAM."""

    id: str
    name: str
    enabled: bool = True
    priority: int = 100
    process_match: str = ""
    title_contains: str = ""
    lighting_mode: str = "zones"
    preset_id: str = ""
    zone_colors: dict[str, list[int]] = field(default_factory=dict)
    brightness_mode: str | None = None
    animation: dict[str, Any] | None = None

    def __post_init__(self) -> None:
        clean_id = sanitize_preset_slug(self.id or self.name)
        object.__setattr__(self, "id", clean_id)
        mode = (self.lighting_mode or "zones").strip().lower()
        if mode not in {"zones", "preset"}:
            raise ValueError(f"lighting_mode invalido en regla '{clean_id}': {mode}")
        object.__setattr__(self, "lighting_mode", mode)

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

        if not self.process_match.strip() and not self.title_contains.strip():
            raise ValueError(f"Regla '{clean_id}' debe especificar process_match o title_contains.")
        if mode == "preset" and not self.preset_id.strip():
            raise ValueError(f"Regla '{clean_id}' en modo 'preset' requiere preset_id.")
        object.__setattr__(self, "animation", normalize_rule_animation_spec(self.animation))

    def matches(self, info: ForegroundWindowInfo | None) -> bool:
        """Evalua si esta regla habilitada aplica a `info`."""
        if not self.enabled or info is None:
            return False

        proc_text = (info.process_name or "").strip().lower()
        title_text = (info.window_title or "").strip().lower()

        raw_procs = [p.strip().lower() for p in _SPLIT_PATTERNS_RE.split(self.process_match) if p.strip()]
        if raw_procs:
            if not proc_text:
                return False
            proc_matched = False
            for pat in raw_procs:
                has_wild = "*" in pat or "?" in pat
                if has_wild:
                    if fnmatch.fnmatchcase(proc_text, pat):
                        proc_matched = True
                        break
                elif proc_text == pat or (not pat.endswith(".exe") and proc_text == f"{pat}.exe"):
                    proc_matched = True
                    break
            if not proc_matched:
                return False

        raw_titles = [t.strip().lower() for t in self.title_contains.split("|") if t.strip()]
        if raw_titles:
            if not any(fragment in title_text for fragment in raw_titles):
                return False

        return True

    def resolve_pixels(self, profiles_dir: Path | None = None) -> tuple[list[RgbaPixel], str | None]:
        """Genera el frame de 119 LEDs RGBA y el modo brillo sugerido para capa `app_profile`."""
        if self.lighting_mode == "preset":
            loaded = load_lighting_preset(self.preset_id, profiles_dir=profiles_dir)
            mode = self.brightness_mode or loaded.get("brightness_mode")
            return list(loaded["pixels"]), mode

        frame = [RgbaPixel.transparent() for _ in range(LED_COUNT)]
        for zone_name, rgba in self.zone_colors.items():
            px = RgbaPixel(rgba[0], rgba[1], rgba[2], rgba[3])
            for led_idx in LED_REGIONS[zone_name]:
                frame[led_idx] = px
        return frame, self.brightness_mode

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "enabled": self.enabled,
            "priority": int(self.priority),
            "process_match": self.process_match,
            "title_contains": self.title_contains,
            "lighting_mode": self.lighting_mode,
            "preset_id": self.preset_id,
            "zone_colors": {k: list(v) for k, v in self.zone_colors.items()},
            "brightness_mode": self.brightness_mode,
            "animation": copy.deepcopy(self.animation) if self.animation is not None else None,
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> WindowRule:
        rule_id = str(raw.get("id") or raw.get("name") or "").strip()
        name = str(raw.get("name") or rule_id).strip()
        return cls(
            id=rule_id,
            name=name,
            enabled=bool(raw.get("enabled", True)),
            priority=int(raw.get("priority", 100)),
            process_match=str(raw.get("process_match", "")).strip(),
            title_contains=str(raw.get("title_contains", "")).strip(),
            lighting_mode=str(raw.get("lighting_mode", "zones")).strip().lower(),
            preset_id=str(raw.get("preset_id", "")).strip(),
            zone_colors=dict(raw.get("zone_colors") or {}),
            brightness_mode=raw.get("brightness_mode"),
            animation=raw.get("animation"),
        )


def default_window_rules() -> list[WindowRule]:
    """Catalogo inicial de reglas listas para editar/activar en CTRL-Studio."""
    return [
        WindowRule(
            id="vscode_dev",
            name="VS Code / Editores",
            enabled=True,
            priority=200,
            process_match="code.exe,cursor.exe,devenv.exe",
            lighting_mode="zones",
            zone_colors={
                "f_row": [0, 220, 255, 255],
                "underglow": [0, 120, 255, 255],
            },
            brightness_mode="BOOST",
        ),
        WindowRule(
            id="cad_bim",
            name="Revit / AutoCAD (BIM)",
            enabled=True,
            priority=220,
            process_match="revit.exe,acad.exe",
            lighting_mode="zones",
            zone_colors={
                "wasd": [255, 165, 0, 255],
                "f_row": [255, 220, 120, 255],
                "underglow": [255, 110, 0, 255],
            },
            brightness_mode="BOOST",
        ),
        WindowRule(
            id="browser_focus",
            name="Navegador Web",
            enabled=True,
            priority=120,
            process_match="chrome.exe,msedge.exe,firefox.exe",
            lighting_mode="zones",
            zone_colors={
                "underglow": [140, 200, 255, 255],
            },
            brightness_mode="ESTANDAR",
        ),
        WindowRule(
            id="terminal_ops",
            name="Terminal / PowerShell",
            enabled=True,
            priority=150,
            process_match="windowsterminal.exe,pwsh.exe,powershell.exe",
            lighting_mode="zones",
            zone_colors={
                "arrows": [0, 230, 118, 255],
                "underglow": [0, 190, 96, 255],
            },
            brightness_mode="BOOST",
        ),
    ]


def select_matching_rule(
    rules: Sequence[WindowRule],
    info: ForegroundWindowInfo | None,
) -> WindowRule | None:
    """Devuelve la regla habilitada de mayor prioridad/especificidad que coincide con `info`."""
    if info is None:
        return None
    ordered = sorted(
        rules,
        key=lambda r: (-int(r.priority), 0 if r.title_contains.strip() else 1, r.id),
    )
    for rule in ordered:
        if rule.matches(info):
            return rule
    return None


def load_window_profiles_store(
    profiles_dir: Path | None = None,
) -> tuple[dict[str, Any], list[WindowRule]]:
    """Lee configuracion y reglas de `profiles/app_profiles.json` sin escribir en disco."""
    root = (profiles_dir or PROFILES_DIR).resolve()
    target = (root / DEFAULT_PROFILES_FILENAME).resolve()
    if not target.is_relative_to(root) or not target.is_file():
        return {"auto_enabled": False}, default_window_rules()

    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
        rules = [WindowRule.from_dict(item) for item in raw.get("rules", []) if isinstance(item, dict)]
        settings = {
            "auto_enabled": bool(raw.get("auto_enabled", False)),
        }
        return settings, rules
    except (OSError, json.JSONDecodeError, ValueError):
        return {"auto_enabled": False}, default_window_rules()


def save_window_profiles_store(
    rules: Sequence[WindowRule],
    *,
    auto_enabled: bool = False,
    profiles_dir: Path | None = None,
) -> Path:
    """Persiste las reglas y bandera `auto_enabled` en `profiles/app_profiles.json`."""
    root = (profiles_dir or PROFILES_DIR).resolve()
    root.mkdir(parents=True, exist_ok=True)
    target = (root / DEFAULT_PROFILES_FILENAME).resolve()
    if not target.is_relative_to(root):
        raise ValueError("Ruta de perfiles fuera de profiles/.")

    payload = {
        "schema": "ctrl_studio_app_profiles_v1",
        "auto_enabled": bool(auto_enabled),
        "rules": [rule.to_dict() for rule in rules],
    }
    target.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return target


def _query_process_image_win32(pid: int) -> tuple[str, str]:
    """Obtiene `(process_name, exe_path)` sin requerir privilegios de administrador."""
    if sys.platform != "win32" or pid <= 0:
        return "", ""
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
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

    handle = kernel32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return "", ""
    try:
        buf_size = wintypes.DWORD(1024)
        buf = ctypes.create_unicode_buffer(buf_size.value)
        ok = kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(buf_size))
        if not ok:
            return "", ""
        exe_path = buf.value
        return Path(exe_path).name.lower(), exe_path
    finally:
        kernel32.CloseHandle(handle)


def _resolve_uwp_child_pid(user32: Any, parent_hwnd: int, owner_pid: int) -> int:
    """En ventanas UWP alojadas en ApplicationFrameHost.exe, resuelve el PID real del hijo CoreWindow."""
    enum_proc_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.EnumChildWindows.argtypes = [wintypes.HWND, enum_proc_type, wintypes.LPARAM]
    user32.EnumChildWindows.restype = wintypes.BOOL
    found_pid = [owner_pid]

    def _child_cb(child_hwnd: int, _lparam: int) -> bool:
        child_pid = wintypes.DWORD(0)
        user32.GetWindowThreadProcessId(child_hwnd, ctypes.byref(child_pid))
        if child_pid.value and int(child_pid.value) != owner_pid:
            found_pid[0] = int(child_pid.value)
            return False
        return True

    cb = enum_proc_type(_child_cb)
    user32.EnumChildWindows(parent_hwnd, cb, 0)
    return found_pid[0]


def _read_window_info_by_hwnd(hwnd: int) -> ForegroundWindowInfo | None:
    if sys.platform != "win32" or not hwnd:
        return None
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    user32.GetWindowTextLengthW.restype = ctypes.c_int
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetWindowTextW.restype = ctypes.c_int
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD

    title_len = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(max(1, title_len + 2))
    user32.GetWindowTextW(hwnd, buf, len(buf))
    title = buf.value.strip()

    pid = wintypes.DWORD(0)
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    resolved_pid = int(pid.value)
    proc_name, exe_path = _query_process_image_win32(resolved_pid)
    if proc_name == "applicationframehost.exe":
        child_pid = _resolve_uwp_child_pid(user32, hwnd, resolved_pid)
        if child_pid != resolved_pid:
            child_proc, child_exe = _query_process_image_win32(child_pid)
            if child_proc:
                resolved_pid, proc_name, exe_path = child_pid, child_proc, child_exe
    return ForegroundWindowInfo(
        hwnd=int(hwnd),
        pid=resolved_pid,
        process_name=proc_name,
        exe_path=exe_path,
        window_title=title,
    )


def get_foreground_window_win32() -> ForegroundWindowInfo | None:
    """Lee la ventana en primer plano de Windows mediante `ctypes` user32/kernel32."""
    if sys.platform != "win32":
        return None
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.GetForegroundWindow.argtypes = []
    user32.GetForegroundWindow.restype = wintypes.HWND
    hwnd = int(user32.GetForegroundWindow() or 0)
    if hwnd == 0:
        return None
    return _read_window_info_by_hwnd(hwnd)


def enumerate_open_windows_win32(limit: int = 40) -> list[dict[str, Any]]:
    """Lista ventanas visibles con titulo para seleccionar `.exe` desde la UI."""
    if sys.platform != "win32":
        return []
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    enum_proc_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.EnumWindows.argtypes = [enum_proc_type, wintypes.LPARAM]
    user32.EnumWindows.restype = wintypes.BOOL
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.IsWindowVisible.restype = wintypes.BOOL

    items: list[dict[str, Any]] = []
    seen_pairs: set[tuple[str, str]] = set()

    def _callback(hwnd: int, _lparam: int) -> bool:
        if not user32.IsWindowVisible(hwnd):
            return True
        info = _read_window_info_by_hwnd(int(hwnd))
        if info is None or not info.window_title or not info.process_name:
            return True
        dedup_key = (info.process_name, info.window_title[:80])
        if dedup_key in seen_pairs:
            return True
        seen_pairs.add(dedup_key)
        items.append(info.to_dict())
        return len(items) < limit

    cb = enum_proc_type(_callback)
    user32.EnumWindows(cb, 0)
    items.sort(key=lambda item: (item["process_name"], item["window_title"]))
    return items


class WindowMonitor:
    """Observador de foco de ventana (SetWinEventHook + respaldo de titulo ligero)."""

    def __init__(
        self,
        on_change: Callable[[ForegroundWindowInfo | None], None],
        *,
        foreground_provider: Callable[[], ForegroundWindowInfo | None] | None = None,
        poll_interval_s: float = 0.25,
        use_win_event_hook: bool | None = None,
    ) -> None:
        self._on_change = on_change
        self._provider = foreground_provider or get_foreground_window_win32
        self._using_custom_provider = foreground_provider is not None
        self.poll_interval_s = max(0.05, float(poll_interval_s))
        self._use_hook = (
            (sys.platform == "win32" and not self._using_custom_provider)
            if use_win_event_hook is None
            else bool(use_win_event_hook and sys.platform == "win32")
        )
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()
        self._last_identity: tuple[int, int, str, str] | None = None
        self._last_info: ForegroundWindowInfo | None = None
        self._win_event_cb: Any = None
        self._wake_event: int | None = None

    @property
    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    @property
    def last_info(self) -> ForegroundWindowInfo | None:
        with self._lock:
            return self._last_info

    def sample_once(self, *, force_notify: bool = False) -> ForegroundWindowInfo | None:
        """Toma una instantanea unica e invoca `on_change` solo si hubo cambio."""
        info = self._provider()
        identity = info.identity_key() if info is not None else None
        changed = False
        with self._lock:
            if force_notify or identity != self._last_identity:
                self._last_identity = identity
                self._last_info = info
                changed = True
        if changed:
            self._on_change(info)
        return info

    def start(self) -> None:
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._stop_event.clear()
            target = self._hook_loop if self._use_hook else self._poll_loop
            self._thread = threading.Thread(
                target=target,
                name="ctrl-window-monitor",
                daemon=True,
            )
            self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        wake_handle = self._wake_event
        if wake_handle and sys.platform == "win32":
            try:
                ctypes.WinDLL("kernel32", use_last_error=True).SetEvent(wake_handle)
            except OSError:
                pass
        thread = self._thread
        if thread is not None:
            thread.join(timeout=1.5)
            self._thread = None

    def _poll_loop(self) -> None:
        self.sample_once(force_notify=False)
        while not self._stop_event.wait(self.poll_interval_s):
            self.sample_once(force_notify=False)

    def _hook_loop(self) -> None:
        """Hilo dedicado con `SetWinEventHook(EVENT_SYSTEM_FOREGROUND)` y pump Win32."""
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

        win_event_proc = ctypes.WINFUNCTYPE(
            None,
            wintypes.HANDLE,
            wintypes.DWORD,
            wintypes.HWND,
            wintypes.LONG,
            wintypes.LONG,
            wintypes.DWORD,
            wintypes.DWORD,
        )
        user32.SetWinEventHook.argtypes = [
            wintypes.DWORD,
            wintypes.DWORD,
            wintypes.HMODULE,
            win_event_proc,
            wintypes.DWORD,
            wintypes.DWORD,
            wintypes.DWORD,
        ]
        user32.SetWinEventHook.restype = wintypes.HANDLE
        user32.UnhookWinEvent.argtypes = [wintypes.HANDLE]
        user32.UnhookWinEvent.restype = wintypes.BOOL
        user32.PeekMessageW.argtypes = [
            ctypes.POINTER(wintypes.MSG),
            wintypes.HWND,
            wintypes.UINT,
            wintypes.UINT,
            wintypes.UINT,
        ]
        user32.PeekMessageW.restype = wintypes.BOOL
        user32.MsgWaitForMultipleObjects.argtypes = [
            wintypes.DWORD,
            ctypes.POINTER(wintypes.HANDLE),
            wintypes.BOOL,
            wintypes.DWORD,
            wintypes.DWORD,
        ]
        user32.MsgWaitForMultipleObjects.restype = wintypes.DWORD
        kernel32.CreateEventW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR]
        kernel32.CreateEventW.restype = wintypes.HANDLE
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL

        wake_handle = kernel32.CreateEventW(None, True, False, None)
        self._wake_event = wake_handle

        def _on_win_event(
            _hook: int,
            _event: int,
            _hwnd: int,
            _id_obj: int,
            _id_child: int,
            _thread_id: int,
            _time_ms: int,
        ) -> None:
            if not self._stop_event.is_set():
                self.sample_once(force_notify=False)

        self._win_event_cb = win_event_proc(_on_win_event)
        hook_handle = user32.SetWinEventHook(
            _EVENT_SYSTEM_FOREGROUND,
            _EVENT_SYSTEM_FOREGROUND,
            0,
            self._win_event_cb,
            0,
            0,
            _WINEVENT_OUTOFCONTEXT,
        )
        if not hook_handle:
            if wake_handle:
                kernel32.CloseHandle(wake_handle)
                self._wake_event = None
            self._poll_loop()
            return

        msg = wintypes.MSG()
        wait_arr = (wintypes.HANDLE * 1)(wake_handle) if wake_handle else None
        poll_ms = max(50, int(self.poll_interval_s * 1000))
        try:
            self.sample_once(force_notify=False)
            while not self._stop_event.is_set():
                while user32.PeekMessageW(ctypes.byref(msg), 0, 0, 0, _PM_REMOVE):
                    user32.TranslateMessage(ctypes.byref(msg))
                    user32.DispatchMessageW(ctypes.byref(msg))
                if self._stop_event.is_set():
                    break
                rc = user32.MsgWaitForMultipleObjects(
                    1 if wait_arr is not None else 0,
                    wait_arr,
                    False,
                    poll_ms,
                    _QS_ALLINPUT,
                )
                if rc == 0 or rc == _WAIT_FAILED:
                    break
                if rc == _WAIT_TIMEOUT:
                    # Respaldo liviano para detectar cambios de pestana/titulo dentro del mismo HWND.
                    self.sample_once(force_notify=False)
        finally:
            user32.UnhookWinEvent(hook_handle)
            self._win_event_cb = None
            if wake_handle:
                kernel32.CloseHandle(wake_handle)
                self._wake_event = None
