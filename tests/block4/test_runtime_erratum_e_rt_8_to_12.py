"""PR 4a runtime erratum verification tests (E-RT-8..E-RT-12 and TD-2 transient digest isolation)."""
from __future__ import annotations

import hashlib
import inspect
import os
import sqlite3
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
for p in (REPO_ROOT, REPO_ROOT / "10-CONFORMANCE", REPO_ROOT / "20-RUNTIME", REPO_ROOT / "src"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import sclass_runtime_v6_0_1 as R
import sclass_semantics_v6_0_1 as S
from sclass.workers.harness import WorkerHarness
from tests.helpers.test_boundary import TestOnlyUnsandboxedBoundary, create_test_quiescence_attestor
from tests.workers.test_worker_harness import _make_sample_authorized_request


def test_e_rt_8_constants_with_units():
    assert R.LinuxExecutionBoundary.CGROUP_QUIESCENCE_POLL_INTERVAL_SECONDS == 0.01
    assert R.LinuxExecutionBoundary.CGROUP_QUIESCENCE_DEADLINE_SECONDS == 2.0


def test_e_rt_8_zombie_and_dead_states_clear_without_raising(tmp_path):
    boundary = R.LinuxExecutionBoundary(str(tmp_path), require_sandbox=False)
    proc_dir = tmp_path / "proc"
    cg_dir = tmp_path / "cgroup"
    proc_dir.mkdir()
    cg_dir.mkdir()

    # PID 44444 is zombie ('Z') in fake procfs and listed in cgroup.procs (no cgroup.events)
    (proc_dir / "44444").mkdir()
    (proc_dir / "44444" / "stat").write_text("44444 (bwrap) Z 1 44444 44444 0 -1 0 0 0 0 0\n")
    (cg_dir / "cgroup.procs").write_text("44444\n")

    assert boundary._snapshot_tree(99999999, cgroup=cg_dir, proc_dir=proc_dir) == ()

    # PID 44445 is dead ('X') -> also dead
    (proc_dir / "44445").mkdir()
    (proc_dir / "44445" / "stat").write_text("44445 (child) X 1 44445 44445 0 -1 0 0 0 0 0\n")
    (cg_dir / "cgroup.procs").write_text("44444\n44445\n")
    assert boundary._snapshot_tree(99999999, cgroup=cg_dir, proc_dir=proc_dir) == ()


def test_e_rt_8_teardown_poll_succeeds_when_cgroup_clears_before_deadline(tmp_path, monkeypatch):
    boundary = R.LinuxExecutionBoundary(str(tmp_path), require_sandbox=False)
    proc_dir = tmp_path / "proc"
    cg_dir = tmp_path / "cgroup"
    proc_dir.mkdir()
    cg_dir.mkdir()

    (proc_dir / "55555").mkdir()
    (proc_dir / "55555" / "stat").write_text("55555 (child) R 1 55555 55555 0 -1 0 0 0 0 0\n")
    procs_file = cg_dir / "cgroup.procs"
    events_file = cg_dir / "cgroup.events"
    procs_file.write_text("55555\n")
    events_file.write_text("populated 1\nfrozen 0\n")

    killed: list[tuple[int, int]] = []
    monkeypatch.setattr(R.os, "kill", lambda pid, sig: killed.append((pid, sig)))
    if hasattr(R.os, "killpg"):
        monkeypatch.setattr(R.os, "killpg", lambda pgid, sig: killed.append((pgid, sig)))

    sleep_calls = 0

    def fake_sleep(sec: float) -> None:
        nonlocal sleep_calls
        sleep_calls += 1
        if sleep_calls >= 2:
            procs_file.write_text("")
            events_file.write_text("populated 0\nfrozen 0\n")

    monkeypatch.setattr(R.time, "sleep", fake_sleep)

    assert boundary._snapshot_tree(99999999, cgroup=cg_dir, proc_dir=proc_dir) == ()
    assert sleep_calls == 2
    assert any(pid == 55555 for pid, _ in killed)


def test_e_rt_8_persistent_descendant_raises_after_deadline_with_pids(tmp_path, monkeypatch):
    boundary = R.LinuxExecutionBoundary(str(tmp_path), require_sandbox=False)
    proc_dir = tmp_path / "proc"
    cg_dir = tmp_path / "cgroup"
    proc_dir.mkdir()
    cg_dir.mkdir()

    (proc_dir / "77777").mkdir()
    (proc_dir / "77777" / "stat").write_text("77777 (immortal) R 1 77777 77777 0 -1 0 0 0 0 0\n")
    (cg_dir / "cgroup.procs").write_text("77777\n")
    (cg_dir / "cgroup.events").write_text("populated 1\nfrozen 0\n")

    monkeypatch.setattr(R.os, "kill", lambda pid, sig: None)
    if hasattr(R.os, "killpg"):
        monkeypatch.setattr(R.os, "killpg", lambda pgid, sig: None)

    now = [100.0]

    def fake_monotonic() -> float:
        return now[0]

    def fake_sleep(sec: float) -> None:
        now[0] += 0.6

    monkeypatch.setattr(R.time, "monotonic", fake_monotonic)
    monkeypatch.setattr(R.time, "sleep", fake_sleep)

    with pytest.raises(R.BoundaryUnavailable, match="77777"):
        boundary._snapshot_tree(99999999, cgroup=cg_dir, proc_dir=proc_dir)


def test_e_rt_9_permission_error_fails_closed(tmp_path, monkeypatch):
    boundary = R.LinuxExecutionBoundary(str(tmp_path), require_sandbox=False)
    proc_dir = tmp_path / "proc"
    cg_dir = tmp_path / "cgroup"
    proc_dir.mkdir()
    cg_dir.mkdir()

    # PID 88888 absent from proc_dir, os.kill raises PermissionError -> unprovable, fail closed!
    (cg_dir / "cgroup.procs").write_text("88888\n")

    def deny_kill(pid: int, sig: int) -> None:
        raise PermissionError(f"EPERM on pid {pid}")

    monkeypatch.setattr(R.os, "kill", deny_kill)
    with pytest.raises(R.BoundaryUnavailable, match="PermissionError.*88888|88888"):
        boundary._snapshot_tree(99999999, cgroup=cg_dir, proc_dir=proc_dir)


def test_e_rt_10_failed_boundary_kill_holds_reservation_and_records_kill_failure(tmp_path, monkeypatch):
    import test_sclass_runtime_v6_0_1 as RT

    boundary = TestOnlyUnsandboxedBoundary(str(tmp_path))
    store = R.SQLiteEventStore(str(tmp_path / "td7_after.sqlite"))
    verifier_attestor = create_test_quiescence_attestor(R.SQLiteKeyDirectory(store._db))
    assessment_attestor = create_test_quiescence_attestor(R.SQLiteKeyDirectory(store._db))
    cp = R.SClassControlPlane(store, boundary_attestor=verifier_attestor, assessment_attestor=assessment_attestor)
    gate = R.ExecutionGate(boundary, cp)

    req = RT._make_test_authorized_work_request()
    lease_record = R.LeaseRecord(req.execution_lease, R.LeaseState.ACTIVE)
    res_rec = R.BudgetReservation(
        "res-1", "ws-1", "req-1", R.BudgetLevel.ATTEMPT, None, "budget-1",
        R.ResourceBudget(0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0), R.UtcInstant(0), R.BudgetReservationState.RESERVED,
        R.ResourceBudget(0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0), R.ResourceBudget(0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0),
        R.ResourceBudget(0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0), R.ResourceBudget(0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0), 1
    )
    state = SimpleNamespace(
        workspace_id="ws-1", workspace_snapshot_id="ws-snap-1", policy_version="policy-v1",
        event_sequence=1, causal_frontier=SimpleNamespace(authorization_epoch="epoch-1"),
        event_head_hash="head-hash", verified_deltas={},
        objective=SimpleNamespace(revisions=[SimpleNamespace(revision_id="rev-1")]),
        work_graph=SimpleNamespace(revision_id="wg-1"),
        leases={"lease-1": lease_record}, budget_reservations={"res-1": res_rec},
    )
    gate._preflight = lambda *a, **kw: (state, SimpleNamespace(), [], R.UtcInstant(0))
    gate._admit_request = lambda *a, **kw: (req, lease_record, SimpleNamespace(), state)
    gate._verify_budget_reservation = lambda *a, **kw: res_rec
    cp.nonces.verify_consumed_binding = lambda *a, **kw: True
    cp.store._load_canonical_state = lambda *a, **kw: state

    monkeypatch.setattr(R, "validate_execution_lease", lambda s, l: True)
    monkeypatch.setattr(R, "canonical_current_state_binding", lambda s, g, b: SimpleNamespace())
    monkeypatch.setattr(R, "state_binding_digest", lambda b: R.Digest("sha256:" + "2" * 64))

    class DummyCollector:
        def __init__(self, *a, **kw):
            pass

        def capture_before(self, h):
            return SimpleNamespace(observation_id="obs-1")

        def capture_after(self, *a, **kw):
            return SimpleNamespace(observation_id="obs-1")

    monkeypatch.setattr(R, "LocalObservationCollector", DummyCollector)

    run_result = R.BoundaryRunResult(
        R.BoundaryIsolation.DENY, 0, b"out", b"err", False, 10,
        R.Digest("sha256:" + "1" * 64), None, os.getpid(), boundary._proc_start_time_ns(os.getpid()), 3, 3, ()
    )
    boundary._run_from_gate = lambda *a, **kw: run_result
    boundary._executable_path = lambda argv0: Path("/bin/echo")
    boundary.kill = lambda ctx, reason: (_ for _ in ()).throw(R.BoundaryUnavailable("injected kill failure"))

    if hasattr(R.os, "killpg"):
        monkeypatch.setattr(R.os, "killpg", lambda pid, sig: None)

    submitted = []

    def mock_submit_internal(cmd):
        submitted.append((cmd.event_type, dict(cmd.payload.items())))
        return SimpleNamespace(disposition=R.RuntimeDisposition.APPLIED)

    cp._submit_internal = mock_submit_internal

    outcome = gate.execute_lifecycle(req, ["echo", "test"])
    assert outcome.gate_result is R.GateResult.BOUNDARY_VIOLATION

    event_types = [et for et, _ in submitted]
    assert R.EventType.IN_DOUBT_DECLARED in event_types
    assert R.EventType.WORK_FAILED in event_types
    assert R.EventType.LEASE_REVOKED not in event_types, f"Lease must not be revoked on failed kill: {event_types}"
    assert R.EventType.BUDGET_RELEASED not in event_types, f"Budget reservation must remain held on failed kill: {event_types}"

    in_doubt_payloads = [p for et, p in submitted if et == R.EventType.IN_DOUBT_DECLARED]
    assert "injected kill failure" in in_doubt_payloads[0]["in_doubt"].reason
    store.close()


def test_e_rt_11_sqlite_win32_file_uri_fails_closed(monkeypatch):
    monkeypatch.setattr(R.sys, "platform", "win32")
    with pytest.raises(R.BoundaryUnavailable, match="refusing silent :memory: downgrade"):
        R.SQLiteEventStore("file:test_td10_after.db?mode=memory&cache=shared")


def test_e_rt_12_no_magicmock_name_branches_and_exact_identity_checks(tmp_path):
    rt_src = (REPO_ROOT / "20-RUNTIME" / "sclass_runtime_v6_0_1.py").read_text(encoding="utf-8")
    harness_src = (REPO_ROOT / "src" / "sclass" / "workers" / "harness.py").read_text(encoding="utf-8")
    assert "MagicMock" not in rt_src
    assert "MagicMock" not in harness_src

    boundary = R.LinuxExecutionBoundary(str(tmp_path), require_sandbox=False)
    worker = R.SubprocessWorker(boundary=boundary)
    req = _make_sample_authorized_request()
    handle = R.LocalWorkspaceSnapshotHandle(tmp_path, "ws-1", "snap-1", 1)

    class SpoofedReq(R.AuthorizedWorkRequest):
        pass

    class SpoofedCtx(R.BoundaryContext):
        pass

    spoof_req = object.__new__(SpoofedReq)
    spoof_ctx = object.__new__(SpoofedCtx)

    with pytest.raises(PermissionError, match="AuthorizedWorkRequest"):
        worker.execute(spoof_req, spoof_ctx, handle)

    with pytest.raises(PermissionError, match="BoundaryContext"):
        worker.execute(req, spoof_ctx, handle, _gate_capability=boundary._gate_capability)

    with pytest.raises(PermissionError, match="gate capability missing or invalid"):
        worker.execute(
            req,
            S.BoundaryContext("b1", S.IsolationLevel.PROCESS, handle.handle_id, req.execution_lease.fencing_token),
            handle,
            _gate_capability=MagicMock(),
        )


def test_td2_runtime_zero_digest_placeholders_cannot_escape(tmp_path):
    zero = R.Digest("sha256:" + "0" * 64)
    store = R.SQLiteEventStore(str(tmp_path / "td2.sqlite"))
    cp = R.SClassControlPlane(store)
    res = cp._submit_internal(
        R.Command(
            command_id="cmd-td2-1",
            workspace_id="ws-td2",
            actor=S.ActorIdentity("system", S.ActorKind.SYSTEM, None),
            event_type=S.EventType.SHUTDOWN_REQUESTED,
            payload=S.FrozenMap.from_items((("reason", "td2-check"),)),
            expected_head=S.GENESIS_EVENT_HASH,
            actor_signature=None,
            aggregate_id="agg-td2-1",
        )
    )
    assert res.disposition is R.RuntimeDisposition.APPLIED
    rows = store._db.execute(
        "SELECT commit_digest FROM canonical_commits WHERE workspace_id = ?", ("ws-td2",)
    ).fetchall()
    assert rows and all(r[0] != zero for r in rows)

    attestor = create_test_quiescence_attestor(R.SQLiteKeyDirectory(store._db))
    req = _make_sample_authorized_request()
    run_res = R.BoundaryRunResult(
        R.BoundaryIsolation.BUBBLEWRAP, 0, b"", b"", False, 5,
        req.execution_lease.executable_identity.digest, None, 4321, 987654321, 0, 0, ()
    )
    proof = attestor.attest(req, run_res)
    assert proof.proof_digest != zero
    assert S.quiescence_proof_digest(proof) == proof.proof_digest
    store.close()
