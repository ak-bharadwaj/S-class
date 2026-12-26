"""Pinned behavioural tests for Master Product Design Erratum R34 (+R34-11).

All tests pin behaviour already enforced on the current codebase (pass-on-current;
no src/ or frozen file changes required):
- R34-01: PD-F5-004 missing/empty/zero relevant_input_digests -> MISSING[PD-F5-004].
- R34-02: PD-CH5-005 invalid/negative/invented counter -> MISSING[PD-CH5-005];
          zero denominator -> SATISFIED with explain.state == 'NOT_APPLICABLE'.
- R34-03: PD-F6-003 tampered/mismatched link_id -> MISSING[PD-F6-003].
- R34-04: PD-F6-006 precedence over PD-F6-002 for planned-only chain with no
          obligations/evidence in mode='realized' -> MISSING[PD-F6-006].
- R34-05: PD-F5-005 DENIED maps to GateState.MISSING + explain{combined, action_result}.
- R34-06: PD-CH2-053 DENIED maps to GateState.MISSING + explain{combined, action_result}.
- R34-07: PD-F2-003 Layer-1 outputs separate from Layer-2 consumer gates.
- R34-08: PD-F2-004 Layer-1 outputs separate from Layer-2 consumer gates.
- R34-09: PD-CH2-050 rerun_results=['PASS', 'FAIL'] -> MISSING[PD-CH2-050].
- R34-10: PD-CH10-007 unknown reference -> MISSING[PD-CH10-007].
- R34-11: BudgetReservationLifecycle.REJECTED explicit terminal state ('REJECTED': []) in frozen JSON & reducer (resolved by E-SM-2).
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import sys
from enum import Enum
from typing import Any, Dict

import pytest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
for _p in (REPO_ROOT / "src", REPO_ROOT / "10-CONFORMANCE", REPO_ROOT / "20-RUNTIME"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import sclass_semantics_v6_0_1 as sem  # noqa: E402
from sclass.product.gate import GateState  # noqa: E402
from sclass.product.registry import evaluate  # noqa: E402
from sclass.product.traceability import (  # noqa: E402
    InMemorySourceRefResolver,
    evaluate_f6_traceability,
)
from tests.helpers.qualification_helpers import (  # noqa: E402
    test_only_registry_authority,
)

STATE_MACHINES_PATH = REPO_ROOT / "10-CONFORMANCE" / "state-machines.v6.0.1.json"

_F5_BASE: Dict[str, Any] = {
    "phase": "P5",
    "canonical_state_binding": {"target": "t1"},
    "pinned_guidance": {"skill": "s1"},
    "policy_version": "v1",
    "evaluator_version": "1.0",
    "evaluation_instant": "2026-11-22T00:00:00Z",
}

_F6_CHAIN_SPEC: Dict[str, Any] = {
    "nodes": ["REQ-1", "ACC-1", "VER-1", "TEST-1", "EV-1", "OBL-1"],
    "obligations": ["OBL-1"],
    "source_refs": ["REQ-1", "OBL-1"],
    "links": [
        {"link_type": "REQUIREMENT_TO_ACCEPTANCE", "source": "REQ-1", "destination": "ACC-1"},
        {"link_type": "ACCEPTANCE_TO_VERIFICATION", "source": "ACC-1", "destination": "VER-1"},
        {"link_type": "VERIFICATION_TO_TEST", "source": "VER-1", "destination": "TEST-1"},
        {"link_type": "TEST_TO_EVIDENCE", "source": "TEST-1", "destination": "EV-1"},
        {"link_type": "EVIDENCE_TO_OBLIGATION", "source": "EV-1", "destination": "OBL-1"},
    ],
}

_F6_RESOLVER_OK = InMemorySourceRefResolver(
    {n: {"id": n} for n in ("REQ-1", "ACC-1", "VER-1", "TEST-1", "EV-1", "OBL-1")}
)


def _sha256_hex(label: str) -> str:
    return hashlib.sha256(label.encode("utf-8")).hexdigest()


def _is_fresh(node_id: str) -> bool:
    return bool(node_id)


def _eval_engine_must(must_id: str, payload: Dict[str, Any]):
    return evaluate(must_id, payload, authority=test_only_registry_authority())


@pytest.mark.parametrize(
    "label,digests",
    [
        ("omitted", None),
        ("empty", []),
        ("zero_prefixed", ["sha256:" + "0" * 64]),
        ("zero_bare", ["0" * 64]),
    ],
)
def test_r34_01_pd_f5_004_missing_empty_and_zero_digests(label: str, digests: Any) -> None:
    payload = dict(_F5_BASE)
    if digests is not None:
        payload["relevant_input_digests"] = digests
    out = _eval_engine_must("PD-F5-004", payload)
    assert out.state == GateState.MISSING, f"{label}: {out}"
    assert out.must_id == "PD-F5-004"
    assert str(out) == "MISSING[PD-F5-004]"

    twin = dict(_F5_BASE, relevant_input_digests=[_sha256_hex("r34-01-valid")])
    twin_out = _eval_engine_must("PD-F5-004", twin)
    assert twin_out.state == GateState.SATISFIED


@pytest.mark.parametrize(
    "label,payload",
    [
        ("negative_numerator", {"numerator": -1, "denominator": 5}),
        ("negative_denominator", {"numerator": 1, "denominator": -2}),
        ("invented_counter_str", {"numerator": "invented", "denominator": 5}),
    ],
)
def test_r34_02_pd_ch5_005_invalid_counter_and_zero_denominator(
    label: str, payload: Dict[str, Any]
) -> None:
    auth = test_only_registry_authority()
    out = evaluate("PD-CH5-005", payload, authority=auth)
    assert out.state == GateState.MISSING, f"{label}: {out}"
    assert out.must_id == "PD-CH5-005"
    assert str(out) == "MISSING[PD-CH5-005]"

    zero_out = evaluate("PD-CH5-005", {"numerator": 5, "denominator": 0}, authority=auth)
    assert zero_out.state == GateState.SATISFIED
    assert zero_out.explain.get("state") == "NOT_APPLICABLE"


def test_r34_03_pd_f6_003_tampered_link_id() -> None:
    auth = test_only_registry_authority()
    tampered_links = [
        dict(_F6_CHAIN_SPEC["links"][0], link_id="tampered-unstable-id"),
        *_F6_CHAIN_SPEC["links"][1:],
    ]
    tampered_spec = dict(_F6_CHAIN_SPEC, links=tampered_links)
    out = evaluate(
        "PD-F6-003",
        {
            "spec": tampered_spec,
            "resolver": _F6_RESOLVER_OK,
            "freshness_predicate": _is_fresh,
            "mode": "realized",
            "link_stability_checked": True,
        },
        authority=auth,
    )
    assert out.state == GateState.MISSING
    assert out.must_id == "PD-F6-003"
    assert str(out) == "MISSING[PD-F6-003]"

    twin_out = evaluate(
        "PD-F6-003",
        {
            "spec": dict(_F6_CHAIN_SPEC),
            "resolver": _F6_RESOLVER_OK,
            "freshness_predicate": _is_fresh,
            "mode": "realized",
            "link_stability_checked": True,
        },
        authority=auth,
    )
    assert twin_out.state == GateState.SATISFIED


def test_r34_04_pd_f6_006_precedence_in_realized_mode() -> None:
    # Planned-only chain (no obligations, no evidence, zero planned orphans) under mode='realized'
    # returns MISSING[PD-F6-006] before PD-F6-002.
    links_planned = _F6_CHAIN_SPEC["links"][:3]
    spec_no_obl = {
        "nodes": ["REQ-1", "ACC-1", "VER-1", "TEST-1"],
        "obligations": [],
        "evidence": [],
        "source_refs": ["REQ-1"],
        "links": links_planned,
    }
    out_realized = evaluate_f6_traceability(
        spec_no_obl, resolver=_F6_RESOLVER_OK, freshness_predicate=_is_fresh, mode="realized"
    )
    assert out_realized.state == GateState.MISSING
    assert out_realized.must_id == "PD-F6-006"
    assert str(out_realized) == "MISSING[PD-F6-006]"

    # Same chain with obligations omitted also returns MISSING[PD-F6-006] under mode='realized'.
    spec_obl_omitted = {
        "nodes": ["REQ-1", "ACC-1", "VER-1", "TEST-1"],
        "source_refs": ["REQ-1"],
        "links": links_planned,
    }
    out_omitted = evaluate_f6_traceability(
        spec_obl_omitted, resolver=_F6_RESOLVER_OK, freshness_predicate=_is_fresh, mode="realized"
    )
    assert out_omitted.state == GateState.MISSING
    assert out_omitted.must_id == "PD-F6-006"
    assert str(out_omitted) == "MISSING[PD-F6-006]"

    # Same planned-only chain passes in mode='planned'.
    out_planned = evaluate_f6_traceability(
        spec_no_obl, resolver=_F6_RESOLVER_OK, freshness_predicate=_is_fresh, mode="planned"
    )
    assert out_planned.state == GateState.SATISFIED

    # Contrast case (used by tools/run_td17_fixtures.py): explicit non-empty obligations=['OBL-1']
    # without evidence does not trigger step 4b and falls through to orphan detection (PD-F6-002).
    spec_with_obl = dict(spec_no_obl, obligations=["OBL-1"])
    out_with_obl = evaluate_f6_traceability(
        spec_with_obl, resolver=_F6_RESOLVER_OK, freshness_predicate=_is_fresh, mode="realized"
    )
    assert out_with_obl.state == GateState.MISSING
    assert out_with_obl.must_id == "PD-F6-002"
    assert str(out_with_obl) == "MISSING[PD-F6-002]"


def test_r34_05_pd_f5_005_denied_maps_to_missing_with_explain() -> None:
    assert "DENIED" not in {m.name for m in GateState}
    auth = test_only_registry_authority()
    out = evaluate(
        "PD-F5-005",
        dict(_F5_BASE, kernel_execution_gate="DENIED"),
        authority=auth,
    )
    assert out.state == GateState.MISSING
    assert out.must_id == "PD-F5-005"
    assert out.failures == ["MISSING[PD-F5-005]"]
    assert out.explain.get("combined") == "DENIED"
    assert out.explain.get("action_result") == "BLOCKED"


def test_r34_06_pd_ch2_053_denied_maps_to_missing_with_explain() -> None:
    assert "DENIED" not in {m.name for m in GateState}
    auth = test_only_registry_authority()
    out = evaluate(
        "PD-CH2-053",
        {"kernel_release_evaluation": "DENIED", "product_checks_pass": True},
        authority=auth,
    )
    assert out.state == GateState.MISSING
    assert out.must_id == "PD-CH2-053"
    assert out.failures == ["MISSING[PD-CH2-053]"]
    assert out.explain.get("combined") == "DENIED"
    assert out.explain.get("action_result") == "BLOCKED"


def test_r34_07_pd_f2_003_layer1_split_from_layer2() -> None:
    # Layer-1: INCONCLUSIVE on budget expiry -> SATISFIED; false SAT/UNSAT -> MISSING[PD-F2-003].
    ok_out = _eval_engine_must(
        "PD-F2-003",
        {
            "base_result": "INCONCLUSIVE",
            "budget_expired": True,
            "assignments_evaluated": 10,
            "budget_limit": 10,
        },
    )
    assert ok_out.state == GateState.SATISFIED
    assert ok_out.must_id == "PD-F2-003"

    for false_res in ("SAT", "UNSAT"):
        bad_out = _eval_engine_must(
            "PD-F2-003",
            {
                "base_result": false_res,
                "budget_expired": True,
                "satisfying_assignment_found": false_res == "SAT",
                "valid_satisfying_assignment": false_res == "SAT",
                "complete_search": false_res == "UNSAT",
                "assignments_evaluated": 10,
                "budget_limit": 10,
            },
        )
        assert bad_out.state == GateState.MISSING
        assert bad_out.must_id == "PD-F2-003"
        assert str(bad_out) == "MISSING[PD-F2-003]"
        assert bad_out.must_id not in ("PD-CH2-020", "PD-F1-004")


def test_r34_08_pd_f2_004_layer1_split_from_layer2() -> None:
    # Layer-1: matching bounded domain -> SATISFIED; mismatched -> MISSING[PD-F2-004].
    for cls_name in ("TAUTOLOGY", "CONTRADICTORY", "EQUIVALENT", "TIGHTENING", "WEAKENING"):
        ok_out = _eval_engine_must(
            "PD-F2-004",
            {"classification": cls_name, "domain_bounds_matched": True},
        )
        assert ok_out.state == GateState.SATISFIED
        assert ok_out.must_id == "PD-F2-004"

        bad_out = _eval_engine_must(
            "PD-F2-004",
            {"classification": cls_name, "domain_bounds_matched": False},
        )
        assert bad_out.state == GateState.MISSING
        assert bad_out.must_id == "PD-F2-004"
        assert str(bad_out) == "MISSING[PD-F2-004]"
        assert bad_out.must_id not in ("PD-F1-004", "PD-CH2-020")


def test_r34_09_pd_ch2_050_nondeterministic_rerun() -> None:
    auth = test_only_registry_authority()
    out = evaluate("PD-CH2-050", {"rerun_results": ["PASS", "FAIL"]}, authority=auth)
    assert out.state == GateState.MISSING
    assert out.must_id == "PD-CH2-050"
    assert str(out) == "MISSING[PD-CH2-050]"

    twin_out = evaluate("PD-CH2-050", {"rerun_results": ["PASS", "PASS"]}, authority=auth)
    assert twin_out.state == GateState.SATISFIED


def test_r34_10_pd_ch10_007_unknown_references() -> None:
    auth = test_only_registry_authority()
    out = evaluate(
        "PD-CH10-007",
        {"cross_linked_to_master": True, "unknown_references_present": True},
        authority=auth,
    )
    assert out.state == GateState.MISSING
    assert out.must_id == "PD-CH10-007"
    assert str(out) == "MISSING[PD-CH10-007]"

    twin_out = evaluate(
        "PD-CH10-007",
        {"cross_linked_to_master": True, "unknown_references_present": False},
        authority=auth,
    )
    assert twin_out.state == GateState.SATISFIED


def test_r34_11_state_machines_budget_reservation_rejected_implicit_terminal() -> None:
    sm_json = json.loads(STATE_MACHINES_PATH.read_text(encoding="utf-8"))
    json_machines = sm_json["machines"]
    reducer_machines = sem.STATE_MACHINE_SOURCE["machines"]

    # Reducer loads the exact frozen state-machines.v6.0.1.json machines table.
    assert reducer_machines == json_machines

    # (a) BudgetReservationLifecycle.PROPOSED -> REJECTED is legal in the reducer.
    assert sem._machine_transition("BudgetReservationLifecycle", "PROPOSED", "REJECTED") is True

    # (b) No transition or event leaves REJECTED (explicit terminal state after E-SM-2).
    br_canonical_states = {m.name for m in sem.BudgetReservationState} | {"PROPOSED", "REJECTED"}
    assert "REJECTED" in json_machines["BudgetReservationLifecycle"]
    assert json_machines["BudgetReservationLifecycle"]["REJECTED"] == []
    for target in sorted(br_canonical_states):
        assert sem._machine_transition("BudgetReservationLifecycle", "REJECTED", target) is False
    for event_name, spec in sem.EVENT_TRANSITION_SOURCE.items():
        if isinstance(spec, dict) and spec.get("machine") == "BudgetReservationLifecycle":
            assert spec.get("from") != "REJECTED", f"Event {event_name} leaves REJECTED"
            assert "REJECTED" not in (spec.get("allowed_from") or ()), f"Event {event_name} allows REJECTED"

    # (c) Every transition target in every machine exists in both canonical states and JSON keys.
    missing_json_keys: Dict[str, list[str]] = {}
    for mname, mdict in sorted(reducer_machines.items()):
        json_states = set(mdict.keys())
        targets = {dst for dsts in mdict.values() for dst in dsts}
        if mname == "BudgetReservationLifecycle":
            canonical_states = br_canonical_states
        else:
            enum_cls = getattr(sem, mname)
            assert issubclass(enum_cls, Enum)
            canonical_states = {m.name for m in enum_cls}
            assert json_states.issubset(canonical_states)
        unknown_targets = sorted(targets - canonical_states)
        assert unknown_targets == [], f"{mname} has targets outside canonical states: {unknown_targets}"
        omitted = sorted(targets - json_states)
        if omitted:
            missing_json_keys[mname] = omitted

    # After E-SM-2 (DEBT-09 CLOSED), zero transition targets across all 7 machines lack an explicit JSON key.
    assert missing_json_keys == {}
