"""M2 Permanent Class-Wide Zero-Digest & Type-Confused Digest Substitution Guard."""
from __future__ import annotations

import copy
from typing import Any, Mapping, Optional

from sclass.product.gate import GateOutput, GateState
from tools.zero_digest_substitution_scan import (
    load_zero_digest_exemptions,
    run_zero_digest_substitution_scan,
    set_value_at_path,
)
from omission_matrix import load_all_happy_inputs
from sclass.product.registry import evaluate
from tests.helpers.qualification_helpers import test_only_registry_authority


def test_zero_digest_substitution_scan_accepts_zero() -> None:
    res = run_zero_digest_substitution_scan()
    assert res["musts_total_happy"] == 195
    assert res["musts_scanned_with_digests"] >= 20
    assert res["accepted_count"] == 0, f"Zero-digest accepted: {res['accepted']}"
    assert res["type_confused_accepted_count"] == 0, (
        f"Type-confused digest accepted: {res['type_confused_accepted']}"
    )
    assert res["ok"] is True


def test_zero_digest_exemptions_table_verified() -> None:
    exemptions = load_zero_digest_exemptions()
    happy = load_all_happy_inputs()
    auth = test_only_registry_authority()
    for (mid, path), reason in exemptions.items():
        assert reason, f"Exemption for {(mid, path)} must include a non-empty reason"
        ev = copy.deepcopy(happy[mid])
        mut = set_value_at_path(ev, path, "sha256:" + "0" * 64)
        base = evaluate(mid, ev, authority=auth)
        out = evaluate(mid, mut, authority=auth)
        assert out.state == base.state, f"Exempted {(mid, path)} changed gate state!"


def test_zero_digest_scanner_catches_seeded_fail_open() -> None:
    def _leaky_eval(must_id: str, evidence: Mapping[str, Any], *, authority: Optional[object] = None) -> GateOutput:
        return GateOutput(state=GateState.SATISFIED, must_id=must_id, detail="seeded fail-open")

    res = run_zero_digest_substitution_scan(
        happy_inputs={"PD-CH7-012": load_all_happy_inputs()["PD-CH7-012"]},
        evaluator_fn=_leaky_eval,
        exemptions={},
    )
    assert res["ok"] is False
    assert res["accepted_count"] >= 2
    assert res["type_confused_accepted_count"] >= 10
