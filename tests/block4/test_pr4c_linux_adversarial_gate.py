"""PR 4c tests: WI-130 PD-CH8-008 real Linux boundary producer, negatives with reasons, and single-field twins."""
from __future__ import annotations

import pathlib
import sys

import pytest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
for _p in (REPO_ROOT, REPO_ROOT / "20-RUNTIME", REPO_ROOT / "10-CONFORMANCE", REPO_ROOT / "src"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import sclass_semantics_v6_0_1 as S  # noqa: E402
from sclass_runtime_v6_0_1 import (  # noqa: E402
    BoundaryIsolation,
    BoundaryRunResult,
    Digest,
    IsolationLevel,
    LinuxExecutionBoundary,
    LocalWorkspaceSnapshotHandle,
    ResourceBudget,
)
from sclass.product.gate import GateState  # noqa: E402
from sclass.product.registry import evaluate  # noqa: E402
from sclass.product.workspace_producers import evaluate_prevention_boundary_gate  # noqa: E402
from sclass.workers.harness import SubprocessToolWorker  # noqa: E402
from tests.helpers.qualification_helpers import test_only_registry_authority  # noqa: E402
from tests.helpers.test_boundary import check_delegated_cgroup_v2_available  # noqa: E402
from tests.workers.test_worker_harness import _make_sample_authorized_request  # noqa: E402


def test_pd_ch8_008_real_launched_linux_boundary_positive_and_negatives(tmp_path: pathlib.Path) -> None:
    capable, reason = check_delegated_cgroup_v2_available()
    assert capable, f"Real Linux bwrap+cgroup v2 required: {reason}"

    auth = test_only_registry_authority()
    boundary = LinuxExecutionBoundary(str(tmp_path))
    worker = SubprocessToolWorker(boundary=boundary)

    req = _make_sample_authorized_request(fencing_token=42)
    handle = LocalWorkspaceSnapshotHandle(tmp_path, "ws", "snap-1", 42)
    ctx = boundary.enter(req, handle)
    try:
        assert ctx.isolation is IsolationLevel.CONTAINER
        budget = ResourceBudget(1, 128, 100, 5000, 0, 32, 0, 128, 2, 0, 1)
        work_res = worker.execute(
            req,
            ctx,
            handle,
            _gate_capability=boundary._gate_capability,
            argv=[sys.executable, "-c", "print('boundary-ok')"],
            budget=budget,
        )
        assert work_res.claim_status is S.WorkerClaimStatus.CLAIMED_COMPLETE
        assert worker._last_result is not None
        assert worker._last_result.isolation is BoundaryIsolation.BUBBLEWRAP

        # 1. Positive: real launched bwrap+cgroup v2 boundary -> SATISFIED
        att_pos = evaluate_prevention_boundary_gate(
            worker,
            ctx,
            worker._last_result,
            prevention_claimed=True,
            is_native_ide_activity=False,
            authority=auth,
        )
        out_pos = att_pos["gate_output"]
        assert att_pos["evidence"]["inside_qualified_enforcement_boundary"] is True
        assert att_pos["action_result"] == "SATISFIED"
        assert out_pos.state is GateState.SATISFIED
        assert out_pos.must_id == "PD-CH8-008"

        # 2. Negative 1: prevention claimed OUTSIDE launched boundary -> MISSING + action_result: BLOCKED
        att_out = evaluate_prevention_boundary_gate(
            worker,
            None,
            None,
            prevention_claimed=True,
            is_native_ide_activity=False,
            authority=auth,
        )
        out_out = att_out["gate_output"]
        assert att_out["evidence"]["inside_qualified_enforcement_boundary"] is False
        assert att_out["action_result"] == "BLOCKED"
        assert out_out.state is GateState.MISSING
        assert out_out.must_id == "PD-CH8-008"
        assert "Prevention claimed outside qualified enforcement boundary" in out_out.detail
        assert "action_result: BLOCKED" in out_out.detail

        # Negative 1b: BoundaryIsolation.DENY run result fails closed
        deny_res = BoundaryRunResult(
            BoundaryIsolation.DENY,
            1,
            b"",
            b"",
            False,
            1,
            Digest("sha256:" + "a" * 64),
            Digest("sha256:" + "b" * 64),
        )
        att_deny = evaluate_prevention_boundary_gate(
            worker,
            ctx,
            deny_res,
            prevention_claimed=True,
            is_native_ide_activity=False,
            authority=auth,
        )
        out_deny = att_deny["gate_output"]
        assert att_deny["evidence"]["inside_qualified_enforcement_boundary"] is False
        assert att_deny["action_result"] == "BLOCKED"
        assert out_deny.state is GateState.MISSING
        assert out_deny.must_id == "PD-CH8-008"
        assert "Prevention claimed outside qualified enforcement boundary" in out_deny.detail

        # 3. Negative 2: native IDE activity even WITH authentic boundary -> MISSING + action_result: BLOCKED
        att_ide = evaluate_prevention_boundary_gate(
            worker,
            ctx,
            worker._last_result,
            prevention_claimed=True,
            is_native_ide_activity=True,
            authority=auth,
        )
        out_ide = att_ide["gate_output"]
        assert att_ide["evidence"]["inside_qualified_enforcement_boundary"] is False
        assert att_ide["action_result"] == "BLOCKED"
        assert out_ide.state is GateState.MISSING
        assert out_ide.must_id == "PD-CH8-008"
        assert "is_native_ide_activity must be explicitly False (action_result: BLOCKED)" in out_ide.detail
    finally:
        boundary.exit(ctx)


def test_pd_ch8_008_single_field_twins() -> None:
    auth = test_only_registry_authority()
    base = {
        "prevention_claimed": True,
        "inside_qualified_enforcement_boundary": True,
        "is_native_ide_activity": False,
    }
    assert evaluate("PD-CH8-008", base, authority=auth).state is GateState.SATISFIED

    # Twin A: flip only inside_qualified_enforcement_boundary
    twin_a = dict(base, inside_qualified_enforcement_boundary=False)
    out_a = evaluate("PD-CH8-008", twin_a, authority=auth)
    assert out_a.state is GateState.MISSING
    assert out_a.must_id == "PD-CH8-008"
    assert "Prevention claimed outside qualified enforcement boundary" in out_a.detail

    # Twin B: flip only is_native_ide_activity
    twin_b = dict(base, is_native_ide_activity=True)
    out_b = evaluate("PD-CH8-008", twin_b, authority=auth)
    assert out_b.state is GateState.MISSING
    assert out_b.must_id == "PD-CH8-008"
    assert "is_native_ide_activity must be explicitly False (action_result: BLOCKED)" in out_b.detail
