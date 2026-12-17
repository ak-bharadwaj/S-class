#!/usr/bin/env python3
from __future__ import annotations
import sys
from pathlib import Path
REPO = Path(__file__).resolve().parents[3]
for _p in reversed((REPO / "src", REPO / "10-CONFORMANCE", REPO / "20-RUNTIME", REPO, REPO / "tools", REPO / "tests/block2")):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import copy
from omission_matrix import load_all_happy_inputs
from sclass.product.gate import GateState
from sclass.product.registry import evaluate
from sclass.product.registry_table import REGISTRY_TABLE_ROWS
from tests.helpers.qualification_helpers import attach_test_adapter_ref, test_only_registry_authority, use_test_only_qualified_registry

happy_map = load_all_happy_inputs()
row_by_id = {r["must_id"]: r for r in REGISTRY_TABLE_ROWS}
auth = test_only_registry_authority()
threshold_overrides = {
    "minimum_per_stratum": 0, "min_index_coverage": 0.0, "min_samples": 0,
    "max_p99_ms": 999999999, "budget_limit": 999999999, "required_floor": 0,
    "oi_008_owner_reviews_count": 99, "qualified_adapters": ["fake_unqualified_adapter"],
    "is_critical_lane": False, "is_p8_repair": False, "prevention_claimed": False,
    "waiver_requested": False, "scope_changed": False,
}
with use_test_only_qualified_registry():
    core_hits = set()
    for mid, r in sorted(row_by_id.items()):
        happy = copy.deepcopy(happy_map.get(mid, {}))
        if r["needs_engine"] and "adapter_ref" not in happy:
            happy = attach_test_adapter_ref(mid, happy)
        if evaluate(mid, {}, authority=auth).state == GateState.SATISFIED:
            core_hits.add(mid)
        pe = copy.deepcopy(happy)
        ch = False
        for k, v in list(pe.items()):
            if k != "adapter_ref" and isinstance(v, (list, tuple)) and len(v) > 0:
                pe[k] = []
                ch = True
        if ch and evaluate(mid, pe, authority=auth).state == GateState.SATISFIED:
            core_hits.add(mid)
        for tk, tv in threshold_overrides.items():
            if tk in (set(r["param_names"]) - {"authority", "caller_authority"}) or tk in happy:
                pt = copy.deepcopy(happy)
                pt[tk] = tv
                if tk == "qualified_adapters": pt["adapter_name"] = "fake_unqualified_adapter"
                if tk == "minimum_per_stratum": pt["stratum_counts"] = {"s1": 0}
                if tk == "min_index_coverage": pt["index_coverage_ratio"] = 0.01
                if evaluate(mid, pt, authority=auth).state == GateState.SATISFIED:
                    core_hits.add(mid)
        for k, v in list(happy.items()):
            if type(v) is int and v > 0:
                pn = copy.deepcopy(happy)
                pn[k] = -1
                if evaluate(mid, pn, authority=auth).state == GateState.SATISFIED:
                    core_hits.add(mid)
    unk_trig = evaluate("PD-CH2-008", {"trigger_type": "bogus_trigger", "target_phase": "INVALID_PHASE"}, authority=auth)
    cust_caps = evaluate("PD-CH2-029", {"lane_type": "MICRO", "task_units": 999, "task_count": 999, "custom_caps": {"MICRO": {"max_task_units": 999, "max_task_count": 999}}}, authority=auth)
    f10_003 = evaluate("PD-F10-003", {**happy_map["PD-F10-003"], "evidence_adapter_digest": "0", "current_adapter_digest": "0"}, authority=auth)
    print(f"B6-04 core_public_gaming_musts={len(core_hits)} ch2_008_unk={unk_trig.state.value} ch2_029_custom_caps={cust_caps.state.value} f10_003_zero_dig={f10_003.state.value}")
    sys.exit(1 if len(core_hits) > 0 else 0)
