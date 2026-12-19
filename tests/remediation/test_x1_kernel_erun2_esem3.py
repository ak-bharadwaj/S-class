"""X1 regression & guard tests: E-RUN-2 (MF-03a), E-SEM-3 preservation, and cancel/heartbeat AST guard."""
from __future__ import annotations

import ast
import json
import os
import pathlib
import signal
import subprocess
import sys

import pytest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
for _p in (REPO_ROOT, REPO_ROOT / "10-CONFORMANCE", REPO_ROOT / "20-RUNTIME", REPO_ROOT / "src", REPO_ROOT / "tools"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import sclass_runtime_v6_0_1 as R  # noqa: E402
import sclass_semantics_v6_0_1 as S  # noqa: E402
from sclass.reference_impl.worker import ReferenceWorker  # noqa: E402
from sclass.workers.harness import GuardedSubprocessWorker  # noqa: E402
from tests.workers.test_worker_harness import _make_sample_authorized_request  # noqa: E402
from tools.audit_state_truth import verify_state_truth_audit  # noqa: E402


class _RecordingBoundary(R.LinuxExecutionBoundary):
    """External boundary double that records _run_from_gate invocations."""

    def __init__(self, workspace_root: pathlib.Path, on_run=None) -> None:
        super().__init__(workspace_root)
        self.run_calls: list[tuple[tuple[str, ...], dict]] = []
        self._on_run = on_run

    def _run_from_gate(self, _gate_capability, argv, **kwargs):
        self.run_calls.append((tuple(argv), dict(kwargs)))
        if self._on_run is not None:
            return self._on_run(argv, kwargs)
        raise AssertionError("_run_from_gate must not be invoked when request is cancelled")


# -----------------------------------------------------------------------------
# 1. E-RUN-2 (MF-03a): direct kernel SubprocessWorker cancel/heartbeat guarantees
# -----------------------------------------------------------------------------

def test_erun2_guarded_alias_points_to_kernel_subprocess_worker() -> None:
    """After E-RUN-2, GuardedSubprocessWorker is a thin alias for kernel SubprocessWorker."""
    assert GuardedSubprocessWorker is R.SubprocessWorker


def test_erun2_mf03a_unverified_starttime_never_reports_exited(tmp_path: pathlib.Path) -> None:
    """MF-03a regression: direct R.SubprocessWorker.cancel with starttime=None stays non-terminal."""
    b = R.LinuxExecutionBoundary(tmp_path)
    w = R.SubprocessWorker(b)
    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(10)"])
    try:
        w._running_pids["r1"] = (p.pid, None)
        with pytest.raises(PermissionError, match="starttime identity is unverified"):
            w.cancel("r1", "test")
        assert "r1" in w._cancel_requested
        assert "r1" not in w._cancelled_requests
        assert "r1" in w._cancel_errors
        hb = w.heartbeat("r1")
        assert hb is S.WorkerHealth.UNRESPONSIVE
        assert hb is not S.WorkerHealth.EXITED
        assert p.poll() is None
    finally:
        os.kill(p.pid, signal.SIGKILL)
        p.wait()


def test_erun2_non_tuple_entry_cancel_error_returns_unresponsive(tmp_path: pathlib.Path) -> None:
    """Non-tuple _running_pids entry (L3049-3052 branch) never reports EXITED on cancel failure."""
    b = R.LinuxExecutionBoundary(tmp_path)
    w = R.SubprocessWorker(b)
    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(10)"])
    try:
        w._running_pids["r-nontuple"] = p.pid  # type: ignore[assignment]
        with pytest.raises(PermissionError, match="starttime identity is unverified"):
            w.cancel("r-nontuple", "test")
        assert "r-nontuple" not in w._cancelled_requests
        hb = w.heartbeat("r-nontuple")
        assert hb is S.WorkerHealth.UNRESPONSIVE
        assert p.poll() is None
    finally:
        os.kill(p.pid, signal.SIGKILL)
        p.wait()


def test_erun2_no_pid_cancel_records_requested_only(tmp_path: pathlib.Path) -> None:
    """Cancel with no registered PID records _cancel_requested and heartbeat returns ALIVE."""
    b = R.LinuxExecutionBoundary(tmp_path)
    w = R.SubprocessWorker(b)
    w.cancel("r-nopid", "test")
    assert "r-nopid" in w._cancel_requested
    assert "r-nopid" not in w._cancelled_requests
    assert w.heartbeat("r-nopid") is S.WorkerHealth.ALIVE


def test_erun2_failed_kill_leaves_non_terminal_and_unresponsive(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """OSError/EPERM during cancel signal records _cancel_errors and heartbeat returns UNRESPONSIVE."""
    b = R.LinuxExecutionBoundary(tmp_path)
    w = R.SubprocessWorker(b)
    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(10)"], start_new_session=False)
    try:
        start_ns = R.LinuxExecutionBoundary._proc_start_time_ns(p.pid)
        assert start_ns is not None
        w._running_pids["r-eperm"] = (p.pid, start_ns)

        def _deny(pid: int, sig: int) -> None:
            if sig != 0:
                raise PermissionError(1, "Operation not permitted")

        monkeypatch.setattr(os, "kill", _deny)
        if hasattr(os, "killpg"):
            monkeypatch.setattr(os, "killpg", _deny)

        with pytest.raises(R.BoundaryUnavailable, match="failed to signal PID"):
            w.cancel("r-eperm", "test")
        assert "r-eperm" not in w._cancelled_requests
        assert "r-eperm" in w._cancel_errors
        assert w._running_pids["r-eperm"] == (p.pid, start_ns)
        assert w.heartbeat("r-eperm") is S.WorkerHealth.UNRESPONSIVE
        assert w.heartbeat("r-eperm") is not S.WorkerHealth.EXITED
        assert p.poll() is None
    finally:
        monkeypatch.undo()
        os.kill(p.pid, signal.SIGKILL)
        p.wait()


def test_erun2_confirmed_kill_nonleader_marks_cancelled_and_exited(tmp_path: pathlib.Path) -> None:
    """Successful kill of a real non-leader child confirms OS absence before marking EXITED."""
    b = R.LinuxExecutionBoundary(tmp_path)
    w = R.SubprocessWorker(b)
    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(10)"], start_new_session=False)
    try:
        start_ns = R.LinuxExecutionBoundary._proc_start_time_ns(p.pid)
        assert start_ns is not None
        w._running_pids["r-kill"] = (p.pid, start_ns)
        w.cancel("r-kill", "abort")
        assert "r-kill" in w._cancelled_requests
        assert "r-kill" not in w._cancel_errors
        assert w.heartbeat("r-kill") is S.WorkerHealth.EXITED
        assert p.wait(timeout=5) is not None
    finally:
        if p.poll() is None:
            os.kill(p.pid, signal.SIGKILL)
            p.wait()


def test_erun2_cancel_before_start_refuses_execute_and_never_invokes_boundary(tmp_path: pathlib.Path) -> None:
    """(a)+(e): Cancel with no PID then execute -> PermissionError and boundary is never invoked."""
    b = _RecordingBoundary(tmp_path)
    w = GuardedSubprocessWorker(boundary=b)
    req = _make_sample_authorized_request(request_id="r-pre-cancel", fencing_token=100)
    ctx = S.BoundaryContext("b1", S.IsolationLevel.PROCESS, "h1", 100)
    h = R.LocalWorkspaceSnapshotHandle(tmp_path, "ws1", "snap-1", 100)

    w.cancel(req.request_id, "user abort before start")
    assert req.request_id in w._cancel_requested
    assert req.request_id not in w._cancelled_requests
    assert req.request_id not in w._cancel_errors
    assert w.heartbeat(req.request_id) is S.WorkerHealth.ALIVE
    assert w.heartbeat(req.request_id) is not S.WorkerHealth.EXITED

    with pytest.raises(PermissionError, match="execution request was cancelled"):
        w.execute(
            req,
            ctx,
            h,
            _gate_capability=b._gate_capability,
            argv=[sys.executable, "-c", "print('must-not-run')"],
        )
    assert len(b.run_calls) == 0
    assert req.request_id in w._cancel_requested
    assert req.request_id not in w._cancelled_requests
    assert w.heartbeat(req.request_id) is S.WorkerHealth.ALIVE
    assert w.heartbeat(req.request_id) is not S.WorkerHealth.EXITED


def test_erun2_cancel_during_launch_kills_process_and_confirms_absence(tmp_path: pathlib.Path) -> None:
    """(b)+(e): Cancel arrives during _run_from_gate -> process killed and absence confirmed before EXITED."""
    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"], start_new_session=False)
    try:
        start_ns = R.LinuxExecutionBoundary._proc_start_time_ns(p.pid)
        assert start_ns is not None
        req = _make_sample_authorized_request(request_id="r-mid-launch", fencing_token=100)
        ctx = S.BoundaryContext("b1", S.IsolationLevel.PROCESS, "h1", 100)
        h = R.LocalWorkspaceSnapshotHandle(tmp_path, "ws1", "snap-1", 100)
        mid_launch_state: dict[str, object] = {}

        def _on_run(_argv, _kwargs):
            w.cancel(req.request_id, "abort during launch")
            mid_launch_state["in_requested"] = req.request_id in w._cancel_requested
            mid_launch_state["in_cancelled"] = req.request_id in w._cancelled_requests
            mid_launch_state["hb"] = w.heartbeat(req.request_id)
            return R.BoundaryRunResult(
                isolation=R.BoundaryIsolation.BUBBLEWRAP,
                returncode=0,
                stdout=b"",
                stderr=b"",
                timed_out=False,
                duration_ms=10,
                process_id=p.pid,
                process_start_time_ns=start_ns,
            )

        b = _RecordingBoundary(tmp_path, on_run=_on_run)
        w = GuardedSubprocessWorker(boundary=b)
        confirm_events: list[tuple[bool, bool]] = []
        orig_confirm = w._is_pid_confirmed_absent

        def _tracked_confirm(pid: int) -> bool:
            absent = orig_confirm(pid)
            confirm_events.append((absent, req.request_id in w._cancelled_requests))
            return absent

        w._is_pid_confirmed_absent = _tracked_confirm  # type: ignore[method-assign]

        with pytest.raises(PermissionError, match="execution request was cancelled"):
            w.execute(
                req,
                ctx,
                h,
                _gate_capability=b._gate_capability,
                argv=[sys.executable, "-c", "print('launched')"],
            )
        assert len(b.run_calls) == 1
        assert mid_launch_state["in_requested"] is True
        assert mid_launch_state["in_cancelled"] is False
        assert mid_launch_state["hb"] is S.WorkerHealth.ALIVE
        assert len(confirm_events) >= 1
        assert confirm_events[-1] == (True, False)
        assert req.request_id in w._cancelled_requests
        assert req.request_id not in w._cancel_errors
        assert p.wait(timeout=5) is not None
        assert w.heartbeat(req.request_id) is S.WorkerHealth.EXITED
    finally:
        if p.poll() is None:
            os.kill(p.pid, signal.SIGKILL)
            p.wait()


def test_erun2_cancel_then_execute_after_confirmed_termination_refused(tmp_path: pathlib.Path) -> None:
    """(c)+(e): Cancel then execute after confirmed termination is refused without invoking boundary."""
    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"], start_new_session=False)
    try:
        start_ns = R.LinuxExecutionBoundary._proc_start_time_ns(p.pid)
        assert start_ns is not None
        b = _RecordingBoundary(tmp_path)
        w = R.SubprocessWorker(boundary=b)
        req = _make_sample_authorized_request(request_id="r-after-term", fencing_token=100)
        ctx = S.BoundaryContext("b1", S.IsolationLevel.PROCESS, "h1", 100)
        h = R.LocalWorkspaceSnapshotHandle(tmp_path, "ws1", "snap-1", 100)

        w._running_pids[req.request_id] = (p.pid, start_ns)
        w.cancel(req.request_id, "confirmed abort")
        assert req.request_id in w._cancelled_requests
        assert req.request_id not in w._cancel_errors
        assert p.wait(timeout=5) is not None
        assert w.heartbeat(req.request_id) is S.WorkerHealth.EXITED

        with pytest.raises(PermissionError, match="execution request was cancelled"):
            w.execute(
                req,
                ctx,
                h,
                _gate_capability=b._gate_capability,
                argv=[sys.executable, "-c", "print('must-not-run')"],
            )
        assert len(b.run_calls) == 0
        assert w.heartbeat(req.request_id) is S.WorkerHealth.EXITED
    finally:
        if p.poll() is None:
            os.kill(p.pid, signal.SIGKILL)
            p.wait()


def test_erun2_cancel_during_launch_failed_kill_stays_non_terminal_and_retains_pid(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """(d)+(e): Failed kill during mid-launch cancel leaves request non-terminal, UNRESPONSIVE, and PID retained."""
    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"], start_new_session=False)
    try:
        start_ns = R.LinuxExecutionBoundary._proc_start_time_ns(p.pid)
        assert start_ns is not None
        req = _make_sample_authorized_request(request_id="r-mid-eperm", fencing_token=100)
        ctx = S.BoundaryContext("b1", S.IsolationLevel.PROCESS, "h1", 100)
        h = R.LocalWorkspaceSnapshotHandle(tmp_path, "ws1", "snap-1", 100)

        def _deny(pid: int, sig: int) -> None:
            if sig != 0:
                raise PermissionError(1, "Operation not permitted")

        monkeypatch.setattr(os, "kill", _deny)
        if hasattr(os, "killpg"):
            monkeypatch.setattr(os, "killpg", _deny)

        def _on_run(_argv, _kwargs):
            w.cancel(req.request_id, "mid-launch abort")
            return R.BoundaryRunResult(
                isolation=R.BoundaryIsolation.BUBBLEWRAP,
                returncode=0,
                stdout=b"",
                stderr=b"",
                timed_out=False,
                duration_ms=10,
                process_id=p.pid,
                process_start_time_ns=start_ns,
            )

        b = _RecordingBoundary(tmp_path, on_run=_on_run)
        w = R.SubprocessWorker(boundary=b)
        with pytest.raises(R.BoundaryUnavailable, match="failed to signal PID"):
            w.execute(
                req,
                ctx,
                h,
                _gate_capability=b._gate_capability,
                argv=[sys.executable, "-c", "print('launched')"],
            )
        assert len(b.run_calls) == 1
        assert req.request_id in w._cancel_requested
        assert req.request_id not in w._cancelled_requests
        assert req.request_id in w._cancel_errors
        assert w._running_pids[req.request_id] == (p.pid, start_ns)
        assert w.heartbeat(req.request_id) is S.WorkerHealth.UNRESPONSIVE
        assert w.heartbeat(req.request_id) is not S.WorkerHealth.EXITED
        assert p.poll() is None
    finally:
        monkeypatch.undo()
        os.kill(p.pid, signal.SIGKILL)
        p.wait()


def test_erun2_reference_worker_cancel_before_and_during_callback() -> None:
    """Mirror check: ReferenceWorker honors _cancel_requested before and during callback execution."""
    prof = S.WorkerProfile("ref", S.WorkerKind.SUBPROCESS, (), None, S.IsolationLevel.PROCESS)
    calls: list[str] = []

    def _cb(request, _boundary, _handle):
        calls.append(request.request_id)
        rw.cancel(request.request_id, "mid-callback abort")
        return S.WorkerClaimStatus.CLAIMED_COMPLETE

    rw = ReferenceWorker(prof, execution_callback=_cb)
    req_pre = _make_sample_authorized_request(request_id="ref-pre", fencing_token=100)
    rw.cancel(req_pre.request_id, "pre-start abort")
    res_pre = rw.execute(req_pre)
    assert res_pre.claim_status is S.WorkerClaimStatus.CANCELLED
    assert calls == []
    assert rw.heartbeat(req_pre.request_id) is S.WorkerHealth.ALIVE

    req_mid = _make_sample_authorized_request(request_id="ref-mid", fencing_token=100)
    res_mid = rw.execute(req_mid)
    assert calls == ["ref-mid"]
    assert res_mid.claim_status is S.WorkerClaimStatus.CLAIMED_FAILED
    assert req_mid.request_id not in rw._cancelled_requests
    assert rw.heartbeat(req_mid.request_id) is S.WorkerHealth.ALIVE


# -----------------------------------------------------------------------------
# 2. E-SEM-3 preservation invariants (golden replay, full state-machine matrix,
#    optional_work_node_target disjointness)
# -----------------------------------------------------------------------------

def test_esem3_golden_replay_matches_committed_vectors() -> None:
    """Golden kernel vectors replay identically through HEAD semantics (dual replay)."""
    import replay_genesis_digest as rgd

    rep = rgd.run_dual_replay()
    assert rep["dual_replay_digest_match"] is True
    assert rep["sqlite_store_replay_digest_match"] is True
    assert rep["expected_golden_digest_match"] is True
    assert rep["event_count"] == 10
    assert rep["expected_final_state_digest"] == "sha256:41441988483b72e847838d077c635482396b0db35184ebb2cdf655a2759da674"
    assert rep["expected_final_head_hash"] == "sha256:8e2e52f13ee17addf9b60bc8e2850f7c911e4a894e507b842db614854599be3d"


def test_esem3_all_machine_state_event_combos_match_json_table() -> None:
    """Enumerate every (machine, state, target) and every event transition against state-machines JSON."""
    sm = json.loads((REPO_ROOT / "10-CONFORMANCE" / "state-machines.v6.0.1.json").read_text(encoding="utf-8"))
    machines = sm["machines"]
    mismatches = 0
    checked = 0
    self_loops_allowed = 0

    for mname, trans in sorted(machines.items()):
        states = sorted(trans.keys())
        for src in states:
            allowed = set(trans[src])
            for dst in states:
                checked += 1
                expected = dst in allowed
                actual = S._machine_transition(mname, src, dst)
                if actual != expected:
                    mismatches += 1
                if src == dst and actual:
                    self_loops_allowed += 1

    assert checked > 0
    assert mismatches == 0
    assert self_loops_allowed == 0

    # Every event_transition rule referencing a machine must match _machine_transition across all source states.
    ev_checked = 0
    for et, rule in sorted(sm["event_transitions"].items()):
        mname = rule.get("machine")
        if not mname:
            continue
        targets = set()
        if rule.get("target") is not None:
            targets.add(rule["target"])
        by = rule.get("target_by_payload") or {}
        for mapping in by.values():
            if isinstance(mapping, dict):
                targets.update(mapping.values())
            elif mapping == "__VALUE__":
                targets.update(machines[mname].keys())
        for src in sorted(machines[mname].keys()):
            allowed = set(machines[mname][src])
            for dst in sorted(targets):
                ev_checked += 1
                assert S._machine_transition(mname, src, dst) == (dst in allowed), (et, mname, src, dst)
    assert ev_checked > 0


def test_esem3_optional_work_node_target_disjoint_from_primary_machine() -> None:
    """Pin that no real event transition updates the same machine via both machine and optional_work_node_target."""
    sm = json.loads((REPO_ROOT / "10-CONFORMANCE" / "state-machines.v6.0.1.json").read_text(encoding="utf-8"))
    opt_rules = {
        et: rule for et, rule in sm["event_transitions"].items() if rule.get("optional_work_node_target")
    }
    assert opt_rules == {
        "OBLIGATION_SATISFIED": {
            "machine": "ObligationStatus",
            "optional_work_node_target": "COMPLETED",
            "target": "SATISFIED",
        }
    }
    for et, rule in opt_rules.items():
        assert rule.get("machine") != "WorkNodeStatus", f"{et} collides on WorkNodeStatus"

    # Pin synthetic difference between map-updated (old) and prior-facts (new) when both touch same (machine, aggregate).
    prior_facts = {"WorkNodeStatus": S.FrozenMap.from_items((("n1", "VERIFYING"),))}
    machine_maps_old = {"WorkNodeStatus": {"n1": "VERIFYING"}}
    # Primary updates n1: VERIFYING -> FAILED (allowed), then optional tries n1 -> COMPLETED.
    assert S._machine_transition("WorkNodeStatus", "VERIFYING", "FAILED") is True
    assert S._machine_transition("WorkNodeStatus", "VERIFYING", "COMPLETED") is True
    assert S._machine_transition("WorkNodeStatus", "FAILED", "COMPLETED") is False
    machine_maps_old["WorkNodeStatus"]["n1"] = "FAILED"
    old_reads = machine_maps_old["WorkNodeStatus"]["n1"]
    new_reads = prior_facts["WorkNodeStatus"].get("n1")
    assert old_reads == "FAILED"
    assert new_reads == "VERIFYING"


# -----------------------------------------------------------------------------
# 3. AST guard: no src/ cancel() mutates _cancelled_requests before confirmation
#    and STATE-TRUTH-AUDIT.csv covers all src/ + kernel SubprocessWorker sites
# -----------------------------------------------------------------------------

def test_x1_ast_guard_no_unconfirmed_cancel_mutation_in_src() -> None:
    """No src/ class method cancel() may mutate _cancelled_requests before OS/starttime validation."""
    violations: list[str] = []
    for py in sorted((REPO_ROOT / "src").rglob("*.py")):
        rel = py.relative_to(REPO_ROOT).as_posix()
        tree = ast.parse(py.read_text(encoding="utf-8"), filename=rel)
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name == "cancel" and node.body:
                first_stmt = node.body[0]
                if (
                    isinstance(first_stmt, ast.Expr)
                    and isinstance(first_stmt.value, ast.Call)
                    and isinstance(first_stmt.value.func, ast.Attribute)
                    and first_stmt.value.func.attr == "add"
                    and isinstance(first_stmt.value.func.value, ast.Attribute)
                    and first_stmt.value.func.value.attr == "_cancelled_requests"
                ):
                    violations.append(f"{rel}:{first_stmt.lineno} unconfirmed _cancelled_requests.add as first stmt")
            if isinstance(node, ast.FunctionDef) and node.name == "heartbeat" and node.body:
                first_stmt = node.body[0]
                if isinstance(first_stmt, ast.If):
                    src_seg = ast.dump(first_stmt.test)
                    if "_cancelled_requests" in src_seg:
                        for sub in ast.walk(first_stmt):
                            if isinstance(sub, ast.Attribute) and sub.attr == "EXITED":
                                violations.append(
                                    f"{rel}:{first_stmt.lineno} unconditional heartbeat EXITED on _cancelled_requests"
                                )
                                break
    assert violations == []

    audit = verify_state_truth_audit()
    assert audit["ok"] is True, f"STATE-TRUTH-AUDIT failed: {audit}"
    assert audit["unreviewed"] == []
    assert audit["stale"] == []
    assert audit["total"] == 37
