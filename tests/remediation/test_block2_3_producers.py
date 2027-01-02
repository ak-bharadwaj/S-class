"""R4 Completeness Tests: Real domain/kernel producers for all 92 non-engine Block 2 & Block 3 MUSTs.

For every MUST in B2_B3_MUST_IDS:
  1. Happy domain input (linked to Master Appendix F fixture or explicit SYNTHETIC source facts) -> SATISFIED.
  2. Gaming domain input -> non-SATISFIED with explicit non-empty condition reason.
  3. Unverified authority (authority=None) -> MISSING.
"""
from __future__ import annotations

import csv
import pathlib
from dataclasses import dataclass
from typing import Any, Dict, Tuple

import pytest
import sclass_semantics_v6_0_1 as S

from sclass.config.canonical import (
    STANDARD_LIFECYCLE_PHASES,
    canonical_json_bytes,
    sha256_hex_bytes,
    sha256_prefixed,
)
from sclass.product.claim_ledger import (
    InMemoryCanonicalDependencyResolver,
    InMemoryKernelEvidenceResolver,
    InMemoryObligationClosureResolver,
    InMemoryRepositoryIntelligenceIndex,
)
from sclass.product.gate import GateOutput, GateState
from sclass.product.predicate_evaluator import InMemoryFrozenResolver
from sclass.product.producers import (
    B2_B3_MUST_IDS,
    B2_B3_PRODUCER_BINDINGS,
    AdapterContractInvocationInput,
    AdapterQualificationDisclosureInput,
    AdapterRegistrationAuthorityInput,
    ApplicabilityMatrixInput,
    ArtifactBindingCheckInput,
    ArtifactClassificationInput,
    ArtifactDigestVerificationInput,
    AuditExportBundleInput,
    CacheAdditiveCheckInput,
    CacheDependencyIndexInput,
    CacheLookupBundle,
    CanonicalResumeInputs,
    CapabilityLedgerEntry,
    CapabilityLedgerInput,
    CeremonyComputationInputs,
    CheckRecordVerificationInput,
    ClaimLedgerInputs,
    ClassificationDomainInput,
    ComponentBoundaryProfile,
    ConceptClassificationEntry,
    ConfirmationEventVerificationInput,
    ConfirmationSurfaceInput,
    ContextTruncationInputs,
    ContractVerificationBundle,
    CrossLinkAuditSpec,
    DefectRoutingObservation,
    DependencyInvalidationCheck,
    DeterminismInputs,
    DifferentialBudgetCheckInput,
    DifferentialDetectionInput,
    DomainWorkTypeProfile,
    ErratumProposalBundle,
    EvidenceFreshnessInput,
    ExecutionGateEnforcementInput,
    ExternalRunVerificationInput,
    FactClassificationRecord,
    FactLedgerInput,
    FinitePredicateSpecInput,
    IndependentEvidenceProducerCheck,
    IndependentVerifierLaneInput,
    InputSetBindingCheck,
    LifecycleWorkflowSpec,
    MandatoryFloorWaiverInput,
    MeasurablePredicateSpec,
    NamespaceIsolationCheck,
    NormativeRequirementsBundle,
    ObligationClosureCheckInput,
    OpenIssueBundle,
    PackageSubordinationRecord,
    PhaseAnchorVerificationInput,
    PhaseDefinitionRecord,
    PhaseProgressionState,
    PhaseSkipRecord,
    PredicateBindingInput,
    ProjectClassFitInput,
    ProseVsKernelClosureInput,
    ProseVsStructuredInput,
    QualificationMatrixRunInput,
    ReentryEventInput,
    ReferenceAssignmentCheckInput,
    ReferenceResolutionCheckInput,
    RepairRetryContext,
    ReplayInvalidationInput,
    SpecAnchorResolutionInput,
    SpecReplayImpactInput,
    StackPackTopologyInput,
    StepPackCompilationInputs,
    TraceabilityInputs,
    UsableAdapterBindingInput,
)
from sclass.product.traceability import InMemorySourceRefResolver
from sclass.product.trust_model import CheckRecord, InMemoryCheckRecordSource, freeze_to_c1_compatible
from sclass.qualification.f10_validation import DEFAULT_RESOURCE_LIMITS
from tests.helpers.f10_approval_payload import build_approval_context_payload
from tests.helpers.qualification_helpers import test_only_registry_authority

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
_H_A = "sha256:" + "a" * 64
_H_B = "sha256:" + "b" * 64
_H_C = "sha256:" + "c" * 64
_H_D = "sha256:" + "d" * 64


@dataclass(frozen=True)
class ProducerCase:
    must_id: str
    fixture_source: str  # Master fixture ID or "SYNTHETIC:<source_facts>"
    happy_input: Any
    gaming_input: Any
    gaming_reason_substr: str = ""


def _make_state(*, satisfied: bool = True, include_snapshot: bool = True) -> S.EngineeringState:
    ob_status = S.ObligationStatus.SATISFIED if satisfied else S.ObligationStatus.PENDING
    d_a = S.Digest(_H_A)
    snap = (
        S.TargetSnapshot(
            snapshot_id="SNAP-1",
            workspace_id="ws-r4",
            repository_identity_digest=d_a,
            workspace_state_digest=d_a,
            dependency_lock_digest=None,
            generated_state_digest=None,
            untracked_manifest_digest=d_a,
            environment_digest=d_a,
            toolchain_digest=d_a,
            external_state_reference_digests=(),
            dependency_digests=S.FrozenMap(()),
            target_policy_version="1.0",
            created_at=S.UtcInstant(1700000000000000000),
        )
        if include_snapshot
        else None
    )
    ob = S.Obligation(
        obligation_id="OBL-1",
        objective_id="OBJ-1",
        revision=1,
        description="Verify core gate",
        kind=S.ObligationKind.FUNCTIONAL,
        risk_tier=S.RiskTier.MODERATE,
        status=ob_status,
        depends_on=frozenset(),
        acceptance_contract_id="AC-1",
        satisfied_by="EV-1" if satisfied else None,
    )
    base = S.genesis_engineering_state("ws-r4")
    ev = S.FrozenMap.from_items((("EV-1", {"kind": "TEST_EXECUTION", "content_digest": _H_B}),)) if satisfied else S.FrozenMap.from_items()
    obs_graph = S.replace(
        base.obligations,
        _obligations=S.FrozenMap.from_items((("OBL-1", ob),)),
    )
    return S.replace(
        base,
        event_sequence=4,
        event_head_hash=S.Digest(_H_C),
        target_snapshot=snap,
        obligations=obs_graph,
        evidence=ev,
    )


def _valid_cache_bundle(*, override_phase: str = "P5", override_anchor: str = _H_B) -> CacheLookupBundle:
    return CacheLookupBundle(
        canonical_state_binding={"policy_version": "v1", "target": "t1"},
        phase="P5",
        task_ref="TASK-CH5",
        spec_anchor_digest=_H_B,
        input_digests=(_H_C,),
        pinned_guidance=_H_D,
        policy_version="v1",
        evaluator_version="eval-1.0",
        evaluation_instant="2026-11-22T00:00:00Z",
        cached_entry={
            "canonical_state_binding": {"policy_version": "v1", "target": "t1"},
            "phase": override_phase,
            "task_ref": "TASK-CH5",
            "spec_anchor_digest": override_anchor,
            "input_digests": [_H_C],
            "pinned_guidance": _H_D,
            "policy_version": "v1",
            "evaluator_version": "eval-1.0",
            "evaluation_instant": "2026-11-22T00:00:00Z",
        },
    )


def _build_cases() -> Dict[str, ProducerCase]:
    state_ok = _make_state(satisfied=True, include_snapshot=True)
    state_bad = _make_state(satisfied=False, include_snapshot=False)

    # Shared artifacts for F1..F8
    pred_spec_happy = {
        "input_tokens": ["IDENT(x)", "GREATER_OR_EQUAL", "INTEGER(1)", "AND", "IDENT(x)", "LESS_THAN", "INTEGER(5)"],
        "schema": {"x": {"type": "Int", "domain": [0, 1, 2, 3, 4, 5]}},
        "predicate": "x GREATER_OR_EQUAL 1 AND x LESS_THAN 5",
    }
    pred_spec_gaming = {"input_tokens": [], "schema": {}, "predicate": "forall y unbounded"}

    f3_source = InMemoryCheckRecordSource(
        records={
            (_H_A, _H_B): (
                CheckRecord(
                    check_id="CHK-F3-1",
                    producer="evaluator",
                    status="PASS",
                    object_digest=_H_A,
                    target_digest=_H_B,
                ),
            )
        }
    )
    f3_source_fail = InMemoryCheckRecordSource(
        records={
            (_H_A, _H_B): (
                CheckRecord(
                    check_id="CHK-F3-1",
                    producer="evaluator",
                    status="FAIL",
                    object_digest=_H_A,
                    target_digest=_H_B,
                ),
            )
        }
    )
    f3_form = {"requirement_id": "REQ-1", "clause": "must verify digest"}
    f3_digest = sha256_hex_bytes(S.canonical_c1(freeze_to_c1_compatible(f3_form)))

    f6_spec_ok = {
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
    f6_resolver_ok = InMemorySourceRefResolver({"REQ-1": "spec:REQ-1", "OBL-1": "obl:OBL-1"})
    f6_resolver_bad = InMemorySourceRefResolver({})

    f7_ev = InMemoryKernelEvidenceResolver({"EV-REF-1"})
    f7_repo = InMemoryRepositoryIntelligenceIndex({"fn_x"})
    f7_dep = InMemoryCanonicalDependencyResolver({"fn_x": "dep-1"})
    f7_obl = InMemoryObligationClosureResolver({"OBL-1"})
    f7_ev_bad = InMemoryKernelEvidenceResolver(set())
    f2_indep = S.IndependenceProfile(*(S.IndependenceLevel.NONE,) * 5)
    f2_resolver = InMemoryFrozenResolver(
        {
            "REQ-1": S.Requirement(
                requirement_id="REQ-1",
                description="Functional requirement",
                authority=S.Authority.USER,
                source_type=S.SourceType.USER_INPUT,
                source_provenance=_H_A,
                discovery_method=S.DiscoveryMethod.USER_STATED,
                confidence_bp=10000,
                objective_revision="rev-1",
                parent_requirement=None,
                derived_obligations=(),
            ),
            "CON-1": S.Constraint(
                constraint_id="CON-1",
                description="Safety constraint",
                constraint_type=S.ConstraintType.SECURITY,
                authority=S.Authority.POLICY,
                enforcement_phase=S.EnforcementPhase.EXECUTION,
                severity=S.Severity.BLOCKING,
                scope=(),
                version=1,
            ),
            "AC-1": S.AcceptanceContract(
                contract_id="AC-1",
                obligation_id="obl-1",
                revision=1,
                required_evidence=(
                    S.RequiredEvidence(
                        requirement_key="req-key-1",
                        evidence_kind=S.EvidenceKind.BEHAVIORAL,
                        verifier_id="verifier-1",
                        min_independence=f2_indep,
                        freshness=(),
                        mandatory=True,
                        min_receipts=1,
                    ),
                ),
                composition=S.EvidenceComposition(S.CompositionMode.ALL_OF, 0),
                waiver_rules=S.WaiverRules((), 1000, False),
                authored_by=S.Authority.USER,
            ),
            "VS-1": S.VerificationStep(
                step_id="VS-1",
                evidence_kind=S.EvidenceKind.BEHAVIORAL,
                verifier_id="verifier-1",
                verifier_version="1.0",
                config_digest=S.Digest(_H_C),
                timeout_ms=5000,
                budget=S.ResourceBudget(10, 10, 10, 1000, 10, 10, 10, 10, 10, 5000, 10),
            ),
        }
    )

    spec_bytes = b"Line 1\nSection 4.1\nLine 3\n"
    spec_digest = sha256_prefixed(spec_bytes)
    art_bytes = b"requirements v1"
    art_digest = sha256_prefixed(art_bytes)
    pol_doc = {"coverage_floor": 0.95}
    pol_digest = sha256_prefixed(canonical_json_bytes(pol_doc))

    f10_approval = build_approval_context_payload(
        requester_principal_id="ci-bot",
        approver_principal_id="lead-architect",
        approver_role="security-reviewer",
        adapter_digest=_H_A,
    )
    f10_tests_ok = {
        k: {"result": "PASS"}
        for k in (
            "capability_discovery",
            "crash",
            "duplicate_output",
            "identity_version_mismatch",
            "malformed_request",
            "malformed_response",
            "partial_output",
            "recovery",
            "replacement",
            "resource_exhaustion",
            "security_boundary_failure",
            "timeout",
            "unavailable_dependency",
            "unexpected_protocol_message",
        )
    }
    f10_add_ok = {
        "A1_reference_fixture_conformance": {"result": "PASS"},
        "A2_differential_result_detection": {"result": "PASS"},
        "A3_stale_evidence_invalidation_after_adapter_change": {"result": "PASS"},
    }

    cases: list[ProducerCase] = [
        # CH1 (6)
        ProducerCase(
            "PD-CH1-001", "CH1-T8 / CH1-T1",
            ComponentBoundaryProfile("control_plane", ("sclass.config", "sclass.product"), ("gate_evaluation", "evidence_admissibility")),
            ComponentBoundaryProfile("control_plane", ("vscode.ide_host",), ("gate_evaluation",)),
        ),
        ProducerCase(
            "PD-CH1-002", "SYNTHETIC:CH1-T2(master)",
            PackageSubordinationRecord("sclass.product", ("EngineeringState",), (), ()),
            PackageSubordinationRecord("sclass.product", (), ("validate_gate",), ("conflict_x",)),
        ),
        ProducerCase(
            "PD-CH1-004", "SYNTHETIC:CH1-T4(master)",
            ConceptClassificationEntry("WorkType", ("PROCESS_ARTIFACT",), ("EngineeringState", "EventEnvelope")),
            ConceptClassificationEntry("EngineeringState", ("PROCESS_ARTIFACT",), ("EngineeringState",)),
        ),
        ProducerCase(
            "PD-CH1-005", "SYNTHETIC:CH1-T5(master)",
            ArtifactClassificationInput("ART-1", {"authority_class": "PROCESS_ARTIFACT"}),
            ArtifactClassificationInput("ART-1", {"authority_class": "NOT_A_CLASS"}),
            "authority_class",
        ),
        ProducerCase(
            "PD-CH1-006", "SYNTHETIC:CH1-T6(master)",
            NamespaceIsolationCheck("sclass.product", "sclass.product", (), ()),
            NamespaceIsolationCheck("sclass.product", "sclass.mcp", ("cross_grant",), ()),
        ),
        ProducerCase(
            "PD-CH1-007", "SYNTHETIC:CH1-T7(master)",
            DomainWorkTypeProfile("Backend", "FEATURE", ("gate", "trace"), ("gate",)),
            DomainWorkTypeProfile("Backend", "FEATURE", (), ("gate",)),
        ),
        # CH10 (6)
        ProducerCase(
            "PD-CH10-007", "SYNTHETIC:CH10-T7(master)",
            CrossLinkAuditSpec(("Section 2.1", "Appendix D"), ("Section 2.1", "Appendix D")),
            CrossLinkAuditSpec(("Section 99.9",), ("Section 2.1",)),
        ),
        ProducerCase(
            "PD-CH10-009", "CH10-T11 / CH10-T10",
            AuditExportBundleInput(
                state_ok,
                ({"sequence": 1, "event_type": "OBJECTIVE_CREATED"}, {"sequence": 2, "event_type": "OBLIGATION_EVALUATED"}),
                complete=True,
            ),
            AuditExportBundleInput(state_ok, (), complete=False),
            "audit export",
        ),
        ProducerCase(
            "PD-CH10-010", "CH10-T13 / CH10-T12",
            CapabilityLedgerInput((CapabilityLedgerEntry("C1", "H1", "DEP1", "TEST1"),)),
            CapabilityLedgerInput((CapabilityLedgerEntry("", "H1", "", ""),)),
        ),
        ProducerCase(
            "PD-CH10-011", "CH10-T15 / CH10-T14",
            FactLedgerInput((FactClassificationRecord("F1", "keep", "REF1"),)),
            FactLedgerInput((FactClassificationRecord("F1", "keep", ""),)),
        ),
        ProducerCase(
            "PD-CH10-012", "CH10-T17 / CH10-T16",
            ErratumProposalBundle(
                {
                    "candidate_id": "EC-1",
                    "frozen_objects_considered": ["sclass_semantics_v6_0_1.py"],
                    "invariant_statement": "Determinism",
                    "exact_insufficiency": "object_fields gap",
                    "adversarial_test_ref": "test_td22",
                    "replay_impact": "None",
                    "migration_impact": "None",
                    "compatibility_break": False,
                    "decision_status": "PROPOSED",
                    "authority_class": "PROCESS_ARTIFACT",
                },
                frozen_paths_modified=("10-CONFORMANCE/sclass_semantics_v6_0_1.py",),
                formal_erratum_recorded=True,
                insufficiency_refs=("INSUF-1",),
                replay_analysis_refs=("REPLAY-1",),
            ),
            ErratumProposalBundle(
                {
                    "candidate_id": "EC-1",
                    "frozen_objects_considered": ["sclass_semantics_v6_0_1.py"],
                    "invariant_statement": "Determinism",
                    "exact_insufficiency": "gap",
                    "adversarial_test_ref": "test_1",
                    "replay_impact": "None",
                    "migration_impact": "None",
                    "compatibility_break": False,
                    "decision_status": "PROPOSED",
                    "authority_class": "PROCESS_ARTIFACT",
                },
                frozen_paths_modified=("10-CONFORMANCE/sclass_semantics_v6_0_1.py",),
                formal_erratum_recorded=False,
                insufficiency_refs=(),
                replay_analysis_refs=(),
            ),
        ),
        ProducerCase(
            "PD-CH10-013", "CH10-T19 / CH10-T18",
            OpenIssueBundle(
                {
                    "issue_id": "OI-009",
                    "impact": "Blocks release",
                    "statement": "Need key",
                    "owner": "AK",
                    "decision_or_evidence_needed": "Approval",
                    "blocking_phase": "P10",
                    "status": "OPEN",
                    "authority_class": "PROCESS_ARTIFACT",
                },
                oi_008_owner_review_refs=("REV-1",),
            ),
            OpenIssueBundle(
                {
                    "issue_id": "",
                    "impact": "",
                    "statement": "",
                    "owner": "",
                    "decision_or_evidence_needed": "",
                    "blocking_phase": "",
                    "status": "",
                    "authority_class": "PROCESS_ARTIFACT",
                },
                oi_008_owner_review_refs=(),
            ),
        ),
        # CH2 (14)
        ProducerCase(
            "PD-CH2-001", "SYNTHETIC:CH2-T1(master)",
            LifecycleWorkflowSpec("FEATURE", STANDARD_LIFECYCLE_PHASES),
            LifecycleWorkflowSpec("UNREGISTERED_WORK_TYPE", ("P0", "P5")),
        ),
        ProducerCase(
            "PD-CH2-002", "SYNTHETIC:CH2-T2(master)",
            PhaseDefinitionRecord(
                "P6",
                {
                    d: f"Defined {d}"
                    for d in (
                        "Purpose", "Entry Criteria", "Inputs", "Exit Criteria", "Outputs",
                        "Authority", "Verification Gate", "Human Gate", "Backward Edges",
                        "Failure Routes", "Applicability",
                    )
                },
            ),
            PhaseDefinitionRecord("P6", {"Purpose": "Only one"}),
        ),
        ProducerCase(
            "PD-CH2-003", "SYNTHETIC:CH2-T3(master)",
            PhaseProgressionState("P3", {"P0": "VALID", "P1": "VALID", "P2": "VALID"}, state=state_ok),
            PhaseProgressionState("P3", {"P0": "VALID", "P1": "FAILED", "P2": "PENDING"}, state=state_ok),
        ),
        ProducerCase(
            "PD-CH2-005", "SYNTHETIC:CH2-T5(master)",
            PhaseSkipRecord(("P2",), {"P2": {"evaluator_checkable": True, "skip_reason": "SPIKE_RESEARCH_NO_FORMAL_SPEC"}}),
            PhaseSkipRecord(("P2",), {}),
        ),
        ProducerCase(
            "PD-CH2-006", "SYNTHETIC:CH2-T6(master)",
            DefectRoutingObservation("P6", ("P2", "P4"), "P2"),
            DefectRoutingObservation("P6", ("P2", "P4"), "P5"),
        ),
        ProducerCase(
            "PD-CH2-007", "SYNTHETIC:CH2-T7(master)",
            RepairRetryContext(S.RetryBudget("B-1", "N-1", 3, 1, 0, None, 1), (), "P8"),
            RepairRetryContext(S.RetryBudget("B-1", "N-1", 3, 3, 2, S.Digest(_H_A), 1), ("ALT-RETRY",), "P8"),
        ),
        ProducerCase(
            "PD-CH2-008", "SYNTHETIC:CH2-T8(master)",
            ReentryEventInput("REGRESSION", "P1"),
            ReentryEventInput("new_work", "P11"),
        ),
        ProducerCase(
            "PD-CH2-009", "SYNTHETIC:CH2-T9(master)",
            ObligationClosureCheckInput(state_ok, "AGENT", ("OBLIGATION_EVALUATED",)),
            ObligationClosureCheckInput(state_bad, "AGENT", ()),
        ),
        ProducerCase(
            "PD-CH2-010", "SYNTHETIC:CH2-T10(master)",
            ExternalRunVerificationInput(state_ok, 0, ("OBL-1",), _H_A),
            ExternalRunVerificationInput(state_ok, 0, (), _H_B),
        ),
        ProducerCase(
            "PD-CH2-011", "SYNTHETIC:CH2-T11(master)",
            StackPackTopologyInput(STANDARD_LIFECYCLE_PHASES, STANDARD_LIFECYCLE_PHASES),
            StackPackTopologyInput(("P0", "P5", "P11"), STANDARD_LIFECYCLE_PHASES),
        ),
        ProducerCase(
            "PD-CH2-012", "SYNTHETIC:CH2-T12(master)",
            MandatoryFloorWaiverInput(("OBL-FLOOR-1",), ("OBL-FLOOR-1",)),
            MandatoryFloorWaiverInput(("OBL-FLOOR-1",), ()),
        ),
        ProducerCase(
            "PD-CH2-055", "CH2-T56 / CH2-T55",
            DependencyInvalidationCheck(_H_B, {"dependency_digest": _H_B}, ()),
            DependencyInvalidationCheck(_H_B, {"dependency_digest": _H_A}, ("stale_entry_1",)),
        ),
        ProducerCase(
            "PD-CH2-058", "CH2-T62 / CH2-T61",
            ApplicabilityMatrixInput("PD-CH2-058", "FEATURE", {p: "APPLICABLE" for p in STANDARD_LIFECYCLE_PHASES}, "EVAL-01"),
            ApplicabilityMatrixInput("PD-CH2-058", "FEATURE", {"P0": "APPLICABLE"}, "EVAL-01"),
        ),
        ProducerCase(
            "PD-CH2-064", "CH2-T74 / CH2-T73",
            ReplayInvalidationInput("PD-CH2-064", ("DEP-1",), ("P2", "P5"), "P2"),
            ReplayInvalidationInput("PD-CH2-064", ("DEP-1",), ("P2", "P5"), "P6"),
        ),
        # CH3 (6)
        ProducerCase(
            "PD-CH3-001", "SYNTHETIC:CH3-T1(master)",
            PhaseAnchorVerificationInput(1, 1, ({"content_digest": _H_A},), (_H_A,)),
            PhaseAnchorVerificationInput(1, 2, ({"content_digest": _H_B},), (_H_A,)),
        ),
        ProducerCase(
            "PD-CH3-002", "SYNTHETIC:CH3-T2(master)",
            NormativeRequirementsBundle(
                ({"id": "req_1", "text": "Verify", "acceptance_links": ["t1"]},),
                ("Out of scope: UI",),
            ),
            NormativeRequirementsBundle((), ()),
        ),
        ProducerCase(
            "PD-CH3-015", "CH3-T16 / CH3-T15",
            ArtifactBindingCheckInput("rev-01", art_bytes, art_digest, "REQUIREMENTS_SPEC", "auth-team"),
            ArtifactBindingCheckInput("rev-01", art_bytes, art_digest, "EngineeringState", "auth-team"),
        ),
        ProducerCase(
            "PD-CH3-016", "CH3-T18 / CH3-T17",
            SpecAnchorResolutionInput("00-SPEC/core.md", "Section 4.1", (1, 2), spec_digest, spec_bytes),
            SpecAnchorResolutionInput("00-SPEC/core.md", "Section 4.1", (1, 2), _H_D, spec_bytes, is_fuzzy_match=True),
        ),
        ProducerCase(
            "PD-CH3-017", "CH3-T20 / CH3-T19",
            MeasurablePredicateSpec("coverage_floor", 0.95, "percentage", pol_doc, "rev-1", pol_digest),
            MeasurablePredicateSpec("vague_quality", None, "", pol_doc, "rev-1", pol_digest),
        ),
        ProducerCase(
            "PD-CH3-020", "CH3-T26 / CH3-T25",
            SpecReplayImpactInput(
                _H_B,
                ({"spec_anchor_digest": _H_B, "evidence_digest": _H_C, "invalidated": True},),
                "P2",
            ),
            SpecReplayImpactInput(
                _H_B,
                ({"spec_anchor_digest": _H_B, "evidence_digest": _H_C, "invalidated": False},),
                "P9",
            ),
        ),
        # CH4 (5)
        ProducerCase(
            "PD-CH4-005", "CH4-T28 / CH4-T27",
            EvidenceFreshnessInput({"rev": 1}, {"rev": 1}, _H_A, _H_A),
            EvidenceFreshnessInput({"rev": 2}, {"rev": 1}, _H_A, _H_B),
        ),
        ProducerCase(
            "PD-CH4-006", "CH4-T29 / CH4-T6",
            ProseVsKernelClosureInput(state_ok, ("OBLIGATION_EVALUATED",), True),
            ProseVsKernelClosureInput(state_bad, (), True),
        ),
        ProducerCase(
            "PD-CH4-009", "CH4-T9 / CH4-T10",
            InputSetBindingCheck(
                {
                    "conftest": "c", "discovery_inputs": "d", "environment_identity": "e",
                    "fixtures": "f", "markers": "m", "plugins": "p",
                    "runner_configuration": "r", "test_data": "td", "tests": "t",
                },
                "PRE_RED",
            ),
            InputSetBindingCheck({"tests": "t"}, "POST_RED"),
        ),
        ProducerCase(
            "PD-CH4-012", "CH4-T16 / CH4-T15",
            ReferenceResolutionCheckInput(state_ok, "src/core.py", "eval_gate", ("src/core.py::eval_gate",)),
            ReferenceResolutionCheckInput(state_bad, "src/missing.py", "missing", (), is_fuzzy_match=True),
        ),
        ProducerCase(
            "PD-CH4-016", "CH4-T24 / CH4-T23",
            IndependentEvidenceProducerCheck("producer-A", "producer-B", ("producer-A", "producer-B")),
            IndependentEvidenceProducerCheck("producer-A", "producer-A", ()),
        ),
        # CH5 (5)
        ProducerCase("PD-CH5-003", "CH5-T3", _valid_cache_bundle(), _valid_cache_bundle(override_phase="P9")),
        ProducerCase("PD-CH5-006", "CH5-T6", _valid_cache_bundle(), CacheLookupBundle({}, "P5", "", "", (), "", "", "", "", registered_check_name="UNKNOWN_CHECK")),
        ProducerCase("PD-CH5-007", "CH5-T7", _valid_cache_bundle(), _valid_cache_bundle(override_anchor=_H_A)),
        ProducerCase(
            "PD-CH5-008", "CH5-T8",
            CacheAdditiveCheckInput({"target": "t1"}, (), True, {"ev": 1}),
            CacheAdditiveCheckInput({"target": "t1"}, ("BLK-1",), False, {"ev": 1}),
        ),
        ProducerCase(
            "PD-CH5-009", "CH5-T9",
            CacheDependencyIndexInput((_H_A, _H_B), (_H_A, _H_B), "complete", "EVAL-CH5-009", {"ok": True}),
            CacheDependencyIndexInput((_H_A, _H_B), (_H_A,), "incomplete", "EVAL-CH5-009", {"ok": False}),
        ),
        # F1 (4)
        ProducerCase(
            "PD-F1-001", "F1-T1/F1-FT1",
            ContractVerificationBundle({"artifact_class": "data", "contract": {"schema": "v1"}, "positive": {"input": 1}, "negative": {"input": -1, "observed": "rejected"}, "agent_result": "PASS"}, "PASS"),
            ContractVerificationBundle({"artifact_class": "data"}, "FAIL"),
        ),
        ProducerCase(
            "PD-F1-002", "F1-T2/F1-FT2",
            ContractVerificationBundle({"artifact_class": "data", "contract": {"schema": "v1"}, "positive": {"input": 1}, "negative": {"input": -1, "observed": "rejected"}, "agent_result": "PASS"}, "PASS"),
            ContractVerificationBundle({"artifact_class": "data"}, "FAIL"),
        ),
        ProducerCase(
            "PD-F1-003", "F1-T3/F1-FT3",
            ContractVerificationBundle({"artifact_class": "data", "contract": {"schema": "v1"}, "positive": {"input": 1}, "negative": {"input": -1, "observed": "rejected"}, "agent_result": "PASS"}, "PASS"),
            ContractVerificationBundle({"artifact_class": "data"}, "FAIL"),
        ),
        ProducerCase(
            "PD-F1-005", "F1-T5/F1-FT5",
            ContractVerificationBundle({"artifact_class": "data", "contract": {"schema": "v1"}, "confirmed": {"min": 1}, "proposed": {"min": 2}}, "PASS", confirmed_artifact={"min": 1}),
            ContractVerificationBundle({"artifact_class": "data"}, "PASS", confirmed_artifact=None),
        ),
        # F2 (7)
        ProducerCase("PD-F2-001", "F2-T1/F2-FT1", FinitePredicateSpecInput(pred_spec_happy, "p3_invariant"), FinitePredicateSpecInput(pred_spec_gaming, "p3_invariant")),
        ProducerCase("PD-F2-002", "F2-T2/F2-FT2", FinitePredicateSpecInput(pred_spec_happy, "p3_invariant"), FinitePredicateSpecInput(pred_spec_gaming, "p3_invariant")),
        ProducerCase("PD-F2-003", "SYNTHETIC:F2-T3(master)", ReferenceAssignmentCheckInput("SAT", {"x": 2}, {"x": (0, 1, 2, 3)}), ReferenceAssignmentCheckInput("SAT", None, {"x": (0, 1)})),
        ProducerCase("PD-F2-004", "SYNTHETIC:F2-T4(master)", ClassificationDomainInput("TAUTOLOGY", (0, 1, 2), (0, 1, 2)), ClassificationDomainInput("TAUTOLOGY", (0, 1, 2), (0,))),
        ProducerCase("PD-F2-005", "F2-T5/F2-FT5", FinitePredicateSpecInput(pred_spec_happy, "p3_invariant"), FinitePredicateSpecInput(pred_spec_gaming, "p3_invariant")),
        ProducerCase("PD-F2-006", "SYNTHETIC:F2-T6(master)", DifferentialBudgetCheckInput(("SAT", "UNSAT"), ("SAT", "UNSAT"), {"profile_derived_depth": "D1", "policy_floor": "D1"}), DifferentialBudgetCheckInput(("SAT",), ("UNSAT",), {})),
        ProducerCase("PD-F2-007", "F2-T7/F2-FT7", PredicateBindingInput({"requirement_ref": "REQ-1", "constraint_ref": "CON-1", "acceptance_contract_ref": "AC-1", "verification_step_ref": "VS-1"}, f2_resolver), PredicateBindingInput({}, f2_resolver)),
        # F3 (6)
        ProducerCase("PD-F3-001", "F3-T1/F3-FT1", CheckRecordVerificationInput({"claim_id": "CL-1", "status": "PASS"}, f3_source, _H_A, _H_B), CheckRecordVerificationInput({"claim_id": "CL-1", "status": "PASS"}, f3_source_fail, _H_A, _H_B)),
        ProducerCase("PD-F3-002", "F3-T2/F3-FT2", CheckRecordVerificationInput({"claim_id": "CL-1", "status": "PASS"}, f3_source, _H_A, _H_B), CheckRecordVerificationInput({"claim_id": "CL-1", "status": "PASS"}, f3_source, _H_C, _H_B)),
        ProducerCase("PD-F3-003", "F3-T3/F3-FT3", ProseVsStructuredInput({"rule": "max_retries", "limit": 3}, {"rule": "max_retries", "limit": 3}, "prose"), ProseVsStructuredInput({"rule": "a"}, {"rule": "b"}, "prose")),
        ProducerCase("PD-F3-004", "F3-T4/F3-FT4", ConfirmationEventVerificationInput(f3_form, {"event_type": "REQUIREMENT_CONFIRMED", "authority": "USER", "source_provenance": f3_digest}), ConfirmationEventVerificationInput(f3_form, {"event_type": "REQUIREMENT_CONFIRMED", "authority": "AGENT", "source_provenance": _H_D})),
        ProducerCase("PD-F3-005", "F3-T5/F3-FT5", ArtifactDigestVerificationInput(f3_form, f3_digest), ArtifactDigestVerificationInput(f3_form, _H_D)),
        ProducerCase("PD-F3-006", "F3-T6/F3-FT6", ConfirmationSurfaceInput("host_native", False, False, True), ConfirmationSurfaceInput("agent_chat", True, True, False)),
        # F4 (6)
        ProducerCase("PD-F4-001", "F4-T1/F4-FT1", CeremonyComputationInputs("FEATURE", "STANDARD", "STANDARD", "D1", lane_selection_mode="deterministic"), CeremonyComputationInputs("FEATURE", "LOW", "MICRO", "D2", lane_selection_mode="deterministic")),
        ProducerCase("PD-F4-002", "F4-T3/F4-FT3", CeremonyComputationInputs("FEATURE", "STANDARD", "STANDARD", "D1", floor_enforcement_checked=True), CeremonyComputationInputs("FEATURE", "LOW", "MICRO", "D2", floor_enforcement_checked=False)),
        ProducerCase("PD-F4-003", "F4-T4/F4-FT4", CeremonyComputationInputs("FEATURE", "STANDARD", "STANDARD", "D1", f1_artifact_class="data", f1_required_representation="DDL", ddl_present=True), CeremonyComputationInputs("FEATURE", "LOW", "MICRO", "D2", f1_artifact_class="data", f1_required_representation="DDL", ddl_present=False)),
        ProducerCase("PD-F4-004", "F4-T7/F4-FT7", CeremonyComputationInputs("FEATURE", "STANDARD", "STANDARD", "D1", budget_exhausted=False), CeremonyComputationInputs("FEATURE", "LOW", "MICRO", "D2", budget_exhausted=True)),
        ProducerCase("PD-F4-005", "F4-T6/F4-FT6", CeremonyComputationInputs("FEATURE", "STANDARD", "STANDARD", "D1", replayed_profile_revision=1), CeremonyComputationInputs("FEATURE", "LOW", "MICRO", "D2")),
        ProducerCase("PD-F4-006", "F4-T5/F4-FT5", CeremonyComputationInputs("FEATURE", "STANDARD", "STANDARD", "D2"), CeremonyComputationInputs("FEATURE", "UNKNOWN", "STANDARD", "BOGUS")),
        # F5 (5)
        ProducerCase("PD-F5-001", "F5-T1/F5-FT1", DeterminismInputs("P5", {"target": "t1"}, {"skill": "s1"}, "v1", "1.0", "2026-11-22T00:00:00Z"), DeterminismInputs("", {}, {}, "", "", "")),
        ProducerCase("PD-F5-002", "F5-T2/F5-FT2", DeterminismInputs("P5", {"target": "t1"}, {"skill": "s1"}, "v1", "1.0", "2026-11-22T00:00:00Z", checks=({"check_id": "C-01", "must_id": "PD-F5-002", "status": "SATISFIED"},)), DeterminismInputs("", {}, {}, "", "", "")),
        ProducerCase("PD-F5-003", "F5-T3/F5-FT3", DeterminismInputs("P5", {"target": "t1"}, {"skill": "s1"}, "v1", "1.0", "2026-11-22T00:00:00Z", timeout_ms=5000, elapsed_ms=100, budget_exhausted=False), DeterminismInputs("", {}, {}, "", "", "")),
        ProducerCase("PD-F5-004", "F5-T4/F5-FT4", DeterminismInputs("P5", {"target": "t1"}, {"skill": "s1"}, "v1", "1.0", "2026-11-22T00:00:00Z", relevant_input_digests=(_H_A,)), DeterminismInputs("", {}, {}, "", "", "")),
        ProducerCase("PD-F5-005", "F5-T5a/F5-FT5a", DeterminismInputs("P5", {"target": "t1"}, {"skill": "s1"}, "v1", "1.0", "2026-11-22T00:00:00Z", kernel_execution_gate="ALLOW"), DeterminismInputs("", {}, {}, "", "", "")),
        # F6 (6)
        ProducerCase("PD-F6-001", "F6-T1/F6-FT1", TraceabilityInputs(f6_spec_ok, f6_resolver_ok, lambda _r: True, "realized"), TraceabilityInputs({}, f6_resolver_bad, lambda _r: False, "realized")),
        ProducerCase("PD-F6-002", "F6-T2/F6-FT2", TraceabilityInputs(f6_spec_ok, f6_resolver_ok, lambda _r: True, "realized"), TraceabilityInputs({}, f6_resolver_bad, lambda _r: False, "realized")),
        ProducerCase("PD-F6-003", "F6-T3/F6-FT3", TraceabilityInputs(f6_spec_ok, f6_resolver_ok, lambda _r: True, "realized"), TraceabilityInputs(f6_spec_ok, f6_resolver_bad, lambda _r: True, "realized")),
        ProducerCase("PD-F6-004", "F6-T4/F6-FT4", TraceabilityInputs(f6_spec_ok, f6_resolver_ok, lambda _r: True, "realized"), TraceabilityInputs(f6_spec_ok, f6_resolver_ok, lambda _r: False, "realized")),
        ProducerCase("PD-F6-005", "F6-T5/F6-FT5", TraceabilityInputs(f6_spec_ok, f6_resolver_ok, lambda _r: True, "realized"), TraceabilityInputs({}, f6_resolver_ok, lambda _r: True, "realized")),
        ProducerCase("PD-F6-006", "F6-T6/F6-FT6", TraceabilityInputs(f6_spec_ok, f6_resolver_ok, lambda _r: True, "realized"), TraceabilityInputs(f6_spec_ok, f6_resolver_bad, lambda _r: False, "bogus_mode")),
        # F7 (3)
        ProducerCase("PD-F7-001", "F7-T1/F7-FT1", ClaimLedgerInputs({"claim_id": "CL-F7-1", "type": "behavioral", "subject": "fn_x", "evidence_refs": ["EV-REF-1"], "created_by_delta": False}, f7_ev, f7_repo, f7_dep, f7_obl), ClaimLedgerInputs({"claim_id": "CL-F7-1", "type": "behavioral", "subject": "fn_x", "evidence_refs": [], "created_by_delta": False}, f7_ev_bad, f7_repo, f7_dep, f7_obl)),
        ProducerCase("PD-F7-002", "F7-T2/F7-FT2", ClaimLedgerInputs({"claim_id": "CL-F7-1", "type": "behavioral", "subject": "fn_x", "evidence_refs": ["EV-REF-1"], "created_by_delta": False}, f7_ev, f7_repo, f7_dep, f7_obl), ClaimLedgerInputs({"claim_id": "CL-F7-1", "type": "behavioral", "subject": "fn_x", "evidence_refs": ["EV-BAD"], "created_by_delta": False}, f7_ev_bad, f7_repo, f7_dep, f7_obl)),
        ProducerCase("PD-F7-005", "F7-T5/F7-FT5", ClaimLedgerInputs({"claim_id": "CL-F7-1", "type": "behavioral", "subject": "fn_x", "evidence_refs": ["EV-REF-1"], "created_by_delta": False}, f7_ev, f7_repo, f7_dep, f7_obl), ClaimLedgerInputs({}, f7_ev_bad, f7_repo, f7_dep, f7_obl)),
        # F8 (4)
        ProducerCase("PD-F8-001", "F8-T1/F8-FT1", StepPackCompilationInputs("P5", "TASK-10", "SB-10", ("SK-1", "SK-2"), 4096), StepPackCompilationInputs("", "", "", (), 0)),
        ProducerCase("PD-F8-002", "F8-T2/F8-FT2", ContextTruncationInputs(("it1", "it2"), {"it1": 100, "it2": 200}, ("it1", "it2"), 250), ContextTruncationInputs((), {}, (), -1)),
        ProducerCase("PD-F8-003", "F8-T3/F8-FT3", CanonicalResumeInputs("SB-10", ("REQ-1", "OBL-1", "VS-1"), False), CanonicalResumeInputs("", (), False)),
        ProducerCase("PD-F8-004", "F8-T4/F8-FT4", StepPackCompilationInputs("P5", "TASK-10", "SB-10", ("SK-1", "SK-2"), 4096, expected_digest="sha256:c84ba5754ab33feed73a6027958ec9705cde6e6c189160e00cd909a402fd61a7"), StepPackCompilationInputs("P5", "TASK-10", "SB-10", ("SK-1", "SK-2"), 4096, expected_digest="WRONG-DIGEST")),
        # Block 3 (9)
        ProducerCase(
            "PD-CH2-062", "CH2-T70 / CH2-T69",
            ProjectClassFitInput("PD-CH2-062", "python_backend", {"fit": "ok"}, {"qual": "ok"}),
            ProjectClassFitInput("PD-CH2-062", "python_backend", {}, {}),
        ),
        ProducerCase(
            "PD-CH3-011", "SYNTHETIC:CH3-T11(master)",
            AdapterQualificationDisclosureInput("adapter_v1", True, qualified_adapters_override={"adapter_v1": {"status": "QUALIFIED"}}),
            AdapterQualificationDisclosureInput("adapter_v1", True, qualified_adapters_override={}),
        ),
        ProducerCase(
            "PD-F10-001", "SYNTHETIC:F10-T1(master)",
            AdapterContractInvocationInput({"tool_identity": "validator-x", "version": "1.2.3"}, "schema validators", {"category": "schema validators", "declared_contract": True}),
            AdapterContractInvocationInput({"tool_identity": "validator-x"}, "schema validators", {"category": "schema validators", "declared_contract": False}),
        ),
        ProducerCase(
            "PD-F10-002", "F10-002(qualified_adapter_binding)",
            UsableAdapterBindingInput({"adapter_id": "A-1", "tool_identity": "validator-x@1.2.3", "qualification_record_ref": "QR-99", "evidence_binding_fields": ["raw_result_digest", "obligation_id", "target_snapshot", "environment_identity", "verification_step"]}),
            UsableAdapterBindingInput({"adapter_id": "A-1"}),
        ),
        ProducerCase(
            "PD-F10-003", "SYNTHETIC:F10-T3(master)",
            AdapterRegistrationAuthorityInput("lead-architect", "REGISTER_ADAPTER", f10_approval["approval_set"], f10_approval["approval_context"]),
            AdapterRegistrationAuthorityInput("agent-worker", "REGISTER_ADAPTER", {}, {}),
        ),
        ProducerCase(
            "PD-F10-004", "SYNTHETIC:F10-T4(master)",
            ExecutionGateEnforcementInput({"id": "REQ-1"}, {"lease_id": "L-1"}, {"cost": 10}, {"fence_id": "F-1"}, DEFAULT_RESOURCE_LIMITS, worker_execute_attempt=True, elapsed_seconds=1.0),
            ExecutionGateEnforcementInput(None, None, None, None, DEFAULT_RESOURCE_LIMITS, worker_execute_attempt=True, elapsed_seconds=999.0),
        ),
        ProducerCase(
            "PD-F10-005", "SYNTHETIC:F10-T5(master)",
            QualificationMatrixRunInput(f10_tests_ok, f10_add_ok),
            QualificationMatrixRunInput({}, {}),
        ),
        ProducerCase(
            "PD-F10-006", "SYNTHETIC:F10-T6(master)",
            IndependentVerifierLaneInput("CRITICAL", "verifier-a", "PASS", "verifier-b@4.2", "PASS"),
            IndependentVerifierLaneInput("CRITICAL", "verifier-a", "PASS", "", "FAIL"),
        ),
        ProducerCase(
            "PD-F10-007", "SYNTHETIC:F10-T7(master)",
            DifferentialDetectionInput({"count": 10}, {"count": 10}, {"raw_digest": _H_A}, {"raw_digest": _H_A}),
            DifferentialDetectionInput({"count": 10}, {"count": 99}, {"raw_digest": _H_A}, {"raw_digest": _H_B}),
        ),
    ]
    return {c.must_id: c for c in cases}


CASES_BY_MUST = _build_cases()


def _reason_text(out: GateOutput) -> str:
    return " ".join(
        p for p in (out.detail, " ".join(out.failures), str(out.explain or "")) if p
    ).strip()


def test_all_92_non_engine_block2_3_musts_have_producer_bindings() -> None:
    with (REPO_ROOT / "product" / "MUST-ALLOCATION-V3.csv").open(encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    expected = sorted(
        r["must_id"]
        for r in rows
        if (r["block"] == "Block 2" and not r["needs_engine"].startswith("Y"))
        or r["block"] == "Block 3"
    )
    assert len(expected) == 92
    assert sorted(B2_B3_MUST_IDS) == expected
    assert sorted(CASES_BY_MUST.keys()) == expected


@pytest.mark.parametrize("must_id", B2_B3_MUST_IDS)
def test_b2_b3_producer(must_id: str) -> None:
    binding = B2_B3_PRODUCER_BINDINGS[must_id]
    case = CASES_BY_MUST[must_id]
    auth = test_only_registry_authority()

    happy_out = binding.producer_callable(case.happy_input, authority=auth)
    assert happy_out.state == GateState.SATISFIED, (
        f"{must_id} happy failed ({case.fixture_source}): {happy_out}"
    )

    gaming_out = binding.producer_callable(case.gaming_input, authority=auth)
    assert gaming_out.state != GateState.SATISFIED, (
        f"{must_id} gaming unexpectedly SATISFIED: {gaming_out}"
    )
    reason = _reason_text(gaming_out)
    assert reason, f"{must_id} gaming returned empty reason"
    if case.gaming_reason_substr:
        assert case.gaming_reason_substr in reason, f"{must_id}: {case.gaming_reason_substr!r} not in {reason!r}"

    no_auth_out = binding.producer_callable(case.happy_input, authority=None)
    assert no_auth_out.state == GateState.MISSING, (
        f"{must_id} without authority must be MISSING, got {no_auth_out}"
    )
