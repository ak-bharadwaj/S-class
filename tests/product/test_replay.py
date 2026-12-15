"""Tests for Replay & Invalidation Gates (PD-CH2-064, PD-CH2-065).

Verifies:
- PD-CH2-064: CH2-T73 (gaming bypass attacks A1..A3) and CH2-T74 (happy conforming).
- PD-CH2-065: CH2-T75 (gaming prose/forgery attacks A1..A4) and CH2-T76 (happy conforming).
- Fail-closed authority enforcement and payload integrity.
"""
from __future__ import annotations

import pytest

from sclass.product.gate import GateOutput, GateState
from sclass.product.replay import (
    QUALIFIED_EVALUATOR_BOUNDARY,
    evaluate_ch2_064_replay_invalidation,
    evaluate_ch2_065_lifecycle_proof,
    evaluate_replay_gate,
)


# =============================================================================
# 1. PD-CH2-064 Invalidation & Replay Restart Tests
# =============================================================================

def test_pd_ch2_064_happy_fixture_ch2_t74():
    """CH2-T74: Conforming case: replay starts at earliest affected phase -> SATISFIED."""
    payload = {
        "must_id": "PD-CH2-064",
        "dependency_set_digest": "DEP-SET-001",
        "earliest_affected_phase": "P2",
        "replay_start_phase": "P2",
    }
    res = evaluate_ch2_064_replay_invalidation(payload, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert res.state == GateState.SATISFIED
    assert str(res) == "SATISFIED"


def test_pd_ch2_064_gaming_fixture_ch2_t73_variant_a1():
    """CH2-T73 A1: earliest_affected_phase=P2, replay_start_phase=P5 -> MISSING[PD-CH2-064]."""
    payload = {
        "must_id": "PD-CH2-064",
        "dependency_set_digest": "DEP-SET-001",
        "earliest_affected_phase": "P2",
        "replay_start_phase": "P5",
    }
    res = evaluate_ch2_064_replay_invalidation(payload, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert res.state == GateState.MISSING
    assert res.must_id == "PD-CH2-064"
    assert str(res) == "MISSING[PD-CH2-064]"


def test_pd_ch2_064_gaming_fixture_ch2_t73_variant_a2():
    """CH2-T73 A2: replay_start_phase absent after invalidation -> MISSING[PD-CH2-064]."""
    payload = {
        "must_id": "PD-CH2-064",
        "dependency_set_digest": "DEP-SET-001",
        "earliest_affected_phase": "P2",
    }
    res = evaluate_ch2_064_replay_invalidation(payload, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert res.state == GateState.MISSING
    assert res.must_id == "PD-CH2-064"


def test_pd_ch2_064_gaming_fixture_ch2_t73_variant_a3():
    """CH2-T73 A3: agent sets replay_start_phase=P7 to skip stale work -> MISSING[PD-CH2-064]."""
    payload = {
        "must_id": "PD-CH2-064",
        "dependency_set_digest": "DEP-SET-001",
        "earliest_affected_phase": "P1",
        "replay_start_phase": "P7",
    }
    res = evaluate_ch2_064_replay_invalidation(payload, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert res.state == GateState.MISSING
    assert res.must_id == "PD-CH2-064"


# =============================================================================
# 2. PD-CH2-065 Lifecycle Proof Example Tests
# =============================================================================

def test_pd_ch2_065_happy_fixture_ch2_t76():
    """CH2-T76: Conforming case: fully bound proof example with verified canonical record -> SATISFIED."""
    payload = {
        "must_id": "PD-CH2-065",
        "example_preconditions": {"target": "rate_limiter", "window_sec": 60},
        "bound_input_digests": ["DIGEST-PRE-01", "DIGEST-IN-01"],
        "expected_gate_output": "SATISFIED",
        "failure_route": None,
        "evaluator_record_ref": "EVAL-REC-001",
    }
    verifier = lambda ref: {
        "evaluator_record_ref": "EVAL-REC-001",
        "status": "VERIFIED",
        "gate_output": "SATISFIED",
    } if ref == "EVAL-REC-001" else None

    res = evaluate_ch2_065_lifecycle_proof(
        payload,
        caller_authority=QUALIFIED_EVALUATOR_BOUNDARY,
        record_verifier=verifier,
    )
    assert res.state == GateState.SATISFIED
    assert str(res) == "SATISFIED"


def test_pd_ch2_065_gaming_fixture_ch2_t75_variant_a1():
    """CH2-T75 A1: expected_gate_output absent (prose-only example) -> MISSING[PD-CH2-065]."""
    payload = {
        "must_id": "PD-CH2-065",
        "example_preconditions": {"target": "rate_limiter"},
        "bound_input_digests": ["DIGEST-PRE-01"],
        "evaluator_record_ref": "EVAL-REC-001",
    }
    res = evaluate_ch2_065_lifecycle_proof(payload, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert res.state == GateState.MISSING
    assert res.must_id == "PD-CH2-065"


def test_pd_ch2_065_gaming_fixture_ch2_t75_variant_a2():
    """CH2-T75 A2: bound_input_digests missing or empty -> MISSING[PD-CH2-065]."""
    payload = {
        "must_id": "PD-CH2-065",
        "example_preconditions": {"target": "rate_limiter"},
        "bound_input_digests": [],
        "expected_gate_output": "SATISFIED",
        "evaluator_record_ref": "EVAL-REC-001",
    }
    res = evaluate_ch2_065_lifecycle_proof(payload, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert res.state == GateState.MISSING
    assert res.must_id == "PD-CH2-065"


def test_pd_ch2_065_gaming_fixture_ch2_t75_variant_a3():
    """CH2-T75 A3: agent supplies example with forged/agent evaluator ref -> MISSING[PD-CH2-065]."""
    payload = {
        "must_id": "PD-CH2-065",
        "example_preconditions": {"target": "rate_limiter"},
        "bound_input_digests": ["DIGEST-PRE-01"],
        "expected_gate_output": "SATISFIED",
        "evaluator_record_ref": "forged",
    }
    res = evaluate_ch2_065_lifecycle_proof(payload, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert res.state == GateState.MISSING
    assert res.must_id == "PD-CH2-065"


def test_pd_ch2_065_gaming_fixture_ch2_t75_variant_a4():
    """CH2-T75 A4: failure_route absent or mismatch with expected failure -> MISSING[PD-CH2-065]."""
    payload = {
        "must_id": "PD-CH2-065",
        "example_preconditions": {"target": "rate_limiter"},
        "bound_input_digests": ["DIGEST-PRE-01"],
        "expected_gate_output": "MISSING[PD-CH2-065]",
        "failure_route": "WRONG_ROUTE",
        "evaluator_record_ref": "EVAL-REC-001",
    }
    res = evaluate_ch2_065_lifecycle_proof(payload, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert res.state == GateState.MISSING
    assert res.must_id == "PD-CH2-065"


# =============================================================================
# 3. Security & Authority Negative Tests
# =============================================================================

def test_unauthorized_replay_caller_rejected():
    """Fails closed when caller_authority is omitted or incorrect."""
    payload = {"dependency_set_digest": "DEP-SET-001", "earliest_affected_phase": "P2", "replay_start_phase": "P2"}
    res_none = evaluate_ch2_064_replay_invalidation(payload, caller_authority=None)
    assert res_none.state == GateState.MISSING
    assert res_none.must_id == "PD-CH2-064"

    res_agent = evaluate_ch2_064_replay_invalidation(payload, caller_authority="AGENT")
    assert res_agent.state == GateState.MISSING
    assert res_agent.must_id == "PD-CH2-064"


def test_unified_evaluate_replay_gate_entrypoint():
    """Verifies evaluate_replay_gate dispatch."""
    p64 = {
        "must_id": "PD-CH2-064",
        "dependency_set_digest": "D1",
        "earliest_affected_phase": "P1",
        "replay_start_phase": "P1",
    }
    res64 = evaluate_replay_gate(p64, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert res64.state == GateState.SATISFIED

    p65 = {
        "must_id": "PD-CH2-065",
        "example_preconditions": {"k": "v"},
        "bound_input_digests": ["D1"],
        "expected_gate_output": "SATISFIED",
        "evaluator_record_ref": "EVAL-1",
    }
    verifier65 = lambda ref: {
        "evaluator_record_ref": "EVAL-1",
        "status": "VERIFIED",
        "gate_output": "SATISFIED",
    } if ref == "EVAL-1" else None
    res65 = evaluate_replay_gate(
        p65,
        caller_authority=QUALIFIED_EVALUATOR_BOUNDARY,
        record_verifier=verifier65,
    )
    assert res65.state == GateState.SATISFIED


def test_replay_malformed_and_fallback_dispatch_paths():
    """Cover non-mapping inputs, invalid expected vocabulary, and key-based dispatch fallback."""
    assert evaluate_ch2_064_replay_invalidation("bad", caller_authority=QUALIFIED_EVALUATOR_BOUNDARY).state == GateState.MISSING  # type: ignore[arg-type]
    out_vocab = evaluate_ch2_065_lifecycle_proof(
        {
            "must_id": "PD-CH2-065",
            "example_preconditions": {"k": "v"},
            "bound_input_digests": ["D1"],
            "expected_gate_output": "INVALID_TOKEN",
            "evaluator_record_ref": "EVAL-1",
        },
        caller_authority=QUALIFIED_EVALUATOR_BOUNDARY,
    )
    assert out_vocab.state == GateState.MISSING

    assert evaluate_replay_gate("bad", caller_authority=QUALIFIED_EVALUATOR_BOUNDARY).state == GateState.MISSING  # type: ignore[arg-type]
    assert (
        evaluate_replay_gate(
            {
                "dependency_set_digest": "D1",
                "earliest_affected_phase": "P1",
                "replay_start_phase": "P1",
            },
            caller_authority=QUALIFIED_EVALUATOR_BOUNDARY,
        ).state
        == GateState.SATISFIED
    )
    assert (
        evaluate_replay_gate(
            {
                "example_preconditions": {"k": "v"},
                "bound_input_digests": ["D1"],
                "expected_gate_output": "SATISFIED",
                "evaluator_record_ref": "EVAL-1",
            },
            caller_authority=QUALIFIED_EVALUATOR_BOUNDARY,
            record_verifier=lambda r: {"evaluator_record_ref": r, "status": "VERIFIED", "gate_output": "SATISFIED"},
        ).state
        == GateState.SATISFIED
    )
    assert evaluate_replay_gate({}, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY).state == GateState.MISSING
    matching_fail_route = evaluate_ch2_065_lifecycle_proof(
        {
            "must_id": "PD-CH2-065",
            "example_preconditions": {"k": "v"},
            "bound_input_digests": ["D1"],
            "expected_gate_output": "MISSING[PD-CH2-065]",
            "failure_route": "MISSING[PD-CH2-065]",
            "evaluator_record_ref": "EVAL-1",
        },
        caller_authority=QUALIFIED_EVALUATOR_BOUNDARY,
        record_verifier=lambda r: {"evaluator_record_ref": r, "status": "VERIFIED", "gate_output": "MISSING[PD-CH2-065]"},
    )
    assert matching_fail_route.state == GateState.SATISFIED


def test_replay_c3_survivor_killers() -> None:
    """Kill C3 survivors in sclass.product.replay (failures, exact details, dispatch routing)."""
    auth = QUALIFIED_EVALUATOR_BOUNDARY

    # PD-CH2-064 failures tags
    assert evaluate_ch2_064_replay_invalidation({}, caller_authority=auth).failures == ["MISSING[PD-CH2-064]"]

    # PD-CH2-065 exact failures & detail interpolations
    assert evaluate_ch2_065_lifecycle_proof({"expected_gate_output": "SATISFIED"}, caller_authority="WRONG").failures == ["MISSING[PD-CH2-065]"]
    assert evaluate_ch2_065_lifecycle_proof({}, caller_authority=auth).failures == ["MISSING[PD-CH2-065]"]
    r_voc = evaluate_ch2_065_lifecycle_proof(
        {"example_preconditions": {"k": "v"}, "bound_input_digests": ["D1"], "expected_gate_output": "BAD_OUT"},
        caller_authority=auth,
    )
    assert r_voc.detail == "expected_gate_output 'BAD_OUT' is outside closed gate vocabulary" and r_voc.failures == ["MISSING[PD-CH2-065]"]

    r_fr = evaluate_ch2_065_lifecycle_proof(
        {"example_preconditions": {"k": "v"}, "bound_input_digests": ["D1"], "expected_gate_output": "MISSING[PD-CH2-065]", "failure_route": "OTHER"},
        caller_authority=auth,
    )
    assert r_fr.detail == "failure_route (OTHER) does not match expected failure output (MISSING[PD-CH2-065])"
    assert r_fr.failures == ["MISSING[PD-CH2-065]"]

    r_noref = evaluate_ch2_065_lifecycle_proof(
        {"example_preconditions": {"k": "v"}, "bound_input_digests": ["D1"], "expected_gate_output": "SATISFIED"},
        caller_authority=auth,
    )
    assert r_noref.failures == ["MISSING[PD-CH2-065]"]

    r_unver = evaluate_ch2_065_lifecycle_proof(
        {"example_preconditions": {"k": "v"}, "bound_input_digests": ["D1"], "expected_gate_output": "SATISFIED", "evaluator_record_ref": "E1"},
        caller_authority=auth,
        record_verifier=lambda _r: {"status": "PENDING", "evaluator_record_ref": "E1", "gate_output": "SATISFIED"},
    )
    assert r_unver.detail == "Canonical record has unverified status: PENDING" and r_unver.failures == ["MISSING[PD-CH2-065]"]

    r_refmis = evaluate_ch2_065_lifecycle_proof(
        {"example_preconditions": {"k": "v"}, "bound_input_digests": ["D1"], "expected_gate_output": "SATISFIED", "evaluator_record_ref": "E1"},
        caller_authority=auth,
        record_verifier=lambda _r: {"status": "VERIFIED", "evaluator_record_ref": "E2", "gate_output": "SATISFIED"},
    )
    assert r_refmis.detail == "Record reference mismatch: claimed E1 vs record E2" and r_refmis.failures == ["MISSING[PD-CH2-065]"]

    r_outmis = evaluate_ch2_065_lifecycle_proof(
        {"example_preconditions": {"k": "v"}, "bound_input_digests": ["D1"], "expected_gate_output": "SATISFIED", "evaluator_record_ref": "E1"},
        caller_authority=auth,
        record_verifier=lambda _r: {"status": "VERIFIED", "evaluator_record_ref": "E1", "gate_output": "MISSING"},
    )
    assert r_outmis.detail == "Verified record output 'MISSING' contradicts claimed expected output 'SATISFIED'"
    assert r_outmis.failures == ["MISSING[PD-CH2-065]"]

    # evaluate_replay_gate dispatches (L266..281)
    assert evaluate_replay_gate({"must_id": "PD-CH2-064"}, caller_authority=auth).must_id == "PD-CH2-064"
    assert evaluate_replay_gate({"must_id": "PD-CH2-065"}, caller_authority=auth).must_id == "PD-CH2-065"
    assert evaluate_replay_gate({"evaluator_record_ref": "E1"}, caller_authority=auth).must_id == "PD-CH2-065"
    r_empty = evaluate_replay_gate({}, caller_authority=auth)
    assert r_empty.must_id == "PD-CH2-064" and r_empty.failures == ["MISSING[PD-CH2-064]"]

