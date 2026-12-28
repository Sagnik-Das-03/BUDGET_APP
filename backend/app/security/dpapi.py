"""Windows' own protected store for secrets (DPAPI): a secret wrapped here
opens only for the same Windows user on the same computer. A copy of the
data folder (a stolen drive, a synced folder, an unlocked backup) is useless
anywhere else. Malware running as that user can still ask Windows to open it,
as this app does: this protects copies, not the running computer.

Windows only (`available`); elsewhere the caller keeps its plain file."""
import ctypes
import os
import sys

available = os.name == "nt" and sys.platform == "win32"
_ENTROPY = b"budget-tracker credentials key"  # tied to this app, not only to the user
_UI_FORBIDDEN = 0x1  # never shows a window


class DpapiError(OSError):
    pass


if available:
    from ctypes import wintypes

    class _Blob(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_char))]

    _crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    for _f in (_crypt32.CryptProtectData, _crypt32.CryptUnprotectData):
        _f.argtypes = [ctypes.POINTER(_Blob), ctypes.c_void_p, ctypes.POINTER(_Blob), ctypes.c_void_p,
                       ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(_Blob)]
        _f.restype = wintypes.BOOL


def _blob(data: bytes) -> "_Blob":
    buffer = ctypes.create_string_buffer(data, len(data))
    blob = _Blob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char)))
    blob._keep = buffer  # alive as long as the blob
    return blob


def _call(function, data: bytes) -> bytes:
    if not available:
        raise DpapiError("Windows' protected store is only on Windows.")
    out = _Blob()
    if not function(ctypes.byref(_blob(data)), None, ctypes.byref(_blob(_ENTROPY)), None, None,
                    _UI_FORBIDDEN, ctypes.byref(out)):
        raise DpapiError(f"Windows' protected store refused it (error {ctypes.get_last_error()}).")
    try:
        return ctypes.string_at(out.data, out.size)
    finally:
        _kernel32.LocalFree(out.data)


def protect(secret: bytes) -> bytes:
    return _call(_crypt32.CryptProtectData, secret)


def unprotect(wrapped: bytes) -> bytes:
    """DpapiError if it was wrapped for another user or computer."""
    return _call(_crypt32.CryptUnprotectData, wrapped)
