"""P5 Test Design & Red Run phase pack (WI-220: PD-CH2-033, 034, 035, 036, 046, 047).

Derives adapter F10 qualification directly from sclass.qualification.adapter_registry
(never from caller-supplied is_f10_qualified/adapter_qualified booleans).
"""
from __future__ import annotations

import pathlib
from typing import Any, Mapping, Optional, Tuple

from sclass.lifecycle.phases.base import PhaseResult, aggregate_phase_state, evaluate_must
from sclass.product.gate import GateOutput
from sclass.qualification.adapter_registry import is_adapter_qualified


def is_valid_junit_red(junit_summary: Mapping[str, Any], *, expected_test_id: str) -> bool:
    """Return True only when structured JUnit output shows an assertion failure on expected_test_id.

    Errors (import/collection errors), timeouts, skips, and passing runs are NOT valid red.
    """
    if type(expected_test_id) is not str or not expected_test_id.strip():
        return False
    if junit_summary.get("errors", 0) != 0:
        return False
    if junit_summary.get("timeout", False) is not False:
        return False
    if junit_summary.get("skipped", 0) != 0:
        return False
    failed_ids = junit_summary.get("failed_test_ids", ())
    if not isinstance(failed_ids, (list, tuple)):
        return False
    return expected_test_id in failed_ids


def run_p5(
    *,
    test_delta_seq: int,
    impl_delta_seq: int,
    run_failed_designed_test: bool,
    failure_class: str,
    designed_class: str,
    harness_error: Optional[bool] = None,
    skipped_or_xfail: Optional[bool] = None,
    timeout: Optional[bool] = None,
    unstable_flaky: Optional[bool] = None,
    is_executable_f1_f2: bool,
    finite_domain: bool,
    is_prose_only: Optional[bool] = None,
    adapter_name: str,
    adapter_digest: Optional[str] = None,
    category: Optional[str] = None,
    primary_test_digest: Optional[str],
    bound_test_input_set: Mapping[str, str],
    adapter_structured_result: Mapping[str, Any],
    designed_test_tuple: Tuple[str, str],
    agent_assertion_used: Optional[bool] = None,
    adapter_refs: Mapping[str, Any] | None = None,
    adapter_store_path: Optional[pathlib.Path | str] = None,
    authority: object | None,
) -> PhaseResult:
    """Evaluate all 6 P5 MUSTs strictly through registry.evaluate.

    Qualification is derived from adapter_registry.is_adapter_qualified (tracked
    qualified_adapters.json by default), never from a caller boolean.
    """
    derived_qualified = is_adapter_qualified(
        adapter_name,
        adapter_digest=adapter_digest,
        category=category,
        store_path=adapter_store_path,
    )
    checks: list[Tuple[str, Mapping[str, Any]]] = [
        ("PD-CH2-033", {
            "test_delta_seq": test_delta_seq,
            "impl_delta_seq": impl_delta_seq,
        }),
        ("PD-CH2-034", {
            "adapter_qualified": derived_qualified,
            "run_failed_designed_test": run_failed_designed_test,
            "failure_class": failure_class,
            "designed_class": designed_class,
            "harness_error": harness_error,
            "skipped_or_xfail": skipped_or_xfail,
            "timeout": timeout,
            "unstable_flaky": unstable_flaky,
        }),
        ("PD-CH2-035", {
            "is_executable_f1_f2": is_executable_f1_f2,
            "finite_domain": finite_domain,
            "is_prose_only": is_prose_only,
        }),
        ("PD-CH2-036", {
            "adapter_name": adapter_name,
            "adapter_digest": adapter_digest,
            "category": category,
            "is_f10_qualified": derived_qualified,
            "phase": "P5",
        }),
        ("PD-CH2-046", {
            "primary_test_digest": primary_test_digest,
            "bound_test_input_set": bound_test_input_set,
        }),
        ("PD-CH2-047", {
            "adapter_structured_result": adapter_structured_result,
            "designed_test_tuple": designed_test_tuple,
            "agent_assertion_used": agent_assertion_used,
        }),
    ]
    refs = adapter_refs or {}
    outputs: list[Tuple[str, GateOutput]] = [
        (mid, evaluate_must(mid, ({**ev, "adapter_ref": refs[mid]} if mid in refs else ev), authority=authority))
        for mid, ev in checks
    ]
    return PhaseResult(
        phase="P5",
        state=aggregate_phase_state(outputs),
        gate_outputs=tuple(outputs),
        artifacts={
            "primary_test_digest": primary_test_digest,
            "adapter_name": adapter_name,
            "adapter_qualified": derived_qualified,
            "test_delta_seq": test_delta_seq,
            "impl_delta_seq": impl_delta_seq,
        },
    )
