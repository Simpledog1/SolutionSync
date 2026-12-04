"""Read a generic credential from Windows Credential Manager (created with cmdkey).

The secret is returned to the caller only; it is never logged or written to disk.
"""
from __future__ import annotations

import ctypes
import os


def read_generic_credential(target: str) -> str | None:
    found = _read(target)
    return None if found is None else found[1].decode("utf-16-le")  # cmdkey stores it as UTF-16


def read_generic_login(target: str) -> tuple[str, str] | None:
    """(user name, secret) of an entry made with `cmdkey /generic:T /user:U /pass`."""
    found = _read(target)
    return None if found is None else (found[0], found[1].decode("utf-16-le"))


def credential_exists(target: str) -> bool:
    """True if the entry exists. Used by the dashboard's setup checklist; the secret is
    read only as bytes and dropped, never decoded, returned or logged."""
    return _read(target) is not None


def _read(target: str) -> tuple[str, bytes] | None:
    if os.name != "nt":
        return None
    from ctypes import wintypes

    class CREDENTIAL(ctypes.Structure):
        _fields_ = [
            ("Flags", wintypes.DWORD), ("Type", wintypes.DWORD),
            ("TargetName", wintypes.LPWSTR), ("Comment", wintypes.LPWSTR),
            ("LastWritten", wintypes.FILETIME), ("CredentialBlobSize", wintypes.DWORD),
            ("CredentialBlob", ctypes.POINTER(ctypes.c_ubyte)), ("Persist", wintypes.DWORD),
            ("AttributeCount", wintypes.DWORD), ("Attributes", ctypes.c_void_p),
            ("TargetAlias", wintypes.LPWSTR), ("UserName", wintypes.LPWSTR)]

    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    advapi32.CredReadW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                                   ctypes.POINTER(ctypes.POINTER(CREDENTIAL))]
    advapi32.CredReadW.restype = wintypes.BOOL
    advapi32.CredFree.argtypes = [ctypes.c_void_p]

    ptr = ctypes.POINTER(CREDENTIAL)()
    if not advapi32.CredReadW(target, 1, 0, ctypes.byref(ptr)):  # 1 = CRED_TYPE_GENERIC
        return None
    try:
        cred = ptr.contents
        blob = ctypes.string_at(cred.CredentialBlob, cred.CredentialBlobSize)
        user = cred.UserName or ""
    finally:
        advapi32.CredFree(ptr)
    return user, blob
