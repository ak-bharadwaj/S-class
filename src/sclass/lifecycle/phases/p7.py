"""P7 Verification Evidence Set phase pack (WI-220: PD-CH2-041..045, 050, PD-CH4-002)."""
from __future__ import annotations

from typing import Any, Collection, Mapping, Optional, Sequence, Tuple

from sclass.lifecycle.phases.base import PhaseResult, aggregate_phase_state, evaluate_must
from sclass.product.gate import GateOutput, GateState


MUTATION_ADAPTER_AVAILABLE_PASS1 = False
DEPTHS_REQUIRING_MUTATION = frozenset({"D3", "D4", "D5"})


def run_p7(
    *,
    evidence_identity_bound: bool,
    current_target_bound: bool,
    current_step_bound: bool,
    adapter_name: str,
    is_f10_qualified: bool,
    qualified_adapters: Optional[Collection[str]] = None,
    adapter_digest: Optional[str] = None,
    category: Optional[str] = None,
    independence_level: int,
    required_floor: int,
    evidence_digest: str,
    current_code_digest: str,
    is_stale: bool = False,
    kernel_closure_result: Optional[str],
    agent_asserts_closure: Optional[bool] = None,
    rerun_results: Sequence[str],
    has_execution_claim: bool,
    has_structured_results: bool,
    raw_result_digest: Optional[str],
    red_test_input_set_digest: Optional[str] = None,
    green_test_input_set_digest: Optional[str] = None,
    depth: str = "D1",
    adapter_refs: Mapping[str, Any] | None = None,
    authority: object | None,
) -> PhaseResult:
    """Evaluate all 7 P7 MUSTs plus PASS-1 D3+ nonvacuity and P5/P7 TestInputSet match."""
    checks: list[Tuple[str, Mapping[str, Any]]] = [
        ("PD-CH2-041", {
            "evidence_identity_bound": evidence_identity_bound,
            "current_target_bound": current_target_bound,
            "current_step_bound": current_step_bound,
        }),
        ("PD-CH2-042", {
            "adapter_name": adapter_name,
            "is_f10_qualified": is_f10_qualified,
            "qualified_adapters": qualified_adapters,
            "adapter_digest": adapter_digest,
            "category": category,
            "phase": "P7",
        }),
        ("PD-CH2-043", {
            "independence_level": independence_level,
            "required_floor": required_floor,
        }),
        ("PD-CH2-044", {
            "evidence_digest": evidence_digest,
            "current_code_digest": current_code_digest,
            "is_stale": is_stale,
        }),
        ("PD-CH2-045", {
            "kernel_closure_result": kernel_closure_result,
            "agent_asserts_closure": agent_asserts_closure,
        }),
        ("PD-CH2-050", {
            "rerun_results": rerun_results,
        }),
        ("PD-CH4-002", {
            "has_execution_claim": has_execution_claim,
            "has_structured_results": has_structured_results,
            "raw_result_digest": raw_result_digest,
        }),
    ]
    refs = adapter_refs or {}
    outputs: list[Tuple[str, GateOutput]] = [
        (mid, evaluate_must(mid, ({**ev, "adapter_ref": refs[mid]} if mid in refs else ev), authority=authority))
        for mid, ev in checks
    ]
    # P7-TEST-MATCH: green must bind the exact same TestInputSet digest as P5 red when provided
    test_match_ok = True
    if red_test_input_set_digest is not None or green_test_input_set_digest is not None:
        test_match_ok = (
            type(red_test_input_set_digest) is str
            and type(green_test_input_set_digest) is str
            and red_test_input_set_digest == green_test_input_set_digest
            and red_test_input_set_digest != ""
        )
    # P7-NONVACUITY: PASS 1 has no mutation adapter -> D3+ returns MISSING
    nonvacuity_ok = not (depth in DEPTHS_REQUIRING_MUTATION and not MUTATION_ADAPTER_AVAILABLE_PASS1)
    agg = aggregate_phase_state(outputs)
    if (not test_match_ok or not nonvacuity_ok) and agg is GateState.SATISFIED:
        agg = GateState.MISSING
    return PhaseResult(
        phase="P7",
        state=agg,
        gate_outputs=tuple(outputs),
        artifacts={
            "depth": depth,
            "test_input_set_match": test_match_ok,
            "nonvacuity_ok": nonvacuity_ok,
            "raw_result_digest": raw_result_digest,
        },
    )
