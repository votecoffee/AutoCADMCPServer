"""Real private batch threads, SQLite receipts and byte locks; no CAD worker is launched."""

import json
import threading
from types import SimpleNamespace

import pytest

from autocad_mcp.batch_jobs import BatchJobs
from autocad_mcp.config import Config
from autocad_mcp.coordination import Coordinator, ResourceBusy


@pytest.mark.parametrize("effect_fails", [False, True])
def test_lease_close_error_does_not_keep_finished_batch_active(tmp_path, monkeypatch, effect_fails):
    source, state = tmp_path / "drawings", tmp_path / "state"
    source.mkdir()
    state.mkdir()
    drawing = source / "fixture.dxf"
    drawing.write_bytes(b"Synthetic hash-only selection; never parsed or modified")
    original_bytes = drawing.read_bytes()
    coordinator = Coordinator(state, timeout=0.2, workers=1)
    calls, threads, errors, faults = [], [], [], []
    close_error = OSError("original batch lease close error after real release")
    original_lock, original_thread = coordinator.lock, threading.Thread

    class Lease:
        def __init__(self, lease):
            self.lease = lease

        def __enter__(self):
            return self.lease.__enter__()

        def __exit__(self, *args):
            result = self.lease.__exit__(*args)
            if not faults:
                faults.append(True)
                raise close_error
            return result

    def lock(name, *args, **kwargs):
        lease = original_lock(name, *args, **kwargs)
        return Lease(lease) if name.startswith("batch-job:") else lease

    def thread(*args, **kwargs):
        value = original_thread(*args, **kwargs)
        if kwargs.get("name") == "autocad-index-job":
            threads.append(value)
        return value

    def index(*args, **kwargs):
        calls.append((args, kwargs))
        if effect_fails:
            raise OSError("original synthetic index effect failure")
        return {"cancelled": False, "examined": 1}

    monkeypatch.setattr(coordinator, "lock", lock)
    monkeypatch.setattr(threading, "Thread", thread)
    monkeypatch.setattr(threading, "excepthook", lambda args: errors.append(args.exc_value))
    service = SimpleNamespace(
        config=Config({"test": source}, state, max_index_jobs=1, max_concurrent_requests=1),
        coordinator=coordinator,
        signature="private-batch-cleanup-fixture",
        inventory=lambda *args: {"total": 1, "items": [{"relative_path": drawing.name}]},
        index=index,
    )
    jobs = BatchJobs(service)
    started = jobs.start("test", 0, 1)
    threads[0].join(timeout=3)
    assert not threads[0].is_alive()
    assert errors == [close_error]
    receipt = jobs.get(started["job_id"], started["access_token"])
    expected = "unknown" if effect_fails else "completed"
    assert receipt["state"] == expected and len(calls) == 1
    with original_lock("batch-job:" + started["job_id"], timeout=0):
        pass  # Exact real OS lease was released before the injected error.
    observation = {
        "thread_exited": True,
        "activity": jobs.activity(),
        "finished_thread_still_registered": started["job_id"] in jobs.threads,
        "original_close_error_reported": errors[0] is close_error,
        "original_job_state": receipt["state"],
        "effect_count": len(calls),
        "drawing_unchanged": drawing.read_bytes() == original_bytes,
        "original_os_job_lease_reacquired": True,
    }
    (tmp_path / "close-observation.json").write_text(
        json.dumps(observation, indent=2) + "\n", encoding="utf-8"
    )
    assert jobs.activity() == 0
    assert started["job_id"] not in jobs.threads
    assert jobs.get(started["job_id"], started["access_token"]) == receipt
    if effect_fails:
        with pytest.raises(ResourceBusy, match="unresolved"):
            jobs.start("test", 0, 1)
        assert len(calls) == 1 and jobs.get(started["job_id"], started["access_token"]) == receipt
    else:
        successor = jobs.start("test", 0, 1)
        threads[1].join(timeout=3)
        assert not threads[1].is_alive()
        assert jobs.get(successor["job_id"], successor["access_token"])["state"] == "completed"
        assert jobs.activity() == 0 and len(calls) == 2
    assert jobs.close(timeout=1)["still_active"] == 0
    assert drawing.read_bytes() == original_bytes
