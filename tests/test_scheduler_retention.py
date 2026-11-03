"""Completed work must release payloads while the scheduler remains usable."""

import gc
import weakref

import anyio
import pytest

from autocad_mcp.coordination import RequestScheduler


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
