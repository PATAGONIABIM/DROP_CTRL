"""Receptor Win32 WM_INPUT (ctypes, 0 deps) filtrado por hardware Drop CTRL v2."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
from dataclasses import dataclass
import math
import re
import sys
import threading
import time
from typing import Any, Callable, Sequence

from src.xap_hid import DROP_PID_RUNTIME, DROP_VID, KEY_LED_COUNT, KEY_LED_INDEX, LED_COUNT

WM_CLOSE = 0x0010
WM_DESTROY = 0x0002
WM_INPUT_DEVICE_CHANGE = 0x00FE
WM_INPUT = 0x00FF

HWND_MESSAGE = wintypes.HWND(-3)

RID_INPUT = 0x10000003
RIDI_PREPARSEDDATA = 0x20000005
RIDI_DEVICENAME = 0x20000007

RIM_TYPEKEYBOARD = 1
RIM_TYPEHID = 2

HID_USAGE_PAGE_GENERIC = 0x01
HID_USAGE_GENERIC_KEYBOARD = 0x06
HID_USAGE_PAGE_CONSUMER = 0x0C
HID_USAGE_CONSUMER_CONTROL = 0x01
HID_USAGE_CONSUMER_MUTE = 0xE2
HID_USAGE_CONSUMER_VOLUME_UP = 0xE9
HID_USAGE_CONSUMER_VOLUME_DOWN = 0xEA

RIDEV_REMOVE = 0x00000001
RIDEV_INPUTSINK = 0x00000100
RIDEV_DEVNOTIFY = 0x00002000

GIDC_ARRIVAL = 1
GIDC_REMOVAL = 2

RI_KEY_MAKE = 0x0000
RI_KEY_BREAK = 0x0001
RI_KEY_E0 = 0x0002
RI_KEY_E1 = 0x0004

VK_VOLUME_MUTE = 0xAD
VK_VOLUME_DOWN = 0xAE
VK_VOLUME_UP = 0xAF
_VK_PAUSE = 0x13
_VK_NONE = 0xFF
_OVERRUN_MAKE_CODE = 0xFF

_HIDP_INPUT = 0
_HIDP_STATUS_SUCCESS = 0x00110000

_VOLUME_VKEYS = frozenset({VK_VOLUME_MUTE, VK_VOLUME_DOWN, VK_VOLUME_UP})
_CONSUMER_VOLUME_USAGE_TO_VKEY: dict[int, int] = {
    HID_USAGE_CONSUMER_MUTE: VK_VOLUME_MUTE,
    HID_USAGE_CONSUMER_VOLUME_UP: VK_VOLUME_UP,
    HID_USAGE_CONSUMER_VOLUME_DOWN: VK_VOLUME_DOWN,
}

_DROP_VID_RE = re.compile(rf"(?<![0-9a-f])vid_{DROP_VID:04x}(?![0-9a-f])")
_DROP_PID_RE = re.compile(rf"(?<![0-9a-f])pid_{DROP_PID_RUNTIME:04x}(?![0-9a-f])")

# Mapa AT Set-1 (make_code, is_e0) -> nombre de tecla en KEY_LED_INDEX (86 teclas fisicas; FN=81 es solo firmware).
_SCANCODE_TO_KEY_NAME: dict[tuple[int, bool], str] = {
    # Fila F
    (0x01, False): "ESC",
    (0x3B, False): "F1",
    (0x3C, False): "F2",
    (0x3D, False): "F3",
    (0x3E, False): "F4",
    (0x3F, False): "F5",
    (0x40, False): "F6",
    (0x41, False): "F7",
    (0x42, False): "F8",
    (0x43, False): "F9",
    (0x44, False): "F10",
    (0x57, False): "F11",
    (0x58, False): "F12",
    (0x37, True): "PRTSC",
    (0x54, False): "PRTSC",
    (0x46, False): "SCRLK",
    (0x46, True): "PAUSE",
    # Fila numerica
    (0x29, False): "GRV",
    (0x02, False): "1",
    (0x03, False): "2",
    (0x04, False): "3",
    (0x05, False): "4",
    (0x06, False): "5",
    (0x07, False): "6",
    (0x08, False): "7",
    (0x09, False): "8",
    (0x0A, False): "9",
    (0x0B, False): "0",
    (0x0C, False): "MINS",
    (0x0D, False): "EQL",
    (0x0E, False): "BSPC",
    (0x52, True): "INS",
    (0x47, True): "HOME",
    (0x49, True): "PGUP",
    # Fila QWERTY
    (0x0F, False): "TAB",
    (0x10, False): "Q",
    (0x11, False): "W",
    (0x12, False): "E",
    (0x13, False): "R",
    (0x14, False): "T",
    (0x15, False): "Y",
    (0x16, False): "U",
    (0x17, False): "I",
    (0x18, False): "O",
    (0x19, False): "P",
    (0x1A, False): "LBRC",
    (0x1B, False): "RBRC",
    (0x2B, False): "BSLS",
    (0x53, True): "DEL",
    (0x4F, True): "END",
    (0x51, True): "PGDN",
    # Fila Home
    (0x3A, False): "CAPS",
    (0x1E, False): "A",
    (0x1F, False): "S",
    (0x20, False): "D",
    (0x21, False): "F",
    (0x22, False): "G",
    (0x23, False): "H",
    (0x24, False): "J",
    (0x25, False): "K",
    (0x26, False): "L",
    (0x27, False): "SCLN",
    (0x28, False): "QUOT",
    (0x1C, False): "ENT",
    # Fila Shift
    (0x2A, False): "LSFT",
    (0x2C, False): "Z",
    (0x2D, False): "X",
    (0x2E, False): "C",
    (0x2F, False): "V",
    (0x30, False): "B",
    (0x31, False): "N",
    (0x32, False): "M",
    (0x33, False): "COMM",
    (0x34, False): "DOT",
    (0x35, False): "SLSH",
    (0x36, False): "RSFT",
    (0x48, True): "UP",
    # Fila Mod / Espacio / Flechas
    (0x1D, False): "LCTL",
    (0x5B, True): "LGUI",
    (0x38, False): "LALT",
    (0x39, False): "SPC",
    (0x38, True): "RALT",
    (0x5D, True): "APP",
    (0x1D, True): "RCTL",
    (0x4B, True): "LEFT",
    (0x50, True): "DOWN",
    (0x4D, True): "RGHT",
}

_SCANCODE_TO_LED_INDEX: dict[tuple[int, bool], int] = {
    key: KEY_LED_INDEX[name] for key, name in _SCANCODE_TO_KEY_NAME.items()
}


@dataclass(frozen=True)
class RawKeyEvent:
    """Evento tactil efimero en RAM (sin texto ni historial en disco)."""

    led_index: int | None
    vkey: int
    pressed: bool
    is_volume_key: bool = False
    timestamp_mono: float = 0.0


def is_drop_ctrl_device_name(device_name: str) -> bool:
    """Devuelve True solo si el device path HID corresponde a Drop CTRL (VID_359B&PID_0009)."""
    if not isinstance(device_name, str):
        return False
    normalized = device_name.strip().lower()
    if not normalized:
        return False
    return bool(_DROP_VID_RE.search(normalized) and _DROP_PID_RE.search(normalized))


def is_volume_control_vkey(vkey: int) -> bool:
    """Indica si el Virtual-Key corresponde a control de volumen Windows."""
    if isinstance(vkey, bool) or not isinstance(vkey, int):
        return False
    return vkey in _VOLUME_VKEYS


def map_raw_keyboard_to_led(make_code: int, flags: int, vkey: int) -> int | None:
    """Convierte (MakeCode, Flags, VKey) de RAWKEYBOARD a indice LED fisico [0..86]."""
    make_int = int(make_code)
    flags_int = int(flags)
    vkey_int = int(vkey)

    if make_int == _OVERRUN_MAKE_CODE or vkey_int == _VK_NONE:
        return None
    if is_volume_control_vkey(vkey_int):
        return None

    if flags_int & RI_KEY_E1:
        if vkey_int == _VK_PAUSE or make_int in (0x1D, 0x45):
            return KEY_LED_INDEX["PAUSE"]
        return None

    is_e0 = bool(flags_int & RI_KEY_E0)
    if make_int == 0x45 and not is_e0:
        return KEY_LED_INDEX["PAUSE"]

    led_idx = _SCANCODE_TO_LED_INDEX.get((make_int, is_e0))
    if led_idx is not None and 0 <= led_idx < KEY_LED_COUNT:
        return led_idx
    return None


LRESULT = ctypes.c_ssize_t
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


class _RAWINPUTHEADER(ctypes.Structure):
    _fields_ = [
        ("dwType", wintypes.DWORD),
        ("dwSize", wintypes.DWORD),
        ("hDevice", wintypes.HANDLE),
        ("wParam", wintypes.WPARAM),
    ]


class _RAWMOUSE_BUTTONS(ctypes.Structure):
    _fields_ = [
        ("usButtonFlags", wintypes.USHORT),
        ("usButtonData", wintypes.USHORT),
    ]


class _RAWMOUSE_UNION(ctypes.Union):
    _fields_ = [
        ("ulButtons", wintypes.ULONG),
        ("buttons", _RAWMOUSE_BUTTONS),
    ]


class _RAWMOUSE(ctypes.Structure):
    _anonymous_ = ("u",)
    _fields_ = [
        ("usFlags", wintypes.USHORT),
        ("u", _RAWMOUSE_UNION),
        ("ulRawButtons", wintypes.ULONG),
        ("lLastX", wintypes.LONG),
        ("lLastY", wintypes.LONG),
        ("ulExtraInformation", wintypes.ULONG),
    ]


class _RAWKEYBOARD(ctypes.Structure):
    _fields_ = [
        ("MakeCode", wintypes.USHORT),
        ("Flags", wintypes.USHORT),
        ("Reserved", wintypes.USHORT),
        ("VKey", wintypes.USHORT),
        ("Message", wintypes.UINT),
        ("ExtraInformation", wintypes.ULONG),
    ]


class _RAWHID(ctypes.Structure):
    _fields_ = [
        ("dwSizeHid", wintypes.DWORD),
        ("dwCount", wintypes.DWORD),
        ("bRawData", ctypes.c_ubyte * 1),
    ]


class _RAWINPUT_DATA(ctypes.Union):
    _fields_ = [
        ("mouse", _RAWMOUSE),
        ("keyboard", _RAWKEYBOARD),
        ("hid", _RAWHID),
    ]


class _RAWINPUT(ctypes.Structure):
    _fields_ = [
        ("header", _RAWINPUTHEADER),
        ("data", _RAWINPUT_DATA),
    ]


class _RAWINPUTDEVICE(ctypes.Structure):
    _fields_ = [
        ("usUsagePage", wintypes.USHORT),
        ("usUsage", wintypes.USHORT),
        ("dwFlags", wintypes.DWORD),
        ("hwndTarget", wintypes.HWND),
    ]


class _HIDP_CAPS(ctypes.Structure):
    _fields_ = [
        ("Usage", wintypes.USHORT),
        ("UsagePage", wintypes.USHORT),
        ("InputReportByteLength", wintypes.USHORT),
        ("OutputReportByteLength", wintypes.USHORT),
        ("FeatureReportByteLength", wintypes.USHORT),
        ("Reserved", wintypes.USHORT * 17),
        ("NumberLinkCollectionNodes", wintypes.USHORT),
        ("NumberInputButtonCaps", wintypes.USHORT),
        ("NumberInputValueCaps", wintypes.USHORT),
        ("NumberInputDataIndices", wintypes.USHORT),
        ("NumberOutputButtonCaps", wintypes.USHORT),
        ("NumberOutputValueCaps", wintypes.USHORT),
        ("NumberOutputDataIndices", wintypes.USHORT),
        ("NumberFeatureButtonCaps", wintypes.USHORT),
        ("NumberFeatureValueCaps", wintypes.USHORT),
        ("NumberFeatureDataIndices", wintypes.USHORT),
    ]


_WIN32_LOCK = threading.Lock()
_WIN32_LIBS: tuple[Any, Any, Any] | None = None


def _setup_win32() -> tuple[Any, Any, Any] | None:
    if sys.platform != "win32":
        return None
    global _WIN32_LIBS
    with _WIN32_LOCK:
        if _WIN32_LIBS is not None:
            return _WIN32_LIBS
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        hid = ctypes.WinDLL("hid", use_last_error=True)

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

        user32.RegisterRawInputDevices.argtypes = [
            ctypes.POINTER(_RAWINPUTDEVICE),
            wintypes.UINT,
            wintypes.UINT,
        ]
        user32.RegisterRawInputDevices.restype = wintypes.BOOL
        user32.GetRawInputData.argtypes = [
            wintypes.HANDLE,
            wintypes.UINT,
            wintypes.LPVOID,
            ctypes.POINTER(wintypes.UINT),
            wintypes.UINT,
        ]
        user32.GetRawInputData.restype = wintypes.UINT
        user32.GetRawInputDeviceInfoW.argtypes = [
            wintypes.HANDLE,
            wintypes.UINT,
            wintypes.LPVOID,
            ctypes.POINTER(wintypes.UINT),
        ]
        user32.GetRawInputDeviceInfoW.restype = wintypes.UINT

        hid.HidP_GetCaps.argtypes = [ctypes.c_void_p, ctypes.POINTER(_HIDP_CAPS)]
        hid.HidP_GetCaps.restype = ctypes.c_long
        hid.HidP_MaxUsageListLength.argtypes = [ctypes.c_int, wintypes.USHORT, ctypes.c_void_p]
        hid.HidP_MaxUsageListLength.restype = wintypes.ULONG
        hid.HidP_GetUsages.argtypes = [
            ctypes.c_int,
            wintypes.USHORT,
            wintypes.USHORT,
            ctypes.POINTER(wintypes.USHORT),
            ctypes.POINTER(wintypes.ULONG),
            ctypes.c_void_p,
            ctypes.c_void_p,
            wintypes.ULONG,
        ]
        hid.HidP_GetUsages.restype = ctypes.c_long

        _WIN32_LIBS = (user32, kernel32, hid)
        return _WIN32_LIBS


class DropCtrlRawInputMonitor:
    """Monitor WM_INPUT exclusivo de Drop CTRL para tacto efimero en RAM y teclas de volumen."""

    def __init__(self, on_event: Callable[[RawKeyEvent], None]) -> None:
        self._on_event = on_event
        self._lock = threading.Lock()
        self._state_lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._hwnd: int | None = None
        self._wndproc_ref: Any = None
        self._pressed_leds: set[int] = set()
        self._pressed_consumer_usages: set[int] = set()
        self._device_filter_cache: dict[int, bool] = {}
        self._preparsed_cache: dict[int, tuple[Any | None, int, int]] = {}

    @property
    def device_filter(self) -> str:
        return f"VID=0x{DROP_VID:04X} PID=0x{DROP_PID_RUNTIME:04X}"

    @property
    def is_running(self) -> bool:
        with self._lock:
            thread = self._thread
        return thread is not None and thread.is_alive()

    def _emit_event(self, event: RawKeyEvent) -> None:
        try:
            self._on_event(event)
        except Exception:
            pass

    def inject_event(
        self,
        led_index: int | None,
        pressed: bool = True,
        is_volume_key: bool = False,
    ) -> None:
        """Inyecta un evento tactil o de volumen simulado sin escribir en hardware ni disco."""
        idx: int | None = None
        if led_index is not None:
            if isinstance(led_index, bool) or (
                isinstance(led_index, float) and not math.isfinite(led_index)
            ):
                raise ValueError(f"Indice LED invalido: {led_index}")
            idx = int(led_index)
            if not 0 <= idx < LED_COUNT:
                raise ValueError(f"Indice LED fuera de rango [0..{LED_COUNT - 1}]: {idx}")
        elif not is_volume_key:
            raise ValueError("led_index no puede ser None salvo en eventos is_volume_key=True")

        event = RawKeyEvent(
            led_index=idx,
            vkey=VK_VOLUME_UP if (is_volume_key and idx is None) else 0,
            pressed=bool(pressed),
            is_volume_key=bool(is_volume_key),
            timestamp_mono=time.monotonic(),
        )
        self._emit_event(event)

    def handle_decoded_keyboard(
        self,
        device_is_drop: bool,
        make_code: int,
        flags: int,
        vkey: int,
        now_mono: float | None = None,
    ) -> None:
        """Procesa un paquete RAWKEYBOARD ya filtrado y deduplica auto-repeat MAKE."""
        if not device_is_drop:
            return

        vkey_int = int(vkey)
        flags_int = int(flags)
        make_int = int(make_code)
        pressed = not bool(flags_int & RI_KEY_BREAK)
        is_volume = is_volume_control_vkey(vkey_int)
        led_index = None if is_volume else map_raw_keyboard_to_led(make_int, flags_int, vkey_int)
        if led_index is None and not is_volume:
            return

        ts = time.monotonic() if now_mono is None else float(now_mono)
        with self._state_lock:
            if led_index is not None:
                if pressed:
                    if led_index in self._pressed_leds:
                        return
                    self._pressed_leds.add(led_index)
                else:
                    self._pressed_leds.discard(led_index)

        self._emit_event(
            RawKeyEvent(
                led_index=led_index,
                vkey=vkey_int,
                pressed=pressed,
                is_volume_key=is_volume,
                timestamp_mono=ts,
            )
        )

    def handle_decoded_consumer_hid(
        self,
        device_is_drop: bool,
        usage_page: int,
        usages: Sequence[int],
        now_mono: float | None = None,
    ) -> None:
        """Detecta usos de volumen en pagina HID Consumer Control (0x0C) de Drop CTRL."""
        if not device_is_drop or int(usage_page) != HID_USAGE_PAGE_CONSUMER:
            return

        active_usages = {int(u) for u in usages if int(u) in _CONSUMER_VOLUME_USAGE_TO_VKEY}
        ts = time.monotonic() if now_mono is None else float(now_mono)
        with self._state_lock:
            pressed_now = sorted(active_usages - self._pressed_consumer_usages)
            released_now = sorted(self._pressed_consumer_usages - active_usages)
            self._pressed_consumer_usages = active_usages

        for usage in pressed_now:
            self._emit_event(
                RawKeyEvent(
                    led_index=None,
                    vkey=_CONSUMER_VOLUME_USAGE_TO_VKEY[usage],
                    pressed=True,
                    is_volume_key=True,
                    timestamp_mono=ts,
                )
            )
        for usage in released_now:
            self._emit_event(
                RawKeyEvent(
                    led_index=None,
                    vkey=_CONSUMER_VOLUME_USAGE_TO_VKEY[usage],
                    pressed=False,
                    is_volume_key=True,
                    timestamp_mono=ts,
                )
            )

    def _clear_runtime_state(self) -> None:
        with self._state_lock:
            self._pressed_leds.clear()
            self._pressed_consumer_usages.clear()
            self._device_filter_cache.clear()
            self._preparsed_cache.clear()

    def _evict_device_handle(self, hdevice: int) -> None:
        with self._state_lock:
            was_drop = self._device_filter_cache.pop(hdevice, False)
            self._preparsed_cache.pop(hdevice, None)
            if was_drop:
                self._pressed_leds.clear()
                self._pressed_consumer_usages.clear()

    def _is_drop_device_handle(self, user32: Any, hdevice: int) -> bool:
        if hdevice <= 0:
            return False
        with self._state_lock:
            cached = self._device_filter_cache.get(hdevice)
        if cached is not None:
            return cached

        char_count = wintypes.UINT(0)
        res = user32.GetRawInputDeviceInfoW(
            wintypes.HANDLE(hdevice),
            RIDI_DEVICENAME,
            None,
            ctypes.byref(char_count),
        )
        if res == 0xFFFFFFFF or char_count.value == 0:
            return False

        buf = ctypes.create_unicode_buffer(char_count.value)
        res2 = user32.GetRawInputDeviceInfoW(
            wintypes.HANDLE(hdevice),
            RIDI_DEVICENAME,
            buf,
            ctypes.byref(char_count),
        )
        if res2 == 0xFFFFFFFF:
            return False

        matched = is_drop_ctrl_device_name(buf.value)
        with self._state_lock:
            self._device_filter_cache[hdevice] = matched
        return matched

    def _get_consumer_hid_preparsed(
        self,
        user32: Any,
        hid: Any,
        hdevice: int,
    ) -> tuple[Any, int, int] | None:
        with self._state_lock:
            cached = self._preparsed_cache.get(hdevice)
        if cached is not None:
            buf, usage_page, max_len = cached
            if buf is not None and usage_page == HID_USAGE_PAGE_CONSUMER:
                return (buf, usage_page, max_len)
            return None

        byte_count = wintypes.UINT(0)
        res = user32.GetRawInputDeviceInfoW(
            wintypes.HANDLE(hdevice),
            RIDI_PREPARSEDDATA,
            None,
            ctypes.byref(byte_count),
        )
        if res == 0xFFFFFFFF or byte_count.value == 0:
            return None

        preparsed_buf = (ctypes.c_ubyte * byte_count.value)()
        res2 = user32.GetRawInputDeviceInfoW(
            wintypes.HANDLE(hdevice),
            RIDI_PREPARSEDDATA,
            preparsed_buf,
            ctypes.byref(byte_count),
        )
        if res2 == 0xFFFFFFFF:
            return None

        caps = _HIDP_CAPS()
        preparsed_ptr = ctypes.cast(preparsed_buf, ctypes.c_void_p)
        if hid.HidP_GetCaps(preparsed_ptr, ctypes.byref(caps)) != _HIDP_STATUS_SUCCESS:
            return None

        usage_page = int(caps.UsagePage)
        if usage_page == HID_USAGE_PAGE_CONSUMER:
            max_len = int(hid.HidP_MaxUsageListLength(_HIDP_INPUT, HID_USAGE_PAGE_CONSUMER, preparsed_ptr))
            entry: tuple[Any | None, int, int] = (preparsed_buf, usage_page, max_len)
            with self._state_lock:
                self._preparsed_cache[hdevice] = entry
            return (preparsed_buf, usage_page, max_len)

        with self._state_lock:
            self._preparsed_cache[hdevice] = (None, usage_page, 0)
        return None

    def _process_raw_input_message(self, user32: Any, hid: Any, lparam: int) -> None:
        if self._stop_event.is_set():
            return
        h_raw = wintypes.HANDLE(lparam)
        header_size = ctypes.sizeof(_RAWINPUTHEADER)
        size = wintypes.UINT(0)
        if user32.GetRawInputData(h_raw, RID_INPUT, None, ctypes.byref(size), header_size) == 0xFFFFFFFF:
            return
        if size.value < header_size:
            return

        raw_buf = (ctypes.c_ubyte * size.value)()
        copied = user32.GetRawInputData(h_raw, RID_INPUT, raw_buf, ctypes.byref(size), header_size)
        if copied == 0xFFFFFFFF or copied < header_size:
            return

        raw = ctypes.cast(raw_buf, ctypes.POINTER(_RAWINPUT)).contents
        dw_type = int(raw.header.dwType)
        if dw_type not in (RIM_TYPEKEYBOARD, RIM_TYPEHID):
            return

        hdevice = int(raw.header.hDevice or 0)
        if not self._is_drop_device_handle(user32, hdevice):
            return

        if dw_type == RIM_TYPEKEYBOARD:
            if copied < header_size + ctypes.sizeof(_RAWKEYBOARD):
                return
            self.handle_decoded_keyboard(
                device_is_drop=True,
                make_code=int(raw.data.keyboard.MakeCode),
                flags=int(raw.data.keyboard.Flags),
                vkey=int(raw.data.keyboard.VKey),
            )
            return

        if copied < header_size + 8:
            return
        dw_size_hid = int(raw.data.hid.dwSizeHid)
        dw_count = int(raw.data.hid.dwCount)
        if dw_size_hid <= 0 or dw_count <= 0:
            return
        data_offset = header_size + _RAWHID.bRawData.offset
        if data_offset + dw_size_hid * dw_count > copied:
            return

        preparsed_info = self._get_consumer_hid_preparsed(user32, hid, hdevice)
        if preparsed_info is None:
            return
        preparsed_buf, usage_page, max_len = preparsed_info
        if max_len <= 0:
            return

        preparsed_ptr = ctypes.cast(preparsed_buf, ctypes.c_void_p)
        base_addr = ctypes.addressof(raw_buf) + data_offset
        usage_buf = (wintypes.USHORT * max_len)()
        for idx in range(dw_count):
            usage_len = wintypes.ULONG(max_len)
            report_ptr = ctypes.c_void_p(base_addr + idx * dw_size_hid)
            status = hid.HidP_GetUsages(
                _HIDP_INPUT,
                usage_page,
                0,
                usage_buf,
                ctypes.byref(usage_len),
                preparsed_ptr,
                report_ptr,
                dw_size_hid,
            )
            if status == _HIDP_STATUS_SUCCESS:
                usages = [int(usage_buf[i]) for i in range(int(usage_len.value))]
                self.handle_decoded_consumer_hid(
                    device_is_drop=True,
                    usage_page=usage_page,
                    usages=usages,
                )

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
                name="ctrl-raw-input",
                daemon=True,
            )
            self._thread.start()
        ready.wait(timeout=1.0)

    def _run_loop(self, ready: threading.Event) -> None:
        win32 = _setup_win32()
        if win32 is None:
            ready.set()
            return
        user32, kernel32, hid = win32
        hinst = kernel32.GetModuleHandleW(None)
        class_name = f"CtrlStudioRawInput_{id(self)}"
        hwnd = None
        destroyed = False
        registered_devices: list[tuple[int, int]] = []

        def _wndproc(h: int, msg: int, wparam: int, lparam: int) -> int:
            nonlocal destroyed
            if msg == WM_INPUT:
                self._process_raw_input_message(user32, hid, int(lparam))
                return int(user32.DefWindowProcW(h, msg, wparam, lparam))
            if msg == WM_INPUT_DEVICE_CHANGE:
                if int(wparam) == GIDC_REMOVAL:
                    handle_val = int(wintypes.HANDLE(lparam).value or 0)
                    if handle_val:
                        self._evict_device_handle(handle_val)
                return 0
            if msg == WM_CLOSE:
                user32.DestroyWindow(h)
                return 0
            if msg == WM_DESTROY:
                destroyed = True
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
            self._wndproc_ref = None
            ready.set()
            return

        try:
            hwnd = user32.CreateWindowExW(
                0,
                class_name,
                "CTRL-Studio WM_INPUT Sink",
                0,
                0,
                0,
                0,
                0,
                HWND_MESSAGE,
                None,
                hinst,
                None,
            )
            if not hwnd:
                ready.set()
                return

            rid_size = ctypes.sizeof(_RAWINPUTDEVICE)
            for usage_page, usage in (
                (HID_USAGE_PAGE_GENERIC, HID_USAGE_GENERIC_KEYBOARD),
                (HID_USAGE_PAGE_CONSUMER, HID_USAGE_CONSUMER_CONTROL),
            ):
                rid = _RAWINPUTDEVICE(
                    usUsagePage=usage_page,
                    usUsage=usage,
                    dwFlags=RIDEV_INPUTSINK | RIDEV_DEVNOTIFY,
                    hwndTarget=hwnd,
                )
                if user32.RegisterRawInputDevices(ctypes.byref(rid), 1, rid_size):
                    registered_devices.append((usage_page, usage))

            with self._lock:
                self._hwnd = int(hwnd)
                stopping = self._stop_event.is_set()

            ready.set()
            if stopping:
                user32.DestroyWindow(hwnd)

            msg = wintypes.MSG()
            while not self._stop_event.is_set():
                res = user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
                if res <= 0:
                    break
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
        finally:
            rid_size = ctypes.sizeof(_RAWINPUTDEVICE)
            for usage_page, usage in registered_devices:
                try:
                    rid = _RAWINPUTDEVICE(
                        usUsagePage=usage_page,
                        usUsage=usage,
                        dwFlags=RIDEV_REMOVE,
                        hwndTarget=None,
                    )
                    user32.RegisterRawInputDevices(ctypes.byref(rid), 1, rid_size)
                except OSError:
                    pass
            if hwnd and not destroyed:
                try:
                    user32.DestroyWindow(hwnd)
                except OSError:
                    pass
            with self._lock:
                self._hwnd = None
            try:
                user32.UnregisterClassW(class_name, hinst)
            except OSError:
                pass
            self._clear_runtime_state()
            self._wndproc_ref = None
            ready.set()

    def stop(self) -> None:
        self._stop_event.set()
        with self._lock:
            hwnd = self._hwnd
            thread = self._thread
        if hwnd and sys.platform == "win32":
            win32 = _setup_win32()
            if win32 is not None:
                user32, _, _ = win32
                try:
                    user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
                except OSError:
                    pass
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=1.5)
        with self._lock:
            if self._thread is thread:
                self._thread = None
        self._clear_runtime_state()
