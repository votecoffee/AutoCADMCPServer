"""Completed work must release payloads while the scheduler remains usable."""

import asyncio
import gc
import threading
import weakref

import anyio
import pytest

from autocad_mcp.coordination import Coordinator, RequestScheduler
from autocad_mcp.transactions import Transactions


@pytest.fixture
def anyio_backend():
    return "asyncio"


class Payload:
    def __init__(self):
        self.data = bytearray(2 * 1024 * 1024)


@pytest.mark.anyio
@pytest.mark.parametrize("control", [False, True])
async def test_idle_scheduler_drops_last_arguments_and_result(control):
    scheduler = RequestScheduler(workers=1)

    async def request():
        argument, keyword = Payload(), Payload()
        references = [weakref.ref(argument), weakref.ref(keyword)]

        def operation(value, *, option):
            assert value.data == option.data
            return Payload()

        result = await scheduler.run(operation, argument, option=keyword, control=control)
        references.append(weakref.ref(result))
        return references

    references = await request()
    await anyio.sleep(0.02)
    gc.collect()
    assert all(reference() is None for reference in references)
    assert await scheduler.run(lambda: "still usable", control=control) == "still usable"
    assert scheduler.pending == scheduler.pending_controls == scheduler.active == 0


@pytest.mark.anyio
async def test_retained_dispatch_callable_does_not_keep_completed_request(monkeypatch):
    retained = []

    async def retain_callable(fn, **options):
        retained.append(fn)
        return fn()

    monkeypatch.setattr(anyio.to_thread, "run_sync", retain_callable)
    scheduler = RequestScheduler(workers=1)
    argument = Payload()
    reference = weakref.ref(argument)
    assert await scheduler.run(lambda value: len(value.data), argument) == 2 * 1024 * 1024
    del argument
    gc.collect()
    assert retained and reference() is None


@pytest.mark.anyio
@pytest.mark.parametrize("fail", [False, True])
async def test_repeated_task_cancel_waits_for_write_and_releases_worker_slot(tmp_path, fail):
    coordinator = Coordinator(tmp_path, workers=1)
    scheduler = RequestScheduler(workers=1, coordinator=coordinator)
    transactions = Transactions(tmp_path, coordinator)
    entered, release = threading.Event(), threading.Event()
    effects = []

    def effect():
        entered.set()
        assert release.wait(5)
        effects.append("once")
        if fail:
            raise ValueError("original operation failure")
        return {"done": True}

    task = asyncio.create_task(
        scheduler.run(transactions.execute, "raw-cancelled", "fixture", {}, effect)
    )
    try:
        assert await anyio.to_thread.run_sync(entered.wait, 3)
        for _ in range(3):
            task.cancel()
            await asyncio.sleep(0)
        assert not task.done(), "Cancellation returned while owned work still held capacity"
        assert scheduler.pending == scheduler.active == 1
        assert scheduler.status()["queued"] == 0
    finally:
        release.set()
        with pytest.raises(asyncio.CancelledError):
            await task
        with anyio.fail_after(3):
            while scheduler.active:
                await anyio.sleep(0.01)
    assert effects == ["once"]
    receipt = transactions.get("raw-cancelled")
    assert receipt["state"] == ("failed" if fail else "succeeded")
    if fail:
        assert "original operation failure" in receipt["error"]
    assert scheduler.pending == scheduler.active == 0
    with coordinator.pool("workers", 1, timeout=0):
        pass


@pytest.mark.anyio
async def test_raw_task_cancel_while_locally_queued_never_dispatches_write(tmp_path):
    scheduler = RequestScheduler(workers=1, queued=1)
    transactions = Transactions(tmp_path, Coordinator(tmp_path))
    entered, release = threading.Event(), threading.Event()
    effects = []

    def active():
        entered.set()
        assert release.wait(5)

    first = asyncio.create_task(scheduler.run(active))
    queued = None
    try:
        assert await anyio.to_thread.run_sync(entered.wait, 3)
        queued = asyncio.create_task(
            scheduler.run(transactions.execute, "never-dispatched", "fixture", {}, lambda: effects.append(1))
        )
        with anyio.fail_after(3):
            while scheduler.pending != 2:
                await anyio.sleep(0)
        for _ in range(3):
            queued.cancel()
            await asyncio.sleep(0)
        with pytest.raises(asyncio.CancelledError):
            await queued
        assert scheduler.pending == scheduler.active == 1
    finally:
        release.set()
        await first
        if queued and not queued.done():
            queued.cancel()
            with pytest.raises(asyncio.CancelledError):
                await queued
    assert not effects
    assert transactions.get("never-dispatched")["state"] == "not_found"
    assert scheduler.pending == scheduler.active == 0


@pytest.mark.anyio
@pytest.mark.parametrize("control", [False, True])
async def test_retained_cancelled_reader_traceback_does_not_pin_discarded_result(control):
    scheduler = RequestScheduler(workers=1)
    entered, release = threading.Event(), threading.Event()
    references, retained_errors = [], []

    def reader():
        entered.set()
        assert release.wait(3)
        value = Payload()
        references.append(weakref.ref(value))
        return value

    task = asyncio.create_task(scheduler.run(reader, control=control))
    try:
        assert await anyio.to_thread.run_sync(entered.wait, 3)
        task.cancel()
        await asyncio.sleep(0)
    finally:
        release.set()
    try:
        await task
    except asyncio.CancelledError as error:
        retained_errors.append(error)
    await anyio.sleep(0.02)
    gc.collect()
    assert task.cancelled() and retained_errors
    assert references[0]() is None, "Cancelled request traceback retained its discarded read result"
    assert scheduler.pending == scheduler.pending_controls == scheduler.active == 0
    assert await scheduler.run(lambda: "still usable", control=control) == "still usable"
