"""Icono de bandeja del sistema Windows en ctypes puro (0 dependencias) para CTRL-Studio."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import sys
import threading
from typing import Any, Callable
import webbrowser

WM_NULL = 0x0000
WM_DESTROY = 0x0002
WM_CLOSE = 0x0010
WM_COMMAND = 0x0111
WM_USER = 0x0400
WM_TRAYICON = WM_USER + 1
WM_TRAY_REFRESH = WM_USER + 2
WM_LBUTTONDBLCLK = 0x0203
WM_RBUTTONUP = 0x0205

NIM_ADD = 0x00000000
NIM_MODIFY = 0x00000001
NIM_DELETE = 0x00000002

NIF_MESSAGE = 0x00000001
NIF_ICON = 0x00000002
NIF_TIP = 0x00000004

MF_STRING = 0x00000000
MF_SEPARATOR = 0x00000800
MF_GRAYED = 0x00000001

TPM_LEFTALIGN = 0x0000
TPM_RIGHTBUTTON = 0x0002
TPM_BOTTOMALIGN = 0x0020

DIB_RGB_COLORS = 0
BI_RGB = 0

ID_OPEN_HUB = 1001
ID_OPEN_LIGHTING = 1002
ID_OPEN_PROFILES = 1003
ID_OPEN_ALERTS = 1004
ID_OPEN_WHATSAPP = 1005
ID_STATUS_INFO = 1010
ID_RECONNECT = 1020
ID_STOP_OVERLAY = 1021
ID_TOGGLE_AUTOSTART = 1022
ID_TOGGLE_TOUCH_REACTIVE = 1023
ID_STOP_ANIMATIONS = 1024
ID_HIDE_TRAY = 1098
ID_EXIT = 1099

LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)


def format_tray_tooltip(status: dict[str, Any] | None) -> str:
    """Genera tooltip conciso <=127 chars para `NOTIFYICONDATAW.szTip`."""
    if not status:
        return "CTRL-Studio — Iniciando puente local"
    badge = str(status.get("status_badge") or "[DESCONECTADO]")
    if status.get("connected"):
        qmk = (status.get("qmk") or {}).get("version", "--")
        usb = status.get("usb") or {}
        rec = int(usb.get("reconnect_count", 0) or 0)
        text = f"CTRL-Studio — {badge} QMK {qmk}" + (f" · USB rec={rec}" if rec > 0 else "")
    elif status.get("bootloader_present"):
        text = "CTRL-Studio — [BOOTLOADER TinyUF2]"
    else:
        text = "CTRL-Studio — [DESCONECTADO] Esperando Drop CTRL v2"
    return text[:127]


def format_tray_status_menu_text(status: dict[str, Any] | None) -> str:
    if not status:
        return "Estado: [INICIANDO]"
    badge = str(status.get("status_badge") or "[DESCONECTADO]")
    light = status.get("lighting") or {}
    mode = str(light.get("brightness_mode") or "ESTANDAR")
    usb = status.get("usb") or {}
    rec = int(usb.get("reconnect_count", 0) or 0)
    return f"Estado: {badge} · {mode} · Rec USB: {rec}"


class _GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]


class _NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("hWnd", wintypes.HWND),
        ("uID", wintypes.UINT),
        ("uFlags", wintypes.UINT),
        ("uCallbackMessage", wintypes.UINT),
        ("hIcon", wintypes.HICON),
        ("szTip", wintypes.WCHAR * 128),
        ("dwState", wintypes.DWORD),
        ("dwStateMask", wintypes.DWORD),
        ("szInfo", wintypes.WCHAR * 256),
        ("uVersion", wintypes.UINT),
        ("szInfoTitle", wintypes.WCHAR * 64),
        ("dwInfoFlags", wintypes.DWORD),
        ("guidItem", _GUID),
        ("hBalloonIcon", wintypes.HICON),
    ]


class _BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD),
        ("biWidth", wintypes.LONG),
        ("biHeight", wintypes.LONG),
        ("biPlanes", wintypes.WORD),
        ("biBitCount", wintypes.WORD),
        ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD),
        ("biXPelsPerMeter", wintypes.LONG),
        ("biYPelsPerMeter", wintypes.LONG),
        ("biClrUsed", wintypes.DWORD),
        ("biClrImportant", wintypes.DWORD),
    ]


class _BITMAPINFO(ctypes.Structure):
    _fields_ = [
        ("bmiHeader", _BITMAPINFOHEADER),
        ("bmiColors", wintypes.DWORD * 3),
    ]


class _ICONINFO(ctypes.Structure):
    _fields_ = [
        ("fIcon", wintypes.BOOL),
        ("xHotspot", wintypes.DWORD),
        ("yHotspot", wintypes.DWORD),
        ("hbmMask", wintypes.HBITMAP),
        ("hbmColor", wintypes.HBITMAP),
    ]


class _WNDCLASSEXW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.UINT),
        ("style", wintypes.UINT),
        ("lpfnWndProc", WNDPROC),
        ("cbClsExtra", ctypes.c_int),
        ("cbWndExtra", ctypes.c_int),
        ("hInstance", wintypes.HINSTANCE),
        ("hIcon", wintypes.HICON),
        ("hCursor", wintypes.HANDLE),
        ("hbrBackground", wintypes.HBRUSH),
        ("lpszMenuName", wintypes.LPCWSTR),
        ("lpszClassName", wintypes.LPCWSTR),
        ("hIconSm", wintypes.HICON),
    ]


def _setup_win32_apis() -> tuple[Any, Any, Any, Any] | None:
    if sys.platform != "win32":
        return None
    user32 = ctypes.windll.user32
    shell32 = ctypes.windll.shell32
    gdi32 = ctypes.windll.gdi32
    kernel32 = ctypes.windll.kernel32

    kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
    kernel32.GetModuleHandleW.restype = wintypes.HMODULE

    user32.RegisterClassExW.argtypes = [ctypes.POINTER(_WNDCLASSEXW)]
    user32.RegisterClassExW.restype = wintypes.ATOM
    user32.UnregisterClassW.argtypes = [wintypes.LPCWSTR, wintypes.HINSTANCE]
    user32.UnregisterClassW.restype = wintypes.BOOL

    user32.CreateWindowExW.argtypes = [
        wintypes.DWORD,
        wintypes.LPCWSTR,
        wintypes.LPCWSTR,
        wintypes.DWORD,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        wintypes.HWND,
        wintypes.HMENU,
        wintypes.HINSTANCE,
        wintypes.LPVOID,
    ]
    user32.CreateWindowExW.restype = wintypes.HWND
    user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.DefWindowProcW.restype = LRESULT
    user32.DestroyWindow.argtypes = [wintypes.HWND]
    user32.DestroyWindow.restype = wintypes.BOOL
    user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.PostMessageW.restype = wintypes.BOOL
    user32.PostQuitMessage.argtypes = [ctypes.c_int]
    user32.PostQuitMessage.restype = None

    user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
    user32.GetMessageW.restype = ctypes.c_int
    user32.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
    user32.TranslateMessage.restype = wintypes.BOOL
    user32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
    user32.DispatchMessageW.restype = LRESULT

    user32.RegisterWindowMessageW.argtypes = [wintypes.LPCWSTR]
    user32.RegisterWindowMessageW.restype = wintypes.UINT
    user32.CreatePopupMenu.argtypes = []
    user32.CreatePopupMenu.restype = wintypes.HMENU
    user32.AppendMenuW.argtypes = [wintypes.HMENU, wintypes.UINT, ctypes.c_size_t, wintypes.LPCWSTR]
    user32.AppendMenuW.restype = wintypes.BOOL
    user32.TrackPopupMenu.argtypes = [
        wintypes.HMENU,
        wintypes.UINT,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        wintypes.HWND,
        ctypes.c_void_p,
    ]
    user32.TrackPopupMenu.restype = wintypes.BOOL
    user32.DestroyMenu.argtypes = [wintypes.HMENU]
    user32.DestroyMenu.restype = wintypes.BOOL
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    user32.SetForegroundWindow.restype = wintypes.BOOL
    user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
    user32.GetCursorPos.restype = wintypes.BOOL

    user32.GetDC.argtypes = [wintypes.HWND]
    user32.GetDC.restype = wintypes.HDC
    user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
    user32.ReleaseDC.restype = ctypes.c_int
    user32.CreateIconIndirect.argtypes = [ctypes.POINTER(_ICONINFO)]
    user32.CreateIconIndirect.restype = wintypes.HICON
    user32.DestroyIcon.argtypes = [wintypes.HICON]
    user32.DestroyIcon.restype = wintypes.BOOL

    gdi32.CreateDIBSection.argtypes = [
        wintypes.HDC,
        ctypes.POINTER(_BITMAPINFO),
        wintypes.UINT,
        ctypes.POINTER(ctypes.c_void_p),
        wintypes.HANDLE,
        wintypes.DWORD,
    ]
    gdi32.CreateDIBSection.restype = wintypes.HBITMAP
    gdi32.CreateBitmap.argtypes = [ctypes.c_int, ctypes.c_int, wintypes.UINT, wintypes.UINT, ctypes.c_void_p]
    gdi32.CreateBitmap.restype = wintypes.HBITMAP
    gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
    gdi32.DeleteObject.restype = wintypes.BOOL

    shell32.Shell_NotifyIconW.argtypes = [wintypes.DWORD, ctypes.POINTER(_NOTIFYICONDATAW)]
    shell32.Shell_NotifyIconW.restype = wintypes.BOOL

    return user32, shell32, gdi32, kernel32


def _create_badge_icon(user32: Any, gdi32: Any, *, connected: bool) -> int:
    """Genera HICON 16x16 de alto contraste en memoria (BGRA DIBSection, sin .ico externo)."""
    size = 16
    bmi = _BITMAPINFO()
    bmi.bmiHeader.biSize = ctypes.sizeof(_BITMAPINFOHEADER)
    bmi.bmiHeader.biWidth = size
    bmi.bmiHeader.biHeight = -size
    bmi.bmiHeader.biPlanes = 1
    bmi.bmiHeader.biBitCount = 32
    bmi.bmiHeader.biCompression = BI_RGB

    bits_ptr = ctypes.c_void_p()
    hdc = user32.GetDC(None)
    hbm_color = gdi32.CreateDIBSection(hdc, ctypes.byref(bmi), DIB_RGB_COLORS, ctypes.byref(bits_ptr), None, 0)
    if hdc:
        user32.ReleaseDC(None, hdc)
    if not hbm_color or not bits_ptr.value:
        return 0

    pixels = (ctypes.c_uint32 * (size * size)).from_address(bits_ptr.value)
    # Formato BGRA little-endian: 0xAARRGGBB
    bg = 0xFF141414
    border = 0xFFFAFAFA if connected else 0xFF8C8C8C
    accent = 0xFF25D366 if connected else 0xFF666666
    inner = 0xFFF2F2EE if connected else 0xFF8C8C8C

    for y in range(size):
        for x in range(size):
            val = bg
            if x in (1, size - 2) or y in (1, size - 2):
                val = border
            elif 4 <= x <= 11 and 5 <= y <= 10:
                if x in (4, 5) or y == 5 or y == 10:
                    val = inner
            if 10 <= x <= 13 and 10 <= y <= 13:
                val = accent
            pixels[y * size + x] = val

    mask_bits = (ctypes.c_ubyte * (size * 2))()
    hbm_mask = gdi32.CreateBitmap(size, size, 1, 1, mask_bits)

    icon_info = _ICONINFO()
    icon_info.fIcon = True
    icon_info.hbmMask = hbm_mask
    icon_info.hbmColor = hbm_color
    hicon = user32.CreateIconIndirect(ctypes.byref(icon_info))

    if hbm_color:
        gdi32.DeleteObject(hbm_color)
    if hbm_mask:
        gdi32.DeleteObject(hbm_mask)
    return int(hicon or 0)


class Win32TrayIcon:
    """Icono de bandeja de Windows con menu contextual y refresco por eventos del puente."""

    def __init__(
        self,
        *,
        base_url: str,
        status_getter: Callable[[], dict[str, Any]],
        on_reconnect: Callable[[], Any],
        on_stop_overlay: Callable[[], Any],
        on_exit: Callable[[], Any],
        on_toggle_autostart: Callable[[], Any] | None = None,
        on_toggle_touch_reactive: Callable[[], Any] | None = None,
        on_stop_animations: Callable[[], Any] | None = None,
        on_hide_tray: Callable[[], Any] | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._status_getter = status_getter
        self._on_reconnect = on_reconnect
        self._on_stop_overlay = on_stop_overlay
        self._on_exit = on_exit
        self._on_toggle_autostart = on_toggle_autostart
        self._on_toggle_touch_reactive = on_toggle_touch_reactive
        self._on_stop_animations = on_stop_animations
        self._on_hide_tray = on_hide_tray

        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._hwnd: int | None = None
        self._wndproc_ref: Any = None
        self._last_status: dict[str, Any] | None = None

    @staticmethod
    def is_supported() -> bool:
        return sys.platform == "win32"

    @property
    def is_visible(self) -> bool:
        with self._lock:
            return (
                self._hwnd is not None
                and self._thread is not None
                and self._thread.is_alive()
                and not self._stop_event.is_set()
            )

    def start(self) -> None:
        if not self.is_supported():
            return
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._stop_event.clear()
            ready = threading.Event()
            self._thread = threading.Thread(
                target=self._run_loop,
                args=(ready,),
                name="ctrl-tray-icon",
                daemon=True,
            )
            self._thread.start()
        ready.wait(timeout=1.5)

    def notify_status_changed(self, status: dict[str, Any] | None = None) -> None:
        with self._lock:
            if status is not None:
                self._last_status = status
            hwnd = self._hwnd
        if hwnd and self.is_supported():
            apis = _setup_win32_apis()
            if apis is not None:
                user32, _, _, _ = apis
                try:
                    user32.PostMessageW(hwnd, WM_TRAY_REFRESH, 0, 0)
                except OSError:
                    pass

    def update_state(self, status: dict[str, Any] | None = None) -> None:
        """Alias para refrescar estado e icono de bandeja sin bloquear el llamador."""
        self.notify_status_changed(status)

    def _run_async_action(self, fn: Callable[[], Any]) -> None:
        def _runner() -> None:
            try:
                fn()
            except Exception:
                pass
            finally:
                try:
                    self.notify_status_changed(self._status_getter())
                except Exception:
                    pass

        threading.Thread(target=_runner, daemon=True).start()

    def _run_loop(self, ready: threading.Event) -> None:
        apis = _setup_win32_apis()
        if apis is None:
            ready.set()
            return
        user32, shell32, gdi32, kernel32 = apis
        hinst = kernel32.GetModuleHandleW(None)
        class_name = f"CtrlStudioTrayWindow_{id(self)}"
        taskbar_msg = user32.RegisterWindowMessageW("TaskbarCreated")

        hicon_ok = _create_badge_icon(user32, gdi32, connected=True)
        hicon_off = _create_badge_icon(user32, gdi32, connected=False)
        hwnd = 0

        def _sync_nid(action: int) -> None:
            if not hwnd:
                return
            try:
                st = self._last_status or self._status_getter()
            except Exception:
                st = None
            nid = _NOTIFYICONDATAW()
            nid.cbSize = ctypes.sizeof(_NOTIFYICONDATAW)
            nid.hWnd = hwnd
            nid.uID = 1
            nid.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP
            nid.uCallbackMessage = WM_TRAYICON
            connected = bool(st and st.get("connected"))
            nid.hIcon = hicon_ok if connected and hicon_ok else (hicon_off or hicon_ok)
            nid.szTip = format_tray_tooltip(st)
            shell32.Shell_NotifyIconW(action, ctypes.byref(nid))

        def _show_menu() -> None:
            hmenu = user32.CreatePopupMenu()
            if not hmenu:
                return
            try:
                try:
                    st = self._status_getter()
                except Exception:
                    st = self._last_status
                user32.AppendMenuW(hmenu, MF_STRING, ID_OPEN_HUB, "Abrir CTRL-Studio (Hub)")
                user32.AppendMenuW(hmenu, MF_STRING, ID_OPEN_LIGHTING, "Editor 119 LEDs")
                user32.AppendMenuW(hmenu, MF_STRING, ID_OPEN_PROFILES, "Perfiles por Ventana")
                user32.AppendMenuW(hmenu, MF_STRING, ID_OPEN_ALERTS, "Alertas y Procesos")
                user32.AppendMenuW(hmenu, MF_STRING, ID_OPEN_WHATSAPP, "Monitor WhatsApp")
                user32.AppendMenuW(hmenu, MF_SEPARATOR, 0, None)
                user32.AppendMenuW(hmenu, MF_STRING | MF_GRAYED, ID_STATUS_INFO, format_tray_status_menu_text(st))
                user32.AppendMenuW(hmenu, MF_STRING, ID_RECONNECT, "Reconectar Teclado USB")
                user32.AppendMenuW(hmenu, MF_STRING, ID_STOP_OVERLAY, "Detener Overlay RAM (Restaurar)")
                if self._on_toggle_touch_reactive is not None:
                    anim_info = (st or {}).get("animations") or {}
                    touch_on = bool(
                        (st or {}).get(
                            "touch_reactive_enabled",
                            anim_info.get("touch_reactive_enabled", True),
                        )
                    )
                    touch_txt = (
                        "Desactivar Tacto Hibrido (WM_INPUT)"
                        if touch_on
                        else "Activar Tacto Hibrido (WM_INPUT)"
                    )
                    user32.AppendMenuW(hmenu, MF_STRING, ID_TOGGLE_TOUCH_REACTIVE, touch_txt)
                if self._on_stop_animations is not None:
                    user32.AppendMenuW(hmenu, MF_STRING, ID_STOP_ANIMATIONS, "Detener Animaciones RAM")
                if self._on_toggle_autostart is not None:
                    sys_info = (st or {}).get("system") or {}
                    auto_on = bool(sys_info.get("autostart_installed", False))
                    auto_txt = "Desactivar Autoarranque Windows" if auto_on else "Activar Autoarranque Windows"
                    user32.AppendMenuW(hmenu, MF_STRING, ID_TOGGLE_AUTOSTART, auto_txt)
                user32.AppendMenuW(hmenu, MF_SEPARATOR, 0, None)
                user32.AppendMenuW(hmenu, MF_STRING, ID_HIDE_TRAY, "Ocultar icono (mantener servidor)")
                user32.AppendMenuW(hmenu, MF_STRING, ID_EXIT, "Salir de CTRL-Studio")

                pt = wintypes.POINT()
                user32.GetCursorPos(ctypes.byref(pt))
                user32.SetForegroundWindow(hwnd)
                user32.TrackPopupMenu(
                    hmenu,
                    TPM_LEFTALIGN | TPM_RIGHTBUTTON | TPM_BOTTOMALIGN,
                    pt.x,
                    pt.y,
                    0,
                    hwnd,
                    None,
                )
                user32.PostMessageW(hwnd, WM_NULL, 0, 0)
            finally:
                user32.DestroyMenu(hmenu)

        def _handle_command(cmd_id: int) -> None:
            routes = {
                ID_OPEN_HUB: "/",
                ID_OPEN_LIGHTING: "/lighting.html",
                ID_OPEN_PROFILES: "/profiles.html",
                ID_OPEN_ALERTS: "/alerts.html",
                ID_OPEN_WHATSAPP: "/whatsapp.html",
            }
            if cmd_id in routes:
                webbrowser.open(f"{self._base_url}{routes[cmd_id]}")
            elif cmd_id == ID_RECONNECT:
                self._run_async_action(self._on_reconnect)
            elif cmd_id == ID_STOP_OVERLAY:
                self._run_async_action(self._on_stop_overlay)
            elif cmd_id == ID_TOGGLE_TOUCH_REACTIVE:
                if self._on_toggle_touch_reactive is not None:
                    self._run_async_action(self._on_toggle_touch_reactive)
            elif cmd_id == ID_STOP_ANIMATIONS:
                if self._on_stop_animations is not None:
                    self._run_async_action(self._on_stop_animations)
            elif cmd_id == ID_TOGGLE_AUTOSTART:
                if self._on_toggle_autostart is not None:
                    self._run_async_action(self._on_toggle_autostart)
            elif cmd_id == ID_HIDE_TRAY:
                self._stop_event.set()
                if self._on_hide_tray is not None:
                    threading.Thread(target=self._on_hide_tray, daemon=True).start()
                user32.DestroyWindow(hwnd)
            elif cmd_id == ID_EXIT:
                self._stop_event.set()
                threading.Thread(target=self._on_exit, daemon=True).start()
                user32.DestroyWindow(hwnd)

        def _wndproc(h: int, msg: int, wparam: int, lparam: int) -> int:
            if msg == taskbar_msg and taskbar_msg != 0:
                _sync_nid(NIM_ADD)
                return 0
            if msg == WM_TRAY_REFRESH:
                _sync_nid(NIM_MODIFY)
                return 0
            if msg == WM_TRAYICON:
                event = int(lparam) & 0xFFFF
                if event == WM_LBUTTONDBLCLK:
                    webbrowser.open(f"{self._base_url}/")
                elif event == WM_RBUTTONUP:
                    _show_menu()
                return 0
            if msg == WM_COMMAND:
                _handle_command(int(wparam) & 0xFFFF)
                return 0
            if msg == WM_CLOSE:
                user32.DestroyWindow(h)
                return 0
            if msg == WM_DESTROY:
                nid = _NOTIFYICONDATAW()
                nid.cbSize = ctypes.sizeof(_NOTIFYICONDATAW)
                nid.hWnd = h
                nid.uID = 1
                shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(nid))
                user32.PostQuitMessage(0)
                return 0
            return int(user32.DefWindowProcW(h, msg, wparam, lparam))

        wndproc = WNDPROC(_wndproc)
        self._wndproc_ref = wndproc

        wc = _WNDCLASSEXW()
        wc.cbSize = ctypes.sizeof(_WNDCLASSEXW)
        wc.lpfnWndProc = wndproc
        wc.hInstance = hinst
        wc.lpszClassName = class_name

        atom = user32.RegisterClassExW(ctypes.byref(wc))
        if not atom:
            ready.set()
            return

        try:
            hwnd = int(
                user32.CreateWindowExW(
                    0,
                    class_name,
                    "CTRL-Studio Tray",
                    0,
                    0,
                    0,
                    0,
                    0,
                    None,
                    None,
                    hinst,
                    None,
                )
                or 0
            )
            if not hwnd:
                ready.set()
                return
            with self._lock:
                self._hwnd = hwnd
            _sync_nid(NIM_ADD)
            ready.set()

            msg = wintypes.MSG()
            while not self._stop_event.is_set():
                res = user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
                if res <= 0:
                    break
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
        finally:
            if hwnd:
                try:
                    user32.DestroyWindow(hwnd)
                except OSError:
                    pass
            if hicon_ok:
                user32.DestroyIcon(hicon_ok)
            if hicon_off:
                user32.DestroyIcon(hicon_off)
            with self._lock:
                self._hwnd = None
                self._thread = None
            try:
                user32.UnregisterClassW(class_name, hinst)
            except OSError:
                pass
            self._wndproc_ref = None
            ready.set()

    def stop(self) -> None:
        self._stop_event.set()
        with self._lock:
            hwnd = self._hwnd
        if hwnd and self.is_supported():
            apis = _setup_win32_apis()
            if apis is not None:
                user32, _, _, _ = apis
                try:
                    user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
                except OSError:
                    pass
        thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=1.5)
        self._thread = None

