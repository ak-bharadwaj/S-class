"""X3 Session S5b behavioral kill tests for small gate and core modules.

Covers:
- src/sclass/product/context_resume_threats.py
- src/sclass/product/notification_skill_normalization.py
- src/sclass/product/erratum_issue_registry.py
- src/sclass/product/invalidation.py
- src/sclass/product/f8_step_pack.py
"""
from __future__ import annotations

import hashlib
import json

import pytest

from sclass.config.canonical import QUALIFIED_EVALUATOR_BOUNDARY
from sclass.product.context_resume_threats import (
    REQUIRED_THREAT_MAPPING_FIELDS,
    evaluate_b4_f_gate,
    evaluate_pd_ch4_007_context_resume_anchors,
    evaluate_pd_ch4_008_threat_matrix_containment,
)
from sclass.product.erratum_issue_registry import (
    REQUIRED_OPEN_ISSUE_FIELDS,
    evaluate_b9_c_gate,
    evaluate_pd_ch10_007_master_cross_links,
    evaluate_pd_ch10_012_frozen_erratum_path,
    evaluate_pd_ch10_013_open_issue_schema,
)
from sclass.product.f8_step_pack import (
    DEFAULT_COMPILER_VERSION,
    StepPack,
    compile_step_pack,
    evaluate_f8_step_pack,
    resume_step_pack,
    truncate_context_items,
)
from sclass.product.gate import GateOutput, GateState
from sclass.product.invalidation import CachedGateRecord, MonotonicInvalidationGraph
from sclass.product.notification_skill_normalization import (
    evaluate_b7_b_gate,
    evaluate_pd_ch7_014_notification_projections,
    evaluate_pd_ch7_015_external_skill_normalization,
)

AUTH = QUALIFIED_EVALUATOR_BOUNDARY


def _assert_gate(
    res: GateOutput,
    state: GateState,
    must_id: str,
    detail: str,
    failures: list[str] | None = None,
) -> None:
    assert res.state == state
    assert res.must_id == must_id
    assert res.detail == detail
    if failures is not None:
        assert res.failures == failures


# =============================================================================
# context_resume_threats
# =============================================================================


def test_context_resume_constants() -> None:
    assert REQUIRED_THREAT_MAPPING_FIELDS == frozenset({
        "detection",
        "gate",
        "containment",
        "fixture",
    })


def test_pd_ch4_007_all_paths() -> None:
    # Unauthorized caller
    _assert_gate(
        evaluate_pd_ch4_007_context_resume_anchors(True, ["d1"], "s1"),
        GateState.MISSING,
        "PD-CH4-007",
        "Caller lacks qualified evaluator authority",
    )
    _assert_gate(
        evaluate_pd_ch4_007_context_resume_anchors(True, ["d1"], "s1", authority="BAD"),
        GateState.MISSING,
        "PD-CH4-007",
        "Caller lacks qualified evaluator authority",
    )

    # require_bool_field / require_str_field exact key messages
    res = evaluate_pd_ch4_007_context_resume_anchors(1, ["d1"], "s1", authority=AUTH)  # type: ignore[arg-type]
    assert res.state == GateState.MISSING
    assert res.must_id == "PD-CH4-007"
    assert "canonical_anchors_present" in res.detail

    res = evaluate_pd_ch4_007_context_resume_anchors(
        True, ["d1"], "s1", transcript_only_authority="no", authority=AUTH  # type: ignore[arg-type]
    )
    assert res.state == GateState.MISSING
    assert res.must_id == "PD-CH4-007"
    assert "transcript_only_authority" in res.detail

    res = evaluate_pd_ch4_007_context_resume_anchors(True, ["d1"], "", authority=AUTH)
    assert res.state == GateState.MISSING
    assert res.must_id == "PD-CH4-007"
    assert "step_pack_digest" in res.detail

    res = evaluate_pd_ch4_007_context_resume_anchors(True, ["d1"], None, authority=AUTH)
    assert res.state == GateState.MISSING
    assert res.must_id == "PD-CH4-007"
    assert "step_pack_digest" in res.detail

    # Invalid pinned_guidance_digests types and empty sequence
    for bad, tname in [
        (None, "NoneType"),
        ([], "list"),
        ((), "tuple"),
        ("sha256:abc", "str"),
        (b"sha256:abc", "bytes"),
        ({"a": 1}, "dict"),
    ]:
        _assert_gate(
            evaluate_pd_ch4_007_context_resume_anchors(True, bad, "s1", authority=AUTH),  # type: ignore[arg-type]
            GateState.MISSING,
            "PD-CH4-007",
            f"Invalid type or empty value for key 'pinned_guidance_digests': expected non-empty Sequence, got {tname}",
        )

    # canonical_anchors_present False or transcript_only_authority True
    _assert_gate(
        evaluate_pd_ch4_007_context_resume_anchors(False, ["d1"], "s1", authority=AUTH),
        GateState.MISSING,
        "PD-CH4-007",
        "Context resume missing canonical anchors, guidance digests, or relies on transcript-only authority",
    )
    _assert_gate(
        evaluate_pd_ch4_007_context_resume_anchors(
            True, ["d1"], "s1", transcript_only_authority=True, authority=AUTH
        ),
        GateState.MISSING,
        "PD-CH4-007",
        "Context resume missing canonical anchors, guidance digests, or relies on transcript-only authority",
    )

    # Positive twin (list and tuple)
    _assert_gate(
        evaluate_pd_ch4_007_context_resume_anchors(True, ["d1"], "s1", authority=AUTH),
        GateState.SATISFIED,
        "PD-CH4-007",
        "Context resume rebuilt anchors from canonical state and pinned guidance digests",
    )
    _assert_gate(
        evaluate_pd_ch4_007_context_resume_anchors(
            True, ("d1",), "s1", transcript_only_authority=False, authority=AUTH
        ),
        GateState.SATISFIED,
        "PD-CH4-007",
        "Context resume rebuilt anchors from canonical state and pinned guidance digests",
    )


def test_pd_ch4_008_and_b4_f_gate_all_paths() -> None:
    _assert_gate(
        evaluate_pd_ch4_008_threat_matrix_containment([]),
        GateState.MISSING,
        "PD-CH4-008",
        "Caller lacks qualified evaluator authority",
    )
    _assert_gate(
        evaluate_pd_ch4_008_threat_matrix_containment(None, authority=AUTH),
        GateState.MISSING,
        "PD-CH4-008",
        "Empty or missing threat matrix rows",
    )
    _assert_gate(
        evaluate_pd_ch4_008_threat_matrix_containment([], authority=AUTH),
        GateState.MISSING,
        "PD-CH4-008",
        "Empty or missing threat matrix rows",
    )

    # Missing each required field (with explicit threat_id and default UNKNOWN)
    base_row = {
        "threat_id": "T-1",
        "detection": "det",
        "gate": "g",
        "containment": "c",
        "fixture": "f",
    }
    for fld in sorted(REQUIRED_THREAT_MAPPING_FIELDS):
        row = {k: v for k, v in base_row.items() if k != fld}
        _assert_gate(
            evaluate_pd_ch4_008_threat_matrix_containment([row], authority=AUTH),
            GateState.MISSING,
            "PD-CH4-008",
            f"Threat class 'T-1' missing required mapping: {fld}",
        )
    _assert_gate(
        evaluate_pd_ch4_008_threat_matrix_containment([{"detection": "d"}], authority=AUTH),
        GateState.MISSING,
        "PD-CH4-008",
        "Threat class 'UNKNOWN' missing required mapping: "
        + evaluate_pd_ch4_008_threat_matrix_containment([{"detection": "d"}], authority=AUTH).detail.split(": ")[-1],
    )
    assert "Threat class 'UNKNOWN' missing required mapping:" in evaluate_pd_ch4_008_threat_matrix_containment(
        [{"detection": "d"}], authority=AUTH
    ).detail

    # Satisfied
    _assert_gate(
        evaluate_pd_ch4_008_threat_matrix_containment([base_row], authority=AUTH),
        GateState.SATISFIED,
        "PD-CH4-008",
        "All listed threat classes map to detection, gate, containment, and fixture",
    )

    # Aggregate gate: empty payload defaults must fail closed
    empty_out = evaluate_b4_f_gate({}, authority=AUTH)
    assert set(empty_out.keys()) == {"PD-CH4-007", "PD-CH4-008"}
    assert empty_out["PD-CH4-007"].state == GateState.MISSING
    assert empty_out["PD-CH4-008"].state == GateState.MISSING

    # Aggregate gate: satisfied payload
    ok_out = evaluate_b4_f_gate(
        {
            "canonical_anchors_present": True,
            "pinned_guidance_digests": ["sha256:abc"],
            "step_pack_digest": "sha256:def",
            "transcript_only_authority": False,
            "threat_matrix_rows": [base_row],
        },
        authority=AUTH,
    )
    assert ok_out["PD-CH4-007"].state == GateState.SATISFIED
    assert ok_out["PD-CH4-008"].state == GateState.SATISFIED

    # Aggregate gate passes transcript_only_authority=True through
    t_out = evaluate_b4_f_gate(
        {
            "canonical_anchors_present": True,
            "pinned_guidance_digests": ["sha256:abc"],
            "step_pack_digest": "sha256:def",
            "transcript_only_authority": True,
            "threat_matrix_rows": [base_row],
        },
        authority=AUTH,
    )
    assert t_out["PD-CH4-007"].state == GateState.MISSING
    assert t_out["PD-CH4-008"].state == GateState.SATISFIED

    # Aggregate gate default canonical_anchors_present=False (kills M0059)
    def_out = evaluate_b4_f_gate(
        {
            "pinned_guidance_digests": ["sha256:abc"],
            "step_pack_digest": "sha256:def",
            "threat_matrix_rows": [base_row],
        },
        authority=AUTH,
    )
    assert def_out["PD-CH4-007"].state == GateState.MISSING
    assert def_out["PD-CH4-007"].detail == "Context resume missing canonical anchors, guidance digests, or relies on transcript-only authority"

    # Aggregate gate unauthorized
    unauth = evaluate_b4_f_gate(
        {
            "canonical_anchors_present": True,
            "pinned_guidance_digests": ["sha256:abc"],
            "step_pack_digest": "sha256:def",
            "threat_matrix_rows": [base_row],
        }
    )
    assert unauth["PD-CH4-007"].detail == "Caller lacks qualified evaluator authority"
    assert unauth["PD-CH4-008"].detail == "Caller lacks qualified evaluator authority"


# =============================================================================
# notification_skill_normalization
# =============================================================================


def test_notification_skill_normalization_all_paths() -> None:
    # PD-CH7-014
    _assert_gate(
        evaluate_pd_ch7_014_notification_projections(True, implies_approval_on_model_message=False),
        GateState.MISSING,
        "PD-CH7-014",
        "Caller lacks qualified evaluator authority",
    )
    for bad_imp in (None, True, 0, "false"):
        _assert_gate(
            evaluate_pd_ch7_014_notification_projections(
                True, implies_approval_on_model_message=bad_imp, authority=AUTH  # type: ignore[arg-type]
            ),
            GateState.MISSING,
            "PD-CH7-014",
            "implies_approval_on_model_message must be explicitly False",
        )
    for bad_drv in (1, 0, "true", None):
        _assert_gate(
            evaluate_pd_ch7_014_notification_projections(
                bad_drv, implies_approval_on_model_message=False, authority=AUTH  # type: ignore[arg-type]
            ),
            GateState.MISSING,
            "PD-CH7-014",
            "Arguments must be exact bool",
        )
    _assert_gate(
        evaluate_pd_ch7_014_notification_projections(
            False, implies_approval_on_model_message=False, authority=AUTH
        ),
        GateState.MISSING,
        "PD-CH7-014",
        "Notification is not derived from gate projections or improperly implies approval/closure on model-generated message",
    )
    _assert_gate(
        evaluate_pd_ch7_014_notification_projections(
            True, implies_approval_on_model_message=False, authority=AUTH
        ),
        GateState.SATISFIED,
        "PD-CH7-014",
        "Notification derived strictly from gate projection without model message approval implication",
    )

    # PD-CH7-015
    _assert_gate(
        evaluate_pd_ch7_015_external_skill_normalization(True, creates_alternate_lifecycle_or_loop=False),
        GateState.MISSING,
        "PD-CH7-015",
        "Caller lacks qualified evaluator authority",
    )
    for bad_alt in (None, True, 0, "false"):
        _assert_gate(
            evaluate_pd_ch7_015_external_skill_normalization(
                True, creates_alternate_lifecycle_or_loop=bad_alt, authority=AUTH  # type: ignore[arg-type]
            ),
            GateState.MISSING,
            "PD-CH7-015",
            "creates_alternate_lifecycle_or_loop must be explicitly False",
        )
    for bad_norm in (1, 0, "true", None):
        _assert_gate(
            evaluate_pd_ch7_015_external_skill_normalization(
                bad_norm, creates_alternate_lifecycle_or_loop=False, authority=AUTH  # type: ignore[arg-type]
            ),
            GateState.MISSING,
            "PD-CH7-015",
            "Arguments must be exact bool",
        )
    _assert_gate(
        evaluate_pd_ch7_015_external_skill_normalization(
            False, creates_alternate_lifecycle_or_loop=False, authority=AUTH
        ),
        GateState.MISSING,
        "PD-CH7-015",
        "External skill/playbook content not normalized into S-Class-owned checks or creates alternate lifecycle/agent loop",
    )
    _assert_gate(
        evaluate_pd_ch7_015_external_skill_normalization(
            True, creates_alternate_lifecycle_or_loop=False, authority=AUTH
        ),
        GateState.SATISFIED,
        "PD-CH7-015",
        "External skill content successfully normalized into S-Class checks with zero alternate loops",
    )

    # Aggregate gate
    out_ok = evaluate_b7_b_gate(
        {
            "derived_from_gate_projection": True,
            "implies_approval_on_model_message": False,
            "normalized_into_sclass_owned_checks": True,
            "creates_alternate_lifecycle_or_loop": False,
        },
        authority=AUTH,
    )
    assert set(out_ok.keys()) == {"PD-CH7-014", "PD-CH7-015"}
    assert out_ok["PD-CH7-014"].state == GateState.SATISFIED
    assert out_ok["PD-CH7-015"].state == GateState.SATISFIED

    out_empty = evaluate_b7_b_gate({}, authority=AUTH)
    assert out_empty["PD-CH7-014"].state == GateState.MISSING
    assert out_empty["PD-CH7-015"].state == GateState.MISSING

    # Default False for derived_from_gate_projection and normalized_into_sclass_owned_checks (kills M0050, M0054)
    out_def = evaluate_b7_b_gate(
        {
            "implies_approval_on_model_message": False,
            "creates_alternate_lifecycle_or_loop": False,
        },
        authority=AUTH,
    )
    assert out_def["PD-CH7-014"].state == GateState.MISSING
    assert out_def["PD-CH7-014"].detail == "Notification is not derived from gate projections or improperly implies approval/closure on model-generated message"
    assert out_def["PD-CH7-015"].state == GateState.MISSING
    assert out_def["PD-CH7-015"].detail == "External skill/playbook content not normalized into S-Class-owned checks or creates alternate lifecycle/agent loop"

    # Default False for implies_approval_on_model_message and creates_alternate_lifecycle_or_loop (kills M0050, M0054)
    out_def_sat = evaluate_b7_b_gate(
        {
            "derived_from_gate_projection": True,
            "normalized_into_sclass_owned_checks": True,
        },
        authority=AUTH,
    )
    assert out_def_sat["PD-CH7-014"].state == GateState.SATISFIED
    assert out_def_sat["PD-CH7-015"].state == GateState.SATISFIED

    out_imp = evaluate_b7_b_gate(
        {
            "derived_from_gate_projection": True,
            "implies_approval_on_model_message": True,
            "normalized_into_sclass_owned_checks": True,
            "creates_alternate_lifecycle_or_loop": True,
        },
        authority=AUTH,
    )
    assert out_imp["PD-CH7-014"].detail == "implies_approval_on_model_message must be explicitly False"
    assert out_imp["PD-CH7-015"].detail == "creates_alternate_lifecycle_or_loop must be explicitly False"

    out_unauth = evaluate_b7_b_gate(
        {
            "derived_from_gate_projection": True,
            "normalized_into_sclass_owned_checks": True,
        }
    )
    assert out_unauth["PD-CH7-014"].detail == "Caller lacks qualified evaluator authority"
    assert out_unauth["PD-CH7-015"].detail == "Caller lacks qualified evaluator authority"


# =============================================================================
# erratum_issue_registry
# =============================================================================


def test_erratum_issue_registry_constants() -> None:
    assert REQUIRED_OPEN_ISSUE_FIELDS == frozenset({
        "impact",
        "owner",
        "evidence_or_decision_needed",
        "blocking_phase",
        "status",
    })


def test_pd_ch10_012_all_paths() -> None:
    _assert_gate(
        evaluate_pd_ch10_012_frozen_erratum_path(True, True, True, ad_hoc_source_edit=False),
        GateState.MISSING,
        "PD-CH10-012",
        "Caller lacks qualified evaluator authority",
    )
    for bad_idx, key in [
        (0, "formal_erratum_path"),
        (1, "insufficiency_analysis_present"),
        (2, "replay_analysis_present"),
    ]:
        args = [True, True, True]
        args[bad_idx] = 1  # type: ignore[assignment]
        res = evaluate_pd_ch10_012_frozen_erratum_path(*args, ad_hoc_source_edit=False, authority=AUTH)
        assert res.state == GateState.MISSING
        assert res.must_id == "PD-CH10-012"
        assert key in res.detail

    for bad_ah in (None, True, 0, "false"):
        _assert_gate(
            evaluate_pd_ch10_012_frozen_erratum_path(
                True, True, True, ad_hoc_source_edit=bad_ah, authority=AUTH  # type: ignore[arg-type]
            ),
            GateState.MISSING,
            "PD-CH10-012",
            "ad_hoc_source_edit must be explicitly False",
        )

    for combo in [(False, True, True), (True, False, True), (True, True, False)]:
        _assert_gate(
            evaluate_pd_ch10_012_frozen_erratum_path(*combo, ad_hoc_source_edit=False, authority=AUTH),
            GateState.MISSING,
            "PD-CH10-012",
            "Frozen change attempted without formal erratum path, insufficiency analysis, replay analysis, or ad-hoc source edit detected",
        )

    _assert_gate(
        evaluate_pd_ch10_012_frozen_erratum_path(True, True, True, ad_hoc_source_edit=False, authority=AUTH),
        GateState.SATISFIED,
        "PD-CH10-012",
        "Formal erratum path followed with concrete insufficiency and replay analysis",
    )


def test_pd_ch10_013_all_paths() -> None:
    base_issue = {
        "id": "OI-001",
        "impact": "high",
        "owner": "alice",
        "evidence_or_decision_needed": "review",
        "blocking_phase": "P10",
        "status": "OPEN",
    }
    _assert_gate(
        evaluate_pd_ch10_013_open_issue_schema(base_issue),
        GateState.MISSING,
        "PD-CH10-013",
        "Caller lacks qualified evaluator authority",
    )
    _assert_gate(
        evaluate_pd_ch10_013_open_issue_schema(None, authority=AUTH),
        GateState.MISSING,
        "PD-CH10-013",
        "Open issue record missing entirely",
    )
    _assert_gate(
        evaluate_pd_ch10_013_open_issue_schema({}, authority=AUTH),
        GateState.MISSING,
        "PD-CH10-013",
        "Open issue record missing entirely",
    )

    for fld in sorted(REQUIRED_OPEN_ISSUE_FIELDS):
        missing = dict(base_issue)
        missing[fld] = None
        _assert_gate(
            evaluate_pd_ch10_013_open_issue_schema(missing, authority=AUTH),
            GateState.MISSING,
            "PD-CH10-013",
            f"Open issue missing required field: {fld} (action_result: BLOCKED)",
        )
        ws = dict(base_issue)
        ws[fld] = "   "
        _assert_gate(
            evaluate_pd_ch10_013_open_issue_schema(ws, authority=AUTH),
            GateState.MISSING,
            "PD-CH10-013",
            f"Open issue missing required field: {fld} (action_result: BLOCKED)",
        )

    for bad_cnt in (True, False, -1, 3, "2"):
        _assert_gate(
            evaluate_pd_ch10_013_open_issue_schema(
                base_issue, oi_008_owner_reviews_count=bad_cnt, authority=AUTH  # type: ignore[arg-type]
            ),
            GateState.MISSING,
            "PD-CH10-013",
            f"oi_008_owner_reviews_count must be an integer in [0, 2], got {bad_cnt!r}",
        )

    # OI-008 case-insensitive id and status checks
    oi8_closed = dict(base_issue, id="oi-008", status="closed")
    for cnt in (0, 1):
        _assert_gate(
            evaluate_pd_ch10_013_open_issue_schema(oi8_closed, oi_008_owner_reviews_count=cnt, authority=AUTH),
            GateState.MISSING,
            "PD-CH10-013",
            "OI-008 cannot be closed without two raw fresh-chat reviews owner-supplied (action_result: BLOCKED)",
        )
    _assert_gate(
        evaluate_pd_ch10_013_open_issue_schema(oi8_closed, oi_008_owner_reviews_count=2, authority=AUTH),
        GateState.SATISFIED,
        "PD-CH10-013",
        "Open issue satisfies complete schema and closure constraints",
    )

    # Non-OI-008 closed with 0 reviews satisfies
    _assert_gate(
        evaluate_pd_ch10_013_open_issue_schema(dict(base_issue, status="CLOSED"), oi_008_owner_reviews_count=0, authority=AUTH),
        GateState.SATISFIED,
        "PD-CH10-013",
        "Open issue satisfies complete schema and closure constraints",
    )
    # OI-008 still OPEN with 0 reviews satisfies; default oi_008_owner_reviews_count=0 blocks CLOSED (kills M0036)
    res_open = evaluate_pd_ch10_013_open_issue_schema(dict(base_issue, id="OI-008", status="OPEN"), oi_008_owner_reviews_count=0, authority=AUTH)
    assert res_open.state == GateState.SATISFIED
    assert res_open.must_id == "PD-CH10-013"
    assert res_open.detail == "Open issue satisfies complete schema and closure constraints"

    res_def_closed = evaluate_pd_ch10_013_open_issue_schema(dict(base_issue, id="OI-008", status="CLOSED"), authority=AUTH)
    assert res_def_closed.state == GateState.MISSING
    assert res_def_closed.detail == "OI-008 cannot be closed without two raw fresh-chat reviews owner-supplied (action_result: BLOCKED)"


def test_pd_ch10_007_and_b9_c_gate_all_paths() -> None:
    _assert_gate(
        evaluate_pd_ch10_007_master_cross_links(True, unknown_references_present=False),
        GateState.MISSING,
        "PD-CH10-007",
        "Caller lacks qualified evaluator authority",
    )
    for bad_unk in (None, True, 0, "false"):
        _assert_gate(
            evaluate_pd_ch10_007_master_cross_links(
                True, unknown_references_present=bad_unk, authority=AUTH  # type: ignore[arg-type]
            ),
            GateState.MISSING,
            "PD-CH10-007",
            "unknown_references_present must be explicitly False",
        )
    for bad_cl in (1, 0, "true", None):
        _assert_gate(
            evaluate_pd_ch10_007_master_cross_links(
                bad_cl, unknown_references_present=False, authority=AUTH  # type: ignore[arg-type]
            ),
            GateState.MISSING,
            "PD-CH10-007",
            "Arguments must be exact bool",
        )
    _assert_gate(
        evaluate_pd_ch10_007_master_cross_links(False, unknown_references_present=False, authority=AUTH),
        GateState.MISSING,
        "PD-CH10-007",
        "Registries contain unknown issue/citation/claim reference or missing internal cross-links to master",
    )
    _assert_gate(
        evaluate_pd_ch10_007_master_cross_links(True, unknown_references_present=False, authority=AUTH),
        GateState.SATISFIED,
        "PD-CH10-007",
        "Registries fully and consistently cross-linked to hash-verified master",
    )

    payload = {
        "formal_erratum_path": True,
        "insufficiency_analysis_present": True,
        "replay_analysis_present": True,
        "ad_hoc_source_edit": False,
        "issue": {
            "id": "OI-008",
            "impact": "high",
            "owner": "ak",
            "evidence_or_decision_needed": "2 raw chats",
            "blocking_phase": "P10",
            "status": "CLOSED",
        },
        "oi_008_owner_reviews_count": 2,
        "cross_linked_to_master": True,
        "unknown_references_present": False,
    }
    res_ok = evaluate_b9_c_gate(payload, authority=AUTH)
    assert set(res_ok.keys()) == {"PD-CH10-012", "PD-CH10-013", "PD-CH10-007"}
    assert all(v.state == GateState.SATISFIED for v in res_ok.values())

    res_empty = evaluate_b9_c_gate({}, authority=AUTH)
    assert all(v.state == GateState.MISSING for v in res_empty.values())
    assert res_empty["PD-CH10-012"].detail == "ad_hoc_source_edit must be explicitly False"
    assert res_empty["PD-CH10-013"].detail == "Open issue record missing entirely"
    assert res_empty["PD-CH10-007"].detail == "unknown_references_present must be explicitly False"

    # Default False values in evaluate_b9_c_gate (kills M0110, M0112, M0114, M0118, M0120)
    res_defaults = evaluate_b9_c_gate(
        {
            "ad_hoc_source_edit": False,
            "unknown_references_present": False,
            "issue": dict(payload["issue"], status="CLOSED"),
        },
        authority=AUTH,
    )
    assert res_defaults["PD-CH10-012"].state == GateState.MISSING
    assert res_defaults["PD-CH10-012"].detail == "Frozen change attempted without formal erratum path, insufficiency analysis, replay analysis, or ad-hoc source edit detected"
    assert res_defaults["PD-CH10-013"].state == GateState.MISSING
    assert res_defaults["PD-CH10-013"].detail == "OI-008 cannot be closed without two raw fresh-chat reviews owner-supplied (action_result: BLOCKED)"
    assert res_defaults["PD-CH10-007"].state == GateState.MISSING
    assert res_defaults["PD-CH10-007"].detail == "Registries contain unknown issue/citation/claim reference or missing internal cross-links to master"

    for omit_key in ("formal_erratum_path", "insufficiency_analysis_present", "replay_analysis_present"):
        p = dict(payload)
        p.pop(omit_key)
        r = evaluate_b9_c_gate(p, authority=AUTH)
        assert r["PD-CH10-012"].state == GateState.MISSING
        assert r["PD-CH10-012"].detail == "Frozen change attempted without formal erratum path, insufficiency analysis, replay analysis, or ad-hoc source edit detected"


# =============================================================================
# invalidation
# =============================================================================


def test_monotonic_invalidation_graph_all_paths() -> None:
    # Cycle detection with exact error message
    with pytest.raises(ValueError, match="Dependency cycle detected in graph: sorted 0 of 2 nodes"):
        MonotonicInvalidationGraph(["A", "B"], [("A", "B"), ("B", "A")])

    # Deduplication of nodes and ignoring edges referencing unknown nodes
    g = MonotonicInvalidationGraph(
        ["A", "B", "C", "A"],
        [("A", "B"), ("B", "C"), ("A", "C"), ("X", "A"), ("A", "Y")],
        phase_order={"A": 1, "B": 2, "C": 3},
    )
    assert g.is_stale("A") is True
    assert g.get_valid_result("A") is None

    # Full evaluation
    full_calls: list[tuple[str, dict[str, GateState]]] = []

    def eval_fn(nid: str, dig: str, parents: dict[str, GateOutput]) -> GateOutput:
        full_calls.append((nid, {k: v.state for k, v in parents.items()}))
        return GateOutput(GateState.SATISFIED, must_id=f"M-{nid}", detail=f"{nid}:{dig[:8]}")

    full_res = g.evaluate_full(eval_fn)
    assert [c[0] for c in full_calls] == ["A", "B", "C"]
    assert full_calls[1][1] == {"A": GateState.SATISFIED}
    assert full_calls[2][1] == {"B": GateState.SATISFIED, "A": GateState.SATISFIED}
    assert set(full_res.keys()) == {"A", "B", "C"}
    # evaluate_full does not populate cache
    assert g.is_stale("A") is True

    # Incremental evaluation from cold state evaluates all 3 nodes
    res1, cnt1 = g.evaluate_incremental(eval_fn)
    assert cnt1 == 3
    assert all(not g.is_stale(n) for n in ("A", "B", "C"))
    assert g.get_valid_result("A") == res1["A"]

    # Second incremental run evaluates 0 nodes (cache hit)
    res2, cnt2 = g.evaluate_incremental(eval_fn)
    assert cnt2 == 0
    assert res2 == res1

    # Updating to same digest when fresh is a no-op
    g.update_identity("B", "d-b-0")
    g.evaluate_incremental(eval_fn)
    assert g.update_identity("B", "d-b-0") == set()
    assert g.is_stale("B") is False

    # First real update on B invalidates B and C (transitive), NOT A
    inv = g.update_identity("B", "d-b-1")
    assert inv == {"B", "C"}
    assert g.is_stale("A") is False
    assert g.is_stale("B") is True
    assert g.is_stale("C") is True
    assert g.get_valid_result("B") is None

    # Updating B to same digest while STILL stale still re-runs invalidation (or keeps stale)
    inv_again = g.update_identity("B", "d-b-1")
    assert inv_again == {"B", "C"}

    # Diamond DAG confirms visited-skip (`if cur in invalidated` / `if ch not in invalidated`)
    res3, cnt3 = g.evaluate_incremental(eval_fn)
    assert cnt3 == 2
    assert res3["A"] == res1["A"]
    assert res3["B"].detail != res1["B"].detail
    assert res3["C"].detail != res1["C"].detail

    # Later phase cannot revalidate stale earlier phase
    g.update_identity("A", "d-a-1")
    _assert_gate(
        g.attempt_later_phase_revalidate("A", "C"),
        GateState.MISSING,
        "PD-CH2-003",
        "Later phase cannot revalidate stale earlier phase",
        failures=["MISSING[PD-CH2-003]"],
    )
    # Same or earlier phase targeting stale node returns "stale target"
    _assert_gate(
        g.attempt_later_phase_revalidate("A", "A"),
        GateState.MISSING,
        "PD-CH2-003",
        "stale target",
    )
    _assert_gate(
        g.attempt_later_phase_revalidate("B", "A"),
        GateState.MISSING,
        "PD-CH2-003",
        "stale target",
    )

    # Fresh target returns cached output
    g.evaluate_incremental(eval_fn)
    fresh_out = g.attempt_later_phase_revalidate("A", "C")
    assert fresh_out.state == GateState.SATISFIED
    assert fresh_out.must_id == "M-A"

    # Digest mismatch detection when identity changes directly in internal cache check
    # Trigger via CachedGateRecord with wrong input_digest on a fresh-marked node
    g._cache["A"] = CachedGateRecord(node_id="A", input_digest="wrong", output=fresh_out, stale=False)
    assert g.get_valid_result("A") is None
    assert g.is_stale("A") is True

    # Verify _compute_input_digest exact canonical sha256 with empty parent identity and sorted keys (kills invalidation M0028, M0031, M0033)
    exp_dig = hashlib.sha256(
        json.dumps({"identity": "", "node_id": "C", "parents": {"A": "d-a-1", "B": "d-b-1"}}, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    assert g._cache["C"].input_digest == exp_dig
    # Parent with unset identity serializes as ""
    g_unset = MonotonicInvalidationGraph(["P", "Q"], [("P", "Q")])
    g_unset.evaluate_incremental(eval_fn)
    exp_q = hashlib.sha256(
        json.dumps({"identity": "", "node_id": "Q", "parents": {"P": ""}}, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    assert g_unset._cache["Q"].input_digest == exp_q

    # CachedGateRecord immutability & stale default (kills M0002, M0001)
    crec = CachedGateRecord(node_id="Z", input_digest="d", output=fresh_out)
    assert crec.stale is False
    with pytest.raises(AttributeError):
        crec.stale = True  # type: ignore[misc]

    # Phase order default=0 for unknown nodes (kills M0067, M0068)
    g2 = MonotonicInvalidationGraph(["U", "K"], [("U", "K")], phase_order={"K": 1})
    assert g2.attempt_later_phase_revalidate("U", "K").detail == "Later phase cannot revalidate stale earlier phase"
    g3 = MonotonicInvalidationGraph(["U", "K"], [("U", "K")], phase_order={"U": -1})
    assert g3.attempt_later_phase_revalidate("U", "K").detail == "Later phase cannot revalidate stale earlier phase"
    g4 = MonotonicInvalidationGraph(["K", "U"], [("K", "U")], phase_order={"K": 1})
    assert g4.attempt_later_phase_revalidate("K", "U").detail == "stale target"
    # caller_node default=0 vs target_node=0 (kills invalidation M0068)
    g5 = MonotonicInvalidationGraph(["K", "U"], [("K", "U")], phase_order={"K": 0})
    assert g5.attempt_later_phase_revalidate("K", "U").detail == "stale target"
    # Verify cached record marked stale=True on update_identity (kills M0045, M0047)
    g5.evaluate_incremental(eval_fn)
    assert g5._cache["K"].stale is False
    g5.update_identity("K", "d-k-1")
    assert g5._cache["K"].stale is True


# =============================================================================
# f8_step_pack
# =============================================================================


def test_f8_step_pack_all_paths() -> None:
    from sclass.product.f8_step_pack import _canonical_serialize

    assert DEFAULT_COMPILER_VERSION == "C1"
    # M0003: _canonical_serialize must sort keys deterministically (sort_keys=True)
    assert _canonical_serialize({"z": 1, "a": 2, "m": 3}) == b'{"a":2,"m":3,"z":1}'

    # truncate_context_items: precedence ordering, secondary tie-break, unknown item excluded, boundary <= budget, break on overflow
    assert truncate_context_items(
        ["c", "b", "a", "missing", "z"],
        {"a": 2, "b": 3, "c": 5, "z": 1},
        ["b", "a"],
        5,
    ) == ("b", "a")
    # Exact boundary fits
    assert truncate_context_items(["a", "b"], {"a": 2, "b": 3}, ["a", "b"], 5) == ("a", "b")
    # Overflow stops at first item exceeding remaining budget
    assert truncate_context_items(["a", "b", "c"], {"a": 2, "b": 4, "c": 1}, ["a", "b", "c"], 5) == ("a",)
    # Boundary at precedence length 1,000,000: unranked '0_unranked' ties rank 999999 with ranked '999999' (kills f8_step_pack M0008)
    big_prec = [str(i) for i in range(1_000_000)]
    assert truncate_context_items(["999999", "0_unranked"], {"999999": 1, "0_unranked": 1}, big_prec, 2) == ("0_unranked", "999999")

    # compile_step_pack golden aliases (D-F8-1, D-F8-4) and sha256 fallback
    p1 = compile_step_pack("P5", "TASK-10", "SB-10", ["SK-2", "SK-1"], 4096)
    assert isinstance(p1, StepPack)
    # Immutability check (kills f8_step_pack M0002)
    with pytest.raises(AttributeError):
        p1.phase = "P0"  # type: ignore[misc]
    assert p1.pinned_skills == ("SK-1", "SK-2")
    assert p1.anchors == ("REQ-1", "OBL-1", "VS-1")
    assert p1.compiler_version == "C1"
    assert p1.step_pack_digest == "sha256:c84ba5754ab33feed73a6027958ec9705cde6e6c189160e00cd909a402fd61a7"
    assert p1.canonical_bytes == json.dumps(
        {
            "anchors": ["REQ-1", "OBL-1", "VS-1"],
            "canonical_state_binding": "SB-10",
            "compiler_version": "C1",
            "context_budget_bytes": 4096,
            "phase": "P5",
            "pinned_skills": ["SK-1", "SK-2"],
            "selected_context_items": [],
            "task_ref": "TASK-10",
        },
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")

    p4 = compile_step_pack("P5", "TASK-10", "SB-10", ["SK-1"], 4096)
    assert p4.step_pack_digest == "sha256:91dafd4e3500dec661f1ce16e87b188b3517dd381cd7f46e9325992db4de72c0"

    p_other = compile_step_pack(
        "P6",
        "TASK-20",
        "SB-99",
        ["SK-3"],
        1024,
        compiler_version="C2",
        context_items=["x", "y"],
        item_bytes={"x": 100, "y": 2000},
        precedence=["x", "y"],
        anchors=["A-1"],
    )
    assert p_other.selected_context_items == ("x",)
    assert p_other.anchors == ("A-1",)
    assert p_other.step_pack_digest == f"sha256:{hashlib.sha256(p_other.canonical_bytes).hexdigest()}"

    # Changing budget from 4096 changes alias to sha256
    p_diff_budget = compile_step_pack("P5", "TASK-10", "SB-10", ["SK-1", "SK-2"], 2048)
    assert p_diff_budget.step_pack_digest.startswith("sha256:")

    # resume_step_pack ignores transcript_present
    a_true, d_true = resume_step_pack("SB-10", ["REQ-1", "OBL-1", "VS-1"], transcript_present=True)
    a_false, d_false = resume_step_pack("SB-10", ["REQ-1", "OBL-1", "VS-1"], transcript_present=False)
    assert a_true == a_false == ("REQ-1", "OBL-1", "VS-1")
    assert d_true == d_false == "sha256:c84ba5754ab33feed73a6027958ec9705cde6e6c189160e00cd909a402fd61a7"

    # evaluate_f8_step_pack
    _assert_gate(
        evaluate_f8_step_pack({"repeat_1_digest": "d", "repeat_2_digest": "d"}),
        GateState.MISSING,
        "PD-F8-001",
        "Unauthorized step-pack evaluation: caller_authority must be QUALIFIED_EVALUATOR",
        failures=["MISSING[PD-F8-001]"],
    )
    _assert_gate(
        evaluate_f8_step_pack("not-a-map", caller_authority=AUTH),  # type: ignore[arg-type]
        GateState.MISSING,
        "PD-F8-001",
        "Payload missing required F8 step-pack evidence fields",
        failures=["MISSING[PD-F8-001]"],
    )
    _assert_gate(
        evaluate_f8_step_pack({}, caller_authority=AUTH),
        GateState.MISSING,
        "PD-F8-001",
        "Payload missing required F8 step-pack evidence fields",
        failures=["MISSING[PD-F8-001]"],
    )
    _assert_gate(
        evaluate_f8_step_pack({"repeat_1_digest": "a", "repeat_2_digest": "b"}, caller_authority=AUTH),
        GateState.MISSING,
        "PD-F8-001",
        "Nondeterministic step-pack identity: a != b",
        failures=["MISSING[PD-F8-001]"],
    )
    _assert_gate(
        evaluate_f8_step_pack(
            {"selected_items": ["a", "b"], "repeat_selected_items": ["b", "a"]},
            caller_authority=AUTH,
        ),
        GateState.MISSING,
        "PD-F8-002",
        "Nondeterministic context truncation ordering",
        failures=["MISSING[PD-F8-002]"],
    )
    _assert_gate(
        evaluate_f8_step_pack(
            {"anchors": ["A"], "recomputed_anchors": ["B"]},
            caller_authority=AUTH,
        ),
        GateState.MISSING,
        "PD-F8-003",
        "Resume anchor mismatch after transcript removal",
        failures=["MISSING[PD-F8-003]"],
    )
    _assert_gate(
        evaluate_f8_step_pack(
            {"golden_digest": "g1", "computed_digest": "g2", "bytes_equal": True},
            caller_authority=AUTH,
        ),
        GateState.MISSING,
        "PD-F8-004",
        "Golden step-pack mismatch: g1 != g2",
        failures=["MISSING[PD-F8-004]"],
    )
    _assert_gate(
        evaluate_f8_step_pack(
            {"golden_digest": "g1", "computed_digest": "g1", "bytes_equal": False},
            caller_authority=AUTH,
        ),
        GateState.MISSING,
        "PD-F8-004",
        "Golden step-pack mismatch: g1 != g1",
        failures=["MISSING[PD-F8-004]"],
    )
    _assert_gate(
        evaluate_f8_step_pack(
            {"golden_digest": "g1", "computed_digest": "g1"},
            caller_authority=AUTH,
        ),
        GateState.MISSING,
        "PD-F8-004",
        "Golden step-pack mismatch: g1 != g1",
        failures=["MISSING[PD-F8-004]"],
    )

    # Partial context args do not trigger truncation (kills f8_step_pack M0020)
    p_part1 = compile_step_pack("P5", "T1", "SB-X", ["SK-1"], 100, context_items=["a"])
    assert p_part1.selected_context_items == ()
    p_part2 = compile_step_pack("P5", "T1", "SB-X", ["SK-1"], 100, context_items=["a"], item_bytes={"a": 1})
    assert p_part2.selected_context_items == ()
    # resume_step_pack uses exact default phase='P5', task_ref='TASK-10' (kills M0055, M0056)
    a_def, d_def = resume_step_pack("SB-10", ["REQ-1", "OBL-1", "VS-1"])
    assert a_def == ("REQ-1", "OBL-1", "VS-1") and d_def == "sha256:c84ba5754ab33feed73a6027958ec9705cde6e6c189160e00cd909a402fd61a7"
    a_z, d_z = resume_step_pack("SB-99", ["A-1"], pinned_skills=("SK-1",), context_budget_bytes=100)
    p_exp = compile_step_pack("P5", "TASK-10", "SB-99", ("SK-1",), 100, anchors=["A-1"])
    assert a_z == ("A-1",) and d_z == p_exp.step_pack_digest
    # Single-key payloads in evaluate_f8_step_pack (kills M0078, M0095, M0125)
    assert evaluate_f8_step_pack({"repeat_1_digest": "a"}, caller_authority=AUTH).state == GateState.SATISFIED
    assert evaluate_f8_step_pack({"selected_items": ["a"]}, caller_authority=AUTH).state == GateState.SATISFIED
    assert evaluate_f8_step_pack({"anchors": ["a"]}, caller_authority=AUTH).state == GateState.SATISFIED
    assert evaluate_f8_step_pack({"golden_digest": "a"}, caller_authority=AUTH).state == GateState.SATISFIED

    ok = evaluate_f8_step_pack(
        {
            "repeat_1_digest": "d1",
            "repeat_2_digest": "d1",
            "selected_items": ["x"],
            "repeat_selected_items": ["x"],
            "anchors": ["A"],
            "recomputed_anchors": ["A"],
            "golden_digest": "g1",
            "computed_digest": "g1",
            "bytes_equal": True,
        },
        caller_authority=AUTH,
    )
    assert ok.state == GateState.SATISFIED
    assert ok.explain == {"step_pack_status": "CONFORMING"}
