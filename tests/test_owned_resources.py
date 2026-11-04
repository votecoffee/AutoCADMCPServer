"""Pure app facade/real durable-ledger checks with a harmless in-memory process driver."""

import os
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from universal_tools.resources import ResourceLedger

from autocad_mcp.owned_resources import OwnedResources


class Driver:
    def __init__(self):
        self.processes, self.groups, self.effects = {}, [], []
        self.processes[os.getpid()] = self.identity(os.getpid(), 1000)

    @staticmethod
    def identity(pid, created):
        return {
            "host_id": "a" * 64,
            "pid": pid,
            "created": str(created),
            "executable": os.path.normcase(sys.executable),
        }

    def capture(self, pid):
        return self.processes[pid]

    def state(self, identity):
        current = self.processes.get(identity["pid"])
        return "absent" if current is None else "alive" if current == identity else "different"

    def open(self, identity):
        assert self.state(identity) == "alive"

        class Handle:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                pass

        return Handle()

    def create_suspended(self, argv, **options):
        driver = self
        pid = 9000000 + len(self.groups)
        identity = self.identity(pid, 2000 + len(self.groups))
        self.processes[pid] = identity

        class Group:
            fail_stop = False

            def __init__(self):
                self.pid, self.identity = pid, identity

            @property
            def returncode(self):
                return None if driver.state(identity) == "alive" else 0

            def resume(self):
                driver.effects.append((pid, "resume"))

            def identities(self):
                return [identity] if driver.state(identity) == "alive" else []

            def stop(self):
                driver.effects.append((pid, "stop"))
                if self.fail_stop:
                    raise OSError("Synthetic stop failure")
                driver.processes.pop(pid, None)

            def close(self):
                driver.processes.pop(pid, None)

        group = Group()
        self.groups.append(group)
        return group


def fixture(tmp_path, maximum=32):
    driver = Driver()
    ledger = ResourceLedger(tmp_path, driver=driver, max_active_per_app=maximum)
    return OwnedResources(ledger=ledger), driver


def test_concurrent_close_is_journaled_once_and_fences_new_launches(tmp_path):
    resources, driver = fixture(tmp_path, maximum=2)
    for _ in range(2):
        resources.launch_worker(["synthetic"], (), "unit")
    with pytest.raises(ValueError, match="limit"):
        resources.launch_worker(["synthetic"], (), "unit")
    with ThreadPoolExecutor(4) as pool:
        snapshots = list(pool.map(lambda _: resources.close(), range(4)))
    assert sum(effect == "stop" for _, effect in driver.effects) == 2
    assert all(not snapshot["accepting"] for snapshot in snapshots)
    assert all(record.receipt.outcome == "terminated" for record in resources.ledger.records())
    with pytest.raises(RuntimeError, match="closing"):
        resources.launch_worker(["synthetic"], (), "unit")


def test_attached_and_foreign_generation_resources_are_not_closed(tmp_path, monkeypatch):
    resources, driver = fixture(tmp_path)
    driver.processes[8000000] = driver.identity(8000000, 500)  # Existing user software predates the owner.
    attachment = resources.attach(8000000)
    assert attachment.ownership == "attached" and attachment.cleanup_mode == "report"
    foreign = resources.ledger.owner("autocad")
    launch = foreign.launch(["synthetic"], "Other generation", allow_termination=True)
    resources.close()
    assert driver.state(attachment.process.model_dump()) == "alive"
    assert driver.state(launch.group.identity) == "alive"
    assert not any(effect == "stop" for _, effect in driver.effects)
    resources.detach(attachment.resource_id, uncertain=True)
    record = resources.ledger.get(attachment.resource_id)
    assert record.state == "released" and record.recovery_barrier
    snapshot = resources.snapshot()
    snapshot["durable_resources"][0]["pid"] = 123
    assert resources.snapshot()["durable_resources"][0]["pid"] == 8000000
    monkeypatch.setattr(resources.ledger, "records", lambda: pytest.fail("Status performed ledger I/O"))
    assert resources.snapshot()["attached_count"] == 0


def test_uncertain_cleanup_keeps_original_receipt_without_replay(tmp_path):
    resources, driver = fixture(tmp_path)
    launch = resources.launch_worker(["synthetic"], (), "unit")
    launch.group.fail_stop = True
    with pytest.raises(RuntimeError, match="uncertain"):
        launch.close()
    record = resources.ledger.records()[0]
    original = record.receipt.model_dump()
    assert record.state == "uncertain" and original["outcome"] == "uncertain"
    resources.close()
    resources.close()
    assert resources.ledger.get(record.resource_id).receipt.model_dump() == original
    assert sum(effect == "stop" for _, effect in driver.effects) == 1


def test_app_ledger_allows_admission_while_cleanup_os_action_waits(tmp_path):
    from autocad_mcp.resource_ledger import ResourceLedger as AppLedger

    driver = Driver()
    ledger = AppLedger(tmp_path, driver=driver)
    resources = OwnedResources(ledger=ledger)
    launch = resources.launch_worker(["synthetic"], (), "unit")
    entered, release = threading.Event(), threading.Event()
    stop = launch.group.stop

    def waiting_stop():
        entered.set()
        assert release.wait(10)
        stop()

    launch.group.stop = waiting_stop
    with ThreadPoolExecutor(2) as pool:
        cleanup = pool.submit(launch.close)
        try:
            assert entered.wait(5)
            peer = AppLedger(tmp_path, driver=driver).owner("autocad")
            admitted = pool.submit(peer.begin_launch, "independent admission", cleanup_mode="report")
            record = admitted.result(timeout=1)
            assert record.state == "launching"
        finally:
            release.set()
        cleanup.result(timeout=5)
    assert sum(effect == "stop" for _, effect in driver.effects) == 1


def test_app_ledger_reconciliation_requires_all_private_members_departed(tmp_path):
    from autocad_mcp.resource_ledger import ResourceLedger as AppLedger

    driver = Driver()
    ledger = AppLedger(tmp_path, driver=driver)
    owner = ledger.owner("autocad")
    launch = owner.launch(["synthetic"], "private test", allow_termination=True)
    child = driver.identity(8100000, 2500)
    driver.processes[child["pid"]] = child
    with ledger._locked():
        record = ledger.get(launch.resource_id)
        record = ledger._replace(record, members=[child])
    driver.processes.pop(launch.pid)
    with pytest.raises(ValueError, match="every recorded private process"):
        owner.reconcile(record.resource_id, record.revision, "root exited; child still alive")
    assert ledger.get(record.resource_id).revision == record.revision
    driver.processes.pop(child["pid"])
    retired = owner.reconcile(record.resource_id, record.revision, "all private members observed departed")
    assert retired.state == "released"


def test_app_cleanup_reuses_one_full_record_scan(tmp_path, monkeypatch):
    from autocad_mcp.resource_ledger import ResourceLedger as AppLedger

    ledger = AppLedger(tmp_path, driver=Driver())
    resources = OwnedResources(ledger=ledger)
    launch = resources.launch_worker(["synthetic"], (), "unit")
    original, scans = ledger.records, []

    def records():
        scans.append(True)
        return original()

    monkeypatch.setattr(ledger, "records", records)
    receipt = launch.close()
    assert receipt["outcome"] == "terminated"
    assert len(scans) == 1


def test_group_close_error_still_publishes_terminal_observation_and_next_admission(tmp_path):
    resources, driver = fixture(tmp_path, maximum=1)
    launch = resources.launch_worker(["synthetic"], (), "unit")

    def close_error():
        raise OSError("original group handle close")

    launch.group.close = close_error
    with pytest.raises(OSError, match="original group handle close"):
        launch.close()
    record = resources.ledger.get(launch.launch.resource_id)
    assert record.receipt.outcome == "terminated"
    assert resources.snapshot()["active_count"] == 0
    assert launch.launch.resource_id not in resources.launches
    successor = resources.launch_worker(["synthetic"], (), "successor")
    assert successor.close()["outcome"] == "terminated"
    assert sum(effect == "stop" for _, effect in driver.effects) == 2


def test_ledger_close_error_releases_mutex_for_next_owned_helper(tmp_path, monkeypatch):
    from autocad_mcp.resource_ledger import ResourceLedger as AppLedger

    ledger = AppLedger(tmp_path, driver=Driver())
    target, original_open = ledger.directory / "ledger.lock", Path.open
    injected, bodies = [], []

    class CloseFault:
        def __init__(self, stream):
            self.stream = stream

        def __getattr__(self, name):
            return getattr(self.stream, name)

        def close(self):
            self.stream.close()
            raise OSError("original lock stream close failure")

    def open_once(path, *args, **kwargs):
        stream = original_open(path, *args, **kwargs)
        if path == target and not injected:
            injected.append(stream)
            return CloseFault(stream)
        return stream

    with monkeypatch.context() as patch:
        patch.setattr(Path, "open", open_once)
        with pytest.raises(OSError, match="original lock stream close failure"):
            with ledger._locked():
                bodies.append("original effect once")
    assert injected[0].closed

    def next_operation():
        resources = OwnedResources(ledger=ledger)
        helper = resources.launch_worker(["synthetic"], (), "unit")
        receipt = helper.close()
        resources.close()
        return receipt

    with ThreadPoolExecutor(1) as pool:
        assert pool.submit(next_operation).result(timeout=3)["outcome"] == "terminated"
    assert bodies == ["original effect once"]
