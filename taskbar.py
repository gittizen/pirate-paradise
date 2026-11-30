"""Průběh na ikoně v hlavním panelu Windows (ITaskbarList3)."""

import ctypes
import uuid
from ctypes import wintypes

TBPF_NOPROGRESS = 0
TBPF_INDETERMINATE = 1
TBPF_NORMAL = 2
TBPF_ERROR = 4
TBPF_PAUSED = 8

GA_ROOT = 2


class GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", wintypes.BYTE * 8),
    ]


def _guid(text: str) -> GUID:
    value = uuid.UUID(text)
    return GUID(
        value.time_low,
        value.time_mid,
        value.time_hi_version,
        (ctypes.c_ubyte * 8).from_buffer_copy(value.bytes[8:]),
    )


class Taskbar:
    def __init__(self) -> None:
        self._ptr = None
        self._set_value = None
        self._set_state = None
        try:
            ole32 = ctypes.windll.ole32
            ole32.CoInitialize(None)
            clsid = _guid("56FDF344-FD6D-11d0-958A-006097C9A090")
            iid = _guid("EA1AFB91-9E28-4B86-90E9-9E9F8A5EEFAF")
            ptr = ctypes.c_void_p()
            hr = ole32.CoCreateInstance(ctypes.byref(clsid), None, 1, ctypes.byref(iid), ctypes.byref(ptr))
            if hr != 0 or not ptr.value:
                return
            vtable = ctypes.cast(ptr, ctypes.POINTER(ctypes.c_void_p))
            methods = ctypes.cast(vtable[0], ctypes.POINTER(ctypes.c_void_p))
            hr_init = ctypes.WINFUNCTYPE(ctypes.HRESULT, ctypes.c_void_p)(methods[3])
            if hr_init(ptr) != 0:
                return
            self._ptr = ptr
            self._set_value = ctypes.WINFUNCTYPE(
                ctypes.HRESULT, ctypes.c_void_p, wintypes.HWND, ctypes.c_ulonglong, ctypes.c_ulonglong
            )(methods[9])
            self._set_state = ctypes.WINFUNCTYPE(
                ctypes.HRESULT, ctypes.c_void_p, wintypes.HWND, ctypes.c_int
            )(methods[10])
        except Exception:
            self._ptr = None

    def update(self, hwnd: int, fraction: float | None, state: int) -> None:
        if not self._ptr or not hwnd:
            return
        try:
            handle = wintypes.HWND(hwnd)
            if state == TBPF_NORMAL and fraction is not None:
                done = max(0, min(1000, int(fraction * 1000)))
                self._set_value(self._ptr, handle, done, 1000)
            self._set_state(self._ptr, handle, state)
        except Exception:
            return


def root_hwnd(widget) -> int:
    try:
        user32 = ctypes.windll.user32
        return int(user32.GetAncestor(int(widget.winfo_id()), GA_ROOT) or 0)
    except Exception:
        return 0
