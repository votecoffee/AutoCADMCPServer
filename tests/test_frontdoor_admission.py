import json
import os
import subprocess
import sys
import threading

import anyio
import pytest

from autocad_mcp.coordination import Coordinator, RequestScheduler, ResourceBusy
from autocad_mcp.resource_ledger import ResourceLedger
from autocad_mcp.transactions import Transactions
from scripts import stable_entry, stable_install


def test_nested_execution_reuses_same_state_worker_and_blocks_other_thread(tmp_path):
    first, nested = Coordinator(tmp_path, workers=1), Coordinator(tmp_path, workers=1)
    failures = []
    with first.worker(timeout=0):
        with nested.worker(timeout=0):

            def contender():
                try:
                    with Coordinator(tmp_path, workers=1).worker(timeout=0):
                        failures.append("unexpected admission")
                except ResourceBusy:
                    pass

            t = threading.Thread(target=contender)
            t.start()
            t.join(2)
            assert not t.is_alive() and not failures
    with first.worker(timeout=0):
        pass


@pytest.mark.anyio
async def test_busy_operation_does_not_start_receipt_but_control_remains_available(tmp_path):
    coordinator = Coordinator(tmp_path, workers=1)
    scheduler = RequestScheduler(coordinator=coordinator)
    tx = Transactions(tmp_path, coordinator)
    with coordinator.pool("workers", 1, timeout=0):
        with pytest.raises(ResourceBusy, match="Drawing capacity is busy"):
            await scheduler.run(
                tx.execute, "never-admitted", "fixture", {}, lambda: pytest.fail("Effect executed")
            )
        assert (await scheduler.run(scheduler.status, control=True))["accepting"]
        assert tx.get("never-admitted")["state"] == "not_found"


@pytest.mark.anyio
async def test_closing_does_not_dispatch_a_local_queued_write(tmp_path):
    scheduler = RequestScheduler(workers=1, queued=1)
    tx = Transactions(tmp_path, Coordinator(tmp_path))
    entered, release = threading.Event(), threading.Event()
    errors = []

    def active():
        entered.set()
        assert release.wait(5)

    async def queued():
        try:
            await scheduler.run(
                tx.execute, "queued", "fixture", {}, lambda: pytest.fail("Queued effect dispatched")
            )
        except ResourceBusy as error:
            errors.append(str(error))

    async with anyio.create_task_group() as group:
        group.start_soon(scheduler.run, active)
        assert await anyio.to_thread.run_sync(entered.wait, 2)
        group.start_soon(queued)
        with anyio.fail_after(2):
            while scheduler.status()["queued"] != 1:
                await anyio.sleep(0.01)
        scheduler.closing.set()
        release.set()
    assert len(errors) == 1 and tx.get("queued")["state"] == "not_found"


def test_ledger_waits_only_for_lock_then_executes_body_once(tmp_path):
    from universal_tools.instance_lock import InstanceLock

    ledger = ResourceLedger(tmp_path)
    ledger.directory.mkdir(parents=True)
    entered, finished = threading.Event(), threading.Event()
    bodies = []

    def contender():
        entered.set()
        try:
            with ledger._locked():
                bodies.append(1)
                raise RuntimeError("original body failure")
        except RuntimeError as error:
            assert str(error) == "original body failure"
        finished.set()

    with InstanceLock(ledger.directory / "ledger.lock"):
        t = threading.Thread(target=contender)
        t.start()
        assert entered.wait(2) and not finished.wait(0.05) and not bodies
    t.join(3)
    assert finished.is_set() and bodies == [1]


def test_inventory_metadata_is_not_a_byte_attestation(tmp_path):
    p = tmp_path / "payload.py"
    p.write_bytes(b"one")
    expected = stable_install.files(tmp_path)
    stable_entry.verify_inventory(tmp_path, expected, full=False)
    before = p.stat()
    p.write_bytes(b"two")
    os.utime(p, ns=(before.st_atime_ns, before.st_mtime_ns))
    stable_entry.verify_inventory(tmp_path, expected, full=False)
    with pytest.raises(ValueError, match="bytes differ"):
        stable_entry.verify_inventory(tmp_path, expected, full=True)


def test_discovery_import_does_not_load_cad_or_numerical_engines(tmp_path):
    code = "import sys,json;from autocad_mcp.server import create_server;print(json.dumps({n:n in sys.modules for n in ['numpy','ezdxf','pymupdf']}))"
    result = subprocess.run(
        [sys.executable, "-B", "-c", code], capture_output=True, text=True, check=True, timeout=20
    )
    assert not any(json.loads(result.stdout).values())
