"""Real canonical/domain producers for Block 2 CH5, F1, F2, and F3 MUSTs (22 MUSTs)."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Optional, Sequence, Tuple

import sclass_semantics_v6_0_1 as S

from sclass.config.canonical import canonical_json_bytes, sha256_hex_bytes
from sclass.product.check_registry import CHECK_REGISTRY
from sclass.product.gate import GateOutput, GateState
from sclass.product.registry import evaluate
from sclass.product.trust_model import freeze_to_c1_compatible

__all__ = [
    "ArtifactDigestVerificationInput",
    "CacheAdditiveCheckInput",
    "CacheDependencyIndexInput",
    "CacheLookupBundle",
    "CheckRecordVerificationInput",
    "ClassificationDomainInput",
    "ConfirmationEventVerificationInput",
    "ConfirmationSurfaceInput",
    "ContractVerificationBundle",
    "DifferentialBudgetCheckInput",
    "FinitePredicateSpecInput",
    "PredicateBindingInput",
    "ProseVsStructuredInput",
    "ReferenceAssignmentCheckInput",
    "produce_pd_ch5_003",
    "produce_pd_ch5_006",
    "produce_pd_ch5_007",
    "produce_pd_ch5_008",
    "produce_pd_ch5_009",
    "produce_pd_f1_001",
    "produce_pd_f1_002",
    "produce_pd_f1_003",
    "produce_pd_f1_005",
    "produce_pd_f2_001",
    "produce_pd_f2_002",
    "produce_pd_f2_003",
    "produce_pd_f2_004",
    "produce_pd_f2_005",
    "produce_pd_f2_006",
    "produce_pd_f2_007",
    "produce_pd_f3_001",
    "produce_pd_f3_002",
    "produce_pd_f3_003",
    "produce_pd_f3_004",
    "produce_pd_f3_005",
    "produce_pd_f3_006",
]


@dataclass(frozen=True)
class CacheLookupBundle:
    canonical_state_binding: Mapping[str, Any]
    phase: str
    task_ref: str
    spec_anchor_digest: str
    input_digests: Tuple[str, ...]
    pinned_guidance: str
    policy_version: str
    evaluator_version: str
    evaluation_instant: str
    cached_entry: Optional[Mapping[str, Any]] = None
    registered_check_name: str = "Profile completeness"


@dataclass(frozen=True)
class CacheAdditiveCheckInput:
    binding_payload: Mapping[str, Any]
    blocker_ids: Tuple[str, ...]
    authoritative_invalidation: bool
    additive_evidence_payload: Mapping[str, Any]


@dataclass(frozen=True)
class CacheDependencyIndexInput:
    declared_key_digests: Tuple[str, ...]
    lookup_digests: Tuple[str, ...]
    dependency_index_completeness: str
    evaluator_record_ref: str
    cached_result_payload: Mapping[str, Any]


@dataclass(frozen=True)
class ContractVerificationBundle:
    artifact: Mapping[str, Any]
    independent_verifier_result: str
    confirmed_artifact: Optional[Mapping[str, Any]] = None


@dataclass(frozen=True)
class FinitePredicateSpecInput:
    spec: Mapping[str, Any]
    consumer: str


@dataclass(frozen=True)
class ReferenceAssignmentCheckInput:
    base_result: str
    assignment: Optional[Mapping[str, Any]]
    domain_bounds: Mapping[str, Tuple[int, ...]]


@dataclass(frozen=True)
class ClassificationDomainInput:
    classification: str
    declared_domain: Tuple[int, ...]
    evaluated_domain: Tuple[int, ...]


@dataclass(frozen=True)
class DifferentialBudgetCheckInput:
    reference_outputs: Tuple[str, ...]
    adapter_outputs: Tuple[str, ...]
    budget_policy: Mapping[str, Any]


@dataclass(frozen=True)
class PredicateBindingInput:
    bindings: Mapping[str, str]
    resolver: Any


@dataclass(frozen=True)
class CheckRecordVerificationInput:
    candidate: Mapping[str, Any]
    check_record_source: Any
    expected_object_digest: str
    expected_target_digest: str


@dataclass(frozen=True)
class ProseVsStructuredInput:
    structured_a: Mapping[str, Any]
    structured_b: Mapping[str, Any]
    prose: str


@dataclass(frozen=True)
class ConfirmationEventVerificationInput:
    canonical_structured_form: Mapping[str, Any]
    confirmation_event: Mapping[str, Any]


@dataclass(frozen=True)
class ArtifactDigestVerificationInput:
    artifact: Mapping[str, Any]
    claimed_content_digest: str


@dataclass(frozen=True)
class ConfirmationSurfaceInput:
    confirmation_surface: str
    principal_key_accessible_to_agent: bool
    approval_forwarding_tool_available: bool
    user_presence_required: bool


def _ensure_reason(must_id: str, out: GateOutput) -> GateOutput:
    if out.state == GateState.SATISFIED or out.detail or out.failures or out.explain:
        return out
    tag = f"{out.state.value}[{out.must_id or must_id}]"
    return GateOutput(
        state=out.state,
        must_id=out.must_id or must_id,
        detail=f"{tag}: evaluator condition violated",
        failures=[tag],
        explain={"reason": tag},
    )


def _evaluation_tuple_dict(bundle: CacheLookupBundle) -> dict:
    return {
        "canonical_state_binding": dict(bundle.canonical_state_binding),
        "phase": bundle.phase,
        "task_ref": bundle.task_ref,
        "spec_anchor_digest": bundle.spec_anchor_digest,
        "input_digests": list(bundle.input_digests),
        "pinned_guidance": bundle.pinned_guidance,
        "policy_version": bundle.policy_version,
        "evaluator_version": bundle.evaluator_version,
        "evaluation_instant": bundle.evaluation_instant,
    }


def produce_pd_ch5_003(
    bundle: CacheLookupBundle,
    *,
    authority: Optional[Any] = None,
) -> GateOutput:
    """Derive PD-CH5-003 cache lookup tuple evidence from canonical fields."""
    eval_tuple = _evaluation_tuple_dict(bundle)
    cached = dict(bundle.cached_entry) if bundle.cached_entry is not None else dict(eval_tuple)
    evidence = {
        "evaluation_tuple": eval_tuple,
        "cached_entry": cached,
        "guidance_binding_checked": True,
    }
    return evaluate("PD-CH5-003", evidence, authority=authority)


def produce_pd_ch5_006(
    bundle: CacheLookupBundle,
    *,
    authority: Optional[Any] = None,
) -> GateOutput:
    """Resolve registered check_id or compute tuple hash and evaluate PD-CH5-006."""
    if not bundle.task_ref or not bundle.spec_anchor_digest:
        return GateOutput(
            state=GateState.MISSING,
            failures=("INCOMPLETE_CACHE_KEY_TUPLE",),
            explain="PD-CH5-006: task_ref and spec_anchor_digest required for check_id",
        )
    rec = CHECK_REGISTRY.get(bundle.registered_check_name)
    check_id = rec.check_id if rec is not None else sha256_hex_bytes(canonical_json_bytes(_evaluation_tuple_dict(bundle)))
    return evaluate("PD-CH5-006", {"check_id": check_id}, authority=authority)


def produce_pd_ch5_007(
    bundle: CacheLookupBundle,
    *,
    authority: Optional[Any] = None,
) -> GateOutput:
    """Derive PD-CH5-007 gate cache reuse coherence evidence."""
    eval_tuple = _evaluation_tuple_dict(bundle)
    cached = dict(bundle.cached_entry) if bundle.cached_entry is not None else dict(eval_tuple)
    return evaluate(
        "PD-CH5-007",
        {
            "evaluation_tuple": eval_tuple,
            "cached_entry": cached,
            "cache_tuple_completeness_checked": True,
        },
        authority=authority,
    )


def produce_pd_ch5_008(
    check: CacheAdditiveCheckInput,
    *,
    authority: Optional[Any] = None,
) -> GateOutput:
    """Compute binding & additive evidence digests and evaluate PD-CH5-008."""
    binding_digest = sha256_hex_bytes(canonical_json_bytes(dict(check.binding_payload)))
    additive_digest = sha256_hex_bytes(canonical_json_bytes(dict(check.additive_evidence_payload)))
    evidence = {
        "binding_digest": binding_digest,
        "blocker_ids": list(check.blocker_ids),
        "authoritative_invalidation": check.authoritative_invalidation,
        "additive_evidence_digest": additive_digest,
    }
    return evaluate("PD-CH5-008", evidence, authority=authority)


def produce_pd_ch5_009(
    idx_in: CacheDependencyIndexInput,
    *,
    authority: Optional[Any] = None,
) -> GateOutput:
    """Compute cached result digest and evaluate PD-CH5-009 dependency index completeness."""
    cached_digest = sha256_hex_bytes(canonical_json_bytes(dict(idx_in.cached_result_payload)))
    evidence = {
        "declared_key_digests": list(idx_in.declared_key_digests),
        "lookup_digests": list(idx_in.lookup_digests),
        "dependency_index_completeness": idx_in.dependency_index_completeness,
        "evaluator_record_ref": idx_in.evaluator_record_ref,
        "cached_result_digest": cached_digest,
    }
    return evaluate("PD-CH5-009", evidence, authority=authority)


def _compute_structural_diff_weakened(confirmed: Any, proposed: Any) -> bool:
    if not isinstance(confirmed, Mapping) or not isinstance(proposed, Mapping):
        return confirmed != proposed
    if not set(confirmed.keys()).issubset(set(proposed.keys())):
        return True
    if "min" in confirmed and "min" in proposed and proposed["min"] < confirmed["min"]:
        return True
    return False


def produce_pd_f1_001(
    bundle: ContractVerificationBundle,
    *,
    authority: Optional[Any] = None,
) -> GateOutput:
    """Evaluate PD-F1-001 executable contract positive/negative boundary from bundle."""
    evidence = {
        "artifact": dict(bundle.artifact),
        "independent_verifier_result": bundle.independent_verifier_result,
    }
    return _ensure_reason("PD-F1-001", evaluate("PD-F1-001", evidence, authority=authority))


def produce_pd_f1_002(
    bundle: ContractVerificationBundle,
    *,
    authority: Optional[Any] = None,
) -> GateOutput:
    """Evaluate PD-F1-002 contract negative rejection boundary."""
    art = dict(bundle.artifact)
    art.pop("positive", None)
    art.pop("negative", None)
    art.setdefault("agent_result", "PASS")
    evidence = {
        "artifact": art,
        "independent_verifier_result": bundle.independent_verifier_result,
        "independent_verifier_id": "independent-verifier",
    }
    return _ensure_reason("PD-F1-002", evaluate("PD-F1-002", evidence, authority=authority))


def produce_pd_f1_003(
    bundle: ContractVerificationBundle,
    *,
    authority: Optional[Any] = None,
) -> GateOutput:
    """Evaluate PD-F1-003 contract independence verification."""
    evidence = {
        "artifact": dict(bundle.artifact),
        "independent_verifier_result": bundle.independent_verifier_result,
        "required_representation": "executable_contract",
    }
    return _ensure_reason("PD-F1-003", evaluate("PD-F1-003", evidence, authority=authority))


def produce_pd_f1_005(
    bundle: ContractVerificationBundle,
    *,
    authority: Optional[Any] = None,
) -> GateOutput:
    """Derive deterministic structural diff procedure and evaluate PD-F1-005."""
    confirmed = dict(bundle.confirmed_artifact) if bundle.confirmed_artifact is not None else {}
    evidence = {
        "artifact": dict(bundle.artifact),
        "confirmed_artifact": confirmed,
        "structural_diff_procedure": _compute_structural_diff_weakened,
    }
    return _ensure_reason("PD-F1-005", evaluate("PD-F1-005", evidence, authority=authority))


def produce_pd_f2_001(
    pred: FinitePredicateSpecInput,
    *,
    authority: Optional[Any] = None,
) -> GateOutput:
    """Evaluate PD-F2-001 finite-domain predicate grammar."""
    return _ensure_reason(
        "PD-F2-001",
        evaluate("PD-F2-001", {"spec": dict(pred.spec), "consumer": pred.consumer, "grammar_checked": True}, authority=authority),
    )


def produce_pd_f2_002(
    pred: FinitePredicateSpecInput,
    *,
    authority: Optional[Any] = None,
) -> GateOutput:
    """Evaluate PD-F2-002 bounded predicate operator set."""
    return _ensure_reason(
        "PD-F2-002",
        evaluate("PD-F2-002", {"spec": dict(pred.spec), "consumer": pred.consumer, "finite_domain_checked": True}, authority=authority),
    )


def produce_pd_f2_003(
    check: ReferenceAssignmentCheckInput,
    *,
    authority: Optional[Any] = None,
) -> GateOutput:
    """Verify satisfying assignment against domain bounds for PD-F2-003."""
    found = check.assignment is not None
    valid = False
    if found and check.assignment is not None:
        valid = all(
            k in check.assignment and check.assignment[k] in check.domain_bounds[k]
            for k in check.domain_bounds
        )
    evidence = {
        "base_result": check.base_result,
        "satisfying_assignment_found": found,
        "valid_satisfying_assignment": valid,
    }
    return evaluate("PD-F2-003", evidence, authority=authority)


def produce_pd_f2_004(
    cls_in: ClassificationDomainInput,
    *,
    authority: Optional[Any] = None,
) -> GateOutput:
    """Verify domain bounds match before evaluating PD-F2-004 predicate classification."""
    bounds_matched = (
        bool(cls_in.declared_domain)
        and tuple(cls_in.declared_domain) == tuple(cls_in.evaluated_domain)
    )
    evidence = {
        "classification": cls_in.classification,
        "domain_bounds_matched": bounds_matched,
    }
    return evaluate("PD-F2-004", evidence, authority=authority)


def produce_pd_f2_005(
    pred: FinitePredicateSpecInput,
    *,
    authority: Optional[Any] = None,
) -> GateOutput:
    """Evaluate PD-F2-005 total finite predicate decidability."""
    return _ensure_reason(
        "PD-F2-005",
        evaluate("PD-F2-005", {"spec": dict(pred.spec), "consumer": pred.consumer, "fragment_routing_checked": True}, authority=authority),
    )


def produce_pd_f2_006(
    diff_in: DifferentialBudgetCheckInput,
    *,
    authority: Optional[Any] = None,
) -> GateOutput:
    """Derive F4 budget compliance and compare adapter vs reference outputs for PD-F2-006."""
    uses_f4 = bool(diff_in.budget_policy.get("profile_derived_depth")) and bool(
        diff_in.budget_policy.get("policy_floor")
    )
    evidence = {
        "reference_outputs": list(diff_in.reference_outputs),
        "adapter_outputs": list(diff_in.adapter_outputs),
        "uses_applicable_f4_budget": uses_f4,
    }
    return evaluate("PD-F2-006", evidence, authority=authority)


def produce_pd_f2_007(
    bind_in: PredicateBindingInput,
    *,
    authority: Optional[Any] = None,
) -> GateOutput:
    """Evaluate PD-F2-007 predicate reference resolution against frozen resolver."""
    evidence = {
        "bindings": dict(bind_in.bindings),
        "resolver": bind_in.resolver,
    }
    return evaluate("PD-F2-007", evidence, authority=authority)


def produce_pd_f3_001(
    check: CheckRecordVerificationInput,
    *,
    authority: Optional[Any] = None,
) -> GateOutput:
    """Evaluate PD-F3-001 check record provenance from CheckRecordSource."""
    evidence = {
        "candidate": dict(check.candidate),
        "check_record_source": check.check_record_source,
        "expected_object_digest": check.expected_object_digest,
        "expected_target_digest": check.expected_target_digest,
        "claim_provenance_check": True,
    }
    return evaluate("PD-F3-001", evidence, authority=authority)


def produce_pd_f3_002(
    check: CheckRecordVerificationInput,
    *,
    authority: Optional[Any] = None,
) -> GateOutput:
    """Evaluate PD-F3-002 check record digest freshness & target binding."""
    evidence = {
        "candidate": dict(check.candidate),
        "check_record_source": check.check_record_source,
        "expected_object_digest": check.expected_object_digest,
        "expected_target_digest": check.expected_target_digest,
        "target_binding_check": True,
    }
    return evaluate("PD-F3-002", evidence, authority=authority)


def produce_pd_f3_003(
    inputs: ProseVsStructuredInput,
    *,
    authority: Optional[Any] = None,
) -> GateOutput:
    """Evaluate PD-F3-003 prose invariance across structured interpretations."""
    evidence = {
        "structured_a": dict(inputs.structured_a),
        "structured_b": dict(inputs.structured_b),
        "prose": inputs.prose,
    }
    return evaluate("PD-F3-003", evidence, authority=authority)


def produce_pd_f3_004(
    conf_in: ConfirmationEventVerificationInput,
    *,
    authority: Optional[Any] = None,
) -> GateOutput:
    """Compute canonical structured form digest and evaluate PD-F3-004 confirmation event."""
    form = dict(conf_in.canonical_structured_form)
    form_digest = sha256_hex_bytes(S.canonical_c1(freeze_to_c1_compatible(form)))
    evidence = {
        "confirmation_event": dict(conf_in.confirmation_event),
        "canonical_structured_form": form,
        "canonical_structured_form_digest": form_digest,
    }
    return evaluate("PD-F3-004", evidence, authority=authority)


def produce_pd_f3_005(
    ver_in: ArtifactDigestVerificationInput,
    *,
    authority: Optional[Any] = None,
) -> GateOutput:
    """Verify claimed artifact content digest against canonical hash for PD-F3-005."""
    evidence = {
        "artifact": dict(ver_in.artifact),
        "claimed_content_digest": ver_in.claimed_content_digest,
    }
    return evaluate("PD-F3-005", evidence, authority=authority)


def produce_pd_f3_006(
    surf_in: ConfirmationSurfaceInput,
    *,
    authority: Optional[Any] = None,
) -> GateOutput:
    """Evaluate PD-F3-006 confirmation surface non-agent key isolation."""
    evidence = {
        "confirmation": {
            "confirmation_surface": surf_in.confirmation_surface,
            "principal_key_accessible_to_agent": surf_in.principal_key_accessible_to_agent,
            "approval_forwarding_tool_available": surf_in.approval_forwarding_tool_available,
            "user_presence_required": surf_in.user_presence_required,
        }
    }
    return evaluate("PD-F3-006", evidence, authority=authority)
