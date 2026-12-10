"""Real canonical/domain producers for Block 2 CH3 and CH4 MUSTs (11 MUSTs)."""
from __future__ import annotations

import pathlib
from dataclasses import dataclass
from typing import Any, Mapping, Optional, Sequence, Tuple

import sclass_semantics_v6_0_1 as S

from sclass.config.canonical import canonical_json_bytes, sha256_prefixed
from sclass.product.artifacts import get_registry
from sclass.product.gate import GateOutput, GateState
from sclass.product.registry import evaluate

__all__ = [
    "ArtifactBindingCheckInput",
    "EvidenceFreshnessInput",
    "IndependentEvidenceProducerCheck",
    "MeasurablePredicateSpec",
    "NormativeRequirementsBundle",
    "PhaseAnchorVerificationInput",
    "ProseVsKernelClosureInput",
    "ReferenceResolutionCheckInput",
    "SpecAnchorResolutionInput",
    "SpecReplayImpactInput",
    "InputSetBindingCheck",
    "produce_pd_ch3_001",
    "produce_pd_ch3_002",
    "produce_pd_ch3_015",
    "produce_pd_ch3_016",
    "produce_pd_ch3_017",
    "produce_pd_ch3_020",
    "produce_pd_ch4_005",
    "produce_pd_ch4_006",
    "produce_pd_ch4_009",
    "produce_pd_ch4_012",
    "produce_pd_ch4_016",
]


@dataclass(frozen=True)
class PhaseAnchorVerificationInput:
    state_objective_revision: Any
    expected_objective_revision: Any
    spec_anchor_records: Tuple[Mapping[str, Any], ...]
    expected_anchor_digests: Tuple[str, ...]
    validate_schema: bool = False


@dataclass(frozen=True)
class NormativeRequirementsBundle:
    requirements: Tuple[Mapping[str, Any], ...]
    non_goals: Tuple[str, ...]


@dataclass(frozen=True)
class ArtifactBindingCheckInput:
    objective_revision: str
    artifact_bytes: bytes
    claimed_digest: str
    artifact_type: str
    owning_authority: str
    canonical_object_types: Tuple[str, ...] = ("EngineeringState", "EventEnvelope", "LeaseRecord")


@dataclass(frozen=True)
class SpecAnchorResolutionInput:
    spec_path: str
    symbol_or_heading: str
    line_range: Tuple[int, int]
    claimed_anchor_digest: str
    spec_bytes: bytes
    repo_root: Optional[pathlib.Path] = None
    is_fuzzy_match: bool = False
    declared_file_length_lines: Optional[int] = None


@dataclass(frozen=True)
class MeasurablePredicateSpec:
    predicate: str
    threshold_value: Optional[float]
    threshold_unit: str
    policy_document: Mapping[str, Any]
    policy_revision: str
    expected_policy_digest: str


@dataclass(frozen=True)
class SpecReplayImpactInput:
    changed_anchor_digest: str
    evidence_records: Tuple[Mapping[str, Any], ...]
    earliest_replay_phase: str


@dataclass(frozen=True)
class EvidenceFreshnessInput:
    requirement_payload: Mapping[str, Any]
    evidence_requirement_payload: Mapping[str, Any]
    state_target_digest: str
    evidence_target_digest: str


@dataclass(frozen=True)
class ProseVsKernelClosureInput:
    state: S.EngineeringState
    committed_event_types: Tuple[str, ...]
    agent_prose_done_claimed: bool


@dataclass(frozen=True)
class InputSetBindingCheck:
    test_input_set: Mapping[str, Any]
    lifecycle_stage: str
    validate_full_schema: bool = False


@dataclass(frozen=True)
class ReferenceResolutionCheckInput:
    state: S.EngineeringState
    path_reference: str
    symbol_reference: str
    candidate_matches: Tuple[str, ...]
    is_fuzzy_match: bool = False


@dataclass(frozen=True)
class IndependentEvidenceProducerCheck:
    primary_producer: str
    independent_producer: str
    qualified_adapters: Tuple[str, ...]
    verification_evidence_set: Optional[Mapping[str, Any]] = None


def produce_pd_ch3_001(
    anchor_in: PhaseAnchorVerificationInput,
    *,
    authority: Optional[Any] = None,
) -> GateOutput:
    """Validate optional spec_anchor schemas and evaluate PD-CH3-001 phase anchor match."""
    extracted_digests = []
    for rec in anchor_in.spec_anchor_records:
        if anchor_in.validate_schema:
            vres = get_registry().validate(dict(rec), "urn:sclass:v6.0.2:spec-anchor")
            if not vres.is_valid:
                return GateOutput(
                    state=GateState.MISSING,
                    failures=("INVALID_SPEC_ANCHOR_SCHEMA",),
                    explain="; ".join(vres.errors),
                )
        d = rec.get("content_digest")
        if isinstance(d, str):
            extracted_digests.append(d)
    evidence = {
        "objective_revision": anchor_in.state_objective_revision,
        "expected_objective_revision": anchor_in.expected_objective_revision,
        "spec_anchor_digests": extracted_digests,
        "expected_anchor_digests": list(anchor_in.expected_anchor_digests),
    }
    return evaluate("PD-CH3-001", evidence, authority=authority)


def produce_pd_ch3_002(
    bundle: NormativeRequirementsBundle,
    *,
    authority: Optional[Any] = None,
) -> GateOutput:
    """Evaluate PD-CH3-002 normative requirements & non-goals completeness."""
    evidence = {
        "requirements": [dict(r) for r in bundle.requirements],
        "non_goals": list(bundle.non_goals),
    }
    return evaluate("PD-CH3-002", evidence, authority=authority)


def produce_pd_ch3_015(
    check: ArtifactBindingCheckInput,
    *,
    authority: Optional[Any] = None,
) -> GateOutput:
    """Verify artifact digest binding and non-shadowing of canonical kernel types for PD-CH3-015."""
    actual_digest = sha256_prefixed(check.artifact_bytes)
    if check.claimed_digest != actual_digest:
        return GateOutput(
            state=GateState.MISSING,
            failures=("ARTIFACT_DIGEST_MISMATCH",),
            explain=f"PD-CH3-015: claimed={check.claimed_digest} actual={actual_digest}",
        )
    shadows = check.artifact_type in set(check.canonical_object_types)
    evidence = {
        "objective_revision": check.objective_revision,
        "source_digest": actual_digest,
        "artifact_type": check.artifact_type,
        "owning_authority": check.owning_authority,
        "shadows_canonical_object": shadows,
    }
    return evaluate("PD-CH3-015", evidence, authority=authority)


def produce_pd_ch3_016(
    anchor: SpecAnchorResolutionInput,
    *,
    authority: Optional[Any] = None,
) -> GateOutput:
    """Resolve line range & anchor digest against spec bytes/disk file for PD-CH3-016."""
    content_bytes = anchor.spec_bytes
    if anchor.repo_root is not None:
        disk_path = anchor.repo_root / anchor.spec_path
        if not disk_path.is_file():
            return GateOutput(
                state=GateState.MISSING,
                failures=("SPEC_PATH_NOT_FOUND",),
                explain=f"PD-CH3-016: missing spec file {anchor.spec_path}",
            )
        content_bytes = disk_path.read_bytes()
    actual_digest = sha256_prefixed(content_bytes)
    file_lines = anchor.declared_file_length_lines
    if file_lines is None:
        file_lines = len(content_bytes.decode("utf-8", errors="replace").splitlines())
    evidence = {
        "spec_path": anchor.spec_path,
        "symbol_or_heading": anchor.symbol_or_heading,
        "line_range": tuple(anchor.line_range),
        "anchor_digest": anchor.claimed_anchor_digest,
        "expected_anchor_digest": actual_digest,
        "is_fuzzy_match": anchor.is_fuzzy_match,
        "file_length_lines": file_lines,
    }
    return evaluate("PD-CH3-016", evidence, authority=authority)


def produce_pd_ch3_017(
    spec: MeasurablePredicateSpec,
    *,
    authority: Optional[Any] = None,
) -> GateOutput:
    """Compute canonical policy digest and evaluate measurable predicate thresholds for PD-CH3-017."""
    computed_digest = sha256_prefixed(canonical_json_bytes(dict(spec.policy_document)))
    undecidable = spec.threshold_value is None or not bool(spec.threshold_unit)
    evidence = {
        "predicate": spec.predicate,
        "threshold_value": spec.threshold_value,
        "threshold_unit": spec.threshold_unit,
        "policy_digest": computed_digest,
        "policy_revision": spec.policy_revision,
        "expected_policy_digest": spec.expected_policy_digest,
        "is_undecidable": undecidable,
    }
    return evaluate("PD-CH3-017", evidence, authority=authority)


def produce_pd_ch3_020(
    impact: SpecReplayImpactInput,
    *,
    authority: Optional[Any] = None,
) -> GateOutput:
    """Derive invalidated evidence set from spec anchor change for PD-CH3-020."""
    affected = [
        str(rec["evidence_digest"])
        for rec in impact.evidence_records
        if rec.get("spec_anchor_digest") == impact.changed_anchor_digest and rec.get("evidence_digest")
    ]
    invalidated = bool(affected) and all(
        bool(rec.get("invalidated"))
        for rec in impact.evidence_records
        if rec.get("spec_anchor_digest") == impact.changed_anchor_digest
    )
    evidence = {
        "spec_anchor_digest": impact.changed_anchor_digest,
        "affected_evidence_digests": affected,
        "earliest_replay_phase": impact.earliest_replay_phase,
        "invalidated_evidence": invalidated,
    }
    return evaluate("PD-CH3-020", evidence, authority=authority)


def produce_pd_ch4_005(
    fresh: EvidenceFreshnessInput,
    *,
    authority: Optional[Any] = None,
) -> GateOutput:
    """Compute requirement vs evidence digests and target identity match for PD-CH4-005."""
    req_digest = sha256_prefixed(canonical_json_bytes(dict(fresh.requirement_payload)))
    ev_digest = sha256_prefixed(canonical_json_bytes(dict(fresh.evidence_requirement_payload)))
    target_match = bool(fresh.state_target_digest) and (
        fresh.state_target_digest == fresh.evidence_target_digest
    )
    evidence = {
        "requirement_revision_digest": req_digest,
        "evidence_requirement_digest": ev_digest,
        "target_identity_match": target_match,
    }
    return evaluate("PD-CH4-005", evidence, authority=authority)


def produce_pd_ch4_006(
    closure_in: ProseVsKernelClosureInput,
    *,
    authority: Optional[Any] = None,
) -> GateOutput:
    """Derive PD-CH4-006 kernel obligation closure vs agent prose claim from state."""
    obs_map = getattr(closure_in.state.obligations, "_obligations", closure_in.state.obligations)
    kernel_closed = bool(obs_map) and all(
        ob.status == S.ObligationStatus.SATISFIED
        for ob in obs_map.values()
    )
    has_evidence = bool(closure_in.state.evidence) and "OBLIGATION_EVALUATED" in closure_in.committed_event_types
    evidence = {
        "agent_prose_done_claim": closure_in.agent_prose_done_claimed,
        "kernel_obligation_closure": kernel_closed,
        "has_admissible_evidence": has_evidence,
    }
    return evaluate("PD-CH4-006", evidence, authority=authority)


def produce_pd_ch4_009(
    binding_in: InputSetBindingCheck,
    *,
    authority: Optional[Any] = None,
) -> GateOutput:
    """Validate TestInputSet binding stage and optional full schema for PD-CH4-009."""
    if binding_in.validate_full_schema:
        vres = get_registry().validate(dict(binding_in.test_input_set), "urn:sclass:v6.0.2:test-input-set")
        if not vres.is_valid:
            return GateOutput(
                state=GateState.MISSING,
                failures=("INVALID_TEST_INPUT_SET_SCHEMA",),
                explain="; ".join(vres.errors),
            )
    is_before_red = binding_in.lifecycle_stage == "PRE_RED"
    evidence = {
        "test_input_set": dict(binding_in.test_input_set),
        "is_before_red": is_before_red,
    }
    return evaluate("PD-CH4-009", evidence, authority=authority)


def produce_pd_ch4_012(
    res_in: ReferenceResolutionCheckInput,
    *,
    authority: Optional[Any] = None,
) -> GateOutput:
    """Derive reference resolution exactness from pinned snapshot & candidates for PD-CH4-012."""
    snap = res_in.state.target_snapshot
    pinned = snap is not None and bool(getattr(snap.workspace_state_digest, "value", snap.workspace_state_digest))
    unresolved = len(res_in.candidate_matches) == 0
    ambiguous = len(res_in.candidate_matches) > 1
    evidence = {
        "path_reference": res_in.path_reference,
        "symbol_reference": res_in.symbol_reference,
        "target_snapshot_pinned": pinned,
        "is_unresolved": unresolved,
        "is_ambiguous": ambiguous,
        "is_fuzzy_match": res_in.is_fuzzy_match,
    }
    return evaluate("PD-CH4-012", evidence, authority=authority)


def produce_pd_ch4_016(
    check: IndependentEvidenceProducerCheck,
    *,
    authority: Optional[Any] = None,
) -> GateOutput:
    """Validate optional verification_evidence_set schema & producer independence for PD-CH4-016."""
    if check.verification_evidence_set is not None:
        vres = get_registry().validate(
            dict(check.verification_evidence_set),
            "urn:sclass:v6.0.2:verification-evidence-set",
        )
        if not vres.is_valid:
            return GateOutput(
                state=GateState.MISSING,
                failures=("INVALID_VERIFICATION_EVIDENCE_SET_SCHEMA",),
                explain="; ".join(vres.errors),
            )
    qualified_set = set(check.qualified_adapters)
    is_self = bool(check.primary_producer) and (check.primary_producer == check.independent_producer)
    shared_unqual = check.independent_producer not in qualified_set
    evidence = {
        "primary_producer": check.primary_producer,
        "independent_producer": check.independent_producer,
        "is_self_review": is_self,
        "shared_unqualified_adapter": shared_unqual,
    }
    return evaluate("PD-CH4-016", evidence, authority=authority)
