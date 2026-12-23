"""X3 Session S3: Regression tests for approved src/ NameError fixes (trust_model, predicate_evaluator, b2_f4_f8)."""
from __future__ import annotations

import typing

from sclass.config.canonical import QUALIFIED_EVALUATOR_BOUNDARY
from sclass.product import predicate_evaluator as pe
from sclass.product import trust_model as tm
from sclass.product.gate import GateState
from sclass.product.producers import b2_f4_f8


def test_f3_003_check_structured_conflict_authority_behavior() -> None:
    # AGENT authority -> MISSING[PD-F3-003]
    r_agent = tm.check_structured_conflict({"a": 1}, {"a": 1}, authority="AGENT")
    assert r_agent.state == GateState.MISSING
    assert r_agent.must_id == "PD-F3-003"
    assert r_agent.detail == "Caller lacks qualified evaluator authority"
    assert r_agent.failures == ["MISSING[PD-F3-003]"]

    # QUALIFIED_EVALUATOR_BOUNDARY -> real conflict / satisfied result
    r_qual_conflict = tm.check_structured_conflict(
        {"a": 1}, {"a": 2}, prose="matches", authority=QUALIFIED_EVALUATOR_BOUNDARY
    )
    assert r_qual_conflict.state == GateState.BLOCKED_ON_HUMAN
    assert r_qual_conflict.must_id == "PD-F3-003"
    assert r_qual_conflict.explain == {
        "reason": "structured_representation_mismatch",
        "prose_mechanically_compared": False,
    }
    r_qual_ok = tm.check_structured_conflict(
        {"a": 1}, {"a": 1}, prose="conflicts", authority=QUALIFIED_EVALUATOR_BOUNDARY
    )
    assert r_qual_ok.state == GateState.SATISFIED
    assert r_qual_ok.explain == {"prose_mechanically_compared": False}

    # authority=None -> unchanged behavior
    r_none_conflict = tm.check_structured_conflict({"a": 1}, {"a": 2}, prose="matches", authority=None)
    assert r_none_conflict.state == GateState.BLOCKED_ON_HUMAN
    assert r_none_conflict.must_id == "PD-F3-003"
    r_none_ok = tm.check_structured_conflict({"a": 1}, {"a": 1}, prose="conflicts", authority=None)
    assert r_none_ok.state == GateState.SATISFIED


def test_evaluate_predicate_gate_non_dispatch_items_behavior() -> None:
    # Satisfied items -> SATISFIED
    r_true = pe.evaluate_predicate_gate(
        [{"predicate": "TRUE"}], authority=QUALIFIED_EVALUATOR_BOUNDARY
    )
    assert r_true.state == GateState.SATISFIED
    assert r_true.must_id == "PD-F2-001"

    r_sat = pe.evaluate_predicate_gate(
        [{"predicate": "x == 1", "schema": {"x": [1, 2]}}],
        authority=QUALIFIED_EVALUATOR_BOUNDARY,
    )
    assert r_sat.state == GateState.SATISFIED
    assert r_sat.must_id == "PD-F2-001"

    # Contradictory item -> NOT SATISFIED
    r_contra = pe.evaluate_predicate_gate(
        [{"predicate": "x == 1 AND x == 2", "schema": {"x": [1, 2]}}],
        authority=QUALIFIED_EVALUATOR_BOUNDARY,
    )
    assert r_contra.state != GateState.SATISFIED
    assert r_contra.state == GateState.MISSING

    # Invalid predicate item -> NOT SATISFIED
    r_invalid = pe.evaluate_predicate_gate(
        [{"predicate": "???"}], authority=QUALIFIED_EVALUATOR_BOUNDARY
    )
    assert r_invalid.state != GateState.SATISFIED
    assert r_invalid.state == GateState.MISSING
    assert r_invalid.must_id == "PD-F2-001"

    # Non-Mapping item -> NOT SATISFIED
    r_non_map = pe.evaluate_predicate_gate(
        ["not-a-mapping"], authority=QUALIFIED_EVALUATOR_BOUNDARY  # type: ignore[list-item]
    )
    assert r_non_map.state != GateState.SATISFIED
    assert r_non_map.state == GateState.MISSING
    assert r_non_map.must_id == "PD-F2-001"
    assert r_non_map.detail == "Invalid evidence item"


def test_get_type_hints_succeeds_on_affected_functions() -> None:
    for fn in (
        pe.evaluate_pd_f2_003_reference_evaluator_budget,
        pe.evaluate_pd_f2_004_predicate_classification_domains,
        pe.evaluate_pd_f2_006_f2_adapter_differential_match,
        pe.evaluate_predicate_gate,
        tm.check_structured_conflict,
        b2_f4_f8._ceremony_evidence,
        b2_f4_f8._determinism_evidence,
        b2_f4_f8._traceability_evidence,
        b2_f4_f8.produce_pd_f4_001,
    ):
        hints = typing.get_type_hints(fn)
        assert isinstance(hints, dict) and len(hints) >= 1
