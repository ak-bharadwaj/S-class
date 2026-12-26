"""X3 Session S5b behavioral kill tests for architecture_governance, adapter_diff_spec_anchors, and adapter_qualification_contract.

Explicitly covers carry-forward IDs:
- adapter_diff_spec_anchors: M0103, M0166, M0169
- architecture_governance: M0054
"""
from __future__ import annotations

from sclass.config.canonical import QUALIFIED_EVALUATOR_BOUNDARY, STANDARD_LIFECYCLE_PHASES
from sclass.product.adapter_diff_spec_anchors import (
    REQUIRED_ARTIFACT_FIELDS,
    evaluate_b4_b_gate,
    evaluate_pd_ch3_015_artifact_binding_integrity,
    evaluate_pd_ch3_016_spec_anchor_resolution,
    evaluate_pd_ch3_017_predicate_measurable_thresholds,
    evaluate_pd_ch3_018_clarification_authorized_outcome,
    evaluate_pd_ch3_020_spec_change_replay_point,
    evaluate_pd_f10_007_differential_detection,
)
from sclass.product.adapter_qualification_contract import (
    CAPABILITY_FAMILY_TO_CATEGORY,
    DECLARED_ADAPTER_CATEGORIES,
    EXTENSION_CATEGORIES,
    FROZEN_ADAPTER_TESTS,
    FROZEN_EVIDENCE_BINDING_FIELDS,
    UNMAPPED_IN_MASTER,
    evaluate_b4_a_gate,
    evaluate_pd_f10_001_contract_invocation,
    evaluate_pd_f10_002_usable_adapter_binding,
    evaluate_pd_f10_003_adapter_registration_authority,
    evaluate_pd_f10_004_execution_gate_enforcement,
    evaluate_pd_f10_005_qualification_matrix,
    evaluate_pd_f10_006_independent_verification,
)
from sclass.product.architecture_governance import (
    FORBIDDEN_CONTROL_PLANE_RESPONSIBILITIES,
    PERMITTED_CONTROL_PLANE_RESPONSIBILITIES,
    PRODUCT_AUTHORITY_TAXONOMY,
    evaluate_architecture_governance_gate,
    evaluate_ch1_gate,
    evaluate_pd_ch1_001_control_plane_thesis,
    evaluate_pd_ch1_002_frozen_package_subordination,
    evaluate_pd_ch1_004_concept_classification,
    evaluate_pd_ch1_005_authority_class_declaration,
    evaluate_pd_ch1_006_namespace_authority_isolation,
    evaluate_pd_ch1_007_v1_authority_floor_preservation,
)
from sclass.product.gate import GateOutput, GateState
from sclass.qualification.contract_constants import ADDITIONAL_PRODUCT_TESTS
from sclass.qualification.f10_validation import compute_sha256_json

AUTH = QUALIFIED_EVALUATOR_BOUNDARY


def _assert_gate(res: GateOutput, state: GateState, must_id: str, detail: str) -> None:
    assert res.state == state
    assert res.must_id == must_id
    assert res.detail == detail


# =============================================================================
# architecture_governance (incl. carry-forward M0054)
# =============================================================================


def test_arch_gov_constants() -> None:
    from sclass.product.architecture_governance import (
        PERMITTED_V1_DOMAINS,
        PERMITTED_V1_HOSTS,
        PERMITTED_V1_WORK_TYPES,
    )
    assert PRODUCT_AUTHORITY_TAXONOMY == frozenset({
        "PROCESS_ARTIFACT",
        "DOCUMENTATION",
        "PROJECTION",
        "GUIDANCE",
        "IMPLEMENTATION_METADATA",
    })
    assert FORBIDDEN_CONTROL_PLANE_RESPONSIBILITIES == frozenset({
        "ide",
        "model",
        "agent_loop",
        "workflow_engine",
        "replacement_parser",
        "replacement_indexer",
        "external_engineering_mechanism",
    })
    assert PERMITTED_CONTROL_PLANE_RESPONSIBILITIES == frozenset({
        "control_plane",
        "engineering_knowledge",
        "lifecycle_guidance",
        "engineering_gates",
        "authorization",
        "evidence_admissibility",
        "assessment",
        "completion_authority",
        "release_authority",
    })
    assert PERMITTED_V1_WORK_TYPES == frozenset({"FEATURE", "BUG_FIX"})
    assert PERMITTED_V1_DOMAINS == frozenset({"Backend"})
    assert PERMITTED_V1_HOSTS == frozenset({"VS Code", "Cursor", "Codex", "Antigravity"})
    assert evaluate_ch1_gate is evaluate_architecture_governance_gate


def test_arch_gov_pd_ch1_001_incl_m0054() -> None:
    valid = {
        "component_role": "control_plane",
        "responsibilities": ["engineering_gates"],
        "owns_ide_semantics": False,
        "owns_model_semantics": False,
        "owns_worker_semantics": False,
    }
    _assert_gate(
        evaluate_pd_ch1_001_control_plane_thesis(valid),
        GateState.MISSING,
        "PD-CH1-001",
        "Caller lacks qualified evaluator authority",
    )
    _assert_gate(
        evaluate_pd_ch1_001_control_plane_thesis(None, authority=AUTH),
        GateState.MISSING,
        "PD-CH1-001",
        "Omitted or invalid evidence mapping",
    )
    # Explicit False checks (M0054 = owns_model_semantics is not False)
    for key in ("owns_ide_semantics", "owns_model_semantics", "owns_worker_semantics"):
        for bad in (None, True, 0, "false"):
            ev = dict(valid, **{key: bad})
            _assert_gate(
                evaluate_pd_ch1_001_control_plane_thesis(ev, authority=AUTH),
                GateState.MISSING,
                "PD-CH1-001",
                f"{key} must be explicitly False",
            )
    # Forbidden role via component_role and fallback 'role' key
    _assert_gate(
        evaluate_pd_ch1_001_control_plane_thesis(dict(valid, component_role="  IDE "), authority=AUTH),
        GateState.MISSING,
        "PD-CH1-001",
        "Component declared with forbidden role: 'ide'",
    )
    ev_role = {k: v for k, v in valid.items() if k != "component_role"}
    ev_role["role"] = "Model"
    _assert_gate(
        evaluate_pd_ch1_001_control_plane_thesis(ev_role, authority=AUTH),
        GateState.MISSING,
        "PD-CH1-001",
        "Component declared with forbidden role: 'model'",
    )
    # Missing/invalid/empty responsibilities
    for bad_resp in (None, [], "engineering_gates", {}):
        _assert_gate(
            evaluate_pd_ch1_001_control_plane_thesis(dict(valid, responsibilities=bad_resp), authority=AUTH),
            GateState.MISSING,
            "PD-CH1-001",
            "Missing or empty responsibilities structure",
        )
    # Forbidden responsibility inside collection
    _assert_gate(
        evaluate_pd_ch1_001_control_plane_thesis(dict(valid, responsibilities=["control_plane", " Workflow_Engine "]), authority=AUTH),
        GateState.MISSING,
        "PD-CH1-001",
        "Component declared with forbidden responsibility: 'workflow_engine'",
    )
    # component_role omitted (None) still passes when responsibilities are valid
    ev_no_role = {k: v for k, v in valid.items() if k != "component_role"}
    _assert_gate(
        evaluate_pd_ch1_001_control_plane_thesis(ev_no_role, authority=AUTH),
        GateState.SATISFIED,
        "PD-CH1-001",
        "Control plane thesis verified",
    )
    res_ok = evaluate_pd_ch1_001_control_plane_thesis(valid, authority=AUTH)
    assert res_ok.state == GateState.SATISFIED
    assert res_ok.must_id == "PD-CH1-001"
    assert res_ok.detail == "Control plane thesis verified"


def test_arch_gov_pd_ch1_002_to_007_and_gate() -> None:
    # PD-CH1-002
    v2 = {
        "subordinate_to_frozen_package": True,
        "conflicts_with_kernel": False,
        "overrides_kernel_predicate": False,
        "shadows_canonical_semantics": False,
    }
    _assert_gate(
        evaluate_pd_ch1_002_frozen_package_subordination(v2),
        GateState.MISSING,
        "PD-CH1-002",
        "Caller lacks qualified evaluator authority",
    )
    _assert_gate(
        evaluate_pd_ch1_002_frozen_package_subordination("bad", authority=AUTH),  # type: ignore[arg-type]
        GateState.MISSING,
        "PD-CH1-002",
        "Omitted or invalid evidence mapping",
    )
    _assert_gate(
        evaluate_pd_ch1_002_frozen_package_subordination(dict(v2, subordinate_to_frozen_package=False), authority=AUTH),
        GateState.MISSING,
        "PD-CH1-002",
        "Product rule is not declared subordinate to frozen v6.0.1 package",
    )
    # Fallback key subordinate_to_kernel
    v2_alt = {k: v for k, v in v2.items() if k != "subordinate_to_frozen_package"}
    v2_alt["subordinate_to_kernel"] = True
    _assert_gate(
        evaluate_pd_ch1_002_frozen_package_subordination(v2_alt, authority=AUTH),
        GateState.SATISFIED,
        "PD-CH1-002",
        "Subordination to frozen package verified",
    )
    for key in ("conflicts_with_kernel", "overrides_kernel_predicate"):
        _assert_gate(
            evaluate_pd_ch1_002_frozen_package_subordination(dict(v2, **{key: None}), authority=AUTH),
            GateState.MISSING,
            "PD-CH1-002",
            f"{key} must be explicitly False",
        )
    _assert_gate(
        evaluate_pd_ch1_002_frozen_package_subordination(dict(v2, shadows_canonical_semantics=True), authority=AUTH),
        GateState.MISSING,
        "PD-CH1-002",
        "Conflicting or shadowing product rule rejected in favor of frozen kernel predicate",
    )

    # PD-CH1-004
    v4 = {
        "concept_name": "StepPack",
        "is_kernel_canonical": False,
        "presented_as_kernel_type": False,
        "classifications": ["PROJECTION"],
    }
    _assert_gate(
        evaluate_pd_ch1_004_concept_classification(v4),
        GateState.MISSING,
        "PD-CH1-004",
        "Caller lacks qualified evaluator authority",
    )
    _assert_gate(
        evaluate_pd_ch1_004_concept_classification(None, authority=AUTH),
        GateState.MISSING,
        "PD-CH1-004",
        "Omitted or invalid evidence mapping",
    )
    for bad_name in ("", None, 123):
        _assert_gate(
            evaluate_pd_ch1_004_concept_classification(dict(v4, concept_name=bad_name), authority=AUTH),
            GateState.MISSING,
            "PD-CH1-004",
            "Missing or invalid concept name",
        )
    _assert_gate(
        evaluate_pd_ch1_004_concept_classification(dict(v4, is_kernel_canonical=True), authority=AUTH),
        GateState.MISSING,
        "PD-CH1-004",
        "Product-layer concept presented as kernel canonical type",
    )
    _assert_gate(
        evaluate_pd_ch1_004_concept_classification(dict(v4, presented_as_kernel_type=None), authority=AUTH),
        GateState.MISSING,
        "PD-CH1-004",
        "presented_as_kernel_type must be explicitly False",
    )
    _assert_gate(
        evaluate_pd_ch1_004_concept_classification(dict(v4, classifications="PROJECTION"), authority=AUTH),
        GateState.MISSING,
        "PD-CH1-004",
        "Invalid classifications collection",
    )
    _assert_gate(
        evaluate_pd_ch1_004_concept_classification(dict(v4, classifications=["PROJECTION", "GUIDANCE"]), authority=AUTH),
        GateState.MISSING,
        "PD-CH1-004",
        "Concept must belong to exactly one classification, found 2",
    )
    v4_single = {k: v for k, v in v4.items() if k != "classifications"}
    v4_single["classification"] = None
    _assert_gate(
        evaluate_pd_ch1_004_concept_classification(v4_single, authority=AUTH),
        GateState.MISSING,
        "PD-CH1-004",
        "Concept must belong to exactly one classification, found 0",
    )
    v4_single["classification"] = "GUIDANCE"
    _assert_gate(
        evaluate_pd_ch1_004_concept_classification(v4_single, authority=AUTH),
        GateState.SATISFIED,
        "PD-CH1-004",
        "Concept classification verified",
    )
    # classifications=None without 'classification' key fails (kills M0167)
    v4_none = {k: v for k, v in v4.items() if k != "classifications"}
    v4_none["classifications"] = None
    _assert_gate(
        evaluate_pd_ch1_004_concept_classification(v4_none, authority=AUTH),
        GateState.MISSING,
        "PD-CH1-004",
        "Invalid classifications collection",
    )
    _assert_gate(
        evaluate_pd_ch1_004_concept_classification(dict(v4, classifications=["BOGUS"]), authority=AUTH),
        GateState.MISSING,
        "PD-CH1-004",
        "Classification 'BOGUS' not in closed product taxonomy",
    )

    # PD-CH1-005
    v5 = {"authority_class": "GUIDANCE", "self_asserted_trust": False}
    _assert_gate(
        evaluate_pd_ch1_005_authority_class_declaration(v5),
        GateState.MISSING,
        "PD-CH1-005",
        "Caller lacks qualified evaluator authority",
    )
    _assert_gate(
        evaluate_pd_ch1_005_authority_class_declaration(None, authority=AUTH),
        GateState.MISSING,
        "PD-CH1-005",
        "Omitted or invalid evidence mapping",
    )
    _assert_gate(
        evaluate_pd_ch1_005_authority_class_declaration({}, authority=AUTH),
        GateState.MISSING,
        "PD-CH1-005",
        "Artifact schema omits authority_class",
    )
    _assert_gate(
        evaluate_pd_ch1_005_authority_class_declaration({"authority_class": " UNKNOWN "}, authority=AUTH),
        GateState.MISSING,
        "PD-CH1-005",
        "Unregistered or invalid authority_class: 'UNKNOWN'",
    )
    _assert_gate(
        evaluate_pd_ch1_005_authority_class_declaration({"authority_class": "GUIDANCE", "self_asserted_trust": True}, authority=AUTH),
        GateState.MISSING,
        "PD-CH1-005",
        "authority_class must be a classification field, not a self-asserted trust verdict",
    )
    _assert_gate(
        evaluate_pd_ch1_005_authority_class_declaration(v5, authority=AUTH),
        GateState.SATISFIED,
        "PD-CH1-005",
        "Artifact authority class verified",
    )

    # PD-CH1-006
    v6 = {
        "source_namespace": "ns_a",
        "target_namespace": "ns_b",
        "defines_cross_namespace_authority": False,
        "cross_namespace_redefinition": False,
        "asserts_authority_over_target": False,
        "isolation_enforced": True,
    }
    _assert_gate(
        evaluate_pd_ch1_006_namespace_authority_isolation(v6),
        GateState.MISSING,
        "PD-CH1-006",
        "Caller lacks qualified evaluator authority",
    )
    _assert_gate(
        evaluate_pd_ch1_006_namespace_authority_isolation(None, authority=AUTH),
        GateState.MISSING,
        "PD-CH1-006",
        "Omitted or invalid evidence mapping",
    )
    _assert_gate(
        evaluate_pd_ch1_006_namespace_authority_isolation(dict(v6, defines_cross_namespace_authority=None), authority=AUTH),
        GateState.MISSING,
        "PD-CH1-006",
        "defines_cross_namespace_authority must be explicitly False",
    )
    _assert_gate(
        evaluate_pd_ch1_006_namespace_authority_isolation(dict(v6, cross_namespace_redefinition=True), authority=AUTH),
        GateState.MISSING,
        "PD-CH1-006",
        "Cross-namespace semantic authority definition rejected",
    )
    _assert_gate(
        evaluate_pd_ch1_006_namespace_authority_isolation(dict(v6, asserts_authority_over_target=True), authority=AUTH),
        GateState.MISSING,
        "PD-CH1-006",
        "Namespace 'ns_a' cannot assert authority over 'ns_b'",
    )
    # Same namespace asserting authority is permitted; only one namespace present also permitted (kills M0250, M0252)
    _assert_gate(
        evaluate_pd_ch1_006_namespace_authority_isolation(
            dict(v6, source_namespace="ns_a", target_namespace="ns_a", asserts_authority_over_target=True),
            authority=AUTH,
        ),
        GateState.SATISFIED,
        "PD-CH1-006",
        "Namespace authority isolation verified",
    )
    v6_only_src = {k: v for k, v in v6.items() if k != "target_namespace"}
    v6_only_src["asserts_authority_over_target"] = True
    _assert_gate(
        evaluate_pd_ch1_006_namespace_authority_isolation(v6_only_src, authority=AUTH),
        GateState.SATISFIED,
        "PD-CH1-006",
        "Namespace authority isolation verified",
    )
    v6_only_dst = {k: v for k, v in v6.items() if k != "source_namespace"}
    v6_only_dst["asserts_authority_over_target"] = True
    _assert_gate(
        evaluate_pd_ch1_006_namespace_authority_isolation(v6_only_dst, authority=AUTH),
        GateState.SATISFIED,
        "PD-CH1-006",
        "Namespace authority isolation verified",
    )
    v6_no_iso = {k: v for k, v in v6.items() if k != "isolation_enforced"}
    _assert_gate(
        evaluate_pd_ch1_006_namespace_authority_isolation(v6_no_iso, authority=AUTH),
        GateState.MISSING,
        "PD-CH1-006",
        "Missing required boolean attestation key 'isolation_enforced'",
    )
    res_bad_iso = evaluate_pd_ch1_006_namespace_authority_isolation(dict(v6, isolation_enforced="yes"), authority=AUTH)
    assert res_bad_iso.state == GateState.MISSING
    assert res_bad_iso.must_id == "PD-CH1-006"
    assert res_bad_iso.detail == "Invalid type for boolean key 'isolation_enforced': expected bool, got str"
    _assert_gate(
        evaluate_pd_ch1_006_namespace_authority_isolation(dict(v6, isolation_enforced=False), authority=AUTH),
        GateState.MISSING,
        "PD-CH1-006",
        "Insufficient namespace isolation evidence",
    )

    # PD-CH1-007
    v7 = {
        "removes_mandatory_control": False,
        "relaxes_evidence_floor": False,
        "lowers_security_floor": False,
        "work_type": "FEATURE",
        "domain": "Backend",
        "mandatory_controls_preserved": True,
    }
    _assert_gate(
        evaluate_pd_ch1_007_v1_authority_floor_preservation(v7),
        GateState.MISSING,
        "PD-CH1-007",
        "Caller lacks qualified evaluator authority",
    )
    _assert_gate(
        evaluate_pd_ch1_007_v1_authority_floor_preservation(None, authority=AUTH),
        GateState.MISSING,
        "PD-CH1-007",
        "Omitted or invalid evidence mapping",
    )
    _assert_gate(
        evaluate_pd_ch1_007_v1_authority_floor_preservation(dict(v7, removes_mandatory_control=None), authority=AUTH),
        GateState.MISSING,
        "PD-CH1-007",
        "removes_mandatory_control must be explicitly False",
    )
    for k in ("relaxes_evidence_floor", "lowers_security_floor"):
        _assert_gate(
            evaluate_pd_ch1_007_v1_authority_floor_preservation(dict(v7, **{k: True}), authority=AUTH),
            GateState.MISSING,
            "PD-CH1-007",
            "v1 slice cannot remove or relax mandatory kernel/evidence/security controls",
        )
    _assert_gate(
        evaluate_pd_ch1_007_v1_authority_floor_preservation(dict(v7, work_type="REFACTOR"), authority=AUTH),
        GateState.MISSING,
        "PD-CH1-007",
        "Work type 'REFACTOR' outside declared v1 slice",
    )
    _assert_gate(
        evaluate_pd_ch1_007_v1_authority_floor_preservation(dict(v7, domain="Frontend"), authority=AUTH),
        GateState.MISSING,
        "PD-CH1-007",
        "Domain 'Frontend' outside declared v1 slice",
    )
    _assert_gate(
        evaluate_pd_ch1_007_v1_authority_floor_preservation(dict(v7, mandatory_controls_preserved=1), authority=AUTH),
        GateState.MISSING,
        "PD-CH1-007",
        "Evidence must explicitly confirm mandatory authority floor is preserved",
    )
    _assert_gate(
        evaluate_pd_ch1_007_v1_authority_floor_preservation(dict(v7, work_type="bug_fix"), authority=AUTH),
        GateState.SATISFIED,
        "PD-CH1-007",
        "v1 authority floor preservation verified",
    )

    # Aggregate gate
    _assert_gate(
        evaluate_architecture_governance_gate([]),
        GateState.MISSING,
        "PD-CH1-001",
        "Caller lacks qualified evaluator authority",
    )
    _assert_gate(
        evaluate_architecture_governance_gate([], authority=AUTH),
        GateState.MISSING,
        "PD-CH1-001",
        "No architectural evidence provided",
    )
    _assert_gate(
        evaluate_architecture_governance_gate(["bad"], authority=AUTH),  # type: ignore[list-item]
        GateState.MISSING,
        "PD-CH1-001",
        "Invalid evidence item format",
    )
    _assert_gate(
        evaluate_architecture_governance_gate([{"must_id": "NOPE"}], authority=AUTH),
        GateState.MISSING,
        "PD-CH1-001",
        "Unrecognized must_id: 'NOPE'",
    )
    _assert_gate(
        evaluate_architecture_governance_gate([{"must_id": "PD-CH1-005"}], authority=AUTH),
        GateState.MISSING,
        "PD-CH1-005",
        "Artifact schema omits authority_class",
    )
    all_ok = evaluate_architecture_governance_gate(
        [
            {"must_id": "PD-CH1-001", **valid_p1()},
            {"must_id": "PD-CH1-002", **v2},
            {"must_id": "PD-CH1-004", **v4},
            {"must_id": "PD-CH1-005", **v5},
            {"must_id": "PD-CH1-006", **v6},
            {"must_id": "PD-CH1-007", **v7},
        ],
        authority=AUTH,
    )
    _assert_gate(all_ok, GateState.SATISFIED, "PD-CH1-001", "All architectural governance rules satisfied")


def valid_p1() -> dict:
    return {
        "component_role": "control_plane",
        "responsibilities": ["engineering_gates"],
        "owns_ide_semantics": False,
        "owns_model_semantics": False,
        "owns_worker_semantics": False,
    }


# =============================================================================
# adapter_diff_spec_anchors (incl. carry-forward M0103, M0166, M0169)
# =============================================================================


def test_adapter_diff_spec_anchors_all_paths() -> None:
    from sclass.product.adapter_diff_spec_anchors import VALID_THRESHOLD_UNITS
    assert VALID_THRESHOLD_UNITS == frozenset({
        "percentage", "ratio", "bool", "count", "bytes", "ms", "seconds", "bp", "fraction"
    })
    assert REQUIRED_ARTIFACT_FIELDS == frozenset({
        "objective_revision",
        "source_digest",
        "artifact_type",
        "owning_authority",
    })

    # PD-F10-007
    _assert_gate(
        evaluate_pd_f10_007_differential_detection({"a": 1}, {"a": 1}, {"e": 1}, {"e": 1}),
        GateState.MISSING,
        "PD-F10-007",
        "Caller lacks qualified evaluator authority",
    )
    _assert_gate(
        evaluate_pd_f10_007_differential_detection(None, {"a": 1}, {"e": 1}, {"e": 1}, authority=AUTH),
        GateState.MISSING,
        "PD-F10-007",
        "Canonical semantics evidence omitted or incomplete",
    )
    _assert_gate(
        evaluate_pd_f10_007_differential_detection({"a": 1}, None, {"e": 1}, {"e": 1}, authority=AUTH),
        GateState.MISSING,
        "PD-F10-007",
        "Canonical semantics evidence omitted or incomplete",
    )
    _assert_gate(
        evaluate_pd_f10_007_differential_detection({"a": 1}, {"a": 2}, {"e": 1}, {"e": 1}, authority=AUTH),
        GateState.MISSING,
        "PD-F10-007",
        "Semantic mismatch detected between differential runs",
    )
    for bad_ev in (None, {}, [], "abc"):
        _assert_gate(
            evaluate_pd_f10_007_differential_detection({"a": 1}, {"a": 1}, bad_ev, {"e": 1}, authority=AUTH),  # type: ignore[arg-type]
            GateState.MISSING,
            "PD-F10-007",
            "evidence_bindings_primary must be a non-empty mapping or sequence",
        )
        _assert_gate(
            evaluate_pd_f10_007_differential_detection({"a": 1}, {"a": 1}, {"e": 1}, bad_ev, authority=AUTH),  # type: ignore[arg-type]
            GateState.MISSING,
            "PD-F10-007",
            "evidence_bindings_secondary must be a non-empty mapping or sequence",
        )
    _assert_gate(
        evaluate_pd_f10_007_differential_detection({"a": 1}, {"a": 1}, {"e": 1}, {"e": 2}, authority=AUTH),
        GateState.MISSING,
        "PD-F10-007",
        "Evidence binding mismatch detected between differential runs",
    )
    _assert_gate(
        evaluate_pd_f10_007_differential_detection({"b": 2, "a": 1}, {"a": 1, "b": 2}, ["e1"], ["e1"], authority=AUTH),
        GateState.SATISFIED,
        "PD-F10-007",
        "Differential detection verified: canonical semantics and evidence bindings match",
    )

    # PD-CH3-015 (hit every require_*_field message)
    _assert_gate(
        evaluate_pd_ch3_015_artifact_binding_integrity("r1", "sha256:a", "Plan", "owner"),
        GateState.MISSING,
        "PD-CH3-015",
        "Caller lacks qualified evaluator authority",
    )
    for field_name, kwargs in [
        ("shadows_canonical_object", dict(objective_revision="r1", source_digest="d", artifact_type="Plan", owning_authority="own", shadows_canonical_object=1)),
        ("objective_revision", dict(objective_revision="", source_digest="d", artifact_type="Plan", owning_authority="own")),
        ("source_digest", dict(objective_revision="r1", source_digest="", artifact_type="Plan", owning_authority="own")),
        ("artifact_type", dict(objective_revision="r1", source_digest="d", artifact_type="", owning_authority="own")),
        ("owning_authority", dict(objective_revision="r1", source_digest="d", artifact_type="Plan", owning_authority="")),
    ]:
        res = evaluate_pd_ch3_015_artifact_binding_integrity(authority=AUTH, **kwargs)  # type: ignore[arg-type]
        assert res.state == GateState.MISSING
        assert res.must_id == "PD-CH3-015"
        assert f"'{field_name}'" in res.detail
    for bad_own in ("x", "true", "FALSE"):
        _assert_gate(
            evaluate_pd_ch3_015_artifact_binding_integrity("r1", "d", "Plan", bad_own, authority=AUTH),
            GateState.MISSING,
            "PD-CH3-015",
            f"Invalid owning_authority value '{bad_own}': must be a valid authority identifier",
        )
    # Boundary: len == 2 passes (kills M0077 int_inc 2 -> 3)
    _assert_gate(
        evaluate_pd_ch3_015_artifact_binding_integrity("r1", "d", "Plan", "ab", authority=AUTH),
        GateState.SATISFIED,
        "PD-CH3-015",
        "Product artifact binds objective revision, source digest, artifact type, and owning authority",
    )
    _assert_gate(
        evaluate_pd_ch3_015_artifact_binding_integrity("r1", "d", "Plan", "owner", shadows_canonical_object=True, authority=AUTH),
        GateState.MISSING,
        "PD-CH3-015",
        "Product document attempts to shadow canonical object id",
    )
    _assert_gate(
        evaluate_pd_ch3_015_artifact_binding_integrity("r1", "d", "Plan", "owner", authority=AUTH),
        GateState.SATISFIED,
        "PD-CH3-015",
        "Product artifact binds objective revision, source digest, artifact type, and owning authority",
    )

    # PD-CH3-016 (incl. carry-forward M0103: key 'anchor_digest')
    _assert_gate(
        evaluate_pd_ch3_016_spec_anchor_resolution("p.md", "# H", (1, 2), "sha256:a", file_length_lines=10),
        GateState.MISSING,
        "PD-CH3-016",
        "Caller lacks qualified evaluator authority",
    )
    for field_name, kwargs in [
        ("is_fuzzy_match", dict(spec_path="p", symbol_or_heading="H", line_range=(1, 2), anchor_digest="d", is_fuzzy_match="no", file_length_lines=10)),
        ("spec_path", dict(spec_path="", symbol_or_heading="H", line_range=(1, 2), anchor_digest="d", file_length_lines=10)),
        ("symbol_or_heading", dict(spec_path="p", symbol_or_heading="", line_range=(1, 2), anchor_digest="d", file_length_lines=10)),
        ("anchor_digest", dict(spec_path="p", symbol_or_heading="H", line_range=(1, 2), anchor_digest="", file_length_lines=10)),
    ]:
        res = evaluate_pd_ch3_016_spec_anchor_resolution(authority=AUTH, **kwargs)  # type: ignore[arg-type]
        assert res.state == GateState.MISSING
        assert res.must_id == "PD-CH3-016"
        assert f"'{field_name}'" in res.detail
    for bad_len in (None, True, 10.5, "10"):
        _assert_gate(
            evaluate_pd_ch3_016_spec_anchor_resolution("p", "H", (1, 2), "d", file_length_lines=bad_len, authority=AUTH),  # type: ignore[arg-type]
            GateState.MISSING,
            "PD-CH3-016",
            f"Invalid type for key 'file_length_lines': expected int, got {type(bad_len).__name__}",
        )
    for bad_range in (None, (1,), (1, 2, 3), (True, 2), (1, False), "1-2"):
        _assert_gate(
            evaluate_pd_ch3_016_spec_anchor_resolution("p", "H", bad_range, "d", file_length_lines=10, authority=AUTH),  # type: ignore[arg-type]
            GateState.MISSING,
            "PD-CH3-016",
            "Normative requirement unresolved or supplied fuzzy symbol match",
        )
    _assert_gate(
        evaluate_pd_ch3_016_spec_anchor_resolution("p", "H", (1, 2), "d", is_fuzzy_match=True, file_length_lines=10, authority=AUTH),
        GateState.MISSING,
        "PD-CH3-016",
        "Normative requirement unresolved or supplied fuzzy symbol match",
    )
    for bad_bounds in ((0, 2), (1, 11), (5, 4)):
        _assert_gate(
            evaluate_pd_ch3_016_spec_anchor_resolution("p", "H", bad_bounds, "d", file_length_lines=10, authority=AUTH),
            GateState.MISSING,
            "PD-CH3-016",
            f"Line range {bad_bounds} beyond file length or invalid",
        )
    _assert_gate(
        evaluate_pd_ch3_016_spec_anchor_resolution("p", "H", (1, 10), "d1", expected_anchor_digest="d2", file_length_lines=10, authority=AUTH),
        GateState.MISSING,
        "PD-CH3-016",
        "Anchor digest mismatch; dependent artifacts invalidated",
    )
    _assert_gate(
        evaluate_pd_ch3_016_spec_anchor_resolution("p", "H", [1, 10], "d1", expected_anchor_digest="d1", file_length_lines=10, authority=AUTH),  # type: ignore[arg-type]
        GateState.SATISFIED,
        "PD-CH3-016",
        "Normative requirement resolved to exact spec path, symbol/heading, and valid line range",
    )

    # PD-CH3-017 (incl. carry-forward M0166: threshold_unit, M0169: policy_revision)
    _assert_gate(
        evaluate_pd_ch3_017_predicate_measurable_thresholds("p", 1.0, "ms", "d", "r1"),
        GateState.MISSING,
        "PD-CH3-017",
        "Caller lacks qualified evaluator authority",
    )
    _assert_gate(
        evaluate_pd_ch3_017_predicate_measurable_thresholds("p", 1.0, None, "d", "r1", authority=AUTH),
        GateState.MISSING,
        "PD-CH3-017",
        "Predicate threshold unit omitted or missing policy digest/revision",
    )
    for field_name, kwargs in [
        ("is_undecidable", dict(predicate="p", threshold_value=1, threshold_unit="ms", policy_digest="d", policy_revision="r1", is_undecidable=1)),
        ("predicate", dict(predicate="", threshold_value=1, threshold_unit="ms", policy_digest="d", policy_revision="r1")),
        ("threshold_value", dict(predicate="p", threshold_value=True, threshold_unit="ms", policy_digest="d", policy_revision="r1")),
        ("threshold_unit", dict(predicate="p", threshold_value=1, threshold_unit="", policy_digest="d", policy_revision="r1")),
        ("policy_digest", dict(predicate="p", threshold_value=1, threshold_unit="ms", policy_digest="", policy_revision="r1")),
        ("policy_revision", dict(predicate="p", threshold_value=1, threshold_unit="ms", policy_digest="d", policy_revision="")),
    ]:
        res = evaluate_pd_ch3_017_predicate_measurable_thresholds(authority=AUTH, **kwargs)  # type: ignore[arg-type]
        assert res.state == GateState.MISSING
        assert res.must_id == "PD-CH3-017"
        assert f"'{field_name}'" in res.detail
    _assert_gate(
        evaluate_pd_ch3_017_predicate_measurable_thresholds("p", 1, "parsecs", "d", "r1", authority=AUTH),
        GateState.MISSING,
        "PD-CH3-017",
        "Invalid threshold_unit 'parsecs': must be a declared measurable threshold unit",
    )
    _assert_gate(
        evaluate_pd_ch3_017_predicate_measurable_thresholds("p", 1, " MS ", "d", "r1", is_undecidable=True, authority=AUTH),
        GateState.MISSING,
        "PD-CH3-017",
        "Undecidable or unsupported predicate cannot return PASS",
    )
    _assert_gate(
        evaluate_pd_ch3_017_predicate_measurable_thresholds("p", 1, "ms", "d1", "r1", expected_policy_digest="d2", authority=AUTH),
        GateState.MISSING,
        "PD-CH3-017",
        "Threshold value edited without corresponding policy revision digest update",
    )
    _assert_gate(
        evaluate_pd_ch3_017_predicate_measurable_thresholds("p", 1, "ms", "d1", "r1", expected_policy_digest="d1", authority=AUTH),
        GateState.SATISFIED,
        "PD-CH3-017",
        "Mechanical spec-quality predicate bound to explicit measurable threshold and policy digest",
    )

    # PD-CH3-018
    _assert_gate(
        evaluate_pd_ch3_018_clarification_authorized_outcome("c1", "sha256:abc", "human"),
        GateState.MISSING,
        "PD-CH3-018",
        "Caller lacks qualified evaluator authority",
    )
    for field_name, kwargs in [
        ("is_model_inference", dict(clarification_id="c1", authorized_outcome_digest="sha256:a", resolver_identity="h", is_model_inference="no")),
        ("is_silent", dict(clarification_id="c1", authorized_outcome_digest="sha256:a", resolver_identity="h", is_silent="no")),
        ("clarification_id", dict(clarification_id="", authorized_outcome_digest="sha256:a", resolver_identity="h")),
        ("authorized_outcome_digest", dict(clarification_id="c1", authorized_outcome_digest="", resolver_identity="h")),
        ("resolver_identity", dict(clarification_id="c1", authorized_outcome_digest="sha256:a", resolver_identity="")),
    ]:
        res = evaluate_pd_ch3_018_clarification_authorized_outcome(authority=AUTH, **kwargs)  # type: ignore[arg-type]
        assert res.state == GateState.MISSING
        assert res.must_id == "PD-CH3-018"
        assert f"'{field_name}'" in res.detail
    for bad_dig in ("md5:1234", "sha256:", "  sha256:  "):
        _assert_gate(
            evaluate_pd_ch3_018_clarification_authorized_outcome("c1", bad_dig, "human", authority=AUTH),
            GateState.MISSING,
            "PD-CH3-018",
            f"Invalid authorized_outcome_digest '{bad_dig}': expected sha256:<digest>",
        )
    for inf, sil in ((True, False), (False, True)):
        _assert_gate(
            evaluate_pd_ch3_018_clarification_authorized_outcome(
                "c1", "sha256:a", "human", is_model_inference=inf, is_silent=sil, authority=AUTH
            ),
            GateState.MISSING,
            "PD-CH3-018",
            "Blocking clarification lacks authorized outcome digest or relies on model inference/silence",
        )
    _assert_gate(
        evaluate_pd_ch3_018_clarification_authorized_outcome("c1", "sha256:a", "Agent-01", authority=AUTH),
        GateState.MISSING,
        "PD-CH3-018",
        "Clarification outcome recorded by an agent-reachable key rather than authorized human",
    )
    _assert_gate(
        evaluate_pd_ch3_018_clarification_authorized_outcome("c1", "sha256:a", "human-1", authority=AUTH),
        GateState.SATISFIED,
        "PD-CH3-018",
        "Blocking clarification resolved with authorized outcome digest and confirmed non-agent resolver",
    )

    # PD-CH3-020
    _assert_gate(
        evaluate_pd_ch3_020_spec_change_replay_point("d", ["e1"], "P2", invalidated_evidence=True),
        GateState.MISSING,
        "PD-CH3-020",
        "Caller lacks qualified evaluator authority",
    )
    for field_name, kwargs in [
        ("spec_anchor_digest", dict(spec_anchor_digest="", affected_evidence_digests=["e1"], earliest_replay_phase="P2")),
        ("earliest_replay_phase", dict(spec_anchor_digest="d", affected_evidence_digests=["e1"], earliest_replay_phase="")),
    ]:
        res = evaluate_pd_ch3_020_spec_change_replay_point(authority=AUTH, **kwargs)
        assert res.state == GateState.MISSING
        assert res.must_id == "PD-CH3-020"
        assert f"'{field_name}'" in res.detail
    for bad_seq in (None, [], "e1", b"e1", {"e1": 1}):
        _assert_gate(
            evaluate_pd_ch3_020_spec_change_replay_point("d", bad_seq, "P2", invalidated_evidence=True, authority=AUTH),  # type: ignore[arg-type]
            GateState.MISSING,
            "PD-CH3-020",
            f"Invalid type or empty value for key 'affected_evidence_digests': expected non-empty Sequence, got {type(bad_seq).__name__}",
        )
    _assert_gate(
        evaluate_pd_ch3_020_spec_change_replay_point("d", ["e1"], "P99", invalidated_evidence=True, authority=AUTH),
        GateState.MISSING,
        "PD-CH3-020",
        "Invalid earliest replay phase: P99",
    )
    _assert_gate(
        evaluate_pd_ch3_020_spec_change_replay_point("d", ["e1"], STANDARD_LIFECYCLE_PHASES[2], invalidated_evidence=False, authority=AUTH),
        GateState.MISSING,
        "PD-CH3-020",
        "Affected evidence digests not invalidated after anchor change",
    )
    _assert_gate(
        evaluate_pd_ch3_020_spec_change_replay_point("d", ["e1"], "P2", invalidated_evidence=True, authority=AUTH),
        GateState.SATISFIED,
        "PD-CH3-020",
        "Spec change identified earliest replay point (P2) and invalidated affected evidence",
    )

    # Aggregate evaluate_b4_b_gate: non-mapping (incl. string containing dispatch key -> kills M0275) and empty payload
    empty = evaluate_b4_b_gate("bad", authority=AUTH)  # type: ignore[arg-type]
    assert evaluate_b4_b_gate("objective_revision", authority=AUTH)["PD-CH3-015"].state == GateState.MISSING  # type: ignore[arg-type]
    assert set(empty.keys()) == {"PD-F10-007", "PD-CH3-015", "PD-CH3-016", "PD-CH3-017", "PD-CH3-018", "PD-CH3-020"}
    for mid, gout in empty.items():
        assert gout.must_id == mid
    assert empty["PD-F10-007"].detail == "Payload missing differential detection keys"
    assert empty["PD-CH3-015"].detail == "Payload missing artifact binding integrity keys"
    assert empty["PD-CH3-016"].detail == "Payload missing required spec anchor keys"
    assert empty["PD-CH3-017"].detail == "Payload missing required key: predicate"
    assert empty["PD-CH3-018"].detail == "Payload missing required key: clarification_id"
    assert empty["PD-CH3-020"].detail == "Payload missing spec change replay keys"

    # Single-key presence checks for evaluate_b4_b_gate (kills all `or -> and` + str_empty key checks)
    b4b_only = [
        ({"canonical_semantics_primary": {"a": 1}}, "PD-F10-007", "Canonical semantics evidence omitted or incomplete"),
        ({"canonical_semantics_secondary": {"a": 1}}, "PD-F10-007", "Canonical semantics evidence omitted or incomplete"),
        ({"canonical_semantics_primary": {"a": 1}, "canonical_semantics_secondary": {"a": 1}, "evidence_bindings_primary": {"e": 1}}, "PD-F10-007", "evidence_bindings_secondary must be a non-empty mapping or sequence"),
        ({"canonical_semantics_primary": {"a": 1}, "canonical_semantics_secondary": {"a": 1}, "evidence_bindings_secondary": {"e": 1}}, "PD-F10-007", "evidence_bindings_primary must be a non-empty mapping or sequence"),
        ({"objective_revision": "r1"}, "PD-CH3-015", "Invalid type or empty value for key 'source_digest'"),
        ({"source_digest": "d1"}, "PD-CH3-015", "Invalid type or empty value for key 'objective_revision'"),
        ({"objective_revision": "r1", "source_digest": "d1", "artifact_type": "Plan"}, "PD-CH3-015", "Invalid type or empty value for key 'owning_authority'"),
        ({"objective_revision": "r1", "source_digest": "d1", "owning_authority": "own"}, "PD-CH3-015", "Invalid type or empty value for key 'artifact_type'"),
        ({"objective_revision": "r1", "source_digest": "d1", "artifact_type": "Plan", "owning_authority": "own", "shadows_canonical_object": True}, "PD-CH3-015", "Product document attempts to shadow canonical object id"),
        ({"spec_path": "p.md"}, "PD-CH3-016", "Invalid type or empty value for key 'symbol_or_heading'"),
        ({"anchor_digest": "d1"}, "PD-CH3-016", "Invalid type or empty value for key 'spec_path'"),
        ({"spec_path": "p.md", "symbol_or_heading": "H", "line_range": (1, 2), "anchor_digest": "d1", "expected_anchor_digest": "d2"}, "PD-CH3-016", "Anchor digest mismatch; dependent artifacts invalidated"),
        ({"spec_path": "p.md", "symbol_or_heading": "H", "line_range": (1, 2), "anchor_digest": "d1", "is_fuzzy_match": True}, "PD-CH3-016", "Normative requirement unresolved or supplied fuzzy symbol match"),
        ({"predicate": "cov", "threshold_value": 1, "threshold_unit": "ms", "policy_digest": "d1", "policy_revision": "pr1", "is_undecidable": True}, "PD-CH3-017", "Undecidable or unsupported predicate cannot return PASS"),
        ({"predicate": "cov", "threshold_value": 1, "threshold_unit": "ms", "policy_digest": "d1", "policy_revision": "pr1", "expected_policy_digest": "d2"}, "PD-CH3-017", "Threshold value edited without corresponding policy revision digest update"),
        ({"predicate": "cov", "threshold_value": 1, "threshold_unit": "ms", "policy_digest": "d1"}, "PD-CH3-017", "Invalid type or empty value for key 'policy_revision'"),
        ({"predicate": "cov", "threshold_value": 1, "threshold_unit": "ms", "policy_revision": "pr1"}, "PD-CH3-017", "Invalid type or empty value for key 'policy_digest'"),
        ({"predicate": "cov", "threshold_unit": "ms", "policy_digest": "d1", "policy_revision": "pr1"}, "PD-CH3-017", "Invalid type for numeric key 'threshold_value': expected int/float, got NoneType"),
        ({"predicate": "cov", "threshold_value": 1, "policy_digest": "d1", "policy_revision": "pr1"}, "PD-CH3-017", "Predicate threshold unit omitted or missing policy digest/revision"),
        ({"clarification_id": "c1", "authorized_outcome_digest": "sha256:a", "resolver_identity": "human", "is_model_inference": True}, "PD-CH3-018", "Blocking clarification lacks authorized outcome digest or relies on model inference/silence"),
        ({"clarification_id": "c1", "authorized_outcome_digest": "sha256:a", "resolver_identity": "human", "is_silent": True}, "PD-CH3-018", "Blocking clarification lacks authorized outcome digest or relies on model inference/silence"),
        ({"clarification_id": "c1", "authorized_outcome_digest": "sha256:a"}, "PD-CH3-018", "Invalid type or empty value for key 'resolver_identity'"),
        ({"clarification_id": "c1", "resolver_identity": "human"}, "PD-CH3-018", "Invalid type or empty value for key 'authorized_outcome_digest'"),
        ({"spec_anchor_digest": "d1"}, "PD-CH3-020", "Invalid type or empty value for key 'earliest_replay_phase'"),
        ({"affected_evidence_digests": ["e1"]}, "PD-CH3-020", "Invalid type or empty value for key 'spec_anchor_digest'"),
        ({"spec_anchor_digest": "d1", "affected_evidence_digests": ["e1"], "earliest_replay_phase": "P2", "invalidated_evidence": False}, "PD-CH3-020", "Affected evidence digests not invalidated after anchor change"),
    ]
    for partial, mid, prefix in b4b_only:
        pr = evaluate_b4_b_gate(partial, authority=AUTH)
        assert pr[mid].state == GateState.MISSING
        assert pr[mid].detail.startswith(prefix), (partial, pr[mid].detail)
    # Default file_length_lines=1000 boundary (kills M0323)
    b4b_len_ok = evaluate_b4_b_gate(
        {"spec_path": "p", "symbol_or_heading": "H", "line_range": (1, 1000), "anchor_digest": "d"},
        authority=AUTH,
    )
    assert b4b_len_ok["PD-CH3-016"].state == GateState.SATISFIED
    b4b_len_over = evaluate_b4_b_gate(
        {"spec_path": "p", "symbol_or_heading": "H", "line_range": (1, 1001), "anchor_digest": "d"},
        authority=AUTH,
    )
    assert b4b_len_over["PD-CH3-016"].detail == "Line range (1, 1001) beyond file length or invalid"
    b4b_len_custom = evaluate_b4_b_gate(
        {"spec_path": "p", "symbol_or_heading": "H", "line_range": (1, 10), "anchor_digest": "d", "file_length_lines": 5},
        authority=AUTH,
    )
    assert b4b_len_custom["PD-CH3-016"].detail == "Line range (1, 10) beyond file length or invalid"

    # Aggregate satisfied
    full = evaluate_b4_b_gate(
        {
            "canonical_semantics_primary": {"x": 1},
            "canonical_semantics_secondary": {"x": 1},
            "evidence_bindings_primary": {"e": 1},
            "evidence_bindings_secondary": {"e": 1},
            "objective_revision": "r1",
            "source_digest": "sha256:a",
            "artifact_type": "Plan",
            "owning_authority": "owner",
            "spec_path": "p.md",
            "symbol_or_heading": "H",
            "line_range": (1, 5),
            "anchor_digest": "sha256:b",
            "predicate": "cov",
            "threshold_value": 100,
            "threshold_unit": "percentage",
            "policy_digest": "sha256:c",
            "policy_revision": "pr1",
            "clarification_id": "c1",
            "authorized_outcome_digest": "sha256:d",
            "resolver_identity": "human",
            "spec_anchor_digest": "sha256:e",
            "affected_evidence_digests": ["ev1"],
            "earliest_replay_phase": "P2",
            "invalidated_evidence": True,
        },
        authority=AUTH,
    )
    assert all(v.state == GateState.SATISFIED for v in full.values())


# =============================================================================
# adapter_qualification_contract
# =============================================================================


def test_adapter_qualification_contract_all_paths() -> None:
    assert UNMAPPED_IN_MASTER == "UNMAPPED_IN_MASTER"
    assert CAPABILITY_FAMILY_TO_CATEGORY["security-scanner"] == UNMAPPED_IN_MASTER
    cat = sorted(DECLARED_ADAPTER_CATEGORIES)[0]
    ext_cat = sorted(EXTENSION_CATEGORIES)[0]

    # PD-F10-001
    _assert_gate(
        evaluate_pd_f10_001_contract_invocation({"cmd": "run"}, {"category": cat}, cat),
        GateState.MISSING,
        "PD-F10-001",
        "Caller lacks qualified evaluator authority",
    )
    for tc, ar in ((None, {"a": 1}), ({}, {"a": 1}), ({"a": 1}, None), ({"a": 1}, {})):
        _assert_gate(
            evaluate_pd_f10_001_contract_invocation(tc, ar, cat, authority=AUTH),
            GateState.MISSING,
            "PD-F10-001",
            "Executable-spec tooling invoked without declared F10 adapter record",
        )
    _assert_gate(
        evaluate_pd_f10_001_contract_invocation({"c": 1}, {"c": 1}, 123, authority=AUTH),  # type: ignore[arg-type]
        GateState.MISSING,
        "PD-F10-001",
        "Undeclared adapter category: category must be a string in DECLARED_ADAPTER_CATEGORIES: 123",
    )
    _assert_gate(
        evaluate_pd_f10_001_contract_invocation({"c": 1}, {"c": 1}, ext_cat, authority=AUTH),
        GateState.MISSING,
        "PD-F10-001",
        f"Extension category '{ext_cat}' is not accepted as an F10 category pending Master amendment (Item H)",
    )
    _assert_gate(
        evaluate_pd_f10_001_contract_invocation({"c": 1}, {"c": 1}, "bogus", authority=AUTH),
        GateState.MISSING,
        "PD-F10-001",
        "Undeclared adapter category: category must be provided and in DECLARED_ADAPTER_CATEGORIES: bogus",
    )
    _assert_gate(
        evaluate_pd_f10_001_contract_invocation({"c": 1}, {"category": ext_cat}, cat, authority=AUTH),
        GateState.MISSING,
        "PD-F10-001",
        f"Adapter record declares extension category '{ext_cat}', not accepted pending Master amendment (Item H)",
    )
    _assert_gate(
        evaluate_pd_f10_001_contract_invocation({"c": 1}, {"category": "other"}, cat, authority=AUTH),
        GateState.MISSING,
        "PD-F10-001",
        f"Adapter record category 'other' does not match declared category '{cat}'",
    )
    _assert_gate(
        evaluate_pd_f10_001_contract_invocation({"c": 1}, {"category": cat, "declared_contract": False}, cat, authority=AUTH),
        GateState.MISSING,
        "PD-F10-001",
        "Adapter record declared_contract must be True",
    )
    _assert_gate(
        evaluate_pd_f10_001_contract_invocation({"c": 1}, {"category": cat, "self_attested": True}, cat, authority=AUTH),
        GateState.MISSING,
        "PD-F10-001",
        "Self-attested adapter claim rejected; declared F10 contract required",
    )
    _assert_gate(
        evaluate_pd_f10_001_contract_invocation({"c": 1}, {"category": cat, "declared_contract": True}, cat, authority=AUTH),
        GateState.SATISFIED,
        "PD-F10-001",
        "Tooling invoked through declared F10 adapter contract and category",
    )

    # PD-F10-002
    good_adapter = {
        "qualification_record_ref": "QR-1",
        "evidence_binding_fields": sorted(FROZEN_EVIDENCE_BINDING_FIELDS),
        "adapter_digest": "sha256:" + "a" * 64,
        "schemas": {"input_schema": {"type": "object"}, "output_schema": {"type": "object"}},
    }
    _assert_gate(
        evaluate_pd_f10_002_usable_adapter_binding(good_adapter),
        GateState.MISSING,
        "PD-F10-002",
        "Caller lacks qualified evaluator authority",
    )
    _assert_gate(
        evaluate_pd_f10_002_usable_adapter_binding({}, authority=AUTH),
        GateState.MISSING,
        "PD-F10-002",
        "Missing adapter payload",
    )
    _assert_gate(
        evaluate_pd_f10_002_usable_adapter_binding(dict(good_adapter, self_attested=True), authority=AUTH),
        GateState.MISSING,
        "PD-F10-002",
        "Self-attested adapter cannot satisfy usable adapter binding",
    )
    _assert_gate(
        evaluate_pd_f10_002_usable_adapter_binding(dict(good_adapter, qualification_record_ref="   "), authority=AUTH),
        GateState.MISSING,
        "PD-F10-002",
        "Adapter missing qualification record reference",
    )
    _assert_gate(
        evaluate_pd_f10_002_usable_adapter_binding(dict(good_adapter, evidence_binding_fields="bad"), authority=AUTH),
        GateState.MISSING,
        "PD-F10-002",
        "Adapter evidence_binding_fields must be a collection",
    )
    missing_one = sorted(FROZEN_EVIDENCE_BINDING_FIELDS)
    dropped = missing_one.pop()
    _assert_gate(
        evaluate_pd_f10_002_usable_adapter_binding(dict(good_adapter, evidence_binding_fields=missing_one), authority=AUTH),
        GateState.MISSING,
        "PD-F10-002",
        f"Adapter omits frozen evidence-binding fields: ['{dropped}']",
    )
    _assert_gate(
        evaluate_pd_f10_002_usable_adapter_binding(dict(good_adapter, adapter_digest="0" * 64), authority=AUTH),
        GateState.MISSING,
        "PD-F10-002",
        "Adapter missing valid immutable tool_identity or adapter_digest",
    )
    _assert_gate(
        evaluate_pd_f10_002_usable_adapter_binding(dict(good_adapter, schemas={"input_schema": {}}), authority=AUTH),
        GateState.MISSING,
        "PD-F10-002",
        "Adapter schemas binding incomplete",
    )
    _assert_gate(
        evaluate_pd_f10_002_usable_adapter_binding(good_adapter, conformance_report={"verdict": "UNQUALIFIED"}, authority=AUTH),
        GateState.MISSING,
        "PD-F10-002",
        "Bound conformance_report is missing or UNQUALIFIED",
    )
    _assert_gate(
        evaluate_pd_f10_002_usable_adapter_binding(good_adapter, conformance_report={"verdict": "QUALIFIED"}, authority=AUTH),
        GateState.SATISFIED,
        "PD-F10-002",
        "Usable adapter binds qualification record and all frozen evidence-binding fields",
    )

    # PD-F10-003
    _assert_gate(
        evaluate_pd_f10_003_adapter_registration_authority("human", "register"),
        GateState.MISSING,
        "PD-F10-003",
        "Caller lacks qualified evaluator authority",
    )
    for act, op in (("", "register"), ("human", "  "), (1, "register")):
        _assert_gate(
            evaluate_pd_f10_003_adapter_registration_authority(act, op, authority=AUTH),  # type: ignore[arg-type]
            GateState.MISSING,
            "PD-F10-003",
            "Arguments actor and operation must be non-empty strings",
        )
    _assert_gate(
        evaluate_pd_f10_003_adapter_registration_authority(" Agent-1", "register", authority=AUTH),
        GateState.MISSING,
        "PD-F10-003",
        "Agent attempts adapter registration or unauthorized non-agent write",
    )
    _assert_gate(
        evaluate_pd_f10_003_adapter_registration_authority("human", "register", canonical_write_authorized="yes", authority=AUTH),  # type: ignore[arg-type]
        GateState.MISSING,
        "PD-F10-003",
        "canonical_write_authorized must be exact bool when provided",
    )
    _assert_gate(
        evaluate_pd_f10_003_adapter_registration_authority("human", "register", canonical_write_authorized=False, authority=AUTH),
        GateState.MISSING,
        "PD-F10-003",
        "Unauthorized write rejected",
    )
    for dig_key in ("evidence_adapter_digest", "current_adapter_digest"):
        _assert_gate(
            evaluate_pd_f10_003_adapter_registration_authority("human", "register", authority=AUTH, **{dig_key: "  "}),
            GateState.MISSING,
            "PD-F10-003",
            f"{dig_key} must be a non-empty digest string",
        )
        _assert_gate(
            evaluate_pd_f10_003_adapter_registration_authority("human", "register", authority=AUTH, **{dig_key: "sha256:0000"}),
            GateState.MISSING,
            "PD-F10-003",
            f"{dig_key} must not be zero or bare '0' placeholder digest",
        )
    _assert_gate(
        evaluate_pd_f10_003_adapter_registration_authority(
            "human", "register", evidence_adapter_digest="sha256:aaa", current_adapter_digest="sha256:bbb", authority=AUTH
        ),
        GateState.MISSING,
        "PD-F10-003",
        "Adapter digest changed after evidence receipt; dependent evidence staled",
    )
    _assert_gate(
        evaluate_pd_f10_003_adapter_registration_authority(
            "human", "register", evidence_adapter_digest="sha256:aaa", current_adapter_digest="sha256:aaa", authority=AUTH
        ),
        GateState.MISSING,
        "PD-F10-003",
        "ApprovalSet/ApprovalRecord authorization required; caller boolean alone is insufficient",
    )
    res_bad_apr = evaluate_pd_f10_003_adapter_registration_authority(
        "human", "register", approval_set="invalid", authority=AUTH
    )
    assert res_bad_apr.state == GateState.MISSING
    assert res_bad_apr.must_id == "PD-F10-003"
    assert res_bad_apr.detail.startswith("Adapter registration ApprovalSet verification failed: ")

    # PD-F10-004
    limits = {
        "cpu_s": 10,
        "memory_bytes": 1024,
        "tokens": 100,
        "latency_soft_s": 5,
        "max_executions": 2,
        "hard_stop_s": 10,
    }
    _assert_gate(
        evaluate_pd_f10_004_execution_gate_enforcement({"r": 1}, {"l": 1}, {"b": 1}, {"f": 1}),
        GateState.MISSING,
        "PD-F10-004",
        "Caller lacks qualified evaluator authority",
    )
    _assert_gate(
        evaluate_pd_f10_004_execution_gate_enforcement({"r": 1}, {"l": 1}, {"b": 1}, {"f": 1}, worker_execute_attempt=1, authority=AUTH),  # type: ignore[arg-type]
        GateState.MISSING,
        "PD-F10-004",
        "Flags must be exact bool",
    )
    for idx in range(4):
        args = [{"r": 1}, {"l": 1}, {"b": 1}, {"f": 1}]
        args[idx] = {}
        _assert_gate(
            evaluate_pd_f10_004_execution_gate_enforcement(*args, resource_limits=limits, authority=AUTH),
            GateState.MISSING,
            "PD-F10-004",
            "ExecutionGate bypass: missing or invalid authorized request, lease, budget reservation, or fence",
        )
    res_bad_lim = evaluate_pd_f10_004_execution_gate_enforcement(
        {"r": 1}, {"l": 1}, {"b": 1}, {"f": 1}, resource_limits=None, authority=AUTH
    )
    assert res_bad_lim.state == GateState.MISSING
    assert res_bad_lim.detail == "Invalid or unbounded adapter resource_limits: MISSING_RESOURCE_LIMITS"
    _assert_gate(
        evaluate_pd_f10_004_execution_gate_enforcement(
            {"r": 1}, {"l": 1}, {"b": 1}, {"f": 1}, execution_timeout=True, resource_limits=limits, authority=AUTH
        ),
        GateState.MISSING,
        "PD-F10-004",
        "Adapter execution timed out exceeding declared bounded limit",
    )
    _assert_gate(
        evaluate_pd_f10_004_execution_gate_enforcement(
            {"r": 1}, {"l": 1}, {"b": 1}, {"f": 1}, resource_limits=limits, resource_usage="bad", authority=AUTH  # type: ignore[arg-type]
        ),
        GateState.MISSING,
        "PD-F10-004",
        "Invalid resource_usage payload",
    )
    for over in (
        {"cpu_s": 11, "memory_bytes": 1024, "tokens": 100},
        {"cpu_s": 10, "memory_bytes": 1025, "tokens": 100},
        {"cpu_s": 10, "memory_bytes": 1024, "tokens": 101},
    ):
        _assert_gate(
            evaluate_pd_f10_004_execution_gate_enforcement(
                {"r": 1}, {"l": 1}, {"b": 1}, {"f": 1}, resource_limits=limits, resource_usage=over, authority=AUTH
            ),
            GateState.MISSING,
            "PD-F10-004",
            "Adapter execution exceeded declared CPU, memory, or token limit",
        )
    # Exact boundary usage passes
    _assert_gate(
        evaluate_pd_f10_004_execution_gate_enforcement(
            {"r": 1},
            {"l": 1},
            {"b": 1},
            {"f": 1},
            resource_limits=limits,
            resource_usage={"cpu_s": 10, "memory_bytes": 1024, "tokens": 100},
            authority=AUTH,
        ),
        GateState.SATISFIED,
        "PD-F10-004",
        "ExecutionGate passed with valid lease, budget reservation, fence, and bounded resource limits",
    )

    # PD-F10-005
    frozen_ok = {t: {"result": "PASS"} for t in FROZEN_ADAPTER_TESTS}
    add_ok = {t: {"result": "PASS"} for t in ADDITIONAL_PRODUCT_TESTS}
    _assert_gate(
        evaluate_pd_f10_005_qualification_matrix(frozen_ok, add_ok),
        GateState.MISSING,
        "PD-F10-005",
        "Caller lacks qualified evaluator authority",
    )
    _assert_gate(
        evaluate_pd_f10_005_qualification_matrix(None, add_ok, authority=AUTH),
        GateState.MISSING,
        "PD-F10-005",
        "Qualification matrix missing test results payload",
    )
    first_f = sorted(FROZEN_ADAPTER_TESTS)[0]
    bad_f = dict(frozen_ok)
    bad_f[first_f] = {"result": "PASS", "self_attested": True}
    _assert_gate(
        evaluate_pd_f10_005_qualification_matrix(bad_f, add_ok, authority=AUTH),
        GateState.MISSING,
        "PD-F10-005",
        f"Frozen adapter qualification test failed or missing: {first_f}",
    )
    first_a = sorted(ADDITIONAL_PRODUCT_TESTS)[0]
    bad_a = dict(add_ok)
    bad_a[first_a] = {"result": "FAIL"}
    _assert_gate(
        evaluate_pd_f10_005_qualification_matrix(frozen_ok, bad_a, authority=AUTH),
        GateState.MISSING,
        "PD-F10-005",
        f"Additional qualification test failed or missing: {first_a}",
    )
    bad_a_sa = dict(add_ok)
    bad_a_sa[first_a] = {"result": "PASS", "self_attested": True}
    _assert_gate(
        evaluate_pd_f10_005_qualification_matrix(frozen_ok, bad_a_sa, authority=AUTH),
        GateState.MISSING,
        "PD-F10-005",
        f"Additional qualification test failed or missing: {first_a}",
    )
    _assert_gate(
        evaluate_pd_f10_005_qualification_matrix(frozen_ok, add_ok, conformance_report={"verdict": "FAIL"}, authority=AUTH),
        GateState.MISSING,
        "PD-F10-005",
        "Conformance runner report verdict is not QUALIFIED",
    )
    rep_body = {
        "adapter_id": "ad1",
        "adapter_version": "1.0",
        "adapter_digest": "sha256:" + "b" * 64,
        "category": cat,
        "verdict": "QUALIFIED",
        "frozen_results": {},
        "additional_results": {},
        "provenance_bindings": {},
        "failures": [],
    }
    _assert_gate(
        evaluate_pd_f10_005_qualification_matrix(
            frozen_ok, add_ok, conformance_report={**rep_body, "report_digest": "tampered"}, authority=AUTH
        ),
        GateState.MISSING,
        "PD-F10-005",
        "Conformance runner report_digest tampered or mismatched",
    )
    _assert_gate(
        evaluate_pd_f10_005_qualification_matrix(
            frozen_ok,
            add_ok,
            conformance_report={**rep_body, "report_digest": compute_sha256_json(rep_body)},
            authority=AUTH,
        ),
        GateState.SATISFIED,
        "PD-F10-005",
        "All 14 frozen adapter tests and A1-A3 additional product tests passed",
    )

    # PD-F10-006
    _assert_gate(
        evaluate_pd_f10_006_independent_verification(True, "v2", "PASS", "PASS", primary_verifier="v1"),
        GateState.MISSING,
        "PD-F10-006",
        "Caller lacks qualified evaluator authority",
    )
    _assert_gate(
        evaluate_pd_f10_006_independent_verification(1, "v2", "PASS", "PASS", authority=AUTH),  # type: ignore[arg-type]
        GateState.MISSING,
        "PD-F10-006",
        "is_critical_lane must be an exact boolean",
    )
    _assert_gate(
        evaluate_pd_f10_006_independent_verification(False, "v2", "PASS", "PASS", authority=AUTH),
        GateState.MISSING,
        "PD-F10-006",
        "PD-F10-006 requires CRITICAL lane independent verification (is_critical_lane=True); bypass rejected",
    )
    _assert_gate(
        evaluate_pd_f10_006_independent_verification(True, "  ", "PASS", "PASS", authority=AUTH),
        GateState.BLOCKED_ON_HUMAN,
        "PD-F10-006",
        "No qualified independent verifier available for CRITICAL lane",
    )
    _assert_gate(
        evaluate_pd_f10_006_independent_verification(True, " v1 ", "PASS", "PASS", primary_verifier="v1 ", authority=AUTH),
        GateState.MISSING,
        "PD-F10-006",
        "Independent verifier must be distinct from primary verifier",
    )
    _assert_gate(
        evaluate_pd_f10_006_independent_verification(True, "v2", "PASS", "FAIL", primary_verifier="v1", authority=AUTH),
        GateState.MISSING,
        "PD-F10-006",
        "Contradiction between primary verifier (PASS) and independent verifier (FAIL)",
    )
    _assert_gate(
        evaluate_pd_f10_006_independent_verification(True, "v2", None, None, primary_verifier="v1", authority=AUTH),
        GateState.MISSING,
        "PD-F10-006",
        "Contradiction between primary verifier (None) and independent verifier (None)",
    )
    _assert_gate(
        evaluate_pd_f10_006_independent_verification(True, "v2", "PASS", "PASS", primary_verifier="v1", authority=AUTH),
        GateState.SATISFIED,
        "PD-F10-006",
        "Independent verification verified or non-critical lane satisfied",
    )

    # Aggregate evaluate_b4_a_gate: non-mapping (incl. string containing dispatch key -> kills M0421) and populated
    empty = evaluate_b4_a_gate("bad", authority=AUTH)  # type: ignore[arg-type]
    assert evaluate_b4_a_gate("adapter", authority=AUTH)["PD-F10-002"].state == GateState.MISSING  # type: ignore[arg-type]
    assert set(empty.keys()) == {f"PD-F10-00{i}" for i in range(1, 7)}
    for mid, gout in empty.items():
        assert gout.must_id == mid
    assert empty["PD-F10-001"].detail == "Payload missing required key: tool_call or adapter_record"
    assert empty["PD-F10-002"].detail == "Payload missing required key: adapter"
    assert empty["PD-F10-003"].detail == "Payload missing required key: actor or operation"
    assert empty["PD-F10-004"].detail == "Payload missing required execution gate keys"
    assert empty["PD-F10-005"].detail == "Payload missing required qualification matrix keys"
    assert empty["PD-F10-006"].detail == "Payload missing required key: is_critical_lane"

    # Single-key presence checks for evaluate_b4_a_gate (kills all `or -> and` + str_empty key checks)
    b4a_only = [
        ({"tool_call": {"c": 1}}, "PD-F10-001", "Executable-spec tooling invoked without declared F10 adapter record"),
        ({"adapter_record": {"category": cat}}, "PD-F10-001", "Executable-spec tooling invoked without declared F10 adapter record"),
        ({"tool_call": {"c": 1}, "adapter_record": {"category": cat}}, "PD-F10-001", "Undeclared adapter category:"),
        ({"adapter": good_adapter, "conformance_report": {"verdict": "FAIL"}}, "PD-F10-002", "Bound conformance_report is missing or UNQUALIFIED"),
        ({"actor": "human"}, "PD-F10-003", "Arguments actor and operation must be non-empty strings"),
        ({"operation": "register"}, "PD-F10-003", "Arguments actor and operation must be non-empty strings"),
        ({"actor": "human", "operation": "register", "canonical_write_authorized": False}, "PD-F10-003", "Unauthorized write rejected"),
        ({"actor": "human", "operation": "register", "evidence_adapter_digest": "sha256:0"}, "PD-F10-003", "evidence_adapter_digest must not be zero"),
        ({"actor": "human", "operation": "register", "current_adapter_digest": "sha256:0"}, "PD-F10-003", "current_adapter_digest must not be zero"),
        ({"authorized_request": {"r": 1}}, "PD-F10-004", "ExecutionGate bypass:"),
        ({"execution_lease": {"l": 1}}, "PD-F10-004", "ExecutionGate bypass:"),
        ({"authorized_request": {"r": 1}, "execution_lease": {"l": 1}, "budget_reservation": {"b": 1}, "fence": {"f": 1}, "resource_limits": limits, "execution_timeout": True}, "PD-F10-004", "Adapter execution timed out"),
        ({"authorized_request": {"r": 1}, "execution_lease": {"l": 1}, "budget_reservation": {"b": 1}, "fence": {"f": 1}, "resource_limits": limits, "worker_execute_attempt": 1}, "PD-F10-004", "Flags must be exact bool"),
        ({"authorized_request": {"r": 1}, "execution_lease": {"l": 1}, "budget_reservation": {"b": 1}, "fence": {"f": 1}, "resource_limits": limits, "policy_override_authorized": 1}, "PD-F10-004", "Flags must be exact bool"),
        ({"authorized_request": {"r": 1}, "execution_lease": {"l": 1}, "budget_reservation": {"b": 1}, "fence": {"f": 1}, "resource_limits": limits, "resource_usage": "bad"}, "PD-F10-004", "Invalid resource_usage payload"),
        ({"frozen_required_tests": {}}, "PD-F10-005", "Qualification matrix missing test results payload"),
        ({"additional_product_tests": {}}, "PD-F10-005", "Qualification matrix missing test results payload"),
        ({"frozen_required_tests": frozen_ok, "additional_product_tests": add_ok, "conformance_report": {"verdict": "FAIL"}}, "PD-F10-005", "Conformance runner report verdict is not QUALIFIED"),
        ({"is_critical_lane": True, "qualified_independent_verifier": "v2", "primary_verifier": "v1", "primary_result": "PASS", "independent_result": "FAIL"}, "PD-F10-006", "Contradiction between primary verifier"),
        ({"is_critical_lane": True, "qualified_independent_verifier": "v1", "primary_verifier": "v1", "primary_result": "PASS", "independent_result": "PASS"}, "PD-F10-006", "Independent verifier must be distinct"),
    ]
    for partial, mid, prefix in b4a_only:
        pr = evaluate_b4_a_gate(partial, authority=AUTH)
        assert pr[mid].state == GateState.MISSING
        assert pr[mid].detail.startswith(prefix), (partial, pr[mid].detail)
    # PD-F10-004: resource_usage default=0 check (kills M0294, M0298) + exact PD-F10-005 frozen_required_tests/additional_product_tests pass
    assert evaluate_pd_f10_004_execution_gate_enforcement(
        {"r": 1}, {"l": 1}, {"b": 1}, {"f": 1},
        resource_limits={"cpu_s": 0.5, "memory_bytes": 1, "tokens": 1, "latency_soft_s": 1, "max_executions": 1, "hard_stop_s": 1},
        resource_usage={"cpu_s": 0.5},
        authority=AUTH,
    ).state == GateState.SATISFIED
    # PD-F10-003: empty string hex_part after sha256: prefix and non-zero canonical check (kills M0233, M0237)
    assert evaluate_pd_f10_003_adapter_registration_authority(
        "human", "register", approval_set=None, authority=AUTH
    ).detail == "ApprovalSet/ApprovalRecord authorization required; caller boolean alone is insufficient"
    # PD-F10-003: sha256: prefix strip boundary (kills M0209) + evidence_adapter_digest=None / empty / sha256:0000
    assert evaluate_pd_f10_003_adapter_registration_authority(
        "human", "register", evidence_adapter_digest="sha256:0", authority=AUTH
    ).detail == "evidence_adapter_digest must not be zero or bare '0' placeholder digest"
    assert evaluate_pd_f10_003_adapter_registration_authority(
        "human", "register", current_adapter_digest="sha256:0", authority=AUTH
    ).detail == "current_adapter_digest must not be zero or bare '0' placeholder digest"
    # PD-F10-004: resource_usage defaults to 0 when keys omitted + exact comma-separated detail (kills M0271)
    lim_bad = evaluate_pd_f10_004_execution_gate_enforcement(
        {"r": 1}, {"l": 1}, {"b": 1}, {"f": 1},
        resource_limits={"cpu_s": 0, "memory_bytes": 0, "tokens": 0, "latency_soft_s": 1, "max_executions": 1, "hard_stop_s": 1},
        resource_usage={},
        authority=AUTH,
    )
    assert lim_bad.state == GateState.MISSING
    assert lim_bad.detail == (
        "Invalid or unbounded adapter resource_limits: "
        "NON_POSITIVE_OR_UNBOUNDED_LIMIT:cpu_s, NON_POSITIVE_OR_UNBOUNDED_LIMIT:memory_bytes, NON_POSITIVE_OR_UNBOUNDED_LIMIT:tokens"
    )
    # PD-F10-004 via evaluate_b4_a_gate: omitted policy_override_authorized must default to False (kills M0480)
    b4a_over_lim = evaluate_b4_a_gate(
        {
            "authorized_request": {"r": 1},
            "execution_lease": {"l": 1},
            "budget_reservation": {"b": 1},
            "fence": {"f": 1},
            "resource_limits": {"cpu_s": 10**9, "memory_bytes": 1024, "tokens": 100, "latency_soft_s": 5, "max_executions": 2, "hard_stop_s": 10},
        },
        authority=AUTH,
    )
    assert b4a_over_lim["PD-F10-004"].state == GateState.MISSING
    assert b4a_over_lim["PD-F10-004"].detail == "Invalid or unbounded adapter resource_limits: LIMIT_EXCEEDS_DEFAULT_WITHOUT_OVERRIDE:cpu_s"
    # PD-F10-004: boundary where omitted usage key compared against limit=1
    assert evaluate_pd_f10_004_execution_gate_enforcement(
        {"r": 1}, {"l": 1}, {"b": 1}, {"f": 1},
        resource_limits={"cpu_s": 0.5, "memory_bytes": 1, "tokens": 1, "latency_soft_s": 1, "max_executions": 1, "hard_stop_s": 1},
        resource_usage={},
        authority=AUTH,
    ).state == GateState.SATISFIED

    pop = evaluate_b4_a_gate(
        {
            "tool_call": {"c": 1},
            "adapter_record": {"category": cat},
            "category": cat,
            "adapter": good_adapter,
            "actor": "human",
            "operation": "register",
            "authorized_request": {"r": 1},
            "execution_lease": {"l": 1},
            "budget_reservation": {"b": 1},
            "fence": {"f": 1},
            "resource_limits": limits,
            "frozen_required_tests": frozen_ok,
            "additional_product_tests": add_ok,
            "is_critical_lane": True,
            "qualified_independent_verifier": "v2",
            "primary_verifier": "v1",
            "primary_result": "PASS",
            "independent_result": "PASS",
        },
        authority=AUTH,
    )
    assert pop["PD-F10-001"].state == GateState.SATISFIED
    assert pop["PD-F10-002"].state == GateState.SATISFIED
    assert pop["PD-F10-003"].state == GateState.MISSING  # no ApprovalSet
    assert pop["PD-F10-004"].state == GateState.SATISFIED
    assert pop["PD-F10-005"].state == GateState.SATISFIED
    assert pop["PD-F10-006"].state == GateState.SATISFIED
