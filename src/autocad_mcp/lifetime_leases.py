"""Windows byte-zero admission without Python stream/finalizer lifetime gaps."""

import ctypes
import hashlib
import os
import threading
from ctypes import wintypes as w
from pathlib import Path

from .coordination import ResourceBusy


class Overlapped(ctypes.Structure):
    _fields_ = [
        ("internal", ctypes.c_size_t),
        ("internal_high", ctypes.c_size_t),
        ("offset", w.DWORD),
        ("offset_high", w.DWORD),
        ("event", w.HANDLE),
    ]


class WindowsLocks:
    def __init__(self):
        if os.name != "nt":
            raise ValueError("Lifetime admission requires Windows")
        self.kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        for name, arguments, result in (
            (
                "CreateFileW",
                [w.LPCWSTR, w.DWORD, w.DWORD, ctypes.c_void_p, w.DWORD, w.DWORD, w.HANDLE],
                w.HANDLE,
            ),
            (
                "LockFileEx",
                [w.HANDLE, w.DWORD, w.DWORD, w.DWORD, w.DWORD, ctypes.POINTER(Overlapped)],
                w.BOOL,
            ),
            ("UnlockFileEx", [w.HANDLE, w.DWORD, w.DWORD, w.DWORD, ctypes.POINTER(Overlapped)], w.BOOL),
            ("GetHandleInformation", [w.HANDLE, ctypes.POINTER(w.DWORD)], w.BOOL),
            ("CloseHandle", [w.HANDLE], w.BOOL),
        ):
            fn = getattr(self.kernel, name)
            fn.argtypes, fn.restype = arguments, result

    def checked(self, handle):
        if type(handle) is not int or handle <= 0:
            raise ValueError("Original nonzero raw admission handle required")
        flags = w.DWORD()
        if not self.kernel.GetHandleInformation(handle, ctypes.byref(flags)):
            raise ctypes.WinError(ctypes.get_last_error())
        if flags.value & 1:
            raise ValueError("Admission handle must not be inherited")

    def open(self, path, *, directory=False):
        flags = 0x02000000 if directory else 0x80  # backup semantics / normal file
        handle = self.kernel.CreateFileW(
            str(path),
            0 if directory else 0xC0000000,
            3,
            None,
            3 if directory else 4,
            flags | 0x00200000,
            None,
        )
        if handle == ctypes.c_void_p(-1).value:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            self.checked(handle)
            if Path(path).stat(follow_symlinks=False).st_file_attributes & 0x400:
                raise ValueError("Admission paths must not be reparse points")
            return handle
        except BaseException:
            self.kernel.CloseHandle(handle)
            raise

    def try_lock(self, path):
        handle = self.open(path)
        if self.kernel.LockFileEx(handle, 3, 0, 1, 0, ctypes.byref(Overlapped())):
            return handle
        error = ctypes.get_last_error()
        self.kernel.CloseHandle(handle)
        if error == 33:  # ERROR_LOCK_VIOLATION; old msvcrt.locking uses the same byte.
            return None
        raise ctypes.WinError(error)

    def unlock(self, handle):
        self.checked(handle)
        if not self.kernel.UnlockFileEx(handle, 0, 1, 0, ctypes.byref(Overlapped())):
            raise ctypes.WinError(ctypes.get_last_error())

    def close(self, handle):
        self.checked(handle)
        if not self.kernel.CloseHandle(handle):
            raise ctypes.WinError(ctypes.get_last_error())


class RawLease:
    """No destructor: a lost/uncertain raw handle remains held until OS exit."""

    def __init__(self, api, handle, slot):
        self.api, self.handle, self.slot = api, handle, slot
        self.state = "held"
        self.guard = threading.Lock()

    def until_exit(self):
        with self.guard:
            if self.state != "held":
                raise ValueError("Admission lease is not transferable")
            self.api.checked(self.handle)
            self.state = "until_os_exit"

    def release(self):
        with self.guard:
            if self.state != "held":
                raise ValueError("Admission release cannot be retried")
            self.state = "unlock_uncertain"
            self.api.unlock(self.handle)
            self.state = "unlocked_close_uncertain"
            self.api.close(self.handle)
            self.state = "released"
            self.handle = None


class LifetimePool:
    """Same state/role/slot filenames as Coordinator, with noninherited OS handles.

    Directory pins and leases have no Python finalizers. In particular a frontend
    lease is deliberately not released by context exit or interpreter teardown.
    """

    def __init__(self, state, *, api=None):
        self.api = api or WindowsLocks()
        state = Path(state).resolve()
        self.folder = state / "locks"
        self.folder.mkdir(parents=True, exist_ok=True)
        self.pins = [self.api.open(p, directory=True) for p in (state, self.folder)]
        self.identity = self._identity()
        self.scope = os.path.normcase(str(state))

    def _identity(self):
        stat = self.folder.stat(follow_symlinks=False)
        if stat.st_file_attributes & 0x400:
            raise ValueError("Admission directory must not be a reparse point")
        if not stat.st_ino:
            raise ValueError("Admission directory identity is unavailable")
        return stat.st_dev, stat.st_ino

    def acquire(self, role, count):
        if type(count) is not int or not 1 <= count <= 20 or self._identity() != self.identity:
            raise ValueError("Admission bound or directory identity changed")
        for index in range(count):
            name = hashlib.sha256(f"pool:{role}:{index}".encode()).hexdigest() + ".lock"
            handle = self.api.try_lock(self.folder / name)
            if handle is not None:
                if self._identity() != self.identity:
                    # No application effect started. Keep the unknown raw claim;
                    # never retry against a replacement coordination namespace.
                    raise ValueError("Admission directory changed during acquisition")
                return RawLease(self.api, handle, index)
        raise ResourceBusy(f"{role} capacity is full ({count}); live peers were preserved")
