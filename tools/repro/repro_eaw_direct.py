"""Direct stack trace through SClassControlPlane.execute_authorized_work -> ExecutionGate.execute_lifecycle
lines 4008 (BUDGET_SETTLED) and 4025 (BUDGET_RELEASED) using REAL _submit_internal & REFERENCE_REDUCER
for budget events.

Diagnostic script checked in under tools/repro/ for E-SEM-4 reuse.
"""

from __future__ import annotations

import inspect
import os
import pathlib
import sys
import tempfile
import traceback
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import patch

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "20-RUNTIME"))
sys.path.insert(0, str(REPO_ROOT / "10-CONFORMANCE"))
sys.path.insert(0, str(REPO_ROOT))

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import sclass_runtime_v6_0_1 as R
from tests.helpers.test_boundary import TestOnlyUnsandboxedBoundary, create_test_quiescence_attestor
import test_sclass_runtime_v6_0_1 as RT


def main() -> None:
    with tempfile.TemporaryDirectory() as td:
        store = R.SQLiteEventStore(os.path.join(td, "events.sqlite"))
        cp = R.SClassControlPlane(store)
        priv = Ed25519PrivateKey.generate()
        cp.keys.add_root("root")
        cp.keys.register("k1", "root", priv.public_key().public_bytes_raw(), 0, 2**63 - 1)

        ws = td
        res_id = "res-eaw-1"
        amt = R.ResourceBudget(10, 1024, 1000, 60_000, 100_000, 64, 100, 1000, 10, 1000, 10)
        zero = R.ResourceBudget(0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0)
        reserved = R.BudgetReservation(
            res_id, ws, "req-eaw-1", R.BudgetLevel.ATTEMPT, None, "lin-1", amt,
            R.UtcInstant(1_700_001_000_000_000_000), R.BudgetReservationState.RESERVED,
            amt, zero, zero, zero, 1,
        )
        actor = R.ActorIdentity("human-1", R.ActorKind.HUMAN, None)
        unsigned = R.Command(
            "cmd-admit-eaw", ws, actor, R.EventType.BUDGET_RESERVED,
            R.FrozenMap.from_items((("reservation", reserved), ("reservation_id", res_id))),
            R.GENESIS_EVENT_HASH, None, res_id,
        )
        sig = priv.sign(R.command_signature_message(unsigned))
        admit = cp.submit(replace(unsigned, actor_signature=R.SignatureBlock("ed25519", "k1", "root", "c1", sig)))
        print(f"Admit BUDGET_RESERVED: {admit.disposition.value} seq={admit.new_head.sequence}")

        cp.boundary_attestor = create_test_quiescence_attestor(cp.keys)
        cp.assessment_attestor = create_test_quiescence_attestor(cp.keys)
        boundary = TestOnlyUnsandboxedBoundary(ws)
        gate = R.ExecutionGate(boundary, cp)
        cp.execution_gate_factory = lambda workspace, require_sandbox=True: gate

        req = RT._make_test_authorized_work_request()
        req.proposal.state_binding = replace(req.proposal.state_binding, workspace_id=ws)
        req = replace(
            req,
            budget_reservation_id=res_id,
            execution_lease=replace(req.execution_lease, workspace_id=ws, budget_reservation_id=res_id),
        )
        lease_record = R.LeaseRecord(req.execution_lease, R.LeaseState.ACTIVE)
        real_state = store._load_canonical_state(ws)

        fake_state = SimpleNamespace(
            workspace_id=ws,
            workspace_snapshot_id="ws-snap-1",
            policy_version=real_state.policy_version,
            event_sequence=real_state.event_sequence,
            causal_frontier=SimpleNamespace(authorization_epoch="epoch-1"),
            event_head_hash=real_state.event_head_hash,
            verified_deltas={},
            objective=SimpleNamespace(revisions=[SimpleNamespace(revision_id="rev-1")]),
            work_graph=SimpleNamespace(revision_id="wg-1"),
            leases={"lease-1": lease_record},
            budget_reservations=real_state.budget_reservations,
        )
        gate._preflight = lambda *a, **kw: (fake_state, SimpleNamespace(), [], R.UtcInstant(0))
        gate._admit_request = lambda *a, **kw: (req, lease_record, SimpleNamespace(), fake_state)
        gate._verify_budget_reservation = lambda *a, **kw: reserved
        cp.nonces.verify_consumed_binding = lambda *a, **kw: True

        orig_submit_internal = cp._submit_internal

        def passthrough_budget_submit(cmd):
            if cmd.event_type in (R.EventType.BUDGET_SETTLED, R.EventType.BUDGET_RELEASED, R.EventType.BUDGET_RESERVATION_EXPIRED):
                return orig_submit_internal(cmd)
            return SimpleNamespace(disposition=R.RuntimeDisposition.APPLIED)

        cp._submit_internal = passthrough_budget_submit

        run_result = R.BoundaryRunResult(
            R.BoundaryIsolation.DENY, 0, b"out", b"err", False, 10,
            R.Digest("sha256:" + "1" * 64), None, 123, 1000, 3, 3, (),
        )
        boundary._run_from_gate = lambda *a, **kw: run_result
        boundary._executable_path = lambda argv0: pathlib.Path("/bin/echo")

        class DummyCollector:
            def __init__(self, *a, **kw):
                pass

            def capture_before(self, handle):
                return SimpleNamespace(observation_id="obs-1")

            def capture_after(self, *a, **kw):
                return SimpleNamespace(observation_id="obs-1")

        def dead_proc(pid, sig):
            raise ProcessLookupError("No such process")

        with (
            patch.object(R, "validate_execution_lease", lambda s, l: True),
            patch.object(R, "canonical_current_state_binding", lambda s, g, b: SimpleNamespace()),
            patch.object(R, "state_binding_digest", lambda b: R.Digest("sha256:" + "2" * 64)),
            patch.object(R, "digest", lambda domain, obj: R.Digest("sha256:" + "5" * 64)),
            patch.object(R, "LocalObservationCollector", DummyCollector),
            patch.object(os, "kill", dead_proc),
        ):
            orig_fn = store._load_canonical_state

            def patched_load(wid):
                for frame in inspect.stack()[1:5]:
                    if frame.function == "_submit":
                        return orig_fn(wid)
                return fake_state

            store._load_canonical_state = patched_load
            try:
                out = cp.execute_authorized_work(req, ["echo", "test"])
                print(f"RESULT: {out.gate_result.value}")
            except Exception as exc:
                print(f"EXCEPTION: {type(exc).__name__}: {exc}")
                traceback.print_exc(file=sys.stdout)
            finally:
                store._load_canonical_state = orig_fn
                st_end = store._load_canonical_state(ws)
                print(
                    f"Post-attempt state: seq={st_end.event_sequence}, "
                    f"lifecycle={st_end.budget_reservations[res_id].lifecycle_state.value}, "
                    f"ver={st_end.budget_reservations[res_id].version}"
                )
        store.close()


if __name__ == "__main__":
    main()
