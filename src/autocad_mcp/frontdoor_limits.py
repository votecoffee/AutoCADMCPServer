"""An offline frontdoor owns a bounded Windows tree for its whole OS lifetime."""

import contextlib
import ctypes
import os
from ctypes import wintypes as w

from .frontdoor_budget import METADATA_COMMIT, METADATA_PROCESSES, FrontdoorBudget

MAX_PROCESSES = 8
MAX_PRIVATE_COMMIT = 768 * 1024 * 1024
_job_handle = None
_budget = None


def _contain(processes, commit):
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
        limits["BasicLimitInformation"]["ActiveProcessLimit"] = processes
        limits["JobMemoryLimit"] = commit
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


def contain_frontdoor():
    """Full private-observer/legacy tree envelope; not metadata admission."""
    _contain(MAX_PROCESSES, MAX_PRIVATE_COMMIT)


class OwnedJob:
    def __init__(self, value):
        self.value = value
        self.kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        self.kernel.GetHandleInformation.argtypes = [w.HANDLE, ctypes.POINTER(w.DWORD)]
        self.kernel.GetHandleInformation.restype = w.BOOL

    def handle(self):
        if type(self.value) is not int or self.value <= 0 or _job_handle != self.value:
            raise ValueError("Original nonzero owned job handle required")
        flags = w.DWORD()
        if not self.kernel.GetHandleInformation(self.value, ctypes.byref(flags)):
            raise ctypes.WinError(ctypes.get_last_error())
        if flags.value & 1:
            raise ValueError("Owned job handle must not be inherited")
        return self.value

    def _limits(self):
        import win32job

        limits = win32job.QueryInformationJobObject(self.handle(), win32job.JobObjectExtendedLimitInformation)
        required = (
            win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            | win32job.JOB_OBJECT_LIMIT_ACTIVE_PROCESS
            | win32job.JOB_OBJECT_LIMIT_JOB_MEMORY
        )
        if limits["BasicLimitInformation"]["LimitFlags"] != required:
            raise ValueError("Owned job flags changed")
        return limits

    def policy(self):
        limits = self._limits()
        return limits["BasicLimitInformation"]["ActiveProcessLimit"], limits["JobMemoryLimit"]

    def set_policy(self, processes, commit):
        import win32job

        limits = self._limits()
        limits["BasicLimitInformation"]["ActiveProcessLimit"] = processes
        limits["JobMemoryLimit"] = commit
        win32job.SetInformationJobObject(self.handle(), win32job.JobObjectExtendedLimitInformation, limits)

    def usage(self):
        import win32api
        import win32job
        import win32process

        actors = win32job.QueryInformationJobObject(
            self.handle(), win32job.JobObjectBasicAccountingInformation
        )["ActiveProcesses"]
        commit = win32process.GetProcessMemoryInfo(win32api.GetCurrentProcess())["PagefileUsage"]
        return actors, commit


def contain_metadata_frontdoor(pool):
    global _budget
    if _job_handle is not None or _budget is not None:
        raise ValueError("One metadata frontdoor per OS process; reconnect in a new process")
    _contain(METADATA_PROCESSES, METADATA_COMMIT)
    _budget = FrontdoorBudget(OwnedJob(_job_handle), pool)


def drawing_budget(coordinator):
    if _budget is None:
        return contextlib.nullcontext()
    if _budget.pool.scope != coordinator.scope:
        raise ValueError("Drawing budget state differs from the admitted frontdoor")
    return _budget.drawing()


def budget_status(*, reclaim=False):
    return _budget.snapshot(reclaim=reclaim) if _budget else {"tier": "not_a_new_offline_frontdoor"}


def close_budget_admission():
    if _budget:
        _budget.close_admission()
