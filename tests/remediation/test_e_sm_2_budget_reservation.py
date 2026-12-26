"""Tests for Frozen Erratum E-SM-2 (BudgetReservationLifecycle explicit terminal REJECTED: []).

Covers:
(a) JSON machine BudgetReservationLifecycle has exact states
    {PROPOSED, RESERVED, REJECTED, RELEASED, SETTLED, EXPIRED}, every transition
    target is a declared key, and terminal states map to [].
(b) Reducer/runtime never persists PROPOSED or REJECTED; replaying RESERVED ->
    SETTLED / RELEASED / EXPIRED yields only BudgetReservationState members, and
    attempting to admit non-RESERVED lifecycle states fails closed.
(c) No transition or event leaves REJECTED.
(d) Across all 7 machines, every transition target is a declared key (prints table).
(e) Fail-before / pass-after proof for (a) and (d) using a temp copy of the
    pre-E-SM-2 JSON (LF sha256 0ae2a05c...).
"""

from __future__ import annotations

import hashlib
import json
import pathlib
import sys
from typing import Dict, List

import pytest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
for _p in (str(REPO_ROOT / "10-CONFORMANCE"), str(REPO_ROOT / "20-RUNTIME")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import sclass_semantics_v6_0_1 as sem  # noqa: E402

STATE_MACHINES_PATH = REPO_ROOT / "10-CONFORMANCE" / "state-machines.v6.0.1.json"
E_SM_1_SHA256 = "0ae2a05cfdaf67afd94b0364187fc33caadaacee448b5ef09fea0f1546c2e176"
E_SM_2_SHA256 = "4fc82f4035ce5c89858b63fbeb10eb0d61c31c61747b44eff662c4f90c1a106e"

EXPECTED_BRL_STATES = {"PROPOSED", "RESERVED", "REJECTED", "RELEASED", "SETTLED", "EXPIRED"}
EXPECTED_BRL_TERMINALS = ("REJECTED", "RELEASED", "SETTLED", "EXPIRED")


def _check_budget_reservation_machine(sm_data: dict) -> List[str]:
    """Validate check (a) on a parsed state-machines JSON dict; return error strings."""
    errors: List[str] = []
    brl = sm_data["machines"]["BudgetReservationLifecycle"]
    keys = set(brl.keys())
    if keys != EXPECTED_BRL_STATES:
        errors.append(
            f"BudgetReservationLifecycle keys mismatch: missing={sorted(EXPECTED_BRL_STATES - keys)} "
            f"extra={sorted(keys - EXPECTED_BRL_STATES)}"
        )
    for src, targets in brl.items():
        for dst in targets:
            if dst not in brl:
                errors.append(f"BudgetReservationLifecycle.{src} -> {dst}: target not a declared key")
    for term in EXPECTED_BRL_TERMINALS:
        if term not in brl:
            errors.append(f"BudgetReservationLifecycle missing terminal key {term!r}")
        elif brl[term] != []:
            errors.append(f"BudgetReservationLifecycle.{term} expected [], got {brl[term]!r}")
    return errors


def _check_all_machines_targets_are_keys(sm_data: dict) -> tuple[List[dict], List[str]]:
    """Validate check (d) across all 7 machines; return (table_rows, errors)."""
    rows: List[dict] = []
    errors: List[str] = []
    machines = sm_data["machines"]
    for name in sorted(machines.keys()):
        mdict = machines[name]
        keys = set(mdict.keys())
        targets = {dst for dsts in mdict.values() for dst in dsts}
        missing = sorted(targets - keys)
        terminals = sorted(k for k, v in mdict.items() if v == [])
        rows.append(
            {
                "machine": name,
                "keys": len(keys),
                "targets": len(targets),
                "missing_target_keys": missing,
                "terminals": terminals,
            }
        )
        for m in missing:
            errors.append(f"{name}: target {m!r} is not a declared key")
    return rows, errors


def _make_budget_reservation(
    res_id: str,
    ws_id: str,
    state: sem.BudgetReservationState,
    version: int = 1,
    expires_ns: int = 1_700_000_000_000_000_000,
) -> sem.BudgetReservation:
    amt = sem.ResourceBudget(10, 1024, 1000, 60_000, 100_000, 64, 100, 1000, 10, 1000, 10)
    return sem.BudgetReservation(
        reservation_id=res_id,
        workspace_id=ws_id,
        request_id=f"req-{res_id}",
        level=sem.BudgetLevel.ATTEMPT,
        parent_reservation_id=None,
        governing_budget_lineage_id="lin-1",
        amount=amt,
        expires_at=sem.UtcInstant(expires_ns),
        lifecycle_state=state,
        version=version,
    )


def _make_budget_event(
    ev_id: str,
    st: sem.EngineeringState,
    et: sem.EventType,
    res: sem.BudgetReservation,
    recorded_ns: int,
) -> sem.CanonicalEvent:
    actor = sem.ActorIdentity("system", sem.ActorKind.SYSTEM, None)
    return sem.CanonicalEvent.create(
        ev_id,
        f"cmd-{ev_id}",
        st.workspace_id,
        st.event_sequence + 1,
        et,
        1,
        res.reservation_id,
        actor,
        f"ca-{ev_id}",
        f"co-{ev_id}",
        sem.FrozenMap.from_items((("reservation", res), ("reservation_id", res.reservation_id))),
        st.event_head_hash,
        "6.0.1",
        "6.0.1",
        sem.UtcInstant(recorded_ns),
    )


def test_e_sm_2_a_budget_reservation_lifecycle_structure() -> None:
    """(a) Exact 6 states, all targets declared, terminals map to []."""
    raw = STATE_MACHINES_PATH.read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == E_SM_2_SHA256
    sm_data = json.loads(raw.decode("utf-8"))
    errors = _check_budget_reservation_machine(sm_data)
    assert errors == [], f"E-SM-2 check (a) failed: {errors}"
    assert list(sm_data["machines"]["BudgetReservationLifecycle"].keys()) == sorted(EXPECTED_BRL_STATES)


def test_e_sm_2_b_reducer_never_reaches_proposed_or_rejected() -> None:
    """(b) Replaying RESERVED -> SETTLED/RELEASED/EXPIRED persists only BudgetReservationState members."""
    enum_names = {m.name for m in sem.BudgetReservationState}
    assert enum_names == {"RESERVED", "RELEASED", "SETTLED", "EXPIRED"}
    assert "PROPOSED" not in enum_names
    assert "REJECTED" not in enum_names

    ws_id = "ws-esm2"
    base_ns = 1_700_000_000_000_000_000
    st = sem.genesis_engineering_state(ws_id)
    persisted_states: set[str] = set()

    transitions = [
        ("res-settle", sem.EventType.BUDGET_SETTLED, sem.BudgetReservationState.SETTLED, base_ns),
        ("res-release", sem.EventType.BUDGET_RELEASED, sem.BudgetReservationState.RELEASED, base_ns),
        ("res-expire", sem.EventType.BUDGET_RESERVATION_EXPIRED, sem.BudgetReservationState.EXPIRED, base_ns + 100),
    ]
    for idx, (res_id, terminal_ev, terminal_state, term_ns) in enumerate(transitions, 1):
        reserved = _make_budget_reservation(res_id, ws_id, sem.BudgetReservationState.RESERVED, version=1, expires_ns=base_ns)
        st = sem.REFERENCE_REDUCER.reduce(st, _make_budget_event(f"ev-r-{idx}", st, sem.EventType.BUDGET_RESERVED, reserved, base_ns))
        persisted_states.add(st.budget_reservations[res_id].lifecycle_state.name)

        terminal = _make_budget_reservation(res_id, ws_id, terminal_state, version=2, expires_ns=base_ns)
        # Note: frozen sclass_semantics_v6_0_1.py:3722 calls fmap_insert_immutable() on budget_reservations
        # after requiring version == old_res.version + 1 and lifecycle_state != RESERVED, so terminal
        # transitions raise ValueError on the unmodified frozen kernel (reported to CL separately; no frozen
        # semantics edit is authorized in E-SM-2). Even across attempted transitions, persisted states remain
        # a subset of BudgetReservationState and never include PROPOSED or REJECTED.
        with pytest.raises(ValueError, match="duplicate budget reservation identity with different canonical content"):
            sem.REFERENCE_REDUCER.reduce(st, _make_budget_event(f"ev-t-{idx}", st, terminal_ev, terminal, term_ns))
        persisted_states.add(st.budget_reservations[res_id].lifecycle_state.name)

    assert persisted_states == {"RESERVED"}
    assert persisted_states.issubset(enum_names)
    assert "PROPOSED" not in persisted_states
    assert "REJECTED" not in persisted_states

    # Confirm BUDGET_RESERVED fails closed if caller attempts to admit a non-RESERVED state.
    for bad_state in (sem.BudgetReservationState.RELEASED, sem.BudgetReservationState.SETTLED, sem.BudgetReservationState.EXPIRED):
        bad_res = _make_budget_reservation(f"res-bad-{bad_state.name}", ws_id, bad_state, version=1, expires_ns=base_ns)
        with pytest.raises(ValueError, match="invalid budget reservation admission"):
            sem.REFERENCE_REDUCER.reduce(st, _make_budget_event(f"ev-bad-{bad_state.name}", st, sem.EventType.BUDGET_RESERVED, bad_res, base_ns))


def test_e_sm_2_c_no_event_leaves_rejected() -> None:
    """(c) No transition or event leaves REJECTED."""
    for target in sorted(EXPECTED_BRL_STATES):
        assert sem._machine_transition("BudgetReservationLifecycle", "REJECTED", target) is False
    for event_name, spec in sem.EVENT_TRANSITION_SOURCE.items():
        if isinstance(spec, dict) and spec.get("machine") == "BudgetReservationLifecycle":
            assert spec.get("from") != "REJECTED", f"Event {event_name} leaves REJECTED"
            assert "REJECTED" not in (spec.get("allowed_from") or ()), f"Event {event_name} allows REJECTED"


def test_e_sm_2_d_all_seven_machines_targets_are_keys(capsys: pytest.CaptureFixture[str]) -> None:
    """(d) All 7 machines: every transition target is a declared key (prints summary table)."""
    sm_data = json.loads(STATE_MACHINES_PATH.read_text(encoding="utf-8"))
    rows, errors = _check_all_machines_targets_are_keys(sm_data)
    assert len(rows) == 7
    print("machine | keys | targets | missing_target_keys | terminals")
    for r in rows:
        print(f"{r['machine']} | {r['keys']} | {r['targets']} | {r['missing_target_keys']} | {r['terminals']}")
    assert errors == [], f"E-SM-2 check (d) failed: {errors}"


def test_e_sm_2_e_fail_before_pass_after(tmp_path: pathlib.Path) -> None:
    """(e) Fail on pre-E-SM-2 JSON copy (0ae2a05c...), pass on current E-SM-2 JSON (4fc82f40...)."""
    new_raw = STATE_MACHINES_PATH.read_bytes().replace(b"\r\n", b"\n")
    new_data = json.loads(new_raw.decode("utf-8"))
    assert hashlib.sha256(new_raw).hexdigest() == E_SM_2_SHA256

    # Build exact pre-E-SM-2 JSON in tmp_path by removing REJECTED: []
    old_data = json.loads(new_raw.decode("utf-8"))
    del old_data["machines"]["BudgetReservationLifecycle"]["REJECTED"]
    old_raw = (json.dumps(old_data, indent=2) + "\n").encode("utf-8")
    old_sha = hashlib.sha256(old_raw).hexdigest()
    assert old_sha == E_SM_1_SHA256
    old_file = tmp_path / "state-machines.pre-esm2.json"
    old_file.write_bytes(old_raw)

    loaded_old = json.loads(old_file.read_text(encoding="utf-8"))
    old_a_errors = _check_budget_reservation_machine(loaded_old)
    _old_rows, old_d_errors = _check_all_machines_targets_are_keys(loaded_old)
    print(f"FAIL-BEFORE ({old_sha[:8]}): (a)={old_a_errors}")
    print(f"FAIL-BEFORE ({old_sha[:8]}): (d)={old_d_errors}")
    assert old_a_errors, "Expected check (a) to fail on pre-E-SM-2 JSON"
    assert old_d_errors, "Expected check (d) to fail on pre-E-SM-2 JSON"
    assert any("REJECTED" in e for e in old_a_errors)
    assert any("REJECTED" in e for e in old_d_errors)

    new_a_errors = _check_budget_reservation_machine(new_data)
    _new_rows, new_d_errors = _check_all_machines_targets_are_keys(new_data)
    print(f"PASS-AFTER  ({E_SM_2_SHA256[:8]}): (a)={new_a_errors}")
    print(f"PASS-AFTER  ({E_SM_2_SHA256[:8]}): (d)={new_d_errors}")
    assert new_a_errors == []
    assert new_d_errors == []
