"""Behavioural kill-tests for stale registry_adapters rows surfaced by CL-class fuzzing."""
from __future__ import annotations

import pathlib
import sys

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
for _p in (REPO_ROOT, REPO_ROOT / "src", REPO_ROOT / "10-CONFORMANCE", REPO_ROOT / "20-RUNTIME"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from sclass.product.gate import GateState  # noqa: E402
from sclass.product.registry_adapters import (  # noqa: E402
    _eval_f1_must,
    _eval_f3_claim_must,
    _eval_f4_must,
    _eval_f5_must,
    _eval_f9_must,
)

AUTH = "QUALIFIED_EVALUATOR"


def test_registry_adapters_f1_f3_f4_f5_f9_dispatch_behavioural_kills() -> None:
    """Behavioural kill-tests for registry_adapters M0397, M0540, M0776, M1026, M1545."""
    # M0397: elif must_id == "PD-F1-005": -> elif True: must NOT mis-dispatch unknown F1 must_id as PD-F1-005
    out_f1 = _eval_f1_must("PD-F1-006", {"prose": "x"}, authority=AUTH)
    assert out_f1.state == GateState.MISSING
    assert out_f1.must_id == "PD-F1-003"

    # M0540: if must_id in _F3_DISCRIMINATORS: -> if True: must NOT raise KeyError for unknown F3 must_id
    out_f3 = _eval_f3_claim_must("PD-F3-999", {"claim": "c"}, authority=AUTH)
    assert out_f3.state == GateState.MISSING
    assert out_f3.must_id == "PD-F3-002"

    # M0776: elif must_id == "PD-F4-005": -> elif True: must NOT mis-dispatch unknown F4 must_id as PD-F4-005
    out_f4 = _eval_f4_must("PD-F4-999", {"profile_derived_depth": "D1", "policy_floor": "D1"}, authority=AUTH)
    assert out_f4.state == GateState.MISSING
    assert out_f4.must_id == "PD-F4-002"
    assert out_f4.detail == "requested_lane is missing from payload"

    # M1026: elif must_id == "PD-F5-005": -> elif True: must NOT mis-dispatch unknown F5 must_id as PD-F5-005
    out_f5 = _eval_f5_must("PD-F5-999", {"rel": ["r1"]}, authority=AUTH)
    assert out_f5.state == GateState.MISSING
    assert out_f5.must_id == "PD-F5-999"
    assert out_f5.detail == "missing F5 tuple fields: ['phase', 'canonical_state_binding', 'pinned_guidance', 'policy_version', 'evaluator_version']"

    # M1545: elif must_id == "PD-F9-004": -> elif True: must NOT mis-dispatch unknown F9 must_id as PD-F9-004
    out_f9 = _eval_f9_must("PD-F9-999", {"envelope": {}}, authority=AUTH)
    assert out_f9.state == GateState.MISSING
    assert out_f9.must_id == "PD-F9-999"
    assert out_f9.detail == "invalid ProductMetricEnvelope: report must be a dictionary representing an Appendix A MetricReport"


def test_predicate_evaluator_m0520_behavioural_kill() -> None:
    """Behavioural kill-test for predicate_evaluator M0520 (L611 and -> or on non-iterable predicate)."""
    from sclass.product.predicate_evaluator import EvaluationOutcome, evaluate_predicate_input

    res = evaluate_predicate_input({"predicate": 123, "schema": {}, "consumer": "f1_adequacy"})
    assert res.outcome == EvaluationOutcome.UNVERIFIED
    assert res.gate_output is not None
    assert res.gate_output.state == GateState.MISSING
    assert res.gate_output.must_id == "PD-F2-001"
    assert res.error == "Parse failure: Unexpected token in atom: Token(type=<TokenType.INTEGER: 'INTEGER'>, value=123)"
