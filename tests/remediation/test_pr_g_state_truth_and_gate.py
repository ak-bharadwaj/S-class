"""PR-G Regression Tests: G1, B6-01, public client bypass, MF-03b/c, AST guard, and STATE-TRUTH-AUDIT.csv."""
from __future__ import annotations

import os
import pathlib
import shutil
import signal
import subprocess
import sys
import tempfile

import pytest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
for _p in (REPO_ROOT, REPO_ROOT / "10-CONFORMANCE", REPO_ROOT / "20-RUNTIME", REPO_ROOT / "src", REPO_ROOT / "tools"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import sclass_runtime_v6_0_1 as R  # noqa: E402
import sclass_semantics_v6_0_1 as S  # noqa: E402
from sclass.client import SClassClient  # noqa: E402
from sclass.reference_impl.gate import ReferenceExecutionGate  # noqa: E402
from sclass.reference_impl.worker import ReferenceWorker  # noqa: E402
from sclass.workers.harness import (  # noqa: E402
    GuardedSubprocessWorker,
    PatchAgentWorker,
    WorkerLifecycleState,
)
from sclass.workspace.worktrees import WorktreeManager  # noqa: E402
from tests.helpers.client_helpers import submit_signed_test_intent  # noqa: E402
from tests.workers.test_worker_harness import _make_sample_authorized_request  # noqa: E402
from tools.audit_state_truth import verify_state_truth_audit  # noqa: E402
from tools.closure.audit_bypass_symbols import audit_bypass_symbols  # noqa: E402


def test_b601_direct_patch_agent_worker_bypass_rejected(tmp_path: pathlib.Path) -> None:
    """B6-01 Check 1: PatchAgentWorker refuses direct execution without ExecutionGate capability."""
    b = R.LinuxExecutionBoundary(tmp_path)
    w = PatchAgentWorker(boundary=b)
    w.stage_file_mutation("d.py", "x = 1\n")
    req = _make_sample_authorized_request(
        fencing_token=100,
        filesystem_accesses=(S.FsAccess("d.py", S.FsMode.WRITE),),
    )
    ctx = S.BoundaryContext("b1", S.IsolationLevel.PROCESS, "h1", 100)
    h = R.LocalWorkspaceSnapshotHandle(tmp_path, "ws1", "snap-1", 100)
    with pytest.raises(PermissionError, match="authentic ExecutionGate capability"):
        w.execute_with_lifecycle(
            req,
            ctx,
            h,
            argv=[sys.executable, "-c", "print('DIRECT_BYPASS_OK')"],
            allow_write=True,
            write_paths=("d.py",),
        )
    assert not (tmp_path / "d.py").exists()


def test_b601_patch_agent_worker_forged_capability_rolls_back_writes(tmp_path: pathlib.Path) -> None:
    """B6-01 Check 1b: Forged object() capability is rejected by kernel worker and rolls back disk writes."""
    b = R.LinuxExecutionBoundary(tmp_path)
    w = PatchAgentWorker(boundary=b)
    w.stage_file_mutation("forged.py", "x = 99\n")
    req = _make_sample_authorized_request(
        fencing_token=100,
        filesystem_accesses=(S.FsAccess("forged.py", S.FsMode.WRITE),),
    )
    ctx = S.BoundaryContext("b1", S.IsolationLevel.PROCESS, "h1", 100)
    h = R.LocalWorkspaceSnapshotHandle(tmp_path, "ws1", "snap-1", 100)
    with pytest.raises(PermissionError, match="gate capability"):
        w.execute(
            req,
            ctx,
            h,
            _gate_capability=object(),
            argv=[sys.executable, "-c", "print('FORGED')"],
            allow_write=True,
            write_paths=("forged.py",),
        )
    assert not (tmp_path / "forged.py").exists()


def test_b601_client_run_autonomous_cycle_rejects_forged_request(tmp_path: pathlib.Path) -> None:
    """B6-01 Check 2: SClassClient.run_autonomous_cycle routes through ExecutionGate.execute() and rejects forged requests."""
    b = R.LinuxExecutionBoundary(tmp_path)
    client = SClassClient.connect(str(tmp_path / "sc.sqlite"))
    try:
        submit_signed_test_intent(client, "implement app.py", workspace_id="ws1")
        awr = _make_sample_authorized_request(
            fencing_token=100,
            filesystem_accesses=(S.FsAccess("app.py", S.FsMode.WRITE),),
        )
        with pytest.raises(PermissionError, match="WorkerContract|ExecutionGate"):
            client.run_autonomous_cycle(
                workspace_id="ws1",
                workspace_dir=str(tmp_path),
                boundary=b,
                state_binding=awr.proposal.state_binding,
                request_content_digest=awr.state_binding_digest,
                context_digest=awr.state_binding_digest,
                authorized_request=awr,
                patch_generator=lambda _1, _2: {"app.py": "x = 42\n"},
            )
        assert not (tmp_path / "app.py").exists()
    finally:
        client.close()


def test_b601_reference_gate_execute_worker_with_gate_enforces_preflight(tmp_path: pathlib.Path) -> None:
    """B6-01: ReferenceExecutionGate.execute_worker_with_gate routes through ExecutionGate.execute() preflight."""
    b = R.LinuxExecutionBoundary(tmp_path)
    client = SClassClient.connect(str(tmp_path / "rg.sqlite"))
    try:
        gate = ReferenceExecutionGate(b, client.control_plane)
        w = PatchAgentWorker(boundary=b)
        w.stage_file_mutation("bypass.py", "x = 1\n")
        awr = _make_sample_authorized_request(
            fencing_token=100,
            filesystem_accesses=(S.FsAccess("bypass.py", S.FsMode.WRITE),),
        )
        ctx = S.BoundaryContext("b1", S.IsolationLevel.PROCESS, "h1", 100)
        h = R.LocalWorkspaceSnapshotHandle(tmp_path, "ws1", "snap-1", 100)
        with pytest.raises(PermissionError, match="WorkerContract|ExecutionGate"):
            gate.execute_worker_with_gate(
                w,
                awr,
                ctx,
                h,
                argv=[sys.executable, "-c", "print('NO')"],
                write_paths=("bypass.py",),
            )
        assert not (tmp_path / "bypass.py").exists()
    finally:
        client.close()


def test_g1_harness_cancel_kill_failure_stays_non_terminal_and_unresponsive(tmp_path: pathlib.Path) -> None:
    """G1: Failing boundary.kill MUST NOT transition WorkerHarness to CANCELLED or heartbeat EXITED."""

    class FailingKillBoundary(R.LinuxExecutionBoundary):
        def kill(self, ctx: S.BoundaryContext, reason: str) -> None:
            raise PermissionError("EPERM: denied kill")

    b = FailingKillBoundary(tmp_path)
    w = PatchAgentWorker(boundary=b)
    ctx = S.BoundaryContext("b1", S.IsolationLevel.PROCESS, "h1", 1)
    w._active_contexts["req-g1"] = ctx
    w._set_lifecycle("req-g1", WorkerLifecycleState.RUNNING, child_pid=os.getpid())

    w.cancel("req-g1", "user abort")
    rec = w.get_lifecycle_record("req-g1")
    assert rec is not None
    assert rec.state is not WorkerLifecycleState.CANCELLED
    assert "EPERM" in (rec.error_detail or "")
    assert "req-g1" not in w._cancelled_requests
    assert w.heartbeat("req-g1") is S.WorkerHealth.UNRESPONSIVE
    assert w.heartbeat("req-g1") is not S.WorkerHealth.EXITED


def test_g1_guarded_subprocess_worker_unverified_starttime_not_exited(tmp_path: pathlib.Path) -> None:
    """G1 / MF-03a src wrapper: GuardedSubprocessWorker does not claim EXITED when cancel raises PermissionError."""
    b = R.LinuxExecutionBoundary(tmp_path)
    w = GuardedSubprocessWorker(b)
    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(10)"])
    try:
        w._running_pids["r1"] = (p.pid, None)
        with pytest.raises(PermissionError, match="starttime identity is unverified"):
            w.cancel("r1", "test")
        assert "r1" not in w._cancelled_requests
        hb = w.heartbeat("r1")
        assert hb is not S.WorkerHealth.EXITED
        assert hb is S.WorkerHealth.UNRESPONSIVE
        assert p.poll() is None
    finally:
        os.kill(p.pid, signal.SIGKILL)
        p.wait()


def test_mf03b_reference_worker_nonleader_kill_and_nopid_not_exited() -> None:
    """MF-03b: Non-leader child is killed via targeted os.kill; no-PID cancel never reports EXITED."""
    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(10)"], start_new_session=False)
    try:
        prof = S.WorkerProfile("ref", S.WorkerKind.SUBPROCESS, (), None, S.IsolationLevel.PROCESS)
        rw = ReferenceWorker(prof)
        rw.register_pid("r2", p.pid)
        rw.cancel("r2", "test")
        hb = rw.heartbeat("r2")
        assert p.poll() is not None, "Non-leader child PID must be killed by ReferenceWorker.cancel"
        assert hb is S.WorkerHealth.EXITED
        rw.cancel("r-nopid", "test")
        hb_nopid = rw.heartbeat("r-nopid")
        assert hb_nopid is not S.WorkerHealth.EXITED
        assert hb_nopid is S.WorkerHealth.ALIVE
    finally:
        if p.poll() is None:
            os.kill(p.pid, signal.SIGKILL)
        p.wait()


def test_mf03c_worktree_remove_returns_false_when_dir_still_exists(monkeypatch: pytest.MonkeyPatch) -> None:
    """MF-03c: WorktreeManager.remove_worktree must return False if directory still exists (never passes vacuously)."""
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="test_mf03c_"))
    try:
        repo = tmp / "repo"
        wt_dir = repo / ".agents" / "worktrees" / "t1"
        wt_dir.mkdir(parents=True)
        (wt_dir / "locked.txt").write_text("hi", encoding="utf-8")

        real_rmtree = shutil.rmtree

        def _failing_rmtree(path, ignore_errors=False, *args, **kwargs):
            # Simulate non-removable directory (e.g., EACCES) deterministically even as root or on Windows.
            # When mutated to ignore_errors=True (PRG-RM07), the error is swallowed and dir stays present.
            if pathlib.Path(path).resolve() == wt_dir.resolve():
                if not ignore_errors:
                    raise PermissionError("simulated EACCES removing worktree")
                return None
            return real_rmtree(path, ignore_errors=ignore_errors, *args, **kwargs)

        monkeypatch.setattr(shutil, "rmtree", _failing_rmtree)
        mgr = WorktreeManager(repo)
        ret = mgr.remove_worktree("t1")
        assert wt_dir.exists(), "Test fault injector failed to keep worktree directory present"
        assert ret is False, "remove_worktree returned True while directory still exists"
        assert mgr.last_remove_error and "simulated EACCES" in mgr.last_remove_error

        monkeypatch.setattr(shutil, "rmtree", real_rmtree)
        assert WorktreeManager(repo).remove_worktree("t1") is True
        assert not wt_dir.exists()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_prg_ast_bypass_guard_and_state_truth_audit() -> None:
    """PR-G closure guards: zero AST ._gate_capability / ._run_from_gate and 0 unreviewed state-truth sites."""
    bypass = audit_bypass_symbols()
    assert bypass["ok"] is True, f"Bypass violations: {bypass['violations']}"
    audit = verify_state_truth_audit()
    assert audit["ok"] is True, f"State-truth audit drift/unreviewed: {audit}"
    assert audit["total"] >= 25
    assert audit["unreviewed"] == []
    assert audit["stale"] == []
