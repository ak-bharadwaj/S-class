"""Behavioural kill tests added in X3 Final Closure."""
from __future__ import annotations

from sclass.config.canonical import QUALIFIED_EVALUATOR_BOUNDARY
from sclass.product.gate import GateState
from sclass.product.gate_evaluator import _evaluate_f5_gate_impl


def test_evaluate_f5_gate_impl_default_budget_exhausted_is_false() -> None:
    """Kill gate_evaluator-M0061 directly without relying on caller precondition."""
    res = _evaluate_f5_gate_impl(
        phase="P1",
        canonical_state_binding={"target": "t1", "policy_version": "p1"},
        pinned_guidance={"skill": "s1"},
        policy_version="p1",
        evaluator_version="ev1",
        evaluation_instant="2026-12-21T00:00:00Z",
        kernel_decision="ALLOW",
        caller_authority=QUALIFIED_EVALUATOR_BOUNDARY,
    )
    # Default budget_exhausted=False must yield SATISFIED (True yields BLOCKED_ON_HUMAN/MISSING).
    assert res.state is GateState.SATISFIED, f"Unexpected state: {res.state} ({res.product_gate})"
    assert res.combined == "SATISFIED"
    assert res.action_result == "ALLOWED"
