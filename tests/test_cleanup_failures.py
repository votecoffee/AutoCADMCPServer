"""Independent private-helper cleanup survives faults; no native/user process is targeted."""

import json
import os
import sys
from types import SimpleNamespace

import pytest

from autocad_mcp import owned_process
from autocad_mcp.owned_resources import OwnedResources
from autocad_mcp.resource_ledger import ResourceLedger
from autocad_mcp.worker_capture import Captures


def error_chain(error):
    result, seen = [], set()
    while error is not None and id(error) not in seen:
        seen.add(id(error))
        result.append(str(error))
        error = error.__context__
    return result


@pytest.mark.parametrize("failure", ["writer0", "join0", "incoming", "reader0"])
def test_capture_fault_attempts_every_independent_close_once(failure):
    events = []

    def action(name):
        events.append(name)
        if name == failure:
            raise OSError("original " + name)

    capture = Captures(16)
    capture.incoming = SimpleNamespace(close=lambda: action("incoming"))
    capture.writers = [SimpleNamespace(close=lambda i=i: action(f"writer{i}")) for i in range(2)]
    capture.readers = [SimpleNamespace(close=lambda i=i: action(f"reader{i}")) for i in range(2)]
    capture.threads = [
        SimpleNamespace(join=lambda timeout, i=i: action(f"join{i}"), is_alive=lambda: False)
        for i in range(2)
    ]
    with pytest.raises(OSError, match="original " + failure) as first:
        capture.finish()
    assert set(events) == {"writer0", "writer1", "join0", "join1", "incoming", "reader0", "reader1"}
    before = list(events)
    with pytest.raises(OSError) as repeated:
        capture.finish()
    assert repeated.value is first.value and events == before


@pytest.mark.parametrize("failure", ["observation", "job", "thread", "all"])
def test_private_group_close_fault_does_not_skip_other_original_handles(failure):
    events = []

    def observe(handle, timeout):
        events.append("observation")
        if failure in {"observation", "all"}:
            raise OSError("original observation")
        return 258

    def close_job():
        events.append("job")
        if failure in {"job", "all"}:
            raise OSError("original job")

    def close_handle(handle):
        name = "thread" if handle == 2 else "process"
        events.append(name)
        if failure in {name, "all"}:
            raise OSError("original " + name)
        return True

    driver = SimpleNamespace(
        capture_handle=lambda handle, pid: {"pid": pid},
        kernel=SimpleNamespace(WaitForSingleObject=observe, CloseHandle=close_handle),
    )
    # The fallback runs the old exact selected composition as a failing control.
    group_type = getattr(owned_process, "StreamContainedProcess", owned_process.ContainedProcess)
    group = group_type(driver, SimpleNamespace(Close=close_job), SimpleNamespace(process=1, thread=2, pid=3))
    with pytest.raises(OSError, match="original " + ("process" if failure == "all" else failure)) as first:
        group.close()
    assert events == ["observation", "job", "thread", "process"]
    if failure == "all":
        assert set(error_chain(first.value)) == {
            "original observation",
            "original job",
            "original thread",
            "original process",
        }
    before = list(events)
    if failure == "observation":
        group.close()
        assert events == before
    else:
        with pytest.raises(OSError):
            group.close()
        pending = ["observation", "job", "thread", "process"] if failure == "all" else [failure]
        assert events == before + pending
    assert group._close_error is first.value


@pytest.mark.skipif(os.name != "nt", reason="Exact retained Windows process/job handles")
def test_writer_close_fault_stops_real_private_tree_and_admits_one_slot_successor(tmp_path, monkeypatch):
    import win32api
    import win32event
    import win32job

    resources = OwnedResources(
        ledger=ResourceLedger(
            tmp_path / "registry", driver=owned_process.StreamProcessDriver(), max_active_per_app=1
        )
    )
    monkeypatch.setattr(owned_process, "owned_resources", resources)
    monkeypatch.delenv(owned_process.TREE_ENV, raising=False)
    original_launch, original_close = resources.launch_worker, Captures.close_parent_writers
    captured, injected = [], []

    def launch(*args, **kwargs):
        value = original_launch(*args, **kwargs)
        if not captured:
            current = win32api.GetCurrentProcess()
            process = win32api.DuplicateHandle(current, value.group.info.process, current, 0, False, 2)
            job = win32api.DuplicateHandle(current, value.group.job, current, 0, False, 2)
            assert value.group.driver.capture_handle(int(process), value.pid) == value.group.identity
            captured.append((value, process, job))
        return value

    def close_once(capture):
        original_close(capture)
        if not injected:
            injected.append(True)
            raise OSError("original parent writer close")

    monkeypatch.setattr(resources, "launch_worker", launch)
    monkeypatch.setattr(Captures, "close_parent_writers", close_once)
    result = {}
    try:
        with pytest.raises(Exception) as failure:
            owned_process.run_owned([sys.executable, "-B", "-c", "import time;time.sleep(45)"], timeout=15)
        value, process, job = captured[0]
        record = resources.ledger.get(value.launch.resource_id)
        stopped = win32event.WaitForSingleObject(process, 0) == 0
        try:
            successor = owned_process.run_owned(
                [sys.executable, "-B", "-c", "print('SUCCESSOR')"], timeout=10, encoding="utf-8"
            )
            admitted = successor.returncode == 0 and successor.stdout.strip() == "SUCCESSOR"
        except Exception as error:
            admitted = False
            result["successor_error"] = repr(error)
        result.update(
            original_error_chain=error_chain(failure.value),
            exact_original_process_exited_before_outer_cleanup=stopped,
            original_job_empty_before_outer_cleanup=win32job.QueryInformationJobObject(
                job, win32job.JobObjectBasicAccountingInformation
            )["ActiveProcesses"]
            == 0,
            receipt=record.receipt.model_dump() if record.receipt else None,
            state=record.state,
            one_slot_successor_admitted=admitted,
            identity=value.group.identity,
        )
        (tmp_path / "fault-observation.json").write_text(
            json.dumps(result, indent=2) + "\n", encoding="utf-8"
        )
        assert any("original parent writer close" in message for message in result["original_error_chain"])
        assert stopped and result["original_job_empty_before_outer_cleanup"]
        assert record.receipt.outcome == "terminated" and admitted
    finally:
        # Only the exact fixture-owned group may be stopped by this outer safety cleanup.
        resources.close()
        if captured:
            _, process, job = captured[0]
            result["original_process_exited_after_outer_cleanup"] = (
                win32event.WaitForSingleObject(process, 5000) == 0
            )
            result["original_job_empty_after_outer_cleanup"] = (
                win32job.QueryInformationJobObject(job, win32job.JobObjectBasicAccountingInformation)[
                    "ActiveProcesses"
                ]
                == 0
            )
            (tmp_path / "fault-final.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
            try:
                assert (
                    result["original_process_exited_after_outer_cleanup"]
                    and result["original_job_empty_after_outer_cleanup"]
                )
            finally:
                process.Close()
                job.Close()
