"""Observador Win32 `WM_DEVICECHANGE` (ctypes, 0 deps) para deteccion rapida de USB HID."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import sys
import threading
from typing import Any, Callable

WM_CLOSE = 0x0010
WM_DESTROY = 0x0002
WM_DEVICECHANGE = 0x0219

DBT_DEVNODES_CHANGED = 0x0007
DBT_DEVICEARRIVAL = 0x8000
DBT_DEVICEREMOVECOMPLETE = 0x8004
DBT_DEVTYP_DEVICEINTERFACE = 0x00000005
DEVICE_NOTIFY_WINDOW_HANDLE = 0x00000000

_USB_TRIGGER_EVENTS = {
    DBT_DEVNODES_CHANGED,
    DBT_DEVICEARRIVAL,
    DBT_DEVICEREMOVECOMPLETE,
}

# GUID_DEVINTERFACE_HID = {4D1E55B2-F16F-11CF-88CB-001111000030}
_HID_GUID_PARAMS = (
    0x4D1E55B2,
    0xF16F,
    0x11CF,
    (ctypes.c_ubyte * 8)(0x88, 0xCB, 0x00, 0x11, 0x11, 0x00, 0x00, 0x30),
)

LRESULT = ctypes.c_ssize_t


class _GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]


class _DEV_BROADCAST_DEVICEINTERFACE_W(ctypes.Structure):
    _fields_ = [
        ("dbcc_size", wintypes.DWORD),
        ("dbcc_devicetype", wintypes.DWORD),
        ("dbcc_reserved", wintypes.DWORD),
        ("dbcc_classguid", _GUID),
        ("dbcc_name", wintypes.WCHAR * 1),
    ]


WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)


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


def _setup_win32() -> tuple[Any, Any] | None:
    if sys.platform != "win32":
        return None
    user32 = ctypes.windll.user32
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

    user32.RegisterDeviceNotificationW.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD]
    user32.RegisterDeviceNotificationW.restype = wintypes.HANDLE
    user32.UnregisterDeviceNotification.argtypes = [wintypes.HANDLE]
    user32.UnregisterDeviceNotification.restype = wintypes.BOOL
    return user32, kernel32


class UsbDeviceWatcher:
    """Escucha eventos HID PnP (`WM_DEVICECHANGE`) y dispara resincronizacion USB con debounce."""

    def __init__(
        self,
        on_usb_event: Callable[[int], None],
        *,
        debounce_s: float = 0.22,
    ) -> None:
        self._on_usb_event = on_usb_event
        self._debounce_s = max(0.05, float(debounce_s))
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._hwnd: int | None = None
        self._timer: threading.Timer | None = None
        self._last_event_code: int = 0
        self._wndproc_ref: Any = None

    @property
    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def _schedule_trigger(self, event_code: int) -> None:
        with self._lock:
            if self._stop_event.is_set():
                return
            self._last_event_code = int(event_code)
            if self._timer is not None:
                self._timer.cancel()
            t = threading.Timer(self._debounce_s, self._fire_trigger, args=(int(event_code),))
            t.daemon = True
            self._timer = t
            t.start()

    def _fire_trigger(self, event_code: int) -> None:
        if self._stop_event.is_set():
            return
        try:
            self._on_usb_event(event_code)
        except Exception:
            pass

    def start(self) -> None:
        if sys.platform != "win32":
            return
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._stop_event.clear()
            ready = threading.Event()
            self._thread = threading.Thread(
                target=self._run_loop,
                args=(ready,),
                name="ctrl-usb-watcher",
                daemon=True,
            )
            self._thread.start()
        ready.wait(timeout=1.0)

    def _run_loop(self, ready: threading.Event) -> None:
        win32 = _setup_win32()
        if win32 is None:
            ready.set()
            return
        user32, kernel32 = win32
        hinst = kernel32.GetModuleHandleW(None)
        class_name = f"CtrlStudioUsbWatcher_{id(self)}"
        dev_notify_handle = None
        hwnd = None

        def _wndproc(h: int, msg: int, wparam: int, lparam: int) -> int:
            if msg == WM_DEVICECHANGE and int(wparam) in _USB_TRIGGER_EVENTS:
                self._schedule_trigger(int(wparam))
                return 1
            if msg == WM_CLOSE:
                user32.DestroyWindow(h)
                return 0
            if msg == WM_DESTROY:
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
            hwnd = user32.CreateWindowExW(
                0,
                class_name,
                "CTRL-Studio USB HID Watcher",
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
            if not hwnd:
                ready.set()
                return

            with self._lock:
                self._hwnd = int(hwnd)

            flt = _DEV_BROADCAST_DEVICEINTERFACE_W()
            flt.dbcc_size = ctypes.sizeof(_DEV_BROADCAST_DEVICEINTERFACE_W)
            flt.dbcc_devicetype = DBT_DEVTYP_DEVICEINTERFACE
            flt.dbcc_classguid = _GUID(*_HID_GUID_PARAMS)
            dev_notify_handle = user32.RegisterDeviceNotificationW(
                hwnd, ctypes.byref(flt), DEVICE_NOTIFY_WINDOW_HANDLE
            )
            ready.set()

            msg = wintypes.MSG()
            while not self._stop_event.is_set():
                res = user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
                if res <= 0:
                    break
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
        finally:
            if dev_notify_handle:
                try:
                    user32.UnregisterDeviceNotification(dev_notify_handle)
                except OSError:
                    pass
            with self._lock:
                self._hwnd = None
            try:
                user32.UnregisterClassW(class_name, hinst)
            except OSError:
                pass
            self._wndproc_ref = None
            ready.set()

    def stop(self) -> None:
        self._stop_event.set()
        with self._lock:
            if self._timer is not None:
                self._timer.cancel()
                self._timer = None
            hwnd = self._hwnd
        if hwnd and sys.platform == "win32":
            win32 = _setup_win32()
            if win32 is not None:
                user32, _ = win32
                try:
                    user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
                except OSError:
                    pass
        thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=1.5)
        self._thread = None

