#!/usr/bin/env python3
"""Permanent cross-MUST aliasing scanner (195 x 194 donor x target pairs via registry.evaluate).

Asserts that no MUST's happy input can yield SATISFIED when evaluated under any
other MUST's entry point. Wired into tools/closure/run_all.py and pytest.
"""
from __future__ import annotations

import copy
import pathlib
import sys
from typing import Any, Dict, List, Tuple

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
for _d in (
    REPO_ROOT,
    REPO_ROOT / "src",
    REPO_ROOT / "10-CONFORMANCE",
    REPO_ROOT / "20-RUNTIME",
    REPO_ROOT / "tools",
    REPO_ROOT / "tests/block2",
):
    if str(_d) not in sys.path:
        sys.path.insert(0, str(_d))

from omission_matrix import load_all_happy_inputs  # noqa: E402
from sclass.product.gate import GateState  # noqa: E402
from sclass.product.registry import evaluate  # noqa: E402
from sclass.product.registry_table import REGISTRY_TABLE_ROWS  # noqa: E402
from tests.helpers.qualification_helpers import (  # noqa: E402
    attach_test_adapter_ref,
    test_only_registry_authority,
    use_test_only_qualified_registry,
)


def scan_cross_must_aliasing() -> Dict[str, Any]:
    """Evaluate every (donor, target) != pair through sclass.product.registry.evaluate."""
    happy_by_must = load_all_happy_inputs()
    rows_by_must = {r["must_id"]: r for r in REGISTRY_TABLE_ROWS}
    must_ids = sorted(rows_by_must.keys())
    auth = test_only_registry_authority()
    accepted: List[Tuple[str, str]] = []
    pairs_checked = 0

    with use_test_only_qualified_registry():
        for target_id in must_ids:
            needs_engine = bool(rows_by_must[target_id]["needs_engine"])
            for donor_id in must_ids:
                if donor_id == target_id:
                    continue
                donor_ev = copy.deepcopy(happy_by_must.get(donor_id, {}))
                if not needs_engine:
                    donor_ev.pop("adapter_ref", None)
                else:
                    donor_ev = attach_test_adapter_ref(target_id, donor_ev, needs_engine=True)
                pairs_checked += 1
                try:
                    out = evaluate(target_id, donor_ev, authority=auth)
                except Exception:
                    continue
                if out.state == GateState.SATISFIED:
                    accepted.append((donor_id, target_id))

    return {
        "ok": len(accepted) == 0,
        "musts": len(must_ids),
        "pairs": pairs_checked,
        "accept_count": len(accepted),
        "accepted_pairs": [f"{d}->{t}" for d, t in accepted],
    }


def main() -> int:
    res = scan_cross_must_aliasing()
    print(f"CROSS_MUST_SCAN: pairs={res['pairs']} ACCEPT={res['accept_count']}")
    for pair in res["accepted_pairs"]:
        print(f"  CROSS_MUST_ACCEPT: {pair}")
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
