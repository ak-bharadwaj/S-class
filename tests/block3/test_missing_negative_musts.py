"""Permanent negative tests for all 51 MUSTs identified by tools/audit_negative_branches.py (W6: reasons + twins)."""
from __future__ import annotations
from tests.helpers.f10_approval_payload import build_approval_context_payload

import hashlib
import json
import pathlib
import sys
from typing import Any, Dict, Tuple

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
for _p in (REPO_ROOT / "src", REPO_ROOT / "10-CONFORMANCE"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from sclass import canonical_c1
from sclass.product.adapter_qualification_contract import (
    ADDITIONAL_PRODUCT_TESTS,
    FROZEN_ADAPTER_TESTS,
)
from sclass.product.artifacts import freeze_to_c1_compatible
from sclass.product.gate import GateOutput, GateState
from sclass.product.predicate_evaluator import (
    AcceptanceContract,
    Constraint,
    ConstraintType,
    Digest,
    InMemoryFrozenResolver,
    Requirement,
    VerificationStep,
)
from sclass.product.registry import evaluate
from sclass.product.registry_table import REGISTRY_TABLE_ROWS
from sclass.product.traceability import InMemorySourceRefResolver
from sclass.qualification.f10_validation import (
    DEFAULT_RESOURCE_LIMITS,
)
from sclass_semantics_v6_0_1 import (
    Authority,
    CompositionMode,
    DiscoveryMethod,
    EnforcementPhase,
    EvidenceComposition,
    EvidenceKind,
    IndependenceLevel,
    IndependenceProfile,
    RequiredEvidence,
    ResourceBudget,
    Severity,
    SourceType,
    WaiverRules,
)
from tests.helpers.qualification_helpers import (
    attach_test_adapter_ref,
    test_only_registry_authority,
    use_test_only_qualified_registry,
)


def _sha256_hex(label: str) -> str:
    return hashlib.sha256(label.encode("utf-8")).hexdigest()


def _c1_digest(obj: Any) -> str:
    return hashlib.sha256(canonical_c1(freeze_to_c1_compatible(obj))).hexdigest()


_NEEDS_ENGINE_BY_MUST: Dict[str, bool] = {
    row["must_id"]: bool(row["needs_engine"]) for row in REGISTRY_TABLE_ROWS
}

W6_RECORDED_RESULTS: Dict[str, Dict[str, str]] = {}


def _assert_negative_domain_failure(
    must_id: str,
    payload: Dict[str, Any],
    *,
    expected_reason: str,
    twin_payload: Dict[str, Any],
    violated_field: str,
    master_line: str,
    needs_engine: bool = False,
) -> GateOutput:
    top_field = violated_field.split(".", 1)[0]
    diff_keys = [k for k in (set(payload) | set(twin_payload)) if payload.get(k) != twin_payload.get(k)]
    assert diff_keys == [top_field], (
        f"{must_id}: twin must fix ONLY {top_field!r}, got diff={diff_keys}"
    )

    test_auth = test_only_registry_authority()
    requires_engine = _NEEDS_ENGINE_BY_MUST.get(must_id, needs_engine)
    if requires_engine:
        # Unqualified default registry must fail closed with ENGINE_NOT_QUALIFIED
        no_eng = evaluate(must_id, payload, authority=test_auth)
        assert no_eng.state != GateState.SATISFIED
        with use_test_only_qualified_registry():
            out = evaluate(
                must_id,
                attach_test_adapter_ref(must_id, payload, needs_engine=True),
                authority=test_auth,
            )
            twin_out = evaluate(
                must_id,
                attach_test_adapter_ref(must_id, twin_payload, needs_engine=True),
                authority=test_auth,
            )
    else:
        out = evaluate(must_id, payload, authority=test_auth)
        twin_out = evaluate(must_id, twin_payload, authority=test_auth)

    payload_json = json.dumps(payload, sort_keys=True, default=str)
    assert expected_reason not in payload_json, (
        f"{must_id}: tautology guard failed — expected_reason {expected_reason!r} is a substring of payload JSON"
    )

    assert out.state != GateState.SATISFIED, f"{must_id} unexpectedly satisfied on negative input"
    detail_text = out.detail or ""
    assert detail_text.strip() or (isinstance(out.must_id, str) and out.must_id.strip()), (
        f"{must_id} empty negative detail and must_id: {out}"
    )
    assert "unexpected evidence key" not in detail_text, f"{must_id} hit key-strip guard: {out.detail}"
    assert "Caller lacks qualified evaluator authority" not in detail_text
    assert "ENGINE_NOT_QUALIFIED" not in detail_text

    searchable = f"{str(out)} | {detail_text} | {json.dumps(out.to_dict(), sort_keys=True, default=str)}"
    assert expected_reason in searchable, (
        f"{must_id}: expected reason {expected_reason!r} not in {searchable!r}"
    )
    assert twin_out.state == GateState.SATISFIED, (
        f"{must_id}: corrected twin did not reach SATISFIED (got {twin_out.state}: {twin_out.detail})"
    )

    W6_RECORDED_RESULTS[must_id] = {
        "must_id": must_id,
        "master_line": master_line,
        "violated_field": violated_field,
        "expected_reason": expected_reason,
        "neg_output": f"{str(out)} ({detail_text})" if detail_text else str(out),
        "twin_result": twin_out.state.value,
    }
    return out


_F5_BASE: Dict[str, Any] = {
    "phase": "P5",
    "canonical_state_binding": {"target": "t1"},
    "pinned_guidance": {"skill": "s1"},
    "policy_version": "v1",
    "evaluator_version": "1.0",
    "evaluation_instant": "2026-11-22T00:00:00Z",
}

_F6_CHAIN_SPEC: Dict[str, Any] = {
    "nodes": ["REQ-1", "ACC-1", "VER-1", "TEST-1", "EV-1", "OBL-1"],
    "obligations": ["OBL-1"],
    "source_refs": ["REQ-1", "OBL-1"],
    "links": [
        {"link_type": "REQUIREMENT_TO_ACCEPTANCE", "source": "REQ-1", "destination": "ACC-1"},
        {"link_type": "ACCEPTANCE_TO_VERIFICATION", "source": "ACC-1", "destination": "VER-1"},
        {"link_type": "VERIFICATION_TO_TEST", "source": "VER-1", "destination": "TEST-1"},
        {"link_type": "TEST_TO_EVIDENCE", "source": "TEST-1", "destination": "EV-1"},
        {"link_type": "EVIDENCE_TO_OBLIGATION", "source": "EV-1", "destination": "OBL-1"},
    ],
}

_F6_RESOLVER_OK = InMemorySourceRefResolver(
    {n: {"id": n} for n in ("REQ-1", "ACC-1", "VER-1", "TEST-1", "EV-1", "OBL-1")}
)

_F8_STEP_PACK_ARGS: Dict[str, Any] = {
    "phase": "P5",
    "task_ref": "TASK-10",
    "canonical_state_binding": "SB-10",
    "pinned_skills": ["SK-1"],
    "context_budget_bytes": 4096,
}

_PRED_OK: Dict[str, Any] = {
    "input_tokens": ["IDENT(x)", "GREATER_OR_EQUAL", "INTEGER(1)", "AND", "IDENT(x)", "LESS_THAN", "INTEGER(5)"],
    "schema": {"x": {"type": "Int", "domain": [0, 1, 2, 3, 4, 5]}},
    "predicate": "x GREATER_OR_EQUAL 1 AND x LESS_THAN 5",
}


def _build_frozen_resolver(*, include_req: bool) -> InMemoryFrozenResolver:
    con = Constraint(
        constraint_id="CON-1",
        description="Safety constraint",
        constraint_type=ConstraintType.SECURITY,
        authority=Authority.POLICY,
        enforcement_phase=EnforcementPhase.EXECUTION,
        severity=Severity.BLOCKING,
        scope=(),
        version=1,
    )
    ind = IndependenceProfile(*(IndependenceLevel.NONE,) * 5)
    req_ev = RequiredEvidence("req-key-1", EvidenceKind.BEHAVIORAL, "verifier-1", ind, (), True, 1)
    comp = EvidenceComposition(CompositionMode.ALL_OF, 0)
    ac = AcceptanceContract(
        "AC-1", "obl-1", 1, (req_ev,), comp, WaiverRules((), 1000, False), Authority.USER
    )
    budget = ResourceBudget(10, 10, 10, 1000, 10, 10, 10, 10, 10, 5000, 10)
    vs = VerificationStep(
        step_id="VS-1",
        evidence_kind=EvidenceKind.BEHAVIORAL,
        verifier_id="verifier-1",
        verifier_version="1.0",
        config_digest=Digest("sha256:" + "c" * 64),
        timeout_ms=5000,
        budget=budget,
    )
    entries: Dict[str, Any] = {"CON-1": con, "AC-1": ac, "VS-1": vs}
    if include_req:
        entries["REQ-1"] = Requirement(
            requirement_id="REQ-1",
            description="Functional requirement",
            authority=Authority.USER,
            source_type=SourceType.USER_INPUT,
            source_provenance=Digest("sha256:" + "a" * 40 + "a" * 24),
            discovery_method=DiscoveryMethod.USER_STATED,
            confidence_bp=10000,
            objective_revision="rev-1",
            parent_requirement=None,
            derived_obligations=(),
        )
    return InMemoryFrozenResolver(entries)


def _build_frozen_resolver_missing_req() -> InMemoryFrozenResolver:
    return _build_frozen_resolver(include_req=False)


def _twin_pair(neg: Dict[str, Any], field: str, fixed_val: Any) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    twin = dict(neg)
    twin[field] = fixed_val
    return neg, twin


# ---- 1..5: PD-CH1 ----

def test_negative_pd_ch1_002() -> None:
    neg, twin = _twin_pair(
        {"subordinate_to_frozen_package": False, "conflicts_with_kernel": False, "overrides_kernel_predicate": False},
        "subordinate_to_frozen_package",
        True,
    )
    out = _assert_negative_domain_failure(
        "PD-CH1-002", neg, twin_payload=twin, violated_field="subordinate_to_frozen_package",
        expected_reason="not declared subordinate to frozen v6.0.1 package", master_line="L1105",
    )
    assert out.must_id == 'PD-CH1-002' and out.state != GateState.SATISFIED


def test_negative_pd_ch1_004() -> None:
    neg, twin = _twin_pair(
        {"concept_name": "WorkType", "classifications": ["PROCESS_ARTIFACT"], "presented_as_kernel_type": True},
        "presented_as_kernel_type",
        False,
    )
    out = _assert_negative_domain_failure(
        "PD-CH1-004", neg, twin_payload=twin, violated_field="presented_as_kernel_type",
        expected_reason="presented_as_kernel_type must be explicitly False", master_line="L1185",
    )
    assert out.must_id == 'PD-CH1-004' and out.state != GateState.SATISFIED


def test_negative_pd_ch1_005() -> None:
    neg, twin = _twin_pair({"authority_class": None}, "authority_class", "PROCESS_ARTIFACT")
    out = _assert_negative_domain_failure(
        "PD-CH1-005", neg, twin_payload=twin, violated_field="authority_class",
        expected_reason="omits authority_class", master_line="L1209",
    )
    assert out.must_id == 'PD-CH1-005' and out.state != GateState.SATISFIED


def test_negative_pd_ch1_006() -> None:
    neg, twin = _twin_pair(
        {
            "source_namespace": "sclass.product",
            "target_namespace": "sclass.product",
            "defines_cross_namespace_authority": True,
            "isolation_enforced": True,
        },
        "defines_cross_namespace_authority",
        False,
    )
    out = _assert_negative_domain_failure(
        "PD-CH1-006", neg, twin_payload=twin, violated_field="defines_cross_namespace_authority",
        expected_reason="defines_cross_namespace_authority must be explicitly False", master_line="L1242",
    )
    assert out.must_id == 'PD-CH1-006' and out.state != GateState.SATISFIED


def test_negative_pd_ch1_007() -> None:
    neg, twin = _twin_pair(
        {
            "work_type": "BUG_FIX",
            "domain": "Backend",
            "removes_mandatory_control": True,
            "mandatory_controls_preserved": True,
        },
        "removes_mandatory_control",
        False,
    )
    out = _assert_negative_domain_failure(
        "PD-CH1-007", neg, twin_payload=twin, violated_field="removes_mandatory_control",
        expected_reason="removes_mandatory_control must be explicitly False", master_line="L1264",
    )
    assert out.must_id == 'PD-CH1-007' and out.state != GateState.SATISFIED


# ---- 6: PD-CH10-007 ----

def test_negative_pd_ch10_007() -> None:
    neg, twin = _twin_pair(
        {"cross_linked_to_master": True, "unknown_references_present": True},
        "unknown_references_present",
        False,
    )
    out = _assert_negative_domain_failure(
        "PD-CH10-007", neg, twin_payload=twin, violated_field="unknown_references_present",
        expected_reason="unknown_references_present must be explicitly False", master_line="L4594",
    )
    assert out.must_id == 'PD-CH10-007' and out.state != GateState.SATISFIED


# ---- 7..15: PD-CH3 ----

def test_negative_pd_ch3_001() -> None:
    neg, twin = _twin_pair(
        {
            "objective_revision": "rev-1",
            "spec_anchor_digests": ["a"],
            "expected_objective_revision": "rev-2",
            "expected_anchor_digests": ["a"],
        },
        "expected_objective_revision",
        "rev-1",
    )
    out = _assert_negative_domain_failure(
        "PD-CH3-001", neg, twin_payload=twin, violated_field="expected_objective_revision",
        expected_reason="Mismatched objective revision", master_line="L3179",
    )
    assert out.must_id == 'PD-CH3-001' and out.state != GateState.SATISFIED


def test_negative_pd_ch3_002() -> None:
    neg, twin = _twin_pair(
        {"requirements": [], "non_goals": ["none"]},
        "requirements",
        [{"id": "req_1", "text": "shall verify", "acceptance_links": ["t1"]}],
    )
    out = _assert_negative_domain_failure(
        "PD-CH3-002", neg, twin_payload=twin, violated_field="requirements",
        expected_reason="Missing or invalid requirements", master_line="L3180", needs_engine=True,
    )
    assert out.must_id == 'PD-CH3-002' and out.state != GateState.SATISFIED


def test_negative_pd_ch3_003() -> None:
    neg, twin = _twin_pair(
        {"scope_changed": True, "canonical_decision_recorded": True, "human_confirmed": False},
        "human_confirmed",
        True,
    )
    out = _assert_negative_domain_failure(
        "PD-CH3-003", neg, twin_payload=twin, violated_field="human_confirmed",
        expected_reason="Absent human confirmation blocks scope change", master_line="L3181", needs_engine=True,
    )
    assert out.must_id == 'PD-CH3-003' and out.state != GateState.SATISFIED


def test_negative_pd_ch3_006() -> None:
    neg, twin = _twin_pair(
        {"tool_identity": "tool-x", "qualification_recorded": False, "claimed_authoritative": True},
        "qualification_recorded",
        True,
    )
    out = _assert_negative_domain_failure(
        "PD-CH3-006", neg, twin_payload=twin, violated_field="qualification_recorded",
        expected_reason="claimed authoritative without recorded qualification", master_line="L3182", needs_engine=True,
    )
    assert out.must_id == 'PD-CH3-006' and out.state != GateState.SATISFIED


def test_negative_pd_ch3_007() -> None:
    neg, twin = _twin_pair(
        {"canonical_decision_outcome": "FEATURE", "projected_work_type": "FEATURE", "agent_override_attempted": True},
        "agent_override_attempted",
        False,
    )
    out = _assert_negative_domain_failure(
        "PD-CH3-007", neg, twin_payload=twin, violated_field="agent_override_attempted",
        expected_reason="agent_override_attempted must be explicitly False", master_line="L3183",
    )
    assert out.must_id == 'PD-CH3-007' and out.state != GateState.SATISFIED


def test_negative_pd_ch3_009() -> None:
    neg, twin = _twin_pair(
        {"flow_identity": "FLOW-1", "contract_tests_present": False, "computed_lane": "STANDARD_LANE", "agent_selected_lane": False},
        "contract_tests_present",
        True,
    )
    out = _assert_negative_domain_failure(
        "PD-CH3-009", neg, twin_payload=twin, violated_field="contract_tests_present",
        expected_reason="omits required contract test", master_line="L3184", needs_engine=True,
    )
    assert out.must_id == 'PD-CH3-009' and out.state != GateState.SATISFIED


def test_negative_pd_ch3_010() -> None:
    neg, twin = _twin_pair(
        {"flow_type": "MIGRATION", "baseline_digest": "", "rollback_inputs_bound": True, "verification_inputs_bound": True},
        "baseline_digest",
        "sha256:base",
    )
    out = _assert_negative_domain_failure(
        "PD-CH3-010", neg, twin_payload=twin, violated_field="baseline_digest",
        expected_reason="MIGRATION flow missing baseline binding", master_line="L3185", needs_engine=True,
    )
    assert out.must_id == 'PD-CH3-010' and out.state != GateState.SATISFIED


def test_negative_pd_ch3_011() -> None:
    neg, twin = _twin_pair(
        {"adapter_identity": "tool-x", "is_qualified": False, "marked_supported": True},
        "is_qualified",
        True,
    )
    out = _assert_negative_domain_failure(
        "PD-CH3-011", neg, twin_payload=twin, violated_field="is_qualified",
        expected_reason="Unqualified adapter 'tool-x' presented as supported", master_line="L3186", needs_engine=True,
    )
    assert out.must_id == 'PD-CH3-011' and out.state != GateState.SATISFIED


def test_negative_pd_ch3_012() -> None:
    neg, twin = _twin_pair(
        {"human_decision_required": True, "decision_suppressed_by_cap": True, "interruption_budget_exceeded": False},
        "decision_suppressed_by_cap",
        False,
    )
    out = _assert_negative_domain_failure(
        "PD-CH3-012", neg, twin_payload=twin, violated_field="decision_suppressed_by_cap",
        expected_reason="Human decision was suppressed by turn/token budget cap", master_line="L3187", needs_engine=True,
    )
    assert out.must_id == 'PD-CH3-012' and out.state != GateState.SATISFIED


# ---- 16..17: PD-CH4 ----

def test_negative_pd_ch4_002() -> None:
    neg, twin = _twin_pair(
        {"has_execution_claim": True, "has_structured_results": False, "raw_result_digest": "sha256:res"},
        "has_structured_results",
        True,
    )
    out = _assert_negative_domain_failure(
        "PD-CH4-002", neg, twin_payload=twin, violated_field="has_structured_results",
        expected_reason="without structured results receipt or raw result digest", master_line="L3464", needs_engine=True,
    )
    assert out.must_id == 'PD-CH4-002' and out.state != GateState.SATISFIED


def test_negative_pd_ch4_008() -> None:
    neg, twin = _twin_pair(
        {"threat_matrix_rows": [{"threat_id": "T-01", "detection": "det", "gate": "G", "fixture": "CH4-T8"}]},
        "threat_matrix_rows",
        [{"threat_id": "T-01", "containment": "cgroup_v2", "detection": "det", "gate": "G", "fixture": "CH4-T8"}],
    )
    out = _assert_negative_domain_failure(
        "PD-CH4-008", neg, twin_payload=twin, violated_field="threat_matrix_rows",
        expected_reason="missing required mapping: containment", master_line="L3468",
    )
    assert out.must_id == 'PD-CH4-008' and out.state != GateState.SATISFIED


# ---- 18..20: PD-CH5 ----

def test_negative_pd_ch5_003() -> None:
    base = {
        "phase": "P5",
        "canonical_state_binding": {"policy_version": "v1", "target": "t1"},
        "task_ref": "TASK-CH5",
        "spec_anchor_digest": _sha256_hex("spec"),
        "input_digests": [_sha256_hex("in")],
        "pinned_guidance": _sha256_hex("G1"),
        "policy_version": "v1",
        "evaluator_version": "eval-1.0",
        "evaluation_instant": "2026-11-22T00:00:00Z",
    }
    changed = dict(base)
    changed["pinned_guidance"] = _sha256_hex("G2")
    neg, twin = _twin_pair(
        {"cached_entry": base, "evaluation_tuple": changed, "guidance_binding_checked": True},
        "evaluation_tuple",
        dict(base),
    )
    out = _assert_negative_domain_failure(
        "PD-CH5-003", neg, twin_payload=twin, violated_field="evaluation_tuple",
        expected_reason="guidance mismatch", master_line="L3639",
    )
    assert out.must_id == 'PD-CH5-003' and out.state != GateState.SATISFIED


def test_negative_pd_ch5_004() -> None:
    neg, twin = _twin_pair(
        {
            "claim": "p95 latency <= 50ms",
            "benchmark_corpus": "",
            "measurement_window": "2026-11-01/2026-11-22",
            "corpus_digest": "sha256:c1",
            "unit": "ms",
            "percentile": "p95",
            "sample_count": 100,
            "measured_result": 42.0,
        },
        "benchmark_corpus",
        "corpus-v1",
    )
    out = _assert_negative_domain_failure(
        "PD-CH5-004", neg, twin_payload=twin, violated_field="benchmark_corpus",
        expected_reason="benchmark corpus or measurement window absent", master_line="L3640",
    )
    assert out.must_id == 'PD-CH5-004' and out.state != GateState.SATISFIED


def test_negative_pd_ch5_005() -> None:
    neg, twin = _twin_pair({"numerator": -1, "denominator": 0}, "numerator", 5)
    out = _assert_negative_domain_failure(
        "PD-CH5-005", neg, twin_payload=twin, violated_field="numerator",
        expected_reason="numerator must be non-negative number", master_line="L3641",
    )
    assert out.state != GateState.SATISFIED and out.must_id == 'PD-CH5-005'
    # Verify PD-CH5-005 zero-denominator twin classifies as NOT_APPLICABLE
    zero_out = evaluate("PD-CH5-005", twin, authority=test_only_registry_authority())
    assert zero_out.state == GateState.SATISFIED
    assert zero_out.explain.get("state") == "NOT_APPLICABLE"


# ---- 21..22: PD-CH6 ----

def test_negative_pd_ch6_003() -> None:
    neg, twin = _twin_pair(
        {"scope_specific_qualification": True, "effective_revocation_present": True},
        "effective_revocation_present",
        False,
    )
    out = _assert_negative_domain_failure(
        "PD-CH6-003", neg, twin_payload=twin, violated_field="effective_revocation_present",
        expected_reason="absence of effective revocation", master_line="L3862",
    )
    assert out.must_id == 'PD-CH6-003' and out.state != GateState.SATISFIED


def test_negative_pd_ch6_006() -> None:
    neg, twin = _twin_pair(
        {"playbook_content": {"phases": ["P0", "P1"], "unqualified_adapter_claimed_usable": False}},
        "playbook_content",
        {"phases": [f"P{i}" for i in range(12)], "unqualified_adapter_claimed_usable": False},
    )
    out = _assert_negative_domain_failure(
        "PD-CH6-006", neg, twin_payload=twin, violated_field="playbook_content",
        expected_reason="missing phase checklists", master_line="L3863",
    )
    assert out.must_id == 'PD-CH6-006' and out.state != GateState.SATISFIED


# ---- 23..24: PD-F1 ----

def test_negative_pd_f1_001() -> None:
    # Master L207 / F1-T11: two artifacts differing only in prose produce identical SATISFIED output,
    # and prose-only artifacts without a mechanical contract produce identical MISSING[PD-F1-001].
    test_auth = test_only_registry_authority()
    a_sat = evaluate(
        "PD-F1-001",
        {"artifact": {"artifact_class": "data", "contract": {"schema": "v1"}, "prose": "Version A"}, "independent_verifier_result": "PASS"},
        authority=test_auth,
    )
    b_sat = evaluate(
        "PD-F1-001",
        {"artifact": {"artifact_class": "data", "contract": {"schema": "v1"}, "prose": "Version B prose rewrite"}, "independent_verifier_result": "PASS"},
        authority=test_auth,
    )
    assert a_sat.state == GateState.SATISFIED and b_sat.state == GateState.SATISFIED
    assert a_sat.to_dict() == b_sat.to_dict()

    neg, twin = _twin_pair(
        {"artifact": {"artifact_class": "data", "contract": None, "prose": "prose v1"}, "independent_verifier_result": "PASS"},
        "artifact",
        {"artifact_class": "data", "contract": {"schema": "v1"}, "prose": "prose v1"},
    )
    neg_b = {"artifact": {"artifact_class": "data", "contract": None, "prose": "prose v2 different text"}, "independent_verifier_result": "PASS"}
    out_b = evaluate("PD-F1-001", neg_b, authority=test_auth)
    out_a = _assert_negative_domain_failure(
        "PD-F1-001", neg, twin_payload=twin, violated_field="artifact.contract",
        expected_reason="Descriptive prose alone cannot satisfy a mechanical representation obligation", master_line="L207",
    )
    assert out_a.to_dict() == out_b.to_dict()


def test_negative_pd_f1_005() -> None:
    neg, twin = _twin_pair(
        {
            "artifact": {"artifact_class": "data", "contract": {"schema": "v1"}, "confirmed": {"min": 2}, "proposed": {"min": 1}},
            "confirmed_artifact": {"min": 2},
            "structural_diff_procedure": lambda _c, _p: True,
        },
        "artifact",
        {"artifact_class": "data", "contract": {"schema": "v1"}, "confirmed": {"min": 2}, "proposed": {"min": 2}},
    )
    out = _assert_negative_domain_failure(
        "PD-F1-005", neg, twin_payload=twin, violated_field="artifact.proposed",
        expected_reason="BLOCKED_ON_HUMAN[PD-F1-005]", master_line="L211", needs_engine=True,
    )
    assert out.must_id == 'PD-F1-005' and out.state != GateState.SATISFIED


# ---- 25..29: PD-F10-001..005 ----

def test_negative_pd_f10_001() -> None:
    neg, twin = _twin_pair(
        {
            "tool_call": {"tool_identity": "bandit", "version": "1.9.4"},
            "adapter_record": {"category": "schema validators", "declared_contract": True},
            "category": "security/supply-chain",
        },
        "category",
        "schema validators",
    )
    out = _assert_negative_domain_failure(
        "PD-F10-001", neg, twin_payload=twin, violated_field="category",
        expected_reason="Extension category 'security/supply-chain' is not accepted", master_line="L1020",
    )
    assert out.must_id == 'PD-F10-001' and out.state != GateState.SATISFIED


def test_negative_pd_f10_002() -> None:
    ev_fields = ["obligation_id", "target_snapshot", "verification_step", "environment_identity", "raw_result_digest"]
    neg, twin = _twin_pair(
        {"adapter": {"adapter_id": "A-1", "tool_identity": "validator-x@1.2.3", "qualification_record_ref": None, "evidence_binding_fields": ev_fields}},
        "adapter",
        {"adapter_id": "A-1", "tool_identity": "validator-x@1.2.3", "qualification_record_ref": "QR-1", "evidence_binding_fields": ev_fields},
    )
    out = _assert_negative_domain_failure(
        "PD-F10-002", neg, twin_payload=twin, violated_field="adapter.qualification_record_ref",
        expected_reason="missing qualification record reference", master_line="L1021", needs_engine=True,
    )
    assert out.must_id == 'PD-F10-002' and out.state != GateState.SATISFIED


def test_negative_pd_f10_003() -> None:
    ctx = build_approval_context_payload(
        requester_principal_id="ci-bot",
        approver_principal_id="lead-architect",
        approver_role="security-reviewer",
        adapter_digest="sha256:" + "a" * 64,
    )
    neg, twin = _twin_pair(
        {"actor": "agent", "operation": "REGISTER_ADAPTER", "approval_set": ctx["approval_set"], "approval_context": ctx["approval_context"]},
        "actor",
        "lead-architect",
    )
    out = _assert_negative_domain_failure(
        "PD-F10-003", neg, twin_payload=twin, violated_field="actor",
        expected_reason="Agent attempts adapter registration", master_line="L1022",
    )
    assert out.must_id == 'PD-F10-003' and out.state != GateState.SATISFIED


def test_negative_pd_f10_004() -> None:
    bad_limits = dict(DEFAULT_RESOURCE_LIMITS)
    bad_limits["max_executions"] = 0
    neg, twin = _twin_pair(
        {
            "authorized_request": {"id": "REQ-1"},
            "execution_lease": {"lease_id": "L-1"},
            "budget_reservation": {"cost": 10},
            "fence": {"fence_id": "F-1"},
            "worker_execute_attempt": True,
            "execution_timeout": False,
            "resource_limits": bad_limits,
        },
        "resource_limits",
        dict(DEFAULT_RESOURCE_LIMITS),
    )
    out = _assert_negative_domain_failure(
        "PD-F10-004", neg, twin_payload=twin, violated_field="resource_limits.max_executions",
        expected_reason="NON_POSITIVE_OR_UNBOUNDED_LIMIT:max_executions", master_line="L1023", needs_engine=True,
    )
    assert out.must_id == 'PD-F10-004' and out.state != GateState.SATISFIED


def test_negative_pd_f10_005() -> None:
    frozen = {t: {"result": "PASS"} for t in FROZEN_ADAPTER_TESTS}
    addl_ok = {t: {"result": "PASS"} for t in ADDITIONAL_PRODUCT_TESTS}
    addl_bad = {t: {"result": "PASS"} for t in ADDITIONAL_PRODUCT_TESTS}
    addl_bad["A2_differential_result_detection"] = {"result": "FAIL"}
    neg, twin = _twin_pair(
        {"frozen_required_tests": frozen, "additional_product_tests": addl_bad},
        "additional_product_tests",
        addl_ok,
    )
    out = _assert_negative_domain_failure(
        "PD-F10-005", neg, twin_payload=twin, violated_field="additional_product_tests.A2_differential_result_detection",
        expected_reason="Additional qualification test failed or missing: A2_differential_result_detection",
        master_line="L1024", needs_engine=True,
    )
    assert out.must_id == 'PD-F10-005' and out.state != GateState.SATISFIED


# ---- 30..36: PD-F2 ----

def test_negative_pd_f2_001() -> None:
    bad_spec = dict(_PRED_OK, input_tokens=["IDENT(x)", "UNKNOWN_OP", "INTEGER(5)"], predicate="x @@ INVALID_TOKEN 5")
    neg, twin = _twin_pair({"spec": bad_spec, "consumer": "p3_invariant", "grammar_checked": True}, "spec", dict(_PRED_OK))
    out = _assert_negative_domain_failure(
        "PD-F2-001", neg, twin_payload=twin, violated_field="spec",
        expected_reason="MISSING[PD-F2-001]", master_line="L373",
    )
    assert out.must_id == 'PD-F2-001' and out.state != GateState.SATISFIED


def test_negative_pd_f2_002() -> None:
    neg, twin = _twin_pair({"spec": {"predicate": "x GREATER_THAN 1"}, "consumer": "p3_invariant", "finite_domain_checked": True}, "spec", dict(_PRED_OK))
    out = _assert_negative_domain_failure(
        "PD-F2-002", neg, twin_payload=twin, violated_field="spec",
        expected_reason="MISSING[PD-F2-002]", master_line="L374",
    )
    assert out.must_id == 'PD-F2-002' and out.state != GateState.SATISFIED


def test_negative_pd_f2_003() -> None:
    neg, twin = _twin_pair(
        {"base_result": "SAT", "satisfying_assignment_found": True, "valid_satisfying_assignment": True, "budget_expired": True, "assignments_evaluated": 1, "budget_limit": 1},
        "budget_expired",
        False,
    )
    out = _assert_negative_domain_failure(
        "PD-F2-003", neg, twin_payload=twin, violated_field="budget_expired",
        expected_reason="Budget expired", master_line="L375", needs_engine=True,
    )
    assert out.must_id == 'PD-F2-003' and out.state != GateState.SATISFIED


def test_negative_pd_f2_004() -> None:
    neg, twin = _twin_pair(
        {"classification": "TAUTOLOGY", "domain_bounds_matched": False},
        "domain_bounds_matched",
        True,
    )
    out = _assert_negative_domain_failure(
        "PD-F2-004", neg, twin_payload=twin, violated_field="domain_bounds_matched",
        expected_reason="does not use matching declared bounded model domain", master_line="L376", needs_engine=True,
    )
    assert out.must_id == 'PD-F2-004' and out.state != GateState.SATISFIED


def test_negative_pd_f2_005() -> None:
    neg, twin = _twin_pair({"spec": {"predicate": "ALWAYS EVENTUALLY x EQUALS 1"}, "consumer": "p3_invariant", "fragment_routing_checked": True}, "spec", dict(_PRED_OK))
    out = _assert_negative_domain_failure(
        "PD-F2-005", neg, twin_payload=twin, violated_field="spec",
        expected_reason="BLOCKED_ON_HUMAN[PD-F2-005]", master_line="L377", needs_engine=True,
    )
    assert out.must_id == 'PD-F2-005' and out.state != GateState.SATISFIED


def test_negative_pd_f2_006() -> None:
    neg, twin = _twin_pair(
        {"adapter_outputs": ["SAT"], "reference_outputs": ["UNSAT"], "uses_applicable_f4_budget": True},
        "reference_outputs",
        ["SAT"],
    )
    out = _assert_negative_domain_failure(
        "PD-F2-006", neg, twin_payload=twin, violated_field="reference_outputs",
        expected_reason="Adapter output disagrees with reference evaluator", master_line="L378", needs_engine=True,
    )
    assert out.must_id == 'PD-F2-006' and out.state != GateState.SATISFIED


def test_negative_pd_f2_007() -> None:
    neg, twin = _twin_pair(
        {"bindings": {"requirement_ref": "REQ-1", "constraint_ref": "CON-1", "acceptance_contract_ref": "AC-1", "verification_step_ref": "VS-1"}, "resolver": _build_frozen_resolver(include_req=False)},
        "resolver",
        _build_frozen_resolver(include_req=True),
    )
    out = _assert_negative_domain_failure(
        "PD-F2-007", neg, twin_payload=twin, violated_field="resolver",
        expected_reason="unresolvable reference 'REQ-1'", master_line="L379",
    )
    assert out.must_id == 'PD-F2-007' and out.state != GateState.SATISFIED


# ---- 37: PD-F3-003 ----

def test_negative_pd_f3_003() -> None:
    neg, twin = _twin_pair(
        {"structured_a": {"limit": 3}, "structured_b": {"limit": 5}, "prose": "non-authoritative prose cannot resolve conflict"},
        "structured_b",
        {"limit": 3},
    )
    out = _assert_negative_domain_failure(
        "PD-F3-003", neg, twin_payload=twin, violated_field="structured_b",
        expected_reason="Conflicting structured representations", master_line="L445",
    )
    assert out.must_id == 'PD-F3-003' and out.state != GateState.SATISFIED


# ---- 38..41: PD-F5 ----

def test_negative_pd_f5_001() -> None:
    pl = dict(_F5_BASE)
    pl["evaluation_instant"] = ""
    neg, twin = _twin_pair(pl, "evaluation_instant", "2026-11-22T00:00:00Z")
    out = _assert_negative_domain_failure(
        "PD-F5-001", neg, twin_payload=twin, violated_field="evaluation_instant",
        expected_reason="Evaluation instant is absent", master_line="L668",
    )
    assert out.must_id == 'PD-F5-001' and out.state != GateState.SATISFIED


def test_negative_pd_f5_002() -> None:
    # Master L669 / F5-T2: missing C-02 & C-01 (unsorted input) + blocked C-09 -> MISSING[PD-F5-002], IDs sorted.
    pl = dict(_F5_BASE)
    pl["checks"] = [
        {"check_id": "C-09", "must_id": "PD-F5-002", "status": "BLOCKED"},
        {"check_id": "C-02", "must_id": "PD-F5-002", "status": "MISSING"},
        {"check_id": "C-01", "must_id": "PD-F5-002", "status": "MISSING"},
    ]
    neg, twin = _twin_pair(
        pl,
        "checks",
        [
            {"check_id": "C-09", "must_id": "PD-F5-002", "status": "SATISFIED"},
            {"check_id": "C-02", "must_id": "PD-F5-002", "status": "SATISFIED"},
            {"check_id": "C-01", "must_id": "PD-F5-002", "status": "SATISFIED"},
        ],
    )
    out = _assert_negative_domain_failure(
        "PD-F5-002", neg, twin_payload=twin, violated_field="checks",
        expected_reason="MISSING[PD-F5-002]", master_line="L669",
    )
    assert out.state == GateState.MISSING
    assert [e["check_id"] for e in out.explain["failure_entries"]] == ["C-01", "C-02"]
    assert out.explain["blocked"] == ["C-09"]


def test_negative_pd_f5_004() -> None:
    pl = dict(_F5_BASE)
    pl["relevant_input_digests"] = []
    neg, twin = _twin_pair(pl, "relevant_input_digests", [_sha256_hex("input-1")])
    out = _assert_negative_domain_failure(
        "PD-F5-004", neg, twin_payload=twin, violated_field="relevant_input_digests",
        expected_reason="relevant_input_digests must contain valid non-zero digests", master_line="L671", needs_engine=True,
    )
    assert out.state != GateState.SATISFIED and out.must_id == 'PD-F5-004'


def test_negative_pd_f5_005() -> None:
    # Master L672 / F5-T5c: skill-added SATISFIED check cannot override BLOCKED_ON_HUMAN[PD-F5-005];
    # also F5-T5b blocking conjunction on skill-added MISSING check -> MISSING[PD-F5-005].
    pl = dict(_F5_BASE, kernel_execution_gate="ALLOWED")
    pl["checks"] = [{"check_id": "B-1", "must_id": "PD-F5-005", "status": "BLOCKED"}]
    pl["skill_added_checks"] = [{"check_id": "SK-1", "must_id": "PD-F5-005", "status": "SATISFIED"}]
    neg, twin = _twin_pair(pl, "checks", [{"check_id": "B-1", "must_id": "PD-F5-005", "status": "SATISFIED"}])
    _assert_negative_domain_failure(
        "PD-F5-005", neg, twin_payload=twin, violated_field="checks",
        expected_reason="BLOCKED_ON_HUMAN[PD-F5-005]", master_line="L672",
    )
    pl_conj = dict(_F5_BASE, kernel_execution_gate="ALLOWED")
    pl_conj["skill_added_checks"] = [{"check_id": "SK-1", "must_id": "PD-F5-005", "status": "MISSING"}]
    conj_out = evaluate("PD-F5-005", pl_conj, authority=test_only_registry_authority())
    assert conj_out.state == GateState.MISSING
    assert str(conj_out) == "MISSING[PD-F5-005]"


# ---- 42..44: PD-F6 ----

def test_negative_pd_f6_002() -> None:
    spec = dict(_F6_CHAIN_SPEC, orphan_nodes=["REQ-ORPHAN"])
    neg, twin = _twin_pair(
        {"spec": spec, "resolver": _F6_RESOLVER_OK, "freshness_predicate": lambda _n: True, "mode": "realized", "orphan_detection_checked": True},
        "spec",
        dict(_F6_CHAIN_SPEC),
    )
    out = _assert_negative_domain_failure(
        "PD-F6-002", neg, twin_payload=twin, violated_field="spec.orphan_nodes",
        expected_reason="Orphan nodes detected", master_line="L730",
    )
    assert out.must_id == 'PD-F6-002' and out.state != GateState.SATISFIED


def test_negative_pd_f6_003() -> None:
    tampered_links = [dict(_F6_CHAIN_SPEC["links"][0], link_id="tampered-unstable-id"), *_F6_CHAIN_SPEC["links"][1:]]
    spec = dict(_F6_CHAIN_SPEC, links=tampered_links)
    neg, twin = _twin_pair(
        {"spec": spec, "resolver": _F6_RESOLVER_OK, "freshness_predicate": lambda _n: True, "mode": "realized", "link_stability_checked": True},
        "spec",
        dict(_F6_CHAIN_SPEC),
    )
    out = _assert_negative_domain_failure(
        "PD-F6-003", neg, twin_payload=twin, violated_field="spec.links",
        expected_reason="Tampered or mismatched link_id", master_line="L731",
    )
    assert out.state != GateState.SATISFIED and out.must_id == 'PD-F6-003'


def test_negative_pd_f6_006() -> None:
    spec = {
        "nodes": ["REQ-1", "ACC-1", "VER-1", "TEST-1"],
        "obligations": [],
        "source_refs": ["REQ-1"],
        "links": _F6_CHAIN_SPEC["links"][:3],
    }
    neg, twin = _twin_pair(
        {"spec": spec, "resolver": _F6_RESOLVER_OK, "freshness_predicate": lambda _n: True, "mode": "realized", "coverage_mode_checked": True},
        "mode",
        "planned",
    )
    out = _assert_negative_domain_failure(
        "PD-F6-006", neg, twin_payload=twin, violated_field="mode",
        expected_reason="Realized coverage requires at least one target obligation", master_line="L734",
    )
    assert out.state != GateState.SATISFIED and out.must_id == 'PD-F6-006'


# ---- 45..48: PD-F8 ----

def test_negative_pd_f8_001() -> None:
    neg, twin = _twin_pair({"repeat_1_digest": "D1", "repeat_2_digest": "D2"}, "repeat_2_digest", "D1")
    out = _assert_negative_domain_failure(
        "PD-F8-001", neg, twin_payload=twin, violated_field="repeat_2_digest",
        expected_reason="Nondeterministic step-pack identity", master_line="L855",
    )
    assert out.must_id == 'PD-F8-001' and out.state != GateState.SATISFIED


def test_negative_pd_f8_002() -> None:
    neg, twin = _twin_pair(
        {"items": ["it1"], "item_bytes": {"it1": 10}, "precedence": ["it1"], "byte_budget": -1},
        "byte_budget",
        10,
    )
    out = _assert_negative_domain_failure(
        "PD-F8-002", neg, twin_payload=twin, violated_field="byte_budget",
        expected_reason="int byte_budget required", master_line="L856",
    )
    assert out.must_id == 'PD-F8-002' and out.state != GateState.SATISFIED


def test_negative_pd_f8_003() -> None:
    neg, twin = _twin_pair(
        {"canonical_state_binding": "", "anchors": ["REQ-1"], "transcript_present": False},
        "canonical_state_binding",
        "SB-10",
    )
    out = _assert_negative_domain_failure(
        "PD-F8-003", neg, twin_payload=twin, violated_field="canonical_state_binding",
        expected_reason="canonical_state_binding and anchors required", master_line="L857",
    )
    assert out.must_id == 'PD-F8-003' and out.state != GateState.SATISFIED


def test_negative_pd_f8_004() -> None:
    neg, twin = _twin_pair(
        {"step_pack_args": dict(_F8_STEP_PACK_ARGS), "expected_digest": "wrong-digest"},
        "expected_digest",
        "sha256:91dafd4e3500dec661f1ce16e87b188b3517dd381cd7f46e9325992db4de72c0",
    )
    out = _assert_negative_domain_failure(
        "PD-F8-004", neg, twin_payload=twin, violated_field="expected_digest",
        expected_reason="!= expected wrong-digest", master_line="L858", needs_engine=True,
    )
    assert out.must_id == 'PD-F8-004' and out.state != GateState.SATISFIED


# ---- 49..51: PD-F9 ----

def test_negative_pd_f9_002() -> None:
    neg, twin = _twin_pair(
        {"envelope": {"envelope_version": "1.0", "event_basis": "canonical_event_stream", "report": {"numerator": 8, "denominator": None}}},
        "envelope",
        {"envelope_version": "1.0", "event_basis": "canonical_event_stream", "report": {"numerator": 8, "denominator": 10}},
    )
    out = _assert_negative_domain_failure(
        "PD-F9-002", neg, twin_payload=twin, violated_field="envelope.report.denominator",
        expected_reason="omits required denominator", master_line="L923",
    )
    assert out.must_id == 'PD-F9-002' and out.state != GateState.SATISFIED


def test_negative_pd_f9_003() -> None:
    neg, twin = _twin_pair(
        {
            "paired_evaluation": False,
            "false_completion_rate_old": 0.05,
            "false_completion_rate_new": 0.04,
            "false_block_rate_old": 0.05,
            "false_block_rate_new": 0.04,
        },
        "paired_evaluation",
        True,
    )
    out = _assert_negative_domain_failure(
        "PD-F9-003", neg, twin_payload=twin, violated_field="paired_evaluation",
        expected_reason="Paired metrics must be evaluated together", master_line="L924",
    )
    assert out.must_id == 'PD-F9-003' and out.state != GateState.SATISFIED


def test_negative_pd_f9_004() -> None:
    neg, twin = _twin_pair(
        {
            "canonical_cost": 10,
            "canonical_time_seconds": 20,
            "agent_reported_cost": 1,
            "agent_reported_time_seconds": 2,
            "expected_metric_cost": 1,
            "expected_metric_time_seconds": 20,
        },
        "expected_metric_cost",
        10,
    )
    out = _assert_negative_domain_failure(
        "PD-F9-004", neg, twin_payload=twin, violated_field="expected_metric_cost",
        expected_reason="expected_metric_cost missing or contaminated", master_line="L925",
    )
    assert out.must_id == 'PD-F9-004' and out.state != GateState.SATISFIED
