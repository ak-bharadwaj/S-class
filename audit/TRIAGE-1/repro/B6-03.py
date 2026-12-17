#!/usr/bin/env python3
from __future__ import annotations
import sys
from pathlib import Path
REPO = Path(__file__).resolve().parents[3]
for _p in reversed((REPO / "src", REPO / "10-CONFORMANCE", REPO / "20-RUNTIME", REPO, REPO / "tools", REPO / "tests/block2")):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from omission_matrix import load_all_happy_inputs
from sclass.product.gate import GateState
from sclass.product.registry import evaluate
from sclass.product.registry_table import REGISTRY_TABLE_ROWS
from tests.helpers.qualification_helpers import attach_test_adapter_ref, test_only_registry_authority, use_test_only_qualified_registry

happy = load_all_happy_inputs()
rows = {r["must_id"]: r for r in REGISTRY_TABLE_ROWS}
auth = test_only_registry_authority()
families = [
    ["PD-F1-001","PD-F1-002","PD-F1-003","PD-F1-004","PD-F1-005"],
    ["PD-F2-001","PD-F2-002","PD-F2-005"],
    ["PD-F3-001","PD-F3-002"],
    ["PD-F4-001","PD-F4-002","PD-F4-003","PD-F4-004","PD-F4-005"],
    ["PD-F5-001","PD-F5-002","PD-F5-003","PD-F5-004","PD-F5-005"],
    ["PD-F6-001","PD-F6-002","PD-F6-003","PD-F6-004","PD-F6-005","PD-F6-006"],
    ["PD-F7-001","PD-F7-002","PD-F7-003","PD-F7-004","PD-F7-005"],
    ["PD-F8-001","PD-F8-002","PD-F8-003","PD-F8-004"],
    ["PD-F9-001","PD-F9-002","PD-F9-003","PD-F9-004"],
]
with use_test_only_qualified_registry():
    cross = 0
    for grp in families:
        for t in grp:
            for d in grp:
                if t == d: continue
                ev = attach_test_adapter_ref(t, happy[d], needs_engine=bool(rows[t]["needs_engine"]))
                if evaluate(t, ev, authority=auth).state == GateState.SATISFIED:
                    cross += 1
    spoof = evaluate("PD-F4-005", {
        "canonical_profile_revision": 1, "replayed_profile_revision": 1,
        "recorded_lane": "MICRO", "requested_lane": "MICRO",
        "risk_tier": "CRITICAL", "profile_derived_depth": "D4", "policy_floor": "CRITICAL",
    }, authority=auth)
    print(f"B6-03 cross_must_accepts_via_registry={cross} recorded_lane_MICRO_on_CRITICAL={spoof.state.value}")
    sys.exit(1 if (cross == 131 and spoof.state == GateState.SATISFIED) else 0)
