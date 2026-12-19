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
from sclass.workers.harness import GuardedSubprocessWorker  # noqa: E402
from tools.audit_state_truth import verify_state_truth_audit  # noqa: E402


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
        assert w.heartbeat("r-eperm") is S.WorkerHealth.UNRESPONSIVE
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
