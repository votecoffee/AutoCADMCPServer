"""Original-handle completion is independent of durable cleanup dispatch."""

import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from types import SimpleNamespace

import pytest

from autocad_mcp.owned_process import StreamContainedProcess, StreamProcessDriver
from autocad_mcp.owned_resources import OwnedResources
from autocad_mcp.resource_ledger import ResourceLedger
from tests.test_owned_resources import Driver


def fixture(tmp_path, failure="job", *, uncertain=False):
    driver, groups, jobs, events, closed = Driver(), [], [], [], set()
    original = OSError("Original retained " + failure + " handle close failed before close")
    faults = []

    def create(argv, **options):
        pid = 9100000 + len(groups)
        identity = driver.identity(pid, 3000 + len(groups))
        driver.processes[pid] = identity

        class Job:
            closed = False
            attempts = 0

            def Close(self):
                self.attempts += 1
                if failure == "job" and not faults:
                    faults.append(True)
                    raise original
                self.closed = True
                driver.processes.pop(pid, None)

        def close_handle(handle):
            name = "thread" if handle == 702 else "process"
            events.append(("close_attempt", handle))
            if failure == name and not faults:
                faults.append(True)
                raise original
            assert handle not in closed, "A successfully closed original handle was replayed"
            closed.add(handle)
            return True

        driver.capture_handle = lambda handle, pid: identity
        driver.kernel = SimpleNamespace(
            WaitForSingleObject=lambda *args: 258 if pid in driver.processes else 0,
            GetExitCodeProcess=lambda handle, code: setattr(code._obj, "value", 0) or True,
            CloseHandle=close_handle,
        )
        job = Job()
        group = StreamContainedProcess(driver, job, SimpleNamespace(pid=pid, thread=702, process=701))
        group.resume = lambda: None
        group.identities = lambda: [identity] if pid in driver.processes else []

        def stop():
            events.append(("stop", pid))
            if uncertain:
                raise OSError("Original unverified synthetic tree stop")
            driver.processes.pop(pid, None)

        group.stop = stop
        groups.append(group)
        jobs.append(job)
        return group

    driver.create_suspended = create
    resources = OwnedResources(
        ledger=ResourceLedger(tmp_path / "registry", driver=driver, max_active_per_app=1)
    )
    return resources, groups, jobs, events, closed, original


@pytest.mark.parametrize("failure", ["job", "thread", "process"])
def test_owner_explicit_close_finishes_only_failed_original_handles(tmp_path, failure):
    resources, groups, jobs, events, closed, original = fixture(tmp_path, failure)
    launch = resources.launch_worker(["synthetic"], (), "unit")
    with pytest.raises(OSError) as first:
        launch.close()
    assert first.value is original
    record = resources.ledger.get(launch.launch.resource_id)
    receipt = record.model_dump(mode="json")
    group = groups[0]
    observation = dict(
        retained_in_app_owner=launch.launch.resource_id in resources.launches,
        retained_failed_job=group.job is jobs[0] if failure == "job" else None,
        retained_failed_process=group.info.process == 701 if failure == "process" else None,
        retained_failed_thread=group.info.thread == 702 if failure == "thread" else None,
        job_close_attempts=jobs[0].attempts,
        cleanup_outcome=record.receipt.outcome,
        original_error_retained=group._close_error is original,
    )
    (tmp_path / "first-close.json").write_text(json.dumps(observation, indent=2) + "\n", encoding="utf-8")
    assert observation["retained_in_app_owner"]
    assert all(
        value
        for key, value in observation.items()
        if key.startswith("retained_failed_") and value is not None
    )
    assert record.receipt.outcome == "terminated"
    assert jobs[0].attempts == 1  # No immediate retry inside the failed first close.
    resources.close()
    assert (
        group.handles_closed
        and group.job is None
        and group.info.process is None
        and group.info.thread is None
    )
    assert resources.ledger.get(record.resource_id).model_dump(mode="json") == receipt
    assert group._close_error is original and record.resource_id not in resources.launches
    after = (list(events), jobs[0].attempts)
    resources.close()
    assert (events, jobs[0].attempts) == after
    assert sum(event[0] == "stop" for event in events) == 1
    assert closed == {701, 702}


def test_unknown_receipt_remains_blocked_after_original_handle_completion(tmp_path):
    resources, groups, jobs, events, _, original = fixture(tmp_path, uncertain=True)
    launch = resources.launch_worker(["synthetic"], (), "unit")
    with pytest.raises(OSError) as first:
        launch.close()
    assert first.value is original and launch.launch.resource_id in resources.launches
    record = resources.ledger.get(launch.launch.resource_id)
    original_record = record.model_dump(mode="json")
    assert record.state == "uncertain" and record.receipt.outcome == "uncertain"
    with pytest.raises(RuntimeError, match="uncertain"):
        launch.close()
    assert groups[0].handles_closed and jobs[0].closed and groups[0]._close_error is original
    assert resources.ledger.get(record.resource_id).model_dump(mode="json") == original_record
    assert sum(event[0] == "stop" for event in events) == 1
    with pytest.raises(ValueError, match="limit"):
        resources.launch_worker(["synthetic"], (), "blocked")
    resources.close()
    assert resources.ledger.get(record.resource_id).model_dump(mode="json") == original_record


def test_concurrent_explicit_closes_serialize_handle_completion_without_cleanup_replay(tmp_path):
    resources, groups, jobs, events, _, original = fixture(tmp_path)
    launch = resources.launch_worker(["synthetic"], (), "unit")

    def close():
        try:
            return launch.close()
        except OSError as error:
            return error

    with ThreadPoolExecutor(4) as pool:
        outcomes = list(pool.map(lambda _: close(), range(4)))
    assert sum(value is original for value in outcomes) == 1
    assert sum(isinstance(value, dict) and value["outcome"] == "terminated" for value in outcomes) == 3
    assert jobs[0].attempts == 2 and groups[0].handles_closed
    assert sum(event[0] == "stop" for event in events) == 1


@pytest.mark.skipif(os.name != "nt", reason="Protected original Win32 job/process handles")
@pytest.mark.parametrize("failure", ["job", "process"])
def test_real_protected_handle_is_retained_until_explicit_owner_close(tmp_path, failure):
    import win32api
    import win32event
    import win32job

    driver = StreamProcessDriver()
    resources = OwnedResources(ledger=ResourceLedger(tmp_path / "registry", driver=driver))
    launch = process = job = original_job = None
    protected, protection_removed = None, False
    with ExitStack() as streams:
        private = [streams.enter_context(open(os.devnull, mode)) for mode in ["rb", "wb", "wb"]]
        try:
            launch = resources.launch_worker(
                [sys.executable, "-B", "-c", "import time;time.sleep(60)"], private, "handle-control"
            )
            group = launch.group
            original_job, original_job_value = group.job, int(group.job)
            protected = original_job_value if failure == "job" else group.info.process
            current = win32api.GetCurrentProcess()
            process = win32api.DuplicateHandle(current, group.info.process, current, 0, False, 2)
            job = win32api.DuplicateHandle(current, group.job, current, 0, False, 2)
            assert driver.capture_handle(int(process), launch.pid) == group.identity
            win32api.SetHandleInformation(protected, 2, 2)
            with pytest.raises(Exception) as first:
                launch.close()
            record = resources.ledger.get(launch.launch.resource_id)
            original_record = record.model_dump(mode="json")
            assert record.receipt.outcome == "terminated"
            assert win32event.WaitForSingleObject(process, 5000) == 0
            assert (
                win32job.QueryInformationJobObject(job, win32job.JobObjectBasicAccountingInformation)[
                    "ActiveProcesses"
                ]
                == 0
            )
            assert win32api.GetHandleInformation(protected) & 2
            (tmp_path / "real-first-close.json").write_text(
                json.dumps(
                    dict(
                        kind=failure,
                        original_error=repr(first.value),
                        original_identity=group.identity,
                        app_retains_launch=record.resource_id in resources.launches,
                        job_reference=str(group.job),
                        process_reference=group.info.process,
                        protected_raw_handle=protected,
                        process_exited_before_completion=True,
                        job_empty_before_completion=True,
                    ),
                    indent=2,
                )
                + "\n",
                encoding="utf-8",
            )
            assert record.resource_id in resources.launches
            assert (int(group.job) == protected) if failure == "job" else (group.info.process == protected)
            win32api.SetHandleInformation(protected, 2, 0)
            protection_removed = True
            resources.close()
            assert group.handles_closed and record.resource_id not in resources.launches
            assert resources.ledger.get(record.resource_id).model_dump(mode="json") == original_record
            assert group._close_error is first.value
            resources.close()
            assert win32event.WaitForSingleObject(process, 0) == 0
            assert (
                win32job.QueryInformationJobObject(job, win32job.JobObjectBasicAccountingInformation)[
                    "ActiveProcesses"
                ]
                == 0
            )
        finally:
            if protected is not None and not protection_removed:
                win32api.SetHandleInformation(protected, 2, 0)
            resources.close()
            if launch is not None and not hasattr(launch.group, "handles_closed"):
                # Old selected adapter lost this still-protected original reference.
                # Fixture-only cleanup uses that exact creation value, never a PID.
                if failure == "job" and int(original_job):
                    original_job.Detach()
                assert driver.kernel.CloseHandle(protected)
            if process is not None:
                assert win32event.WaitForSingleObject(process, 5000) == 0
                process.Close()
            if job is not None:
                job.Close()
