"""Driver HID/XAP en Python estandar + ctypes Win32 para Drop CTRL v2 (STM32F303)."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
from dataclasses import dataclass
from enum import IntEnum
import gzip
import json
import random
import struct
import threading
import time
from typing import Any, Iterable, Protocol, Sequence
import zlib

from src.config import (
    DROP_PID_BOOTLOADER,
    DROP_PID_RUNTIME,
    DROP_VID,
    XAP_HID_REPORT_BYTES,
    XAP_USAGE,
    XAP_USAGE_PAGE,
)

# Geometria verificada de los 119 LEDs fisicos (g_led_config firmware 1.1.0)
LED_COUNT = 119
KEY_LED_COUNT = 87
UNDERGLOW_LED_START = 87
UNDERGLOW_LED_COUNT = 32
OVERLAY_LAYER_COUNT = 8
OVERLAY_MAX_LEDS_PER_PACKET = 11
OVERLAY_GET_MULTI_BYTES = 13  # [layer, count, idx[11]]
OVERLAY_SET_MULTI_BYTES = 57  # [layer, count, idx[11], rgba[44]]
RGB_MATRIX_MAX_VAL = 191  # Tope 0xBF aplicado por firmware QMK en modos HSV

KEY_LED_INDEX: dict[str, int] = {
    "ESC": 0,
    "F1": 1, "F2": 2, "F3": 3, "F4": 4,
    "F5": 5, "F6": 6, "F7": 7, "F8": 8,
    "F9": 9, "F10": 10, "F11": 11, "F12": 12,
    "PRTSC": 13, "SCRLK": 14, "PAUSE": 15,
    "GRV": 16, "1": 17, "2": 18, "3": 19, "4": 20, "5": 21,
    "6": 22, "7": 23, "8": 24, "9": 25, "0": 26, "MINS": 27, "EQL": 28, "BSPC": 29,
    "INS": 30, "HOME": 31, "PGUP": 32,
    "TAB": 33, "Q": 34, "W": 35, "E": 36, "R": 37, "T": 38, "Y": 39, "U": 40,
    "I": 41, "O": 42, "P": 43, "LBRC": 44, "RBRC": 45, "BSLS": 46,
    "DEL": 47, "END": 48, "PGDN": 49,
    "CAPS": 50, "A": 51, "S": 52, "D": 53, "F": 54, "G": 55, "H": 56, "J": 57,
    "K": 58, "L": 59, "SCLN": 60, "QUOT": 61, "ENT": 62,
    "LSFT": 63, "Z": 64, "X": 65, "C": 66, "V": 67, "B": 68, "N": 69, "M": 70,
    "COMM": 71, "DOT": 72, "SLSH": 73, "RSFT": 74, "UP": 75,
    "LCTL": 76, "LGUI": 77, "LALT": 78, "SPC": 79, "RALT": 80, "FN": 81, "APP": 82, "RCTL": 83,
    "LEFT": 84, "DOWN": 85, "RGHT": 86,
}

LED_REGIONS: dict[str, tuple[int, ...]] = {
    "all": tuple(range(LED_COUNT)),
    "keys": tuple(range(KEY_LED_COUNT)),
    "underglow": tuple(range(UNDERGLOW_LED_START, LED_COUNT)),
    "underglow_front": tuple(range(87, 100)),
    "underglow_left": (100, 101, 102),
    "underglow_back": tuple(range(103, 116)),
    "underglow_right": (116, 117, 118),
    "wasd": (KEY_LED_INDEX["W"], KEY_LED_INDEX["A"], KEY_LED_INDEX["S"], KEY_LED_INDEX["D"]),
    "arrows": (
        KEY_LED_INDEX["UP"],
        KEY_LED_INDEX["LEFT"],
        KEY_LED_INDEX["DOWN"],
        KEY_LED_INDEX["RGHT"],
    ),
    "f_row": tuple(range(1, 13)),
    "indicators": (KEY_LED_INDEX["SCRLK"], KEY_LED_INDEX["CAPS"]),
}


class XapStatus(IntEnum):
    FAILED = 0
    SUCCESS = 1
    ERROR_SECURE = 2


class XapSubsystem(IntEnum):
    XAP = 0x00
    QMK = 0x01
    KEYBOARD = 0x02
    KEYMAP = 0x04
    LIGHTING = 0x06


class KeyboardRoute(IntEnum):
    VERSION = 0x00
    CAPABILITIES = 0x01
    GET_RGB_LAYER = 0x02
    SET_RGB_LAYER = 0x03
    SAVE_RGB_LAYERS = 0x04
    GET_RGB_OVERLAY_ENABLED = 0x05
    SET_RGB_OVERLAY_ENABLED = 0x06
    GET_RGB_OVERLAY_LAYER_ENABLE = 0x07
    SET_RGB_OVERLAY_LAYER_ENABLE = 0x08
    GET_RGB_OVERLAY_LED = 0x09
    SET_RGB_OVERLAY_LED = 0x0A
    GET_MULTIPLE_RGB_OVERLAY_LEDS = 0x0B
    SET_MULTIPLE_RGB_OVERLAY_LEDS = 0x0C
    SAVE_RGB_OVERLAY = 0x0F  # Escribe 3817 B en EEPROM: usar solo bajo peticion explicita


class RgbMatrixRoute(IntEnum):
    GET_CONFIG = 0x03
    SET_CONFIG = 0x04
    SAVE = 0x05


class XapHidError(RuntimeError):
    """Error base de comunicacion HID/XAP."""


class XapDeviceNotFoundError(XapHidError):
    """No se encontro la interfaz XAP del Drop CTRL v2."""


class XapDisconnectedError(XapHidError):
    """El teclado se desconecto o la interfaz HID se invalido durante I/O."""


class XapCommandError(XapHidError):
    """Error devuelto por el firmware QMK XAP para una ruta especifica."""

    def __init__(self, routes: tuple[int, ...], status: int, payload: bytes = b"") -> None:
        self.routes = routes
        self.status = status
        self.payload = payload
        route_str = ".".join(f"0x{r:02X}" for r in routes)
        super().__init__(f"Fallo comando XAP ({route_str}): status={status}")


@dataclass(frozen=True)
class RgbaPixel:
    """Color RGBA para RGBOverlay (`alpha=255` aplica boost 0..255 directo en hardware)."""

    r: int
    g: int
    b: int
    a: int = 255

    def __post_init__(self) -> None:
        for name, val in (("r", self.r), ("g", self.g), ("b", self.b), ("a", self.a)):
            if not 0 <= val <= 255:
                raise ValueError(f"Componente {name} fuera de rango [0..255]: {val}")

    def to_bytes(self) -> bytes:
        return bytes((self.r, self.g, self.b, self.a))

    @classmethod
    def from_bytes(cls, raw: bytes | Sequence[int]) -> RgbaPixel:
        if len(raw) < 4:
            raise ValueError(f"Se esperan 4 bytes RGBA, recibido len={len(raw)}")
        return cls(int(raw[0]), int(raw[1]), int(raw[2]), int(raw[3]))

    @classmethod
    def transparent(cls) -> RgbaPixel:
        return cls(0, 0, 0, 0)


@dataclass(frozen=True)
class RgbMatrixConfig:
    """Configuracion global RGB Matrix (0x06.0x04.0x03/0x04)."""

    enable: bool
    mode: int
    hue: int
    sat: int
    val: int
    speed: int
    flags: int

    def to_bytes(self) -> bytes:
        clamped_val = min(RGB_MATRIX_MAX_VAL, max(0, int(self.val)))
        return bytes(
            (
                1 if self.enable else 0,
                int(self.mode) & 0xFF,
                int(self.hue) & 0xFF,
                int(self.sat) & 0xFF,
                clamped_val & 0xFF,
                int(self.speed) & 0xFF,
                int(self.flags) & 0xFF,
            )
        )

    @classmethod
    def from_bytes(cls, raw: bytes) -> RgbMatrixConfig:
        if len(raw) < 7:
            raise ValueError(f"RgbMatrixConfig requiere >=7 B, recibido {len(raw)} B")
        return cls(
            enable=bool(raw[0]),
            mode=raw[1],
            hue=raw[2],
            sat=raw[3],
            val=raw[4],
            speed=raw[5],
            flags=raw[6],
        )


@dataclass(frozen=True)
class RgbLayerConfig:
    """Configuracion RGB por capa QMK (`0x02.0x02` / `0x02.0x03`)."""

    layer: int
    enable: bool
    mode: int
    hue: int
    sat: int
    val: int

    def to_bytes(self) -> bytes:
        validate_layer(self.layer)
        return bytes(
            (
                self.layer,
                1 if self.enable else 0,
                int(self.mode) & 0xFF,
                int(self.hue) & 0xFF,
                int(self.sat) & 0xFF,
                min(RGB_MATRIX_MAX_VAL, max(0, int(self.val))) & 0xFF,
            )
        )

    @classmethod
    def from_bytes(cls, layer: int, raw: bytes) -> RgbLayerConfig:
        if len(raw) < 5:
            raise ValueError(f"RgbLayerConfig requiere >=5 B, recibido {len(raw)} B")
        return cls(
            layer=layer,
            enable=bool(raw[0]),
            mode=raw[1],
            hue=raw[2],
            sat=raw[3],
            val=raw[4],
        )


@dataclass(frozen=True)
class OverlaySnapshot:
    """Instantanea completa en RAM del estado RGBOverlay para restauracion segura."""

    overlay_enabled: bool
    layer_enables: dict[int, bool]
    pixels_by_layer: dict[int, list[RgbaPixel]]


class XapTransport(Protocol):
    """Contrato minimo de transporte XAP sincrono/hilo-seguro."""

    def query_route(
        self, routes: Sequence[int], data: bytes = b"", timeout_ms: int = 1000
    ) -> tuple[int, bytes]:
        ...

    def query(
        self, subsystem: int, route: int, data: bytes = b"", timeout_ms: int = 1000
    ) -> tuple[int, bytes]:
        ...

    def close(self) -> None:
        ...


def validate_layer(layer: int) -> int:
    if not 0 <= layer < OVERLAY_LAYER_COUNT:
        raise ValueError(f"Capa fuera de rango [0..{OVERLAY_LAYER_COUNT - 1}]: {layer}")
    return layer


def validate_led_index(led_index: int) -> int:
    if not 0 <= led_index < LED_COUNT:
        raise ValueError(f"Indice LED fuera de rango [0..{LED_COUNT - 1}]: {led_index}")
    return led_index


HARDWARE_LAYER_NAMES: dict[int, str] = {
    0: "BASE (L0)",
    1: "FUNCTION Fn (L1)",
    2: "Fn + LCtrl (L2)",
    3: "PERSONALIZADA (L3)",
    4: "PERSONALIZADA (L4)",
    5: "PERSONALIZADA (L5)",
    6: "PERSONALIZADA (L6)",
    7: "PERSONALIZADA (L7)",
}

_QMK_KEYCODE_NAMES: dict[int, str] = {
    0x0000: "NO",
    0x0001: "TRNS",
    0x00A5: "PWR",
    0x00A6: "SLEP",
    0x00A7: "WAKE",
    0x00A8: "MUTE",
    0x00A9: "VOLU",
    0x00AA: "VOLD",
    0x00AB: "MNXT",
    0x00AC: "MPRV",
    0x00AD: "MSTP",
    0x00AE: "MPLY",
    0x7013: "NK_TOGG",
    0x7820: "RGB_TOG",
    0x7821: "RGB_MOD",
    0x7822: "RGB_RMOD",
    0x7823: "RGB_HUI",
    0x7824: "RGB_HUD",
    0x7825: "RGB_SAI",
    0x7826: "RGB_SAD",
    0x7827: "RGB_VAI",
    0x7828: "RGB_VAD",
    0x7829: "RGB_SPI",
    0x782A: "RGB_SPD",
    0x782B: "RGB_M_P",
    0x782C: "RGB_M_B",
    0x782D: "RGB_M_R",
    0x782E: "RGB_M_SW",
    0x782F: "RGB_M_SN",
    0x7830: "RGB_M_K",
    0x7831: "RGB_M_X",
    0x7832: "RGB_M_G",
    0x7C00: "QK_BOOT",
    0x7C01: "QK_RBT",
    0x7C03: "QK_CLR_EE",
    0x7E00: "RO_TOGG",
    0x7E01: "SD_TOGG",
    0x7E40: "DROP_0",
    0x7E41: "DROP_1",
    0x7E42: "DROP_2",
    0x7E43: "DROP_3",
}

_QMK_LAYER_OPS: tuple[tuple[int, int, str], ...] = (
    (0x5200, 0x521F, "TO"),
    (0x5220, 0x523F, "MO"),
    (0x5240, 0x525F, "DF"),
    (0x5260, 0x527F, "TG"),
    (0x5280, 0x529F, "OSL"),
    (0x52A0, 0x52BF, "TT"),
)


def format_qmk_keycode(code: int) -> str:
    """Convierte un keycode uint16 de QMK 0.25.x en etiqueta legible compacta."""
    kc = int(code) & 0xFFFF
    if kc in _QMK_KEYCODE_NAMES:
        return _QMK_KEYCODE_NAMES[kc]
    for lo, hi, prefix in _QMK_LAYER_OPS:
        if lo <= kc <= hi:
            return f"{prefix}({kc & 0x1F})"
    if 0x0004 <= kc <= 0x001D:
        return f"KC_{chr(65 + kc - 0x0004)}"
    if 0x001E <= kc <= 0x0026:
        return f"KC_{kc - 0x001E + 1}"
    if kc == 0x0027:
        return "KC_0"
    if 0x003A <= kc <= 0x0045:
        return f"F{kc - 0x0039}"
    if 0x00E0 <= kc <= 0x00E7:
        mods = ("LCTL", "LSFT", "LALT", "LGUI", "RCTL", "RSFT", "RALT", "RGUI")
        return mods[kc - 0x00E0]
    if 0x7000 <= kc <= 0x70FF:
        return f"MAGIC_0x{kc:04X}"
    return f"KC_0x{kc:04X}"


def format_qmk_version(raw: bytes) -> str:
    """Convierte uint32 BCD little-endian QMK a cadena semver X.Y.Z."""
    hex_str = "".join(f"{b:02x}" for b in reversed(raw))
    return f"{int(hex_str[0:2], 10)}.{int(hex_str[2:4], 10)}.{int(hex_str[4:8], 10)}"


def compute_frame_power_ratio(pixels: Sequence[RgbaPixel]) -> float:
    """Estima fraccion de consumo LED (0.0..1.0) considerando brillo efectivo por alpha."""
    if not pixels:
        return 0.0
    total = 0.0
    for px in pixels:
        if px.a == 0:
            continue
        alpha_factor = px.a / 255.0
        total += (px.r + px.g + px.b) * alpha_factor
    return min(1.0, total / (len(pixels) * 3 * 255.0))


def scale_pixels_for_budget(
    pixels: Sequence[RgbaPixel],
    max_power_budget_pct: int,
) -> tuple[list[RgbaPixel], float]:
    """Escala proporcionalmente R, G, B si el consumo estimado supera el presupuesto USB."""
    if not 10 <= max_power_budget_pct <= 100:
        raise ValueError(f"Presupuesto fuera de rango [10..100]: {max_power_budget_pct}")
    ratio = compute_frame_power_ratio(pixels)
    limit = max_power_budget_pct / 100.0
    if ratio <= limit or ratio == 0.0:
        return list(pixels), 1.0
    scale = limit / ratio
    scaled = [
        RgbaPixel(
            r=int(round(px.r * scale)),
            g=int(round(px.g * scale)),
            b=int(round(px.b * scale)),
            a=px.a,
        )
        for px in pixels
    ]
    return scaled, scale


def pack_get_multiple_overlay_leds(layer: int, indices: Sequence[int]) -> bytes:
    """Codifica solicitud fija de 13 B para `GetMultipleRGBOverlayLEDs` (0x02, 0x0B)."""
    validate_layer(layer)
    if not 1 <= len(indices) <= OVERLAY_MAX_LEDS_PER_PACKET:
        raise ValueError(
            f"GetMultipleRGBOverlayLEDs acepta 1..{OVERLAY_MAX_LEDS_PER_PACKET} indices; recibido {len(indices)}"
        )
    buf = bytearray(OVERLAY_GET_MULTI_BYTES)
    buf[0] = layer
    buf[1] = len(indices)
    for pos, idx in enumerate(indices):
        buf[2 + pos] = validate_led_index(idx)
    return bytes(buf)


def pack_set_multiple_overlay_leds(
    layer: int,
    updates: Sequence[tuple[int, RgbaPixel]],
) -> list[bytes]:
    """Empaqueta actualizaciones arbitrarias en tramas fijas de 57 B (hasta 11 LEDs/trama)."""
    validate_layer(layer)
    if not updates:
        return []
    packets: list[bytes] = []
    for start in range(0, len(updates), OVERLAY_MAX_LEDS_PER_PACKET):
        batch = updates[start : start + OVERLAY_MAX_LEDS_PER_PACKET]
        pkt = bytearray(OVERLAY_SET_MULTI_BYTES)
        pkt[0] = layer
        pkt[1] = len(batch)
        for slot, (led_idx, px) in enumerate(batch):
            pkt[2 + slot] = validate_led_index(led_idx)
            base_rgba = 13 + (slot * 4)
            pkt[base_rgba : base_rgba + 4] = px.to_bytes()
        packets.append(bytes(pkt))
    return packets


# --- Bindings Win32 nativos (SetupAPI / hid.dll / kernel32.dll) ---

_DIGCF_PRESENT = 0x00000002
_DIGCF_DEVICEINTERFACE = 0x00000010
_INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value
_GENERIC_READ = 0x80000000
_GENERIC_WRITE = 0x40000000
_FILE_SHARE_READ = 0x00000001
_FILE_SHARE_WRITE = 0x00000002
_OPEN_EXISTING = 3
_FILE_FLAG_OVERLAPPED = 0x40000000
_ERROR_IO_PENDING = 997
_WAIT_OBJECT_0 = 0
_WAIT_TIMEOUT = 258
_DISCONNECT_WIN_ERRORS = {6, 22, 31, 1167}


class _GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]


class _SP_DEVICE_INTERFACE_DATA(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("InterfaceClassGuid", _GUID),
        ("Flags", wintypes.DWORD),
        ("Reserved", ctypes.c_size_t),
    ]


class _HIDD_ATTRIBUTES(ctypes.Structure):
    _fields_ = [
        ("Size", wintypes.ULONG),
        ("VendorID", wintypes.USHORT),
        ("ProductID", wintypes.USHORT),
        ("VersionNumber", wintypes.USHORT),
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


class _OVERLAPPED(ctypes.Structure):
    _fields_ = [
        ("Internal", ctypes.c_size_t),
        ("InternalHigh", ctypes.c_size_t),
        ("Offset", wintypes.DWORD),
        ("OffsetHigh", wintypes.DWORD),
        ("hEvent", wintypes.HANDLE),
    ]


_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_setupapi = ctypes.WinDLL("setupapi", use_last_error=True)
_hid = ctypes.WinDLL("hid", use_last_error=True)

_kernel32.CreateFileW.argtypes = [
    wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
    wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE,
]
_kernel32.CreateFileW.restype = wintypes.HANDLE
_kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
_kernel32.CloseHandle.restype = wintypes.BOOL
_kernel32.CreateEventW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR]
_kernel32.CreateEventW.restype = wintypes.HANDLE
_kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
_kernel32.WaitForSingleObject.restype = wintypes.DWORD
_kernel32.GetOverlappedResult.argtypes = [
    wintypes.HANDLE, ctypes.POINTER(_OVERLAPPED), ctypes.POINTER(wintypes.DWORD), wintypes.BOOL,
]
_kernel32.GetOverlappedResult.restype = wintypes.BOOL
_kernel32.CancelIoEx.argtypes = [wintypes.HANDLE, ctypes.POINTER(_OVERLAPPED)]
_kernel32.CancelIoEx.restype = wintypes.BOOL
_kernel32.WriteFile.argtypes = [
    wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.POINTER(_OVERLAPPED),
]
_kernel32.WriteFile.restype = wintypes.BOOL
_kernel32.ReadFile.argtypes = [
    wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.POINTER(_OVERLAPPED),
]
_kernel32.ReadFile.restype = wintypes.BOOL

_setupapi.SetupDiGetClassDevsW.argtypes = [
    ctypes.POINTER(_GUID), wintypes.LPCWSTR, wintypes.HWND, wintypes.DWORD,
]
_setupapi.SetupDiGetClassDevsW.restype = ctypes.c_void_p
_setupapi.SetupDiEnumDeviceInterfaces.argtypes = [
    ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(_GUID), wintypes.DWORD, ctypes.POINTER(_SP_DEVICE_INTERFACE_DATA),
]
_setupapi.SetupDiEnumDeviceInterfaces.restype = wintypes.BOOL
_setupapi.SetupDiGetDeviceInterfaceDetailW.argtypes = [
    ctypes.c_void_p, ctypes.POINTER(_SP_DEVICE_INTERFACE_DATA), ctypes.c_void_p,
    wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p,
]
_setupapi.SetupDiGetDeviceInterfaceDetailW.restype = wintypes.BOOL
_setupapi.SetupDiDestroyDeviceInfoList.argtypes = [ctypes.c_void_p]
_setupapi.SetupDiDestroyDeviceInfoList.restype = wintypes.BOOL

_hid.HidD_GetHidGuid.argtypes = [ctypes.POINTER(_GUID)]
_hid.HidD_GetAttributes.argtypes = [wintypes.HANDLE, ctypes.POINTER(_HIDD_ATTRIBUTES)]
_hid.HidD_GetAttributes.restype = wintypes.BOOL
_hid.HidD_GetPreparsedData.argtypes = [wintypes.HANDLE, ctypes.POINTER(ctypes.c_void_p)]
_hid.HidD_GetPreparsedData.restype = wintypes.BOOL
_hid.HidD_FreePreparsedData.argtypes = [ctypes.c_void_p]
_hid.HidD_FreePreparsedData.restype = wintypes.BOOL
_hid.HidP_GetCaps.argtypes = [ctypes.c_void_p, ctypes.POINTER(_HIDP_CAPS)]
_hid.HidP_GetCaps.restype = ctypes.c_long


def enumerate_drop_hid_interfaces(vid: int = DROP_VID) -> list[dict]:
    """Lista todas las interfaces HID de Drop conectadas actualmente en Windows."""
    hid_guid = _GUID()
    _hid.HidD_GetHidGuid(ctypes.byref(hid_guid))
    dev_info = _setupapi.SetupDiGetClassDevsW(
        ctypes.byref(hid_guid), None, None, _DIGCF_PRESENT | _DIGCF_DEVICEINTERFACE
    )
    if not dev_info or dev_info == _INVALID_HANDLE_VALUE:
        raise OSError(ctypes.get_last_error(), "SetupDiGetClassDevsW fallo")

    found: list[dict] = []
    try:
        idx = 0
        iface = _SP_DEVICE_INTERFACE_DATA()
        iface.cbSize = ctypes.sizeof(_SP_DEVICE_INTERFACE_DATA)
        cb_detail_size = 8 if ctypes.sizeof(ctypes.c_void_p) == 8 else 6

        while _setupapi.SetupDiEnumDeviceInterfaces(
            dev_info, None, ctypes.byref(hid_guid), idx, ctypes.byref(iface)
        ):
            idx += 1
            req = wintypes.DWORD(0)
            _setupapi.SetupDiGetDeviceInterfaceDetailW(
                dev_info, ctypes.byref(iface), None, 0, ctypes.byref(req), None
            )
            if req.value < cb_detail_size:
                continue
            buf = ctypes.create_string_buffer(req.value)
            struct.pack_into("<I", buf, 0, cb_detail_size)
            if not _setupapi.SetupDiGetDeviceInterfaceDetailW(
                dev_info, ctypes.byref(iface), buf, req.value, None, None
            ):
                continue
            path = ctypes.wstring_at(ctypes.addressof(buf) + 4)

            handle = _kernel32.CreateFileW(
                path, 0, _FILE_SHARE_READ | _FILE_SHARE_WRITE, None, _OPEN_EXISTING, 0, None
            )
            if handle == _INVALID_HANDLE_VALUE:
                continue
            try:
                attrs = _HIDD_ATTRIBUTES()
                attrs.Size = ctypes.sizeof(_HIDD_ATTRIBUTES)
                if not _hid.HidD_GetAttributes(handle, ctypes.byref(attrs)):
                    continue
                if attrs.VendorID != vid:
                    continue
                preparsed = ctypes.c_void_p()
                caps = _HIDP_CAPS()
                if _hid.HidD_GetPreparsedData(handle, ctypes.byref(preparsed)):
                    try:
                        _hid.HidP_GetCaps(preparsed, ctypes.byref(caps))
                    finally:
                        _hid.HidD_FreePreparsedData(preparsed)
                found.append(
                    {
                        "path": path,
                        "vid": attrs.VendorID,
                        "pid": attrs.ProductID,
                        "version": attrs.VersionNumber,
                        "usage_page": caps.UsagePage,
                        "usage": caps.Usage,
                        "in_len": caps.InputReportByteLength,
                        "out_len": caps.OutputReportByteLength,
                        "feat_len": caps.FeatureReportByteLength,
                    }
                )
            finally:
                _kernel32.CloseHandle(handle)
    finally:
        _setupapi.SetupDiDestroyDeviceInfoList(dev_info)
    return found


def find_drop_xap_interface(
    vid: int = DROP_VID,
    pid: int = DROP_PID_RUNTIME,
    usage_page: int = XAP_USAGE_PAGE,
    usage: int = XAP_USAGE,
) -> dict | None:
    """Busca la interfaz HID XAP mi_02 activa del Drop CTRL v2."""
    for iface in enumerate_drop_hid_interfaces(vid=vid):
        if (
            iface["pid"] == pid
            and iface["usage_page"] == usage_page
            and iface["usage"] == usage
        ):
            return iface
    return None


class WinXapChannel:
    """Canal HID overlapped hilo-seguro para tramas QMK XAP en Windows."""

    def __init__(self, device_path: str, report_len: int = XAP_HID_REPORT_BYTES) -> None:
        self.device_path = device_path
        self.report_len = report_len
        self._lock = threading.RLock()
        self.handle = _kernel32.CreateFileW(
            device_path,
            _GENERIC_READ | _GENERIC_WRITE,
            _FILE_SHARE_READ | _FILE_SHARE_WRITE,
            None,
            _OPEN_EXISTING,
            _FILE_FLAG_OVERLAPPED,
            None,
        )
        if self.handle == _INVALID_HANDLE_VALUE:
            err = ctypes.get_last_error()
            if err in _DISCONNECT_WIN_ERRORS:
                raise XapDisconnectedError(f"Interfaz HID no disponible (err={err}): {device_path}")
            raise OSError(err, f"No se pudo abrir {device_path}")

    @property
    def is_open(self) -> bool:
        return getattr(self, "handle", _INVALID_HANDLE_VALUE) != _INVALID_HANDLE_VALUE

    def close(self) -> None:
        with self._lock:
            if self.is_open:
                _kernel32.CloseHandle(self.handle)
                self.handle = _INVALID_HANDLE_VALUE

    def __enter__(self) -> WinXapChannel:
        return self

    def __exit__(self, *_args) -> None:
        self.close()

    def _raise_for_win_error(self, err: int, context: str) -> None:
        if err in _DISCONNECT_WIN_ERRORS:
            raise XapDisconnectedError(f"Teclado desconectado en {context} (winerr={err})")
        raise OSError(err, f"{context} fallo (winerr={err})")

    def _io_overlapped(self, is_write: bool, raw_buf: ctypes.Array, timeout_ms: int) -> bytes:
        if not self.is_open:
            raise XapDisconnectedError("El canal HID esta cerrado.")
        event = _kernel32.CreateEventW(None, True, False, None)
        if not event:
            raise OSError(ctypes.get_last_error(), "CreateEventW fallo")
        ov = _OVERLAPPED()
        ov.hEvent = event
        transferred = wintypes.DWORD(0)
        try:
            fn = _kernel32.WriteFile if is_write else _kernel32.ReadFile
            ok = fn(
                self.handle,
                raw_buf,
                self.report_len,
                ctypes.byref(transferred),
                ctypes.byref(ov),
            )
            if not ok:
                err = ctypes.get_last_error()
                if err != _ERROR_IO_PENDING:
                    self._raise_for_win_error(err, "WriteFile" if is_write else "ReadFile")
                wait = _kernel32.WaitForSingleObject(event, timeout_ms)
                if wait == _WAIT_TIMEOUT:
                    _kernel32.CancelIoEx(self.handle, ctypes.byref(ov))
                    raise TimeoutError(f"Timeout HID ({timeout_ms} ms)")
                if wait != _WAIT_OBJECT_0:
                    raise OSError(ctypes.get_last_error(), f"WaitForSingleObject={wait}")
                if not _kernel32.GetOverlappedResult(
                    self.handle, ctypes.byref(ov), ctypes.byref(transferred), False
                ):
                    self._raise_for_win_error(ctypes.get_last_error(), "GetOverlappedResult")
            return bytes(raw_buf[: transferred.value])
        finally:
            _kernel32.CloseHandle(event)

    def query_route(
        self,
        routes: Sequence[int],
        data: bytes = b"",
        timeout_ms: int = 1000,
    ) -> tuple[int, bytes]:
        """Envia trama XAP con ruta de 2 o mas bytes y devuelve (status, payload)."""
        if not routes:
            raise ValueError("Se requiere al menos un byte de ruta XAP.")
        total_body = len(routes) + len(data)
        max_body = self.report_len - 4  # [0x00 report_id] + [token 2B] + [len 1B]
        if total_body > max_body:
            raise ValueError(
                f"Trama XAP excede reporte HID: ruta+payload={total_body} B > {max_body} B"
            )

        with self._lock:
            token = random.randint(0x0100, 0xFFFE)
            pkt = bytearray(self.report_len)
            pkt[0] = 0x00  # Windows HID Report ID obligatorio
            struct.pack_into(">H", pkt, 1, token)
            pkt[3] = total_body
            offset = 4
            for r in routes:
                pkt[offset] = r & 0xFF
                offset += 1
            if data:
                pkt[offset : offset + len(data)] = data

            out_buf = (ctypes.c_ubyte * self.report_len).from_buffer(pkt)
            self._io_overlapped(True, out_buf, timeout_ms)

            deadline = time.monotonic() + (timeout_ms / 1000.0)
            in_buf = (ctypes.c_ubyte * self.report_len)()
            while True:
                rem_ms = max(1, int((deadline - time.monotonic()) * 1000))
                raw = self._io_overlapped(False, in_buf, rem_ms)
                if len(raw) < 5:
                    continue
                resp_token = struct.unpack_from(">H", raw, 1)[0]
                if resp_token == 0xFFFF:
                    continue  # Eventos asincronos broadcast XAP
                if resp_token != token:
                    continue
                status = raw[3]
                plen = raw[4]
                return status, raw[5 : 5 + plen]

    def query(
        self, subsystem: int, route: int, data: bytes = b"", timeout_ms: int = 1000
    ) -> tuple[int, bytes]:
        """Atajo compatible para rutas estandar de 2 bytes `(subsystem, route)`."""
        return self.query_route((subsystem, route), data=data, timeout_ms=timeout_ms)


def read_config_blob(chan: XapTransport) -> dict:
    """Descarga y descomprime el JSON ConfigBlob desde QMK XAP (`0x01, 0x05/0x06`)."""
    st, raw_len = chan.query(XapSubsystem.QMK, 0x05)
    if st != XapStatus.SUCCESS or len(raw_len) < 2:
        raise XapCommandError((XapSubsystem.QMK, 0x05), st, raw_len)
    total_len = (
        struct.unpack_from("<I", raw_len, 0)[0]
        if len(raw_len) >= 4
        else struct.unpack_from("<H", raw_len, 0)[0]
    )
    buf = bytearray()
    while len(buf) < total_len:
        offset = len(buf)
        st_chunk, chunk = chan.query(XapSubsystem.QMK, 0x06, struct.pack("<H", offset))
        if st_chunk != XapStatus.SUCCESS or not chunk:
            raise XapCommandError((XapSubsystem.QMK, 0x06), st_chunk, chunk)
        take = min(len(chunk), total_len - len(buf))
        buf.extend(chunk[:take])
    try:
        raw_json = gzip.decompress(bytes(buf))
    except OSError:
        raw_json = zlib.decompress(bytes(buf), 16 + zlib.MAX_WBITS)
    return json.loads(raw_json.decode("utf-8"))


class CtrlV2XapClient:
    """Cliente XAP de alto nivel para Drop CTRL v2 con operaciones seguras en RAM."""

    def __init__(
        self,
        transport: XapTransport | None = None,
        *,
        vid: int = DROP_VID,
        pid: int = DROP_PID_RUNTIME,
        usage_page: int = XAP_USAGE_PAGE,
        usage: int = XAP_USAGE,
    ) -> None:
        self._vid = vid
        self._pid = pid
        self._usage_page = usage_page
        self._usage = usage
        self._transport: XapTransport | None = transport
        self._owns_transport = transport is None
        self._lock = threading.RLock()

    def connect(self) -> CtrlV2XapClient:
        with self._lock:
            if self._transport is not None:
                return self
            iface = find_drop_xap_interface(
                vid=self._vid,
                pid=self._pid,
                usage_page=self._usage_page,
                usage=self._usage,
            )
            if not iface:
                raise XapDeviceNotFoundError(
                    f"Drop CTRL v2 (VID=0x{self._vid:04X} PID=0x{self._pid:04X} "
                    f"Usage=0x{self._usage_page:04X}/0x{self._usage:04X}) no conectado."
                )
            self._transport = WinXapChannel(iface["path"], iface["in_len"])
            self._owns_transport = True
            return self

    def reconnect(self) -> CtrlV2XapClient:
        with self._lock:
            self.close()
            return self.connect()

    def close(self) -> None:
        with self._lock:
            if self._transport is not None and self._owns_transport:
                self._transport.close()
            self._transport = None

    def __enter__(self) -> CtrlV2XapClient:
        return self.connect()

    def __exit__(self, *_args) -> None:
        self.close()

    def _require_transport(self) -> XapTransport:
        if self._transport is None:
            self.connect()
        assert self._transport is not None
        return self._transport

    def _checked_route(
        self,
        routes: Sequence[int],
        data: bytes = b"",
        *,
        min_len: int = 0,
        timeout_ms: int = 1000,
    ) -> bytes:
        with self._lock:
            chan = self._require_transport()
            status, payload = chan.query_route(routes, data=data, timeout_ms=timeout_ms)
            if status != XapStatus.SUCCESS:
                raise XapCommandError(tuple(routes), status, payload)
            if len(payload) < min_len:
                raise XapHidError(
                    f"Respuesta corta en {routes}: {len(payload)} B < {min_len} B"
                )
            return payload

    # --- Consultas base XAP / QMK / Keymap ---

    def get_xap_version(self) -> str:
        raw = self._checked_route((XapSubsystem.XAP, 0x00), min_len=4)
        return format_qmk_version(raw[:4])

    def get_secure_status(self) -> int:
        raw = self._checked_route((XapSubsystem.XAP, 0x03), min_len=1)
        return raw[0]

    def get_qmk_version(self) -> str:
        raw = self._checked_route((XapSubsystem.QMK, 0x00), min_len=4)
        return format_qmk_version(raw[:4])

    def get_config_blob(self) -> dict:
        with self._lock:
            return read_config_blob(self._require_transport())

    def get_keyboard_capabilities(self) -> int:
        raw = self._checked_route((XapSubsystem.KEYBOARD, KeyboardRoute.CAPABILITIES), min_len=4)
        return struct.unpack_from("<I", raw, 0)[0]

    def supports_rgb_overlay(self) -> bool:
        return bool(self.get_keyboard_capabilities() & (1 << 5))

    def get_layer_count(self) -> int:
        raw = self._checked_route((XapSubsystem.KEYMAP, 0x02), min_len=1)
        return raw[0]

    def get_keycode(self, layer: int, row: int, col: int) -> int:
        validate_layer(layer)
        raw = self._checked_route(
            (XapSubsystem.KEYMAP, 0x03), bytes((layer, row, col)), min_len=2
        )
        return struct.unpack_from("<H", raw, 0)[0]

    def get_layer_keymap_entries(self, layer: int) -> list[dict[str, Any]]:
        """Lee los keycodes asignados a las 87 teclas fisicas de una capa QMK."""
        validate_layer(layer)
        entries: list[dict[str, Any]] = []
        for led, label, *_geom, (row, col) in TKL_KEY_GEOMETRY:
            kc = self.get_keycode(layer, row, col)
            entries.append(
                {
                    "led": led,
                    "label": label,
                    "matrix": [row, col],
                    "keycode": kc,
                    "keycode_hex": f"0x{kc:04x}",
                    "keycode_name": format_qmk_keycode(kc),
                    "is_mapped": kc not in (0x0000, 0x0001),
                }
            )
        return entries

    # --- RGB Matrix global (RAM por defecto, persist=True para EEPROM) ---

    def get_rgb_matrix_config(self) -> RgbMatrixConfig:
        raw = self._checked_route(
            (XapSubsystem.LIGHTING, 0x04, RgbMatrixRoute.GET_CONFIG), min_len=7
        )
        return RgbMatrixConfig.from_bytes(raw)

    def set_rgb_matrix_config(
        self, cfg: RgbMatrixConfig, *, persist: bool = False
    ) -> None:
        self._checked_route(
            (XapSubsystem.LIGHTING, 0x04, RgbMatrixRoute.SET_CONFIG), cfg.to_bytes()
        )
        if persist:
            self._checked_route((XapSubsystem.LIGHTING, 0x04, RgbMatrixRoute.SAVE))

    # --- RGB Layer por capa ---

    def get_rgb_layer(self, layer: int) -> RgbLayerConfig:
        validate_layer(layer)
        raw = self._checked_route(
            (XapSubsystem.KEYBOARD, KeyboardRoute.GET_RGB_LAYER), bytes((layer,)), min_len=5
        )
        return RgbLayerConfig.from_bytes(layer, raw)

    def set_rgb_layer(self, cfg: RgbLayerConfig, *, persist: bool = False) -> None:
        self._checked_route(
            (XapSubsystem.KEYBOARD, KeyboardRoute.SET_RGB_LAYER), cfg.to_bytes()
        )
        if persist:
            self._checked_route((XapSubsystem.KEYBOARD, KeyboardRoute.SAVE_RGB_LAYERS))

    # --- RGBOverlay (0x02 rutas 5..12 en RAM, ruta 15 en EEPROM) ---

    def get_rgb_overlay_enabled(self) -> bool:
        raw = self._checked_route(
            (XapSubsystem.KEYBOARD, KeyboardRoute.GET_RGB_OVERLAY_ENABLED), min_len=1
        )
        return bool(raw[0])

    def set_rgb_overlay_enabled(self, enabled: bool) -> None:
        self._checked_route(
            (XapSubsystem.KEYBOARD, KeyboardRoute.SET_RGB_OVERLAY_ENABLED),
            bytes((1 if enabled else 0,)),
        )

    def get_rgb_overlay_layer_enable(self, layer: int) -> bool:
        validate_layer(layer)
        raw = self._checked_route(
            (XapSubsystem.KEYBOARD, KeyboardRoute.GET_RGB_OVERLAY_LAYER_ENABLE),
            bytes((layer,)),
            min_len=1,
        )
        return bool(raw[0])

    def set_rgb_overlay_layer_enable(self, layer: int, enabled: bool) -> None:
        validate_layer(layer)
        self._checked_route(
            (XapSubsystem.KEYBOARD, KeyboardRoute.SET_RGB_OVERLAY_LAYER_ENABLE),
            bytes((layer, 1 if enabled else 0)),
        )

    def get_rgb_overlay_led(self, layer: int, led_index: int) -> RgbaPixel:
        validate_layer(layer)
        validate_led_index(led_index)
        raw = self._checked_route(
            (XapSubsystem.KEYBOARD, KeyboardRoute.GET_RGB_OVERLAY_LED),
            bytes((layer, led_index)),
            min_len=4,
        )
        return RgbaPixel.from_bytes(raw[:4])

    def set_rgb_overlay_led(self, layer: int, led_index: int, pixel: RgbaPixel) -> None:
        validate_layer(layer)
        validate_led_index(led_index)
        self._checked_route(
            (XapSubsystem.KEYBOARD, KeyboardRoute.SET_RGB_OVERLAY_LED),
            bytes((layer, led_index)) + pixel.to_bytes(),
        )

    def get_multiple_rgb_overlay_leds(
        self, layer: int, led_indices: Sequence[int]
    ) -> dict[int, RgbaPixel]:
        """Lee lotes arbitrarios de LEDs en paquetes XAP de hasta 11 slots."""
        validate_layer(layer)
        result: dict[int, RgbaPixel] = {}
        for start in range(0, len(led_indices), OVERLAY_MAX_LEDS_PER_PACKET):
            batch = [validate_led_index(i) for i in led_indices[start : start + OVERLAY_MAX_LEDS_PER_PACKET]]
            req = pack_get_multiple_overlay_leds(layer, batch)
            raw = self._checked_route(
                (XapSubsystem.KEYBOARD, KeyboardRoute.GET_MULTIPLE_RGB_OVERLAY_LEDS),
                req,
                min_len=len(batch) * 4,
            )
            for slot, led_idx in enumerate(batch):
                off = slot * 4
                result[led_idx] = RgbaPixel.from_bytes(raw[off : off + 4])
        return result

    def get_all_rgb_overlay_leds(self, layer: int) -> list[RgbaPixel]:
        mapping = self.get_multiple_rgb_overlay_leds(layer, range(LED_COUNT))
        return [mapping[i] for i in range(LED_COUNT)]

    def set_multiple_rgb_overlay_leds(
        self,
        layer: int,
        updates: Sequence[tuple[int, RgbaPixel]] | dict[int, RgbaPixel],
    ) -> int:
        """Aplica actualizaciones en RAM mediante lotes de 57 B. Devuelve total de tramas."""
        items = list(updates.items()) if isinstance(updates, dict) else list(updates)
        packets = pack_set_multiple_overlay_leds(layer, items)
        for pkt in packets:
            self._checked_route(
                (XapSubsystem.KEYBOARD, KeyboardRoute.SET_MULTIPLE_RGB_OVERLAY_LEDS),
                pkt,
            )
        return len(packets)

    def set_overlay_frame(
        self,
        layer: int,
        frame: Sequence[RgbaPixel] | dict[int, RgbaPixel],
        *,
        clear_others: bool = False,
        auto_enable: bool = True,
        previous: Sequence[RgbaPixel] | None = None,
    ) -> int:
        """Aplica un mapa RGBA en RAM usando diff opcional cuando `previous` es conocido."""
        validate_layer(layer)
        if isinstance(frame, dict):
            if clear_others:
                target = [frame.get(i, RgbaPixel.transparent()) for i in range(LED_COUNT)]
            else:
                updates = list(frame.items())
                if previous is not None:
                    updates = [(idx, px) for idx, px in updates if previous[idx] != px]
                sent = self.set_multiple_rgb_overlay_leds(layer, updates)
                if auto_enable:
                    self.set_rgb_overlay_layer_enable(layer, True)
                    self.set_rgb_overlay_enabled(True)
                return sent
        else:
            if len(frame) != LED_COUNT:
                raise ValueError(f"Un frame completo debe tener {LED_COUNT} pixeles, no {len(frame)}")
            target = list(frame)

        updates = [
            (idx, px)
            for idx, px in enumerate(target)
            if previous is None or previous[idx] != px
        ]
        sent = self.set_multiple_rgb_overlay_leds(layer, updates)
        if auto_enable:
            self.set_rgb_overlay_layer_enable(layer, True)
            self.set_rgb_overlay_enabled(True)
        return sent

    def clear_rgb_overlay_layer(self, layer: int) -> int:
        """Pone todos los 119 LEDs de la capa en `(0, 0, 0, 0)` (transparente) en RAM."""
        return self.set_multiple_rgb_overlay_leds(
            layer, [(i, RgbaPixel.transparent()) for i in range(LED_COUNT)]
        )

    def save_rgb_overlay(self) -> None:
        """Persiste todo el overlay (3817 B) en EEPROM. Usar solo bajo guardado manual."""
        self._checked_route((XapSubsystem.KEYBOARD, KeyboardRoute.SAVE_RGB_OVERLAY), timeout_ms=2500)

    def snapshot_overlay(self, layers: Iterable[int] = (0,)) -> OverlaySnapshot:
        """Captura en memoria el estado completo actual del RGBOverlay para poder restaurarlo."""
        layer_list = [validate_layer(l) for l in layers]
        overlay_enabled = self.get_rgb_overlay_enabled()
        layer_enables = {l: self.get_rgb_overlay_layer_enable(l) for l in layer_list}
        pixels = {l: self.get_all_rgb_overlay_leds(l) for l in layer_list}
        return OverlaySnapshot(
            overlay_enabled=overlay_enabled,
            layer_enables=layer_enables,
            pixels_by_layer=pixels,
        )

    def restore_overlay(self, snapshot: OverlaySnapshot) -> None:
        """Restaura en RAM una instantanea previa sin tocar EEPROM."""
        for layer, pixels in snapshot.pixels_by_layer.items():
            self.set_multiple_rgb_overlay_leds(layer, list(enumerate(pixels)))
        for layer, en in snapshot.layer_enables.items():
            self.set_rgb_overlay_layer_enable(layer, en)
        self.set_rgb_overlay_enabled(snapshot.overlay_enabled)


def collect_telemetry() -> dict:
    """Recopila telemetria completa read-only del teclado Drop CTRL v2."""
    interfaces = enumerate_drop_hid_interfaces()
    boot_ifaces = [d for d in interfaces if d["pid"] == DROP_PID_BOOTLOADER]
    xap_iface = next(
        (
            d
            for d in interfaces
            if d["pid"] == DROP_PID_RUNTIME
            and d["usage_page"] == XAP_USAGE_PAGE
            and d["usage"] == XAP_USAGE
        ),
        None,
    )
    if not xap_iface:
        return {
            "connected": False,
            "bootloader_present": bool(boot_ifaces),
            "interfaces": interfaces,
        }

    with WinXapChannel(xap_iface["path"], xap_iface["in_len"]) as chan:
        _, xap_ver = chan.query(XapSubsystem.XAP, 0x00)
        _, xap_caps = chan.query(XapSubsystem.XAP, 0x01)
        _, xap_subs = chan.query(XapSubsystem.XAP, 0x02)
        _, xap_sec = chan.query(XapSubsystem.XAP, 0x03)

        _, qmk_ver = chan.query(XapSubsystem.QMK, 0x00)
        _, qmk_caps = chan.query(XapSubsystem.QMK, 0x01)
        _, board_id = chan.query(XapSubsystem.QMK, 0x02)
        _, mfg = chan.query(XapSubsystem.QMK, 0x03)
        _, prod = chan.query(XapSubsystem.QMK, 0x04)
        blob = read_config_blob(chan)

        _, kb_caps_raw = chan.query(XapSubsystem.KEYBOARD, KeyboardRoute.CAPABILITIES)
        kb_caps = struct.unpack_from("<I", kb_caps_raw, 0)[0]

        _, layer_cnt_raw = chan.query(XapSubsystem.KEYMAP, 0x02)
        layer_count = layer_cnt_raw[0]

        layers = []
        for lyr in range(layer_count):
            st, lr = chan.query(XapSubsystem.KEYBOARD, KeyboardRoute.GET_RGB_LAYER, bytes([lyr]))
            if st == XapStatus.SUCCESS and len(lr) >= 5:
                cfg_layer = RgbLayerConfig.from_bytes(lyr, lr)
                layers.append(
                    {
                        "layer": cfg_layer.layer,
                        "enable": cfg_layer.enable,
                        "mode": cfg_layer.mode,
                        "hue": cfg_layer.hue,
                        "sat": cfg_layer.sat,
                        "val": cfg_layer.val,
                    }
                )

        rgb_overlay_supported = bool(kb_caps & (1 << 5))
        overlay_enabled = None
        if rgb_overlay_supported:
            st, ov_en = chan.query(XapSubsystem.KEYBOARD, KeyboardRoute.GET_RGB_OVERLAY_ENABLED)
            if st == XapStatus.SUCCESS and ov_en:
                overlay_enabled = bool(ov_en[0])

        _, light_caps_raw = chan.query(XapSubsystem.LIGHTING, 0x01)
        light_caps = struct.unpack_from("<I", light_caps_raw, 0)[0]
        rgbm_cfg = None
        if light_caps & (1 << 4):
            st, cfg_raw = chan.query(
                XapSubsystem.LIGHTING, 0x04, bytes([RgbMatrixRoute.GET_CONFIG])
            )
            if st == XapStatus.SUCCESS and len(cfg_raw) >= 7:
                cfg = RgbMatrixConfig.from_bytes(cfg_raw)
                rgbm_cfg = {
                    "enable": cfg.enable,
                    "mode": cfg.mode,
                    "hue": cfg.hue,
                    "sat": cfg.sat,
                    "val": cfg.val,
                    "speed": cfg.speed,
                    "flags": cfg.flags,
                }

    return {
        "connected": True,
        "bootloader_present": bool(boot_ifaces),
        "interface": {
            "vid": f"0x{xap_iface['vid']:04X}",
            "pid": f"0x{xap_iface['pid']:04X}",
            "version": f"0x{xap_iface['version']:04X}",
            "usage_page": f"0x{xap_iface['usage_page']:04X}",
            "usage": f"0x{xap_iface['usage']:04X}",
        },
        "xap": {
            "version": format_qmk_version(xap_ver) if len(xap_ver) == 4 else list(xap_ver),
            "capabilities": f"0x{struct.unpack_from('<I', xap_caps, 0)[0]:x}",
            "subsystems": f"0x{struct.unpack_from('<I', xap_subs, 0)[0]:x}",
            "secure_status": xap_sec[0],
        },
        "qmk": {
            "version": format_qmk_version(qmk_ver),
            "raw_version": list(qmk_ver),
            "capabilities": f"0x{struct.unpack_from('<I', qmk_caps, 0)[0]:x}",
            "manufacturer": mfg.decode("utf-8", "replace").rstrip("\x00"),
            "product": prod.decode("utf-8", "replace").rstrip("\x00"),
            "qmk_identifier": (
                f"0x{struct.unpack_from('<HHHI', board_id, 0)[3]:08x}"
                if len(board_id) >= 10
                else board_id.hex()
            ),
        },
        "keyboard": {
            "capabilities": f"0x{kb_caps:x}",
            "rgb_overlay_supported": rgb_overlay_supported,
            "rgb_overlay_enabled": overlay_enabled,
            "layer_count": layer_count,
            "rgb_layers": layers,
        },
        "lighting": {
            "capabilities": f"0x{light_caps:x}",
            "rgb_matrix": rgbm_cfg,
        },
        "config_blob": {
            "processor": blob.get("processor"),
            "bootloader": blob.get("bootloader"),
            "matrix_size": blob.get("matrix_size"),
            "rgb_max_brightness": blob.get("rgb_matrix", {}).get("max_brightness"),
            "led_count": len(blob.get("rgb_matrix", {}).get("layout", [])),
            "keycodes": [k.get("key") for k in blob.get("keycodes", [])],
        },
    }


# Geometria fisica canonica verificada contra ConfigBlob de Drop CTRL v2:
# (led_index, etiqueta_qmk, x_u, y_u, ancho_u, qx, qy, flags, matrix)
TKL_KEY_GEOMETRY: tuple[tuple[int, str, float, float, float, int, int, int, tuple[int, int]], ...] = (
    (0, "ESC", 0.0, 0.0, 1.0, 7, 5, 1, (0, 0)),
    (1, "F1", 2.0, 0.0, 1.0, 31, 5, 4, (0, 1)),
    (2, "F2", 3.0, 0.0, 1.0, 43, 5, 4, (0, 2)),
    (3, "F3", 4.0, 0.0, 1.0, 55, 5, 4, (0, 3)),
    (4, "F4", 5.0, 0.0, 1.0, 67, 5, 4, (0, 4)),
    (5, "F5", 6.5, 0.0, 1.0, 85, 5, 1, (0, 5)),
    (6, "F6", 7.5, 0.0, 1.0, 97, 5, 1, (0, 6)),
    (7, "F7", 8.5, 0.0, 1.0, 109, 5, 1, (0, 7)),
    (8, "F8", 9.5, 0.0, 1.0, 121, 5, 1, (6, 0)),
    (9, "F9", 11.0, 0.0, 1.0, 139, 5, 4, (6, 1)),
    (10, "F10", 12.0, 0.0, 1.0, 151, 5, 4, (6, 2)),
    (11, "F11", 13.0, 0.0, 1.0, 163, 5, 4, (6, 3)),
    (12, "F12", 14.0, 0.0, 1.0, 175, 5, 4, (6, 4)),
    (13, "PRTSC", 15.5, 0.0, 1.0, 193, 5, 1, (6, 5)),
    (14, "SCRLK", 16.5, 0.0, 1.0, 205, 5, 9, (6, 6)),
    (15, "PAUSE", 17.5, 0.0, 1.0, 217, 5, 1, (6, 7)),
    (16, "GRV", 0.0, 1.5, 1.0, 7, 20, 4, (1, 0)),
    (17, "1", 1.0, 1.5, 1.0, 19, 20, 4, (1, 1)),
    (18, "2", 2.0, 1.5, 1.0, 31, 20, 4, (1, 2)),
    (19, "3", 3.0, 1.5, 1.0, 43, 20, 4, (1, 3)),
    (20, "4", 4.0, 1.5, 1.0, 55, 20, 4, (1, 4)),
    (21, "5", 5.0, 1.5, 1.0, 67, 20, 4, (1, 5)),
    (22, "6", 6.0, 1.5, 1.0, 79, 20, 4, (1, 6)),
    (23, "7", 7.0, 1.5, 1.0, 91, 20, 4, (1, 7)),
    (24, "8", 8.0, 1.5, 1.0, 103, 20, 4, (7, 0)),
    (25, "9", 9.0, 1.5, 1.0, 115, 20, 4, (7, 1)),
    (26, "0", 10.0, 1.5, 1.0, 127, 20, 4, (7, 2)),
    (27, "MINS", 11.0, 1.5, 1.0, 139, 20, 4, (7, 3)),
    (28, "EQL", 12.0, 1.5, 1.0, 151, 20, 4, (7, 4)),
    (29, "BSPC", 13.0, 1.5, 2.0, 169, 20, 1, (7, 5)),
    (30, "INS", 15.5, 1.5, 1.0, 193, 20, 1, (7, 6)),
    (31, "HOME", 16.5, 1.5, 1.0, 205, 20, 1, (7, 7)),
    (32, "PGUP", 17.5, 1.5, 1.0, 217, 20, 1, (9, 7)),
    (33, "TAB", 0.0, 2.5, 1.5, 10, 30, 1, (2, 0)),
    (34, "Q", 1.5, 2.5, 1.0, 25, 30, 4, (2, 1)),
    (35, "W", 2.5, 2.5, 1.0, 37, 30, 4, (2, 2)),
    (36, "E", 3.5, 2.5, 1.0, 49, 30, 4, (2, 3)),
    (37, "R", 4.5, 2.5, 1.0, 61, 30, 4, (2, 4)),
    (38, "T", 5.5, 2.5, 1.0, 73, 30, 4, (2, 5)),
    (39, "Y", 6.5, 2.5, 1.0, 85, 30, 4, (2, 6)),
    (40, "U", 7.5, 2.5, 1.0, 97, 30, 4, (2, 7)),
    (41, "I", 8.5, 2.5, 1.0, 109, 30, 4, (8, 0)),
    (42, "O", 9.5, 2.5, 1.0, 121, 30, 4, (8, 1)),
    (43, "P", 10.5, 2.5, 1.0, 133, 30, 4, (8, 2)),
    (44, "LBRC", 11.5, 2.5, 1.0, 145, 30, 4, (8, 3)),
    (45, "RBRC", 12.5, 2.5, 1.0, 157, 30, 4, (8, 4)),
    (46, "BSLS", 13.5, 2.5, 1.5, 172, 30, 4, (8, 5)),
    (47, "DEL", 15.5, 2.5, 1.0, 193, 30, 1, (8, 6)),
    (48, "END", 16.5, 2.5, 1.0, 205, 30, 1, (8, 7)),
    (49, "PGDN", 17.5, 2.5, 1.0, 217, 30, 1, (9, 6)),
    (50, "CAPS", 0.0, 3.5, 1.75, 11, 39, 9, (3, 0)),
    (51, "A", 1.75, 3.5, 1.0, 28, 39, 4, (3, 1)),
    (52, "S", 2.75, 3.5, 1.0, 40, 39, 4, (3, 2)),
    (53, "D", 3.75, 3.5, 1.0, 52, 39, 4, (3, 3)),
    (54, "F", 4.75, 3.5, 1.0, 64, 39, 4, (3, 4)),
    (55, "G", 5.75, 3.5, 1.0, 76, 39, 4, (3, 5)),
    (56, "H", 6.75, 3.5, 1.0, 88, 39, 4, (3, 6)),
    (57, "J", 7.75, 3.5, 1.0, 100, 39, 4, (3, 7)),
    (58, "K", 8.75, 3.5, 1.0, 112, 39, 4, (9, 0)),
    (59, "L", 9.75, 3.5, 1.0, 124, 39, 4, (9, 1)),
    (60, "SCLN", 10.75, 3.5, 1.0, 136, 39, 4, (9, 2)),
    (61, "QUOT", 11.75, 3.5, 1.0, 148, 39, 4, (9, 3)),
    (62, "ENT", 12.75, 3.5, 2.25, 168, 39, 1, (9, 4)),
    (63, "LSFT", 0.0, 4.5, 2.25, 14, 49, 1, (4, 0)),
    (64, "Z", 2.25, 4.5, 1.0, 34, 49, 4, (4, 1)),
    (65, "X", 3.25, 4.5, 1.0, 46, 49, 4, (4, 2)),
    (66, "C", 4.25, 4.5, 1.0, 58, 49, 4, (4, 3)),
    (67, "V", 5.25, 4.5, 1.0, 70, 49, 4, (4, 4)),
    (68, "B", 6.25, 4.5, 1.0, 82, 49, 4, (4, 5)),
    (69, "N", 7.25, 4.5, 1.0, 94, 49, 4, (4, 6)),
    (70, "M", 8.25, 4.5, 1.0, 106, 49, 4, (4, 7)),
    (71, "COMM", 9.25, 4.5, 1.0, 118, 49, 4, (10, 0)),
    (72, "DOT", 10.25, 4.5, 1.0, 130, 49, 4, (10, 1)),
    (73, "SLSH", 11.25, 4.5, 1.0, 142, 49, 4, (10, 2)),
    (74, "RSFT", 12.25, 4.5, 2.75, 165, 49, 1, (10, 3)),
    (75, "UP", 16.5, 4.5, 1.0, 205, 49, 1, (9, 5)),
    (76, "LCTL", 0.0, 5.5, 1.25, 8, 59, 1, (5, 0)),
    (77, "LGUI", 1.25, 5.5, 1.25, 23, 59, 1, (5, 1)),
    (78, "LALT", 2.5, 5.5, 1.25, 38, 59, 1, (5, 2)),
    (79, "SPC", 3.75, 5.5, 6.25, 83, 59, 4, (5, 3)),
    (80, "RALT", 10.0, 5.5, 1.25, 129, 59, 1, (5, 4)),
    (81, "FN", 11.25, 5.5, 1.25, 144, 59, 1, (5, 5)),
    (82, "APP", 12.5, 5.5, 1.25, 159, 59, 1, (5, 6)),
    (83, "RCTL", 13.75, 5.5, 1.25, 174, 59, 1, (5, 7)),
    (84, "LEFT", 15.5, 5.5, 1.0, 193, 59, 1, (10, 4)),
    (85, "DOWN", 16.5, 5.5, 1.0, 205, 59, 1, (10, 5)),
    (86, "RGHT", 17.5, 5.5, 1.0, 217, 59, 1, (10, 6)),
)

# (led_index, qx, qy, flags, region)
UNDERGLOW_GEOMETRY: tuple[tuple[int, int, int, int, str], ...] = (
    (87, 224, 64, 2, "underglow_front"),
    (88, 204, 64, 2, "underglow_front"),
    (89, 186, 64, 2, "underglow_front"),
    (90, 167, 64, 2, "underglow_front"),
    (91, 149, 64, 2, "underglow_front"),
    (92, 130, 64, 2, "underglow_front"),
    (93, 112, 64, 2, "underglow_front"),
    (94, 94, 64, 2, "underglow_front"),
    (95, 75, 64, 2, "underglow_front"),
    (96, 57, 64, 2, "underglow_front"),
    (97, 38, 64, 2, "underglow_front"),
    (98, 20, 64, 2, "underglow_front"),
    (99, 0, 64, 2, "underglow_front"),
    (100, 0, 47, 2, "underglow_left"),
    (101, 0, 32, 2, "underglow_left"),
    (102, 0, 17, 2, "underglow_left"),
    (103, 0, 0, 2, "underglow_back"),
    (104, 20, 0, 2, "underglow_back"),
    (105, 38, 0, 2, "underglow_back"),
    (106, 57, 0, 2, "underglow_back"),
    (107, 75, 0, 2, "underglow_back"),
    (108, 94, 0, 2, "underglow_back"),
    (109, 112, 0, 2, "underglow_back"),
    (110, 130, 0, 2, "underglow_back"),
    (111, 149, 0, 2, "underglow_back"),
    (112, 167, 0, 2, "underglow_back"),
    (113, 186, 0, 2, "underglow_back"),
    (114, 204, 0, 2, "underglow_back"),
    (115, 224, 0, 2, "underglow_back"),
    (116, 224, 17, 2, "underglow_right"),
    (117, 224, 32, 2, "underglow_right"),
    (118, 224, 47, 2, "underglow_right"),
)


def get_physical_layout() -> dict:
    """Devuelve geometria normalizada en unidades clave para los 119 LEDs en UI."""
    items: list[dict] = []
    for led, label, kx, ky, kw, qx, qy, flags, matrix in TKL_KEY_GEOMETRY:
        region = "keys"
        if led in LED_REGIONS["f_row"]:
            region = "f_row"
        elif led in LED_REGIONS["wasd"]:
            region = "wasd"
        elif led in LED_REGIONS["arrows"]:
            region = "arrows"
        elif led in LED_REGIONS["indicators"]:
            region = "indicators"
        items.append(
            {
                "led": led,
                "kind": "key",
                "label": label,
                "region": region,
                "x": round(kx + 1.0, 3),
                "y": round(ky + 1.0, 3),
                "w": kw,
                "h": 0.94,
                "qx": qx,
                "qy": qy,
                "flags": flags,
                "matrix": list(matrix),
            }
        )

    for led, qx, qy, flags, region in UNDERGLOW_GEOMETRY:
        if region == "underglow_front":
            ux, uy, uw, uh = 1.0 + (qx / 224.0) * 17.55, 7.82, 0.95, 0.42
        elif region == "underglow_back":
            ux, uy, uw, uh = 1.0 + (qx / 224.0) * 17.55, 0.25, 0.95, 0.42
        elif region == "underglow_left":
            ux, uy, uw, uh = 0.25, 1.15 + (qy / 64.0) * 4.9, 0.44, 1.05
        else:
            ux, uy, uw, uh = 19.80, 1.15 + (qy / 64.0) * 4.9, 0.44, 1.05

        items.append(
            {
                "led": led,
                "kind": "underglow",
                "label": f"UG{led - UNDERGLOW_LED_START:02d}",
                "region": region,
                "x": round(ux, 3),
                "y": round(uy, 3),
                "w": round(uw, 3),
                "h": round(uh, 3),
                "qx": qx,
                "qy": qy,
                "flags": flags,
                "matrix": None,
            }
        )

    return {
        "led_count": LED_COUNT,
        "key_count": KEY_LED_COUNT,
        "underglow_count": UNDERGLOW_LED_COUNT,
        "canvas_units": {"width": 20.5, "height": 8.5},
        "regions": {k: list(v) for k, v in LED_REGIONS.items()},
        "leds": items,
    }

