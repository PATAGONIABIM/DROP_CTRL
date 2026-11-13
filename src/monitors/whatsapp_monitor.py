"""Monitor nativo de WhatsApp Desktop via WinRT UserNotificationListener con fallback SQLite RO (0 deps)."""

from __future__ import annotations

import base64
import copy
from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import threading
import time
from typing import Any, Callable, Sequence

from src.config import DEFAULT_WHATSAPP_AUMID
from src.compositor import (
    PROFILES_DIR,
    normalize_rule_animation_spec,
    sanitize_preset_slug,
)
from src.monitors.window_monitor import ForegroundWindowInfo
from src.xap_hid import KEY_LED_INDEX, LED_COUNT, LED_REGIONS, RgbaPixel

DEFAULT_WHATSAPP_CONFIG_FILENAME = "whatsapp_config.json"
VALID_WHATSAPP_BACKENDS = {"auto", "winrt", "sqlite_ro"}
WHATSAPP_GREEN_RGBA: list[int] = [37, 211, 102, 255]

_CREATE_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0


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
        raise ValueError(f"Color hex invalido en config WhatsApp: {raw!r}")
    if isinstance(raw, (list, tuple)) and len(raw) in (3, 4):
        a = int(raw[3]) if len(raw) == 4 else 255
        px = RgbaPixel(int(raw[0]), int(raw[1]), int(raw[2]), a)
        return [px.r, px.g, px.b, px.a]
    raise ValueError(f"Color RGBA invalido en config WhatsApp: {raw!r}")


def get_wpn_database_path() -> Path:
    """Ruta estandar de Windows Push Notifications DB del usuario actual."""
    local_app = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(local_app) / "Microsoft" / "Windows" / "Notifications" / "wpndatabase.db"


def is_whatsapp_window(info: ForegroundWindowInfo | None) -> bool:
    """Detecta si el foco activo pertenece a WhatsApp Desktop (UWP o Win32)."""
    if info is None:
        return False
    proc = (info.process_name or "").strip().lower()
    exe = (info.exe_path or "").strip().lower()
    title = (info.window_title or "").strip().lower()
    if "whatsapp" in proc or "whatsapp" in exe:
        return True
    if proc == "applicationframehost.exe" and "whatsapp" in title:
        return True
    if title == "whatsapp" or title.endswith(" - whatsapp"):
        return True
    return False


@dataclass(frozen=True)
class WhatsappNotificationSnapshot:
    """Metadatos anonimizados de notificaciones pendientes (sin cuerpos de chat ni remitentes)."""

    backend: str
    access_status: str
    unread_count: int
    notification_ids: tuple[int, ...] = ()
    matched_aumids: tuple[str, ...] = ()
    total_system_toasts: int = 0
    error: str = ""
    timestamp_utc: str = field(default_factory=_utc_now_iso)

    @property
    def ok(self) -> bool:
        if self.backend == "winrt":
            return self.access_status == "Allowed" and not self.error
        return self.access_status in {"Allowed", "SQLiteRO"} and not self.error

    def to_dict(self) -> dict[str, Any]:
        return {
            "backend": self.backend,
            "access_status": self.access_status,
            "unread_count": self.unread_count,
            "notification_ids": list(self.notification_ids),
            "matched_aumids": list(self.matched_aumids),
            "total_system_toasts": self.total_system_toasts,
            "error": self.error,
            "ok": self.ok,
            "timestamp_utc": self.timestamp_utc,
        }


@dataclass(frozen=True)
class WhatsappMonitorConfig:
    """Configuracion persistente del indicador LED para WhatsApp Desktop (solo preferencias)."""

    auto_enabled: bool = False
    backend_mode: str = "auto"
    aumid: str = DEFAULT_WHATSAPP_AUMID
    include_any_whatsapp: bool = True
    poll_interval_s: float = 1.5
    auto_clear_on_focus: bool = True
    ttl_seconds: int = 0
    brightness_mode: str | None = "BOOST"
    zone_colors: dict[str, list[int]] = field(
        default_factory=lambda: {
            "indicators": list(WHATSAPP_GREEN_RGBA),
            "underglow": list(WHATSAPP_GREEN_RGBA),
        }
    )
    led_indices: list[int] = field(default_factory=list)
    led_color: list[int] | None = None
    animation: dict[str, Any] | None = None

    def __post_init__(self) -> None:
        bmode = (self.backend_mode or "auto").strip().lower()
        if bmode not in VALID_WHATSAPP_BACKENDS:
            raise ValueError(f"backend_mode invalido para WhatsApp: {bmode}")
        object.__setattr__(self, "backend_mode", bmode)

        clean_aumid = (self.aumid or DEFAULT_WHATSAPP_AUMID).strip()
        object.__setattr__(self, "aumid", clean_aumid or DEFAULT_WHATSAPP_AUMID)

        poll = max(0.5, min(30.0, float(self.poll_interval_s or 1.5)))
        object.__setattr__(self, "poll_interval_s", round(poll, 2))

        ttl = max(0, min(3600, int(self.ttl_seconds or 0)))
        object.__setattr__(self, "ttl_seconds", ttl)

        if self.brightness_mode is not None and str(self.brightness_mode).strip():
            bm = str(self.brightness_mode).strip().upper()
            if bm not in {"ESTANDAR", "BOOST"}:
                raise ValueError(f"brightness_mode invalido en config WhatsApp: {bm}")
            object.__setattr__(self, "brightness_mode", bm)
        else:
            object.__setattr__(self, "brightness_mode", None)

        norm_zones: dict[str, list[int]] = {}
        for zname, raw_col in (self.zone_colors or {}).items():
            if zname not in LED_REGIONS:
                raise ValueError(f"Zona LED desconocida en config WhatsApp: {zname}")
            norm_zones[zname] = _parse_rgba(raw_col)
        object.__setattr__(self, "zone_colors", norm_zones)

        cleaned_leds: list[int] = []
        for raw_idx in self.led_indices or []:
            idx = int(raw_idx)
            if not 0 <= idx < LED_COUNT:
                raise ValueError(f"Indice LED fuera de rango (0..118): {idx}")
            if idx not in cleaned_leds:
                cleaned_leds.append(idx)
        object.__setattr__(self, "led_indices", cleaned_leds)

        if self.led_color is not None:
            object.__setattr__(self, "led_color", _parse_rgba(self.led_color))
        elif cleaned_leds:
            object.__setattr__(self, "led_color", list(WHATSAPP_GREEN_RGBA))

        object.__setattr__(self, "animation", normalize_rule_animation_spec(self.animation))

    def resolve_pixels(self) -> list[RgbaPixel]:
        """Genera la mascara RGBA (alpha=0 en LEDs no asignados) para capa `whatsapp` (prioridad 400)."""
        pixels = [RgbaPixel.transparent() for _ in range(LED_COUNT)]
        if not self.zone_colors and not self.led_indices:
            px = RgbaPixel(*WHATSAPP_GREEN_RGBA)
            for idx in LED_REGIONS["indicators"] + LED_REGIONS["underglow"]:
                pixels[idx] = px
            return pixels

        for zname, rgba in self.zone_colors.items():
            if zname in LED_REGIONS:
                px = RgbaPixel(*_parse_rgba(rgba))
                for idx in LED_REGIONS[zname]:
                    pixels[idx] = px

        if self.led_indices:
            px_led = RgbaPixel(*(self.led_color or WHATSAPP_GREEN_RGBA))
            for idx in self.led_indices:
                pixels[idx] = px_led

        return pixels

    def to_dict(self) -> dict[str, Any]:
        return {
            "auto_enabled": self.auto_enabled,
            "backend_mode": self.backend_mode,
            "aumid": self.aumid,
            "include_any_whatsapp": self.include_any_whatsapp,
            "poll_interval_s": self.poll_interval_s,
            "auto_clear_on_focus": self.auto_clear_on_focus,
            "ttl_seconds": self.ttl_seconds,
            "brightness_mode": self.brightness_mode,
            "zone_colors": {k: list(v) for k, v in self.zone_colors.items()},
            "led_indices": list(self.led_indices),
            "led_color": list(self.led_color) if self.led_color else None,
            "animation": copy.deepcopy(self.animation) if self.animation is not None else None,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> WhatsappMonitorConfig:
        if not isinstance(data, dict):
            raise ValueError("La configuracion de WhatsApp debe ser un objeto JSON.")
        return cls(
            auto_enabled=bool(data.get("auto_enabled", False)),
            backend_mode=str(data.get("backend_mode", "auto")).strip(),
            aumid=str(data.get("aumid", DEFAULT_WHATSAPP_AUMID)).strip(),
            include_any_whatsapp=bool(data.get("include_any_whatsapp", True)),
            poll_interval_s=float(data.get("poll_interval_s", 1.5) or 1.5),
            auto_clear_on_focus=bool(data.get("auto_clear_on_focus", True)),
            ttl_seconds=int(data.get("ttl_seconds", 0) or 0),
            brightness_mode=data.get("brightness_mode"),
            zone_colors=dict(
                data.get("zone_colors")
                if "zone_colors" in data
                else {
                    "indicators": list(WHATSAPP_GREEN_RGBA),
                    "underglow": list(WHATSAPP_GREEN_RGBA),
                }
            ),
            led_indices=list(data.get("led_indices") or []),
            led_color=data.get("led_color"),
            animation=data.get("animation"),
        )


def load_whatsapp_config_store(
    profiles_dir: Path | None = None,
    *,
    default_aumid: str = DEFAULT_WHATSAPP_AUMID,
    default_poll_s: float = 1.5,
) -> WhatsappMonitorConfig:
    """Carga `profiles/whatsapp_config.json` o crea la configuracion inicial segura."""
    target_dir = (profiles_dir or PROFILES_DIR).resolve()
    target_dir.mkdir(parents=True, exist_ok=True)
    path = target_dir / DEFAULT_WHATSAPP_CONFIG_FILENAME
    if not path.is_file():
        cfg = WhatsappMonitorConfig(
            aumid=default_aumid or DEFAULT_WHATSAPP_AUMID,
            poll_interval_s=default_poll_s or 1.5,
        )
        save_whatsapp_config_store(cfg, profiles_dir=target_dir)
        return cfg

    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return WhatsappMonitorConfig.from_dict(raw)
    except (OSError, ValueError, json.JSONDecodeError):
        return WhatsappMonitorConfig(
            aumid=default_aumid or DEFAULT_WHATSAPP_AUMID,
            poll_interval_s=default_poll_s or 1.5,
        )


def save_whatsapp_config_store(
    cfg: WhatsappMonitorConfig,
    profiles_dir: Path | None = None,
) -> Path:
    """Guarda unicamente preferencias visuales/AUMID (cero mensajes) en `profiles/whatsapp_config.json`."""
    target_dir = (profiles_dir or PROFILES_DIR).resolve()
    target_dir.mkdir(parents=True, exist_ok=True)
    path = target_dir / DEFAULT_WHATSAPP_CONFIG_FILENAME
    payload = {
        "schema": "ctrl_studio.whatsapp_config.v1",
        "updated_utc": _utc_now_iso(),
        **cfg.to_dict(),
    }
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)
    return path


def _matches_aumid(candidate: str, target_aumid: str, *, include_any_whatsapp: bool) -> bool:
    cand = (candidate or "").strip().lower()
    if not cand:
        return False
    target = (target_aumid or "").strip().lower()
    if target and cand == target:
        return True
    if include_any_whatsapp and "whatsapp" in cand:
        return True
    return False


def _open_sqlite_readonly(db_path: Path) -> sqlite3.Connection:
    resolved = db_path.resolve()
    try:
        conn = sqlite3.connect(f"file:{resolved}?mode=ro", uri=True, timeout=0.6)
        conn.execute("PRAGMA query_only = ON")
        return conn
    except sqlite3.Error:
        conn = sqlite3.connect(f"file:{resolved}?mode=ro&immutable=1", uri=True, timeout=0.6)
        conn.execute("PRAGMA query_only = ON")
        return conn


def list_whatsapp_handlers_sqlite_ro(db_path: Path | None = None) -> list[dict[str, Any]]:
    """Lista los handlers AUMID relacionados con WhatsApp sin leer payloads ni chats."""
    target_db = db_path or get_wpn_database_path()
    if not target_db.is_file():
        return []
    conn: sqlite3.Connection | None = None
    try:
        conn = _open_sqlite_readonly(target_db)
        rows = conn.execute(
            """
            SELECT RecordId, PrimaryId, HandlerType
            FROM NotificationHandler
            WHERE PrimaryId LIKE '%WhatsApp%' OR PrimaryId LIKE '%whatsapp%'
            ORDER BY RecordId ASC
            """
        ).fetchall()
        return [
            {
                "record_id": int(r[0]),
                "aumid": str(r[1]),
                "handler_type": str(r[2] or ""),
            }
            for r in rows
        ]
    except sqlite3.Error:
        return []
    finally:
        if conn is not None:
            conn.close()


def query_whatsapp_sqlite_ro(
    aumid: str = DEFAULT_WHATSAPP_AUMID,
    *,
    include_any_whatsapp: bool = True,
    db_path: Path | None = None,
) -> WhatsappNotificationSnapshot:
    """Lee unicamente contadores e IDs anonimos de toast en `wpndatabase.db` (sin tocar `Payload`)."""
    target_db = db_path or get_wpn_database_path()
    if not target_db.is_file():
        return WhatsappNotificationSnapshot(
            backend="sqlite_ro",
            access_status="Unavailable",
            unread_count=0,
            error=f"No existe base wpndatabase.db en {target_db}",
        )

    conn: sqlite3.Connection | None = None
    try:
        conn = _open_sqlite_readonly(target_db)
        handlers = conn.execute(
            """
            SELECT RecordId, PrimaryId
            FROM NotificationHandler
            WHERE PrimaryId = ? OR PrimaryId LIKE '%WhatsApp%' OR PrimaryId LIKE '%whatsapp%'
            """,
            (aumid,),
        ).fetchall()

        matched_handler_ids: list[int] = []
        matched_aumids: list[str] = []
        for rec_id, primary_id in handlers:
            pid_str = str(primary_id or "")
            if _matches_aumid(pid_str, aumid, include_any_whatsapp=include_any_whatsapp):
                matched_handler_ids.append(int(rec_id))
                if pid_str not in matched_aumids:
                    matched_aumids.append(pid_str)

        total_toasts_row = conn.execute(
            "SELECT COUNT(*) FROM Notification WHERE Type = 'toast'"
        ).fetchone()
        total_toasts = int(total_toasts_row[0]) if total_toasts_row else 0

        if not matched_handler_ids:
            return WhatsappNotificationSnapshot(
                backend="sqlite_ro",
                access_status="SQLiteRO",
                unread_count=0,
                notification_ids=(),
                matched_aumids=(),
                total_system_toasts=total_toasts,
            )

        placeholders = ",".join("?" for _ in matched_handler_ids)
        rows = conn.execute(
            f"""
            SELECT n.[Id]
            FROM Notification n
            WHERE n.HandlerId IN ({placeholders}) AND n.Type = 'toast'
            ORDER BY n.[Id] ASC
            """,
            tuple(matched_handler_ids),
        ).fetchall()
        notif_ids = tuple(int(r[0]) for r in rows if r[0] is not None)
        return WhatsappNotificationSnapshot(
            backend="sqlite_ro",
            access_status="SQLiteRO",
            unread_count=len(notif_ids),
            notification_ids=notif_ids,
            matched_aumids=tuple(matched_aumids),
            total_system_toasts=total_toasts,
        )
    except sqlite3.Error as exc:
        return WhatsappNotificationSnapshot(
            backend="sqlite_ro",
            access_status="Error",
            unread_count=0,
            error=str(exc),
        )
    finally:
        if conn is not None:
            conn.close()


_PS_WINRT_WORKER = r'''
$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.Runtime.WindowsRuntime | Out-Null
$null = [Windows.UI.Notifications.Management.UserNotificationListener, Windows.UI.Notifications, ContentType = WindowsRuntime]
$null = [Windows.UI.Notifications.NotificationKinds, Windows.UI.Notifications, ContentType = WindowsRuntime]
$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq "AsTask" -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -like "IAsyncOperation*" -and $_.IsGenericMethodDefinition
}) | Select-Object -First 1
function Await($WinRtTask, $ResultType) {
    $asTask = $asTaskGeneric.MakeGenericMethod($ResultType)
    $netTask = $asTask.Invoke($null, @($WinRtTask))
    $netTask.Wait(-1) | Out-Null
    return $netTask.Result
}
$listener = [Windows.UI.Notifications.Management.UserNotificationListener]::Current
$access = Await ($listener.RequestAccessAsync()) ([Windows.UI.Notifications.Management.UserNotificationListenerAccessStatus])
while ($true) {
    $line = [Console]::In.ReadLine()
    if ($null -eq $line -or $line -eq "QUIT") { break }
    $notifs = Await ($listener.GetNotificationsAsync([Windows.UI.Notifications.NotificationKinds]::Toast)) ([System.Collections.Generic.IReadOnlyList[Windows.UI.Notifications.UserNotification]])
    $items = @()
    foreach ($n in $notifs) {
        $aid = ""
        if ($n.AppInfo) { $aid = [string]$n.AppInfo.AppUserModelId }
        if ($aid -ne "") {
            $items += @{ id = [int64]$n.Id; aumid = $aid }
        }
    }
    $obj = @{
        access_status = [string]$access
        total_toasts = [int]$notifs.Count
        items = $items
    }
    [Console]::Out.WriteLine(($obj | ConvertTo-Json -Compress -Depth 4))
    [Console]::Out.Flush()
}
'''


class WinRtNotificationWorker:
    """Subproceso persistente hidden de Windows PowerShell para WinRT UserNotificationListener (solo IDs/AUMID)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._proc: subprocess.Popen[str] | None = None

    def _ensure_started(self) -> subprocess.Popen[str]:
        if sys.platform != "win32":
            raise OSError("WinRT solo disponible en Windows.")
        if self._proc is not None and self._proc.poll() is None:
            return self._proc
        encoded = base64.b64encode(_PS_WINRT_WORKER.encode("utf-16-le")).decode("ascii")
        self._proc = subprocess.Popen(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            creationflags=_CREATE_NO_WINDOW,
        )
        return self._proc

    def query(
        self,
        aumid: str = DEFAULT_WHATSAPP_AUMID,
        *,
        include_any_whatsapp: bool = True,
    ) -> WhatsappNotificationSnapshot:
        """Consulta WinRT devolviendo solo acceso, AUMID e IDs de toast (sin leer contenido visual)."""
        if sys.platform != "win32":
            return WhatsappNotificationSnapshot(
                backend="winrt",
                access_status="Unavailable",
                unread_count=0,
                error="WinRT no disponible fuera de Windows",
            )
        with self._lock:
            try:
                proc = self._ensure_started()
                assert proc.stdin is not None and proc.stdout is not None
                proc.stdin.write("POLL\n")
                proc.stdin.flush()
                raw_line = proc.stdout.readline().strip()
                if not raw_line:
                    self.close()
                    return WhatsappNotificationSnapshot(
                        backend="winrt",
                        access_status="Unavailable",
                        unread_count=0,
                        error="Worker WinRT devolvio salida vacia",
                    )
                data = json.loads(raw_line)
                access = str(data.get("access_status", "Unspecified"))
                total_toasts = int(data.get("total_toasts", 0) or 0)
                items = data.get("items") or []
                if isinstance(items, dict):
                    items = [items]

                matched_ids: list[int] = []
                matched_aumids: list[str] = []
                for item in items:
                    aid = str(item.get("aumid", "")).strip()
                    if _matches_aumid(aid, aumid, include_any_whatsapp=include_any_whatsapp):
                        if item.get("id") is not None:
                            matched_ids.append(int(item["id"]))
                        if aid not in matched_aumids:
                            matched_aumids.append(aid)

                return WhatsappNotificationSnapshot(
                    backend="winrt",
                    access_status=access,
                    unread_count=len(matched_ids),
                    notification_ids=tuple(sorted(set(matched_ids))),
                    matched_aumids=tuple(matched_aumids),
                    total_system_toasts=total_toasts,
                )
            except (OSError, ValueError, json.JSONDecodeError) as exc:
                self.close()
                return WhatsappNotificationSnapshot(
                    backend="winrt",
                    access_status="Error",
                    unread_count=0,
                    error=str(exc),
                )

    def close(self) -> None:
        proc = self._proc
        self._proc = None
        if proc is None:
            return
        try:
            if proc.poll() is None and proc.stdin is not None:
                proc.stdin.write("QUIT\n")
                proc.stdin.flush()
                proc.wait(timeout=1.0)
        except (OSError, subprocess.TimeoutExpired):
            try:
                proc.kill()
            except OSError:
                pass


class WhatsappMonitor:
    """Observador no intrusivo de avisos pendientes de WhatsApp en capa `whatsapp` (prioridad 400)."""

    def __init__(
        self,
        on_state_change: Callable[[dict[str, Any]], None],
        *,
        winrt_provider: Callable[[str, bool], WhatsappNotificationSnapshot] | None = None,
        sqlite_provider: Callable[[str, bool], WhatsappNotificationSnapshot] | None = None,
    ) -> None:
        self._on_state_change = on_state_change
        self._own_winrt_worker: WinRtNotificationWorker | None = None
        if winrt_provider is None:
            self._own_winrt_worker = WinRtNotificationWorker()
            self._winrt_provider = lambda aumid, any_wa: self._own_winrt_worker.query(
                aumid, include_any_whatsapp=any_wa
            )
        else:
            self._winrt_provider = winrt_provider

        if sqlite_provider is None:
            self._sqlite_provider = lambda aumid, any_wa: query_whatsapp_sqlite_ro(
                aumid, include_any_whatsapp=any_wa
            )
        else:
            self._sqlite_provider = sqlite_provider

        self._lock = threading.RLock()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

        self._last_snapshot: WhatsappNotificationSnapshot | None = None
        self._winrt_access_status: str = "Unknown"
        self._backend_active: str = "idle"
        self._fallback_reason: str = ""

        self._active_pending: bool = False
        self._unread_count: int = 0
        self._active_ids: tuple[int, ...] = ()
        self._seen_ids: set[int] = set()
        self._simulated_count: int = 0
        self._expires_epoch: float | None = None
        self._last_event_utc: str | None = None
        self._last_cleared_utc: str | None = None

    @property
    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def get_runtime_state(self) -> dict[str, Any]:
        with self._lock:
            return {
                "monitor_running": self.is_running,
                "backend_active": self._backend_active,
                "winrt_access_status": self._winrt_access_status,
                "fallback_reason": self._fallback_reason,
                "pending": self._active_pending,
                "unread_count": self._unread_count,
                "active_notification_ids": list(self._active_ids),
                "seen_ids_count": len(self._seen_ids),
                "simulated_count": self._simulated_count,
                "expires_epoch": self._expires_epoch,
                "last_event_utc": self._last_event_utc,
                "last_cleared_utc": self._last_cleared_utc,
                "last_snapshot": self._last_snapshot.to_dict() if self._last_snapshot else None,
            }

    def query_backend(self, cfg: WhatsappMonitorConfig) -> WhatsappNotificationSnapshot:
        """Consulta WinRT (primario) o SQLite RO (fallback automatico cuando WinRT falla/niega)."""
        mode = cfg.backend_mode
        if mode == "sqlite_ro":
            snap = self._sqlite_provider(cfg.aumid, cfg.include_any_whatsapp)
            with self._lock:
                self._backend_active = "sqlite_ro"
                self._fallback_reason = "Modo SQLite RO seleccionado manualmente"
                self._last_snapshot = snap
            return snap

        winrt_snap = self._winrt_provider(cfg.aumid, cfg.include_any_whatsapp)
        with self._lock:
            self._winrt_access_status = winrt_snap.access_status

        if winrt_snap.ok:
            with self._lock:
                self._backend_active = "winrt"
                self._fallback_reason = ""
                self._last_snapshot = winrt_snap
            return winrt_snap

        if mode == "winrt":
            with self._lock:
                self._backend_active = "winrt_unavailable"
                self._fallback_reason = winrt_snap.error or f"WinRT access={winrt_snap.access_status}"
                self._last_snapshot = winrt_snap
            return winrt_snap

        # Modo 'auto': fallback limpio a lectura SQLite RO de wpndatabase.db
        sql_snap = self._sqlite_provider(cfg.aumid, cfg.include_any_whatsapp)
        with self._lock:
            self._backend_active = "sqlite_ro_fallback"
            self._fallback_reason = (
                winrt_snap.error or f"WinRT estado={winrt_snap.access_status}"
            )
            self._last_snapshot = sql_snap
        return sql_snap

    def probe_winrt(self, cfg: WhatsappMonitorConfig) -> WhatsappNotificationSnapshot:
        snap = self._winrt_provider(cfg.aumid, cfg.include_any_whatsapp)
        with self._lock:
            self._winrt_access_status = snap.access_status
            if snap.ok:
                self._backend_active = "winrt"
                self._fallback_reason = ""
                self._last_snapshot = snap
        return snap

    def probe_sqlite(self, cfg: WhatsappMonitorConfig) -> WhatsappNotificationSnapshot:
        snap = self._sqlite_provider(cfg.aumid, cfg.include_any_whatsapp)
        with self._lock:
            self._last_snapshot = snap
        return snap

    def mark_seen_and_clear(self, *, reason: str = "Aviso WhatsApp reconocido") -> dict[str, Any]:
        changed = False
        with self._lock:
            for nid in self._active_ids:
                self._seen_ids.add(nid)
            if self._active_pending or self._simulated_count > 0 or self._unread_count > 0:
                changed = True
            self._active_pending = False
            self._unread_count = 0
            self._simulated_count = 0
            self._expires_epoch = None
            self._last_cleared_utc = _utc_now_iso()
            state = self.get_runtime_state()
        if changed:
            self._on_state_change({"event": "cleared", "reason": reason, **state})
        return {"changed": changed, **state}

    def simulate_notification(self, cfg: WhatsappMonitorConfig, count: int = 1) -> dict[str, Any]:
        now = time.time()
        clean_cnt = max(1, min(99, int(count or 1)))
        with self._lock:
            self._simulated_count = clean_cnt
            self._unread_count = clean_cnt
            self._active_pending = True
            self._expires_epoch = (now + cfg.ttl_seconds) if cfg.ttl_seconds > 0 else None
            self._last_event_utc = _utc_now_iso()
            state = self.get_runtime_state()
        self._on_state_change({"event": "triggered", "source": "SIMULATED", **state})
        return {"changed": True, **state}

    def check_expiration(self) -> bool:
        now = time.time()
        expired = False
        with self._lock:
            if (
                self._active_pending
                and self._expires_epoch is not None
                and now >= self._expires_epoch
            ):
                for nid in self._active_ids:
                    self._seen_ids.add(nid)
                self._active_pending = False
                self._unread_count = 0
                self._simulated_count = 0
                self._expires_epoch = None
                self._last_cleared_utc = _utc_now_iso()
                expired = True
                state = self.get_runtime_state()
        if expired:
            self._on_state_change({"event": "expired", "reason": "TTL expirado", **state})
        return expired

    def sample_once(
        self,
        cfg: WhatsappMonitorConfig,
        *,
        force_notify: bool = False,
    ) -> dict[str, Any]:
        """Consulta notificaciones reales sin leer contenido e informa si cambio el estado pendiente."""
        snap = self.query_backend(cfg)
        now = time.time()
        callback_payload: dict[str, Any] | None = None

        with self._lock:
            if snap.ok:
                current_ids = set(snap.notification_ids)
                # Prune IDs que ya fueron descartados de Windows Action Center
                self._seen_ids.intersection_update(current_ids)

                unseen_ids = tuple(sorted(nid for nid in current_ids if nid not in self._seen_ids))
                if current_ids:
                    has_unseen = len(unseen_ids) > 0
                    unseen_count = len(unseen_ids)
                else:
                    # Fallback cuando un proveedor devuelve unread_count sin IDs individuales
                    has_unseen = snap.unread_count > 0
                    unseen_count = snap.unread_count

                if self._simulated_count > 0 and not has_unseen:
                    # No pisar una prueba simulada activa salvo que expire su TTL
                    if self._expires_epoch is not None and now >= self._expires_epoch:
                        has_unseen = False
                        self._simulated_count = 0
                    else:
                        has_unseen = True
                        unseen_count = self._simulated_count

                prev_pending = self._active_pending
                prev_count = self._unread_count
                self._active_ids = tuple(sorted(current_ids))
                self._active_pending = has_unseen
                self._unread_count = unseen_count if has_unseen else 0

                if has_unseen and (not prev_pending or unseen_count != prev_count or force_notify):
                    self._last_event_utc = _utc_now_iso()
                    self._expires_epoch = (
                        (now + cfg.ttl_seconds) if cfg.ttl_seconds > 0 else None
                    )
                    callback_payload = {
                        "event": "triggered",
                        "source": snap.backend.upper(),
                        **self.get_runtime_state(),
                    }
                elif prev_pending and not has_unseen:
                    self._expires_epoch = None
                    self._last_cleared_utc = _utc_now_iso()
                    callback_payload = {
                        "event": "cleared",
                        "reason": "Notificaciones WhatsApp leidas o descartadas en Windows",
                        **self.get_runtime_state(),
                    }
            elif (
                self._active_pending
                and self._expires_epoch is not None
                and now >= self._expires_epoch
            ):
                self._active_pending = False
                self._unread_count = 0
                self._simulated_count = 0
                self._expires_epoch = None
                self._last_cleared_utc = _utc_now_iso()
                callback_payload = {
                    "event": "expired",
                    "reason": "TTL expirado",
                    **self.get_runtime_state(),
                }

            state = self.get_runtime_state()

        if callback_payload is not None:
            self._on_state_change(callback_payload)
        return {"changed": callback_payload is not None, **state}

    def start(self, config_getter: Callable[[], WhatsappMonitorConfig]) -> None:
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._stop_event.clear()

            def _loop() -> None:
                while True:
                    cfg = config_getter()
                    wait_s = cfg.poll_interval_s if cfg else 1.5
                    if self._stop_event.wait(wait_s):
                        break
                    try:
                        if self.check_expiration():
                            continue
                        cfg_now = config_getter()
                        if cfg_now.auto_enabled:
                            self.sample_once(cfg_now)
                    except Exception:
                        pass

            self._thread = threading.Thread(
                target=_loop,
                name="ctrl-whatsapp-monitor",
                daemon=True,
            )
            self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        thread = self._thread
        if thread is not None:
            thread.join(timeout=1.5)
            self._thread = None
        if self._own_winrt_worker is not None:
            self._own_winrt_worker.close()

