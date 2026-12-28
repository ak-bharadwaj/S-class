"""P6 Scoped Implementation phase pack (WI-220: PD-CH2-037, 038, 039, 040, 048)."""
from __future__ import annotations

from typing import Any, Mapping, Optional, Sequence, Set, Tuple

from sclass.lifecycle.phases.base import PhaseResult, aggregate_phase_state, evaluate_must
from sclass.product.gate import GateOutput


def run_p6(
    *,
    has_execution_gate_auth: bool,
    task_id: str,
    scope: str,
    target: str,
    is_out_of_scope: Optional[bool],
    delta_files: Sequence[str],
    declared_scope: Set[str],
    claimed_symbols: Sequence[str],
    post_delta_symbols: Set[str],
    has_kernel_receipt: bool,
    kernel_receipt_digest: Optional[str],
    kernel_denied: Optional[bool] = None,
    p6_tests_frozen_invoked: bool,
    p6_modifies_test_input_set: bool = False,
    adapter_refs: Mapping[str, Any] | None = None,
    authority: object | None,
) -> PhaseResult:
    """Evaluate all 5 P6 MUSTs strictly through registry.evaluate."""
    checks: list[Tuple[str, Mapping[str, Any]]] = [
        ("PD-CH2-037", {
            "has_execution_gate_auth": has_execution_gate_auth,
            "task_id": task_id,
            "scope": scope,
            "target": target,
        }),
        ("PD-CH2-038", {
            "is_out_of_scope": is_out_of_scope,
            "delta_files": delta_files,
            "declared_scope": declared_scope,
        }),
        ("PD-CH2-039", {
            "claimed_symbols": claimed_symbols,
            "post_delta_symbols": post_delta_symbols,
        }),
        ("PD-CH2-040", {
            "has_kernel_receipt": has_kernel_receipt,
            "kernel_receipt_digest": kernel_receipt_digest,
            "kernel_denied": kernel_denied,
        }),
        ("PD-CH2-048", {
            "p6_tests_frozen_invoked": p6_tests_frozen_invoked,
            "p6_modifies_test_input_set": p6_modifies_test_input_set,
        }),
    ]
    refs = adapter_refs or {}
    outputs: list[Tuple[str, GateOutput]] = [
        (mid, evaluate_must(mid, ({**ev, "adapter_ref": refs[mid]} if mid in refs else ev), authority=authority))
        for mid, ev in checks
    ]
    return PhaseResult(
        phase="P6",
        state=aggregate_phase_state(outputs),
        gate_outputs=tuple(outputs),
        artifacts={
            "task_id": task_id,
            "delta_files": tuple(delta_files),
            "kernel_receipt_digest": kernel_receipt_digest,
        },
    )
