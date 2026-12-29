"""P7 Verification Evidence Set phase pack (WI-220: PD-CH2-041..045, 050, PD-CH4-002).

Derives closure status strictly from canonical state (state.evidence[evidence_id]
cross-checked with state.obligations._obligations[obligation_id]) and adapter
qualification strictly from sclass.qualification.adapter_registry.
"""
from __future__ import annotations

import pathlib
from typing import Any, Mapping, Optional, Sequence, Tuple

from sclass.lifecycle.collectors.digests import is_canonical_digest
from sclass.lifecycle.phases.base import PhaseResult, aggregate_phase_state, evaluate_must
from sclass.product.gate import GateOutput, GateState
from sclass.qualification.adapter_registry import is_adapter_qualified


MUTATION_ADAPTER_AVAILABLE_PASS1 = False
DEPTHS_REQUIRING_MUTATION = frozenset({"D3", "D4", "D5"})


def _derive_canonical_closure(
    *,
    state: Optional[Any],
    evidence_id: Optional[str],
    obligation_id: Optional[str],
) -> Tuple[Optional[str], str]:
    """Derive closure status from state.evidence[evidence_id] (+ state.obligations when given)."""
    if state is None or type(evidence_id) is not str or not evidence_id:
        return None, "NONE"
    ev_map = getattr(state, "evidence", {})
    closure = ev_map.get(evidence_id) if hasattr(ev_map, "get") else None
    if closure is None:
        return None, f"state.evidence[{evidence_id}]:MISSING"
    verdict = getattr(closure, "verdict", None)
    verdict_val = verdict.value if hasattr(verdict, "value") else str(verdict)
    if verdict_val != "SATISFIED":
        return None, f"state.evidence[{evidence_id}]:{verdict_val}"
    if obligation_id is not None:
        if type(obligation_id) is not str or not obligation_id:
            return None, "state.obligations:INVALID_ID"
        obls_obj = getattr(state, "obligations", None)
        obls_map = getattr(obls_obj, "_obligations", {}) if obls_obj is not None else {}
        obl = obls_map.get(obligation_id) if hasattr(obls_map, "get") else None
        if obl is None:
            return None, f"state.obligations[{obligation_id}]:MISSING"
        st_obj = getattr(obl, "status", None)
        st_val = st_obj.value if hasattr(st_obj, "value") else str(st_obj)
        if st_val != "SATISFIED" or getattr(obl, "satisfied_by", None) != evidence_id:
            return None, f"state.obligations[{obligation_id}]:{st_val}"
        return "CLOSED", f"state.evidence[{evidence_id}]+state.obligations[{obligation_id}]"
    return "CLOSED", f"state.evidence[{evidence_id}]"


def run_p7(
    *,
    evidence_identity_bound: bool,
    current_target_bound: bool,
    current_step_bound: bool,
    adapter_name: str,
    adapter_digest: Optional[str] = None,
    category: Optional[str] = None,
    independence_level: int,
    required_floor: int,
    evidence_digest: str,
    current_code_digest: str,
    recorded_evaluation_instant: Optional[int] = None,
    evidence_recorded_at: Optional[int] = None,
    rerun_results: Sequence[str],
    rerun_cap: Optional[int] = None,
    has_execution_claim: bool,
    has_structured_results: bool,
    raw_result_digest: Optional[str],
    red_test_input_set_digest: Optional[str] = None,
    green_test_input_set_digest: Optional[str] = None,
    depth: str = "D1",
    state: Optional[Any] = None,
    evidence_id: Optional[str] = None,
    obligation_id: Optional[str] = None,
    adapter_refs: Mapping[str, Any] | None = None,
    adapter_store_path: Optional[pathlib.Path | str] = None,
    authority: object | None,
) -> PhaseResult:
    """Evaluate all 7 P7 MUSTs plus PASS-1 D3+ nonvacuity and P5/P7 TestInputSet match."""
    derived_qualified = is_adapter_qualified(
        adapter_name,
        adapter_digest=adapter_digest,
        category=category,
        store_path=adapter_store_path,
    )
    derived_closure, closure_source = _derive_canonical_closure(
        state=state,
        evidence_id=evidence_id,
        obligation_id=obligation_id,
    )
    derived_agent_asserts = False
    checks: list[Tuple[str, Mapping[str, Any]]] = [
        ("PD-CH2-041", {
            "evidence_identity_bound": evidence_identity_bound,
            "current_target_bound": current_target_bound,
            "current_step_bound": current_step_bound,
        }),
        ("PD-CH2-042", {
            "adapter_name": adapter_name,
            "is_f10_qualified": derived_qualified,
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
            "recorded_evaluation_instant": recorded_evaluation_instant,
            "evidence_recorded_at": evidence_recorded_at,
        }),
        ("PD-CH2-050", (
            {"rerun_results": rerun_results, "rerun_cap": rerun_cap}
            if rerun_cap is not None
            else {"rerun_results": rerun_results}
        )),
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
    # SD-17: enforce canonical non-zero raw_result_digest at P7 boundary when has_execution_claim is True
    if has_execution_claim is True and not is_canonical_digest(raw_result_digest):
        outputs = [
            (
                mid,
                GateOutput(
                    state=GateState.MISSING,
                    must_id="PD-CH4-002",
                    detail="P7 boundary requires canonical non-zero sha256 raw_result_digest when has_execution_claim=True",
                    failures=["MISSING[PD-CH4-002]"],
                )
                if mid == "PD-CH4-002"
                else out,
            )
            for mid, out in outputs
        ]
    # SD-10: construct Master F5 GateOutput projection and P9/P10 aggregation feeds for PD-CH2-045
    pre_state = aggregate_phase_state(outputs)
    pre_failures = [
        f"{out.state.value}[{mid}]" for mid, out in outputs if out.state is not GateState.SATISFIED
    ]
    f5_task_gate_output: Mapping[str, Any] = {
        "state": pre_state.value,
        "failures": pre_failures,
        "explain": {
            "blocked": [mid for mid, out in outputs if out.state is GateState.BLOCKED_ON_HUMAN],
            "closure_source": closure_source,
        },
    }
    ev_045: Mapping[str, Any] = {
        "kernel_closure_result": derived_closure,
        "agent_asserts_closure": derived_agent_asserts,
        "task_gate_output": f5_task_gate_output,
        "aggregation_destinations": ("P9", "P10"),
    }
    if "PD-CH2-045" in refs:
        ev_045 = {**ev_045, "adapter_ref": refs["PD-CH2-045"]}
    out_045 = evaluate_must("PD-CH2-045", ev_045, authority=authority)
    # Insert in canonical order before PD-CH2-050
    reordered: list[Tuple[str, GateOutput]] = []
    inserted = False
    for mid, out in outputs:
        if not inserted and mid == "PD-CH2-050":
            reordered.append(("PD-CH2-045", out_045))
            inserted = True
        reordered.append((mid, out))
    if not inserted:
        reordered.append(("PD-CH2-045", out_045))
    outputs = reordered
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
            "adapter_qualified": derived_qualified,
            "closure_source": closure_source,
        },
    )
