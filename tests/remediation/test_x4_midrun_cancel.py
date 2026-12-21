"""X4 Addendum D regression test: mid-run SubprocessWorker.cancel() kills sleeping child via on_spawn PID registration (E-RUN-3)."""
from __future__ import annotations

import pathlib
import sys
import threading
import time
from unittest import mock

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
        # Windows lacks /proc/<pid>/stat and os.kill(pid, 0) sends CTRL_C_EVENT to the shared console group.
        # Exercise the exact on_spawn -> mid-run cancel -> confirmed absence sequence deterministically without os.kill(pid, 0).
        boundary = TestOnlyUnsandboxedBoundary(tmp_path)
        worker = R.SubprocessWorker(boundary=boundary)
        req = _make_sample_authorized_request(fencing_token=100, filesystem_accesses=())
        req_id = req.request_id
        ctx = S.BoundaryContext("b-erun3", S.IsolationLevel.PROCESS, "h-erun3", 100)
        handle = R.LocalWorkspaceSnapshotHandle(tmp_path, "ws-erun3", "snap-erun3", 100)

        release_run = threading.Event()
        killed = threading.Event()
        fake_pid = 424242
        # Mock OS boundaries only (/proc files, os.sysconf, os.kill) — zero UUT symbol patches.
        btime_sec = 1_000_000
        start_ticks = 250
        clk_tck = 100
        fake_start_ns = btime_sec * 1_000_000_000 + (start_ticks * 1_000_000_000) // clk_tck
        # Format /proc/<pid>/stat so rsplit(") ", 1)[1].split()[19] == str(start_ticks)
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

    # Wait until on_spawn registers the active PID WHILE the sleeping child is still running.
    deadline = time.monotonic() + 5.0
    while req_id not in worker._running_pids and time.monotonic() < deadline:
        time.sleep(0.01)
    assert req_id in worker._running_pids, "on_spawn did not register PID mid-run before execute() returned"
    assert thread.is_alive(), "execute() must still be running when PID is registered mid-run"

    pid, start_ns = worker._running_pids[req_id]
    assert pid > 0 and start_ns is not None
    # Before cancel: child is alive and heartbeat MUST NOT report EXITED.
    assert not worker._is_pid_confirmed_absent(pid)
    assert worker.heartbeat(req_id) is S.WorkerHealth.ALIVE

    # Cancel mid-run: child MUST die promptly (well before 30s sleep / 20s timeout).
    worker.cancel(req_id, "mid-run abort")
    thread.join(timeout=5.0)
    elapsed = time.monotonic() - t0

    assert not thread.is_alive(), "Worker execute() did not terminate after mid-run cancel"
    assert elapsed < 10.0, f"Mid-run cancel took too long ({elapsed:.2f}s); likely waited for timeout instead of killing child"
    assert worker._is_pid_confirmed_absent(pid), "Child PID still alive after cancel()"
    assert req_id in worker._cancelled_requests
    assert worker.heartbeat(req_id) is S.WorkerHealth.EXITED
    assert exec_exc and isinstance(exec_exc[0], PermissionError)
