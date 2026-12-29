"""Authoritative Lifecycle P5 Test-First & Red Execution Engine for S-Class Product Layer.

Implements normative requirements for Chapter 2 Phase P5 Test Construction & Red Run Governance:
- PD-CH2-033: Test canonical delta MUST precede implementation delta by canonical delta sequence.
- PD-CH2-034: Red run MUST come from qualified adapter and fail designed test for designed assertion class.
- PD-CH2-035: Executable specifications MUST satisfy F1/F2 representation and finite-domain constraints.
- PD-CH2-036: Required test adapters MUST be qualified under F10.
- PD-CH2-046: Primary test digest MUST be present in complete TestInputSet before authorizing red run.
- PD-CH2-047: Red classification MUST use adapter structured result and designed test/reason tuple, never agent assertions.
"""
from __future__ import annotations

from typing import Any, Collection, Dict, List, Mapping, Optional, Sequence, Set, Tuple

from sclass.product.gate import GateOutput, GateState, require_bool_field

from sclass.config.canonical import QUALIFIED_EVALUATOR_BOUNDARY

__all__ = [
    "QUALIFIED_EVALUATOR_BOUNDARY",
    "evaluate_pd_ch2_033_delta_sequence",
    "evaluate_pd_ch2_034_red_run_validity",
    "evaluate_pd_ch2_035_executable_spec_constraints",
    "evaluate_pd_ch2_036_adapter_qualification",
    "evaluate_pd_ch2_046_test_input_set_binding",
    "evaluate_pd_ch2_047_red_classification_source",
    "evaluate_p5_gate",
]


def evaluate_pd_ch2_033_delta_sequence(
    test_delta_seq: int,
    impl_delta_seq: int,
    *,
    authority: Optional[str] = None,
) -> GateOutput:
    """PD-CH2-033 (Master L1996): Test-carrying canonical delta MUST precede implementation delta by exact int sequence."""
    if authority != QUALIFIED_EVALUATOR_BOUNDARY:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-033",
            detail="Caller lacks qualified evaluator authority",
        )

    if type(test_delta_seq) is not int or type(impl_delta_seq) is not int:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-033",
            detail="test_delta_seq and impl_delta_seq must be exact ints",
        )

    if test_delta_seq < 0 or impl_delta_seq < 0:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-033",
            detail="test_delta_seq and impl_delta_seq must be non-negative ints",
        )

    if impl_delta_seq <= test_delta_seq:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-033",
            detail=f"Implementation delta seq ({impl_delta_seq}) ordered before or at test delta seq ({test_delta_seq})",
        )

    return GateOutput(
        state=GateState.SATISFIED,
        detail=f"Test-first ordering preserved: test delta ({test_delta_seq}) strictly precedes impl delta ({impl_delta_seq})",
    )


def evaluate_pd_ch2_034_red_run_validity(
    adapter_qualified: bool,
    run_failed_designed_test: bool,
    failure_class: str,
    designed_class: str,
    harness_error: Optional[bool] = None,
    skipped_or_xfail: Optional[bool] = None,
    timeout: Optional[bool] = None,
    unstable_flaky: Optional[bool] = None,
    *,
    authority: Optional[str] = None,
) -> GateOutput:
    """PD-CH2-034: Valid red run from qualified adapter failing designed test."""
    if authority != QUALIFIED_EVALUATOR_BOUNDARY:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-034",
            detail="Caller lacks qualified evaluator authority",
        )

    if err := (
        require_bool_field("PD-CH2-034", "adapter_qualified", adapter_qualified)
        or require_bool_field("PD-CH2-034", "run_failed_designed_test", run_failed_designed_test)
    ):
        return err

    if not adapter_qualified:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-034",
            detail="Red run did not come from a qualified adapter",
        )

    if not run_failed_designed_test:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-034",
            detail="Red run did not fail the designed test",
        )

    if (
        type(failure_class) is not str
        or not failure_class.strip()
        or type(designed_class) is not str
        or not designed_class.strip()
    ):
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-034",
            detail="failure_class and designed_class must be non-empty strings",
        )

    if failure_class != designed_class:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-034",
            detail=f"Failure class mismatch ({failure_class} != {designed_class})",
        )

    if harness_error is not False:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-034",
            detail="harness_error must be explicitly False",
        )
    if skipped_or_xfail is not False:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-034",
            detail="skipped_or_xfail must be explicitly False",
        )
    if timeout is not False:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-034",
            detail="timeout must be explicitly False",
        )
    if unstable_flaky is not False:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-034",
            detail="unstable_flaky must be explicitly False",
        )

    return GateOutput(
        state=GateState.SATISFIED,
        detail="Valid red run: qualified adapter failed designed test for designed assertion class",
    )


def evaluate_pd_ch2_035_executable_spec_constraints(
    is_executable_f1_f2: bool,
    finite_domain: bool,
    is_prose_only: Optional[bool] = None,
    *,
    authority: Optional[str] = None,
) -> GateOutput:
    """PD-CH2-035: Executable specifications MUST satisfy F1/F2 finite-domain constraints."""
    if authority != QUALIFIED_EVALUATOR_BOUNDARY:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-035",
            detail="Caller lacks qualified evaluator authority",
        )

    if is_prose_only is None or type(is_prose_only) is not bool:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-035",
            detail="is_prose_only must be explicitly provided as a bool",
        )

    if err := (
        require_bool_field("PD-CH2-035", "is_executable_f1_f2", is_executable_f1_f2)
        or require_bool_field("PD-CH2-035", "finite_domain", finite_domain)
    ):
        return err

    if is_prose_only or not is_executable_f1_f2 or not finite_domain:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-035",
            detail="Specification is prose-only, non-executable, or unbounded",
        )

    return GateOutput(
        state=GateState.SATISFIED,
        detail="Executable specification satisfies F1/F2 finite-domain constraints",
    )


def evaluate_pd_ch2_036_adapter_qualification(
    adapter_name: str,
    *,
    qualified_adapters: Optional[Collection[str]] = None,
    adapter_digest: Optional[str] = None,
    category: Optional[str] = None,
    is_f10_qualified: bool = False,
    phase: Optional[str] = None,
    authority: Optional[str] = None,
) -> GateOutput:
    """PD-CH2-036: Required test adapters MUST be qualified under F10."""
    if authority != QUALIFIED_EVALUATOR_BOUNDARY:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-036",
            detail="Caller lacks qualified evaluator authority",
        )

    if err := require_bool_field("PD-CH2-036", "is_f10_qualified", is_f10_qualified):
        return err

    if phase != "P5":
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-036",
            detail=f"PD-CH2-036 requires phase='P5', got {phase!r}",
        )

    if qualified_adapters is not None:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-036",
            detail="Caller override of qualified_adapters is forbidden; authority must come from qualified registry",
        )

    from sclass.qualification.adapter_registry import is_adapter_qualified

    in_registry = is_adapter_qualified(
        adapter_name,
        adapter_digest=adapter_digest,
        category=category,
    )

    if not is_f10_qualified or not in_registry:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-036",
            detail=f"Test adapter {adapter_name} is unqualified under F10",
        )

    return GateOutput(
        state=GateState.SATISFIED,
        detail=f"Test adapter {adapter_name} is fully qualified under F10",
    )


def evaluate_pd_ch2_046_test_input_set_binding(
    primary_test_digest: Optional[str],
    bound_test_input_set: Mapping[str, str],
    *,
    authority: Optional[str] = None,
) -> GateOutput:
    """PD-CH2-046: Primary test digest MUST be present in TestInputSet before authorizing red run."""
    if authority != QUALIFIED_EVALUATOR_BOUNDARY:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-046",
            detail="Caller lacks qualified evaluator authority",
        )

    if (
        type(primary_test_digest) is not str
        or not primary_test_digest.strip()
        or not isinstance(bound_test_input_set, Mapping)
        or not bound_test_input_set
        or any(type(k) is not str or not k.strip() or type(v) is not str or not v.strip() for k, v in bound_test_input_set.items())
    ):
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-046",
            detail="primary_test_digest must be a non-empty string and bound_test_input_set a non-empty str->str mapping",
        )

    if primary_test_digest not in bound_test_input_set.values():
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-046",
            detail="Red run requested before primary test digest is bound in complete TestInputSet",
        )

    return GateOutput(
        state=GateState.SATISFIED,
        detail="Primary test digest bound in complete TestInputSet under PD-CH4-009",
    )


def evaluate_pd_ch2_047_red_classification_source(
    adapter_structured_result: Mapping[str, Any],
    designed_test_tuple: Tuple[str, str],
    agent_assertion_used: Optional[bool] = None,
    *,
    authority: Optional[str] = None,
) -> GateOutput:
    """PD-CH2-047: Red classification MUST use adapter structured result, never agent assertions."""
    if authority != QUALIFIED_EVALUATOR_BOUNDARY:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-047",
            detail="Caller lacks qualified evaluator authority",
        )

    if agent_assertion_used is not False:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-047",
            detail="agent_assertion_used must be explicitly False",
        )

    if not isinstance(adapter_structured_result, Mapping):
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-047",
            detail="adapter_structured_result must be a mapping",
        )
    if (
        not isinstance(designed_test_tuple, (tuple, list))
        or len(designed_test_tuple) != 2
        or type(designed_test_tuple[0]) is not str
        or not designed_test_tuple[0].strip()
        or type(designed_test_tuple[1]) is not str
        or not designed_test_tuple[1].strip()
    ):
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-047",
            detail="designed_test_tuple must be a 2-element (test_id, failure_reason) sequence of non-empty strings",
        )

    failed_test = adapter_structured_result.get("failed_test")
    failed_reason = adapter_structured_result.get("failure_reason")
    if (
        type(failed_test) is not str
        or not failed_test.strip()
        or type(failed_reason) is not str
        or not failed_reason.strip()
    ):
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-047",
            detail="adapter_structured_result must provide non-empty str failed_test and failure_reason",
        )

    if (failed_test, failed_reason) != tuple(designed_test_tuple):
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-047",
            detail=f"Adapter result ({failed_test}, {failed_reason}) targets wrong behavior; expected {designed_test_tuple}",
        )

    return GateOutput(
        state=GateState.SATISFIED,
        detail="Red classification validated directly against adapter structured result",
    )


def evaluate_p5_gate(
    manifest: Mapping[str, Any],
    *,
    authority: Optional[str] = None,
) -> GateOutput:
    """Composite gate evaluator for Lifecycle P5 obligations."""
    if authority != QUALIFIED_EVALUATOR_BOUNDARY:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-033",
            detail="Caller lacks qualified evaluator authority",
            failures=[
                "MISSING[PD-CH2-033]", "MISSING[PD-CH2-034]", "MISSING[PD-CH2-035]",
                "MISSING[PD-CH2-036]", "MISSING[PD-CH2-046]", "MISSING[PD-CH2-047]",
            ],
        )

    if not isinstance(manifest, Mapping) or not manifest:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-033",
            detail="Manifest is empty or missing required fields",
        )

    required_keys = {
        "test_delta_seq", "impl_delta_seq",
        "adapter_qualified", "run_failed_designed_test", "failure_class", "designed_class",
        "is_executable_f1_f2", "finite_domain", "is_prose_only",
        "adapter_name",
        "primary_test_digest", "bound_test_input_set",
        "adapter_structured_result", "designed_test_tuple",
    }
    if not required_keys.issubset(manifest.keys()):
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-033",
            detail=f"Missing required manifest keys: {required_keys - set(manifest.keys())}",
        )

    # 1. PD-CH2-033
    r033 = evaluate_pd_ch2_033_delta_sequence(
        test_delta_seq=manifest.get("test_delta_seq"),
        impl_delta_seq=manifest.get("impl_delta_seq"),
        authority=authority,
    )
    if r033.state != GateState.SATISFIED:
        return r033

    # 2. PD-CH2-034
    r034 = evaluate_pd_ch2_034_red_run_validity(
        adapter_qualified=manifest.get("adapter_qualified"),
        run_failed_designed_test=manifest.get("run_failed_designed_test"),
        failure_class=manifest.get("failure_class"),
        designed_class=manifest.get("designed_class"),
        harness_error=manifest.get("harness_error", False),
        skipped_or_xfail=manifest.get("skipped_or_xfail", False),
        timeout=manifest.get("timeout", False),
        unstable_flaky=manifest.get("unstable_flaky", False),
        authority=authority,
    )
    if r034.state != GateState.SATISFIED:
        return r034

    # 3. PD-CH2-035
    r035 = evaluate_pd_ch2_035_executable_spec_constraints(
        is_executable_f1_f2=manifest.get("is_executable_f1_f2"),
        finite_domain=manifest.get("finite_domain"),
        is_prose_only=manifest.get("is_prose_only"),
        authority=authority,
    )
    if r035.state != GateState.SATISFIED:
        return r035

    # 4. PD-CH2-036
    r036 = evaluate_pd_ch2_036_adapter_qualification(
        adapter_name=manifest.get("adapter_name"),
        is_f10_qualified=(manifest.get("adapter_qualified") is True),
        phase="P5",
        authority=authority,
    )
    if r036.state != GateState.SATISFIED:
        return r036

    # 5. PD-CH2-046
    r046 = evaluate_pd_ch2_046_test_input_set_binding(
        primary_test_digest=manifest.get("primary_test_digest"),
        bound_test_input_set=manifest.get("bound_test_input_set"),
        authority=authority,
    )
    if r046.state != GateState.SATISFIED:
        return r046

    # 6. PD-CH2-047
    r047 = evaluate_pd_ch2_047_red_classification_source(
        adapter_structured_result=manifest.get("adapter_structured_result"),
        designed_test_tuple=manifest.get("designed_test_tuple"),
        agent_assertion_used=manifest.get("agent_assertion_used", False),
        authority=authority,
    )
    if r047.state != GateState.SATISFIED:
        return r047

    return GateOutput(
        state=GateState.SATISFIED,
        detail="All P5 test construction and red run governance invariants satisfied",
    )
