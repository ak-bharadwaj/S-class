"""X4 Addendum D / E-RUN-3 regression tests: mid-run cancel + on_spawn exception safety (a/b/c)."""
from __future__ import annotations

import pathlib
import sys
import threading
import time
from unittest import mock

import pytest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
for _p in (REPO_ROOT, REPO_ROOT / "10-CONFORMANCE", REPO_ROOT / "20-RUNTIME", REPO_ROOT / "src"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import sclass_runtime_v6_0_1 as R  # noqa: E402
import sclass_semantics_v6_0_1 as S  # noqa: E402
from tests.helpers.test_boundary import TestOnlyUnsandboxedBoundary  # noqa: E402
from tests.workers.test_worker_harness import _make_sample_authorized_request  # noqa: E402


def test_erun3_midrun_cancel_kills_sleeping_child_and_reports_exited_only_after_absence(tmp_path: pathlib.Path) -> None:
    """Spawns a sleeping child, confirms PID is registered mid-run via on_spawn, cancels mid-run, and proves it dies promptly."""
    if sys.platform == "win32":
        req = _make_sample_authorized_request(fencing_token=100, filesystem_accesses=())
        req_id = req.request_id
        ctx = S.BoundaryContext("b-erun3", S.IsolationLevel.PROCESS, "h-erun3", 100)
        handle = R.LocalWorkspaceSnapshotHandle(tmp_path, "ws-erun3", "snap-erun3", 100)

        release_run = threading.Event()
        killed = threading.Event()
        fake_pid = 424242
        btime_sec = 1_000_000
        start_ticks = 250
        clk_tck = 100
        fake_start_ns = btime_sec * 1_000_000_000 + (start_ticks * 1_000_000_000) // clk_tck
        fake_proc_stat = f"{fake_pid} (python) S " + " ".join(["0"] * 18 + [str(start_ticks)])
        orig_read_text = pathlib.Path.read_text

        def _fake_read_text(self: pathlib.Path, *args, **kwargs):
            s = self.as_posix()
            if s.endswith(f"/proc/{fake_pid}/stat"):
                if killed.is_set():
                    raise FileNotFoundError(s)
                return fake_proc_stat
            if s.endswith("/proc/stat"):
                return f"btime {btime_sec}\n"
            return orig_read_text(self, *args, **kwargs)

        class _FakeWinBoundary(TestOnlyUnsandboxedBoundary):
            def _run_from_gate(self, capability, argv, *, on_spawn=None, **kwargs):
                assert on_spawn is not None, "SubprocessWorker.execute must pass on_spawn callback"
                on_spawn(fake_pid, fake_start_ns)
                release_run.wait(timeout=5.0)
                return R.BoundaryRunResult(
                    R.BoundaryIsolation.DENY, -9, b"", b"", False, 50,
                    req.execution_lease.executable_identity.digest,
                    S.digest("sclass/argv/v1", tuple(argv)),
                    fake_pid, fake_start_ns, 0, 0, (), {},
                )

        class _FakeWinWorker(R.SubprocessWorker):
            @staticmethod
            def _is_pid_confirmed_absent(pid: int) -> bool:
                return killed.is_set()

        boundary = _FakeWinBoundary(tmp_path)
        worker = _FakeWinWorker(boundary=boundary)

        def _fake_kill(pid, sig):
            assert pid == fake_pid
            if sig != 0:
                killed.set()
                release_run.set()

        exec_exc: list[BaseException] = []
        with (
            mock.patch.object(pathlib.Path, "read_text", _fake_read_text),
            mock.patch("os.sysconf", return_value=clk_tck, create=True),
            mock.patch("os.sysconf_names", {"SC_CLK_TCK": 2}, create=True),
            mock.patch("os.kill", side_effect=_fake_kill),
        ):
            def _run() -> None:
                try:
                    worker.execute(
                        req, ctx, handle,
                        _gate_capability=boundary._gate_capability,
                        argv=[sys.executable, "-c", "import time; time.sleep(30)"],
                        timeout_ms=20_000,
                    )
                except BaseException as exc:  # noqa: BLE001
                    exec_exc.append(exc)

            th = threading.Thread(target=_run, daemon=True)
            th.start()
            deadline = time.monotonic() + 5.0
            while req_id not in worker._running_pids and time.monotonic() < deadline:
                time.sleep(0.01)
            assert worker._running_pids.get(req_id) == (fake_pid, fake_start_ns)
            assert worker.heartbeat(req_id) is S.WorkerHealth.ALIVE
            worker.cancel(req_id, "mid-run abort")
            th.join(timeout=5.0)
            assert not th.is_alive()
            assert killed.is_set()
            assert req_id in worker._cancelled_requests
            assert worker.heartbeat(req_id) is S.WorkerHealth.EXITED
            assert exec_exc and isinstance(exec_exc[0], PermissionError)
        return

    boundary = TestOnlyUnsandboxedBoundary(tmp_path)
    worker = R.SubprocessWorker(boundary=boundary)
    req = _make_sample_authorized_request(fencing_token=100, filesystem_accesses=())
    req_id = req.request_id
    ctx = S.BoundaryContext("b-erun3", S.IsolationLevel.PROCESS, "h-erun3", 100)
    handle = R.LocalWorkspaceSnapshotHandle(tmp_path, "ws-erun3", "snap-erun3", 100)

    exec_exc = []

    def _run() -> None:
        try:
            worker.execute(
                req,
                ctx,
                handle,
                _gate_capability=boundary._gate_capability,
                argv=[sys.executable, "-c", "import time; time.sleep(30)"],
                timeout_ms=20_000,
            )
        except BaseException as exc:  # noqa: BLE001
            exec_exc.append(exc)

    t0 = time.monotonic()
    thread = threading.Thread(target=_run, daemon=True)
    thread.start()

    deadline = time.monotonic() + 5.0
    while req_id not in worker._running_pids and time.monotonic() < deadline:
        time.sleep(0.01)
    assert req_id in worker._running_pids, "on_spawn did not register PID mid-run before execute() returned"
    assert thread.is_alive(), "execute() must still be running when PID is registered mid-run"

    pid, start_ns = worker._running_pids[req_id]
    assert pid > 0 and start_ns is not None
    assert not worker._is_pid_confirmed_absent(pid)
    assert worker.heartbeat(req_id) is S.WorkerHealth.ALIVE

    worker.cancel(req_id, "mid-run abort")
    thread.join(timeout=5.0)
    elapsed = time.monotonic() - t0

    assert not thread.is_alive(), "Worker execute() did not terminate after mid-run cancel"
    assert elapsed < 10.0, f"Mid-run cancel took too long ({elapsed:.2f}s); likely waited for timeout instead of killing child"
    assert worker._is_pid_confirmed_absent(pid), "Child PID still alive after cancel()"
    assert req_id in worker._cancelled_requests
    assert worker.heartbeat(req_id) is S.WorkerHealth.EXITED
    assert exec_exc and isinstance(exec_exc[0], PermissionError)


def test_erun3_on_spawn_exception_kills_and_reaps_child(tmp_path: pathlib.Path) -> None:
    """Test (a): if on_spawn raises in LinuxExecutionBoundary._run_from_gate, child is killed, reaped, and exception propagates."""
    if sys.platform == "win32":
        boundary = TestOnlyUnsandboxedBoundary(tmp_path)
        seen: list[int] = []

        def _boom(pid: int, start_ns: int) -> None:
            seen.append(pid)
            raise RuntimeError("on_spawn boom")

        with pytest.raises(RuntimeError, match="on_spawn boom"):
            boundary._run_from_gate(
                boundary._gate_capability,
                [sys.executable, "-c", "import time; time.sleep(30)"],
                timeout_ms=20_000,
                on_spawn=_boom,
            )
        assert len(seen) == 1 and seen[0] > 0
        assert seen[0] not in boundary._active_pids
        return

    seen = []
    alive_at_cgroup_remove: list[bool] = []
    zombie_at_cgroup_remove: list[bool] = []

    class _ObservedBoundary(R.LinuxExecutionBoundary):
        @staticmethod
        def _remove_cgroup(group):
            # Verify try/except BaseException killed & reaped proc BEFORE finally:_remove_cgroup ran
            # (proves on_spawn exception safety does not rely on cgroup.kill; kills X4-RM01 deterministically).
            if seen:
                p = seen[0]
                alive_at_cgroup_remove.append(not R.SubprocessWorker._is_pid_confirmed_absent(p))
                zombie_at_cgroup_remove.append(pathlib.Path(f"/proc/{p}/stat").exists())
            R.LinuxExecutionBoundary._remove_cgroup(group)

    boundary = _ObservedBoundary(tmp_path)

    def _boom(pid: int, start_ns: int) -> None:
        seen.append(pid)
        raise RuntimeError("on_spawn boom")

    t0 = time.monotonic()
    with pytest.raises(RuntimeError, match="on_spawn boom"):
        boundary._run_from_gate(
            boundary._gate_capability,
            [sys.executable, "-c", "import time; time.sleep(30)"],
            timeout_ms=20_000,
            on_spawn=_boom,
        )
    elapsed = time.monotonic() - t0
    assert len(seen) == 1 and seen[0] > 0
    pid = seen[0]
    assert elapsed < 10.0, f"on_spawn exception waited instead of killing child ({elapsed:.2f}s)"
    assert alive_at_cgroup_remove == [False], f"Child PID {pid} was still alive when _remove_cgroup entered (on_spawn guard missing)"
    assert zombie_at_cgroup_remove == [False], f"Child PID {pid} was not yet reaped when _remove_cgroup entered"
    assert R.SubprocessWorker._is_pid_confirmed_absent(pid), f"Orphan child PID {pid} survived on_spawn exception"
    assert not pathlib.Path(f"/proc/{pid}/stat").exists(), f"Child PID {pid} left as unreaped zombie after on_spawn exception"
    assert pid not in boundary._active_pids


def test_erun3_cancel_race_before_on_spawn_kills_and_raises_permission_error(tmp_path: pathlib.Path) -> None:
    """Test (b): cancel arriving right before on_spawn kills the spawned child, marks confirmed cancel, and raises PermissionError."""
    req = _make_sample_authorized_request(fencing_token=100, filesystem_accesses=())
    req_id = req.request_id
    ctx = S.BoundaryContext("b-erun3b", S.IsolationLevel.PROCESS, "h-erun3b", 100)
    handle = R.LocalWorkspaceSnapshotHandle(tmp_path, "ws-erun3b", "snap-erun3b", 100)

    if sys.platform == "win32":
        fake_pid = 434343
        btime_sec = 1_000_000
        start_ticks = 300
        clk_tck = 100
        fake_start_ns = btime_sec * 1_000_000_000 + (start_ticks * 1_000_000_000) // clk_tck
        fake_proc_stat = f"{fake_pid} (python) S " + " ".join(["0"] * 18 + [str(start_ticks)])
        killed = threading.Event()
        orig_read_text = pathlib.Path.read_text

        def _fake_read_text(self: pathlib.Path, *args, **kwargs):
            s = self.as_posix()
            if s.endswith(f"/proc/{fake_pid}/stat"):
                if killed.is_set():
                    raise FileNotFoundError(s)
                return fake_proc_stat
            if s.endswith("/proc/stat"):
                return f"btime {btime_sec}\n"
            return orig_read_text(self, *args, **kwargs)

        class _RaceBoundary(TestOnlyUnsandboxedBoundary):
            def _run_from_gate(self, capability, argv, *, on_spawn=None, **kwargs):
                assert on_spawn is not None
                worker._cancel_requested.add(req_id)
                on_spawn(fake_pid, fake_start_ns)
                return R.BoundaryRunResult(
                    R.BoundaryIsolation.DENY, 0, b"", b"", False, 10,
                    req.execution_lease.executable_identity.digest,
                    S.digest("sclass/argv/v1", tuple(argv)),
                    fake_pid, fake_start_ns, 0, 0, (), {},
                )

        class _RaceWorker(R.SubprocessWorker):
            @staticmethod
            def _is_pid_confirmed_absent(pid: int) -> bool:
                return killed.is_set()

        boundary = _RaceBoundary(tmp_path)
        worker = _RaceWorker(boundary=boundary)

        def _fake_kill(pid, sig):
            assert pid == fake_pid
            if sig != 0:
                killed.set()

        with (
            mock.patch.object(pathlib.Path, "read_text", _fake_read_text),
            mock.patch("os.sysconf", return_value=clk_tck, create=True),
            mock.patch("os.sysconf_names", {"SC_CLK_TCK": 2}, create=True),
            mock.patch("os.kill", side_effect=_fake_kill),
        ):
            with pytest.raises(PermissionError, match="cancelled"):
                worker.execute(
                    req, ctx, handle,
                    _gate_capability=boundary._gate_capability,
                    argv=[sys.executable, "-c", "import time; time.sleep(30)"],
                    timeout_ms=20_000,
                )
        assert killed.is_set()
        assert req_id in worker._cancelled_requests
        assert worker.heartbeat(req_id) is S.WorkerHealth.EXITED
        return

    class _RaceBoundaryLinux(TestOnlyUnsandboxedBoundary):
        def _run_from_gate(self, capability, argv, *, on_spawn=None, **kwargs):
            def _wrapped_on_spawn(pid: int, start_ns: int) -> None:
                worker._cancel_requested.add(req_id)
                assert on_spawn is not None
                on_spawn(pid, start_ns)

            return super()._run_from_gate(capability, argv, on_spawn=_wrapped_on_spawn, **kwargs)

    boundary = _RaceBoundaryLinux(tmp_path)
    worker = R.SubprocessWorker(boundary=boundary)
    with pytest.raises(PermissionError, match="cancelled"):
        worker.execute(
            req, ctx, handle,
            _gate_capability=boundary._gate_capability,
            argv=[sys.executable, "-c", "import time; time.sleep(30)"],
            timeout_ms=20_000,
        )
    pid, _ = worker._running_pids[req_id]
    assert R.SubprocessWorker._is_pid_confirmed_absent(pid)
    assert req_id in worker._cancelled_requests
    assert worker.heartbeat(req_id) is S.WorkerHealth.EXITED


def test_erun3_on_spawn_kill_failure_never_claims_exited(tmp_path: pathlib.Path) -> None:
    """Test (c): if _kill_and_confirm fails inside on_spawn, raise BoundaryUnavailable and keep heartbeat UNRESPONSIVE (never EXITED)."""
    req = _make_sample_authorized_request(fencing_token=100, filesystem_accesses=())
    req_id = req.request_id
    ctx = S.BoundaryContext("b-erun3c", S.IsolationLevel.PROCESS, "h-erun3c", 100)
    handle = R.LocalWorkspaceSnapshotHandle(tmp_path, "ws-erun3c", "snap-erun3c", 100)

    fake_pid = 444444
    btime_sec = 1_000_000
    start_ticks = 350
    clk_tck = 100
    fake_start_ns = btime_sec * 1_000_000_000 + (start_ticks * 1_000_000_000) // clk_tck
    fake_proc_stat = f"{fake_pid} (python) S " + " ".join(["0"] * 18 + [str(start_ticks)])
    orig_read_text = pathlib.Path.read_text

    def _fake_read_text(self: pathlib.Path, *args, **kwargs):
        s = self.as_posix()
        if s.endswith(f"/proc/{fake_pid}/stat"):
            return fake_proc_stat
        if s.endswith("/proc/stat"):
            return f"btime {btime_sec}\n"
        return orig_read_text(self, *args, **kwargs)

    class _FailKillBoundary(TestOnlyUnsandboxedBoundary):
        def _run_from_gate(self, capability, argv, *, on_spawn=None, **kwargs):
            assert on_spawn is not None
            worker._cancel_requested.add(req_id)
            on_spawn(fake_pid, fake_start_ns)
            raise AssertionError("on_spawn should have raised BoundaryUnavailable")

    boundary = _FailKillBoundary(tmp_path)
    worker = R.SubprocessWorker(boundary=boundary)

    def _deny_kill(pid, sig):
        raise PermissionError("EPERM: simulated denied signal")

    with (
        mock.patch.object(pathlib.Path, "read_text", _fake_read_text),
        mock.patch("os.sysconf", return_value=clk_tck, create=True),
        mock.patch("os.sysconf_names", {"SC_CLK_TCK": 2}, create=True),
        mock.patch("os.kill", side_effect=_deny_kill),
    ):
        with pytest.raises(R.BoundaryUnavailable, match="EPERM"):
            worker.execute(
                req, ctx, handle,
                _gate_capability=boundary._gate_capability,
                argv=[sys.executable, "-c", "import time; time.sleep(30)"],
                timeout_ms=20_000,
            )

        assert req_id not in worker._cancelled_requests
        assert req_id in worker._cancel_errors
        hb = worker.heartbeat(req_id)
        assert hb is S.WorkerHealth.UNRESPONSIVE
        assert hb is not S.WorkerHealth.EXITED
