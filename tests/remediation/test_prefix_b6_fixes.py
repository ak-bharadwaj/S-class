"""Behavioural tests for Pre-Block-6 fixes (F1, F2, F5).

F1: traceability invalid mode fails closed with MISSING[PD-F6-006] ("invalid traceability mode"),
    and compute_chain_coverage raises ValueError on invalid mode.
F2: typing.get_type_hints resolves SClassClient.verify_obligations and all public methods.
F5: WorkerHarness.heartbeat/cancel semantics for never-started cancelled request vs
    started-but-kill-failed request (preserving G1 non-terminal behaviour).
"""
from __future__ import annotations

import os
import typing
from pathlib import Path
from typing import Any

import pytest
import sclass_runtime_v6_0_1 as R
import sclass_semantics_v6_0_1 as S

from sclass.client import SClassClient
from sclass.product.gate import GateState
from sclass.product.traceability import (
    InMemorySourceRefResolver,
    LinkType,
    compute_chain_coverage,
    evaluate_f6_traceability,
)
from sclass.workers.harness import PatchAgentWorker, WorkerLifecycleState


def _full_chain() -> tuple[list[str], list[dict[str, Any]]]:
    nodes = ["REQ-1", "AC-1", "VS-1", "TEST-1", "EV-1", "OBL-1"]
    links = [
        {"link_type": LinkType.REQUIREMENT_TO_ACCEPTANCE.value, "source": "REQ-1", "destination": "AC-1"},
        {"link_type": LinkType.ACCEPTANCE_TO_VERIFICATION.value, "source": "AC-1", "destination": "VS-1"},
        {"link_type": LinkType.VERIFICATION_TO_TEST.value, "source": "VS-1", "destination": "TEST-1"},
        {"link_type": LinkType.TEST_TO_EVIDENCE.value, "source": "TEST-1", "destination": "EV-1"},
        {"link_type": LinkType.EVIDENCE_TO_OBLIGATION.value, "source": "EV-1", "destination": "OBL-1"},
    ]
    return nodes, links


def _partial_chain() -> tuple[list[str], list[dict[str, Any]]]:
    nodes = ["REQ-1", "AC-1", "VS-1", "TEST-1"]
    links = [
        {"link_type": LinkType.REQUIREMENT_TO_ACCEPTANCE.value, "source": "REQ-1", "destination": "AC-1"},
        {"link_type": LinkType.ACCEPTANCE_TO_VERIFICATION.value, "source": "AC-1", "destination": "VS-1"},
        {"link_type": LinkType.VERIFICATION_TO_TEST.value, "source": "VS-1", "destination": "TEST-1"},
    ]
    return nodes, links


_INVALID_MODES: tuple[Any, ...] = (
    "",
    "bogus",
    1,
    [],
    {},
    True,
    False,
    " realized",
    "planned ",
    "REALIZED ",
)

_OBLIGATIONS_CASES: tuple[tuple[str, Any], ...] = (
    ("none", None),
    ("empty", []),
    ("obl1", ["OBL-1"]),
)

_CHAIN_CASES: tuple[str, ...] = ("full", "empty", "partial")


@pytest.mark.parametrize("bad_mode", _INVALID_MODES, ids=[repr(m) for m in _INVALID_MODES])
@pytest.mark.parametrize("obl_label,obls", _OBLIGATIONS_CASES, ids=[x[0] for x in _OBLIGATIONS_CASES])
@pytest.mark.parametrize("chain_kind", _CHAIN_CASES)
def test_f1_invalid_spec_mode_returns_missing_never_satisfied(
    bad_mode: Any,
    obl_label: str,
    obls: Any,
    chain_kind: str,
) -> None:
    resolver = InMemorySourceRefResolver({"s1": {"obj": 1}})
    if chain_kind == "full":
        nodes, links = _full_chain()
    elif chain_kind == "partial":
        nodes, links = _partial_chain()
    else:
        nodes, links = [], []

    spec: dict[str, Any] = {
        "nodes": nodes,
        "links": links,
        "source_refs": ["s1"],
        "mode": bad_mode,
    }
    if obls is not None:
        spec["obligations"] = obls

    # Even when kwarg mode is valid ("realized" or "planned"), present non-None invalid spec["mode"] must fail closed.
    out = evaluate_f6_traceability(
        spec,
        resolver=resolver,
        freshness_predicate=lambda _: True,
        mode="realized",
    )
    assert out.state is GateState.MISSING
    assert out.must_id == "PD-F6-006"
    assert out.detail == "invalid traceability mode"


@pytest.mark.parametrize("bad_mode", (*_INVALID_MODES, None), ids=[repr(m) for m in (*_INVALID_MODES, None)])
def test_f1_invalid_kwarg_mode_when_spec_mode_absent_or_none(bad_mode: Any) -> None:
    resolver = InMemorySourceRefResolver({"s1": {"obj": 1}})
    nodes, links = _full_chain()
    for spec in (
        {"nodes": nodes, "links": links, "source_refs": ["s1"]},
        {"nodes": nodes, "links": links, "source_refs": ["s1"], "mode": None},
    ):
        out = evaluate_f6_traceability(
            spec,
            resolver=resolver,
            freshness_predicate=lambda _: True,
            mode=bad_mode,
        )
        assert out.state is GateState.MISSING
        assert out.must_id == "PD-F6-006"
        assert out.detail == "invalid traceability mode"


@pytest.mark.parametrize("valid_mode", ("planned", "realized", "REALIZED", "Realized", "PLANNED", "Planned"))
def test_f1_valid_modes_case_insensitive_and_none_fallback(valid_mode: str) -> None:
    resolver = InMemorySourceRefResolver({"s1": {"obj": 1}})
    nodes, links = _full_chain()
    out_spec = evaluate_f6_traceability(
        {"nodes": nodes, "links": links, "source_refs": ["s1"], "mode": valid_mode},
        resolver=resolver,
        freshness_predicate=lambda _: True,
    )
    assert out_spec.state is GateState.SATISFIED

    out_kw = evaluate_f6_traceability(
        {"nodes": nodes, "links": links, "source_refs": ["s1"], "mode": None},
        resolver=resolver,
        freshness_predicate=lambda _: True,
        mode=valid_mode,
    )
    assert out_kw.state is GateState.SATISFIED


def test_f1_omitted_mode_defaults_to_realized() -> None:
    resolver = InMemorySourceRefResolver({"s1": {"obj": 1}})
    nodes, links = _full_chain()
    # Omitting both spec["mode"] and kwarg mode must default to valid "realized" (kills default-mode str_empty).
    out = evaluate_f6_traceability(
        {"nodes": nodes, "links": links, "source_refs": ["s1"]},
        resolver=resolver,
        freshness_predicate=lambda _: True,
    )
    assert out.state is GateState.SATISFIED

    # Partial planned-only chain with omitted mode must fail closed with PD-F6-006 (not invalid mode).
    p_nodes, p_links = _partial_chain()
    out_p = evaluate_f6_traceability(
        {"nodes": p_nodes, "links": p_links, "source_refs": ["s1"]},
        resolver=resolver,
        freshness_predicate=lambda _: True,
    )
    assert out_p.state is GateState.MISSING
    assert out_p.must_id == "PD-F6-006"
    assert out_p.detail == "Realized coverage requires at least one target obligation"


@pytest.mark.parametrize("bad_mode", (*_INVALID_MODES, "REALIZED", "Realized", None))
def test_f1_compute_chain_coverage_rejects_invalid_mode(bad_mode: Any) -> None:
    with pytest.raises(ValueError, match="invalid traceability mode"):
        compute_chain_coverage(
            requirements=[],
            obligations=[],
            links=[],
            freshness_checker=lambda _: True,
            mode=bad_mode,
        )


def test_f1_compute_chain_coverage_empty_inputs_valid_modes_documented() -> None:
    # Existing empty-input contract is preserved for exact valid modes ("planned", "realized").
    ratio_p, cov_p, stale_p = compute_chain_coverage([], [], [], lambda _: True, mode="planned")
    assert ratio_p == 1.0
    assert cov_p == set()
    assert stale_p == set()

    ratio_r, cov_r, stale_r = compute_chain_coverage([], [], [], lambda _: True, mode="realized")
    assert ratio_r == 1.0
    assert cov_r == set()
    assert stale_r == set()


def test_f2_client_type_hints_resolve_all_public_methods() -> None:
    hints = typing.get_type_hints(SClassClient.verify_obligations)
    assert "plane" in hints
    assert "return" in hints
    assert hints["return"] is type(None)

    resolved: list[str] = []
    for name in sorted(dir(SClassClient)):
        if name.startswith("_"):
            continue
        attr = getattr(SClassClient, name)
        if callable(attr):
            m_hints = typing.get_type_hints(attr)
            assert isinstance(m_hints, dict)
            resolved.append(name)
    assert "verify_obligations" in resolved
    assert len(resolved) >= 8


def test_f5_never_started_cancelled_request_is_terminal_exited(tmp_path: Path) -> None:
    b = R.LinuxExecutionBoundary(tmp_path)
    w = PatchAgentWorker(boundary=b)
    w.cancel("req-never-started", "cancelled before spawn")
    rec = w.get_lifecycle_record("req-never-started")
    assert rec is not None
    assert rec.state is WorkerLifecycleState.CANCELLED
    assert rec.child_pid is None
    assert "req-never-started" in w._cancelled_requests
    assert w.heartbeat("req-never-started") is S.WorkerHealth.EXITED

    req = R.AuthorizedWorkRequest.__new__(R.AuthorizedWorkRequest)
    object.__setattr__(req, "request_id", "req-never-started")
    object.__setattr__(
        req,
        "execution_lease",
        type("L", (), {"fencing_token": 1})(),
    )
    ctx = S.BoundaryContext("b1", S.IsolationLevel.PROCESS, "h1", 1)
    with pytest.raises(PermissionError, match="cancelled"):
        w._validate_request(req, ctx, object())


def test_f5_started_kill_failed_stays_non_cancelled_and_unresponsive(tmp_path: Path) -> None:
    class FailingKillBoundary(R.LinuxExecutionBoundary):
        def kill(self, ctx: S.BoundaryContext, reason: str) -> None:
            raise PermissionError("EPERM: denied kill")

    b = FailingKillBoundary(tmp_path)
    w = PatchAgentWorker(boundary=b)
    ctx = S.BoundaryContext("b1", S.IsolationLevel.PROCESS, "h1", 1)
    w._active_contexts["req-kill-fail"] = ctx
    w._set_lifecycle("req-kill-fail", WorkerLifecycleState.RUNNING, child_pid=os.getpid())

    w.cancel("req-kill-fail", "user abort")
    rec = w.get_lifecycle_record("req-kill-fail")
    assert rec is not None
    assert rec.state is not WorkerLifecycleState.CANCELLED
    assert "req-kill-fail" not in w._cancelled_requests
    assert "req-kill-fail" in w._cancel_errors
    assert w.heartbeat("req-kill-fail") is S.WorkerHealth.UNRESPONSIVE
    assert w.heartbeat("req-kill-fail") is not S.WorkerHealth.EXITED


def test_f1_registry_adapters_f6_mode_required_for_001_to_005_optional_for_006() -> None:
    from sclass.config.canonical import QUALIFIED_EVALUATOR_BOUNDARY as QB
    from sclass.product import registry_adapters as ra

    nodes, links = _full_chain()
    resolver = InMemorySourceRefResolver({"s1": {"obj": 1}})
    base_spec = {"nodes": nodes, "links": links, "source_refs": ["s1"]}
    for mid, fn, flag in (
        ("PD-F6-001", ra.evaluate_pd_f6_001, "typed_links_checked"),
        ("PD-F6-002", ra.evaluate_pd_f6_002, "orphan_detection_checked"),
        ("PD-F6-003", ra.evaluate_pd_f6_003, "link_stability_checked"),
        ("PD-F6-004", ra.evaluate_pd_f6_004, "computed_coverage_checked"),
        ("PD-F6-005", ra.evaluate_pd_f6_005, "freshness_checked"),
    ):
        out = fn(
            {
                flag: True,
                "spec": base_spec,
                "resolver": resolver,
                "freshness_predicate": lambda _: True,
            },
            authority=QB,
        )
        assert out.state is GateState.MISSING
        assert out.must_id == mid
        assert out.detail == f"{mid} requires explicit mode"

    out_006 = ra.evaluate_pd_f6_006(
        {
            "coverage_mode_checked": True,
            "spec": base_spec,
            "resolver": resolver,
            "freshness_predicate": lambda _: True,
        },
        authority=QB,
    )
    assert out_006.state is GateState.SATISFIED
