"""PR 4d tests: WI-131 worker lifecycle + frozen RetryBudget + WI-135 K0..K10 SIGKILL kill matrix."""
from __future__ import annotations

import pathlib
import signal
import sys
import threading
import time

import pytest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
for _p in (REPO_ROOT, REPO_ROOT / "10-CONFORMANCE", REPO_ROOT / "20-RUNTIME", REPO_ROOT / "src"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import sclass_runtime_v6_0_1 as R  # noqa: E402
import sclass_semantics_v6_0_1 as S  # noqa: E402
from sclass.workers.harness import (  # noqa: E402
    SubprocessToolWorker,
    WorkerHarness,
    WorkerLifecycleState,
)
from tools.kill_matrix import (  # noqa: E402
    KILL_MATRIX_STAGES,
    format_table_k,
    run_kill_matrix,
    run_kill_matrix_stage,
)
from tests.helpers.test_boundary import check_delegated_cgroup_v2_available  # noqa: E402
from tests.workers.test_worker_harness import _make_sample_authorized_request  # noqa: E402


def _budget() -> S.ResourceBudget:
    return S.ResourceBudget(1, 128, 100, 5000, 0, 32, 0, 128, 2, 0, 1)


def test_wi131_lifecycle_complete_heartbeat_and_recovery(tmp_path: pathlib.Path) -> None:
    capable, reason = check_delegated_cgroup_v2_available()
    assert capable, f"Real Linux bwrap+cgroup v2 required: {reason}"

    ws = tmp_path / "ws"
    ws.mkdir()
    db_path = tmp_path / "lc.sqlite"
    store = R.SQLiteEventStore(str(db_path))
    cp = R.SClassControlPlane(store)

    boundary = R.LinuxExecutionBoundary(str(ws))
    worker = SubprocessToolWorker(boundary=boundary)
    req = _make_sample_authorized_request(request_id="req-lc-1", fencing_token=1)
    handle = R.LocalWorkspaceSnapshotHandle(ws, "ws", "snap-1", 1)
    ctx = boundary.enter(req, handle)
    try:
        hb_pre = worker.heartbeat(req.request_id)
        assert hb_pre is S.WorkerHealth.ALIVE
        work, rec = worker.execute_with_lifecycle(
            req,
            ctx,
            handle,
            argv=[sys.executable, "-c", "print('wi131-ok')"],
            _gate_capability=boundary._gate_capability,
            control_plane=cp,
            workspace_id="ws",
            budget=_budget(),
        )
        assert work is not None
        assert work.claim_status is S.WorkerClaimStatus.CLAIMED_COMPLETE
        assert rec.state is WorkerLifecycleState.COMPLETED
        assert rec.attempt == 1
        assert worker.get_lifecycle_record(req.request_id) is rec

        # Restart from disk SQLite store and verify recovery path
        store.close()
        store2 = R.SQLiteEventStore(str(db_path))
        cp2 = R.SClassControlPlane(store2)
        rec_recovered = worker.recover_from_control_plane(cp2, "ws", req.request_id, node_id=req.node_id)
        assert rec_recovered.state is WorkerLifecycleState.RECOVERED
        store2.close()
    finally:
        boundary.exit(ctx)


def test_wi131_timeout_uses_frozen_retry_budget_no_second_ledger(tmp_path: pathlib.Path) -> None:
    capable, reason = check_delegated_cgroup_v2_available()
    assert capable, f"Real Linux bwrap+cgroup v2 required: {reason}"

    ws = tmp_path / "ws_to"
    ws.mkdir()
    db_path = tmp_path / "retry.sqlite"
    store = R.SQLiteEventStore(str(db_path))
    cp = R.SClassControlPlane(store)

    boundary = R.LinuxExecutionBoundary(str(ws))
    worker = SubprocessToolWorker(boundary=boundary)
    req = _make_sample_authorized_request(request_id="req-to-1", fencing_token=1)
    handle = R.LocalWorkspaceSnapshotHandle(ws, "ws", "snap-1", 1)
    ctx = boundary.enter(req, handle)
    try:
        # max_retries=2, max_same_failure=2 -> converges/stops after 2 identical timeouts
        work, rec = worker.execute_with_lifecycle(
            req,
            ctx,
            handle,
            argv=[sys.executable, "-c", "import time; time.sleep(5)"],
            _gate_capability=boundary._gate_capability,
            control_plane=cp,
            workspace_id="ws",
            retry_budget_id="rb-timeout-1",
            max_retries=2,
            max_same_failure=2,
            timeout_ms=250,
            budget=_budget(),
        )
        assert work is not None
        assert rec.state is WorkerLifecycleState.TIMED_OUT
        assert rec.retries_consumed == 2
        assert rec.attempt == 3
        assert "exhausted" in (rec.error_detail or "")

        # Verify zero second ledger & F4 canonical routing:
        # 1) Fresh store carries exact canonical RETRY_CONSUMED records under consume_retry_canonical
        store.close()
        store2 = R.SQLiteEventStore(str(db_path))
        cp2 = R.SClassControlPlane(store2)
        st2 = store2._load_canonical_state("ws")
        latest = R.SClassControlPlane._latest_canonical_retry_budget(st2, "rb-timeout-1")
        assert latest is not None
        assert latest.consumed == 2
        assert latest.same_failure_count == 2
        assert latest.version == 2
        # 2) Direct RETRY_CONSUMED command & non-canonical keys rejected
        direct_cmd = R.Command(
            "cmd-direct-forged",
            "ws",
            S.ActorIdentity("system", S.ActorKind.SYSTEM, None),
            S.EventType.RETRY_CONSUMED,
            S.FrozenMap.from_items((("retry_budget", latest), ("budget_id", "rb-timeout-1"))),
            st2.event_head_hash,
            None,
            "rb-timeout-1",
        )
        assert cp2._submit_internal(direct_cmd).disposition is R.RuntimeDisposition.DENIED
        with pytest.raises(ValueError, match="non-canonical retry budget_id"):
            worker.consume_retry(cp2, "ws", "rb:noncanonical", S.digest("sclass/f/v1", "x"))
        store2.close()
    finally:
        boundary.exit(ctx)


def test_wi131_cancel_and_recovery_from_active_lease(tmp_path: pathlib.Path) -> None:
    capable, reason = check_delegated_cgroup_v2_available()
    assert capable, f"Real Linux bwrap+cgroup v2 required: {reason}"

    ws = tmp_path / "ws_cancel"
    ws.mkdir()
    db_path = tmp_path / "cancel.sqlite"
    store = R.SQLiteEventStore(str(db_path))
    cp = R.SClassControlPlane(store)

    boundary = R.LinuxExecutionBoundary(str(ws))
    worker = SubprocessToolWorker(boundary=boundary)
    req = _make_sample_authorized_request(request_id="req-cancel-1", fencing_token=1)
    handle = R.LocalWorkspaceSnapshotHandle(ws, "ws", "snap-1", 1)
    ctx = boundary.enter(req, handle)
    try:
        worker.cancel(req.request_id, "user abort")
        assert worker.heartbeat(req.request_id) is S.WorkerHealth.EXITED
        assert worker.get_lifecycle_record(req.request_id).state is WorkerLifecycleState.CANCELLED
        with pytest.raises(PermissionError, match="cancelled"):
            worker.execute(req, ctx, handle, argv=[sys.executable, "-c", "print(1)"], budget=_budget())
    finally:
        boundary.exit(ctx)
    store.close()


@pytest.mark.parametrize("stage,expected_spec", KILL_MATRIX_STAGES, ids=[s for s, _ in KILL_MATRIX_STAGES])
def test_wi135_kill_matrix_stage_sigkill_and_replay_parity(
    tmp_path: pathlib.Path, stage: str, expected_spec: dict
) -> None:
    capable, reason = check_delegated_cgroup_v2_available()
    assert capable, f"Real Linux bwrap+cgroup v2 required: {reason}"

    row = run_kill_matrix_stage(tmp_path, stage, expected_spec)
    assert row["child_exit_code"] == -signal.SIGKILL, f"{stage} did not terminate by SIGKILL: {row}"
    assert row["replay_digest_equals_live_digest"] is True, f"{stage} digest mismatch: {row}"
    assert row["event_sequence"] == expected_spec["seq"]
    assert row["last_event"] == expected_spec["last_event"]
    assert row["lease_state"] == expected_spec["lease"]
    assert row["budget_state"] == expected_spec["budget"]
    assert row["generation_status"] == expected_spec["gen"]
    assert row["worker_liveness"] == expected_spec["liveness"]
    assert row["recovery_outcome"] == expected_spec["recovery"]
    assert row["match"] is True


def test_wi135_kill_matrix_prints_table_k(tmp_path: pathlib.Path, capsys: pytest.CaptureFixture[str]) -> None:
    rows = run_kill_matrix(tmp_path)
    assert len(rows) == 11
    assert all(r["match"] for r in rows), f"Kill matrix mismatches: {[r for r in rows if not r['match']]}"
    table = format_table_k(rows)
    print(table)
    out = capsys.readouterr().out
    assert "K0_request_admitted" in out
    assert "K10_lease_released" in out
