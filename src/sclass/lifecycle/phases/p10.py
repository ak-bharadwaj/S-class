"""P10 Delivery & Release phase pack (WI-250: PD-CH2-053, R34-05/06, DEBT-15).

Derives the release verdict strictly from canonical state.release_evaluations[release_id].verdict
(READY -> ALLOW; BLOCKED / NOT_EVALUABLE / missing -> DENIED) and verifies release policy_version
and target_snapshot bindings against current canonical state (SD-12).
"""
from __future__ import annotations

from typing import Any, Mapping, Tuple

import sclass_semantics_v6_0_1 as S

from sclass.lifecycle.phases.base import PhaseResult, aggregate_phase_state, evaluate_must
from sclass.product.gate import GateOutput, GateState


def _digest_str(val: Any) -> str | None:
    if val is None:
        return None
    if type(val) is str:
        return val
    inner = getattr(val, "value", None)
    if type(inner) is str:
        return inner
    return None


def _derive_release_verdict(state: Any, release_id: str) -> Tuple[str, str]:
    """Map canonical state.release_evaluations[release_id].verdict to (registry_verdict, raw_verdict)."""
    if state is None or type(release_id) is not str or not release_id:
        return "DENIED", "MISSING"
    evals = state.release_evaluations
    rel_eval = evals.get(release_id) if hasattr(evals, "get") else None
    if rel_eval is None:
        return "DENIED", "MISSING"
    verdict = getattr(rel_eval, "verdict", None)
    verdict_val = verdict.value if hasattr(verdict, "value") else str(verdict)
    if verdict_val == "READY":
        return "ALLOW", "READY"
    if verdict_val in ("BLOCKED", "NOT_EVALUABLE"):
        return "DENIED", verdict_val
    return "DENIED", f"UNKNOWN:{verdict_val}"


def _derive_release_bindings(state: Any, release_id: str) -> dict[str, str]:
    """Derive expected vs release policy_version and target_snapshot bindings from canonical state."""
    out: dict[str, str] = {}
    if state is None or type(release_id) is not str or not release_id:
        return out
    releases = getattr(state, "releases", None)
    rel = releases.get(release_id) if hasattr(releases, "get") else None
    if rel is None:
        return out
    exp_pol = getattr(state, "policy_version", None)
    rel_pol = getattr(rel, "release_policy_version", None)
    if type(exp_pol) is str and type(rel_pol) is str:
        out["expected_policy_version"] = exp_pol
        out["release_policy_version"] = rel_pol
    cur_snap = getattr(state, "target_snapshot", None)
    acc_snaps = getattr(state, "acceptance_snapshots", None)
    asnap_id = getattr(rel, "acceptance_snapshot_id", None)
    if (
        cur_snap is not None
        and hasattr(acc_snaps, "get")
        and type(asnap_id) is str
        and acc_snaps.get(asnap_id) is not None
    ):
        asnap = acc_snaps.get(asnap_id)
        rel_td = _digest_str(getattr(asnap, "target_snapshot_digest", None))
        if rel_td is not None:
            cur_td = _digest_str(S.target_snapshot_digest(cur_snap))
            if cur_td is not None:
                out["expected_target_snapshot"] = cur_td
                out["release_target_snapshot"] = rel_td
                return out
    eng_snap = getattr(rel, "engineering_snapshot", None)
    exp_snap = getattr(cur_snap, "snapshot_id", None) if cur_snap is not None else None
    rel_snap = getattr(eng_snap, "snapshot_id", None) if eng_snap is not None else None
    if type(exp_snap) is str and type(rel_snap) is str:
        out["expected_target_snapshot"] = exp_snap
        out["release_target_snapshot"] = rel_snap
    return out


def run_p10(
    *,
    state: Any,
    release_id: str,
    product_checks_pass: bool = True,
    detail: str = "",
    provenance: Tuple[Any, ...] = (),
    authority: object | None,
) -> PhaseResult:
    """Evaluate PD-CH2-053 strictly through registry.evaluate using canonical release evaluation state.

    Enforces SD-12 (policy_version & target_snapshot binding check), DEBT-15 (non-empty provenance
    fails closed), and R34-05/06 (combined DENIED maps to GateState.MISSING with explain.combined="DENIED").
    """
    registry_verdict, raw_verdict = _derive_release_verdict(state, release_id)
    bindings = _derive_release_bindings(state, release_id)
    ev: dict[str, Any] = {
        "kernel_release_evaluation": registry_verdict,
        "product_checks_pass": product_checks_pass,
        "detail": detail,
        **bindings,
    }
    raw_out = evaluate_must("PD-CH2-053", ev, authority=authority)
    outputs: Tuple[Tuple[str, GateOutput], ...] = (("PD-CH2-053", raw_out),)
    agg = aggregate_phase_state(outputs)
    explain = dict(raw_out.explain)
    if agg is GateState.MISSING:
        explain.setdefault("combined", "DENIED")
        explain.setdefault("action_result", "BLOCKED")
    if raw_verdict == "MISSING":
        explain["reason"] = "MISSING_RELEASE_EVALUATION"
    if provenance:
        agg = GateState.MISSING
        explain["debt_15_provenance"] = "NON_EMPTY_PROVENANCE_DENIED"
    return PhaseResult(
        phase="P10",
        state=agg,
        gate_outputs=outputs,
        artifacts={
            "release_id": release_id,
            "kernel_verdict": raw_verdict,
            "bindings": bindings,
            "explain": explain,
            "provenance_empty": len(provenance) == 0,
        },
    )
