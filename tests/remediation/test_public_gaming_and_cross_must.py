"""Permanent PR-R regression tests for B6-03 (cross-MUST + F4 spoof) & B6-04 (public gaming + extra keys)."""
from __future__ import annotations

import copy
import csv
import pathlib
import sys

import pytest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
for _d in (REPO_ROOT, REPO_ROOT / "src", REPO_ROOT / "tools", REPO_ROOT / "tests/block2"):
    if str(_d) not in sys.path:
        sys.path.insert(0, str(_d))

from omission_matrix import load_all_happy_inputs  # noqa: E402
from sclass.product.gate import GateState  # noqa: E402
from sclass.product.registry import evaluate  # noqa: E402
from sclass.product.registry_single_dict_keys import SINGLE_DICT_ALLOWED_KEYS  # noqa: E402
from sclass.product.registry_table import REGISTRY_TABLE_ROWS  # noqa: E402
from tests.helpers.qualification_helpers import (  # noqa: E402
    attach_test_adapter_ref,
    test_only_registry_authority,
    use_test_only_qualified_registry,
)
from tools.public_gaming_scan import scan_public_gaming  # noqa: E402

HAPPY_BY_MUST = load_all_happy_inputs()
ROW_BY_MUST = {r["must_id"]: r for r in REGISTRY_TABLE_ROWS}


def test_public_gaming_audit_and_exemptions_csv_valid() -> None:
    audit_path = REPO_ROOT / "product" / "PUBLIC-GAMING-AUDIT.csv"
    exempt_path = REPO_ROOT / "product" / "PUBLIC-GAMING-EXEMPTIONS.csv"
    assert audit_path.exists()
    assert exempt_path.exists()

    with audit_path.open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) >= 43
    for row in rows:
        assert row["must_id"].startswith("PD-")
        assert row["master_quote"].strip()
        assert row["fix"].strip()
        assert row["test_name"].strip()

    with exempt_path.open(encoding="utf-8", newline="") as fh:
        exempt_rows = list(csv.DictReader(fh))
    assert exempt_rows == []


def test_cross_must_f_families_and_aliases_rejected() -> None:
    auth = test_only_registry_authority()
    groups = [
        ["PD-F1-001", "PD-F1-002", "PD-F1-003", "PD-F1-004", "PD-F1-005"],
        ["PD-F2-001", "PD-F2-002", "PD-F2-005"],
        ["PD-F3-001", "PD-F3-002"],
        ["PD-F4-001", "PD-F4-002", "PD-F4-003", "PD-F4-004", "PD-F4-005", "PD-F4-006"],
        ["PD-F5-001", "PD-F5-002", "PD-F5-003", "PD-F5-004", "PD-F5-005"],
        ["PD-F6-001", "PD-F6-002", "PD-F6-003", "PD-F6-004", "PD-F6-005", "PD-F6-006"],
        ["PD-F7-001", "PD-F7-002", "PD-F7-003", "PD-F7-004", "PD-F7-005"],
        ["PD-F8-001", "PD-F8-002", "PD-F8-003", "PD-F8-004"],
        ["PD-F9-001", "PD-F9-002", "PD-F9-003", "PD-F9-004", "PD-CH5-005"],
        ["PD-CH5-003", "PD-CH5-007"],
        ["PD-CH2-036", "PD-CH2-042"],
        ["PD-CH2-039", "PD-F7-006"],
        ["PD-CH2-051", "PD-CH2-006"],
        ["PD-CH3-017", "PD-F1-001"],
    ]
    with use_test_only_qualified_registry():
        for grp in groups:
            for target in grp:
                needs_engine = bool(ROW_BY_MUST[target]["needs_engine"])
                for donor in grp:
                    if donor == target:
                        continue
                    ev = copy.deepcopy(HAPPY_BY_MUST[donor])
                    if needs_engine:
                        ev = attach_test_adapter_ref(target, ev, needs_engine=True)
                    else:
                        ev.pop("adapter_ref", None)
                    out = evaluate(target, ev, authority=auth)
                    assert out.state != GateState.SATISFIED, (
                        f"Cross-MUST alias accepted: {donor} -> {target}: {out}"
                    )


def test_f4_recorded_lane_and_caller_profile_revision_rejected() -> None:
    auth = test_only_registry_authority()
    spoof = evaluate(
        "PD-F4-005",
        {
            "canonical_profile_revision": 1,
            "replayed_profile_revision": 1,
            "recorded_lane": "MICRO",
            "requested_lane": "MICRO",
            "risk_tier": "CRITICAL",
            "profile_derived_depth": "D4",
            "policy_floor": "CRITICAL",
        },
        authority=auth,
    )
    assert spoof.state != GateState.SATISFIED

    spoof_no_rev_key = evaluate(
        "PD-F4-005",
        {
            "replayed_profile_revision": 1,
            "recorded_lane": "MICRO",
            "requested_lane": "MICRO",
            "profile_derived_depth": "D4",
            "policy_floor": "D4",
        },
        authority=auth,
    )
    assert spoof_no_rev_key.state != GateState.SATISFIED


def test_public_gaming_empty_collections_rejected() -> None:
    auth = test_only_registry_authority()
    empty_cases = [
        ("PD-CH1-001", {"responsibilities": []}),
        ("PD-CH2-001", {"phase_sequence": []}),
        ("PD-CH2-005", {"skipped_phases": []}),
        ("PD-CH2-011", {"stack_pack_topology": [], "standard_phases": []}),
        ("PD-CH2-013", {"requirements": []}),
        ("PD-CH2-014", {"domain_entities": []}),
        ("PD-CH2-015", {"architecture_elements": []}),
        ("PD-CH2-016", {"material_dependencies": [], "represented_edges": []}),
        ("PD-CH2-020", {"invariants": []}),
        ("PD-CH2-021", {"constraints": []}),
        ("PD-CH2-022", {"change_surface_boundaries": [], "dependency_edges": []}),
        ("PD-CH2-023", {"data_flows": []}),
        ("PD-CH2-024", {"interfaces": []}),
        ("PD-CH2-026", {"adr_sources": []}),
        ("PD-CH2-032", {"tasks": []}),
        ("PD-CH2-033", {"test_delta_seq": []}),
        ("PD-CH2-038", {"delta_files": [], "declared_scope": []}),
        ("PD-CH2-039", {"claimed_symbols": []}),
        ("PD-CH2-050", {"rerun_results": []}),
        ("PD-CH2-052", {"required_p7_tasks": [], "aggregated_p7_tasks": [], "open_mandatory_findings": []}),
        ("PD-CH4-010", {"implementation_write_paths": [], "test_input_paths": []}),
        ("PD-CH4-014", {"observed_delta_paths": [], "authorized_write_paths": []}),
        ("PD-CH5-012", {"event_refs": []}),
        ("PD-F2-006", {"adapter_outputs": [], "reference_outputs": []}),
        ("PD-F8-002", {"items": [], "precedence": []}),
    ]
    with use_test_only_qualified_registry():
        for mid, patch in empty_cases:
            ev = copy.deepcopy(HAPPY_BY_MUST[mid])
            ev.update(patch)
            if ROW_BY_MUST[mid]["needs_engine"]:
                ev = attach_test_adapter_ref(mid, ev, needs_engine=True)
            out = evaluate(mid, ev, authority=auth)
            assert out.state != GateState.SATISFIED, f"{mid} accepted empty collection {patch}"


def test_public_gaming_numeric_and_cap_overrides_rejected() -> None:
    auth = test_only_registry_authority()
    cases = [
        ("PD-CH2-029", {"task_count": -1}),
        ("PD-CH2-029", {"task_units": -1}),
        (
            "PD-CH2-029",
            {
                "lane_type": "MICRO",
                "task_units": 999,
                "task_count": 999,
                "custom_caps": {"MICRO": {"max_task_units": 999, "max_task_count": 999}},
            },
        ),
        ("PD-CH2-043", {"required_floor": 0}),
        ("PD-CH2-043", {"required_floor": -1}),
        ("PD-CH2-056", {"min_index_coverage": 0.0, "index_coverage_ratio": 0.01}),
        ("PD-CH5-005", {"numerator": -1}),
        ("PD-CH5-010", {"retry_count": -1}),
        ("PD-CH5-010", {"elapsed_ms": -1}),
        ("PD-CH5-012", {"numerator": -1}),
        ("PD-CH9-006", {"minimum_per_stratum": 0, "stratum_counts": {"s1": 0}}),
        ("PD-CH10-013", {"oi_008_owner_reviews_count": 99}),
        ("PD-F5-003", {"elapsed_ms": -1}),
        ("PD-F9-004", {"agent_reported_cost": -1, "agent_reported_time_seconds": -1}),
    ]
    with use_test_only_qualified_registry():
        for mid, patch in cases:
            ev = copy.deepcopy(HAPPY_BY_MUST[mid])
            ev.update(patch)
            if ROW_BY_MUST[mid]["needs_engine"]:
                ev = attach_test_adapter_ref(mid, ev, needs_engine=True)
            out = evaluate(mid, ev, authority=auth)
            assert out.state != GateState.SATISFIED, f"{mid} accepted numeric/cap override {patch}"


def test_public_gaming_boolean_and_threshold_overrides_rejected() -> None:
    auth = test_only_registry_authority()
    cases = [
        ("PD-CH2-007", {"is_p8_repair": False}),
        ("PD-CH2-012", {"waiver_requested": False, "has_authorized_waiver_path": False}),
        ("PD-CH2-036", {"adapter_name": "fake_unqualified_adapter", "qualified_adapters": ["fake_unqualified_adapter"]}),
        ("PD-CH2-042", {"adapter_name": "fake_unqualified_adapter", "qualified_adapters": ["fake_unqualified_adapter"]}),
        ("PD-CH3-003", {"scope_changed": False}),
        ("PD-CH8-008", {"prevention_claimed": False}),
        ("PD-F10-006", {"is_critical_lane": False}),
    ]
    with use_test_only_qualified_registry():
        for mid, patch in cases:
            ev = copy.deepcopy(HAPPY_BY_MUST[mid])
            ev.update(patch)
            if ROW_BY_MUST[mid]["needs_engine"]:
                ev = attach_test_adapter_ref(mid, ev, needs_engine=True)
            out = evaluate(mid, ev, authority=auth)
            assert out.state != GateState.SATISFIED, f"{mid} accepted boolean/threshold override {patch}"


def test_public_gaming_extra_triage_vectors_rejected() -> None:
    auth = test_only_registry_authority()
    assert evaluate("PD-CH2-003", {}, authority=auth).state == GateState.MISSING
    assert evaluate("PD-CH2-003", {"earlier_phase_status": {}}, authority=auth).state == GateState.MISSING
    unk = evaluate("PD-CH2-008", {"trigger_type": "bogus_trigger", "target_phase": "INVALID_PHASE"}, authority=auth)
    assert unk.state == GateState.MISSING
    unk_trig_only = evaluate("PD-CH2-008", {"trigger_type": "bogus_trigger", "target_phase": "P1"}, authority=auth)
    assert unk_trig_only.state == GateState.MISSING
    p51 = evaluate("PD-CH2-051", {"retry_budget_remaining": 2}, authority=auth)
    assert p51.state != GateState.SATISFIED
    f10 = evaluate(
        "PD-F10-003",
        {**copy.deepcopy(HAPPY_BY_MUST["PD-F10-003"]), "evidence_adapter_digest": "0", "current_adapter_digest": "0"},
        authority=auth,
    )
    assert f10.state == GateState.MISSING


def test_single_dict_evaluators_reject_unknown_extra_keys() -> None:
    auth = test_only_registry_authority()
    sd_rows = [r for r in REGISTRY_TABLE_ROWS if r["single_dict_param"]]
    assert set(SINGLE_DICT_ALLOWED_KEYS.keys()) == {r["must_id"] for r in sd_rows}
    with use_test_only_qualified_registry():
        for r in sd_rows:
            mid = r["must_id"]
            ev = copy.deepcopy(HAPPY_BY_MUST[mid])
            if r["needs_engine"]:
                ev = attach_test_adapter_ref(mid, ev, needs_engine=True)
            ev["__gaming_extra__"] = "SATISFIED"
            out = evaluate(mid, ev, authority=auth)
            assert out.state == GateState.MISSING, f"{mid} accepted __gaming_extra__"
            assert "unexpected evidence key" in out.detail


def test_public_gaming_scan_full_matrix_zero_unexpected() -> None:
    res = scan_public_gaming()
    assert res["ok"], res
    assert res["unexpected_satisfied_count"] == 0, res["unexpected_satisfied"]
