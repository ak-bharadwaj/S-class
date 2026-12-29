"""Thin fail-closed evaluators for the 54 core-module MUSTs without standalone evaluate_pd_* functions.

Each function enforces caller authority (QUALIFIED_EVALUATOR_BOUNDARY), validates
evidence is a non-empty Mapping, and delegates to the authoritative core product
module (F1-F9, Ch.5). Never returns SATISFIED by default.
"""
from __future__ import annotations

import hashlib
from typing import Any, Dict, Mapping, Optional, Sequence

from sclass.product.artifacts import (
    QUALIFIED_EVALUATOR_BOUNDARY as ARTIFACTS_AUTH,
    evaluate_f1_representation,
)
from sclass.product.check_registry import (
    QUALIFIED_EVALUATOR_BOUNDARY as CHECK_REG_AUTH,
    validate_check_id,
)
from sclass.product.claim_ledger import ClaimRecord, evaluate_f7_claim
from sclass.product.f4_lane_selection import (
    QUALIFIED_EVALUATOR_BOUNDARY as F4_AUTH,
    DepthLevel,
    evaluate_f4_lane_selection,
    resolve_effective_depth,
)
from sclass.product.f8_step_pack import (
    QUALIFIED_EVALUATOR_BOUNDARY as F8_AUTH,
    compile_step_pack,
    evaluate_f8_step_pack,
    resume_step_pack,
    truncate_context_items,
)
from sclass.product.gate import GateOutput, GateState
from sclass.product.gate_cache import (
    QUALIFIED_EVALUATOR_BOUNDARY as GATE_CACHE_AUTH,
    GateCache,
    compute_gate_cache_key,
)
from sclass.product.gate_evaluator import (
    QUALIFIED_EVALUATOR_BOUNDARY as F5_AUTH,
    _classify_kernel_value,
    evaluate_f5_gate,
)
from sclass.product.lifecycle_p6 import (
    QUALIFIED_EVALUATOR_BOUNDARY as P6_AUTH,
    evaluate_pd_ch2_039_implementation_claims,
)
from sclass.product.metrics import (
    QUALIFIED_EVALUATOR_BOUNDARY as METRICS_AUTH,
    ProductMetricEnvelope,
    evaluate_f9_metric,
)
from sclass.product.performance_claims import (
    QUALIFIED_EVALUATOR_BOUNDARY as PERF_AUTH,
    evaluate_performance_claim,
)
from sclass.product.predicate_evaluator import (
    evaluate_predicate_input,
    resolve_frozen_bindings,
)
from sclass.product.traceability import evaluate_f6_traceability
from sclass.config.canonical import (
    QUALIFIED_EVALUATOR_BOUNDARY,
    SHA256_HEX_RE,
    is_nonzero_sha256_digest_any,
    is_zero_digest,
)
from sclass.product.trust_model import (
    check_structured_conflict,
    evaluate_claim,
    evaluate_confirmation_admissibility,
    evaluate_requirement_confirmation,
    verify_content_digest,
)

_GATE_CACHE_TUPLE_FIELDS = (
    "phase",
    "canonical_state_binding",
    "task_ref",
    "spec_anchor_digest",
    "input_digests",
    "pinned_guidance",
    "policy_version",
    "evaluator_version",
    "evaluation_instant",
)


def _missing_gate(must_id: str, detail: str) -> GateOutput:
    return GateOutput(
        state=GateState.MISSING,
        must_id=must_id,
        detail=detail,
        failures=[f"MISSING[{must_id}]"],
    )


def _auth_fail(must_id: str, authority: Optional[str]) -> Optional[GateOutput]:
    if authority != QUALIFIED_EVALUATOR_BOUNDARY:
        return _missing_gate(must_id, "Caller lacks qualified evaluator authority")
    return None


def _require_mapping(must_id: str, evidence: Any) -> Optional[GateOutput]:
    if not isinstance(evidence, Mapping) or not evidence:
        return _missing_gate(must_id, "Evidence must be a non-empty Mapping")
    return None


def _guidance_sha256(pinned_guidance: Any) -> str:
    return hashlib.sha256(repr(pinned_guidance).encode("utf-8")).hexdigest()


def _try_cache_key(entry: Mapping[str, Any]) -> Optional[str]:
    try:
        pinned = entry.get("pinned_guidance")
        return compute_gate_cache_key(
            phase=entry.get("phase"),
            canonical_state_binding=entry.get("canonical_state_binding"),
            task_ref=entry.get("task_ref"),
            spec_anchor_digest=entry.get("spec_anchor_digest"),
            input_digests=entry.get("input_digests") or (),
            pinned_guidance_digest=(
                str(pinned) if isinstance(pinned, str) else repr(pinned)
            ),
            policy_version=entry.get("policy_version"),
            evaluator_version=entry.get("evaluator_version"),
            evaluation_instant=entry.get("evaluation_instant"),
        )
    except Exception:
        return None


def _with_explain_detail(out: GateOutput) -> GateOutput:
    if out.detail or not isinstance(out.explain, Mapping):
        return out
    err = out.explain.get("error") or out.explain.get("reason")
    if isinstance(err, str) and err:
        return GateOutput(
            state=out.state,
            must_id=out.must_id,
            detail=err,
            failures=out.failures,
            explain=out.explain,
        )
    return out


def _validate_cache_tuple_digests(must_id: str, entry: Mapping[str, Any]) -> Optional[GateOutput]:
    if "spec_anchor_digest" in entry and not is_nonzero_sha256_digest_any(
        entry.get("spec_anchor_digest"), lowercase_only=True
    ):
        return _missing_gate(must_id, "spec_anchor_digest must be a valid non-zero lowercase sha256 digest")
    if "input_digests" in entry:
        in_digs = entry.get("input_digests")
        if not isinstance(in_digs, Sequence) or isinstance(in_digs, (str, bytes)) or not in_digs:
            return _missing_gate(must_id, "input_digests must be a non-empty digest sequence")
        for idx, item in enumerate(in_digs):
            if not is_nonzero_sha256_digest_any(item, lowercase_only=True):
                return _missing_gate(
                    must_id,
                    f"input_digests[{idx}] must be a valid non-zero lowercase sha256 digest",
                )
    if "pinned_guidance" in entry:
        pg = entry.get("pinned_guidance")
        if type(pg) is not str or not pg.strip():
            return _missing_gate(must_id, "pinned_guidance must be a non-empty string")
        pg_s = pg.strip()
        if is_zero_digest(pg_s) or (
            (pg_s.lower().startswith("sha256:") or bool(SHA256_HEX_RE.match(pg_s)))
            and not is_nonzero_sha256_digest_any(pg, lowercase_only=True)
        ):
            return _missing_gate(must_id, "pinned_guidance must not be a zero or malformed digest")
    return None


_CH5_CACHE_DISCRIMINATORS: Dict[str, tuple[str, ...]] = {
    "PD-CH5-003": ("guidance_binding_checked",),
    "PD-CH5-007": ("cache_tuple_completeness_checked",),
}


def _eval_cache_lookup_must(
    must_id: str, evidence: Mapping[str, Any], authority: Optional[str]
) -> GateOutput:
    if err := (
        _auth_fail(must_id, authority)
        or _require_mapping(must_id, evidence)
        or _reject_sibling_keys(must_id, evidence, _CH5_CACHE_DISCRIMINATORS)
    ):
        return err
    req_key = _CH5_CACHE_DISCRIMINATORS.get(must_id, (None,))[0]
    if req_key and evidence.get(req_key) is not True:
        return _missing_gate(must_id, f"{must_id} requires {req_key}=True")

    eval_tuple = (
        dict(evidence["evaluation_tuple"])
        if isinstance(evidence.get("evaluation_tuple"), Mapping)
        else {k: evidence[k] for k in _GATE_CACHE_TUPLE_FIELDS if k in evidence}
    )
    if err := _validate_cache_tuple_digests(must_id, eval_tuple):
        return err

    cache = GateCache()
    cached_entry = evidence.get("cached_entry")
    cached_guidance_digest = evidence.get("cached_guidance_digest")
    current_guidance_digest = evidence.get("current_guidance_digest")

    if isinstance(cached_entry, Mapping):
        if err := _validate_cache_tuple_digests(must_id, cached_entry):
            return err
        cached_key = _try_cache_key(cached_entry)
        if cached_key is not None:
            cache.put(
                cached_key,
                GateOutput(state=GateState.SATISFIED, detail=f"{must_id} cache hit"),
                cached_entry,
                caller_authority=GATE_CACHE_AUTH,
            )
            if cached_guidance_digest is None and "pinned_guidance" in cached_entry:
                cached_guidance_digest = _guidance_sha256(
                    cached_entry["pinned_guidance"]
                )

    if current_guidance_digest is None and "pinned_guidance" in eval_tuple:
        current_guidance_digest = _guidance_sha256(eval_tuple["pinned_guidance"])

    lookup_key = evidence.get("cache_key")
    if lookup_key is None and "cache_key" not in evidence:
        lookup_key = _try_cache_key(eval_tuple)

    return _with_explain_detail(
        cache.evaluate_cache_lookup(
            lookup_key,
            eval_tuple,
            cached_guidance_digest=cached_guidance_digest,
            current_guidance_digest=current_guidance_digest,
            caller_authority=GATE_CACHE_AUTH,
        )
    )


def evaluate_pd_ch5_003(
    evidence: Mapping[str, Any], *, authority: Optional[str] = None
) -> GateOutput:
    return _eval_cache_lookup_must("PD-CH5-003", evidence, authority)


def evaluate_pd_ch5_004(
    evidence: Mapping[str, Any], *, authority: Optional[str] = None
) -> GateOutput:
    if err := (_auth_fail("PD-CH5-004", authority) or _require_mapping("PD-CH5-004", evidence)):
        return err
    claim = evidence.get("claim")
    if not isinstance(claim, str) or not claim.strip():
        return _missing_gate("PD-CH5-004", "claim must be a non-empty string")
    return evaluate_performance_claim(dict(evidence), caller_authority=PERF_AUTH)


def evaluate_pd_ch5_005(
    evidence: Mapping[str, Any], *, authority: Optional[str] = None
) -> GateOutput:
    return _eval_f9_must("PD-CH5-005", evidence, authority)


def evaluate_pd_ch5_006(
    evidence: Mapping[str, Any], *, authority: Optional[str] = None
) -> GateOutput:
    if err := (_auth_fail("PD-CH5-006", authority) or _require_mapping("PD-CH5-006", evidence)):
        return err
    cid = evidence.get("check_id")
    if not isinstance(cid, str) or not cid:
        return _missing_gate("PD-CH5-006", "check_id required")
    return validate_check_id(cid, caller_authority=CHECK_REG_AUTH)


def evaluate_pd_ch5_007(
    evidence: Mapping[str, Any], *, authority: Optional[str] = None
) -> GateOutput:
    return _eval_cache_lookup_must("PD-CH5-007", evidence, authority)


def evaluate_pd_ch5_008(
    evidence: Mapping[str, Any], *, authority: Optional[str] = None
) -> GateOutput:
    if err := (_auth_fail("PD-CH5-008", authority) or _require_mapping("PD-CH5-008", evidence)):
        return err
    binding_digest = evidence.get("binding_digest")
    blocker_ids = evidence.get("blocker_ids")
    additive_digest = evidence.get("additive_evidence_digest")
    if (
        not is_nonzero_sha256_digest_any(binding_digest, lowercase_only=True)
        or not is_nonzero_sha256_digest_any(additive_digest, lowercase_only=True)
        or not isinstance(blocker_ids, Sequence)
        or isinstance(blocker_ids, (str, bytes))
    ):
        return _missing_gate(
            "PD-CH5-008",
            "binding_digest, additive_evidence_digest (non-zero lowercase sha256) and blocker_ids list required",
        )
    auth_inv = evidence.get("authoritative_invalidation", False)
    if type(auth_inv) is not bool:
        return _missing_gate("PD-CH5-008", "authoritative_invalidation must be exact bool")
    return _with_explain_detail(
        GateCache().evaluate_blocker_invalidation(
            binding_digest,
            list(blocker_ids),
            additive_evidence_digest=additive_digest,
            authoritative_invalidation=auth_inv,
            caller_authority=GATE_CACHE_AUTH,
        )
    )


def evaluate_pd_ch5_009(
    evidence: Mapping[str, Any], *, authority: Optional[str] = None
) -> GateOutput:
    if err := (_auth_fail("PD-CH5-009", authority) or _require_mapping("PD-CH5-009", evidence)):
        return err
    declared = evidence.get("declared_key_digests")
    lookup = evidence.get("lookup_digests")
    comp = evidence.get("dependency_index_completeness")
    cached_res_dig = evidence.get("cached_result_digest")
    if (
        not isinstance(declared, Sequence)
        or isinstance(declared, (str, bytes))
        or not declared
        or any(not is_nonzero_sha256_digest_any(d, lowercase_only=True) for d in declared)
        or not isinstance(lookup, Sequence)
        or isinstance(lookup, (str, bytes))
        or not lookup
        or any(not is_nonzero_sha256_digest_any(d, lowercase_only=True) for d in lookup)
        or not isinstance(comp, str)
        or not comp.strip()
        or not is_nonzero_sha256_digest_any(cached_res_dig, lowercase_only=True)
    ):
        return _missing_gate(
            "PD-CH5-009",
            "declared_key_digests, lookup_digests, cached_result_digest (non-zero lowercase sha256), and dependency_index_completeness required",
        )
    return _with_explain_detail(
        GateCache().evaluate_key_digests_and_dependency(
            list(declared),
            list(lookup),
            comp,
            cached_result_digest=cached_res_dig,
            evaluator_record_ref=evidence.get("evaluator_record_ref"),
            caller_authority=GATE_CACHE_AUTH,
        )
    )


def evaluate_pd_ch5_010(
    evidence: Mapping[str, Any], *, authority: Optional[str] = None
) -> GateOutput:
    if err := (_auth_fail("PD-CH5-010", authority) or _require_mapping("PD-CH5-010", evidence)):
        return err
    status = evidence.get("test_run_status")
    if not isinstance(status, str) or not status.strip():
        return _missing_gate("PD-CH5-010", "test_run_status required")
    if "retry_count" not in evidence or type(evidence.get("retry_count")) is not int or evidence["retry_count"] < 0:
        return _missing_gate("PD-CH5-010", "non-negative retry_count int required")
    if "elapsed_ms" not in evidence or type(evidence.get("elapsed_ms")) is not int or evidence["elapsed_ms"] < 0:
        return _missing_gate("PD-CH5-010", "non-negative elapsed_ms int required")
    if "flaky_disagreement" not in evidence or evidence.get("flaky_disagreement") is not False:
        return _missing_gate("PD-CH5-010", "flaky_disagreement must be explicitly False")
    ad_dig = evidence.get("adapter_result_digest")
    if not is_nonzero_sha256_digest_any(ad_dig, lowercase_only=True):
        return _missing_gate("PD-CH5-010", "adapter_result_digest must be a valid non-zero lowercase sha256 digest")
    retry_count = evidence["retry_count"]
    flaky = evidence["flaky_disagreement"]
    return _with_explain_detail(
        GateCache().evaluate_adapter_outcome(
            status,
            retry_count=retry_count,
            adapter_result_digest=ad_dig,
            flaky_disagreement=flaky,
            elapsed_ms=evidence.get("elapsed_ms"),
            caller_authority=GATE_CACHE_AUTH,
        )
    )


_F1_DISCRIMINATORS: Dict[str, tuple[str, ...]] = {
    "PD-F1-002": ("independent_verifier_id",),
    "PD-F1-003": ("required_representation",),
    "PD-F1-004": ("adapter_adequacy_verified",),
    "PD-F1-005": ("confirmed_artifact", "structural_diff_procedure"),
}


def _reject_sibling_keys(
    must_id: str,
    evidence: Mapping[str, Any],
    discriminators_by_must: Mapping[str, tuple[str, ...]],
) -> Optional[GateOutput]:
    own = set(discriminators_by_must.get(must_id, ()))
    foreign = sorted(
        k
        for other_id, keys in discriminators_by_must.items()
        if other_id != must_id
        for k in keys
        if k in evidence and k not in own
    )
    if foreign:
        return _missing_gate(
            must_id,
            f"unexpected cross-MUST evidence keys for {must_id}: {foreign}",
        )
    return None


def _eval_f1_must(
    must_id: str, evidence: Mapping[str, Any], authority: Optional[str]
) -> GateOutput:
    if err := (
        _auth_fail(must_id, authority)
        or _require_mapping(must_id, evidence)
        or _reject_sibling_keys(must_id, evidence, _F1_DISCRIMINATORS)
    ):
        return err
    if must_id == "PD-F1-001":
        if "artifact" not in evidence or not isinstance(evidence.get("artifact"), Mapping):
            return _missing_gate(must_id, "PD-F1-001 requires artifact Mapping")
    elif must_id == "PD-F1-002":
        ver_id = evidence.get("independent_verifier_id")
        if type(ver_id) is not str or not ver_id.strip():
            return _missing_gate(must_id, "PD-F1-002 requires non-empty independent_verifier_id")
        raw_art = evidence.get("artifact")
        if not isinstance(raw_art, Mapping) or "agent_result" not in raw_art:
            return _missing_gate(must_id, "PD-F1-002 requires artifact.agent_result and independent_verifier_result")
    elif must_id == "PD-F1-003":
        req_rep = evidence.get("required_representation")
        if type(req_rep) is not str or not req_rep.strip():
            return _missing_gate(must_id, "PD-F1-003 requires non-empty required_representation")
    elif must_id == "PD-F1-004":
        if evidence.get("adapter_adequacy_verified") is not True:
            return _missing_gate(must_id, "PD-F1-004 requires adapter_adequacy_verified=True")
        raw_art = evidence.get("artifact")
        if not isinstance(raw_art, Mapping) or "positive" not in raw_art or "negative" not in raw_art:
            return _missing_gate(must_id, "PD-F1-004 requires artifact positive and negative cases")
    elif must_id == "PD-F1-005":
        if "confirmed_artifact" not in evidence:
            return _missing_gate(must_id, "PD-F1-005 requires confirmed_artifact and structural_diff_procedure")
        proc = evidence.get("structural_diff_procedure")
        if not callable(proc) and not (
            "structural_diff_procedure" in evidence
            and proc is None
            and isinstance(evidence.get("artifact"), Mapping)
        ):
            return _missing_gate(must_id, "PD-F1-005 requires confirmed_artifact and structural_diff_procedure")
    if "artifact" in evidence:
        raw_art = evidence["artifact"]
        if not isinstance(raw_art, Mapping):
            return _missing_gate(must_id, "artifact must be a Mapping")
        art: Dict[str, Any] = dict(raw_art)
        if isinstance(art.get("artifact"), Mapping):
            art["artifact"] = dict(art["artifact"])
        conf_art = evidence.get("confirmed_artifact")
        return evaluate_f1_representation(
            art,
            independent_verifier_result=evidence.get("independent_verifier_result"),
            confirmed_artifact=dict(conf_art) if isinstance(conf_art, Mapping) else conf_art,
            structural_diff_procedure=evidence.get("structural_diff_procedure"),
            authoritative_approval=evidence.get("authoritative_approval"),
            caller_authority=ARTIFACTS_AUTH,
        )
    art = dict(evidence)
    return evaluate_f1_representation(art, caller_authority=ARTIFACTS_AUTH)


def evaluate_pd_f1_001(
    evidence: Mapping[str, Any], *, authority: Optional[str] = None
) -> GateOutput:
    out = _eval_f1_must("PD-F1-001", evidence, authority)
    if out.state == GateState.MISSING and out.must_id == "PD-F1-003" and isinstance(evidence, Mapping):
        art = evidence["artifact"] if isinstance(evidence.get("artifact"), Mapping) else evidence
        if isinstance(art, Mapping) and art.get("prose") and not art.get("contract"):
            return GateOutput(
                GateState.MISSING,
                must_id="PD-F1-001",
                detail="Descriptive prose alone cannot satisfy a mechanical representation obligation",
                failures=["MISSING[PD-F1-001]"],
                explain={"reason": "prose_only_without_mechanical_contract"},
            )
    return out


def evaluate_pd_f1_002(
    evidence: Mapping[str, Any], *, authority: Optional[str] = None
) -> GateOutput:
    return _eval_f1_must("PD-F1-002", evidence, authority)


def evaluate_pd_f1_003(
    evidence: Mapping[str, Any], *, authority: Optional[str] = None
) -> GateOutput:
    return _eval_f1_must("PD-F1-003", evidence, authority)


def evaluate_pd_f1_004(
    evidence: Mapping[str, Any], *, authority: Optional[str] = None
) -> GateOutput:
    return _eval_f1_must("PD-F1-004", evidence, authority)


def evaluate_pd_f1_005(
    evidence: Mapping[str, Any], *, authority: Optional[str] = None
) -> GateOutput:
    return _eval_f1_must("PD-F1-005", evidence, authority)


_F2_DISCRIMINATORS: Dict[str, tuple[str, ...]] = {
    "PD-F2-001": ("grammar_checked",),
    "PD-F2-002": ("finite_domain_checked",),
    "PD-F2-005": ("fragment_routing_checked",),
}


def _eval_f2_must(
    must_id: str, evidence: Mapping[str, Any], authority: Optional[str]
) -> GateOutput:
    if err := (
        _auth_fail(must_id, authority)
        or _require_mapping(must_id, evidence)
        or _reject_sibling_keys(must_id, evidence, _F2_DISCRIMINATORS)
    ):
        return err
    if must_id in _F2_DISCRIMINATORS:
        req_key = _F2_DISCRIMINATORS[must_id][0]
        if evidence.get(req_key) is not True:
            return _missing_gate(must_id, f"{must_id} requires {req_key}=True")
    if must_id == "PD-F2-007":
        if "bindings" in evidence:
            bindings = evidence["bindings"]
            resolver = evidence.get("resolver")
        else:
            bindings = evidence
            resolver = None
        if not isinstance(bindings, Mapping) or not bindings:
            return _missing_gate(must_id, "bindings Mapping required")
        ok, _, err_msg = resolve_frozen_bindings(bindings, resolver)
        if not ok:
            return _missing_gate(must_id, err_msg or "frozen binding resolution failed")
        return GateOutput(state=GateState.SATISFIED, detail="F2 frozen bindings resolved")

    if "spec" in evidence:
        spec = evidence["spec"]
        if not isinstance(spec, Mapping):
            return _missing_gate(must_id, "spec must be a Mapping")
        consumer = evidence.get("consumer")
        if not consumer or not isinstance(consumer, str):
            return _missing_gate(must_id, "consumer must be provided")
        res = evaluate_predicate_input(
            dict(spec),
            consumer=consumer,
            resolver=evidence.get("resolver"),
        )
    else:
        res = evaluate_predicate_input(dict(evidence))
    return res.gate_output


def evaluate_pd_f2_001(
    evidence: Mapping[str, Any], *, authority: Optional[str] = None
) -> GateOutput:
    return _eval_f2_must("PD-F2-001", evidence, authority)


def evaluate_pd_f2_002(
    evidence: Mapping[str, Any], *, authority: Optional[str] = None
) -> GateOutput:
    return _eval_f2_must("PD-F2-002", evidence, authority)


def evaluate_pd_f2_005(
    evidence: Mapping[str, Any], *, authority: Optional[str] = None
) -> GateOutput:
    return _eval_f2_must("PD-F2-005", evidence, authority)


def evaluate_pd_f2_007(
    evidence: Mapping[str, Any], *, authority: Optional[str] = None
) -> GateOutput:
    return _eval_f2_must("PD-F2-007", evidence, authority)


_F3_DISCRIMINATORS: Dict[str, tuple[str, ...]] = {
    "PD-F3-001": ("claim_provenance_check",),
    "PD-F3-002": ("target_binding_check",),
}


def _eval_f3_claim_must(
    must_id: str, evidence: Mapping[str, Any], authority: Optional[str]
) -> GateOutput:
    if err := (
        _auth_fail(must_id, authority)
        or _require_mapping(must_id, evidence)
        or _reject_sibling_keys(must_id, evidence, _F3_DISCRIMINATORS)
    ):
        return err
    if must_id in _F3_DISCRIMINATORS:
        req_key = _F3_DISCRIMINATORS[must_id][0]
        if evidence.get(req_key) is not True:
            return _missing_gate(must_id, f"{must_id} requires {req_key}=True")
    if "candidate" in evidence:
        raw_cand = evidence["candidate"]
        if not isinstance(raw_cand, Mapping):
            return _missing_gate(must_id, "candidate must be a Mapping")
        return evaluate_claim(
            dict(raw_cand),
            check_record_source=evidence.get("check_record_source"),
            expected_object_digest=evidence.get("expected_object_digest"),
            expected_target_digest=evidence.get("expected_target_digest"),
        )
    return evaluate_claim(dict(evidence))


def evaluate_pd_f3_001(
    evidence: Mapping[str, Any], *, authority: Optional[str] = None
) -> GateOutput:
    return _eval_f3_claim_must("PD-F3-001", evidence, authority)


def evaluate_pd_f3_002(
    evidence: Mapping[str, Any], *, authority: Optional[str] = None
) -> GateOutput:
    return _eval_f3_claim_must("PD-F3-002", evidence, authority)


def evaluate_pd_f3_003(
    evidence: Mapping[str, Any], *, authority: Optional[str] = None
) -> GateOutput:
    if err := (_auth_fail("PD-F3-003", authority) or _require_mapping("PD-F3-003", evidence)):
        return err
    if "structured_a" in evidence or "structured_b" in evidence:
        rep_a = evidence.get("structured_a")
        rep_b = evidence.get("structured_b")
    else:
        reps = evidence.get("representations")
        if not isinstance(reps, Sequence) or isinstance(reps, (str, bytes)) or len(reps) != 2:
            return _missing_gate(
                "PD-F3-003", "structured_a/structured_b or two representations required"
            )
        rep_a, rep_b = reps[0], reps[1]
    return check_structured_conflict(
        rep_a,
        rep_b,
        prose=evidence.get("prose"),
    )


def evaluate_pd_f3_004(
    evidence: Mapping[str, Any], *, authority: Optional[str] = None
) -> GateOutput:
    if err := (_auth_fail("PD-F3-004", authority) or _require_mapping("PD-F3-004", evidence)):
        return err
    canon_digest = evidence.get("canonical_structured_form_digest")
    if not canon_digest or not isinstance(canon_digest, str):
        return _missing_gate("PD-F3-004", "canonical_structured_form_digest required")
    if "confirmation_event" in evidence or "requirement_confirmation" in evidence:
        req = evidence.get("confirmation_event") or evidence.get("requirement_confirmation")
    else:
        req = evidence
    return evaluate_requirement_confirmation(
        req,
        canonical_structured_form=evidence.get("canonical_structured_form"),
        canonical_structured_form_digest=canon_digest,
    )


def evaluate_pd_f3_005(
    evidence: Mapping[str, Any], *, authority: Optional[str] = None
) -> GateOutput:
    if err := (_auth_fail("PD-F3-005", authority) or _require_mapping("PD-F3-005", evidence)):
        return err
    has_ccd = "claimed_content_digest" in evidence
    has_exp = "expected_digest" in evidence
    if has_ccd and has_exp and evidence.get("claimed_content_digest") != evidence.get("expected_digest"):
        return _missing_gate("PD-F3-005", "conflicting claimed digest keys supplied")
    digest = evidence.get("claimed_content_digest") if has_ccd else evidence.get("expected_digest")
    artifact = evidence.get("artifact") if "artifact" in evidence else evidence.get("content")
    if isinstance(artifact, Mapping):
        artifact = dict(artifact)
    return verify_content_digest(digest, artifact)


def evaluate_pd_f3_006(
    evidence: Mapping[str, Any], *, authority: Optional[str] = None
) -> GateOutput:
    if err := (_auth_fail("PD-F3-006", authority) or _require_mapping("PD-F3-006", evidence)):
        return err
    rec = evidence.get("confirmation")
    if rec is None:
        rec = evidence
    if not isinstance(rec, Mapping):
        return _missing_gate("PD-F3-006", "confirmation must be a Mapping")
    return evaluate_confirmation_admissibility(
        confirmation_surface=rec.get("confirmation_surface"),
        principal_key_accessible_to_agent=rec.get("principal_key_accessible_to_agent"),
        approval_forwarding_tool_available=rec.get("approval_forwarding_tool_available"),
        user_presence_required=rec.get("user_presence_required"),
    )


_F4_DISCRIMINATORS: Dict[str, tuple[str, ...]] = {
    "PD-F4-001": ("lane_selection_mode",),
    "PD-F4-002": ("floor_enforcement_checked",),
    "PD-F4-003": ("f1_artifact_class", "f1_required_representation", "ddl_present"),
    "PD-F4-004": ("depth", "budget_exhausted"),
    "PD-F4-005": ("replayed_profile_revision", "recorded_lane"),
}


def _eval_f4_must(
    must_id: str, evidence: Mapping[str, Any], authority: Optional[str]
) -> GateOutput:
    if err := (
        _auth_fail(must_id, authority)
        or _require_mapping(must_id, evidence)
        or _reject_sibling_keys(must_id, evidence, _F4_DISCRIMINATORS)
    ):
        return err
    if "canonical_profile_revision" in evidence:
        return _missing_gate(
            must_id,
            "Caller cannot supply canonical_profile_revision; must come from canonical profile record",
        )
    for depth_key in ("profile_derived_depth", "policy_floor"):
        if depth_key not in evidence:
            return _missing_gate(
                must_id,
                f"{must_id} requires '{depth_key}' (str or DepthLevel)",
            )
        dv = evidence.get(depth_key)
        if not isinstance(dv, (str, DepthLevel)):
            return _missing_gate(
                must_id,
                f"{must_id} '{depth_key}' must be str or DepthLevel, got {type(dv).__name__}",
            )
        dv_s = dv.value if isinstance(dv, DepthLevel) else dv.strip().upper()
        if dv_s not in {"D0", "D1", "D2", "D3", "D4", "D5"}:
            return _missing_gate(
                must_id,
                f"{must_id} '{depth_key}' has invalid depth value: {dv!r}",
            )
    if must_id == "PD-F4-001":
        if evidence.get("lane_selection_mode") != "deterministic":
            return _missing_gate(must_id, "PD-F4-001 requires lane_selection_mode='deterministic'")
    elif must_id == "PD-F4-002":
        if evidence.get("floor_enforcement_checked") is not True:
            return _missing_gate(must_id, "PD-F4-002 requires floor_enforcement_checked=True")
    elif must_id == "PD-F4-003":
        if (
            type(evidence.get("f1_artifact_class")) is not str
            or not str(evidence.get("f1_artifact_class", "")).strip()
            or type(evidence.get("f1_required_representation")) is not str
            or not str(evidence.get("f1_required_representation", "")).strip()
            or type(evidence.get("ddl_present")) is not bool
        ):
            return _missing_gate(
                must_id,
                "PD-F4-003 requires f1_artifact_class, f1_required_representation, and bool ddl_present",
            )
    elif must_id == "PD-F4-004":
        if (
            type(evidence.get("depth")) is not str
            or not str(evidence.get("depth", "")).strip()
            or type(evidence.get("budget_exhausted")) is not bool
        ):
            return _missing_gate(must_id, "PD-F4-004 requires non-empty str depth and bool budget_exhausted")
    elif must_id == "PD-F4-005":
        if (
            type(evidence.get("replayed_profile_revision")) is not int
            or type(evidence.get("recorded_lane")) is not str
            or not str(evidence.get("recorded_lane", "")).strip()
        ):
            return _missing_gate(must_id, "PD-F4-005 requires int replayed_profile_revision and recorded_lane")
    return evaluate_f4_lane_selection(
        dict(evidence),
        authority=F4_AUTH,
        canonical_profile_revision=1,
    )


def evaluate_pd_f4_001(
    evidence: Mapping[str, Any], *, authority: Optional[str] = None
) -> GateOutput:
    return _eval_f4_must("PD-F4-001", evidence, authority)


def evaluate_pd_f4_002(
    evidence: Mapping[str, Any], *, authority: Optional[str] = None
) -> GateOutput:
    return _eval_f4_must("PD-F4-002", evidence, authority)


def evaluate_pd_f4_003(
    evidence: Mapping[str, Any], *, authority: Optional[str] = None
) -> GateOutput:
    return _eval_f4_must("PD-F4-003", evidence, authority)


def evaluate_pd_f4_004(
    evidence: Mapping[str, Any], *, authority: Optional[str] = None
) -> GateOutput:
    return _eval_f4_must("PD-F4-004", evidence, authority)


def evaluate_pd_f4_005(
    evidence: Mapping[str, Any], *, authority: Optional[str] = None
) -> GateOutput:
    return _eval_f4_must("PD-F4-005", evidence, authority)


def evaluate_pd_f4_006(
    evidence: Mapping[str, Any], *, authority: Optional[str] = None
) -> GateOutput:
    if err := (_auth_fail("PD-F4-006", authority) or _require_mapping("PD-F4-006", evidence)):
        return err
    allowed_f4_6 = {"policy_floor", "profile_depth", "profile_derived_depth", "claimed_effective_depth"}
    extra = sorted(k for k in evidence if k not in allowed_f4_6)
    if extra:
        return _missing_gate("PD-F4-006", f"unexpected cross-MUST/unknown keys for PD-F4-006: {extra}")
    p_floor = evidence.get("policy_floor")
    prof_depth = evidence.get("profile_depth", evidence.get("profile_derived_depth"))
    valid_types = (str, DepthLevel)
    if not isinstance(p_floor, valid_types) or not isinstance(prof_depth, valid_types):
        return _missing_gate(
            "PD-F4-006", "policy_floor and profile_depth strings/DepthLevel required"
        )
    valid_depths = {"D0", "D1", "D2", "D3", "D4", "D5"}
    p_floor_s = p_floor.value if isinstance(p_floor, DepthLevel) else str(p_floor).strip().upper()
    prof_s = prof_depth.value if isinstance(prof_depth, DepthLevel) else str(prof_depth).strip().upper()
    if p_floor_s not in valid_depths or prof_s not in valid_depths:
        return _missing_gate(
            "PD-F4-006", f"invalid depth level: policy_floor={p_floor!r}, profile_depth={prof_depth!r}"
        )
    try:
        eff_depth, ind_floor = resolve_effective_depth(prof_s, p_floor_s)
    except Exception as exc:
        return _missing_gate("PD-F4-006", f"invalid depth: {exc}")
    claimed = evidence.get("claimed_effective_depth")
    if claimed is not None:
        try:
            claimed_val = DepthLevel(claimed).value if not isinstance(claimed, DepthLevel) else claimed.value
        except Exception:
            claimed_val = str(claimed)
        if claimed_val != eff_depth:
            return _missing_gate(
                "PD-F4-006",
                f"claimed effective depth {claimed_val} != resolved {eff_depth}",
            )
    return GateOutput(
        state=GateState.SATISFIED,
        detail="Effective depth resolved",
        explain={"effective_depth": eff_depth, "independence_floor": ind_floor},
    )


_F5_REQUIRED_KEYS = (
    "phase",
    "canonical_state_binding",
    "pinned_guidance",
    "policy_version",
    "evaluator_version",
)


_F5_DISCRIMINATORS: Dict[str, tuple[str, ...]] = {
    "PD-F5-002": ("checks",),
    "PD-F5-003": ("timeout_ms", "elapsed_ms", "budget_exhausted"),
    "PD-F5-004": ("relevant_input_digests", "pinned_evaluator_version"),
    "PD-F5-005": ("skill_added_checks", "kernel_execution_gate", "kernel_decision"),
}


def _eval_f5_must(
    must_id: str, evidence: Mapping[str, Any], authority: Optional[str]
) -> GateOutput:
    if err := (_auth_fail(must_id, authority) or _require_mapping(must_id, evidence)):
        return err
    if must_id == "PD-F5-001":
        forbidden = [k for k in ("checks", "timeout_ms", "elapsed_ms", "budget_exhausted", "relevant_input_digests", "pinned_evaluator_version", "skill_added_checks", "kernel_execution_gate", "kernel_decision") if k in evidence]
        if forbidden:
            return _missing_gate(must_id, f"unexpected cross-MUST keys for PD-F5-001: {forbidden}")
    elif must_id == "PD-F5-002":
        for bad in ("timeout_ms", "elapsed_ms", "budget_exhausted", "relevant_input_digests", "pinned_evaluator_version", "skill_added_checks", "kernel_execution_gate", "kernel_decision"):
            if bad in evidence:
                return _missing_gate(must_id, f"unexpected key '{bad}' for PD-F5-002")
        ch = evidence.get("checks")
        if not isinstance(ch, Sequence) or isinstance(ch, (str, bytes)) or not ch:
            return _missing_gate(must_id, "PD-F5-002 requires non-empty checks sequence")
    elif must_id == "PD-F5-003":
        for bad in ("checks", "relevant_input_digests", "skill_added_checks", "kernel_execution_gate", "kernel_decision"):
            if bad in evidence:
                return _missing_gate(must_id, f"unexpected key '{bad}' for PD-F5-003")
        if (
            type(evidence.get("pinned_evaluator_version")) is not str
            or not str(evidence.get("pinned_evaluator_version", "")).strip()
            or type(evidence.get("timeout_ms")) is not int
            or evidence["timeout_ms"] <= 0
            or type(evidence.get("elapsed_ms")) is not int
            or evidence["elapsed_ms"] < 0
            or type(evidence.get("budget_exhausted")) is not bool
        ):
            return _missing_gate(
                must_id,
                "PD-F5-003 requires pinned_evaluator_version, positive timeout_ms, non-negative elapsed_ms, and budget_exhausted",
            )
    elif must_id == "PD-F5-004":
        for bad in ("checks", "timeout_ms", "elapsed_ms", "budget_exhausted", "skill_added_checks", "kernel_execution_gate", "kernel_decision"):
            if bad in evidence:
                return _missing_gate(must_id, f"unexpected key '{bad}' for PD-F5-004")
        rel = evidence.get("relevant_input_digests")
        pver = evidence.get("pinned_evaluator_version")

        def _valid_td30_digest(tok: Any) -> bool:
            if type(tok) is not str:
                return False
            s = tok.strip()
            if not s or s == "0" or is_zero_digest(s):
                return False
            if s.startswith("sha256:") or len(s) == 64:
                return is_nonzero_sha256_digest_any(s, lowercase_only=True)
            return True

        if "relevant_input_digests" in evidence and (
            not isinstance(rel, Sequence)
            or isinstance(rel, (str, bytes))
            or not rel
            or any(not _valid_td30_digest(d) for d in rel)
        ):
            return _missing_gate(
                must_id,
                "PD-F5-004 relevant_input_digests must contain valid non-zero digests",
            )
        has_rel = isinstance(rel, Sequence) and not isinstance(rel, (str, bytes)) and len(rel) > 0
        has_pver = type(pver) is str and bool(pver.strip())
        if not (has_rel or has_pver):
            return _missing_gate(must_id, "PD-F5-004 requires non-empty relevant_input_digests or pinned_evaluator_version")
    elif must_id == "PD-F5-005":
        for bad in ("timeout_ms", "elapsed_ms", "budget_exhausted", "relevant_input_digests", "pinned_evaluator_version"):
            if bad in evidence:
                return _missing_gate(must_id, f"unexpected key '{bad}' for PD-F5-005")
        if not any(k in evidence for k in ("skill_added_checks", "kernel_execution_gate", "kernel_decision")):
            return _missing_gate(
                must_id,
                "PD-F5-005 requires skill_added_checks, kernel_execution_gate, or kernel_decision",
            )
    if any(k not in evidence for k in _F5_REQUIRED_KEYS):
        missing = [k for k in _F5_REQUIRED_KEYS if k not in evidence]
        return _missing_gate(must_id, f"missing F5 tuple fields: {missing}")
    for s_key in ("phase", "policy_version", "evaluator_version"):
        if type(evidence[s_key]) is not str or not evidence[s_key].strip():
            return _missing_gate(must_id, f"F5 required field '{s_key}' must be non-empty str")
    for obj_key in ("canonical_state_binding", "pinned_guidance"):
        val = evidence[obj_key]
        if not isinstance(val, (Mapping, str)) or not val or (isinstance(val, str) and (not val.strip() or val.strip().lower() in {"x", "true", "false"})):
            return _missing_gate(must_id, f"F5 required field '{obj_key}' must be non-empty Mapping or str, got {type(val).__name__}")
    if "budget_exhausted" in evidence and type(evidence["budget_exhausted"]) is not bool:
        return _missing_gate(
            must_id,
            f"Invalid type for boolean key 'budget_exhausted': expected bool, got {type(evidence['budget_exhausted']).__name__}",
        )
    for seq_key in ("checks", "skill_added_checks"):
        if seq_key in evidence and evidence[seq_key] is not None:
            seq_val = evidence[seq_key]
            if not isinstance(seq_val, Sequence) or isinstance(seq_val, (str, bytes)):
                return _missing_gate(
                    must_id,
                    f"Invalid type for sequence key '{seq_key}': expected Sequence, got {type(seq_val).__name__}",
                )
    res = evaluate_f5_gate(
        phase=evidence["phase"],
        canonical_state_binding=evidence["canonical_state_binding"],
        pinned_guidance=evidence["pinned_guidance"],
        policy_version=evidence["policy_version"],
        evaluator_version=evidence["evaluator_version"],
        evaluation_instant=evidence.get("evaluation_instant"),
        checks=evidence.get("checks"),
        relevant_input_digests=evidence.get("relevant_input_digests"),
        pinned_evaluator_version=evidence.get("pinned_evaluator_version"),
        timeout_ms=evidence.get("timeout_ms"),
        elapsed_ms=evidence.get("elapsed_ms"),
        budget_exhausted=evidence.get("budget_exhausted", False),
        kernel_decision=evidence.get("kernel_decision"),
        kernel_execution_gate=evidence.get("kernel_execution_gate"),
        skill_added_checks=evidence.get("skill_added_checks"),
        caller_authority=F5_AUTH,
    )
    if must_id == "PD-F5-005":
        # Enforce PD-F5-005 (Master L672, L684, F5-T5a/T5b/T5c): kernel decision must be an
        # explicit closed-set ALLOW; product blocks (MISSING/BLOCKED_ON_HUMAN) always propagate;
        # unreadable, missing, or conflicting kernel_decision/kernel_execution_gate fails closed.
        has_kd = "kernel_decision" in evidence
        has_kg = "kernel_execution_gate" in evidence
        c_kd = _classify_kernel_value(evidence["kernel_decision"]) if has_kd else None
        c_kg = _classify_kernel_value(evidence["kernel_execution_gate"]) if has_kg else None
        kernel_err_reason: Optional[str] = None
        if has_kd and has_kg:
            if c_kd is None or c_kg is None:
                kernel_err_reason = "unreadable_kernel_decision"
            elif c_kd != c_kg:
                kernel_err_reason = "conflicting_kernel_decisions"
        elif has_kd and c_kd is None:
            kernel_err_reason = "unreadable_kernel_decision"
        elif has_kg and c_kg is None:
            kernel_err_reason = "unreadable_kernel_decision"
        elif not has_kd and not has_kg:
            kernel_err_reason = "missing_kernel_decision"

        if res.product_gate.state is not GateState.SATISFIED:
            return res.product_gate
        if kernel_err_reason is not None or res.combined != "SATISFIED":
            combined = "MISSING[PD-F5-005]" if kernel_err_reason in ("unreadable_kernel_decision", "conflicting_kernel_decisions", "missing_kernel_decision") else res.combined
            action_res = "BLOCKED"
            explain = {"combined": combined, "action_result": action_res}
            if kernel_err_reason is not None:
                explain["reason"] = kernel_err_reason
            return GateOutput(
                state=GateState.MISSING,
                must_id="PD-F5-005",
                detail=f"F5 kernel composition blocked: {combined}",
                failures=["MISSING[PD-F5-005]"],
                explain=explain,
            )
    return res.product_gate


def evaluate_pd_f5_001(
    evidence: Mapping[str, Any], *, authority: Optional[str] = None
) -> GateOutput:
    return _eval_f5_must("PD-F5-001", evidence, authority)


def evaluate_pd_f5_002(
    evidence: Mapping[str, Any], *, authority: Optional[str] = None
) -> GateOutput:
    return _eval_f5_must("PD-F5-002", evidence, authority)


def evaluate_pd_f5_003(
    evidence: Mapping[str, Any], *, authority: Optional[str] = None
) -> GateOutput:
    return _eval_f5_must("PD-F5-003", evidence, authority)


def evaluate_pd_f5_004(
    evidence: Mapping[str, Any], *, authority: Optional[str] = None
) -> GateOutput:
    return _eval_f5_must("PD-F5-004", evidence, authority)


def evaluate_pd_f5_005(
    evidence: Mapping[str, Any], *, authority: Optional[str] = None
) -> GateOutput:
    return _eval_f5_must("PD-F5-005", evidence, authority)


_F6_DISCRIMINATORS: Dict[str, tuple[str, ...]] = {
    "PD-F6-001": ("typed_links_checked",),
    "PD-F6-002": ("orphan_detection_checked",),
    "PD-F6-003": ("link_stability_checked",),
    "PD-F6-004": ("computed_coverage_checked",),
    "PD-F6-005": ("freshness_checked",),
    "PD-F6-006": ("coverage_mode_checked",),
}


def _eval_f6_must(
    must_id: str, evidence: Mapping[str, Any], authority: Optional[str]
) -> GateOutput:
    if err := (
        _auth_fail(must_id, authority)
        or _require_mapping(must_id, evidence)
        or _reject_sibling_keys(must_id, evidence, _F6_DISCRIMINATORS)
    ):
        return err
    req_key = _F6_DISCRIMINATORS.get(must_id, (None,))[0]
    if req_key and evidence.get(req_key) is not True:
        return _missing_gate(must_id, f"{must_id} requires {req_key}=True")
    if "spec" in evidence:
        raw_spec = evidence["spec"]
        if not isinstance(raw_spec, Mapping):
            return _missing_gate(must_id, "spec must be a Mapping")
        if must_id != "PD-F6-006" and "mode" not in evidence:
            return _missing_gate(must_id, f"{must_id} requires explicit mode")
        return evaluate_f6_traceability(
            dict(raw_spec),
            resolver=evidence.get("resolver"),
            freshness_predicate=evidence.get("freshness_predicate"),
            mode=str(evidence.get("mode", "realized")),
        )
    return evaluate_f6_traceability(dict(evidence))


def evaluate_pd_f6_001(
    evidence: Mapping[str, Any], *, authority: Optional[str] = None
) -> GateOutput:
    return _eval_f6_must("PD-F6-001", evidence, authority)


def evaluate_pd_f6_002(
    evidence: Mapping[str, Any], *, authority: Optional[str] = None
) -> GateOutput:
    return _eval_f6_must("PD-F6-002", evidence, authority)


def evaluate_pd_f6_003(
    evidence: Mapping[str, Any], *, authority: Optional[str] = None
) -> GateOutput:
    return _eval_f6_must("PD-F6-003", evidence, authority)


def evaluate_pd_f6_004(
    evidence: Mapping[str, Any], *, authority: Optional[str] = None
) -> GateOutput:
    return _eval_f6_must("PD-F6-004", evidence, authority)


def evaluate_pd_f6_005(
    evidence: Mapping[str, Any], *, authority: Optional[str] = None
) -> GateOutput:
    return _eval_f6_must("PD-F6-005", evidence, authority)


def evaluate_pd_f6_006(
    evidence: Mapping[str, Any], *, authority: Optional[str] = None
) -> GateOutput:
    return _eval_f6_must("PD-F6-006", evidence, authority)


_F7_DISCRIMINATORS: Dict[str, tuple[str, ...]] = {
    "PD-F7-001": ("claim_structure_checked",),
    "PD-F7-002": ("behavioral_evidence_checked",),
    "PD-F7-003": ("dependency_resolution_checked",),
    "PD-F7-004": ("pre_delta_symbol_checked",),
    "PD-F7-005": ("claim_type_registry_checked",),
}


def _eval_f7_must(
    must_id: str, evidence: Mapping[str, Any], authority: Optional[str]
) -> GateOutput:
    if err := (
        _auth_fail(must_id, authority)
        or _require_mapping(must_id, evidence)
        or _reject_sibling_keys(must_id, evidence, _F7_DISCRIMINATORS)
    ):
        return err
    req_key = _F7_DISCRIMINATORS.get(must_id, (None,))[0]
    if req_key and evidence.get(req_key) is not True:
        return _missing_gate(must_id, f"{must_id} requires {req_key}=True")
    if "claim" in evidence:
        raw_claim = evidence["claim"]
        claim_arg: Any = dict(raw_claim) if isinstance(raw_claim, Mapping) else raw_claim
        if not isinstance(claim_arg, (ClaimRecord, Mapping, str)):
            return _missing_gate(must_id, "claim must be ClaimRecord, Mapping, or str")
        return evaluate_f7_claim(
            claim_arg,
            repo_index=evidence.get("repo_index"),
            dependency_resolver=evidence.get("dependency_resolver"),
            evidence_resolver=evidence.get("evidence_resolver"),
            obligation_resolver=evidence.get("obligation_resolver"),
        )
    return evaluate_f7_claim(dict(evidence))


def evaluate_pd_f7_001(
    evidence: Mapping[str, Any], *, authority: Optional[str] = None
) -> GateOutput:
    return _eval_f7_must("PD-F7-001", evidence, authority)


def evaluate_pd_f7_002(
    evidence: Mapping[str, Any], *, authority: Optional[str] = None
) -> GateOutput:
    return _eval_f7_must("PD-F7-002", evidence, authority)


def evaluate_pd_f7_003(
    evidence: Mapping[str, Any], *, authority: Optional[str] = None
) -> GateOutput:
    return _eval_f7_must("PD-F7-003", evidence, authority)


def evaluate_pd_f7_004(
    evidence: Mapping[str, Any], *, authority: Optional[str] = None
) -> GateOutput:
    return _eval_f7_must("PD-F7-004", evidence, authority)


def evaluate_pd_f7_005(
    evidence: Mapping[str, Any], *, authority: Optional[str] = None
) -> GateOutput:
    return _eval_f7_must("PD-F7-005", evidence, authority)


def evaluate_pd_f7_006(
    evidence: Mapping[str, Any], *, authority: Optional[str] = None
) -> GateOutput:
    """PD-F7-006 (Master L778, L799, AppF L9764-9770): delta-created symbol must resolve post-delta."""
    if err := (_auth_fail("PD-F7-006", authority) or _require_mapping("PD-F7-006", evidence)):
        return err
    if evidence.get("post_delta_claim_checked") is not True:
        return _missing_gate("PD-F7-006", "PD-F7-006 requires post_delta_claim_checked=True")
    if evidence.get("created_by_delta") is not True:
        return _missing_gate("PD-F7-006", "PD-F7-006 requires created_by_delta=True (exact bool)")
    claimed = evidence.get("claimed_symbols")
    post_delta = evidence.get("post_delta_symbols")
    if (
        not isinstance(claimed, Sequence)
        or isinstance(claimed, (str, bytes))
        or not claimed
        or not isinstance(post_delta, (set, frozenset, list, tuple))
    ):
        return _missing_gate(
            "PD-F7-006", "non-empty claimed_symbols sequence and post_delta_symbols set required"
        )
    return evaluate_pd_ch2_039_implementation_claims(
        list(claimed), set(post_delta), authority=P6_AUTH
    )


def _eval_f8_must(
    must_id: str, evidence: Mapping[str, Any], authority: Optional[str]
) -> GateOutput:
    if err := (_auth_fail(must_id, authority) or _require_mapping(must_id, evidence)):
        return err

    if must_id == "PD-F8-001":
        if "expected_digest" in evidence:
            return _missing_gate(must_id, "unexpected key 'expected_digest' for PD-F8-001")
        if any(k in evidence for k in ("items", "item_bytes", "precedence", "byte_budget", "canonical_state_binding", "anchors", "transcript_present")):
            return _missing_gate(must_id, "unexpected non-F8-001 evidence key")
        if "repeat_1_digest" in evidence and "repeat_2_digest" in evidence:
            return evaluate_f8_step_pack(dict(evidence), caller_authority=F8_AUTH)
        pack_args = evidence.get("step_pack_args")
        if not isinstance(pack_args, Mapping) or not pack_args:
            return _missing_gate(must_id, "step_pack_args Mapping required")
        try:
            pack = compile_step_pack(**dict(pack_args))
        except Exception as exc:
            return _missing_gate(must_id, f"compile_step_pack failed: {exc}")
        return GateOutput(
            state=GateState.SATISFIED,
            detail="F8 step pack compiled",
            explain={"step_pack_digest": pack.step_pack_digest},
        )

    if must_id == "PD-F8-002":
        items = evidence.get("items")
        item_bytes = evidence.get("item_bytes")
        precedence = evidence.get("precedence")
        budget = evidence.get("byte_budget")
        if (
            not isinstance(items, Sequence)
            or isinstance(items, (str, bytes))
            or not items
            or not isinstance(item_bytes, Mapping)
            or not item_bytes
            or not isinstance(precedence, Sequence)
            or isinstance(precedence, (str, bytes))
            or not precedence
            or type(budget) is not int
            or budget < 0
        ):
            return _missing_gate(
                must_id, "non-empty items, item_bytes, precedence, and int byte_budget required"
            )
        selected = truncate_context_items(items, item_bytes, precedence, budget)
        total = sum(int(item_bytes[it]) for it in selected if it in item_bytes)
        if total > budget:
            return _missing_gate(must_id, "truncated items exceeded byte budget")
        return GateOutput(
            state=GateState.SATISFIED,
            detail="F8 truncation bounded",
            explain={"selected_items": list(selected), "total_bytes": total},
        )

    if must_id == "PD-F8-003":
        binding = evidence.get("canonical_state_binding")
        anchors = evidence.get("anchors")
        if (
            not isinstance(binding, str)
            or not binding.strip()
            or not isinstance(anchors, Sequence)
            or isinstance(anchors, (str, bytes))
            or not anchors
        ):
            return _missing_gate(must_id, "canonical_state_binding and anchors required")
        if "transcript_present" not in evidence or type(evidence.get("transcript_present")) is not bool:
            return _missing_gate(must_id, "transcript_present boolean required")
        transcript_present = evidence["transcript_present"]
        res_anchors, digest = resume_step_pack(
            binding, list(anchors), transcript_present=transcript_present
        )
        if list(res_anchors) != list(anchors):
            return _missing_gate(must_id, "resumed anchors differ from canonical anchors")
        return GateOutput(
            state=GateState.SATISFIED,
            detail="F8 canonical resume valid",
            explain={"step_pack_digest": digest},
        )

    # PD-F8-004
    pack_args = evidence.get("step_pack_args")
    if not isinstance(pack_args, Mapping) or not pack_args:
        return _missing_gate(must_id, "step_pack_args Mapping required")
    try:
        pack = compile_step_pack(**dict(pack_args))
    except Exception as exc:
        return _missing_gate(must_id, f"compile_step_pack failed: {exc}")
    exp_digest = evidence.get("expected_digest")
    if exp_digest is None or not isinstance(exp_digest, str) or not exp_digest.strip():
        return _missing_gate(must_id, "expected_digest required")
    if pack.step_pack_digest != exp_digest:
        return _missing_gate(
            must_id,
            f"compiled digest {pack.step_pack_digest} != expected {exp_digest}",
        )
    return GateOutput(
        state=GateState.SATISFIED,
        detail="F8 step pack compiled",
        explain={"step_pack_digest": pack.step_pack_digest},
    )


def evaluate_pd_f8_001(
    evidence: Mapping[str, Any], *, authority: Optional[str] = None
) -> GateOutput:
    return _eval_f8_must("PD-F8-001", evidence, authority)


def evaluate_pd_f8_002(
    evidence: Mapping[str, Any], *, authority: Optional[str] = None
) -> GateOutput:
    return _eval_f8_must("PD-F8-002", evidence, authority)


def evaluate_pd_f8_003(
    evidence: Mapping[str, Any], *, authority: Optional[str] = None
) -> GateOutput:
    return _eval_f8_must("PD-F8-003", evidence, authority)


def evaluate_pd_f8_004(
    evidence: Mapping[str, Any], *, authority: Optional[str] = None
) -> GateOutput:
    return _eval_f8_must("PD-F8-004", evidence, authority)


def _eval_f9_must(
    must_id: str, evidence: Mapping[str, Any], authority: Optional[str]
) -> GateOutput:
    if err := (_auth_fail(must_id, authority) or _require_mapping(must_id, evidence)):
        return err
    if must_id == "PD-CH5-005":
        ch5_5_allowed = {"numerator", "denominator", "metric", "metric_name", "event_basis", "envelope_version"}
        if any(k not in ch5_5_allowed for k in evidence):
            return _missing_gate(must_id, "PD-CH5-005 received unsupported cross-MUST or unknown keys")
        if "numerator" not in evidence:
            return _missing_gate(must_id, "PD-CH5-005 requires numerator")
        num_v = evidence.get("numerator")
        if isinstance(num_v, bool) or not isinstance(num_v, (int, float)) or num_v < 0:
            return _missing_gate(must_id, "PD-CH5-005 numerator must be non-negative number")
        den_v = evidence.get("denominator")
        if "denominator" in evidence and den_v is not None:
            if isinstance(den_v, bool) or not isinstance(den_v, (int, float)) or den_v < 0:
                return _missing_gate(must_id, "PD-CH5-005 denominator must be non-negative number")
    elif must_id == "PD-F9-001":
        if any(k != "events" for k in evidence):
            return _missing_gate(must_id, "PD-F9-001 accepts only events sequence")
        evs = evidence.get("events")
        if not isinstance(evs, Sequence) or isinstance(evs, (str, bytes)) or not evs:
            return _missing_gate(must_id, "PD-F9-001 requires non-empty events sequence")
    elif must_id == "PD-F9-002":
        if any(k != "envelope" for k in evidence):
            return _missing_gate(must_id, "PD-F9-002 accepts only envelope")
        if "envelope" not in evidence:
            return _missing_gate(must_id, "PD-F9-002 requires envelope")
    elif must_id == "PD-F9-003":
        f9_3_keys = {
            "paired_evaluation",
            "false_completion_rate_old",
            "false_completion_rate_new",
            "false_block_rate_old",
            "false_block_rate_new",
        }
        if not f9_3_keys.issubset(evidence.keys()) or any(k not in f9_3_keys for k in evidence):
            return _missing_gate(must_id, "PD-F9-003 requires exact paired metrics fields")
    elif must_id == "PD-F9-004":
        f9_4_keys = {
            "canonical_cost",
            "canonical_time_seconds",
            "agent_reported_cost",
            "agent_reported_time_seconds",
            "expected_metric_cost",
            "expected_metric_time_seconds",
        }
        if not f9_4_keys.issubset(evidence.keys()) or any(k not in f9_4_keys for k in evidence):
            return _missing_gate(must_id, "PD-F9-004 requires exact canonical/agent cost and time fields")
        for num_k in sorted(f9_4_keys):
            v = evidence[num_k]
            if isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0:
                return _missing_gate(must_id, f"PD-F9-004 field '{num_k}' must be non-negative number")
    arg: Any
    if "envelope" in evidence:
        raw_env = evidence["envelope"]
        if isinstance(raw_env, ProductMetricEnvelope):
            arg = raw_env
        elif isinstance(raw_env, Mapping):
            try:
                arg = ProductMetricEnvelope(
                    envelope_version=raw_env.get("envelope_version", "1.0"),
                    report=dict(raw_env["report"]) if isinstance(raw_env.get("report"), Mapping) else raw_env.get("report"),  # type: ignore[arg-type]
                    event_basis=raw_env.get("event_basis", ""),
                    pair_id=raw_env.get("pair_id"),
                )
            except Exception as exc:
                return _missing_gate(must_id, f"invalid ProductMetricEnvelope: {exc}")
        else:
            return _missing_gate(must_id, "envelope must be ProductMetricEnvelope or Mapping")
    else:
        arg = dict(evidence)
    out = evaluate_f9_metric(arg, caller_authority=METRICS_AUTH)
    if out.state != GateState.SATISFIED and out.must_id is None:
        return _missing_gate(must_id, out.detail or "F9 evaluation failed")
    return out


def evaluate_pd_f9_001(
    evidence: Mapping[str, Any], *, authority: Optional[str] = None
) -> GateOutput:
    return _eval_f9_must("PD-F9-001", evidence, authority)


def evaluate_pd_f9_002(
    evidence: Mapping[str, Any], *, authority: Optional[str] = None
) -> GateOutput:
    return _eval_f9_must("PD-F9-002", evidence, authority)


def evaluate_pd_f9_003(
    evidence: Mapping[str, Any], *, authority: Optional[str] = None
) -> GateOutput:
    return _eval_f9_must("PD-F9-003", evidence, authority)


def evaluate_pd_f9_004(
    evidence: Mapping[str, Any], *, authority: Optional[str] = None
) -> GateOutput:
    return _eval_f9_must("PD-F9-004", evidence, authority)


def evaluate_pd_ch2_053(
    evidence: Mapping[str, Any],
    *,
    authority: Optional[str] = None,
) -> GateOutput:
    """PD-CH2-053 adapter: maps ReleaseEvaluationOutput from lifecycle_p3c_p8_p10 to GateOutput."""
    auth_out = _auth_fail("PD-CH2-053", authority)
    if auth_out is not None:
        return auth_out
    req_out = _require_mapping("PD-CH2-053", evidence)
    if req_out is not None:
        return req_out

    if "detail" in evidence and evidence["detail"] is not None and type(evidence["detail"]) is not str:
        return _missing_gate(
            "PD-CH2-053",
            f"Invalid type for key 'detail': expected str, got {type(evidence['detail']).__name__}",
        )

    kernel_eval = evidence.get("kernel_release_evaluation")
    if not isinstance(kernel_eval, str) or not kernel_eval.strip():
        return _missing_gate("PD-CH2-053", "kernel_release_evaluation must be a non-empty string")

    product_checks_pass = evidence.get("product_checks_pass")
    if product_checks_pass is None:
        return _missing_gate("PD-CH2-053", "product_checks_pass is required and cannot be omitted")
    if type(product_checks_pass) is not bool:
        return _missing_gate("PD-CH2-053", "product_checks_pass must be an exact boolean")

    # Master L2347: verify release policy_version & target_snapshot match when provided
    for exp_k, act_k in (
        ("expected_policy_version", "release_policy_version"),
        ("expected_target_snapshot", "release_target_snapshot"),
    ):
        if exp_k in evidence or act_k in evidence:
            exp_v = evidence.get(exp_k)
            act_v = evidence.get(act_k)
            if (
                type(exp_v) is not str
                or not exp_v.strip()
                or type(act_v) is not str
                or not act_v.strip()
                or exp_v != act_v
            ):
                return GateOutput(
                    state=GateState.MISSING,
                    must_id="PD-CH2-053",
                    detail=f"Release binding mismatch: {exp_k}={exp_v!r} vs {act_k}={act_v!r}",
                    failures=["MISSING[PD-CH2-053]"],
                    explain={"combined": "DENIED", "action_result": "BLOCKED"},
                )

    from sclass.product.lifecycle_p3c_p8_p10 import (
        QUALIFIED_EVALUATOR_BOUNDARY as P10_AUTH,
        evaluate_pd_ch2_053_p10_kernel_release_evaluation,
    )
    res = evaluate_pd_ch2_053_p10_kernel_release_evaluation(
        kernel_release_evaluation=kernel_eval,
        product_checks_pass=product_checks_pass,
        authority=P10_AUTH,
    )
    if res.status == "SATISFIED":
        return GateOutput(
            state=GateState.SATISFIED,
            must_id="PD-CH2-053",
            detail=res.detail,
        )
    explain_out: Dict[str, Any] = {}
    if res.status == "DENIED":
        explain_out = {"combined": "DENIED", "action_result": "BLOCKED"}
    return GateOutput(
        state=GateState.MISSING,
        must_id="PD-CH2-053",
        detail=res.detail,
        failures=list(res.failures) if res.failures else ["MISSING[PD-CH2-053]"],
        explain=explain_out,
    )

