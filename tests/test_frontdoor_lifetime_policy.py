"""Windows raw-lock interoperability and a bounded non-MCP process-lifetime fixture."""

import ctypes
import json
import os
import sys
import time
from ctypes import wintypes as w
from pathlib import Path

import pytest

from autocad_mcp.coordination import Coordinator, ResourceBusy
from autocad_mcp.lifetime_leases import LifetimePool

pytestmark = pytest.mark.skipif(os.name != "nt", reason="Windows raw byte locks and owned job policy")


def test_raw_pool_obeys_old_v1_byte_locks_and_keeps_empty_files(tmp_path):
    pool = LifetimePool(tmp_path)
    coordinator = Coordinator(tmp_path)
    with coordinator.pool("frontdoors:offline-v1", 1, timeout=0):
        with pytest.raises(ResourceBusy):
            pool.acquire("frontdoors:offline-v1", 1)
        second = pool.acquire("frontdoors:offline-v1", 20)
        assert second.slot == 1
        second.release()
    first = pool.acquire("frontdoors:offline-v1", 1)
    assert first.slot == 0
    first.api.checked(first.handle)  # Includes noninheritance readback.
    first.release()
    assert all(p.stat().st_size == 0 for p in (tmp_path / "locks").iterdir())


def test_raw_pool_rejects_replaced_namespace_before_open(tmp_path, monkeypatch):
    pool = LifetimePool(tmp_path)
    monkeypatch.setattr(pool, "_identity", lambda: (0, 0))
    with pytest.raises(ValueError, match="identity changed"):
        pool.acquire("frontdoors:offline-v1", 20)


def test_twenty_raw_admissions_refuse_twenty_first_and_preserve_old_v1_visibility(tmp_path):
    pool = LifetimePool(tmp_path)
    leases = [pool.acquire("frontdoors:offline-v1", 20) for _ in range(20)]
    try:
        assert [lease.slot for lease in leases] == list(range(20))
        with pytest.raises(ResourceBusy):
            pool.acquire("frontdoors:offline-v1", 20)
        with pytest.raises(ResourceBusy):
            with Coordinator(tmp_path).pool("frontdoors:offline-v1", 4, timeout=0):
                pytest.fail("Old v1 admission lost visibility")
        assert all(lease.state == "held" for lease in leases)
    finally:
        for lease in leases:
            lease.release()


BOOT = r"""
import gc,json,os,site,sys,time
from pathlib import Path
site.addsitedir(os.environ['AUTOCAD_TEST_SITE'])
sys.path.insert(0,os.environ['AUTOCAD_TEST_SOURCE'])
from autocad_mcp.config import Config
from autocad_mcp.coordination import Coordinator
from autocad_mcp.lifetime import server_lifetime
from autocad_mcp import frontdoor_limits
from autocad_mcp.owned_process import StreamProcessDriver
from universal_tools.resources import ResourceLedger
import win32job

base=Path(sys.argv[1]);drawings=base/'drawings';drawings.mkdir()
config=Config({'fixture':drawings},base/'state',max_frontdoor_instances=1,max_worker_processes=2)
coordinator=Coordinator(config.state,workers=2)
def save(name,value):
    (base/(name+'.json')).write_text(json.dumps(value,indent=2)+'\n',encoding='utf-8')
def wait(name):
    deadline=time.monotonic()+30
    while not (base/name).exists():
        if time.monotonic()>deadline:raise TimeoutError(name)
        time.sleep(.02)

driver=StreamProcessDriver()
with server_lifetime(config):
    original_job=frontdoor_limits._job_handle
    assert original_job and frontdoor_limits.OwnedJob(original_job).policy()==(4,128*1024*1024)
    with coordinator.worker(timeout=0):
        retained_heap=bytearray(144*1024*1024)
    status=frontdoor_limits.budget_status()
    assert status['tier']=='drawing' and status['expansion_reservation']=='held'
    save('high-memory',{'status':status,'job':original_job,'identity':driver.capture(os.getpid())})
    wait('free-memory')
    del retained_heap;gc.collect()
    status=frontdoor_limits.budget_status(reclaim=True)
    assert status['tier']=='metadata' and status['expansion_reservation']=='none'
    save('heap-demoted',{'status':status})

    owner=ResourceLedger(base/'child-registry',driver=driver).owner('harmless-policy-child')
    child=None
    try:
        with coordinator.worker(timeout=0):
            script="from pathlib import Path;import sys,time;p=Path(sys.argv[1]);p.with_suffix('.ready').write_text('ready');deadline=time.monotonic()+30\nwhile not p.exists():\n if time.monotonic()>deadline:raise TimeoutError('child release')\n time.sleep(.02)"
            child=owner.launch([sys._base_executable,'-B','-c',script,str(base/'child-release')],
                'Harmless live-child demotion refusal',allow_termination=True,max_processes=4)
            deadline=time.monotonic()+20
            while not (base/'child-release.ready').exists():
                assert time.monotonic()<deadline;time.sleep(.02)
        status=frontdoor_limits.budget_status(reclaim=True)
        assert status['tier']=='drawing' and status['expansion_reservation']=='held'
        save('live-child',{'status':status,'child_identity':child.group.identity})
        wait('release-child')
        (base/'child-release').touch()
        assert driver.kernel.WaitForSingleObject(child.group.info.process,5000)==0
        assert child.group.job is not None and int(child.group.job)>0
        deadline=time.monotonic()+5
        while win32job.QueryInformationJobObject(child.group.job,win32job.JobObjectBasicAccountingInformation)['ActiveProcesses']:
            assert time.monotonic()<deadline;time.sleep(.025)
        save('child-empty-before-close',{'original_process_signaled':True,'original_job_value':int(child.group.job),'active_processes':0})
        receipt=child.close();child=None
        status=frontdoor_limits.budget_status(reclaim=True)
        assert status['tier']=='metadata' and status['expansion_reservation']=='none'
        save('child-demoted',{'status':status,'receipt':receipt})
    finally:
        if child:child.close()
        owner.close()
save('context-ended',{'metadata_policy':frontdoor_limits.OwnedJob(original_job).policy(),
    'admission_closed':not frontdoor_limits.budget_status()['accepting_drawing'],'mcp_started':False})
gc.collect()
wait('exit-process')
"""


def wait_json(path, timeout=30):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            return json.loads(path.read_bytes())
        except (FileNotFoundError, json.JSONDecodeError):
            time.sleep(0.025)
    raise TimeoutError(f"Private fixture marker unavailable: {path.name}")


def test_kernel_policy_heap_children_and_frontdoor_lease_survive_context_exit(tmp_path):
    import win32job
    import win32process
    from universal_tools.resources import ResourceLedger

    from autocad_mcp.owned_process import StreamProcessDriver
    from autocad_mcp.worker_capture import Captures

    class Driver(StreamProcessDriver):
        def create_suspended(self, *args, **kwargs):
            group = super().create_suspended(*args, **kwargs)
            limits = win32job.QueryInformationJobObject(group.job, win32job.JobObjectExtendedLimitInformation)
            limits["BasicLimitInformation"]["LimitFlags"] |= win32job.JOB_OBJECT_LIMIT_JOB_MEMORY
            limits["JobMemoryLimit"] = 384 * 1024 * 1024
            win32job.SetInformationJobObject(group.job, win32job.JobObjectExtendedLimitInformation, limits)
            return group

    driver = Driver()
    owner = ResourceLedger(tmp_path / "observer-registry", driver=driver).owner("harmless-lifetime-observer")
    captures = Captures(65536).__enter__()
    stdin = open(os.devnull, "rb")
    launch = None
    handles, members, samples = {}, {}, []
    pool = None

    def sample():
        assert launch.group.job is not None and int(launch.group.job) == original_job and original_job > 0
        for identity in launch.group.identities():
            key = (identity["pid"], identity["created"])
            if key not in handles:
                handle = driver._open(identity["pid"])
                assert handle.identity == identity and win32job.IsProcessInJob(handle.handle, original_job)
                handles[key] = handle
                members[str(key)] = identity
        accounting = win32job.QueryInformationJobObject(
            launch.group.job, win32job.JobObjectBasicAccountingInformation
        )
        samples.append(
            {
                "actors": accounting["ActiveProcesses"],
                "members": len(handles),
                "private_commit_bytes": sum(
                    win32process.GetProcessMemoryInfo(h.handle)["PagefileUsage"]
                    for h in handles.values()
                    if h.alive()
                ),
            }
        )

    try:
        env = {
            **os.environ,
            "AUTOCAD_TEST_SITE": str(Path(sys.prefix) / "Lib/site-packages"),
            "AUTOCAD_TEST_SOURCE": str(Path(__file__).resolve().parents[1] / "src"),
        }
        launch = owner.launch(
            [sys._base_executable, "-B", "-X", "utf8", "-c", BOOT, str(tmp_path)],
            "Harmless raw lease and memory policy fixture",
            allow_termination=True,
            streams=(stdin, *captures.writers),
            env=env,
            max_processes=8,
        )
        original_job = int(launch.group.job)
        stdin.close()
        captures.close_parent_writers()
        high = wait_json(tmp_path / "high-memory.json")
        sample()
        assert high["status"]["tier"] == "drawing"
        pool = LifetimePool(tmp_path / "state")
        other = pool.acquire("frontdoor-memory:offline-v2", 2)
        with pytest.raises(ResourceBusy):
            pool.acquire("frontdoor-memory:offline-v2", 2)
        other.release()
        (tmp_path / "free-memory").touch()
        assert wait_json(tmp_path / "heap-demoted.json")["status"]["tier"] == "metadata"
        live = wait_json(tmp_path / "live-child.json")
        sample()
        assert live["status"]["tier"] == "drawing"
        assert len(handles) >= 3  # Serving Python, original indirect worker/helper actors.
        (tmp_path / "release-child").touch()
        assert wait_json(tmp_path / "child-demoted.json")["status"]["tier"] == "metadata"
        ended = wait_json(tmp_path / "context-ended.json")
        assert ended["admission_closed"] and ended["metadata_policy"] == [4, 128 * 1024 * 1024]
        assert driver.kernel.WaitForSingleObject(launch.group.info.process, 0) == 258
        # The original context and all Python lease references are gone, but the
        # SAME old-v1 byte remains locked until that original OS process exits.
        coordinator = Coordinator(tmp_path / "state")
        with pytest.raises(ResourceBusy):
            with coordinator.pool("frontdoors:offline-v1", 1, timeout=0):
                pytest.fail("Context exit released OS admission early")
        (tmp_path / "exit-process").touch()
        assert driver.kernel.WaitForSingleObject(launch.group.info.process, 5000) == 0
        code = w.DWORD()
        assert (
            driver.kernel.GetExitCodeProcess(launch.group.info.process, ctypes.byref(code))
            and code.value == 0
        )
        deadline = time.monotonic() + 5
        while True:
            sample()
            active = samples[-1]["actors"]
            if active == 0:
                break
            assert time.monotonic() < deadline
            time.sleep(0.025)
        assert all(not h.alive() for h in handles.values())
        limits = win32job.QueryInformationJobObject(
            launch.group.job, win32job.JobObjectExtendedLimitInformation
        )
        result = {
            "passed": True,
            "mcp_started": False,
            "native_or_drawing_work": False,
            "all_original_handles_signaled_before_cleanup": True,
            "active_before_cleanup": active,
            "original_job_value": original_job,
            "members": members,
            "samples": samples,
            "limits": limits,
            "peak_observed_actors": max(r["actors"] for r in samples),
            "configured_actor_limit": 8,
            "observer_measured_separately": True,
        }
        assert result["peak_observed_actors"] <= 8
        (tmp_path / "proof-before-cleanup.json").write_text(
            json.dumps(result, indent=2) + "\n", encoding="utf-8"
        )
        with coordinator.pool("frontdoors:offline-v1", 1, timeout=0):
            pass
        receipt = launch.close()
        launch = None
        (tmp_path / "observer-receipt.json").write_text(
            json.dumps(receipt, indent=2) + "\n", encoding="utf-8"
        )
    except BaseException as error:
        (tmp_path / "failure-before-safety.json").write_text(
            json.dumps({"error": repr(error), "samples": samples, "members": members}, indent=2) + "\n",
            encoding="utf-8",
        )
        raise
    finally:
        if launch is not None:
            launch.close()
        stdin.close()
        captures.finish()
        (tmp_path / "captures.json").write_text(
            json.dumps(
                {
                    "stdout": captures.buffers[0].value("utf-8", "replace"),
                    "stderr": captures.buffers[1].value("utf-8", "replace"),
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        for handle in handles.values():
            handle.close()
        owner.close()
