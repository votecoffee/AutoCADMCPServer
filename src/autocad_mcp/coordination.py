"""Bounded request scheduling and crash-releasing, cross-process resource locks."""

from __future__ import annotations

import asyncio
import contextlib
import errno
import hashlib
import os
import threading
import time
from pathlib import Path

import anyio


class ResourceBusy(ValueError):
    pass


_worker_leases = threading.local()


class Coordinator:
    def __init__(self, state: Path, timeout: float = 180, workers: int = 4, oda_workers: int = 1):
        self.folder = state / "locks"
        self.folder.mkdir(parents=True, exist_ok=True)
        self.timeout, self.workers, self.oda_workers = timeout, workers, oda_workers
        self.scope = os.path.normcase(str(state.resolve()))

    def _try(self, resource):
        path = self.folder / (hashlib.sha256(resource.encode()).hexdigest() + ".lock")
        stream = path.open("a+b")
        # Windows byte ranges can extend beyond EOF. Do not initialize the file:
        # a contender can flush its initialization after another handle locks byte 0.
        stream.seek(0)
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            stream.close()
            if error.errno not in {errno.EACCES, errno.EAGAIN, errno.EDEADLK, errno.EBUSY}:
                raise
            return None
        return stream

    @staticmethod
    def _release(stream):
        try:
            stream.seek(0)
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(stream.fileno(), fcntl.LOCK_UN)
        finally:
            stream.close()

    @contextlib.contextmanager
    def lock(self, resource: str, timeout: float | None = None):
        deadline = time.monotonic() + (self.timeout if timeout is None else timeout)
        while (stream := self._try(resource)) is None:
            if time.monotonic() >= deadline:
                raise ResourceBusy("Resource is busy; lock wait budget expired")
            time.sleep(0.025)
        try:
            yield
        finally:
            self._release(stream)

    @contextlib.contextmanager
    def pool(self, name: str, count: int, timeout: float | None = None, *, cancelled=None):
        deadline = time.monotonic() + (self.timeout if timeout is None else timeout)
        stream = None
        while stream is None:
            if cancelled and cancelled():
                raise ResourceBusy("Owner is closing; no new operation was admitted")
            for index in range(count):
                stream = self._try(f"pool:{name}:{index}")
                if stream is not None:
                    break
            if stream is None:
                if time.monotonic() >= deadline:
                    raise ResourceBusy(f"{name} capacity is busy ({count} slots); wait budget expired")
                time.sleep(0.025)
        try:
            yield
        finally:
            self._release(stream)

    @contextlib.contextmanager
    def worker(self, native=False, *, timeout=None, cancelled=None):
        held = getattr(_worker_leases, "held", {})
        if self.scope in held:
            if native and not held[self.scope]:
                raise ResourceBusy("Cannot promote an offline execution lease to native work")
            yield
            return
        # Always acquire the backend before a general slot, so queued native work does not occupy all slots.
        with (
            self.pool("oda", self.oda_workers, timeout, cancelled=cancelled)
            if native
            else contextlib.nullcontext()
        ):
            with self.pool("workers", self.workers, timeout, cancelled=cancelled):
                from .frontdoor_limits import drawing_budget

                with drawing_budget(self):
                    _worker_leases.held = {**held, self.scope: native}
                    try:
                        yield
                    finally:
                        _worker_leases.held = held


class RequestScheduler:
    def __init__(self, workers=4, queued=32, *, coordinator=None, closing=None):
        self.workers, self.queued = workers, queued
        self.limiter = anyio.CapacityLimiter(workers)
        self.controls = anyio.CapacityLimiter(2)
        self.guard = threading.Lock()
        self.coordinator = coordinator
        self.closing = closing if closing is not None else threading.Event()
        self.pending = self.active = self.pending_controls = self.completed = self.rejected = 0

    def status(self):
        from .frontdoor_limits import budget_status

        memory = budget_status(reclaim=True)
        with self.guard:
            return {
                "frontdoor_memory": memory,
                "max_active_requests_per_process": self.workers,
                "max_queued_requests_per_process": self.queued,
                "active": self.active,
                "queued": self.pending - self.active,
                "control_requests": self.pending_controls,
                "completed": self.completed,
                "rejected": self.rejected,
                "accepting": not self.closing.is_set(),
                "shared_drawing_slots": self.coordinator.workers if self.coordinator else None,
                "scope": "Per server process; extraction worker slots and resource locks are shared by state directory",
            }

    async def run(self, fn, *args, control=False, shared_work=True, **kwargs):
        with self.guard:
            if self.closing.is_set():
                raise ResourceBusy("Owner is closing; no new operation was admitted")
            count = self.pending_controls if control else self.pending
            if count >= (8 if control else self.workers + self.queued):
                self.rejected += 1
                raise ResourceBusy("Request queue is full; retry after checking any write request ID")
            if control:
                self.pending_controls += 1
            else:
                self.pending += 1

        def invoke():
            nonlocal fn, args, kwargs
            admitted = False
            try:
                if self.closing.is_set():
                    raise ResourceBusy("Owner is closing; queued operation was not admitted")
                if not control:
                    with self.guard:
                        self.active += 1
                    admitted = True
                if self.coordinator is None or control or not shared_work:
                    return fn(*args, **kwargs)
                # This runs before Transactions.execute: a capacity refusal never
                # begins/replays a write intent. Nested extraction reuses this lease.
                with contextlib.ExitStack() as stack:
                    try:
                        stack.enter_context(self.coordinator.worker(timeout=0, cancelled=self.closing.is_set))
                    except ResourceBusy as error:
                        with self.guard:
                            self.rejected += 1
                        raise ResourceBusy(
                            f"Drawing capacity is busy ({self.coordinator.workers} shared slots); "
                            "status and guidance remain available. Inspect any existing request receipt before retrying. "
                            + str(error)
                        ) from None
                    if self.closing.is_set():
                        raise ResourceBusy("Owner is closing; queued operation was not admitted")
                    return fn(*args, **kwargs)
            finally:
                # The idle thread or a retained exception may keep this callable
                # alive. Release its request captures when the operation ends.
                fn = args = kwargs = None
                if admitted:
                    with self.guard:
                        self.active -= 1

        try:
            # A disconnected caller does not abandon a running state mutation. Its durable receipt remains queryable.
            # Keep local admission in the caller so queued cancellation can still
            # prevent dispatch. Once admitted, retain its permit through cleanup.
            async with (self.controls if control else self.limiter):
                operation = anyio.to_thread.run_sync(
                    invoke, abandon_on_cancel=False, limiter=anyio.CapacityLimiter(1)
                )
                try:
                    loop = asyncio.get_running_loop()
                except RuntimeError:  # Other AnyIO backends have no Task.cancel().
                    return await operation
                work = loop.create_task(operation)
                try:
                    return await asyncio.shield(work)
                except asyncio.CancelledError:
                    # Raw Task.cancel() bypasses AnyIO shielding. Repeated caller
                    # cancellation must not free admission or request captures
                    # while the independent owned operation still uses them.
                    with anyio.CancelScope(shield=True):
                        while not work.done():
                            try:
                                await asyncio.shield(work)
                            except asyncio.CancelledError:
                                continue
                            except BaseException:
                                break
                    if not work.cancelled():
                        work.exception()  # Retrieve failure; durable receipts keep its outcome.
                    raise
        finally:
            # Also covers cancellation before a queued callable starts. Running
            # writes are shielded above until their durable operation completes.
            # A retained cancellation traceback must not keep a completed task's
            # discarded result, exception or request context alive after drain.
            fn = args = kwargs = operation = work = None
            with self.guard:
                if control:
                    self.pending_controls -= 1
                else:
                    self.pending -= 1
                self.completed += 1
