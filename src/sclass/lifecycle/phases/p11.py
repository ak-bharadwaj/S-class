"""P11 Continuous Operation & Signal Re-entry phase pack (WI-250: PD-CH2-054)."""
from __future__ import annotations

from typing import Any, Mapping, Sequence, Tuple

from sclass.lifecycle.collectors.digests import is_canonical_digest
from sclass.lifecycle.import_graph import ImportGraph
from sclass.lifecycle.phases.base import PhaseResult, aggregate_phase_state, evaluate_must
from sclass.product.gate import GateOutput, GateState


def run_p11(
    *,
    digest_binding: str | None,
    source_event_ref: str | None,
    terminal_state: str | None,
    proposed_action: str = "propose_p0_reentry",
    import_graph: ImportGraph | None = None,
    changed_modules: Sequence[str] = (),
    authority: object | None,
) -> PhaseResult:
    """Evaluate PD-CH2-054 strictly through registry.evaluate and compute impacted modules."""
    payload: Mapping[str, Any] = {
        "digest_binding": digest_binding,
        "source_event_ref": source_event_ref,
        "terminal_state": terminal_state,
        "proposed_action": proposed_action,
    }
    raw_out = evaluate_must("PD-CH2-054", payload, authority=authority)
    digest_ok = is_canonical_digest(digest_binding)
    if raw_out.state is GateState.SATISFIED and not digest_ok:
        raw_out = GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-054",
            detail="P11 signal digest_binding must be canonical non-zero sha256",
            failures=["MISSING[PD-CH2-054]"],
        )
    outputs: Tuple[Tuple[str, GateOutput], ...] = (("PD-CH2-054", raw_out),)
    impacted: Tuple[str, ...] = ()
    if import_graph is not None and changed_modules:
        impacted = import_graph.impacted_by(changed_modules)
    return PhaseResult(
        phase="P11",
        state=aggregate_phase_state(outputs),
        gate_outputs=outputs,
        artifacts={
            "reentry_phase": "P0",
            "proposed_action": proposed_action,
            "impacted_modules": impacted,
            "digest_binding_valid": digest_ok,
        },
    )
