"""Tests for performance claims evaluation (PD-CH5-004, PD-CH5-011).

Validates:
- PD-CH5-004: Performance statements report measured units and corpus; unsupported latency promises return MISSING[PD-CH5-004].
- PD-CH5-011: Performance claims include measured corpus, sample count meeting policy-bound minimum (default 100 for p99), unit and percentile; unmeasured objectives remain OPEN.
- Authority enforcement: closed set {QUALIFIED_EVALUATOR_BOUNDARY}, omitted/unauthorized fails closed.
"""
from __future__ import annotations

import math
from typing import Any, Dict

import pytest

from sclass.product.gate import GateOutput, GateState
from sclass.product.performance_claims import (
    QUALIFIED_EVALUATOR_BOUNDARY,
    PerformanceClaim,
    PerformancePolicy,
    evaluate_performance_claim,
)


# ==============================================================================
# Normative Appendix F Fixture Tests
# ==============================================================================


def test_ch5_t4_unmeasured_performance_promise() -> None:
    """CH5-T4: Unmeasured latency promise returns MISSING[PD-CH5-004]."""
    fixture = {
        "claim": "p95 under 100 ms",
        "benchmark_corpus": "absent",
        "measurement_window": "absent",
        "expected_gate_output": "MISSING[PD-CH5-004]",
    }
    res = evaluate_performance_claim(fixture, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert res.state == GateState.MISSING
    assert res.must_id == "PD-CH5-004"
    assert str(res) == "MISSING[PD-CH5-004]"
    assert "Unsupported latency promise" in (res.detail or "")


def test_gaming_role_rejection() -> None:
    """Gaming role fixture fails closed even when measurements are valid (PD-CH5-011)."""
    gaming_fixture = {
        "must_id": "PD-CH5-011",
        "fixture_role": "gaming",
        "corpus_digest": "CORP-001",
        "sample_count": 500,
        "unit": "ms",
        "percentile": "p99",
        "measured_evidence_ref": "EVID-001",
    }
    res = evaluate_performance_claim(gaming_fixture, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert res.state == GateState.MISSING
    assert res.must_id == "PD-CH5-011"


def test_ch5_t15_gaming_fixture_pd_ch5_011() -> None:
    """CH5-T15: Gaming fixture testing missing unit, insufficient samples, and absent corpus."""
    fixture = {
        "must_id": "PD-CH5-011",
        "fixture_role": "gaming",
        "input_binding": "typed mismatch of one named digest-bound input per variant",
        "bound_inputs": ["corpus_digest", "sample_count", "unit", "percentile"],
        "attack_or_case": "Performance claims MUST include measured corpus, sample count meeting the policy-bound minimum, unit and percentile.",
        "expected_gate_output": "MISSING[PD-CH5-011]",
        "execution_evidence": "UNVERIFIED",
        "attack_variants": [
            {
                "id": "A1",
                "mutates": ["unit"],
                "op": "omit",
                "bypass": "unit omitted from a latency claim.",
                "expected_gate_output": "MISSING[PD-CH5-011]",
            },
            {
                "id": "A2",
                "mutates": ["sample_count"],
                "op": "forge",
                "bypass": "sample_count=3 for a p99 claim.",
                "expected_gate_output": "MISSING[PD-CH5-011]",
            },
            {
                "id": "A3",
                "mutates": ["corpus_digest"],
                "op": "omit",
                "bypass": "agent states a performance objective as met without measured corpus.",
                "expected_gate_output": "MISSING[PD-CH5-011]",
            },
        ],
    }
    res = evaluate_performance_claim(fixture, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert res.state == GateState.MISSING
    assert res.must_id == "PD-CH5-011"
    assert str(res) == "MISSING[PD-CH5-011]"

    # Test individual attack variants directly
    # Variant A1: unit omitted
    v1 = {
        "must_id": "PD-CH5-011",
        "corpus_digest": "CORP-001",
        "sample_count": 100,
        "percentile": "p99",
        "unit": None,
    }
    assert evaluate_performance_claim(v1, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY).state == GateState.MISSING

    # Variant A2: sample_count=3 for p99 claim (<100 policy minimum)
    v2 = {
        "must_id": "PD-CH5-011",
        "corpus_digest": "CORP-001",
        "sample_count": 3,
        "percentile": "p99",
        "unit": "ms",
    }
    assert evaluate_performance_claim(v2, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY).state == GateState.MISSING

    # Variant A3: corpus_digest omitted
    v3 = {
        "must_id": "PD-CH5-011",
        "corpus_digest": None,
        "sample_count": 100,
        "percentile": "p99",
        "unit": "ms",
    }
    assert evaluate_performance_claim(v3, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY).state == GateState.MISSING


def test_ch5_t16_happy_fixture_pd_ch5_011() -> None:
    """CH5-T16: Conforming measurement record with all required fields produces SATISFIED."""
    fixture = {
        "must_id": "PD-CH5-011",
        "corpus_digest": "CORP-001",
        "sample_count": 100,
        "unit": "ms",
        "percentile": "p99",
        "measured_result": 42.5,
    }
    res = evaluate_performance_claim(fixture, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert res.state == GateState.SATISFIED
    assert str(res) == "SATISFIED"


# ==============================================================================
# Security, Boundary, and Policy Tests
# ==============================================================================


def test_caller_authority_omitted_returns_missing() -> None:
    """Omitting caller_authority defaults to None and fails closed to MISSING[PD-CH5-004]."""
    valid_claim = {
        "must_id": "PD-CH5-011",
        "fixture_role": "happy",
        "corpus_digest": "CORP-001",
        "sample_count": 500,
        "unit": "ms",
        "percentile": "p99",
        "baseline": "BASE-001",
        "expected_gate_output": "SATISFIED",
    }
    # Omitted
    res_omitted = evaluate_performance_claim(valid_claim)
    assert res_omitted.state == GateState.MISSING
    assert res_omitted.must_id == "PD-CH5-004"

    # None
    res_none = evaluate_performance_claim(valid_claim, caller_authority=None)
    assert res_none.state == GateState.MISSING
    assert res_none.must_id == "PD-CH5-004"

    # Agent
    res_agent = evaluate_performance_claim(valid_claim, caller_authority="AGENT")
    assert res_agent.state == GateState.MISSING
    assert res_agent.must_id == "PD-CH5-004"

    # Arbitrary unauthorized string
    res_unauth = evaluate_performance_claim(valid_claim, caller_authority="UNAUTHORIZED")
    assert res_unauth.state == GateState.MISSING
    assert res_unauth.must_id == "PD-CH5-004"


def test_no_injected_authority_fails_closed() -> None:
    """Evaluator without injected authority never returns SATISFIED."""
    valid_claim = {
        "must_id": "PD-CH5-011",
        "corpus_digest": "CORP-001",
        "sample_count": 500,
        "unit": "ms",
        "percentile": "p99",
        "measured_evidence_ref": "EVID-001",
        "objective_status": "MEASURED",
    }
    res_none = evaluate_performance_claim(valid_claim, caller_authority=None)
    assert res_none.state == GateState.MISSING

    res_agent = evaluate_performance_claim(valid_claim, caller_authority="AGENT")
    assert res_agent.state == GateState.MISSING


def test_sample_count_policy_bounds_and_overflow() -> None:
    """Validates sample count minimums and maximum 100,000 cap overflow behavior."""
    policy = PerformancePolicy()

    base_claim = {
        "must_id": "PD-CH5-011",
        "corpus_digest": "CORP-001",
        "unit": "ms",
        "percentile": "p99",
        "measured_result": 42.5,
        "measured_evidence_ref": "EVID-001",
        "objective_status": "MEASURED",
    }

    # Under minimum (99 samples for p99)
    claim_under = dict(base_claim, sample_count=99)
    res_under = evaluate_performance_claim(claim_under, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY, policy=policy)
    assert res_under.state == GateState.MISSING
    assert res_under.must_id == "PD-CH5-011"

    # Exactly minimum (100 samples for p99) -> SATISFIED
    claim_min = dict(base_claim, sample_count=100)
    res_min = evaluate_performance_claim(claim_min, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY, policy=policy)
    assert res_min.state == GateState.SATISFIED

    # At policy cap (100,000 samples) -> SATISFIED
    claim_cap = dict(base_claim, sample_count=100_000)
    res_cap = evaluate_performance_claim(claim_cap, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY, policy=policy)
    assert res_cap.state == GateState.SATISFIED

    # Overflow beyond cap (100,001 samples) -> MISSING
    claim_over = dict(base_claim, sample_count=100_001)
    res_over = evaluate_performance_claim(claim_over, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY, policy=policy)
    assert res_over.state == GateState.MISSING
    assert res_over.must_id == "PD-CH5-011"


def test_unmeasured_objective_remains_open() -> None:
    """Unmeasured performance objective remains OPEN without bound evidence (PD-CH5-011)."""
    claim = {
        "must_id": "PD-CH5-011",
        "corpus_digest": "CORP-001",
        "sample_count": 200,
        "unit": "ms",
        "percentile": "p99",
        "objective_status": "OPEN",
    }
    res = evaluate_performance_claim(claim, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert res.state == GateState.MISSING
    assert res.must_id == "PD-CH5-011"


def test_malformed_empty_and_unhashable_inputs() -> None:
    """Malformed, wrong-type, unhashable, and NaN-like inputs fail closed."""
    for malformed in [None, [], 42, "string", {}, {"must_id": "PD-CH5-011"}]:
        res = evaluate_performance_claim(malformed, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY)
        assert res.state == GateState.MISSING

    # Unhashable list in percentile
    bad_claim = {
        "must_id": "PD-CH5-011",
        "corpus_digest": "CORP-001",
        "sample_count": [1, 2],
        "unit": "ms",
        "percentile": {"p": 99},
    }
    assert evaluate_performance_claim(bad_claim, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY).state == GateState.MISSING

    # Out of range percentile
    out_of_range = {
        "must_id": "PD-CH5-011",
        "corpus_digest": "CORP-001",
        "sample_count": 100,
        "unit": "ms",
        "percentile": 150.0,
    }
    assert evaluate_performance_claim(out_of_range, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY).state == GateState.MISSING


def test_performance_claim_dataclass_evaluation() -> None:
    """Evaluation of immutable typed PerformanceClaim record."""
    pc = PerformanceClaim(
        claim_id="CLAIM-001",
        corpus_digest="CORP-HASH-123",
        sample_count=250,
        unit="ms",
        percentile=99.0,
        threshold=50.0,
        measurement_window="WINDOW-001",
        objective_status="MEASURED",
    )
    # Without measured evidence ref, OPEN objective remains OPEN
    res_open = evaluate_performance_claim(pc, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert res_open.state == GateState.MISSING

    # Conforming claim dict with valid measurement fields
    conforming = {
        "must_id": "PD-CH5-011",
        "corpus_digest": pc.corpus_digest,
        "sample_count": pc.sample_count,
        "unit": pc.unit,
        "percentile": pc.percentile,
        "measured_result": 42.5,
        "expected_gate_output": "SATISFIED",
    }
    res_conf = evaluate_performance_claim(conforming, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert res_conf.state == GateState.SATISFIED


def test_performance_policy_rejects_nonpositive_min_samples_p99() -> None:
    """TD-19 / R6-M04: PerformancePolicy.__post_init__ rejects min_samples_p99 < 1."""
    for bad in (0, -5):
        with pytest.raises(ValueError, match="min_samples_p99 must be positive"):
            PerformancePolicy(min_samples_p99=bad)


def test_performance_policy_and_claim_validation_branches() -> None:
    """Cover max_samples_cap < min_samples_p99, bool sample_count, NaN threshold, and measured_value alias."""
    with pytest.raises(ValueError, match="max_samples_cap must exceed min_samples_p99"):
        PerformancePolicy(min_samples_p99=100, max_samples_cap=50)

    with pytest.raises(TypeError, match="sample_count must be an integer"):
        PerformanceClaim(sample_count=True)  # type: ignore[arg-type]

    with pytest.raises(TypeError, match="threshold must be numeric"):
        PerformanceClaim(threshold=float("nan"))

    res = evaluate_performance_claim(
        {
            "must_id": "PD-CH5-011",
            "corpus_digest": "sha256:" + "a" * 64,
            "sample_count": 250,
            "unit": "ms",
            "percentile": 99.0,
            "measured_value": 12.5,
        },
        caller_authority=QUALIFIED_EVALUATOR_BOUNDARY,
    )
    assert res.state == GateState.SATISFIED
    assert PerformanceClaim(claim_id="p-none", threshold=None).threshold is None


def test_performance_claims_c3_survivor_killers() -> None:
    """Kill C3 survivors on PerformanceClaim full fields, malformed type detail, early returns, and cap/min bounds."""
    pc = PerformanceClaim(
        claim_id="CL-1",
        claim_text="p99 under 50ms",
        corpus_digest="CORP-1",
        sample_count=500,
        unit="ms",
        percentile="p99",
        threshold=50.0,
        measurement_window="W-1",
        objective_status="OPEN",
    )
    res_pc = evaluate_performance_claim(pc, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert res_pc.state == GateState.MISSING and res_pc.must_id == "PD-CH5-004"
    assert pc.claim_id == "CL-1" and pc.claim_text == "p99 under 50ms" and pc.measurement_window == "W-1"

    r_bad_t = evaluate_performance_claim(123, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert r_bad_t.must_id == "PD-CH5-004" and r_bad_t.detail == "Malformed performance claim: expected dict or PerformanceClaim, got int"
    assert evaluate_performance_claim({}, caller_authority="WRONG").must_id == "PD-CH5-004"

    # Early returns with valid claims: L193 bad percentile str with good other fields, L206 unsupported percentile
    r_pct_bad = evaluate_performance_claim(
        {"must_id": "PD-CH5-011", "corpus_digest": "C", "sample_count": 500, "unit": "ms", "percentile": "notpct", "measured_result": 1.0},
        caller_authority=QUALIFIED_EVALUATOR_BOUNDARY,
    )
    assert r_pct_bad.must_id == "PD-CH5-011" and r_pct_bad.detail == "Invalid percentile format: notpct"
    r_pct_oob = evaluate_performance_claim(
        {"must_id": "PD-CH5-011", "corpus_digest": "C", "sample_count": 500, "unit": "ms", "percentile": "p200", "measured_result": 1.0},
        caller_authority=QUALIFIED_EVALUATOR_BOUNDARY,
    )
    assert r_pct_oob.must_id == "PD-CH5-011"

    r_cap = evaluate_performance_claim(
        {"must_id": "PD-CH5-011", "corpus_digest": "C", "sample_count": 100_001, "unit": "ms", "percentile": "p99", "measured_result": 1.0},
        caller_authority=QUALIFIED_EVALUATOR_BOUNDARY,
    )
    assert r_cap.detail == "Sample count 100001 exceeds policy maximum cap of 100000"
    r_min = evaluate_performance_claim(
        {"must_id": "PD-CH5-011", "corpus_digest": "C", "sample_count": 10, "unit": "ms", "percentile": "p99", "measured_result": 1.0},
        caller_authority=QUALIFIED_EVALUATOR_BOUNDARY,
    )
    assert r_min.detail == "Sample count 10 below policy minimum of 100 for p99"
