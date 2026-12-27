"""Reproduce budget settle, release, and expire transitions through public entry points.

Diagnostic script checked in under tools/repro/ for E-SEM-4 reuse.
No mocking of _submit_internal or REFERENCE_REDUCER.
"""

from __future__ import annotations

import os
import pathlib
import sys
import tempfile
import traceback
from dataclasses import replace

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "20-RUNTIME"))
sys.path.insert(0, str(REPO_ROOT / "10-CONFORMANCE"))
sys.path.insert(0, str(REPO_ROOT))

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import sclass_runtime_v6_0_1 as R


def make_keyed_cp(tmp_dir: str):
    store = R.SQLiteEventStore(os.path.join(tmp_dir, "events.sqlite"))
    cp = R.SClassControlPlane(store)
    priv = Ed25519PrivateKey.generate()
    pub = priv.public_key().public_bytes_raw()
    cp.keys.add_root("root")
    cp.keys.register("k1", "root", pub, 0, 2**63 - 1)
    return store, cp, priv


def sign_cmd(priv: Ed25519PrivateKey, cmd: R.Command) -> R.Command:
    unsigned = replace(cmd, actor_signature=None)
    sig = priv.sign(R.command_signature_message(unsigned))
    return replace(unsigned, actor_signature=R.SignatureBlock("ed25519", "k1", "root", "c1", sig))


def make_res(
    res_id: str,
    ws_id: str,
    state: R.BudgetReservationState,
    version: int,
    expires_ns: int,
) -> R.BudgetReservation:
    amt = R.ResourceBudget(10, 1024, 1000, 60_000, 100_000, 64, 100, 1000, 10, 1000, 10)
    zero = R.ResourceBudget(0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0)
    return R.BudgetReservation(
        reservation_id=res_id,
        workspace_id=ws_id,
        request_id=f"req-{res_id}",
        level=R.BudgetLevel.ATTEMPT,
        parent_reservation_id=None,
        governing_budget_lineage_id="lin-1",
        amount=amt,
        expires_at=R.UtcInstant(expires_ns),
        lifecycle_state=state,
        reserved_amount=amt,
        released_amount=amt if state is R.BudgetReservationState.RELEASED else zero,
        settled_amount=amt if state is R.BudgetReservationState.SETTLED else zero,
        actual_usage=amt if state is R.BudgetReservationState.SETTLED else zero,
        version=version,
    )


def banner(title: str) -> None:
    print("\n" + "=" * 78)
    print(title)
    print("=" * 78)


def admit_reserved(cp, priv, ws: str, res_id: str, expires_ns: int):
    actor = R.ActorIdentity("human-1", R.ActorKind.HUMAN, None)
    reserved = make_res(res_id, ws, R.BudgetReservationState.RESERVED, version=1, expires_ns=expires_ns)
    admit_cmd = sign_cmd(
        priv,
        R.Command(
            command_id=f"cmd-admit-{res_id}",
            workspace_id=ws,
            actor=actor,
            event_type=R.EventType.BUDGET_RESERVED,
            payload=R.FrozenMap.from_items((("reservation", reserved), ("reservation_id", res_id))),
            expected_head=R.GENESIS_EVENT_HASH,
            actor_signature=None,
            aggregate_id=res_id,
        ),
    )
    return cp.submit(admit_cmd), reserved


def test_public_submit_transitions() -> None:
    actor = R.ActorIdentity("human-1", R.ActorKind.HUMAN, None)
    base_ns = 1_700_000_000_000_000_000
    cases = [
        ("SETTLE (BUDGET_SETTLED)", "res-settle", R.EventType.BUDGET_SETTLED, R.BudgetReservationState.SETTLED),
        ("RELEASE (BUDGET_RELEASED)", "res-release", R.EventType.BUDGET_RELEASED, R.BudgetReservationState.RELEASED),
        ("EXPIRE (BUDGET_RESERVATION_EXPIRED)", "res-expire", R.EventType.BUDGET_RESERVATION_EXPIRED, R.BudgetReservationState.EXPIRED),
    ]
    for label, res_id, et, target_state in cases:
        banner(f"CASE 1: SClassControlPlane.submit -> {label}")
        with tempfile.TemporaryDirectory() as td:
            store, cp, priv = make_keyed_cp(td)
            try:
                ws = "ws-repro"
                r_admit, _ = admit_reserved(cp, priv, ws, res_id, base_ns)
                print(f"Admit BUDGET_RESERVED: {r_admit.disposition.value} seq={r_admit.new_head.sequence}")
                head = store.head(ws).hash

                term = make_res(res_id, ws, target_state, version=2, expires_ns=base_ns)
                term_cmd = sign_cmd(
                    priv,
                    R.Command(
                        command_id=f"cmd-term-{res_id}",
                        workspace_id=ws,
                        actor=actor,
                        event_type=et,
                        payload=R.FrozenMap.from_items((("reservation", term), ("reservation_id", res_id))),
                        expected_head=head,
                        actor_signature=None,
                        aggregate_id=res_id,
                    ),
                )
                try:
                    res = cp.submit(term_cmd)
                    print(f"RESULT: {res.disposition.value} seq={res.new_head.sequence}")
                except Exception as exc:
                    print(f"EXCEPTION: {type(exc).__name__}: {exc}")
                    traceback.print_exc(file=sys.stdout)
                finally:
                    st = store._load_canonical_state(ws)
                    print(
                        f"Post-attempt state: seq={st.event_sequence}, "
                        f"lifecycle={st.budget_reservations[res_id].lifecycle_state.value}, "
                        f"ver={st.budget_reservations[res_id].version}"
                    )
            finally:
                store.close()


def test_expire_canonical_entry_point() -> None:
    banner("CASE 2a: expire_budget_reservations_canonical (no expired reservations)")
    with tempfile.TemporaryDirectory() as td:
        store, cp, _priv = make_keyed_cp(td)
        try:
            got = cp.expire_budget_reservations_canonical("ws-empty", now=R.UtcInstant(2_000_000_000_000_000_000))
            print(f"Returned: {got!r}")
        finally:
            store.close()

    banner("CASE 2b: expire_budget_reservations_canonical (expired canonical RESERVED reservation)")
    with tempfile.TemporaryDirectory() as td:
        store, cp, priv = make_keyed_cp(td)
        try:
            ws = "ws-exp"
            res_id = "res-exp-1"
            expires_ns = 1_700_000_000_000_000_000
            now_ns = expires_ns + 1_000_000
            r_admit, reserved = admit_reserved(cp, priv, ws, res_id, expires_ns)
            print(f"Admit BUDGET_RESERVED: {r_admit.disposition.value} seq={r_admit.new_head.sequence}")
            # Seed matching runtime projection row as ExecutionAdmission does.
            cp.store._db.execute(
                "INSERT INTO runtime_reservations VALUES(?,?,?,?,?,?,?,?,?,?)",
                (
                    ws, res_id, reserved.request_id, R.canonical_c1_pack(reserved.amount),
                    reserved.governing_budget_lineage_id, reserved.parent_reservation_id,
                    R.BudgetReservationState.RESERVED.value, 1, expires_ns,
                    R.canonical_c1_pack(R.ResourceBudget(0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0)),
                ),
            )
            cp.store._db.commit()
            try:
                got = cp.expire_budget_reservations_canonical(ws, now=R.UtcInstant(now_ns))
                print(f"Returned: {got!r}")
            except Exception as exc:
                print(f"EXCEPTION: {type(exc).__name__}: {exc}")
                traceback.print_exc(file=sys.stdout)
            finally:
                st = store._load_canonical_state(ws)
                print(
                    f"Post-attempt state: seq={st.event_sequence}, "
                    f"lifecycle={st.budget_reservations[res_id].lifecycle_state.value}, "
                    f"ver={st.budget_reservations[res_id].version}"
                )
        finally:
            store.close()


if __name__ == "__main__":
    print(f"Python: {sys.version}")
    test_public_submit_transitions()
    test_expire_canonical_entry_point()
