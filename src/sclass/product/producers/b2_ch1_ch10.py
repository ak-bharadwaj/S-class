"""Real canonical/domain producers for Block 2 CH1 and CH10 MUSTs (12 MUSTs)."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Optional, Sequence, Tuple

from sclass_semantics_v6_0_1 import EngineeringState, digest

from sclass.config.canonical import AuthorityClass, canonical_json_bytes, sha256_prefixed
from sclass.product.artifacts import get_registry
from sclass.product.gate import GateOutput, GateState
from sclass.product.registry import evaluate

__all__ = [
    "ArtifactClassificationInput",
    "AuditExportBundleInput",
    "CapabilityLedgerEntry",
    "CapabilityLedgerInput",
    "ComponentBoundaryProfile",
    "ConceptClassificationEntry",
    "CrossLinkAuditSpec",
    "DomainWorkTypeProfile",
    "ErratumProposalBundle",
    "FactClassificationRecord",
    "FactLedgerInput",
    "NamespaceIsolationCheck",
    "OpenIssueBundle",
    "PackageSubordinationRecord",
    "produce_pd_ch1_001",
    "produce_pd_ch1_002",
    "produce_pd_ch1_004",
    "produce_pd_ch1_005",
    "produce_pd_ch1_006",
    "produce_pd_ch1_007",
    "produce_pd_ch10_007",
    "produce_pd_ch10_009",
    "produce_pd_ch10_010",
    "produce_pd_ch10_011",
    "produce_pd_ch10_012",
    "produce_pd_ch10_013",
]

_FORBIDDEN_IDE_NAMESPACES = ("ide", "vscode", "lsp", "ui_host")
_FORBIDDEN_MODEL_NAMESPACES = ("llm", "model_runtime", "prompt_agent")
_FORBIDDEN_WORKER_NAMESPACES = ("worker_runtime", "bwrap_exec", "sandbox_agent")


@dataclass(frozen=True)
class ComponentBoundaryProfile:
    component_role: str
    module_dependencies: Tuple[str, ...]
    responsibilities: Tuple[str, ...]


@dataclass(frozen=True)
class PackageSubordinationRecord:
    package_name: str
    imported_frozen_symbols: Tuple[str, ...]
    overridden_predicates: Tuple[str, ...]
    conflicting_invariants: Tuple[str, ...]


@dataclass(frozen=True)
class ConceptClassificationEntry:
    concept_name: str
    declared_classes: Tuple[str, ...]
    registered_kernel_types: Tuple[str, ...]


@dataclass(frozen=True)
class ArtifactClassificationInput:
    artifact_id: str
    artifact_payload: Mapping[str, Any]


@dataclass(frozen=True)
class NamespaceIsolationCheck:
    source_namespace: str
    target_namespace: str
    cross_namespace_authority_bindings: Tuple[str, ...]
    isolated_pairs: Tuple[Tuple[str, str], ...]


@dataclass(frozen=True)
class DomainWorkTypeProfile:
    domain: str
    work_type: str
    active_controls: Tuple[str, ...]
    mandatory_floor_controls: Tuple[str, ...]
    compatibility_record: Optional[Mapping[str, Any]] = None


@dataclass(frozen=True)
class CrossLinkAuditSpec:
    referenced_sections: Tuple[str, ...]
    known_master_sections: Tuple[str, ...]


@dataclass(frozen=True)
class AuditExportBundleInput:
    state: EngineeringState
    events: Sequence[Mapping[str, Any]]
    redacted_fields: Tuple[str, ...] = ()
    complete: bool = True
    manifest_record: Optional[Mapping[str, Any]] = None


@dataclass(frozen=True)
class CapabilityLedgerEntry:
    cap_id: str
    horizon: str
    dependency: str
    exit_test: str


@dataclass(frozen=True)
class CapabilityLedgerInput:
    entries: Tuple[CapabilityLedgerEntry, ...]


@dataclass(frozen=True)
class FactClassificationRecord:
    fact_id: str
    classification: str
    evidence_ref: str


@dataclass(frozen=True)
class FactLedgerInput:
    facts: Tuple[FactClassificationRecord, ...]


@dataclass(frozen=True)
class ErratumProposalBundle:
    erratum_record: Mapping[str, Any]
    frozen_paths_modified: Tuple[str, ...]
    formal_erratum_recorded: bool
    insufficiency_refs: Tuple[str, ...]
    replay_analysis_refs: Tuple[str, ...]


@dataclass(frozen=True)
class OpenIssueBundle:
    issue_record: Mapping[str, Any]
    oi_008_owner_review_refs: Tuple[str, ...]


def produce_pd_ch1_001(
    profile: ComponentBoundaryProfile,
    *,
    authority: Optional[str] = None,
) -> GateOutput:
    """Derive PD-CH1-001 control-plane boundary evidence from module dependencies."""
    deps_lower = [d.lower() for d in profile.module_dependencies]
    owns_ide = any(tok in dep for dep in deps_lower for tok in _FORBIDDEN_IDE_NAMESPACES)
    owns_model = any(tok in dep for dep in deps_lower for tok in _FORBIDDEN_MODEL_NAMESPACES)
    owns_worker = any(tok in dep for dep in deps_lower for tok in _FORBIDDEN_WORKER_NAMESPACES)
    evidence = {
        "component_role": profile.component_role,
        "owns_ide_semantics": owns_ide,
        "owns_model_semantics": owns_model,
        "owns_worker_semantics": owns_worker,
        "responsibilities": list(profile.responsibilities),
    }
    return evaluate("PD-CH1-001", evidence, authority=authority)


def produce_pd_ch1_002(
    record: PackageSubordinationRecord,
    *,
    authority: Optional[str] = None,
) -> GateOutput:
    """Derive PD-CH1-002 frozen-package subordination from imports and overrides."""
    subordinate = bool(record.imported_frozen_symbols)
    overrides = bool(record.overridden_predicates)
    conflicts = bool(record.conflicting_invariants)
    evidence = {
        "subordinate_to_frozen_package": subordinate,
        "overrides_kernel_predicate": overrides,
        "conflicts_with_kernel": conflicts,
    }
    return evaluate("PD-CH1-002", evidence, authority=authority)


def produce_pd_ch1_004(
    entry: ConceptClassificationEntry,
    *,
    authority: Optional[str] = None,
) -> GateOutput:
    """Derive PD-CH1-004 concept authority classification against canonical AuthorityClass."""
    valid_names = {c.value for c in AuthorityClass}
    filtered = [c for c in entry.declared_classes if c in valid_names]
    presented_as_kernel = entry.concept_name in set(entry.registered_kernel_types)
    evidence = {
        "concept_name": entry.concept_name,
        "classifications": filtered,
        "presented_as_kernel_type": presented_as_kernel,
    }
    return evaluate("PD-CH1-004", evidence, authority=authority)


def produce_pd_ch1_005(
    artifact_input: ArtifactClassificationInput,
    *,
    authority: Optional[str] = None,
) -> GateOutput:
    """Extract and verify AuthorityClass from an artifact payload for PD-CH1-005."""
    raw_cls = artifact_input.artifact_payload.get("authority_class")
    valid_names = {c.value for c in AuthorityClass}
    if not isinstance(raw_cls, str) or raw_cls not in valid_names:
        return GateOutput(
            state=GateState.MISSING,
            failures=("INVALID_AUTHORITY_CLASS_DECLARATION",),
            explain=f"PD-CH1-005: missing or invalid authority_class={raw_cls!r}",
        )
    return evaluate("PD-CH1-005", {"authority_class": raw_cls}, authority=authority)


def produce_pd_ch1_006(
    check: NamespaceIsolationCheck,
    *,
    authority: Optional[str] = None,
) -> GateOutput:
    """Derive PD-CH1-006 cross-namespace isolation from boundary bindings."""
    defines_cross = bool(check.cross_namespace_authority_bindings)
    pair = (check.source_namespace, check.target_namespace)
    isolation_enforced = check.source_namespace == check.target_namespace or pair in set(check.isolated_pairs)
    evidence = {
        "source_namespace": check.source_namespace,
        "target_namespace": check.target_namespace,
        "defines_cross_namespace_authority": defines_cross,
        "isolation_enforced": isolation_enforced,
    }
    return evaluate("PD-CH1-006", evidence, authority=authority)


def produce_pd_ch1_007(
    profile: DomainWorkTypeProfile,
    *,
    authority: Optional[str] = None,
) -> GateOutput:
    """Derive PD-CH1-007 V1 authority floor preservation from active vs mandatory controls."""
    if profile.compatibility_record is not None:
        vres = get_registry().validate(dict(profile.compatibility_record), "urn:sclass:v6.0.2:compatibilityrecord")
        if not vres.is_valid:
            return GateOutput(
                state=GateState.MISSING,
                failures=("INVALID_COMPATIBILITY_RECORD_SCHEMA",),
                explain="; ".join(vres.errors),
            )
    missing_floor = set(profile.mandatory_floor_controls) - set(profile.active_controls)
    preserved = bool(profile.mandatory_floor_controls) and not missing_floor
    removes = bool(missing_floor)
    evidence = {
        "domain": profile.domain,
        "work_type": profile.work_type,
        "mandatory_controls_preserved": preserved,
        "removes_mandatory_control": removes,
    }
    return evaluate("PD-CH1-007", evidence, authority=authority)


def produce_pd_ch10_007(
    spec: CrossLinkAuditSpec,
    *,
    authority: Optional[str] = None,
) -> GateOutput:
    """Derive PD-CH10-007 master cross-link completeness against known sections."""
    unknown = bool(set(spec.referenced_sections) - set(spec.known_master_sections))
    cross_linked = bool(spec.referenced_sections) and not unknown
    return evaluate(
        "PD-CH10-007",
        {
            "cross_linked_to_master": cross_linked,
            "unknown_references_present": unknown,
        },
        authority=authority,
    )


def produce_pd_ch10_009(
    bundle: AuditExportBundleInput,
    *,
    authority: Optional[str] = None,
) -> GateOutput:
    """Derive PD-CH10-009 audit export bindings from canonical EngineeringState and event log."""
    if bundle.manifest_record is not None:
        vres = get_registry().validate(dict(bundle.manifest_record), "urn:sclass:v6.0.2:auditexportmanifest")
        if not vres.is_valid:
            return GateOutput(
                state=GateState.MISSING,
                failures=("INVALID_AUDIT_EXPORT_MANIFEST_SCHEMA",),
                explain="; ".join(vres.errors),
            )
    if not bundle.events or not bundle.complete:
        return GateOutput(
            state=GateState.MISSING,
            failures=("INCOMPLETE_AUDIT_EXPORT_STREAM",),
            explain="PD-CH10-009: audit export requires non-empty complete event slice",
        )
    seqs = [int(ev.get("sequence", idx + 1)) for idx, ev in enumerate(bundle.events)]
    seq_range = f"{min(seqs)}..{max(seqs)}"
    stream_digest = sha256_prefixed(canonical_json_bytes(list(bundle.events)))
    head_val = bundle.state.event_head_hash.value if hasattr(bundle.state.event_head_hash, "value") else bundle.state.event_head_hash
    decl_digest = sha256_prefixed(canonical_json_bytes({"workspace_id": bundle.state.workspace_id, "head": head_val}))
    obs_map = getattr(bundle.state.obligations, "_obligations", bundle.state.obligations)
    gate_io_digest = sha256_prefixed(canonical_json_bytes({"obligations": sorted(obs_map.keys())}))
    evidence = {
        "audit_export": {
            "sequence_range": seq_range,
            "digests": stream_digest,
            "declarations": decl_digest,
            "gate_inputs_outputs": gate_io_digest,
        }
    }
    return evaluate("PD-CH10-009", evidence, authority=authority)


def produce_pd_ch10_010(
    ledger: CapabilityLedgerInput,
    *,
    authority: Optional[str] = None,
) -> GateOutput:
    """Derive PD-CH10-010 roadmap capability ledger from CapabilityLedgerEntry objects."""
    caps = [
        {
            "id": e.cap_id,
            "horizon": e.horizon,
            "dependency": e.dependency,
            "exit_test": e.exit_test,
        }
        for e in ledger.entries
    ]
    return evaluate("PD-CH10-010", {"capabilities": caps}, authority=authority)


def produce_pd_ch10_011(
    ledger: FactLedgerInput,
    *,
    authority: Optional[str] = None,
) -> GateOutput:
    """Derive PD-CH10-011 fact classification evidence from FactClassificationRecord objects."""
    facts = [
        {
            "id": f.fact_id,
            "classification": f.classification,
            "evidence_ref": f.evidence_ref,
        }
        for f in ledger.facts
    ]
    return evaluate("PD-CH10-011", {"facts": facts}, authority=authority)


def produce_pd_ch10_012(
    bundle: ErratumProposalBundle,
    *,
    authority: Optional[str] = None,
) -> GateOutput:
    """Validate kernel_erratum_candidate schema and derive PD-CH10-012 erratum path gate."""
    vres = get_registry().validate(dict(bundle.erratum_record), "urn:sclass:v6.0.2:kernelerratumcandidate")
    if not vres.is_valid:
        return GateOutput(
            state=GateState.MISSING,
            failures=("INVALID_ERRATUM_CANDIDATE_SCHEMA",),
            explain="; ".join(vres.errors),
        )
    ad_hoc = bool(bundle.frozen_paths_modified) and not bundle.formal_erratum_recorded
    evidence = {
        "formal_erratum_path": bundle.formal_erratum_recorded,
        "insufficiency_analysis_present": bool(bundle.insufficiency_refs),
        "replay_analysis_present": bool(bundle.replay_analysis_refs),
        "ad_hoc_source_edit": ad_hoc,
    }
    return evaluate("PD-CH10-012", evidence, authority=authority)


def produce_pd_ch10_013(
    bundle: OpenIssueBundle,
    *,
    authority: Optional[str] = None,
) -> GateOutput:
    """Validate open_issue_record schema and derive PD-CH10-013 open-issue gate."""
    vres = get_registry().validate(dict(bundle.issue_record), "urn:sclass:v6.0.2:openissuerecord")
    if not vres.is_valid:
        return GateOutput(
            state=GateState.MISSING,
            failures=("INVALID_OPEN_ISSUE_SCHEMA",),
            explain="; ".join(vres.errors),
        )
    mapped_issue = {
        "impact": bundle.issue_record.get("impact", ""),
        "owner": bundle.issue_record.get("owner", ""),
        "evidence_or_decision_needed": bundle.issue_record.get("decision_or_evidence_needed", ""),
        "blocking_phase": bundle.issue_record.get("blocking_phase", ""),
        "status": bundle.issue_record.get("status", ""),
    }
    return evaluate(
        "PD-CH10-013",
        {
            "issue": mapped_issue,
            "oi_008_owner_reviews_count": len(bundle.oi_008_owner_review_refs),
        },
        authority=authority,
    )
