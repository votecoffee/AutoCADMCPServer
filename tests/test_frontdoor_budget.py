"""Pure admission/policy faults; never starts a protocol client or CAD engine."""

import threading
from concurrent.futures import ThreadPoolExecutor

import pytest

from autocad_mcp import frontdoor_limits
from autocad_mcp.coordination import Coordinator, ResourceBusy
from autocad_mcp.frontdoor_budget import (
    DEMOTION_MARGIN,
    DRAWING_POLICY,
    METADATA_COMMIT,
    METADATA_POLICY,
    FrontdoorBudget,
)
from autocad_mcp.lifetime_leases import RawLease
from autocad_mcp.transactions import Transactions


class Lease:
    def __init__(self):
        self.state, self.slot, self.releases = "held", 0, 0
        self.error = None

    def release(self):
        self.releases += 1
        if self.error:
            self.state = "unlock_uncertain"
            raise self.error
        self.state = "released"


class Pool:
    def __init__(self):
        self.lease = Lease()
        self.calls = []
        self.error = None

    def acquire(self, role, count):
        self.calls.append((role, count))
        if self.error:
            raise self.error
        return self.lease


class Job:
    def __init__(self):
        self.current = METADATA_POLICY
        self.events = []
        self.actors, self.commit = 1, 50 * 1024 * 1024
        self.fault = None
        self.bad_readback = False
        self.bad_after_demotion = False

    def policy(self):
        return (-1, -1) if self.bad_readback else self.current

    def set_policy(self, actors, commit):
        self.events.append((actors, commit))
        if self.fault == (actors, commit):
            raise OSError("Synthetic policy failure")
        self.current = (actors, commit)
        if self.bad_after_demotion and self.current == METADATA_POLICY:
            self.bad_readback = True

    def usage(self):
        if self.fault == "usage":
            raise OSError("Synthetic unavailable original-job usage")
        return self.actors, self.commit


def make():
    job, pool = Job(), Pool()
    return FrontdoorBudget(job, pool), job, pool


def test_nested_work_expands_once_and_demotes_only_after_last_user():
    budget, job, pool = make()
    with budget.drawing():
        assert job.current == DRAWING_POLICY
        with budget.drawing():
            assert budget.snapshot(reclaim=True)["active_drawing_users"] == 2
        assert pool.lease.releases == 0
    assert job.events == [DRAWING_POLICY, METADATA_POLICY]
    assert pool.calls == [("frontdoor-memory:offline-v2", 2)]
    assert pool.lease.releases == 1 and budget.snapshot()["tier"] == "metadata"


def test_concurrent_work_shares_one_expansion_and_serializes_last_demotion():
    budget, job, pool = make()
    entered, release = threading.Barrier(3), threading.Event()

    def run():
        with budget.drawing():
            entered.wait(timeout=3)
            assert release.wait(3)

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(run) for _ in range(2)]
        entered.wait(timeout=3)
        assert budget.snapshot(reclaim=True)["active_drawing_users"] == 2
        assert pool.lease.releases == 0
        release.set()
        for future in futures:
            future.result(timeout=3)
    assert len(pool.calls) == 1 and pool.lease.releases == 1
    assert job.events == [DRAWING_POLICY, METADATA_POLICY]


@pytest.mark.parametrize("retained", ["heap", "child"])
def test_high_memory_or_live_child_retains_budget_until_later_safe_status(retained):
    budget, job, pool = make()
    if retained == "heap":
        job.commit = METADATA_COMMIT - DEMOTION_MARGIN + 1
    else:
        job.actors = 2
    with budget.drawing():
        pass
    assert budget.snapshot(reclaim=True)["tier"] == "drawing"
    assert pool.lease.releases == 0 and job.current == DRAWING_POLICY
    job.actors, job.commit = 1, 40 * 1024 * 1024
    assert budget.snapshot(reclaim=True)["tier"] == "metadata"
    assert pool.lease.releases == 1


@pytest.mark.parametrize(
    "fault", ["expansion", "expansion_readback", "demotion", "demotion_readback", "usage", "unlock"]
)
def test_uncertainty_retains_claim_blocks_new_effect_and_never_replays(fault):
    budget, job, pool = make()
    effects = []
    if fault == "expansion":
        job.fault = DRAWING_POLICY
    elif fault == "expansion_readback":
        job.bad_readback = True
    elif fault == "demotion":
        job.fault = METADATA_POLICY
    elif fault == "demotion_readback":
        job.bad_after_demotion = True
    elif fault == "usage":
        job.fault = "usage"
    else:
        pool.lease.error = OSError("Synthetic unlock uncertainty")
    try:
        with budget.drawing():
            effects.append("one effect")
    except ResourceBusy:
        assert fault in {"expansion", "expansion_readback"}
    snapshot = budget.snapshot(reclaim=True)
    assert snapshot["uncertain"] and budget.lease is pool.lease
    with pytest.raises(ResourceBusy, match="uncertain"):
        with budget.drawing():
            effects.append("replayed")
    assert effects == ([] if fault.startswith("expansion") else ["one effect"])
    assert pool.lease.releases == (1 if fault == "unlock" else 0)
    if fault == "unlock":
        assert job.current == METADATA_POLICY  # Never re-expand an uncertain unlocked claim.


def test_busy_expansion_never_changes_policy_or_begins_transaction(tmp_path, monkeypatch):
    budget, job, pool = make()
    coordinator = Coordinator(tmp_path, workers=2)
    pool.scope = coordinator.scope
    pool.error = ResourceBusy("Both expansion reservations are busy")
    monkeypatch.setattr(frontdoor_limits, "_budget", budget)
    transactions = Transactions(tmp_path, coordinator)
    with pytest.raises(ResourceBusy):
        with coordinator.worker(timeout=0):
            transactions.execute("not-begun", "fixture", {}, lambda: pytest.fail("Effect dispatched"))
    assert transactions.get("not-begun")["state"] == "not_found"
    assert not job.events
    # The scarce worker claim was released even though memory admission refused.
    with coordinator.pool("workers", 1, timeout=0):
        pass
    assert budget.snapshot()["tier"] == "metadata"


def test_coordinator_reuses_same_thread_lease_and_other_threads_share_memory(tmp_path, monkeypatch):
    budget, job, pool = make()
    coordinator = Coordinator(tmp_path, workers=2)
    pool.scope = coordinator.scope
    monkeypatch.setattr(frontdoor_limits, "_budget", budget)
    with coordinator.worker(timeout=0):
        with Coordinator(tmp_path, workers=2).worker(timeout=0):
            assert budget.snapshot()["active_drawing_users"] == 1
    assert len(pool.calls) == 1 and pool.lease.releases == 1


def test_close_admission_keeps_expansion_until_os_exit():
    budget, job, pool = make()
    with budget.drawing():
        budget.close_admission()
    assert job.current == DRAWING_POLICY and pool.lease.releases == 0
    assert not budget.snapshot(reclaim=True)["accepting_drawing"]
    with pytest.raises(ResourceBusy):
        with budget.drawing():
            pytest.fail("Work began after close")


@pytest.mark.parametrize("stage", ["unlock", "close"])
def test_raw_release_failure_keeps_original_handle_without_retry(stage):
    events = []

    class API:
        def checked(self, handle):
            assert handle == 101

        def unlock(self, handle):
            events.append(("unlock", handle))
            if stage == "unlock":
                raise OSError("unlock failed")

        def close(self, handle):
            events.append(("close", handle))
            if stage == "close":
                raise OSError("close failed")

    lease = RawLease(API(), 101, 0)
    with pytest.raises(OSError):
        lease.release()
    assert lease.handle == 101
    assert lease.state == ("unlock_uncertain" if stage == "unlock" else "unlocked_close_uncertain")
    with pytest.raises(ValueError, match="retried"):
        lease.release()
    assert events == ([("unlock", 101)] if stage == "unlock" else [("unlock", 101), ("close", 101)])


def test_until_exit_lease_cannot_be_explicitly_released():
    class API:
        def checked(self, handle):
            assert handle == 101

    lease = RawLease(API(), 101, 0)
    lease.until_exit()
    assert lease.state == "until_os_exit"
    with pytest.raises(ValueError):
        lease.release()


def test_missing_owned_process_in_usage_retains_expansion_and_blocks_dispatch():
    budget, job, pool = make()
    job.actors = 0
    with budget.drawing():
        pass
    assert budget.snapshot()["uncertain"] == "ValueError"
    assert pool.lease.releases == 0
    with pytest.raises(ResourceBusy):
        with budget.drawing():
            pytest.fail("Unknown original job admitted work")


@pytest.mark.parametrize("value", [None, 0, -1, True, 101])
def test_null_or_replaced_job_is_never_queried_as_current_process_job(monkeypatch, value):
    job = object.__new__(frontdoor_limits.OwnedJob)
    job.value = value
    monkeypatch.setattr(frontdoor_limits, "_job_handle", 202)
    with pytest.raises(ValueError, match="Original nonzero"):
        job.handle()


def test_namespace_identity_fault_is_not_relabelled_as_capacity(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from autocad_mcp import lifetime, lifetime_leases

    def unavailable(*args, **kwargs):
        raise ValueError("Admission directory identity is unavailable")

    monkeypatch.setattr(lifetime_leases, "LifetimePool", unavailable)
    config = SimpleNamespace(
        state=tmp_path, execution_profile="offline", max_frontdoor_instances=20, max_server_instances=2
    )
    with pytest.raises(ValueError, match="identity is unavailable") as error:
        with lifetime.server_lifetime(config):
            pytest.fail("Unknown namespace admitted a frontend")
    assert not isinstance(error.value, ResourceBusy)
