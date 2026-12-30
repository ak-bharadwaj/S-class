"""P6 Scoped Implementation phase pack (WI-220: PD-CH2-037, 038, 039, 040, 048).

Derives kernel receipt and denial strictly from a real ExecutionOutcome
(cp.execute_authorized_work) or a canonical VerifiedWorkspaceDelta in state.verified_deltas.
Invokes PD-CH4-010 through registry.evaluate for PD-CH2-048 when TestInputSet paths are supplied.
"""
from __future__ import annotations

from typing import Any, Mapping, Optional, Sequence, Set, Tuple

from sclass.lifecycle.phases.base import PhaseResult, aggregate_phase_state, evaluate_must
from sclass.product.gate import GateOutput


from sclass.lifecycle.kernel_view import derive_kernel_receipt as _derive_kernel_receipt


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
    p6_tests_frozen_invoked: Optional[bool] = None,
    p6_modifies_test_input_set: Optional[bool] = None,
    test_input_paths: Optional[Sequence[str]] = None,
    frozen_test_input_set_digest: Optional[str] = None,
    post_impl_test_input_set_digest: Optional[str] = None,
    environment_digest_match: Optional[bool] = None,
    test_is_green: Optional[bool] = None,
    execution_outcome: Optional[Any] = None,
    state: Optional[Any] = None,
    delta_id: Optional[str] = None,
    adapter_refs: Mapping[str, Any] | None = None,
    authority: object | None,
) -> PhaseResult:
    """Evaluate all 5 P6 MUSTs strictly through registry.evaluate."""
    has_receipt, receipt_digest, denied, receipt_source = _derive_kernel_receipt(
        execution_outcome=execution_outcome,
        state=state,
        delta_id=delta_id,
    )
    pd_ch4_010_out: Optional[GateOutput] = None
    if test_input_paths is not None:
        manifest_unchanged = (
            type(frozen_test_input_set_digest) is str
            and frozen_test_input_set_digest != ""
            and frozen_test_input_set_digest == post_impl_test_input_set_digest
        )
        ev_010: Mapping[str, Any] = {
            "implementation_write_paths": list(delta_files),
            "test_input_paths": list(test_input_paths),
            "manifest_unchanged": manifest_unchanged,
            "environment_digest_match": environment_digest_match,
            "test_is_green": test_is_green,
        }
        pd_ch4_010_out = evaluate_must("PD-CH4-010", ev_010, authority=authority)
        eff_frozen_invoked = True
        eff_modifies_tests = bool(set(delta_files) & set(test_input_paths)) or (not manifest_unchanged)
    else:
        eff_frozen_invoked = bool(p6_tests_frozen_invoked)
        eff_modifies_tests = bool(p6_modifies_test_input_set)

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
            "has_kernel_receipt": has_receipt,
            "kernel_receipt_digest": receipt_digest,
            "kernel_denied": denied,
        }),
        ("PD-CH2-048", {
            "p6_tests_frozen_invoked": eff_frozen_invoked,
            "p6_modifies_test_input_set": eff_modifies_tests,
        }),
    ]
    refs = adapter_refs or {}
    outputs: list[Tuple[str, GateOutput]] = [
        (mid, evaluate_must(mid, ({**ev, "adapter_ref": refs[mid]} if mid in refs else ev), authority=authority))
        for mid, ev in checks
    ]
    artifacts: dict[str, Any] = {
        "task_id": task_id,
        "delta_files": tuple(delta_files),
        "kernel_receipt_digest": receipt_digest,
        "kernel_denied": denied,
        "receipt_source": receipt_source,
        "p6_tests_frozen_invoked": eff_frozen_invoked,
        "p6_modifies_test_input_set": eff_modifies_tests,
    }
    if pd_ch4_010_out is not None:
        artifacts["pd_ch4_010_output"] = pd_ch4_010_out
    return PhaseResult(
        phase="P6",
        state=aggregate_phase_state(outputs),
        gate_outputs=tuple(outputs),
        artifacts=artifacts,
    )
