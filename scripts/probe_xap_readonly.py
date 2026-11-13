"""Sonda XAP read-only para Drop CTRL v2 usando exclusivamente Python stdlib + ctypes Win32."""

from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
import gzip
import json
from pathlib import Path
import random
import struct
import sys
import time
import zlib

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.config import (
    DROP_PID_BOOTLOADER,
    DROP_PID_RUNTIME,
    DROP_VID,
    XAP_HID_REPORT_BYTES,
    XAP_USAGE,
    XAP_USAGE_PAGE,
)

# Constantes Win32 SetupAPI / CreateFile
DIGCF_PRESENT = 0x00000002
DIGCF_DEVICEINTERFACE = 0x00000010
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value
GENERIC_READ = 0x80000000
GENERIC_WRITE = 0x40000000
FILE_SHARE_READ = 0x00000001
FILE_SHARE_WRITE = 0x00000002
OPEN_EXISTING = 3
FILE_FLAG_OVERLAPPED = 0x40000000
ERROR_IO_PENDING = 997
WAIT_OBJECT_0 = 0
WAIT_TIMEOUT = 258


class GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]


class SP_DEVICE_INTERFACE_DATA(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("InterfaceClassGuid", GUID),
        ("Flags", wintypes.DWORD),
        ("Reserved", ctypes.c_size_t),
    ]


class HIDD_ATTRIBUTES(ctypes.Structure):
    _fields_ = [
        ("Size", wintypes.ULONG),
        ("VendorID", wintypes.USHORT),
        ("ProductID", wintypes.USHORT),
        ("VersionNumber", wintypes.USHORT),
    ]


class HIDP_CAPS(ctypes.Structure):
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


class OVERLAPPED(ctypes.Structure):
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
    wintypes.LPCWSTR,
    wintypes.DWORD,
    wintypes.DWORD,
    ctypes.c_void_p,
    wintypes.DWORD,
    wintypes.DWORD,
    wintypes.HANDLE,
]
_kernel32.CreateFileW.restype = wintypes.HANDLE
_kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
_kernel32.CloseHandle.restype = wintypes.BOOL
_kernel32.CreateEventW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR]
_kernel32.CreateEventW.restype = wintypes.HANDLE
_kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
_kernel32.WaitForSingleObject.restype = wintypes.DWORD
_kernel32.GetOverlappedResult.argtypes = [
    wintypes.HANDLE,
    ctypes.POINTER(OVERLAPPED),
    ctypes.POINTER(wintypes.DWORD),
    wintypes.BOOL,
]
_kernel32.GetOverlappedResult.restype = wintypes.BOOL
_kernel32.CancelIoEx.argtypes = [wintypes.HANDLE, ctypes.POINTER(OVERLAPPED)]
_kernel32.CancelIoEx.restype = wintypes.BOOL
_kernel32.WriteFile.argtypes = [
    wintypes.HANDLE,
    ctypes.c_void_p,
    wintypes.DWORD,
    ctypes.POINTER(wintypes.DWORD),
    ctypes.POINTER(OVERLAPPED),
]
_kernel32.WriteFile.restype = wintypes.BOOL
_kernel32.ReadFile.argtypes = [
    wintypes.HANDLE,
    ctypes.c_void_p,
    wintypes.DWORD,
    ctypes.POINTER(wintypes.DWORD),
    ctypes.POINTER(OVERLAPPED),
]
_kernel32.ReadFile.restype = wintypes.BOOL

_setupapi.SetupDiGetClassDevsW.argtypes = [
    ctypes.POINTER(GUID),
    wintypes.LPCWSTR,
    wintypes.HWND,
    wintypes.DWORD,
]
_setupapi.SetupDiGetClassDevsW.restype = ctypes.c_void_p
_setupapi.SetupDiEnumDeviceInterfaces.argtypes = [
    ctypes.c_void_p,
    ctypes.c_void_p,
    ctypes.POINTER(GUID),
    wintypes.DWORD,
    ctypes.POINTER(SP_DEVICE_INTERFACE_DATA),
]
_setupapi.SetupDiEnumDeviceInterfaces.restype = wintypes.BOOL
_setupapi.SetupDiGetDeviceInterfaceDetailW.argtypes = [
    ctypes.c_void_p,
    ctypes.POINTER(SP_DEVICE_INTERFACE_DATA),
    ctypes.c_void_p,
    wintypes.DWORD,
    ctypes.POINTER(wintypes.DWORD),
    ctypes.c_void_p,
]
_setupapi.SetupDiGetDeviceInterfaceDetailW.restype = wintypes.BOOL
_setupapi.SetupDiDestroyDeviceInfoList.argtypes = [ctypes.c_void_p]
_setupapi.SetupDiDestroyDeviceInfoList.restype = wintypes.BOOL

_hid.HidD_GetHidGuid.argtypes = [ctypes.POINTER(GUID)]
_hid.HidD_GetAttributes.argtypes = [wintypes.HANDLE, ctypes.POINTER(HIDD_ATTRIBUTES)]
_hid.HidD_GetAttributes.restype = wintypes.BOOL
_hid.HidD_GetPreparsedData.argtypes = [wintypes.HANDLE, ctypes.POINTER(ctypes.c_void_p)]
_hid.HidD_GetPreparsedData.restype = wintypes.BOOL
_hid.HidD_FreePreparsedData.argtypes = [ctypes.c_void_p]
_hid.HidD_FreePreparsedData.restype = wintypes.BOOL
_hid.HidP_GetCaps.argtypes = [ctypes.c_void_p, ctypes.POINTER(HIDP_CAPS)]
_hid.HidP_GetCaps.restype = ctypes.c_long


def enumerate_drop_hid_interfaces(vid: int = DROP_VID) -> list[dict]:
    """Lista todas las interfaces HID de Drop presentes en Windows."""
    hid_guid = GUID()
    _hid.HidD_GetHidGuid(ctypes.byref(hid_guid))
    dev_info = _setupapi.SetupDiGetClassDevsW(
        ctypes.byref(hid_guid), None, None, DIGCF_PRESENT | DIGCF_DEVICEINTERFACE
    )
    if not dev_info or dev_info == INVALID_HANDLE_VALUE:
        raise OSError(ctypes.get_last_error(), "SetupDiGetClassDevsW fallo")

    found: list[dict] = []
    try:
        idx = 0
        iface = SP_DEVICE_INTERFACE_DATA()
        iface.cbSize = ctypes.sizeof(SP_DEVICE_INTERFACE_DATA)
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
                path, 0, FILE_SHARE_READ | FILE_SHARE_WRITE, None, OPEN_EXISTING, 0, None
            )
            if handle == INVALID_HANDLE_VALUE:
                continue
            try:
                attrs = HIDD_ATTRIBUTES()
                attrs.Size = ctypes.sizeof(HIDD_ATTRIBUTES)
                if not _hid.HidD_GetAttributes(handle, ctypes.byref(attrs)):
                    continue
                if attrs.VendorID != vid:
                    continue
                preparsed = ctypes.c_void_p()
                caps = HIDP_CAPS()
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


class WinXapChannel:
    """Canal HID overlapped puro para consultas XAP en Windows."""

    def __init__(self, device_path: str, report_len: int = XAP_HID_REPORT_BYTES) -> None:
        self.device_path = device_path
        self.report_len = report_len
        self.handle = _kernel32.CreateFileW(
            device_path,
            GENERIC_READ | GENERIC_WRITE,
            FILE_SHARE_READ | FILE_SHARE_WRITE,
            None,
            OPEN_EXISTING,
            FILE_FLAG_OVERLAPPED,
            None,
        )
        if self.handle == INVALID_HANDLE_VALUE:
            raise OSError(ctypes.get_last_error(), f"No se pudo abrir {device_path}")

    def close(self) -> None:
        if getattr(self, "handle", INVALID_HANDLE_VALUE) != INVALID_HANDLE_VALUE:
            _kernel32.CloseHandle(self.handle)
            self.handle = INVALID_HANDLE_VALUE

    def __enter__(self) -> WinXapChannel:
        return self

    def __exit__(self, *_args) -> None:
        self.close()

    def _io_overlapped(self, is_write: bool, raw_buf: ctypes.Array, timeout_ms: int) -> bytes:
        event = _kernel32.CreateEventW(None, True, False, None)
        if not event:
            raise OSError(ctypes.get_last_error(), "CreateEventW fallo")
        ov = OVERLAPPED()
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
                if err != ERROR_IO_PENDING:
                    raise OSError(err, "ReadFile/WriteFile fallo")
                wait = _kernel32.WaitForSingleObject(event, timeout_ms)
                if wait == WAIT_TIMEOUT:
                    _kernel32.CancelIoEx(self.handle, ctypes.byref(ov))
                    raise TimeoutError(f"Timeout HID ({timeout_ms} ms)")
                if wait != WAIT_OBJECT_0:
                    raise OSError(ctypes.get_last_error(), f"WaitForSingleObject={wait}")
                if not _kernel32.GetOverlappedResult(
                    self.handle, ctypes.byref(ov), ctypes.byref(transferred), False
                ):
                    raise OSError(ctypes.get_last_error(), "GetOverlappedResult fallo")
            return bytes(raw_buf[: transferred.value])
        finally:
            _kernel32.CloseHandle(event)

    def query(self, subsystem: int, route: int, data: bytes = b"", timeout_ms: int = 1000) -> tuple[int, bytes]:
        """Envia una trama XAP y devuelve (status, payload) verificando token BE."""
        token = random.randint(0x0100, 0xFFFE)
        pkt = bytearray(self.report_len)
        pkt[0] = 0x00  # Windows Report ID
        struct.pack_into(">H", pkt, 1, token)
        pkt[3] = 2 + len(data)
        pkt[4] = subsystem & 0xFF
        pkt[5] = route & 0xFF
        pkt[6 : 6 + len(data)] = data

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
                continue  # Broadcast async event de QMK XAP
            if resp_token != token:
                continue
            status = raw[3]
            plen = raw[4]
            return status, raw[5 : 5 + plen]


def format_qmk_version(raw: bytes) -> str:
    """Replica el formateador de Drop Configurator sobre el uint32 BCD little-endian."""
    hex_str = "".join(f"{b:02x}" for b in reversed(raw))
    return f"{int(hex_str[0:2], 10)}.{int(hex_str[2:4], 10)}.{int(hex_str[4:8], 10)}"


def read_config_blob(chan: WinXapChannel) -> dict:
    """Descarga y descomprime el JSON ConfigBlob desde QMK XAP (0x01, 0x05/0x06)."""
    st, raw_len = chan.query(0x01, 0x05)
    if st != 1 or len(raw_len) < 2:
        raise RuntimeError(f"ConfigBlobLength error status={st}, len={len(raw_len)}")
    total_len = (
        struct.unpack_from("<I", raw_len, 0)[0]
        if len(raw_len) >= 4
        else struct.unpack_from("<H", raw_len, 0)[0]
    )
    buf = bytearray()
    while len(buf) < total_len:
        offset = len(buf)
        st, chunk = chan.query(0x01, 0x06, struct.pack("<H", offset))
        if st != 1 or not chunk:
            raise RuntimeError(f"ConfigBlobChunk({offset}) fallo status={st}")
        take = min(len(chunk), total_len - len(buf))
        buf.extend(chunk[:take])
    try:
        raw_json = gzip.decompress(bytes(buf))
    except OSError:
        raw_json = zlib.decompress(bytes(buf), 16 + zlib.MAX_WBITS)
    return json.loads(raw_json.decode("utf-8"))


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
        _, xap_ver = chan.query(0x00, 0x00)
        _, xap_caps = chan.query(0x00, 0x01)
        _, xap_subs = chan.query(0x00, 0x02)
        _, xap_sec = chan.query(0x00, 0x03)

        _, qmk_ver = chan.query(0x01, 0x00)
        _, qmk_caps = chan.query(0x01, 0x01)
        _, board_id = chan.query(0x01, 0x02)
        _, mfg = chan.query(0x01, 0x03)
        _, prod = chan.query(0x01, 0x04)
        blob = read_config_blob(chan)

        _, kb_caps_raw = chan.query(0x02, 0x01)
        kb_caps = struct.unpack_from("<I", kb_caps_raw, 0)[0]

        _, layer_cnt_raw = chan.query(0x04, 0x02)
        layer_count = layer_cnt_raw[0]

        layers = []
        for lyr in range(layer_count):
            st, lr = chan.query(0x02, 0x02, bytes([lyr]))
            if st == 1 and len(lr) >= 5:
                layers.append(
                    {
                        "layer": lyr,
                        "enable": bool(lr[0]),
                        "mode": lr[1],
                        "hue": lr[2],
                        "sat": lr[3],
                        "val": lr[4],
                    }
                )

        rgb_overlay_supported = bool(kb_caps & (1 << 5))
        overlay_enabled = None
        if rgb_overlay_supported:
            st, ov_en = chan.query(0x02, 0x05)
            if st == 1 and ov_en:
                overlay_enabled = bool(ov_en[0])

        _, light_caps_raw = chan.query(0x06, 0x01)
        light_caps = struct.unpack_from("<I", light_caps_raw, 0)[0]
        rgbm_cfg = None
        if light_caps & (1 << 4):
            st, cfg_raw = chan.query(0x06, 0x04, bytes([3]))
            if st == 1 and len(cfg_raw) >= 7:
                rgbm_cfg = {
                    "enable": bool(cfg_raw[0]),
                    "mode": cfg_raw[1],
                    "hue": cfg_raw[2],
                    "sat": cfg_raw[3],
                    "val": cfg_raw[4],
                    "speed": cfg_raw[5],
                    "flags": cfg_raw[6],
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


def main() -> int:
    parser = argparse.ArgumentParser(description="Sonda read-only XAP para Drop CTRL v2")
    parser.add_argument("--json", action="store_true", help="Imprime salida JSON completa")
    args = parser.parse_args()

    data = collect_telemetry()
    if args.json:
        print(json.dumps(data, indent=2, ensure_ascii=False))
        return 0 if data.get("connected") else 2

    if not data.get("connected"):
        print("[DESCONECTADO] No se encontro Drop CTRL v2 en modo XAP.")
        if data.get("bootloader_present"):
            print("  Se detecto el teclado en modo bootloader TinyUF2 (PID=0x0008).")
        return 2

    sec_map = {0: "Locked (0)", 1: "Unlocking (1)", 2: "Unlocked (2)"}
    print("[CONECTADO] Drop CTRL v2 (Sonda Read-Only Python stdlib Win32 HID)")
    print(f"  USB HID      : VID={data['interface']['vid']} PID={data['interface']['pid']} "
          f"Usage={data['interface']['usage_page']}/{data['interface']['usage']}")
    print(f"  Producto     : {data['qmk']['manufacturer']} - {data['qmk']['product']} (QMK ID {data['qmk']['qmk_identifier']})")
    print(f"  XAP / QMK    : XAP {data['xap']['version']} | QMK {data['qmk']['version']} "
          f"| Secure: {sec_map.get(data['xap']['secure_status'], data['xap']['secure_status'])}")
    print(f"  MCU / Driver : {data['config_blob']['processor']} | {data['config_blob']['bootloader']} "
          f"| LEDs={data['config_blob']['led_count']} | max_brightness={data['config_blob']['rgb_max_brightness']}")
    print(f"  KeyboardCaps : {data['keyboard']['capabilities']} | "
          f"RGBOverlay={'SOPORTADO' if data['keyboard']['rgb_overlay_supported'] else 'NO DISPONIBLE (requiere 1.1.0)'}")
    if data["keyboard"]["rgb_overlay_supported"]:
        print(f"  OverlayState : {'ACTIVO' if data['keyboard']['rgb_overlay_enabled'] else 'INACTIVO'}")
    print(f"  RGB Matrix   : {data['lighting']['rgb_matrix']}")
    active_layers = [l for l in data["keyboard"]["rgb_layers"] if l["enable"]]
    print(f"  RGB Layers   : {len(active_layers)} activas -> {active_layers}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
