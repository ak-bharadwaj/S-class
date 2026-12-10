"""Unified producer bindings mapping all 15 Block 5 MUST IDs to real Guidance/Wire implementations."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Dict, Mapping, Sequence, Tuple

import sclass_semantics_v6_0_1 as S

from sclass.guidance.developer_actions import (
    DeveloperActionService,
    IDEFallbackMatrix,
    IDEHostCapabilityDeclaration,
    NotificationProjector,
)
from sclass.guidance.steppack import (
    GuidanceResource,
    GuidanceResourceRegistry,
    QuestionBatchTracker,
    evaluate_clarification_authorized_outcome_from_state,
    evaluate_clarification_scope_from_state,
    evaluate_work_type_projection_from_state,
    project_proportional_ceremony,
    resume_canonical_step_pack,
)
from sclass.guidance.wire_producers import (
    evaluate_wire_envelope_must,
    evaluate_wire_idempotency_must,
    evaluate_wire_session_bindings_must,
)
from sclass.product.gate import GateOutput, GateState
from sclass.product.registry import RegistryAuthority, evaluate

__all__ = [
    "BLOCK5_MUST_IDS",
    "BLOCK5_MUST_PRODUCERS",
    "Block5ProducerBinding",
    "produce_pd_ch2_060",
    "produce_pd_ch2_063",
    "produce_pd_ch3_003",
    "produce_pd_ch3_007",
    "produce_pd_ch3_009",
    "produce_pd_ch3_012",
    "produce_pd_ch3_018",
    "produce_pd_ch4_007",
    "produce_pd_ch7_008",
    "produce_pd_ch7_009",
    "produce_pd_ch7_011",
    "produce_pd_ch7_012",
    "produce_pd_ch7_013",
    "produce_pd_ch7_014",
    "produce_pd_ch7_016",
]

BLOCK5_MUST_IDS: Tuple[str, ...] = (
    "PD-CH7-009",
    "PD-CH7-012",
    "PD-CH7-016",
    "PD-CH2-060",
    "PD-CH2-063",
    "PD-CH3-003",
    "PD-CH3-007",
    "PD-CH3-009",
    "PD-CH3-012",
    "PD-CH3-018",
    "PD-CH4-007",
    "PD-CH7-008",
    "PD-CH7-011",
    "PD-CH7-013",
    "PD-CH7-014",
)


@dataclass(frozen=True)
class Block5ProducerBinding:
    """Registry-traceable binding from a Block 5 MUST ID to its real producer callable."""

    must_id: str
    wi: str
    producer_module: str
    producer_name: str
    producer_callable: Callable[..., GateOutput]


def produce_pd_ch7_009(**kwargs: Any) -> GateOutput:
    return evaluate_wire_idempotency_must(**kwargs)


def produce_pd_ch7_012(**kwargs: Any) -> GateOutput:
    return evaluate_wire_session_bindings_must(**kwargs)


def produce_pd_ch7_016(**kwargs: Any) -> GateOutput:
    return evaluate_wire_envelope_must(**kwargs)


def produce_pd_ch2_060(
    *,
    lane_inputs: Mapping[str, Any],
    defect_origin_phase: str,
    replay_start_phase: str,
    registry_authority: RegistryAuthority,
) -> GateOutput:
    _lane, _phases, g060, _g009 = project_proportional_ceremony(
        lane_inputs=lane_inputs,
        defect_origin_phase=defect_origin_phase,
        replay_start_phase=replay_start_phase,
        registry_authority=registry_authority,
    )
    assert g060 is not None
    return g060


def produce_pd_ch3_009(
    *,
    lane_inputs: Mapping[str, Any],
    contract_tests_present: bool,
    registry_authority: RegistryAuthority,
) -> GateOutput:
    _lane, _phases, _g060, g009 = project_proportional_ceremony(
        lane_inputs=lane_inputs,
        contract_tests_present=contract_tests_present,
        registry_authority=registry_authority,
    )
    assert g009 is not None
    return g009


def produce_pd_ch2_063(
    *,
    question_budget: int,
    non_blocking_count: int,
    blocking_question_ids: Sequence[str] = (),
    treated_as_complete: bool = False,
    registry_authority: RegistryAuthority,
) -> GateOutput:
    tracker = QuestionBatchTracker(question_budget=question_budget)
    res = tracker.submit_batch(
        non_blocking_count=non_blocking_count,
        blocking_question_ids=blocking_question_ids,
        treated_as_complete=treated_as_complete,
        registry_authority=registry_authority,
    )
    g = res["pd_ch2_063"]
    assert g is not None
    return g


def produce_pd_ch3_012(
    *,
    question_budget: int,
    non_blocking_count: int,
    blocking_question_ids: Sequence[str] = (),
    interruption_budget_attested: bool = True,
    registry_authority: RegistryAuthority,
) -> GateOutput:
    if not interruption_budget_attested:
        return evaluate(
            "PD-CH3-012",
            {
                "human_decision_required": bool(blocking_question_ids),
                "decision_suppressed_by_cap": False,
                "interruption_budget_exceeded": None,
            },
            authority=registry_authority,
        )
    tracker = QuestionBatchTracker(question_budget=question_budget)
    res = tracker.submit_batch(
        non_blocking_count=non_blocking_count,
        blocking_question_ids=blocking_question_ids,
        treated_as_complete=False,
        registry_authority=registry_authority,
    )
    g = res["pd_ch3_012"]
    assert g is not None
    return g


def produce_pd_ch3_003(**kwargs: Any) -> GateOutput:
    return evaluate_clarification_scope_from_state(**kwargs)


def produce_pd_ch3_007(**kwargs: Any) -> GateOutput:
    return evaluate_work_type_projection_from_state(**kwargs)


def produce_pd_ch3_018(**kwargs: Any) -> GateOutput:
    return evaluate_clarification_authorized_outcome_from_state(**kwargs)


def produce_pd_ch4_007(
    *,
    pinned_guidance_digests: Sequence[str],
    registry_authority: RegistryAuthority,
    **resume_kwargs: Any,
) -> GateOutput:
    res, ok = resume_canonical_step_pack(**resume_kwargs)
    verdict = evaluate(
        "PD-CH4-007",
        {
            "canonical_anchors_present": bool(ok),
            "pinned_guidance_digests": list(pinned_guidance_digests),
            "step_pack_digest": res.step_pack_digest or "",
            "transcript_only_authority": bool(resume_kwargs.get("transcript_only_authority", False)),
        },
        authority=registry_authority,
    )
    if verdict.state != GateState.SATISFIED:
        if not ok and res.reason_code:
            return GateOutput(
                state=verdict.state,
                must_id=verdict.must_id,
                detail=f"{res.reason_code}: {res.detail}",
            )
        if not pinned_guidance_digests:
            return GateOutput(
                state=verdict.state,
                must_id=verdict.must_id,
                detail=f"EMPTY_PINNED_GUIDANCE_DIGESTS: pinned_guidance_digests must be non-empty ({verdict.detail})",
            )
    return verdict


def produce_pd_ch7_008(
    *,
    resource: GuidanceResource,
    registry_authority: RegistryAuthority,
) -> GateOutput:
    return GuidanceResourceRegistry().register(resource, registry_authority=registry_authority)


def produce_pd_ch7_011(
    *,
    declaration: IDEHostCapabilityDeclaration,
    registry_authority: RegistryAuthority,
) -> GateOutput:
    return IDEFallbackMatrix.resolve(declaration, registry_authority=registry_authority).verdict


def produce_pd_ch7_013(
    *,
    service: DeveloperActionService,
    action: str,
    principal_id: str,
    command: S.Command,
    registry_authority: RegistryAuthority,
) -> GateOutput:
    fn = getattr(service, action)
    outcome = fn(principal_id=principal_id, command=command, registry_authority=registry_authority)
    assert outcome.pd_ch7_013 is not None
    return outcome.pd_ch7_013


def produce_pd_ch7_014(
    *,
    gate_projections: Sequence[Tuple[str, str, GateOutput]],
    binding_digest: str,
    model_text_source: bool = False,
    implies_approval_on_model_message: bool = False,
    registry_authority: RegistryAuthority,
) -> GateOutput:
    _raw, _dig, verdict = NotificationProjector.project(
        gate_projections,
        binding_digest=binding_digest,
        model_text_source=model_text_source,
        implies_approval_on_model_message=implies_approval_on_model_message,
        registry_authority=registry_authority,
    )
    return verdict


BLOCK5_MUST_PRODUCERS: Mapping[str, Block5ProducerBinding] = {
    "PD-CH7-009": Block5ProducerBinding("PD-CH7-009", "WI-121", "sclass.mcp.wire.producers", "evaluate_wire_idempotency_must", produce_pd_ch7_009),
    "PD-CH7-012": Block5ProducerBinding("PD-CH7-012", "WI-121", "sclass.mcp.wire.producers", "evaluate_wire_session_bindings_must", produce_pd_ch7_012),
    "PD-CH7-016": Block5ProducerBinding("PD-CH7-016", "WI-121", "sclass.mcp.wire.producers", "evaluate_wire_envelope_must", produce_pd_ch7_016),
    "PD-CH2-060": Block5ProducerBinding("PD-CH2-060", "WI-122", "sclass.guidance.steppack", "project_proportional_ceremony", produce_pd_ch2_060),
    "PD-CH2-063": Block5ProducerBinding("PD-CH2-063", "WI-122", "sclass.guidance.steppack", "QuestionBatchTracker.submit_batch", produce_pd_ch2_063),
    "PD-CH3-003": Block5ProducerBinding("PD-CH3-003", "WI-122", "sclass.guidance.steppack", "evaluate_clarification_scope_from_state", produce_pd_ch3_003),
    "PD-CH3-007": Block5ProducerBinding("PD-CH3-007", "WI-122", "sclass.guidance.steppack", "evaluate_work_type_projection_from_state", produce_pd_ch3_007),
    "PD-CH3-009": Block5ProducerBinding("PD-CH3-009", "WI-122", "sclass.guidance.steppack", "project_proportional_ceremony", produce_pd_ch3_009),
    "PD-CH3-012": Block5ProducerBinding("PD-CH3-012", "WI-122", "sclass.guidance.steppack", "QuestionBatchTracker.submit_batch", produce_pd_ch3_012),
    "PD-CH3-018": Block5ProducerBinding("PD-CH3-018", "WI-122", "sclass.guidance.steppack", "evaluate_clarification_authorized_outcome_from_state", produce_pd_ch3_018),
    "PD-CH4-007": Block5ProducerBinding("PD-CH4-007", "WI-122", "sclass.guidance.steppack", "resume_canonical_step_pack", produce_pd_ch4_007),
    "PD-CH7-008": Block5ProducerBinding("PD-CH7-008", "WI-122", "sclass.guidance.steppack", "GuidanceResourceRegistry.register", produce_pd_ch7_008),
    "PD-CH7-011": Block5ProducerBinding("PD-CH7-011", "WI-123", "sclass.guidance.developer_actions", "IDEFallbackMatrix.resolve", produce_pd_ch7_011),
    "PD-CH7-013": Block5ProducerBinding("PD-CH7-013", "WI-123", "sclass.guidance.developer_actions", "DeveloperActionService", produce_pd_ch7_013),
    "PD-CH7-014": Block5ProducerBinding("PD-CH7-014", "WI-123", "sclass.guidance.developer_actions", "NotificationProjector.project", produce_pd_ch7_014),
}
