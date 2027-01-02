"""X3 Batch B1: Exact-outcome mutation-kill and branch-closure tests for src/sclass/product/registry_adapters.py."""
from __future__ import annotations

import pytest

from sclass.config.canonical import QUALIFIED_EVALUATOR_BOUNDARY as AUTH
from sclass.product import registry_adapters as ra
from sclass.product.f4_lane_selection import DepthLevel
from sclass.product.gate import GateOutput, GateState
from sclass.product.metrics import ProductMetricEnvelope

_DIG_1 = "sha256:" + "1" * 64
_DIG_2 = "sha256:" + "2" * 64
_ZERO = "sha256:" + "0" * 64

_ALL_ADAPTER_FNS = (
    ("PD-CH5-003", ra.evaluate_pd_ch5_003),
    ("PD-CH5-004", ra.evaluate_pd_ch5_004),
    ("PD-CH5-005", ra.evaluate_pd_ch5_005),
    ("PD-CH5-006", ra.evaluate_pd_ch5_006),
    ("PD-CH5-007", ra.evaluate_pd_ch5_007),
    ("PD-CH5-008", ra.evaluate_pd_ch5_008),
    ("PD-CH5-009", ra.evaluate_pd_ch5_009),
    ("PD-CH5-010", ra.evaluate_pd_ch5_010),
    ("PD-F1-001", ra.evaluate_pd_f1_001),
    ("PD-F1-002", ra.evaluate_pd_f1_002),
    ("PD-F1-003", ra.evaluate_pd_f1_003),
    ("PD-F1-004", ra.evaluate_pd_f1_004),
    ("PD-F1-005", ra.evaluate_pd_f1_005),
    ("PD-F2-001", ra.evaluate_pd_f2_001),
    ("PD-F2-002", ra.evaluate_pd_f2_002),
    ("PD-F2-005", ra.evaluate_pd_f2_005),
    ("PD-F2-007", ra.evaluate_pd_f2_007),
    ("PD-F3-001", ra.evaluate_pd_f3_001),
    ("PD-F3-002", ra.evaluate_pd_f3_002),
    ("PD-F3-003", ra.evaluate_pd_f3_003),
    ("PD-F3-004", ra.evaluate_pd_f3_004),
    ("PD-F3-005", ra.evaluate_pd_f3_005),
    ("PD-F3-006", ra.evaluate_pd_f3_006),
    ("PD-F4-001", ra.evaluate_pd_f4_001),
    ("PD-F4-002", ra.evaluate_pd_f4_002),
    ("PD-F4-003", ra.evaluate_pd_f4_003),
    ("PD-F4-004", ra.evaluate_pd_f4_004),
    ("PD-F4-005", ra.evaluate_pd_f4_005),
    ("PD-F4-006", ra.evaluate_pd_f4_006),
    ("PD-F5-001", ra.evaluate_pd_f5_001),
    ("PD-F5-002", ra.evaluate_pd_f5_002),
    ("PD-F5-003", ra.evaluate_pd_f5_003),
    ("PD-F5-004", ra.evaluate_pd_f5_004),
    ("PD-F5-005", ra.evaluate_pd_f5_005),
    ("PD-F6-001", ra.evaluate_pd_f6_001),
    ("PD-F6-002", ra.evaluate_pd_f6_002),
    ("PD-F6-003", ra.evaluate_pd_f6_003),
    ("PD-F6-004", ra.evaluate_pd_f6_004),
    ("PD-F6-005", ra.evaluate_pd_f6_005),
    ("PD-F6-006", ra.evaluate_pd_f6_006),
    ("PD-F7-001", ra.evaluate_pd_f7_001),
    ("PD-F7-002", ra.evaluate_pd_f7_002),
    ("PD-F7-003", ra.evaluate_pd_f7_003),
    ("PD-F7-004", ra.evaluate_pd_f7_004),
    ("PD-F7-005", ra.evaluate_pd_f7_005),
    ("PD-F7-006", ra.evaluate_pd_f7_006),
    ("PD-F8-001", ra.evaluate_pd_f8_001),
    ("PD-F8-002", ra.evaluate_pd_f8_002),
    ("PD-F8-003", ra.evaluate_pd_f8_003),
    ("PD-F8-004", ra.evaluate_pd_f8_004),
    ("PD-F9-001", ra.evaluate_pd_f9_001),
    ("PD-F9-002", ra.evaluate_pd_f9_002),
    ("PD-F9-003", ra.evaluate_pd_f9_003),
    ("PD-F9-004", ra.evaluate_pd_f9_004),
    ("PD-CH2-053", ra.evaluate_pd_ch2_053),
)


def _assert_missing(out: GateOutput, must_id: str, detail: str) -> None:
    assert out.state is GateState.MISSING
    assert out.must_id == must_id
    assert out.failures == [f"MISSING[{must_id}]"]
    assert out.detail == detail


@pytest.mark.parametrize(("must_id", "fn"), _ALL_ADAPTER_FNS)
def test_all_adapters_fail_closed_on_auth_and_empty_mapping(must_id: str, fn) -> None:
    """Kills auth-fail, require-mapping, early_return_remove, and bool_op_swap across all 55 adapters."""
    for bad_ev, bad_auth, expected_detail in (
        ({"x": 1}, "forged", "Caller lacks qualified evaluator authority"),
        ({}, AUTH, "Evidence must be a non-empty Mapping"),
        ("not-a-mapping", AUTH, "Evidence must be a non-empty Mapping"),
    ):
        out = fn(bad_ev, authority=bad_auth)
        assert out.state is GateState.MISSING
        assert out.must_id == must_id
        assert out.failures == [f"MISSING[{must_id}]"]
        assert out.detail == expected_detail


def test_ch5_cache_and_validation_adapters_exact() -> None:
    # _validate_cache_tuple_digests + cache_key provided + cached_guidance_digest provided (220->225, 229->232)
    base_entry = {
        "phase": "P1",
        "canonical_state_binding": {"policy_version": "v1"},
        "task_ref": "t1",
        "spec_anchor_digest": _DIG_1,
        "input_digests": [_DIG_2],
        "pinned_guidance": "guidance-v1",
        "policy_version": "v1",
        "evaluator_version": "e1",
        "evaluation_instant": "2026-12-21T00:00:00Z",
    }
    bad_spec = dict(base_entry, spec_anchor_digest=_ZERO)
    _assert_missing(
        ra.evaluate_pd_ch5_003({"guidance_binding_checked": True, "evaluation_tuple": bad_spec}, authority=AUTH),
        "PD-CH5-003",
        "spec_anchor_digest must be a valid non-zero lowercase sha256 digest",
    )
    bad_indig = dict(base_entry, input_digests=[])
    _assert_missing(
        ra.evaluate_pd_ch5_003({"guidance_binding_checked": True, "evaluation_tuple": bad_indig}, authority=AUTH),
        "PD-CH5-003",
        "input_digests must be a non-empty digest sequence",
    )
    bad_indig_item = dict(base_entry, input_digests=[_ZERO])
    _assert_missing(
        ra.evaluate_pd_ch5_003({"guidance_binding_checked": True, "evaluation_tuple": bad_indig_item}, authority=AUTH),
        "PD-CH5-003",
        "input_digests[0] must be a valid non-zero lowercase sha256 digest",
    )
    bad_pg_empty = dict(base_entry, pinned_guidance="  ")
    _assert_missing(
        ra.evaluate_pd_ch5_003({"guidance_binding_checked": True, "evaluation_tuple": bad_pg_empty}, authority=AUTH),
        "PD-CH5-003",
        "pinned_guidance must be a non-empty string",
    )
    bad_pg_zero = dict(base_entry, pinned_guidance=_ZERO)
    _assert_missing(
        ra.evaluate_pd_ch5_003({"guidance_binding_checked": True, "evaluation_tuple": bad_pg_zero}, authority=AUTH),
        "PD-CH5-003",
        "pinned_guidance must not be a zero or malformed digest",
    )
    # Cross-MUST discriminator rejection
    _assert_missing(
        ra.evaluate_pd_ch5_003({"cache_tuple_completeness_checked": True}, authority=AUTH),
        "PD-CH5-003",
        "unexpected cross-MUST evidence keys for PD-CH5-003: ['cache_tuple_completeness_checked']",
    )
    _assert_missing(
        ra.evaluate_pd_ch5_003({"phase": "P1"}, authority=AUTH),
        "PD-CH5-003",
        "PD-CH5-003 requires guidance_binding_checked=True",
    )
    # cached_entry invalid digest (L211)
    _assert_missing(
        ra.evaluate_pd_ch5_003(
            {"guidance_binding_checked": True, "evaluation_tuple": base_entry, "cached_entry": bad_spec},
            authority=AUTH,
        ),
        "PD-CH5-003",
        "spec_anchor_digest must be a valid non-zero lowercase sha256 digest",
    )
    # Explicit cached_guidance_digest + explicit cache_key hits L220->225 and L229->232
    ck = ra._try_cache_key(base_entry)
    assert type(ck) is str and len(ck) == 64
    hit = ra.evaluate_pd_ch5_003(
        {
            "guidance_binding_checked": True,
            "evaluation_tuple": base_entry,
            "cached_entry": base_entry,
            "cached_guidance_digest": "g-same",
            "current_guidance_digest": "g-same",
            "cache_key": ck,
        },
        authority=AUTH,
    )
    assert hit.state is GateState.SATISFIED
    assert hit.detail == "PD-CH5-003 cache hit"
    # Flat tuple fields (kills L199 in_swap)
    flat = dict(base_entry, guidance_binding_checked=True, cached_entry=base_entry)
    flat_out = ra.evaluate_pd_ch5_003(flat, authority=AUTH)
    assert flat_out.state is GateState.SATISFIED
    # PD-CH5-004 empty claim
    _assert_missing(
        ra.evaluate_pd_ch5_004({"claim": "  "}, authority=AUTH),
        "PD-CH5-004",
        "claim must be a non-empty string",
    )
    # PD-CH5-006 empty check_id
    _assert_missing(
        ra.evaluate_pd_ch5_006({"check_id": ""}, authority=AUTH),
        "PD-CH5-006",
        "check_id required",
    )
    # PD-CH5-008 bad args
    _assert_missing(
        ra.evaluate_pd_ch5_008({"binding_digest": _ZERO, "additive_evidence_digest": _DIG_1, "blocker_ids": []}, authority=AUTH),
        "PD-CH5-008",
        "binding_digest, additive_evidence_digest (non-zero lowercase sha256) and blocker_ids list required",
    )
    _assert_missing(
        ra.evaluate_pd_ch5_008({"binding_digest": _DIG_1, "additive_evidence_digest": _DIG_2, "blocker_ids": [], "authoritative_invalidation": "yes"}, authority=AUTH),
        "PD-CH5-008",
        "authoritative_invalidation must be exact bool",
    )
    # PD-CH5-009 bad args
    _assert_missing(
        ra.evaluate_pd_ch5_009({"declared_key_digests": []}, authority=AUTH),
        "PD-CH5-009",
        "declared_key_digests, lookup_digests, cached_result_digest (non-zero lowercase sha256), and dependency_index_completeness required",
    )
    # PD-CH5-010 bad args & boundary 0
    _assert_missing(
        ra.evaluate_pd_ch5_010({"test_run_status": "  "}, authority=AUTH),
        "PD-CH5-010",
        "test_run_status required",
    )
    _assert_missing(
        ra.evaluate_pd_ch5_010({"test_run_status": "PASSED", "retry_count": -1}, authority=AUTH),
        "PD-CH5-010",
        "non-negative retry_count int required",
    )
    _assert_missing(
        ra.evaluate_pd_ch5_010({"test_run_status": "PASSED", "retry_count": 0, "elapsed_ms": -1}, authority=AUTH),
        "PD-CH5-010",
        "non-negative elapsed_ms int required",
    )
    _assert_missing(
        ra.evaluate_pd_ch5_010({"test_run_status": "PASSED", "retry_count": 0, "elapsed_ms": 0, "flaky_disagreement": True}, authority=AUTH),
        "PD-CH5-010",
        "flaky_disagreement must be explicitly False",
    )
    _assert_missing(
        ra.evaluate_pd_ch5_010({"test_run_status": "PASSED", "retry_count": 0, "elapsed_ms": 0, "flaky_disagreement": False, "adapter_result_digest": _ZERO}, authority=AUTH),
        "PD-CH5-010",
        "adapter_result_digest must be a valid non-zero lowercase sha256 digest",
    )


def test_f1_f2_f3_adapters_exact_and_missing_branches() -> None:
    # F1
    _assert_missing(ra.evaluate_pd_f1_001({"x": 1}, authority=AUTH), "PD-F1-001", "PD-F1-001 requires artifact Mapping")
    _assert_missing(
        ra.evaluate_pd_f1_001({"artifact": {"prose": "hello"}}, authority=AUTH),
        "PD-F1-001",
        "Descriptive prose alone cannot satisfy a mechanical representation obligation",
    )
    # Nested artifact dict (kills 450->451)
    f1_nested = ra.evaluate_pd_f1_001({"artifact": {"artifact": {"contract": "ok"}}}, authority=AUTH)
    assert isinstance(f1_nested, GateOutput)
    _assert_missing(ra.evaluate_pd_f1_002({"independent_verifier_id": "  "}, authority=AUTH), "PD-F1-002", "PD-F1-002 requires non-empty independent_verifier_id")
    _assert_missing(ra.evaluate_pd_f1_002({"independent_verifier_id": "v1", "artifact": {}}, authority=AUTH), "PD-F1-002", "PD-F1-002 requires artifact.agent_result and independent_verifier_result")
    _assert_missing(ra.evaluate_pd_f1_003({"required_representation": "  "}, authority=AUTH), "PD-F1-003", "PD-F1-003 requires non-empty required_representation")
    _assert_missing(ra.evaluate_pd_f1_004({"adapter_adequacy_verified": False}, authority=AUTH), "PD-F1-004", "PD-F1-004 requires adapter_adequacy_verified=True")
    _assert_missing(ra.evaluate_pd_f1_004({"adapter_adequacy_verified": True, "artifact": {"positive": 1}}, authority=AUTH), "PD-F1-004", "PD-F1-004 requires artifact positive and negative cases")
    _assert_missing(ra.evaluate_pd_f1_005({"confirmed_artifact": {}}, authority=AUTH), "PD-F1-005", "PD-F1-005 requires confirmed_artifact and structural_diff_procedure")

    # F2
    _assert_missing(ra.evaluate_pd_f2_001({"finite_domain_checked": True}, authority=AUTH), "PD-F2-001", "unexpected cross-MUST evidence keys for PD-F2-001: ['finite_domain_checked']")
    _assert_missing(ra.evaluate_pd_f2_001({"spec": "bad", "grammar_checked": True}, authority=AUTH), "PD-F2-001", "spec must be a Mapping")
    _assert_missing(ra.evaluate_pd_f2_001({"spec": {}, "grammar_checked": True}, authority=AUTH), "PD-F2-001", "consumer must be provided")
    _assert_missing(ra.evaluate_pd_f2_007({"bindings": {}}, authority=AUTH), "PD-F2-007", "bindings Mapping required")

    # F3: representations branch (630->634, 635->636, 635->639)
    _assert_missing(
        ra.evaluate_pd_f3_003({"representations": ["only-one"]}, authority=AUTH),
        "PD-F3-003",
        "structured_a/structured_b or two representations required",
    )
    f3_two = ra.evaluate_pd_f3_003({"representations": [{"a": 1}, {"a": 1}]}, authority=AUTH)
    assert f3_two.state is GateState.SATISFIED
    # F3-004
    _assert_missing(ra.evaluate_pd_f3_004({"x": 1}, authority=AUTH), "PD-F3-004", "canonical_structured_form_digest required")
    # F3-005 conflicting digest keys (673->674)
    _assert_missing(
        ra.evaluate_pd_f3_005({"claimed_content_digest": _DIG_1, "expected_digest": _DIG_2}, authority=AUTH),
        "PD-F3-005",
        "conflicting claimed digest keys supplied",
    )
    # F3-006 confirmation is None (688->689) and non-mapping
    f3_6_none = ra.evaluate_pd_f3_006({"confirmation": None}, authority=AUTH)
    assert f3_6_none.state is GateState.BLOCKED_ON_HUMAN
    assert f3_6_none.must_id == "PD-F3-006"
    assert f3_6_none.failures == ["BLOCKED_ON_HUMAN[PD-F3-006]"]
    assert f3_6_none.explain == {"reason": "surface_not_admissible", "confirmation_surface": None}
    _assert_missing(ra.evaluate_pd_f3_006({"confirmation": "bad"}, authority=AUTH), "PD-F3-006", "confirmation must be a Mapping")


def test_f4_f5_f6_f7_f8_f9_ch2_053_adapters_exact_and_missing_branches() -> None:
    # F4: canonical_profile_revision rejected (718->719), depth bound check (D0..D5 only)
    _assert_missing(
        ra.evaluate_pd_f4_001({"canonical_profile_revision": 1}, authority=AUTH),
        "PD-F4-001",
        "Caller cannot supply canonical_profile_revision; must come from canonical profile record",
    )
    _assert_missing(
        ra.evaluate_pd_f4_001({"profile_derived_depth": "D6", "policy_floor": "D1", "lane_selection_mode": "deterministic"}, authority=AUTH),
        "PD-F4-001",
        "PD-F4-001 'profile_derived_depth' has invalid depth value: 'D6'",
    )
    _assert_missing(
        ra.evaluate_pd_f4_001({"profile_derived_depth": "D1", "policy_floor": "D999", "lane_selection_mode": "deterministic"}, authority=AUTH),
        "PD-F4-001",
        "PD-F4-001 'policy_floor' has invalid depth value: 'D999'",
    )
    _assert_missing(
        ra.evaluate_pd_f4_001({"profile_derived_depth": "D1", "policy_floor": "D1", "lane_selection_mode": "manual"}, authority=AUTH),
        "PD-F4-001",
        "PD-F4-001 requires lane_selection_mode='deterministic'",
    )
    _assert_missing(
        ra.evaluate_pd_f4_002({"profile_derived_depth": "D1", "policy_floor": "D1", "floor_enforcement_checked": False}, authority=AUTH),
        "PD-F4-002",
        "PD-F4-002 requires floor_enforcement_checked=True",
    )
    # F4-003, F4-004, F4-005 exact validation messages
    _assert_missing(
        ra.evaluate_pd_f4_003({"profile_derived_depth": "D1", "policy_floor": "D1", "f1_artifact_class": ""}, authority=AUTH),
        "PD-F4-003",
        "PD-F4-003 requires f1_artifact_class, f1_required_representation, and bool ddl_present",
    )
    _assert_missing(
        ra.evaluate_pd_f4_004({"profile_derived_depth": "D1", "policy_floor": "D1", "depth": ""}, authority=AUTH),
        "PD-F4-004",
        "PD-F4-004 requires non-empty str depth and bool budget_exhausted",
    )
    _assert_missing(
        ra.evaluate_pd_f4_005({"profile_derived_depth": "D1", "policy_floor": "D1", "replayed_profile_revision": "1"}, authority=AUTH),
        "PD-F4-005",
        "PD-F4-005 requires int replayed_profile_revision and recorded_lane",
    )
    # F4-006: extra keys (799->800), bad types, bad depth, DepthLevel claimed (L822 not_drop), matching claimed (825->830)
    _assert_missing(ra.evaluate_pd_f4_006({"bogus": 1}, authority=AUTH), "PD-F4-006", "unexpected cross-MUST/unknown keys for PD-F4-006: ['bogus']")
    _assert_missing(ra.evaluate_pd_f4_006({"policy_floor": 1, "profile_depth": "D1"}, authority=AUTH), "PD-F4-006", "policy_floor and profile_depth strings/DepthLevel required")
    _assert_missing(ra.evaluate_pd_f4_006({"policy_floor": "D9", "profile_depth": "D1"}, authority=AUTH), "PD-F4-006", "invalid depth level: policy_floor='D9', profile_depth='D1'")
    f4_6_ok = ra.evaluate_pd_f4_006({"policy_floor": DepthLevel.D2, "profile_depth": DepthLevel.D3, "claimed_effective_depth": DepthLevel.D3}, authority=AUTH)
    assert f4_6_ok.state is GateState.SATISFIED
    assert f4_6_ok.detail == "Effective depth resolved"
    assert f4_6_ok.explain["effective_depth"] == "D3"
    _assert_missing(
        ra.evaluate_pd_f4_006({"policy_floor": "D2", "profile_depth": "D3", "claimed_effective_depth": "D1"}, authority=AUTH),
        "PD-F4-006",
        "claimed effective depth D1 != resolved D3",
    )

    # F5: cross-MUST keys (861->862, 865->866, 872->873, 889->890, 920->921)
    _assert_missing(ra.evaluate_pd_f5_001({"checks": []}, authority=AUTH), "PD-F5-001", "unexpected cross-MUST keys for PD-F5-001: ['checks']")
    _assert_missing(ra.evaluate_pd_f5_002({"timeout_ms": 10}, authority=AUTH), "PD-F5-002", "unexpected key 'timeout_ms' for PD-F5-002")
    _assert_missing(ra.evaluate_pd_f5_003({"checks": []}, authority=AUTH), "PD-F5-003", "unexpected key 'checks' for PD-F5-003")
    _assert_missing(ra.evaluate_pd_f5_004({"checks": []}, authority=AUTH), "PD-F5-004", "unexpected key 'checks' for PD-F5-004")
    _assert_missing(ra.evaluate_pd_f5_005({"timeout_ms": 10}, authority=AUTH), "PD-F5-005", "unexpected key 'timeout_ms' for PD-F5-005")
    # F5-003 boundary timeout_ms=0 vs 1, elapsed_ms=-1 vs 0 (kills L878, L880 int_inc)
    f5_base = {
        "phase": "P1",
        "canonical_state_binding": {"target": "t1"},
        "pinned_guidance": "guide-v1",
        "policy_version": "p1",
        "evaluator_version": "e1",
        "evaluation_instant": "2026-12-21T00:00:00Z",
    }
    f5_3_b = ra.evaluate_pd_f5_003(
        dict(f5_base, pinned_evaluator_version="e1", timeout_ms=1, elapsed_ms=0, budget_exhausted=False),
        authority=AUTH,
    )
    assert f5_3_b.state is GateState.SATISFIED
    # F5-004 len==64 non-hex boundary (kills L900 int_inc/len_off_by_one) + len==65 accepted + empty list rejected (L914)
    _assert_missing(
        ra.evaluate_pd_f5_004(dict(f5_base, relevant_input_digests=["g" * 64]), authority=AUTH),
        "PD-F5-004",
        "PD-F5-004 relevant_input_digests must contain valid non-zero digests",
    )
    _assert_missing(
        ra.evaluate_pd_f5_004(dict(f5_base, relevant_input_digests=[]), authority=AUTH),
        "PD-F5-004",
        "PD-F5-004 relevant_input_digests must contain valid non-zero digests",
    )
    f5_4_tok = ra.evaluate_pd_f5_004(dict(f5_base, relevant_input_digests=["g" * 65]), authority=AUTH)
    assert f5_4_tok.state is GateState.SATISFIED
    # F5 missing tuple fields (kills L928 in_swap)
    _assert_missing(
        ra.evaluate_pd_f5_001({"phase": "P1"}, authority=AUTH),
        "PD-F5-001",
        "missing F5 tuple fields: ['canonical_state_binding', 'pinned_guidance', 'policy_version', 'evaluator_version']",
    )
    # F5 bad string & mapping fields (L931, L935)
    _assert_missing(ra.evaluate_pd_f5_001(dict(f5_base, phase="  "), authority=AUTH), "PD-F5-001", "F5 required field 'phase' must be non-empty str")
    _assert_missing(ra.evaluate_pd_f5_001(dict(f5_base, pinned_guidance="x"), authority=AUTH), "PD-F5-001", "F5 required field 'pinned_guidance' must be non-empty Mapping or str, got str")
    # F5 budget_exhausted rejected as cross-MUST key on PD-F5-001 & non-bool rejected on PD-F5-003
    _assert_missing(ra.evaluate_pd_f5_001(dict(f5_base, budget_exhausted="no"), authority=AUTH), "PD-F5-001", "unexpected cross-MUST keys for PD-F5-001: ['budget_exhausted']")
    _assert_missing(
        ra.evaluate_pd_f5_003(dict(f5_base, pinned_evaluator_version="e1", timeout_ms=1, elapsed_ms=0, budget_exhausted="no"), authority=AUTH),
        "PD-F5-003",
        "PD-F5-003 requires pinned_evaluator_version, positive timeout_ms, non-negative elapsed_ms, and budget_exhausted",
    )
    _assert_missing(ra.evaluate_pd_f5_005(dict(f5_base, skill_added_checks="bad"), authority=AUTH), "PD-F5-005", "Invalid type for sequence key 'skill_added_checks': expected Sequence, got str")

    # F6
    _assert_missing(ra.evaluate_pd_f6_001({"x": 1}, authority=AUTH), "PD-F6-001", "PD-F6-001 requires typed_links_checked=True")
    _assert_missing(ra.evaluate_pd_f6_001({"typed_links_checked": True, "spec": "bad"}, authority=AUTH), "PD-F6-001", "spec must be a Mapping")

    # F7
    _assert_missing(ra.evaluate_pd_f7_001({"x": 1}, authority=AUTH), "PD-F7-001", "PD-F7-001 requires claim_structure_checked=True")
    _assert_missing(ra.evaluate_pd_f7_001({"claim_structure_checked": True, "claim": 123}, authority=AUTH), "PD-F7-001", "claim must be ClaimRecord, Mapping, or str")
    _assert_missing(ra.evaluate_pd_f7_006({"post_delta_claim_checked": True, "created_by_delta": True, "claimed_symbols": [], "post_delta_symbols": set()}, authority=AUTH), "PD-F7-006", "non-empty claimed_symbols sequence and post_delta_symbols set required")

    # F8: cross-MUST keys (1168->1169, 1170->1171), budget=0 boundary (L1202), total_bytes exact (L1208)
    _assert_missing(ra.evaluate_pd_f8_001({"expected_digest": _DIG_1}, authority=AUTH), "PD-F8-001", "unexpected key 'expected_digest' for PD-F8-001")
    _assert_missing(ra.evaluate_pd_f8_001({"items": ["a"]}, authority=AUTH), "PD-F8-001", "unexpected non-F8-001 evidence key")
    _assert_missing(ra.evaluate_pd_f8_001({"step_pack_args": {}}, authority=AUTH), "PD-F8-001", "step_pack_args Mapping required")
    f8_2_zero = ra.evaluate_pd_f8_002({"items": ["a"], "item_bytes": {"a": 10}, "precedence": ["a"], "byte_budget": 0}, authority=AUTH)
    assert f8_2_zero.state is GateState.SATISFIED
    assert f8_2_zero.explain["total_bytes"] == 0
    f8_2_ok = ra.evaluate_pd_f8_002({"items": ["a", "b"], "item_bytes": {"a": 4, "b": 9}, "precedence": ["a", "b"], "byte_budget": 6}, authority=AUTH)
    assert f8_2_ok.state is GateState.SATISFIED
    assert f8_2_ok.explain["total_bytes"] == 4
    _assert_missing(ra.evaluate_pd_f8_003({"canonical_state_binding": "b", "anchors": ["a"]}, authority=AUTH), "PD-F8-003", "transcript_present boolean required")
    _assert_missing(ra.evaluate_pd_f8_004({"step_pack_args": {}}, authority=AUTH), "PD-F8-004", "step_pack_args Mapping required")
    _assert_missing(
        ra.evaluate_pd_f8_004(
            {
                "step_pack_args": {
                    "phase": "P1",
                    "task_ref": "t1",
                    "canonical_state_binding": "b",
                    "pinned_skills": ["s1"],
                    "context_budget_bytes": 100,
                    "context_items": ["a"],
                    "item_bytes": {"a": 1},
                    "precedence": ["a"],
                },
                "expected_digest": "",
            },
            authority=AUTH,
        ),
        "PD-F8-004",
        "expected_digest required",
    )

    # F9 / CH5-005 (1296->1297, 1308->1309, 1346->1347, 1363->1364)
    _assert_missing(ra.evaluate_pd_ch5_005({"bogus": 1}, authority=AUTH), "PD-CH5-005", "PD-CH5-005 received unsupported cross-MUST or unknown keys")
    _assert_missing(ra.evaluate_pd_ch5_005({"metric": "m"}, authority=AUTH), "PD-CH5-005", "PD-CH5-005 requires numerator")
    _assert_missing(ra.evaluate_pd_ch5_005({"numerator": 1, "denominator": -1}, authority=AUTH), "PD-CH5-005", "PD-CH5-005 denominator must be non-negative number")
    _assert_missing(ra.evaluate_pd_f9_001({"bogus": 1}, authority=AUTH), "PD-F9-001", "PD-F9-001 accepts only events sequence")
    _assert_missing(ra.evaluate_pd_f9_001({"events": []}, authority=AUTH), "PD-F9-001", "PD-F9-001 requires non-empty events sequence")
    _assert_missing(ra.evaluate_pd_f9_002({"bogus": 1}, authority=AUTH), "PD-F9-002", "PD-F9-002 accepts only envelope")
    _assert_missing(ra.evaluate_pd_f9_003({"paired_evaluation": True}, authority=AUTH), "PD-F9-003", "PD-F9-003 requires exact paired metrics fields")
    _assert_missing(ra.evaluate_pd_f9_004({"canonical_cost": 0}, authority=AUTH), "PD-F9-004", "PD-F9-004 requires exact canonical/agent cost and time fields")
    f9_4_zero = ra.evaluate_pd_f9_004(
        {
            "canonical_cost": 0,
            "canonical_time_seconds": 0,
            "agent_reported_cost": 0,
            "agent_reported_time_seconds": 0,
            "expected_metric_cost": 0,
            "expected_metric_time_seconds": 0,
        },
        authority=AUTH,
    )
    assert f9_4_zero.state is GateState.SATISFIED
    # Direct ProductMetricEnvelope (1346->1347) & invalid envelope
    env_obj = ProductMetricEnvelope(envelope_version="1.0", report={"numerator": 1, "denominator": 1}, event_basis="eb")
    f9_2_env = ra.evaluate_pd_f9_002({"envelope": env_obj}, authority=AUTH)
    assert isinstance(f9_2_env, GateOutput)
    _assert_missing(ra.evaluate_pd_f9_002({"envelope": "bad"}, authority=AUTH), "PD-F9-002", "envelope must be ProductMetricEnvelope or Mapping")

    # PD-CH2-053
    _assert_missing(ra.evaluate_pd_ch2_053({"kernel_release_evaluation": "  "}, authority=AUTH), "PD-CH2-053", "kernel_release_evaluation must be a non-empty string")
    _assert_missing(ra.evaluate_pd_ch2_053({"kernel_release_evaluation": "READY"}, authority=AUTH), "PD-CH2-053", "product_checks_pass is required and cannot be omitted")
    _assert_missing(ra.evaluate_pd_ch2_053({"kernel_release_evaluation": "READY", "product_checks_pass": "yes"}, authority=AUTH), "PD-CH2-053", "product_checks_pass must be an exact boolean")


def test_registry_adapters_remaining_shard0_survivors_and_uncovered() -> None:
    # _with_explain_detail exact branches (L135-146)
    d_keep = GateOutput(state=GateState.MISSING, must_id="M", detail="already", explain={"error": "inner"})
    assert ra._with_explain_detail(d_keep) is d_keep
    d_err = GateOutput(state=GateState.MISSING, must_id="M", detail="", explain={"error": "from-error"})
    d_err_out = ra._with_explain_detail(d_err)
    assert d_err_out.detail == "from-error"
    d_rsn = GateOutput(state=GateState.MISSING, must_id="M", detail="", explain={"reason": "from-reason"})
    d_rsn_out = ra._with_explain_detail(d_rsn)
    assert d_rsn_out.detail == "from-reason"
    d_none = GateOutput(state=GateState.MISSING, must_id="M", detail="", explain={"other": 1})
    assert ra._with_explain_detail(d_none) is d_none
    d_empty = GateOutput(state=GateState.MISSING, must_id="M", detail="", explain={"error": ""})
    assert ra._with_explain_detail(d_empty) is d_empty

    # _validate_cache_tuple_digests uppercase & zero & malformed pinned_guidance (L151, 159, 169-171)
    assert ra._validate_cache_tuple_digests("M", {"spec_anchor_digest": _DIG_1.upper()}) is not None
    assert ra._validate_cache_tuple_digests("M", {"input_digests": [_DIG_1.upper()]}) is not None
    assert ra._validate_cache_tuple_digests("M", {"pinned_guidance": "sha256:" + "0" * 64}) is not None
    assert ra._validate_cache_tuple_digests("M", {"pinned_guidance": "sha256:" + "A" * 64}) is not None
    assert ra._validate_cache_tuple_digests("M", {"pinned_guidance": "0" * 64}) is not None
    assert ra._validate_cache_tuple_digests("M", {"pinned_guidance": "plain-guide-v1"}) is None

    # F4-006 invalid claimed_effective_depth string triggers except branch (L841-842)
    _assert_missing(
        ra.evaluate_pd_f4_006(
            {"policy_floor": "D2", "profile_depth": "D3", "claimed_effective_depth": "NOT_A_DEPTH"},
            authority=AUTH,
        ),
        "PD-F4-006",
        "claimed effective depth NOT_A_DEPTH != resolved D3",
    )

    # F3-003 structured_a / structured_b vs representations exact (L630, L639, L643)
    f3_ab = ra.evaluate_pd_f3_003({"structured_a": {"k": 1}, "structured_b": {"k": 2}}, authority=AUTH)
    assert f3_ab.state is GateState.BLOCKED_ON_HUMAN
    assert f3_ab.must_id == "PD-F3-003"
    assert f3_ab.explain == {"reason": "structured_representation_mismatch", "prose_mechanically_compared": False}
    f3_sa_only = ra.evaluate_pd_f3_003({"structured_a": {"k": 1}}, authority=AUTH)
    assert f3_sa_only.state is GateState.MISSING
    f3_rep_diff = ra.evaluate_pd_f3_003({"representations": [{"k": 1}, {"k": 2}]}, authority=AUTH)
    assert f3_rep_diff.state is GateState.BLOCKED_ON_HUMAN
    assert f3_rep_diff.must_id == "PD-F3-003"
    assert f3_rep_diff.explain == {"reason": "structured_representation_mismatch", "prose_mechanically_compared": False}

    # F3-004 confirmation_event / requirement_confirmation (L655-656)
    f3_4_ev = ra.evaluate_pd_f3_004(
        {"canonical_structured_form_digest": _DIG_1, "confirmation_event": {"confirmed": False}},
        authority=AUTH,
    )
    assert f3_4_ev.state is GateState.BLOCKED_ON_HUMAN
    assert f3_4_ev.must_id == "PD-F3-004"
    assert f3_4_ev.explain == {"reason": "missing_or_empty_source_provenance"}

    # F3-005 matching duplicate digest keys & content mapping copy (L673, L675-677)
    f3_5_match = ra.evaluate_pd_f3_005(
        {"claimed_content_digest": _DIG_1, "expected_digest": _DIG_1, "artifact": {"k": "v"}},
        authority=AUTH,
    )
    assert f3_5_match.state is GateState.MISSING
    assert f3_5_match.must_id == "PD-F3-005"

    # F4 depth key missing & bad type exact (L724-733)
    _assert_missing(
        ra.evaluate_pd_f4_001({"policy_floor": "D1", "lane_selection_mode": "deterministic"}, authority=AUTH),
        "PD-F4-001",
        "PD-F4-001 requires 'profile_derived_depth' (str or DepthLevel)",
    )
    _assert_missing(
        ra.evaluate_pd_f4_001(
            {"profile_derived_depth": 1, "policy_floor": "D1", "lane_selection_mode": "deterministic"},
            authority=AUTH,
        ),
        "PD-F4-001",
        "PD-F4-001 'profile_derived_depth' must be str or DepthLevel, got int",
    )
    # F4 depth boundary D0..D5 accepted by adapter (kills L736 str_empty for each value)
    for d in ("D0", "D1", "D2", "D3", "D4", "D5"):
        res_d = ra.evaluate_pd_f4_001(
            {
                "profile_derived_depth": d,
                "policy_floor": d,
                "lane_selection_mode": "deterministic",
                "requested_lane": "CRITICAL",
            },
            authority=AUTH,
        )
        assert res_d.state is GateState.SATISFIED, d
    # F4-006 policy_floor/profile_depth boundary D0..D5
    for d in ("D0", "D1", "D2", "D3", "D4", "D5"):
        res_f6 = ra.evaluate_pd_f4_006(
            {"policy_floor": d, "profile_depth": d, "claimed_effective_depth": d},
            authority=AUTH,
        )
        assert res_f6.state is GateState.SATISFIED, d

    # F8-001 & F8-004 compile_step_pack failure exact (covers L1197-1198 and L1266-1267)
    _assert_missing(
        ra.evaluate_pd_f8_001({"step_pack_args": {"unexpected_kw": 1}}, authority=AUTH),
        "PD-F8-001",
        "compile_step_pack failed: compile_step_pack() got an unexpected keyword argument 'unexpected_kw'",
    )
    _assert_missing(
        ra.evaluate_pd_f8_004({"step_pack_args": {"unexpected_kw": 1}, "expected_digest": _DIG_1}, authority=AUTH),
        "PD-F8-004",
        "compile_step_pack failed: compile_step_pack() got an unexpected keyword argument 'unexpected_kw'",
    )

    # F8-003 exact explain & digest on SATISFIED (kills L1257)
    f8_3_ok = ra.evaluate_pd_f8_003(
        {"canonical_state_binding": "b1", "anchors": ["a1", "a2"], "transcript_present": False},
        authority=AUTH,
    )
    assert f8_3_ok.state is GateState.SATISFIED
    assert f8_3_ok.detail == "F8 canonical resume valid"
    assert f8_3_ok.explain["step_pack_digest"].startswith("sha256:")
    assert len(f8_3_ok.explain["step_pack_digest"]) == 71

    # F8-004 digest mismatch exact detail (kills L1274)
    pack_args = {
        "phase": "P1",
        "task_ref": "t1",
        "canonical_state_binding": "b",
        "pinned_skills": ["s1"],
        "context_budget_bytes": 100,
        "context_items": ["a"],
        "item_bytes": {"a": 1},
        "precedence": ["a"],
    }
    f8_4_mm = ra.evaluate_pd_f8_004({"step_pack_args": pack_args, "expected_digest": _DIG_1}, authority=AUTH)
    assert f8_4_mm.state is GateState.MISSING
    assert f8_4_mm.must_id == "PD-F8-004"
    assert f"!= expected {_DIG_1}" in (f8_4_mm.detail or "")

    # F9-002 invalid mapping envelope raises inside ProductMetricEnvelope (kills L1375)
    f9_2_bad_env = ra.evaluate_pd_f9_002({"envelope": {"report": "not-a-dict", "event_basis": ""}}, authority=AUTH)
    assert f9_2_bad_env.state is GateState.MISSING
    assert f9_2_bad_env.must_id == "PD-F9-002"
    assert f9_2_bad_env.detail is not None

    # F9-004 negative field exact message (kills L1360)
    _assert_missing(
        ra.evaluate_pd_f9_004(
            {
                "canonical_cost": -1,
                "canonical_time_seconds": 0,
                "agent_reported_cost": 0,
                "agent_reported_time_seconds": 0,
                "expected_metric_cost": 0,
                "expected_metric_time_seconds": 0,
            },
            authority=AUTH,
        ),
        "PD-F9-004",
        "PD-F9-004 field 'canonical_cost' must be non-negative number",
    )

    # PD-F5-004 with pinned_evaluator_version only (no relevant_input_digests)
    f5_base = {
        "phase": "P1",
        "canonical_state_binding": {"target": "t1"},
        "pinned_guidance": "guide-v1",
        "policy_version": "p1",
        "evaluator_version": "e1",
        "evaluation_instant": "2026-12-21T00:00:00Z",
    }
    # B7-R13 / MASTER-ERRATUM-R34 R34-01: missing relevant_input_digests is ALWAYS MISSING even with pinned_evaluator_version
    _assert_missing(
        ra.evaluate_pd_f5_004(dict(f5_base, pinned_evaluator_version="e1"), authority=AUTH),
        "PD-F5-004",
        "PD-F5-004 relevant_input_digests must contain valid non-zero digests",
    )
    _assert_missing(
        ra.evaluate_pd_f5_004(dict(f5_base, pinned_evaluator_version="   "), authority=AUTH),
        "PD-F5-004",
        "PD-F5-004 relevant_input_digests must contain valid non-zero digests",
    )
    _assert_missing(
        ra.evaluate_pd_f5_005(f5_base, authority=AUTH),
        "PD-F5-005",
        "PD-F5-005 requires skill_added_checks, kernel_execution_gate, or kernel_decision",
    )

    # F8-002 exact detail on SATISFIED (kills L1232)
    f8_2_s = ra.evaluate_pd_f8_002(
        {"items": ["a"], "item_bytes": {"a": 1}, "precedence": ["a"], "byte_budget": 1},
        authority=AUTH,
    )
    assert f8_2_s.state is GateState.SATISFIED
    assert f8_2_s.detail == "F8 truncation bounded"

    # F8-001 exact detail on SATISFIED (kills L1202)
    f8_1_s = ra.evaluate_pd_f8_001({"step_pack_args": pack_args}, authority=AUTH)
    assert f8_1_s.state is GateState.SATISFIED
    assert f8_1_s.detail == "F8 step pack compiled"

    # F8-004 exact detail on SATISFIED (kills L1279)
    f8_4_s = ra.evaluate_pd_f8_004(
        {"step_pack_args": pack_args, "expected_digest": f8_1_s.explain["step_pack_digest"]},
        authority=AUTH,
    )
    assert f8_4_s.state is GateState.SATISFIED
    assert f8_4_s.detail == "F8 step pack compiled"

    # _try_cache_key with non-str pinned_guidance dict & exception fallback (kills L122)
    ck = ra._try_cache_key(
        {
            "phase": "P1",
            "canonical_state_binding": {"target": "t1"},
            "task_ref": "t1",
            "spec_anchor_digest": _DIG_1,
            "input_digests": [_DIG_1],
            "pinned_guidance": {"skill": "s1"},
            "policy_version": "p1",
            "evaluator_version": "e1",
            "evaluation_instant": "2026-12-21T00:00:00Z",
        }
    )
    assert isinstance(ck, str) and len(ck) == 64
