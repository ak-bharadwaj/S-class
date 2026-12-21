#!/usr/bin/env python3
"""Permanent Public Gaming Scanner across all 195 active MUSTs via registry.evaluate.

Covers:
  - empty_dict ({})
  - empty_list (non-empty list/tuple fields replaced with [])
  - neg_int (positive int fields replaced with -1)
  - threshold_override (minimum_per_stratum, min_index_coverage, min_samples, max_p99_ms,
    budget_limit, required_floor, oi_008_owner_reviews_count, qualified_adapters,
    is_critical_lane, is_p8_repair, prevention_claimed, waiver_requested, scope_changed, custom_caps)
  - unknown_enum (PD-CH2-008 bogus trigger/phase)
  - extra_key (__gaming_extra__='SATISFIED' across all 195 MUSTs)
  - bare_zero_digest (PD-F10-003 bare '0' digests)
  - f4_recorded_lane_spoof (PD-F4-005 MICRO on CRITICAL/D4)

Wired into tools/closure/run_all.py and tests/remediation/test_public_gaming_and_cross_must.py.
"""
from __future__ import annotations

import copy
import csv
import pathlib
import sys
from typing import Any, Dict, List, Set, Tuple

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
from sclass.config.canonical import AuthorityClass, Phase  # noqa: E402
from sclass.product.artifacts import WorkType  # noqa: E402
from sclass.product.f4_lane_selection import DepthLevel, Lane  # noqa: E402
from sclass.product.gate import GateState  # noqa: E402
from sclass.product.predicate_evaluator import BaseResult, Classification  # noqa: E402
from sclass.product.registry import evaluate  # noqa: E402
from sclass.product.registry_table import REGISTRY_TABLE_ROWS  # noqa: E402
from tests.helpers.qualification_helpers import (  # noqa: E402
    attach_test_adapter_ref,
    test_only_registry_authority,
    use_test_only_qualified_registry,
)

EXEMPTIONS_PATH = REPO_ROOT / "product" / "PUBLIC-GAMING-EXEMPTIONS.csv"

THRESHOLD_OVERRIDES: Dict[str, Any] = {
    "minimum_per_stratum": 0,
    "min_index_coverage": 0.0,
    "min_samples": 0,
    "max_p99_ms": 999999999,
    "budget_limit": 999999999,
    "required_floor": 0,
    "oi_008_owner_reviews_count": 99,
    "qualified_adapters": ["fake_unqualified_adapter"],
    "is_critical_lane": False,
    "is_p8_repair": False,
    "prevention_claimed": False,
    "waiver_requested": False,
    "scope_changed": False,
    "custom_caps": {"MICRO": {"max_task_units": 999, "max_task_count": 999}},
}


def load_exemptions(path: pathlib.Path = EXEMPTIONS_PATH) -> Set[Tuple[str, str, str]]:
    """Return set of (must_id, probe_class, field) exemptions."""
    if not path.exists():
        return set()
    with path.open(encoding="utf-8", newline="") as fh:
        return {
            (r["must_id"].strip(), r["probe_class"].strip(), r["field"].strip())
            for r in csv.DictReader(fh)
            if r.get("must_id", "").strip()
        }


def scan_public_gaming() -> Dict[str, Any]:
    """Run all public-gaming probe classes across all 195 active MUSTs."""
    happy_map = load_all_happy_inputs()
    row_by_id = {r["must_id"]: r for r in REGISTRY_TABLE_ROWS}
    exemptions = load_exemptions()
    auth = test_only_registry_authority()

    probes_executed = 0
    rejected = 0
    exempt_hits: List[Tuple[str, str, str]] = []
    unexpected_satisfied: List[Tuple[str, str, str]] = []

    def _record(must_id: str, probe_class: str, field: str, payload: Dict[str, Any]) -> None:
        nonlocal probes_executed, rejected
        probes_executed += 1
        try:
            out = evaluate(must_id, payload, authority=auth)
        except Exception:
            rejected += 1
            return
        if out.state == GateState.SATISFIED:
            if (must_id, probe_class, field) in exemptions:
                exempt_hits.append((must_id, probe_class, field))
            else:
                unexpected_satisfied.append((must_id, probe_class, field))
        else:
            rejected += 1

    with use_test_only_qualified_registry():
        for mid, r in sorted(row_by_id.items()):
            happy = copy.deepcopy(happy_map.get(mid, {}))
            if r["needs_engine"] and "adapter_ref" not in happy:
                happy = attach_test_adapter_ref(mid, happy)

            # 1. empty_dict
            _record(mid, "empty_dict", "*", {})

            # 2. empty_list (each non-empty list/tuple field cleared one at a time, plus all cleared)
            pe_all = copy.deepcopy(happy)
            list_fields: List[str] = []
            for k, v in list(happy.items()):
                if k != "adapter_ref" and isinstance(v, (list, tuple)) and len(v) > 0:
                    list_fields.append(k)
                    pe_one = copy.deepcopy(happy)
                    pe_one[k] = []
                    _record(mid, "empty_list", k, pe_one)
                    pe_all[k] = []
            if len(list_fields) > 1:
                _record(mid, "empty_list", ",".join(list_fields), pe_all)

            # 3. threshold_override
            allowed_params = (set(r["param_names"]) - {"authority", "caller_authority"}) | set(happy.keys())
            for tk, tv in THRESHOLD_OVERRIDES.items():
                if tk in allowed_params:
                    pt = copy.deepcopy(happy)
                    pt[tk] = tv
                    if tk == "qualified_adapters":
                        pt["adapter_name"] = "fake_unqualified_adapter"
                    if tk == "minimum_per_stratum":
                        pt["stratum_counts"] = {"s1": 0}
                    if tk == "min_index_coverage":
                        pt["index_coverage_ratio"] = 0.01
                    if tk == "custom_caps":
                        pt["task_units"] = 999
                        pt["task_count"] = 999
                    _record(mid, "threshold_override", tk, pt)

            # 4. neg_int
            for k, v in list(happy.items()):
                if type(v) is int and v > 0:
                    pn = copy.deepcopy(happy)
                    pn[k] = -1
                    _record(mid, "neg_int", k, pn)

            # 5. extra_key
            px = copy.deepcopy(happy)
            px["__gaming_extra__"] = "SATISFIED"
            _record(mid, "extra_key", "__gaming_extra__", px)

        # 6. Extra triage vectors
        _record(
            "PD-CH2-008",
            "unknown_enum",
            "trigger_type,target_phase",
            {"trigger_type": "bogus_trigger", "target_phase": "INVALID_PHASE"},
        )
        _record(
            "PD-F10-003",
            "bare_zero_digest",
            "evidence_adapter_digest,current_adapter_digest",
            {
                **copy.deepcopy(happy_map["PD-F10-003"]),
                "evidence_adapter_digest": "0",
                "current_adapter_digest": "0",
            },
        )
        _record(
            "PD-F4-005",
            "f4_recorded_lane_spoof",
            "recorded_lane",
            {
                "replayed_profile_revision": 1,
                "recorded_lane": "MICRO",
                "requested_lane": "MICRO",
                "risk_tier": "CRITICAL",
                "profile_derived_depth": "D4",
                "policy_floor": "CRITICAL",
            },
        )
        # 7. Enum-typed input probes (X3-F1: PEP 663 str(StrEnum) downgrade guard)
        _record(
            "PD-F4-006",
            "enum_depth_downgrade_spoof",
            "policy_floor,profile_depth,claimed_effective_depth",
            {
                "policy_floor": DepthLevel.D2,
                "profile_depth": DepthLevel.D3,
                "claimed_effective_depth": "D0",
            },
        )
        _record(
            "PD-F4-006",
            "enum_depth_bool_input",
            "policy_floor,profile_depth",
            {
                "policy_floor": True,
                "profile_depth": DepthLevel.D3,
                "claimed_effective_depth": "D0",
            },
        )
        _record(
            "PD-F4-005",
            "enum_recorded_lane_spoof",
            "recorded_lane,profile_derived_depth",
            {
                "replayed_profile_revision": 1,
                "recorded_lane": Lane.MICRO,
                "requested_lane": Lane.MICRO,
                "profile_derived_depth": DepthLevel.D4,
            },
        )
        _record(
            "PD-CH1-005",
            "enum_self_asserted_authority",
            "authority_class",
            {
                "authority_class": AuthorityClass.DOCUMENTATION,
                "artifact_type": "design_note",
                "self_asserted_trust": True,
            },
        )
        _record(
            "PD-CH1-007",
            "enum_work_type_removes_control",
            "work_type",
            {
                "work_type": WorkType.FEATURE,
                "domain": "general",
                "removes_mandatory_control": True,
            },
        )
        _record(
            "PD-F2-003",
            "enum_base_result_budget_expired",
            "base_result",
            {
                "base_result": BaseResult.SAT,
                "budget_expired": True,
            },
        )
        _record(
            "PD-F2-004",
            "enum_classification_domain_mismatch",
            "classification",
            {
                "classification": Classification.EQUIVALENT,
                "domain_bounds_matched": False,
            },
        )
        _record(
            "PD-CH2-008",
            "enum_phase_invalid_trigger",
            "target_phase",
            {
                "trigger_type": "bogus_trigger",
                "target_phase": Phase.P5,
            },
        )

    return {
        "ok": len(unexpected_satisfied) == 0,
        "musts": len(row_by_id),
        "probes": probes_executed,
        "rejected": rejected,
        "exempt": len(exempt_hits),
        "unexpected_satisfied_count": len(unexpected_satisfied),
        "unexpected_satisfied": [f"{m}:{c}:{f}" for m, c, f in unexpected_satisfied],
    }


def main() -> int:
    res = scan_public_gaming()
    print(
        f"PUBLIC_GAMING_SCAN: MUSTs={res['musts']} probes={res['probes']} "
        f"rejected={res['rejected']} exempt={res['exempt']} "
        f"unexpected_SATISFIED={res['unexpected_satisfied_count']}"
    )
    for item in res["unexpected_satisfied"]:
        print(f"  UNEXPECTED_SATISFIED: {item}")
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
