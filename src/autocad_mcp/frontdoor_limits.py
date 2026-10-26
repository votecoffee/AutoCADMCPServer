"""An offline frontdoor owns a bounded Windows tree for its whole OS lifetime."""

import ctypes
import os
from ctypes import wintypes as w

MAX_PROCESSES = 8
MAX_PRIVATE_COMMIT = 768 * 1024 * 1024
_job_handle = None


def contain_frontdoor():
    global _job_handle
    if os.name != "nt":
        raise ValueError("Bounded offline frontdoors require Windows")
    if _job_handle is not None:
        return
    import win32api
    import win32job

    job = win32job.CreateJobObject(None, "")
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetCurrentProcess.restype = w.HANDLE
    kernel.DuplicateHandle.argtypes = [
        w.HANDLE,
        w.HANDLE,
        w.HANDLE,
        ctypes.POINTER(w.HANDLE),
        w.DWORD,
        w.BOOL,
        w.DWORD,
    ]
    kernel.DuplicateHandle.restype = w.BOOL
    retained = w.HANDLE()
    try:
        limits = win32job.QueryInformationJobObject(job, win32job.JobObjectExtendedLimitInformation)
        limits["BasicLimitInformation"]["LimitFlags"] = (
            win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            | win32job.JOB_OBJECT_LIMIT_ACTIVE_PROCESS
            | win32job.JOB_OBJECT_LIMIT_JOB_MEMORY
        )
        limits["BasicLimitInformation"]["ActiveProcessLimit"] = MAX_PROCESSES
        limits["JobMemoryLimit"] = MAX_PRIVATE_COMMIT
        win32job.SetInformationJobObject(job, win32job.JobObjectExtendedLimitInformation, limits)
        current = kernel.GetCurrentProcess()
        if not kernel.DuplicateHandle(current, int(job), current, ctypes.byref(retained), 0, False, 2):
            raise ctypes.WinError(ctypes.get_last_error())
        win32job.AssignProcessToJobObject(job, win32api.GetCurrentProcess())
        # Keep a raw, non-inherited handle until OS exit. Closing our last handle
        # during Python teardown would kill this still-exiting member prematurely.
        _job_handle = retained.value
    except BaseException:
        if retained:
            kernel.CloseHandle.argtypes = [w.HANDLE]
            kernel.CloseHandle(retained)
        raise
    finally:
        job.Close()
