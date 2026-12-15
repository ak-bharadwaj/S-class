"""Targeted unit tests closing C11 branch gaps in Block 2/3 product producers."""
from __future__ import annotations

import pathlib

from sclass.config.canonical import STANDARD_LIFECYCLE_PHASES
from sclass.product.gate import GateState
from sclass.product.producers import (
    AdapterContractInvocationInput,
    AdapterQualificationDisclosureInput,
    AdapterRegistrationAuthorityInput,
    AuditExportBundleInput,
    ClaimLedgerInputs,
    ComponentBoundaryProfile,
    ContractVerificationBundle,
    DefectRoutingObservation,
    DomainWorkTypeProfile,
    ErratumProposalBundle,
    ExecutionGateEnforcementInput,
    IndependentEvidenceProducerCheck,
    InputSetBindingCheck,
    LifecycleWorkflowSpec,
    PhaseAnchorVerificationInput,
    PhaseProgressionState,
    QualificationMatrixRunInput,
    ReplayInvalidationInput,
    SpecAnchorResolutionInput,
    UsableAdapterBindingInput,
    produce_pd_ch1_007,
    produce_pd_ch10_009,
    produce_pd_ch10_012,
    produce_pd_ch2_001,
    produce_pd_ch2_003,
    produce_pd_ch2_006,
    produce_pd_ch2_064,
    produce_pd_ch3_001,
    produce_pd_ch3_011,
    produce_pd_ch3_015,
    produce_pd_ch3_016,
    produce_pd_ch4_009,
    produce_pd_ch4_016,
    produce_pd_f1_005,
    produce_pd_f10_002,
    produce_pd_f10_003,
    produce_pd_f10_004,
    produce_pd_f10_005,
    produce_pd_f7_001,
    produce_pd_f7_002,
    produce_pd_f7_005,
)
from tests.block5.test_c0_provenance import _make_canonical_state
from tests.helpers.qualification_helpers import test_only_registry_authority


def test_b2_producers_schema_and_validation_fail_closed_branches(tmp_path: pathlib.Path) -> None:
    """Cover invalid schema and defensive fallback branches across b2_* producer modules."""
    auth = test_only_registry_authority()
    state, _ = _make_canonical_state("ws-b2-c11")

    # b2_cache_f1_f4: exercise PD-F1-005 structural diff (missing key, lowered min, preserved min) via public producer
    assert produce_pd_f1_005(
        ContractVerificationBundle(
            {"artifact_class": "data", "contract": {"a": 1}, "positive": [1], "negative": [0], "proposed": {"a": 1}},
            True,
            confirmed_artifact={"a": 1, "b": 2},
        ),
        authority=auth,
    ).state == GateState.BLOCKED_ON_HUMAN
    assert produce_pd_f1_005(
        ContractVerificationBundle(
            {"artifact_class": "data", "contract": {"min": 3}, "positive": [1], "negative": [0], "proposed": {"min": 3}},
            True,
            confirmed_artifact={"min": 5},
        ),
        authority=auth,
    ).state == GateState.BLOCKED_ON_HUMAN
    assert produce_pd_f1_005(
        ContractVerificationBundle(
            {"artifact_class": "data", "contract": {"min": 8}, "positive": [1], "negative": [0], "proposed": {"min": 8}},
            True,
            confirmed_artifact={"min": 5},
        ),
        authority=auth,
    ).state == GateState.SATISFIED
    assert produce_pd_f1_005(
        ContractVerificationBundle(
            {"artifact_class": "data", "contract": {"min": 8}, "positive": [1], "negative": [0], "proposed": "non-mapping"},
            True,
            confirmed_artifact={"min": 5},
        ),
        authority=auth,
    ).state == GateState.BLOCKED_ON_HUMAN

    # b2_ch3_ch4: clean ArtifactBindingCheckInput check below without walrus placeholder

    # b2_ch1_ch10: invalid compatibility_record, invalid manifest_record, invalid erratum_record schemas
    assert produce_pd_ch1_007(
        DomainWorkTypeProfile("Backend", "FEATURE", ("g",), ("g",), compatibility_record={"bad": True}),
        authority=auth,
    ).state == GateState.MISSING
    assert produce_pd_ch1_007(
        DomainWorkTypeProfile(
            "Backend",
            "FEATURE",
            ("g",),
            ("g",),
            compatibility_record={
                "component_type": "KERNEL",
                "component_id": "k1",
                "component_version": "6.0.2",
                "schema_revision": "1.0",
                "protocol_version": "1.0",
                "min_kernel_version": "6.0.0",
                "max_kernel_version": "6.0.2",
                "adapter_version": None,
                "content_digest": "sha256:" + "a" * 64,
                "migration_ref": None,
                "rollback_ref": None,
                "qualification_status": "UNVERIFIED",
                "authority_class": "PROCESS_ARTIFACT",
            },
        ),
        authority=auth,
    ).state == GateState.SATISFIED
    assert produce_pd_ch10_009(
        AuditExportBundleInput(state, ({"sequence": 1},), complete=True, manifest_record={"bad": True}),
        authority=auth,
    ).state == GateState.MISSING
    assert produce_pd_ch10_009(
        AuditExportBundleInput(
            state,
            ({"sequence": 1},),
            complete=True,
            manifest_record={
                "export_id": "exp-1",
                "source_binding_digest": "sha256:" + "a" * 64,
                "source_event_start": 0,
                "source_event_end": 1,
                "included_record_refs": ["rec-1"],
                "redacted_fields": [],
                "complete": True,
                "truncation_reason": None,
                "content_digest": "sha256:" + "b" * 64,
                "authority_class": "PROCESS_ARTIFACT",
            },
        ),
        authority=auth,
    ).state == GateState.SATISFIED
    assert produce_pd_ch10_012(
        ErratumProposalBundle({"bad": True}, ("f.py",), True, ("i",), ("r",)),
        authority=auth,
    ).state == GateState.MISSING

    # b2_ch2: invalid + valid task_gate_result schema, missing workspace_id, invalid dep phases, invalid affected phases
    assert produce_pd_ch2_001(
        LifecycleWorkflowSpec("FEATURE", STANDARD_LIFECYCLE_PHASES, task_gate_record={"bad": True}),
        authority=auth,
    ).state == GateState.MISSING
    assert produce_pd_ch2_001(
        LifecycleWorkflowSpec(
            "FEATURE",
            STANDARD_LIFECYCLE_PHASES,
            task_gate_record={
                "task_ref": "T1",
                "phase": "P1",
                "evaluation_instant": "2026-12-01T00:00:00Z",
                "gate_output": {"state": "SATISFIED"},
                "obligation_closure_refs": ["obl-1"],
                "p9_input_ref": "p9-1",
                "p10_input_ref": "p10-1",
            },
        ),
        authority=auth,
    ).state == GateState.SATISFIED

    import sclass_semantics_v6_0_1 as S
    bad_ws_state = S.replace(state, workspace_id="")
    assert produce_pd_ch2_003(
        PhaseProgressionState("P1", {"P0": "VALID"}, state=bad_ws_state),
        authority=auth,
    ).state == GateState.MISSING
    assert produce_pd_ch2_006(
        DefectRoutingObservation("P5", ("INVALID_PHASE",), "P2"),
        authority=auth,
    ).state == GateState.MISSING
    assert produce_pd_ch2_064(
        ReplayInvalidationInput("PD-CH2-064", ("DEP-1",), ("INVALID",), "P2"),
        authority=auth,
    ).state == GateState.MISSING

    # b2_ch3_ch4: invalid + valid spec-anchor schema, digest mismatch, missing/real repo file, declared length, valid/invalid test_input_set & verification_evidence_set
    assert produce_pd_ch3_001(
        PhaseAnchorVerificationInput(1, 1, ({"bad": True},), (), validate_schema=True),
        authority=auth,
    ).state == GateState.MISSING
    valid_anchor_rec = {
        "objective_revision": 1,
        "artifact_digests": [{"artifact_ref": "a1", "digest": "sha256:" + "a" * 64}],
        "contract_refs": ["c1"],
        "policy_version": "6.0.2",
        "content_digest": "sha256:" + "a" * 64,
    }
    assert produce_pd_ch3_001(
        PhaseAnchorVerificationInput(1, 1, (valid_anchor_rec,), ("sha256:" + "a" * 64,), validate_schema=True),
        authority=auth,
    ).state == GateState.SATISFIED
    assert produce_pd_ch3_001(
        PhaseAnchorVerificationInput(1, 1, ({"content_digest": 123},), (), validate_schema=False),
        authority=auth,
    ).state == GateState.MISSING

    from sclass.product.producers import ArtifactBindingCheckInput
    assert produce_pd_ch3_015(
        ArtifactBindingCheckInput("rev-1", b"abc", "sha256:" + "f" * 64, "SPEC", "owner"),
        authority=auth,
    ).state == GateState.MISSING

    assert produce_pd_ch3_016(
        SpecAnchorResolutionInput("missing.md", "H1", (1, 1), "sha256:" + "a" * 64, b"", repo_root=tmp_path),
        authority=auth,
    ).state == GateState.MISSING

    spec_file = tmp_path / "real_spec.md"
    spec_file.write_bytes(b"line1\nline2\n")
    from sclass.config.canonical import sha256_prefixed
    out_disk = produce_pd_ch3_016(
        SpecAnchorResolutionInput("real_spec.md", "H1", (1, 2), sha256_prefixed(b"line1\nline2\n"), b"", repo_root=tmp_path, declared_file_length_lines=2),
        authority=auth,
    )
    assert out_disk.state == GateState.SATISFIED

    assert produce_pd_ch4_009(
        InputSetBindingCheck({"bad": True}, "PRE_RED", validate_full_schema=True),
        authority=auth,
    ).state == GateState.MISSING
    assert produce_pd_ch4_009(
        InputSetBindingCheck(
            {
                "entries": [{"kind": "test", "path": "tests/a.py", "content_digest": "sha256:" + "a" * 64}],
                "runner_config_digest": "sha256:" + "1" * 64,
                "plugin_lock_digest": "sha256:" + "2" * 64,
                "discovery_digest": "sha256:" + "3" * 64,
                "environment_digest": "sha256:" + "4" * 64,
                "qualified_adapter_id": "pytest",
                "adapter_version": "8.0",
                "manifest_digest": "sha256:" + "5" * 64,
                "collected_test_ids": ["tests/a.py::test_x"],
            },
            "PRE_RED",
            validate_full_schema=True,
        ),
        authority=auth,
    ).must_id == "PD-CH4-009"
    assert produce_pd_ch4_016(
        IndependentEvidenceProducerCheck("p1", "p2", ("p1", "p2"), verification_evidence_set={"bad": True}),
        authority=auth,
    ).state == GateState.MISSING
    assert produce_pd_ch4_016(
        IndependentEvidenceProducerCheck(
            "p1",
            "p2",
            ("p1", "p2"),
            verification_evidence_set={
                "task_ref": "T1",
                "target_snapshot_ref": "snap-1",
                "verification_step_refs": ["s1"],
                "evidence_refs": ["e1"],
                "adapter_refs": ["p2"],
                "enforcement_mode": "LAUNCHED_WORKER",
                "enforcement_evidence_ref": "enf-1",
                "independence_results": ["OK"],
                "freshness_results": ["OK"],
                "obligation_results": ["OK"],
                "gate_output_ref": "g1",
                "content_digest": "sha256:" + "a" * 64,
            },
        ),
        authority=auth,
    ).state == GateState.SATISFIED

    # b2_f4_f8: invalid full_claim_record schema returns MISSING (L314 None handled cleanly)
    out_claim_bad = produce_pd_f7_001(
        ClaimLedgerInputs(
            {"claim_id": "C1", "type": "reference", "subject": "s"},
            None,
            None,
            None,
            None,
            full_claim_record={"bad": True},
        ),
        authority=auth,
    )
    assert out_claim_bad.state == GateState.MISSING

    assert produce_pd_f7_002(
        ClaimLedgerInputs(
            {"claim_id": "C1", "type": "reference", "subject": "s"},
            None,
            None,
            None,
            None,
            full_claim_record={"bad": True},
        ),
        authority=auth,
    ).state == GateState.MISSING
    assert produce_pd_f7_005(
        ClaimLedgerInputs(
            {"claim_id": "C1", "type": "reference", "subject": "s"},
            None,
            None,
            None,
            None,
            full_claim_record={"bad": True},
        ),
        authority=auth,
    ).state == GateState.MISSING

    # b3_qualification optional input branches
    assert produce_pd_ch3_011(
        AdapterQualificationDisclosureInput("ad-1", False, qualified_store_dir=tmp_path),
        authority=auth,
    ).state == GateState.SATISFIED
    assert produce_pd_ch3_011(
        AdapterQualificationDisclosureInput("ad-1", False),
        authority=auth,
    ).state == GateState.SATISFIED
    assert produce_pd_f10_002(
        UsableAdapterBindingInput({"adapter_id": "ad-1"}, conformance_report={"verdict": "UNQUALIFIED"}),
        authority=auth,
    ).state == GateState.MISSING
    assert produce_pd_f10_003(
        AdapterRegistrationAuthorityInput(
            "human-1",
            "register",
            {"approvals": []},
            {"valid": False},
            canonical_write_authorized=False,
            evidence_adapter_payload={"a": 1},
            current_adapter_payload={"a": 2},
        ),
        authority=auth,
    ).state == GateState.MISSING
    assert produce_pd_f10_004(
        ExecutionGateEnforcementInput(
            authorized_request=False,
            execution_lease=False,
            budget_reservation=False,
            fence=False,
            resource_limits={"hard_stop_s": 5.0},
            worker_execute_attempt=True,
            elapsed_seconds=1.0,
            resource_usage={"cpu_s": 0.1},
        ),
        authority=auth,
    ).state == GateState.MISSING
    assert produce_pd_f10_005(
        QualificationMatrixRunInput({}, {}, conformance_report={"verdict": "UNQUALIFIED"}),
        authority=auth,
    ).state == GateState.MISSING
