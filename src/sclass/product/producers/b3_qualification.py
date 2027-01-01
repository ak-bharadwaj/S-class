"""Real canonical/domain producers for Block 3 Qualification MUSTs (9 MUSTs)."""
from __future__ import annotations

import pathlib
from dataclasses import dataclass
from typing import Any, Mapping, Optional, Tuple

from sclass.config.canonical import canonical_json_bytes, sha256_prefixed
from sclass.product.gate import GateOutput, GateState
from sclass.product.registry import evaluate
from sclass.qualification.adapter_registry import REGISTRY_ENTRY_STATUS_KEY, load_qualified_adapters

__all__ = [
    "AdapterContractInvocationInput",
    "AdapterQualificationDisclosureInput",
    "AdapterRegistrationAuthorityInput",
    "DifferentialDetectionInput",
    "ExecutionGateEnforcementInput",
    "IndependentVerifierLaneInput",
    "ProjectClassFitInput",
    "QualificationMatrixRunInput",
    "UsableAdapterBindingInput",
    "produce_pd_ch2_062",
    "produce_pd_ch3_011",
    "produce_pd_f10_001",
    "produce_pd_f10_002",
    "produce_pd_f10_003",
    "produce_pd_f10_004",
    "produce_pd_f10_005",
    "produce_pd_f10_006",
    "produce_pd_f10_007",
]


@dataclass(frozen=True)
class ProjectClassFitInput:
    must_id: str
    project_class: str
    fit_evidence: Mapping[str, Any]
    qualification_record: Mapping[str, Any]


@dataclass(frozen=True)
class AdapterQualificationDisclosureInput:
    adapter_identity: str
    marked_supported: bool
    qualified_adapters_override: Optional[Mapping[str, Any]] = None
    qualified_store_dir: Optional[pathlib.Path] = None
    trusted_keys_path: Optional[pathlib.Path | str] = None


@dataclass(frozen=True)
class AdapterContractInvocationInput:
    tool_call: Mapping[str, Any]
    category: str
    adapter_record: Mapping[str, Any]


@dataclass(frozen=True)
class UsableAdapterBindingInput:
    adapter_entry: Mapping[str, Any]
    conformance_report: Optional[Mapping[str, Any]] = None


@dataclass(frozen=True)
class AdapterRegistrationAuthorityInput:
    actor: str
    operation: str
    approval_set: Mapping[str, Any]
    approval_context: Mapping[str, Any]
    canonical_write_authorized: Optional[bool] = None
    evidence_adapter_payload: Optional[Mapping[str, Any]] = None
    current_adapter_payload: Optional[Mapping[str, Any]] = None


@dataclass(frozen=True)
class ExecutionGateEnforcementInput:
    authorized_request: Any
    execution_lease: Any
    budget_reservation: Any
    fence: Any
    resource_limits: Mapping[str, Any]
    worker_execute_attempt: bool = False
    elapsed_seconds: float = 0.0
    policy_override_authorized: bool = False
    resource_usage: Optional[Mapping[str, Any]] = None


@dataclass(frozen=True)
class QualificationMatrixRunInput:
    frozen_required_tests: Mapping[str, Mapping[str, Any]]
    additional_product_tests: Mapping[str, Mapping[str, Any]]
    conformance_report: Optional[Mapping[str, Any]] = None


@dataclass(frozen=True)
class IndependentVerifierLaneInput:
    ceremony_lane: str
    primary_verifier: str
    primary_result: str
    independent_verifier: str
    independent_result: str


@dataclass(frozen=True)
class DifferentialDetectionInput:
    canonical_semantics_primary: Any
    canonical_semantics_secondary: Any
    evidence_bindings_primary: Mapping[str, Any]
    evidence_bindings_secondary: Mapping[str, Any]


def produce_pd_ch2_062(
    fit_in: ProjectClassFitInput,
    *,
    authority: Optional[Any] = None,
) -> GateOutput:
    """Compute fit and qualification record digests and evaluate PD-CH2-062."""
    if not fit_in.fit_evidence or not fit_in.qualification_record:
        return GateOutput(
            state=GateState.MISSING,
            must_id=fit_in.must_id,
            failures=("MISSING_FIT_OR_QUALIFICATION_RECORD",),
            explain={"reason": "PD-CH2-062: fit_evidence and qualification_record required"},
        )
    fit_digest = sha256_prefixed(canonical_json_bytes(dict(fit_in.fit_evidence)))
    qual_digest = sha256_prefixed(canonical_json_bytes(dict(fit_in.qualification_record)))
    evidence = {
        "must_id": fit_in.must_id,
        "project_class": fit_in.project_class,
        "fit_evidence_digest": fit_digest,
        "qualification_record_digest": qual_digest,
    }
    return evaluate("PD-CH2-062", evidence, authority=authority)


def produce_pd_ch3_011(
    disc_in: AdapterQualificationDisclosureInput,
    *,
    authority: Optional[Any] = None,
) -> GateOutput:
    """Resolve adapter qualification status from registry store for PD-CH3-011."""
    if disc_in.qualified_adapters_override is not None:
        adapters = dict(disc_in.qualified_adapters_override)
    elif disc_in.qualified_store_dir is not None:
        adapters = load_qualified_adapters(disc_in.qualified_store_dir, trusted_keys_path=disc_in.trusted_keys_path)
    else:
        adapters = load_qualified_adapters()
    rec = adapters.get(disc_in.adapter_identity)
    is_qualified = isinstance(rec, Mapping) and rec.get(REGISTRY_ENTRY_STATUS_KEY) == "QUALIFIED"
    evidence = {
        "adapter_identity": disc_in.adapter_identity,
        "is_qualified": is_qualified,
        "marked_supported": disc_in.marked_supported,
    }
    return evaluate("PD-CH3-011", evidence, authority=authority)


def produce_pd_f10_001(
    inv_in: AdapterContractInvocationInput,
    *,
    authority: Optional[Any] = None,
) -> GateOutput:
    """Evaluate PD-F10-001 declared adapter contract invocation."""
    evidence = {
        "tool_call": dict(inv_in.tool_call),
        "category": inv_in.category,
        "adapter_record": dict(inv_in.adapter_record),
    }
    return evaluate("PD-F10-001", evidence, authority=authority)


def produce_pd_f10_002(
    bind_in: UsableAdapterBindingInput,
    *,
    authority: Optional[Any] = None,
) -> GateOutput:
    """Evaluate PD-F10-002 usable qualified adapter binding."""
    evidence: dict = {"adapter": dict(bind_in.adapter_entry)}
    if bind_in.conformance_report is not None:
        evidence["conformance_report"] = dict(bind_in.conformance_report)
    return evaluate("PD-F10-002", evidence, authority=authority)


def produce_pd_f10_003(
    reg_in: AdapterRegistrationAuthorityInput,
    *,
    authority: Optional[Any] = None,
) -> GateOutput:
    """Compute optional adapter digests and evaluate PD-F10-003 registration authority."""
    evidence: dict = {
        "actor": reg_in.actor,
        "operation": reg_in.operation,
        "approval_set": dict(reg_in.approval_set),
        "approval_context": dict(reg_in.approval_context),
    }
    if reg_in.canonical_write_authorized is not None:
        evidence["canonical_write_authorized"] = reg_in.canonical_write_authorized
    if reg_in.evidence_adapter_payload is not None:
        evidence["evidence_adapter_digest"] = sha256_prefixed(
            canonical_json_bytes(dict(reg_in.evidence_adapter_payload))
        )
    if reg_in.current_adapter_payload is not None:
        evidence["current_adapter_digest"] = sha256_prefixed(
            canonical_json_bytes(dict(reg_in.current_adapter_payload))
        )
    return evaluate("PD-F10-003", evidence, authority=authority)


def produce_pd_f10_004(
    exec_in: ExecutionGateEnforcementInput,
    *,
    authority: Optional[Any] = None,
) -> GateOutput:
    """Compute timeout from elapsed vs hard_stop_s and evaluate PD-F10-004 execution gate."""
    hard_stop = float(exec_in.resource_limits.get("hard_stop_s", 0.0))
    execution_timeout = hard_stop > 0.0 and exec_in.elapsed_seconds > hard_stop
    evidence: dict = {
        "authorized_request": exec_in.authorized_request,
        "execution_lease": exec_in.execution_lease,
        "budget_reservation": exec_in.budget_reservation,
        "fence": exec_in.fence,
        "worker_execute_attempt": exec_in.worker_execute_attempt,
        "execution_timeout": execution_timeout,
        "resource_limits": dict(exec_in.resource_limits),
        "policy_override_authorized": exec_in.policy_override_authorized,
    }
    if exec_in.resource_usage is not None:
        evidence["resource_usage"] = dict(exec_in.resource_usage)
    return evaluate("PD-F10-004", evidence, authority=authority)


def produce_pd_f10_005(
    mat_in: QualificationMatrixRunInput,
    *,
    authority: Optional[Any] = None,
) -> GateOutput:
    """Evaluate PD-F10-005 F10 qualification matrix tests."""
    evidence: dict = {
        "frozen_required_tests": {k: dict(v) for k, v in mat_in.frozen_required_tests.items()},
        "additional_product_tests": {k: dict(v) for k, v in mat_in.additional_product_tests.items()},
    }
    if mat_in.conformance_report is not None:
        evidence["conformance_report"] = dict(mat_in.conformance_report)
    return evaluate("PD-F10-005", evidence, authority=authority)


def produce_pd_f10_006(
    ver_in: IndependentVerifierLaneInput,
    *,
    authority: Optional[Any] = None,
) -> GateOutput:
    """Derive critical-lane status and evaluate PD-F10-006 independent verification."""
    is_critical = ver_in.ceremony_lane.upper() in ("CRITICAL", "STRICT")
    evidence = {
        "is_critical_lane": is_critical,
        "primary_verifier": ver_in.primary_verifier,
        "primary_result": ver_in.primary_result,
        "qualified_independent_verifier": ver_in.independent_verifier,
        "independent_result": ver_in.independent_result,
    }
    return evaluate("PD-F10-006", evidence, authority=authority)


def produce_pd_f10_007(
    diff_in: DifferentialDetectionInput,
    *,
    authority: Optional[Any] = None,
) -> GateOutput:
    """Evaluate PD-F10-007 differential semantics and evidence-binding detection."""
    evidence = {
        "canonical_semantics_primary": diff_in.canonical_semantics_primary,
        "canonical_semantics_secondary": diff_in.canonical_semantics_secondary,
        "evidence_bindings_primary": dict(diff_in.evidence_bindings_primary),
        "evidence_bindings_secondary": dict(diff_in.evidence_bindings_secondary),
    }
    return evaluate("PD-F10-007", evidence, authority=authority)
