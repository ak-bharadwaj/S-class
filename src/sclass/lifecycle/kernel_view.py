"""Typed read-only kernel view over public ControlPlane state and event stream (7a-1, DEBT-17).

Avoids duck-typed ``getattr`` and avoids private ``state.obligations._obligations`` access.
Obligation satisfaction is derived strictly from the public committed event stream
(``OBLIGATION_CREATED``, ``OBLIGATION_SATISFIED``, ``EVIDENCE_INVALIDATED``,
``WAIVER_GRANTED``). Note: frozen ``ObligationGraph`` (10-CONFORMANCE) exposes no public
``get``/``items`` accessor (recorded as KF-3 in Block 7 report).
"""
from __future__ import annotations

import enum
from typing import Any, Optional, Sequence, Tuple

import sclass_runtime_v6_0_1 as R
import sclass_semantics_v6_0_1 as S


_ALLOWED_GATE_RESULTS = frozenset({"EXECUTED", "ACCEPTED"})


def _enum_value(val: Any) -> str:
    if isinstance(val, enum.Enum):
        return str(val.value)
    return str(val)


def _digest_str(val: Any) -> Optional[str]:
    if type(val) is str and val.strip():
        return val
    return None


def derive_kernel_receipt(
    *,
    execution_outcome: Optional[Any],
    state: Optional[S.EngineeringState],
    delta_id: Optional[str],
) -> Tuple[bool, Optional[str], bool, str]:
    """Return ``(has_receipt, receipt_digest, denied, source_label)`` from typed kernel records."""
    if isinstance(execution_outcome, R.ExecutionOutcome):
        gate_val = _enum_value(execution_outcome.gate_result)
        denied = gate_val not in _ALLOWED_GATE_RESULTS
        out_dig: Optional[str] = None
        if execution_outcome.work_result is not None:
            out_dig = _digest_str(execution_outcome.work_result.output_digest)
        obs_id = execution_outcome.observation_id if type(execution_outcome.observation_id) is str else None
        receipt_dig = out_dig if out_dig else (obs_id if obs_id else None)
        return bool(receipt_dig), receipt_dig, denied, f"execution_outcome:{gate_val}"
    if isinstance(state, S.EngineeringState) and type(delta_id) is str and delta_id:
        delta = state.verified_deltas.get(delta_id)
        if isinstance(delta, S.VerifiedWorkspaceDelta):
            raw_dig = _digest_str(delta.delta_digest)
            if raw_dig is not None:
                return True, raw_dig, False, f"state.verified_deltas[{delta_id}]"
        return False, None, True, f"state.verified_deltas[{delta_id}]:MISSING"
    return False, None, True, "NONE"


def derive_obligation_status_from_events(
    events: Optional[Sequence[S.CanonicalEvent]],
    obligation_id: str,
) -> Tuple[Optional[str], Optional[str], str]:
    """Derive ``(status, satisfied_by, source)`` for ``obligation_id`` strictly from committed events."""
    if events is None:
        return None, None, "events:MISSING"
    status: Optional[str] = None
    satisfied_by: Optional[str] = None
    last_seq: Optional[int] = None
    for ev in events:
        if not isinstance(ev, S.CanonicalEvent):
            continue
        payload = ev.payload
        et = ev.event_type
        if et is S.EventType.EVIDENCE_INVALIDATED:
            inv = payload.get("invalidation_set")
            if isinstance(inv, S.InvalidationSet) and obligation_id in inv.obligation_ids:
                status = "INVALIDATED"
                satisfied_by = None
                last_seq = ev.event_sequence
            continue
        if et is S.EventType.WAIVER_GRANTED:
            waiver = payload.get("waiver")
            if isinstance(waiver, S.AcceptedRiskWaiver) and waiver.obligation_id == obligation_id:
                status = "WAIVED"
                satisfied_by = None
                last_seq = ev.event_sequence
            continue
        ev_oid = payload.get("obligation_id")
        if ev_oid != obligation_id and ev.aggregate_id != obligation_id:
            continue
        if et is S.EventType.OBLIGATION_CREATED:
            status = "PENDING"
            satisfied_by = None
            last_seq = ev.event_sequence
        elif et is S.EventType.OBLIGATION_SATISFIED:
            status = "SATISFIED"
            raw_ev_id = payload.get("evidence_id")
            satisfied_by = raw_ev_id if type(raw_ev_id) is str else None
            last_seq = ev.event_sequence
    if status is None:
        return None, None, f"events[{obligation_id}]:MISSING"
    return status, satisfied_by, f"events[{obligation_id}@seq{last_seq}]:{status}"


def derive_canonical_closure(
    *,
    state: Optional[S.EngineeringState],
    events: Optional[Sequence[S.CanonicalEvent]],
    evidence_id: Optional[str],
    obligation_id: Optional[str],
) -> Tuple[Optional[str], str]:
    """Derive closure status from typed ``state.evidence`` and event-sourced obligation state."""
    if not isinstance(state, S.EngineeringState) or type(evidence_id) is not str or not evidence_id:
        return None, "NONE"
    closure = state.evidence.get(evidence_id)
    if closure is None:
        return None, f"state.evidence[{evidence_id}]:MISSING"
    verdict_val = _enum_value(closure.verdict)
    if verdict_val != "SATISFIED":
        return None, f"state.evidence[{evidence_id}]:{verdict_val}"
    if obligation_id is not None:
        if type(obligation_id) is not str or not obligation_id:
            return None, "events.obligations:INVALID_ID"
        st_val, sat_by, obl_src = derive_obligation_status_from_events(events, obligation_id)
        if st_val is None:
            return None, obl_src
        if st_val != "SATISFIED" or sat_by != evidence_id:
            return None, f"events[{obligation_id}]:{st_val}"
        return "CLOSED", f"state.evidence[{evidence_id}]+{obl_src}"
    return "CLOSED", f"state.evidence[{evidence_id}]"


def derive_release_verdict(
    state: Optional[S.EngineeringState],
    release_id: str,
) -> Tuple[str, str]:
    """Return ``(registry_verdict, raw_verdict)`` from typed ``state.release_evaluations``."""
    if not isinstance(state, S.EngineeringState) or type(release_id) is not str or not release_id:
        return "DENIED", "MISSING"
    rel_eval = state.release_evaluations.get(release_id)
    if rel_eval is None:
        return "DENIED", "MISSING"
    verdict_val = _enum_value(rel_eval.verdict)
    if verdict_val == "READY":
        return "ALLOW", "READY"
    if verdict_val in ("BLOCKED", "NOT_EVALUABLE"):
        return "DENIED", verdict_val
    return "DENIED", f"UNKNOWN:{verdict_val}"


def derive_release_bindings(
    state: Optional[S.EngineeringState],
    release_id: str,
) -> dict[str, str]:
    """Derive expected vs release ``policy_version`` and ``target_snapshot`` bindings."""
    out: dict[str, str] = {}
    if not isinstance(state, S.EngineeringState) or type(release_id) is not str or not release_id:
        return out
    rel = state.releases.get(release_id)
    if rel is None:
        return out
    if type(state.policy_version) is str and type(rel.release_policy_version) is str:
        out["expected_policy_version"] = state.policy_version
        out["release_policy_version"] = rel.release_policy_version
    cur_snap = state.target_snapshot
    asnap_id = rel.acceptance_snapshot_id
    if type(asnap_id) is str:
        asnap = state.acceptance_snapshots.get(asnap_id)
        if asnap is not None:
            rel_td = _digest_str(asnap.target_snapshot_digest)
            cur_td = _digest_str(S.target_snapshot_digest(cur_snap))
            if rel_td is not None and cur_td is not None:
                out["expected_target_snapshot"] = cur_td
                out["release_target_snapshot"] = rel_td
                return out
    exp_snap = cur_snap.snapshot_id
    rel_snap = rel.engineering_snapshot.snapshot_id
    if type(exp_snap) is str and type(rel_snap) is str:
        out["expected_target_snapshot"] = exp_snap
        out["release_target_snapshot"] = rel_snap
    return out
