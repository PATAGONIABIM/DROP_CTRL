"""Monitor nativo de volumen maestro Windows WASAPI (Core Audio via ctypes, 0 deps)."""

from __future__ import annotations

from collections import deque
import ctypes
from ctypes import wintypes
from dataclasses import dataclass, field
import math
import sys
import threading
import time
from typing import Any
import uuid

from src.animations import VolumeSample

_CLSID_MMDEVICE_ENUMERATOR_STR = "{BCDE0395-E52F-467C-8E3D-C4579291692E}"
_IID_IMMDEVICE_ENUMERATOR_STR = "{A95664D2-9614-4F35-A746-DE8DB63617E6}"
_IID_IAUDIO_ENDPOINT_VOLUME_STR = "{5CDF2C82-841E-4546-9722-0CF74078229A}"

_COINIT_MULTITHREADED = 0x0
_CLSCTX_ALL = 0x17
_E_RENDER = 0
_E_CONSOLE = 0

_S_OK = 0x00000000
_S_FALSE = 0x00000001
_RPC_E_CHANGED_MODE = 0x80010106

_SLOT_RELEASE = 2
_SLOT_ACTIVATE = 3
_SLOT_GET_DEFAULT_AUDIO_ENDPOINT = 4
_SLOT_GET_MASTER_VOLUME_LEVEL_SCALAR = 9
_SLOT_GET_MUTE = 15

_VOLUME_DELTA_EPSILON = 1e-5
_INITIAL_CHANGE_MONO = -1e9
_WORKER_JOIN_TIMEOUT_S = 2.0
_REQUEST_POLL_TIMEOUT_S = 0.5


class _GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]


def _guid_from_str(guid_str: str) -> _GUID:
    return _GUID.from_buffer_copy(uuid.UUID(guid_str).bytes_le)


_CLSID_MMDEVICE_ENUMERATOR = _guid_from_str(_CLSID_MMDEVICE_ENUMERATOR_STR)
_IID_IMMDEVICE_ENUMERATOR = _guid_from_str(_IID_IMMDEVICE_ENUMERATOR_STR)
_IID_IAUDIO_ENDPOINT_VOLUME = _guid_from_str(_IID_IAUDIO_ENDPOINT_VOLUME_STR)

if sys.platform == "win32":
    _COM_RELEASE_FN = ctypes.WINFUNCTYPE(wintypes.ULONG, ctypes.c_void_p)
    _GET_DEFAULT_ENDPOINT_FN = ctypes.WINFUNCTYPE(
        ctypes.c_long,
        ctypes.c_void_p,
        ctypes.c_uint,
        ctypes.c_uint,
        ctypes.POINTER(ctypes.c_void_p),
    )
    _ACTIVATE_FN = ctypes.WINFUNCTYPE(
        ctypes.c_long,
        ctypes.c_void_p,
        ctypes.POINTER(_GUID),
        wintypes.DWORD,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    )
    _GET_MASTER_VOLUME_SCALAR_FN = ctypes.WINFUNCTYPE(
        ctypes.c_long,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_float),
    )
    _GET_MUTE_FN = ctypes.WINFUNCTYPE(
        ctypes.c_long,
        ctypes.c_void_p,
        ctypes.POINTER(wintypes.BOOL),
    )
else:
    _COM_RELEASE_FN = None
    _GET_DEFAULT_ENDPOINT_FN = None
    _ACTIVATE_FN = None
    _GET_MASTER_VOLUME_SCALAR_FN = None
    _GET_MUTE_FN = None

_OLE32_LOCK = threading.Lock()
_OLE32_LIB: Any | None = None


def _setup_ole32() -> Any | None:
    if sys.platform != "win32":
        return None
    global _OLE32_LIB
    with _OLE32_LOCK:
        if _OLE32_LIB is not None:
            return _OLE32_LIB
        ole32 = ctypes.WinDLL("ole32", use_last_error=True)
        ole32.CoInitializeEx.argtypes = [ctypes.c_void_p, wintypes.DWORD]
        ole32.CoInitializeEx.restype = ctypes.c_long
        ole32.CoUninitialize.argtypes = []
        ole32.CoUninitialize.restype = None
        ole32.CoCreateInstance.argtypes = [
            ctypes.POINTER(_GUID),
            ctypes.c_void_p,
            wintypes.DWORD,
            ctypes.POINTER(_GUID),
            ctypes.POINTER(ctypes.c_void_p),
        ]
        ole32.CoCreateInstance.restype = ctypes.c_long
        _OLE32_LIB = ole32
        return _OLE32_LIB


def _require_finite_float(raw: Any, name: str) -> float:
    if raw is None or isinstance(raw, bool):
        raise ValueError(f"{name} invalido: {raw!r}")
    val = float(raw)
    if not math.isfinite(val):
        raise ValueError(f"{name} debe ser finito: {raw!r}")
    return val


def _clamp_unit_level(raw: Any, name: str = "level") -> float:
    val = _require_finite_float(raw, name)
    return max(0.0, min(1.0, val))


def _check_hr(hr: int, context: str) -> None:
    signed_hr = ctypes.c_int32(int(hr)).value
    if signed_hr < 0:
        raise OSError(f"{context} fallo: HRESULT=0x{int(hr) & 0xFFFFFFFF:08X}")


def _get_vtable_fn(obj: ctypes.c_void_p, slot: int, proto: Any) -> Any:
    if proto is None:
        raise OSError("WASAPI Core Audio solo esta disponible en Windows")
    if not obj or not obj.value:
        raise OSError("Puntero COM nulo")
    vtable_addr = ctypes.cast(obj, ctypes.POINTER(ctypes.c_void_p))[0]
    if not vtable_addr:
        raise OSError("Vtable COM nula")
    vtable = ctypes.cast(vtable_addr, ctypes.POINTER(ctypes.c_void_p))
    fn_addr = vtable[slot]
    if not fn_addr:
        raise OSError(f"Slot vtable COM nulo: {slot}")
    return proto(fn_addr)


def _com_release(ptr: ctypes.c_void_p | None) -> None:
    if ptr is None or not ptr.value:
        return
    try:
        fn = _get_vtable_fn(ptr, _SLOT_RELEASE, _COM_RELEASE_FN)
        fn(ptr)
    except Exception:
        pass


@dataclass(frozen=True)
class AudioVolumeSnapshot:
    """Instantanea normalizada de volumen maestro Windows y estado de disponibilidad."""

    level: float
    muted: bool
    available: bool
    simulated: bool
    last_change_mono: float
    error: str = ""

    def __post_init__(self) -> None:
        lvl = _clamp_unit_level(self.level, "level")
        ts = _require_finite_float(self.last_change_mono, "last_change_mono")
        err = "" if self.error is None else str(self.error)
        object.__setattr__(self, "level", lvl)
        object.__setattr__(self, "muted", bool(self.muted))
        object.__setattr__(self, "available", bool(self.available))
        object.__setattr__(self, "simulated", bool(self.simulated))
        object.__setattr__(self, "last_change_mono", ts)
        object.__setattr__(self, "error", err)

    def to_sample(self) -> VolumeSample:
        """Convierte la instantanea a `VolumeSample` para `AnimationEngine`."""
        return VolumeSample(
            level=self.level,
            muted=self.muted,
            last_change_mono=self.last_change_mono,
        )

    def to_dict(self) -> dict[str, Any]:
        """Serializa la instantanea para telemetria HTTP/SSE."""
        return {
            "level": self.level,
            "percent": int(round(self.level * 100.0)),
            "muted": self.muted,
            "available": self.available,
            "simulated": self.simulated,
            "last_change_mono": self.last_change_mono,
            "error": self.error,
        }


@dataclass
class _ReadRequest:
    done: threading.Event = field(default_factory=threading.Event)
    result: tuple[float, bool] | None = None
    error: BaseException | None = None


class _ComEndpointState:
    """Punteros COM retenidos exclusivamente dentro del hilo MTA dedicado."""

    def __init__(self) -> None:
        self.enumerator: ctypes.c_void_p | None = None
        self.device: ctypes.c_void_p | None = None
        self.endpoint_volume: ctypes.c_void_p | None = None

    def release_all(self) -> None:
        vol_ptr = self.endpoint_volume
        dev_ptr = self.device
        enum_ptr = self.enumerator
        self.endpoint_volume = None
        self.device = None
        self.enumerator = None
        try:
            _com_release(vol_ptr)
        finally:
            try:
                _com_release(dev_ptr)
            finally:
                _com_release(enum_ptr)

    def acquire(self, ole32: Any) -> None:
        try:
            if self.enumerator is None:
                enum_ptr = ctypes.c_void_p()
                hr = ole32.CoCreateInstance(
                    ctypes.byref(_CLSID_MMDEVICE_ENUMERATOR),
                    None,
                    _CLSCTX_ALL,
                    ctypes.byref(_IID_IMMDEVICE_ENUMERATOR),
                    ctypes.byref(enum_ptr),
                )
                _check_hr(hr, "CoCreateInstance(MMDeviceEnumerator)")
                if not enum_ptr.value:
                    raise OSError("CoCreateInstance devolvio IMMDeviceEnumerator nulo")
                self.enumerator = enum_ptr

            if self.device is None:
                dev_ptr = ctypes.c_void_p()
                get_ep_fn = _get_vtable_fn(
                    self.enumerator,
                    _SLOT_GET_DEFAULT_AUDIO_ENDPOINT,
                    _GET_DEFAULT_ENDPOINT_FN,
                )
                hr = get_ep_fn(self.enumerator, _E_RENDER, _E_CONSOLE, ctypes.byref(dev_ptr))
                _check_hr(hr, "IMMDeviceEnumerator.GetDefaultAudioEndpoint")
                if not dev_ptr.value:
                    raise OSError("GetDefaultAudioEndpoint devolvio IMMDevice nulo")
                self.device = dev_ptr

            if self.endpoint_volume is None:
                vol_ptr = ctypes.c_void_p()
                activate_fn = _get_vtable_fn(
                    self.device,
                    _SLOT_ACTIVATE,
                    _ACTIVATE_FN,
                )
                hr = activate_fn(
                    self.device,
                    ctypes.byref(_IID_IAUDIO_ENDPOINT_VOLUME),
                    _CLSCTX_ALL,
                    None,
                    ctypes.byref(vol_ptr),
                )
                _check_hr(hr, "IMMDevice.Activate(IAudioEndpointVolume)")
                if not vol_ptr.value:
                    raise OSError("Activate devolvio IAudioEndpointVolume nulo")
                self.endpoint_volume = vol_ptr
        except Exception:
            self.release_all()
            raise


def _worker_read_volume(ole32: Any, state: _ComEndpointState) -> tuple[float, bool]:
    try:
        state.acquire(ole32)
        assert state.endpoint_volume is not None

        level_val = ctypes.c_float(0.0)
        get_lvl_fn = _get_vtable_fn(
            state.endpoint_volume,
            _SLOT_GET_MASTER_VOLUME_LEVEL_SCALAR,
            _GET_MASTER_VOLUME_SCALAR_FN,
        )
        hr_lvl = get_lvl_fn(state.endpoint_volume, ctypes.byref(level_val))
        _check_hr(hr_lvl, "IAudioEndpointVolume.GetMasterVolumeLevelScalar")

        mute_val = wintypes.BOOL(0)
        get_mute_fn = _get_vtable_fn(
            state.endpoint_volume,
            _SLOT_GET_MUTE,
            _GET_MUTE_FN,
        )
        hr_mute = get_mute_fn(state.endpoint_volume, ctypes.byref(mute_val))
        _check_hr(hr_mute, "IAudioEndpointVolume.GetMute")

        level = _clamp_unit_level(float(level_val.value), "wasapi_level")
        return level, bool(mute_val.value)
    except Exception:
        state.release_all()
        raise


class WasapiVolumeBackend:
    """Lector Core Audio COM (`IMMDeviceEnumerator` + `IAudioEndpointVolume`) en hilo MTA dedicado."""

    def __init__(self, ole32: Any | None = None) -> None:
        self._ole32 = ole32
        self._lock = threading.Lock()
        self._cond = threading.Condition(self._lock)
        self._closed = False
        self._worker: threading.Thread | None = None
        self._requests: deque[_ReadRequest] = deque()

    def _get_ole32(self) -> Any:
        ole32 = self._ole32
        if ole32 is None:
            ole32 = _setup_ole32()
            self._ole32 = ole32
        if ole32 is None:
            raise OSError("WASAPI Core Audio solo esta disponible en Windows")
        return ole32

    def _fail_pending_requests_locked(self, message: str) -> None:
        while self._requests:
            pending = self._requests.popleft()
            pending.error = OSError(message)
            pending.done.set()

    def _worker_loop(self) -> None:
        ole32: Any | None = None
        owns_coinit = False
        com_ready = False
        com_init_error_msg = "COM no inicializado"
        state = _ComEndpointState()

        try:
            try:
                ole32 = self._get_ole32()
                hr = int(ole32.CoInitializeEx(None, _COINIT_MULTITHREADED))
                hr_u = hr & 0xFFFFFFFF
                signed_hr = ctypes.c_int32(hr).value
                if hr_u in (_S_OK, _S_FALSE):
                    owns_coinit = True
                    com_ready = True
                elif hr_u == _RPC_E_CHANGED_MODE:
                    owns_coinit = False
                    com_ready = True
                elif signed_hr < 0:
                    com_init_error_msg = f"CoInitializeEx fallo: HRESULT=0x{hr_u:08X}"
                else:
                    owns_coinit = True
                    com_ready = True
            except Exception as exc:
                com_init_error_msg = str(exc).strip() or type(exc).__name__

            while True:
                with self._cond:
                    while not self._requests and not self._closed:
                        self._cond.wait()
                    if self._closed:
                        self._fail_pending_requests_locked("Backend WASAPI cerrado")
                        break
                    req = self._requests.popleft()

                if not com_ready:
                    req.error = OSError(com_init_error_msg)
                    req.done.set()
                    continue

                try:
                    assert ole32 is not None
                    req.result = _worker_read_volume(ole32, state)
                except Exception as exc:
                    req.error = exc
                finally:
                    req.done.set()
        finally:
            try:
                state.release_all()
            finally:
                if owns_coinit and ole32 is not None:
                    try:
                        ole32.CoUninitialize()
                    except Exception:
                        pass
                with self._cond:
                    self._fail_pending_requests_locked("Hilo COM WASAPI detenido")

    def read_volume(self) -> tuple[float, bool]:
        """Lee `(level, muted)` del endpoint predeterminado via el hilo MTA dedicado."""
        req = _ReadRequest()
        with self._cond:
            if self._closed:
                raise OSError("Backend WASAPI cerrado")
            worker = self._worker
            if worker is None or not worker.is_alive():
                worker = threading.Thread(
                    target=self._worker_loop,
                    name="ctrl-wasapi-com",
                    daemon=True,
                )
                self._worker = worker
                worker.start()
            self._requests.append(req)
            self._cond.notify_all()

        while not req.done.wait(timeout=_REQUEST_POLL_TIMEOUT_S):
            with self._cond:
                if self._closed and not req.done.is_set():
                    raise OSError("Backend WASAPI cerrado")
                if not worker.is_alive() and not req.done.is_set():
                    raise OSError("Hilo COM WASAPI detenido")

        if req.error is not None:
            raise req.error
        assert req.result is not None
        return req.result

    def close(self) -> None:
        """Detiene el hilo MTA dedicado, libera punteros COM y desinicializa COM."""
        with self._cond:
            if self._closed and self._worker is None:
                return
            self._closed = True
            self._fail_pending_requests_locked("Backend WASAPI cerrado")
            worker = self._worker
            self._cond.notify_all()

        if worker is not None and worker is not threading.current_thread():
            worker.join(timeout=_WORKER_JOIN_TIMEOUT_S)
        with self._cond:
            if self._worker is worker and (worker is None or not worker.is_alive()):
                self._worker = None


class WindowsAudioMonitor:
    """Monitor thread-safe de volumen maestro con deteccion de deltas y simulacion UI."""

    def __init__(self, backend: Any | None = None) -> None:
        self._backend = WasapiVolumeBackend() if backend is None else backend
        self._lock = threading.Lock()
        self._closed = False
        self._has_real_baseline = False
        self._last_real_level = 0.0
        self._last_real_muted = False
        self._last_change_mono = _INITIAL_CHANGE_MONO
        self._sim_level: float | None = None
        self._sim_muted: bool | None = None

    def bump_wakeup(self, now_mono: float | None = None) -> float:
        """Actualiza la marca de actividad OSD aunque el volumen OS no haya cambiado."""
        ts = time.monotonic() if now_mono is None else _require_finite_float(now_mono, "now_mono")
        with self._lock:
            if self._closed:
                return self._last_change_mono
            self._last_change_mono = ts
            return ts

    def set_simulated_state(self, level: float | None, muted: bool | None) -> None:
        """Aplica o limpia un estado simulado en RAM sin tocar el hardware ni el OS."""
        norm_level = None if level is None else _clamp_unit_level(level, "level")
        norm_muted = None if muted is None else bool(muted)
        with self._lock:
            if self._closed:
                return
            self._sim_level = norm_level
            self._sim_muted = norm_muted
            if norm_level is not None or norm_muted is not None:
                self._last_change_mono = time.monotonic()

    def sample(self) -> AudioVolumeSnapshot:
        """Lee el estado actual de volumen (simulado o real) y detecta cambios."""
        with self._lock:
            if self._closed:
                return AudioVolumeSnapshot(
                    level=self._last_real_level,
                    muted=self._last_real_muted,
                    available=False,
                    simulated=False,
                    last_change_mono=self._last_change_mono,
                    error="Monitor de audio cerrado",
                )

            if self._sim_level is not None or self._sim_muted is not None:
                sim_lvl = self._last_real_level if self._sim_level is None else self._sim_level
                sim_muted = self._last_real_muted if self._sim_muted is None else self._sim_muted
                return AudioVolumeSnapshot(
                    level=sim_lvl,
                    muted=sim_muted,
                    available=True,
                    simulated=True,
                    last_change_mono=self._last_change_mono,
                    error="",
                )

            try:
                raw_level, raw_muted = self._backend.read_volume()
                level = _clamp_unit_level(raw_level, "level")
                muted = bool(raw_muted)
            except Exception as exc:
                err_msg = str(exc).strip() or type(exc).__name__
                return AudioVolumeSnapshot(
                    level=self._last_real_level,
                    muted=self._last_real_muted,
                    available=False,
                    simulated=False,
                    last_change_mono=self._last_change_mono,
                    error=err_msg,
                )

            if not self._has_real_baseline:
                self._has_real_baseline = True
                self._last_real_level = level
                self._last_real_muted = muted
            elif (
                abs(level - self._last_real_level) > _VOLUME_DELTA_EPSILON
                or muted != self._last_real_muted
            ):
                self._last_real_level = level
                self._last_real_muted = muted
                self._last_change_mono = time.monotonic()

            return AudioVolumeSnapshot(
                level=level,
                muted=muted,
                available=True,
                simulated=False,
                last_change_mono=self._last_change_mono,
                error="",
            )

    def close(self) -> None:
        """Cierra de forma idempotente el backend subyacente."""
        with self._lock:
            if self._closed:
                return
            self._closed = True
            if self._backend is not None and hasattr(self._backend, "close"):
                self._backend.close()


__all__ = [
    "AudioVolumeSnapshot",
    "WasapiVolumeBackend",
    "WindowsAudioMonitor",
]
