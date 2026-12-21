"""X3 Batch B1: Exact-outcome mutation-kill and branch-closure tests for f4_lane_selection.py."""
from __future__ import annotations

import pytest

from sclass.config.canonical import QUALIFIED_EVALUATOR_BOUNDARY
from sclass.product.f4_lane_selection import (
    BUDGET_TABLE,
    INDEPENDENCE_FLOOR_TABLE,
    BudgetTriple,
    DepthLevel,
    EscalationRecord,
    Lane,
    compute_lane,
    evaluate_f4_lane_selection,
    get_depth_budget,
    record_lane_escalation,
    replay_lane,
    resolve_effective_depth,
)
from sclass.product.gate import GateState


def _base_micro() -> dict[str, object]:
    return {
        "depth_dimensions": {"planning": "D1"},
        "risk_tier": "LOW",
        "failure_impact": "LOW",
        "regulatory_sensitivity": "NONE",
        "required_independence": "NONE",
        "irreversibility": False,
        "rollback_capability": True,
        "estimated_files": 2,
        "modules": 1,
        "security_sensitivity": "NONE",
        "change_surface": {},
        "api_change": False,
        "data_model_change": False,
        "external_effects": {},
    }


def test_lane_depth_enums_tables_and_ordering_exact() -> None:
    assert Lane.MICRO.value == "MICRO"
    assert Lane.STANDARD.value == "STANDARD"
    assert Lane.CRITICAL.value == "CRITICAL"
    assert Lane.MICRO.rank == 0
    assert Lane.STANDARD.rank == 1
    assert Lane.CRITICAL.rank == 2

    # Lane comparisons against Lane and str (all 4 dunders)
    assert (Lane.MICRO < Lane.STANDARD) is True
    assert (Lane.STANDARD < Lane.MICRO) is False
    assert (Lane.MICRO < "standard") is True
    assert (Lane.STANDARD < "micro") is False
    assert (Lane.MICRO <= Lane.MICRO) is True
    assert (Lane.STANDARD <= Lane.MICRO) is False
    assert (Lane.MICRO <= "micro") is True
    assert (Lane.STANDARD <= "micro") is False
    assert (Lane.CRITICAL > Lane.STANDARD) is True
    assert (Lane.STANDARD > Lane.CRITICAL) is False
    assert (Lane.CRITICAL > "standard") is True
    assert (Lane.STANDARD > "critical") is False
    assert (Lane.CRITICAL >= Lane.CRITICAL) is True
    assert (Lane.STANDARD >= Lane.CRITICAL) is False
    assert (Lane.CRITICAL >= "critical") is True
    assert (Lane.STANDARD >= "critical") is False

    # NotImplemented branch on incompatible types
    assert Lane.MICRO.__lt__(123) is NotImplemented
    assert Lane.MICRO.__le__(123) is NotImplemented
    assert Lane.MICRO.__gt__(123) is NotImplemented
    assert Lane.MICRO.__ge__(123) is NotImplemented
    with pytest.raises(TypeError):
        _ = Lane.MICRO < 123  # type: ignore[operator]

    # DepthLevel values and levels
    expected_levels = {"D0": 0, "D1": 1, "D2": 2, "D3": 3, "D4": 4, "D5": 5}
    for name, lvl in expected_levels.items():
        dl = DepthLevel[name]
        assert dl.value == name
        assert dl.level == lvl

    # Exact BUDGET_TABLE triples
    assert BUDGET_TABLE == {
        "D0": BudgetTriple("D0", 32, "EVAL-TINY", 0),
        "D1": BudgetTriple("D1", 128, "EVAL-SMALL", 0),
        "D2": BudgetTriple("D2", 1024, "EVAL-MEDIUM", 1),
        "D3": BudgetTriple("D3", 8192, "EVAL-LARGE", 2),
        "D4": BudgetTriple("D4", 65536, "EVAL-CRITICAL", 3),
        "D5": BudgetTriple("D5", 262144, "EVAL-CRITICAL-PLUS", 4),
    }

    # Exact INDEPENDENCE_FLOOR_TABLE strings
    assert INDEPENDENCE_FLOOR_TABLE == {
        "D0": "Record applicable common-cause dimensions; no additional independent verifier floor unless policy requires it.",
        "D1": "Track model/provider/version and context lineage.",
        "D2": "Require separation across model/provider/version and prompt/context/toolchain.",
        "D3": "Require D2 plus execution-environment separation.",
        "D4": "Require D3 plus common-test-generation separation and a qualified independent verifier where required by the obligation.",
        "D5": "Require all D4 dimensions plus human/policy control at the critical gate when applicable.",
    }

    # Exact escalation record & default authorized_decision
    rec = record_lane_escalation(8, "STANDARD", "CRITICAL", "sec change")
    assert rec == EscalationRecord(8, "STANDARD", "CRITICAL", "sec change", None)
    rec2 = record_lane_escalation(9, "MICRO", "STANDARD", "api", authorized_decision="DEC-9")
    assert rec2.authorized_decision == "DEC-9"


def test_parse_depth_resolve_effective_and_budget_exact() -> None:
    assert get_depth_budget("D0") == BUDGET_TABLE["D0"]
    assert get_depth_budget(" d2 ") == BUDGET_TABLE["D2"]
    assert get_depth_budget(DepthLevel.D4) == BUDGET_TABLE["D4"]
    assert get_depth_budget("3") == BUDGET_TABLE["D3"]
    assert get_depth_budget("0") == BUDGET_TABLE["D0"]
    assert get_depth_budget("5") == BUDGET_TABLE["D5"]

    for bad in ("D6", "D999", "6", "-1", "bad", True, False, 3, None):
        with pytest.raises(ValueError):
            get_depth_budget(bad)  # type: ignore[arg-type]

    assert resolve_effective_depth("D1", "D3") == ("D3", INDEPENDENCE_FLOOR_TABLE["D3"])
    assert resolve_effective_depth(DepthLevel.D4, "D1") == ("D4", INDEPENDENCE_FLOOR_TABLE["D4"])
    assert resolve_effective_depth("0", "0") == ("D0", INDEPENDENCE_FLOOR_TABLE["D0"])
    assert resolve_effective_depth("D2", "D2") == ("D2", INDEPENDENCE_FLOOR_TABLE["D2"])


def test_compute_lane_precedence_and_all_micro_ineligibility_flags() -> None:
    # Base micro-eligible
    assert compute_lane(_base_micro()) is Lane.MICRO
    # Non-dict depth_dimensions/change_surface/external_effects stay MICRO
    p = _base_micro()
    p["depth_dimensions"] = "not-a-dict"
    p["change_surface"] = "not-a-dict"
    p["external_effects"] = "not-a-dict"
    assert compute_lane(p) is Lane.MICRO

    # Depth escalation from depth_dimensions, profile_derived_depth, policy_floor arg, payload policy_floor
    p = _base_micro()
    p["depth_dimensions"] = {"planning": "D0", "verification": "D2"}
    assert compute_lane(p) is Lane.STANDARD
    p["depth_dimensions"] = {"planning": "D4"}
    assert compute_lane(p) is Lane.CRITICAL

    p = _base_micro()
    p["profile_derived_depth"] = "D2"
    assert compute_lane(p) is Lane.STANDARD
    p["profile_derived_depth"] = "D4"
    assert compute_lane(p) is Lane.CRITICAL

    p = _base_micro()
    assert compute_lane(p, policy_floor="D1") is Lane.MICRO
    assert compute_lane(p, policy_floor="D2") is Lane.STANDARD
    assert compute_lane(p, policy_floor="D4") is Lane.CRITICAL

    # Kwarg policy_floor overrides payload policy_floor when truthy
    p = _base_micro()
    p["policy_floor"] = "D4"
    assert compute_lane(p, policy_floor="D1") is Lane.MICRO
    # Empty/None kwarg falls back to payload policy_floor
    assert compute_lane(p, policy_floor=None) is Lane.CRITICAL
    assert compute_lane(p, policy_floor="") is Lane.CRITICAL

    # Critical flags each independently escalate to CRITICAL
    for flag in ("critical_flag", "security_change", "policy_critical_predicate"):
        p = _base_micro()
        p[flag] = True
        assert compute_lane(p) is Lane.CRITICAL, flag

    # Boundary: max_dim_val == 1 -> MICRO, max_dim_val == 2 -> STANDARD
    p = _base_micro()
    p["depth_dimensions"] = {"planning": "D1"}
    assert compute_lane(p) is Lane.MICRO
    p["depth_dimensions"] = {"planning": "D2"}
    assert compute_lane(p) is Lane.STANDARD

    # Every micro-ineligibility flag individually forces STANDARD
    disqualifiers: list[tuple[str, object]] = [
        ("risk_tier", "MEDIUM"),
        ("failure_impact", "MEDIUM"),
        ("regulatory_sensitivity", "SOX"),
        ("required_independence", "D2"),
        ("irreversibility", True),
        ("rollback_capability", False),
        ("estimated_files", 3),
        ("modules", 2),
        ("security_sensitivity", "HIGH"),
        ("api_change", True),
        ("data_model_change", True),
        ("change_surface", {"apis": 1}),
        ("change_surface", {"databases": 1}),
        ("change_surface", {"schemas": 1}),
        ("change_surface", {"external_integrations": 1}),
        ("change_surface", {"deployment_surfaces": 1}),
        ("external_effects", {"external_systems": 1}),
        ("external_effects", {"user_visible_effects": True}),
        ("external_effects", {"financial_effects": True}),
        ("external_effects", {"security_effects": True}),
    ]
    for key, val in disqualifiers:
        p = _base_micro()
        p[key] = val
        assert compute_lane(p) is Lane.STANDARD, f"{key}={val!r}"

    # Boundary values stay MICRO
    p = _base_micro()
    p["estimated_files"] = 2
    p["modules"] = 1
    p["change_surface"] = {
        "apis": 0,
        "databases": 0,
        "schemas": 0,
        "external_integrations": 0,
        "deployment_surfaces": 0,
    }
    p["external_effects"] = {
        "external_systems": 0,
        "user_visible_effects": False,
        "financial_effects": False,
        "security_effects": False,
    }
    assert compute_lane(p) is Lane.MICRO


def test_replay_lane_exact() -> None:
    escs = [
        EscalationRecord(3, "MICRO", "STANDARD", "r3"),
        EscalationRecord(8, "STANDARD", "CRITICAL", "r8"),
    ]
    assert replay_lane(8, escs) is Lane.CRITICAL
    assert replay_lane(3, escs) is Lane.STANDARD
    assert replay_lane(99, escs, default_lane=Lane.MICRO) is Lane.MICRO
    assert replay_lane(1, [], default_lane=Lane.STANDARD) is Lane.STANDARD


def test_evaluate_f4_lane_selection_all_branches_exact() -> None:
    # Unauthorized
    unauth = evaluate_f4_lane_selection({"requested_lane": "STANDARD"}, authority=None)
    assert unauth.state is GateState.MISSING
    assert unauth.must_id == "PD-F4-001"
    assert unauth.failures == ["MISSING[PD-F4-001]"]
    assert unauth.detail == "Unauthorized lane evaluation: caller_authority must be QUALIFIED_EVALUATOR"

    # Empty / non-mapping payload
    for bad in ({}, "not-a-mapping", None):
        r = evaluate_f4_lane_selection(bad, authority=QUALIFIED_EVALUATOR_BOUNDARY)  # type: ignore[arg-type]
        assert r.state is GateState.MISSING
        assert r.must_id == "PD-F4-001"
        assert r.failures == ["MISSING[PD-F4-001]"]
        assert r.detail == "Invalid or empty payload mapping"

    # Invalid depth during compute_lane
    bad_depth = evaluate_f4_lane_selection(
        {"profile_derived_depth": "D999", "requested_lane": "CRITICAL"},
        authority=QUALIFIED_EVALUATOR_BOUNDARY,
    )
    assert bad_depth.state is GateState.MISSING
    assert bad_depth.must_id == "PD-F4-001"
    assert bad_depth.failures == ["MISSING[PD-F4-001]"]
    assert "Invalid depth value during lane computation:" in (bad_depth.detail or "")

    # Replay profile revision validation (PD-F4-005)
    for bad_rev in (0, -2, True, "8", None):
        r = evaluate_f4_lane_selection(
            {"replayed_profile_revision": bad_rev, "requested_lane": "STANDARD"},
            authority=QUALIFIED_EVALUATOR_BOUNDARY,
        )
        assert r.state is GateState.MISSING
        assert r.must_id == "PD-F4-005"
        assert r.failures == ["MISSING[PD-F4-005]"]
        assert r.detail == "replayed_profile_revision must be a positive int"

    mismatch = evaluate_f4_lane_selection(
        {"replayed_profile_revision": 2, "canonical_profile_revision": 3, "requested_lane": "STANDARD"},
        authority=QUALIFIED_EVALUATOR_BOUNDARY,
    )
    assert mismatch.state is GateState.MISSING
    assert mismatch.must_id == "PD-F4-005"
    assert mismatch.failures == ["MISSING[PD-F4-005]"]
    assert mismatch.detail == "Replayed profile revision 2 does not match canonical profile revision 3"

    non_int_pin = evaluate_f4_lane_selection(
        {"replayed_profile_revision": 2, "canonical_profile_revision": "2", "requested_lane": "STANDARD"},
        authority=QUALIFIED_EVALUATOR_BOUNDARY,
    )
    assert non_int_pin.state is GateState.MISSING
    assert non_int_pin.must_id == "PD-F4-005"

    # recorded_lane validation (PD-F4-005)
    for bad_rec in ("", "   ", 123, None):
        r = evaluate_f4_lane_selection(
            {"replayed_profile_revision": 1, "recorded_lane": bad_rec, "requested_lane": "STANDARD"},
            authority=QUALIFIED_EVALUATOR_BOUNDARY,
            canonical_profile_revision=1,
        )
        assert r.state is GateState.MISSING
        assert r.must_id == "PD-F4-005"
        assert r.failures == ["MISSING[PD-F4-005]"]
        assert r.detail == "recorded_lane must be a non-empty lane string"

    unk_rec = evaluate_f4_lane_selection(
        {"replayed_profile_revision": 1, "recorded_lane": "HYPER", "requested_lane": "STANDARD"},
        authority=QUALIFIED_EVALUATOR_BOUNDARY,
        canonical_profile_revision=1,
    )
    assert unk_rec.state is GateState.MISSING
    assert unk_rec.must_id == "PD-F4-005"
    assert unk_rec.failures == ["MISSING[PD-F4-005]"]
    assert unk_rec.detail == "Unknown recorded lane: HYPER"

    contra_rec = evaluate_f4_lane_selection(
        {
            "depth_dimensions": {"planning": "D2"},
            "replayed_profile_revision": 1,
            "recorded_lane": Lane.CRITICAL,
            "requested_lane": "STANDARD",
        },
        authority=QUALIFIED_EVALUATOR_BOUNDARY,
        canonical_profile_revision=1,
    )
    assert contra_rec.state is GateState.MISSING
    assert contra_rec.must_id == "PD-F4-005"
    assert contra_rec.failures == ["MISSING[PD-F4-005]"]
    assert contra_rec.detail == "Recorded lane CRITICAL contradicts computed canonical lane STANDARD"

    # requested_lane validation (PD-F4-002)
    miss_req = evaluate_f4_lane_selection(
        {"depth_dimensions": {"planning": "D1"}},
        authority=QUALIFIED_EVALUATOR_BOUNDARY,
    )
    assert miss_req.state is GateState.MISSING
    assert miss_req.must_id == "PD-F4-002"
    assert miss_req.failures == ["MISSING[PD-F4-002]"]
    assert miss_req.detail == "requested_lane is missing from payload"

    for bad_req in ("   ", 123, "NOPE"):
        r = evaluate_f4_lane_selection(
            {"depth_dimensions": {"planning": "D1"}, "requested_lane": bad_req},
            authority=QUALIFIED_EVALUATOR_BOUNDARY,
        )
        assert r.state is GateState.MISSING
        assert r.must_id == "PD-F4-002"
        assert r.failures == ["MISSING[PD-F4-002]"]
        assert r.detail == f"Unknown requested lane: {bad_req}"

    lower_req = evaluate_f4_lane_selection(
        {"depth_dimensions": {"planning": "D2"}, "requested_lane": Lane.MICRO},
        authority=QUALIFIED_EVALUATOR_BOUNDARY,
    )
    assert lower_req.state is GateState.MISSING
    assert lower_req.must_id == "PD-F4-002"
    assert lower_req.failures == ["MISSING[PD-F4-002]"]
    assert lower_req.detail == "Requested lane MICRO is lower than computed lane STANDARD"

    # f1_required_representation validation (PD-F4-003)
    bad_f1 = evaluate_f4_lane_selection(
        {"f1_artifact_class": "data", "f1_required_representation": 42, "requested_lane": "STANDARD"},
        authority=QUALIFIED_EVALUATOR_BOUNDARY,
    )
    assert bad_f1.state is GateState.MISSING
    assert bad_f1.must_id == "PD-F4-003"
    assert bad_f1.failures == ["MISSING[PD-F4-003]"]
    assert bad_f1.detail == "Invalid type for key 'f1_required_representation': expected str, got int"

    blank_f1 = evaluate_f4_lane_selection(
        {"f1_artifact_class": "data", "f1_required_representation": "  ", "requested_lane": "STANDARD"},
        authority=QUALIFIED_EVALUATOR_BOUNDARY,
    )
    assert blank_f1.state is GateState.MISSING
    assert blank_f1.must_id == "PD-F4-003"

    # budget_exhausted validation (PD-F4-004)
    bad_be = evaluate_f4_lane_selection(
        {"budget_exhausted": "yes", "requested_lane": "STANDARD"},
        authority=QUALIFIED_EVALUATOR_BOUNDARY,
    )
    assert bad_be.state is GateState.MISSING
    assert bad_be.must_id == "PD-F4-004"
    assert bad_be.failures == ["MISSING[PD-F4-004]"]
    assert bad_be.detail == "Invalid type for boolean key 'budget_exhausted': expected bool, got str"

    # Invalid depth reaching resolve_effective_depth (PD-F4-006)
    bad_eff = evaluate_f4_lane_selection(
        {"depth": "D999", "requested_lane": "STANDARD"},
        authority=QUALIFIED_EVALUATOR_BOUNDARY,
    )
    assert bad_eff.state is GateState.MISSING
    assert bad_eff.must_id == "PD-F4-006"
    assert bad_eff.failures == ["MISSING[PD-F4-006]"]
    assert "Invalid depth value:" in (bad_eff.detail or "")

    # Invalid depth reaching get_depth_budget (PD-F4-004)
    bad_bgt = evaluate_f4_lane_selection(
        {"profile_derived_depth": "D1", "depth": "D999", "requested_lane": "STANDARD"},
        authority=QUALIFIED_EVALUATOR_BOUNDARY,
    )
    assert bad_bgt.state is GateState.MISSING
    assert bad_bgt.must_id == "PD-F4-004"
    assert bad_bgt.failures == ["MISSING[PD-F4-004]"]
    assert "Invalid depth value:" in (bad_bgt.detail or "")

    # Exact explain payload without pinned_rev (default D1 budget when eff_depth == D0)
    ok_d0 = evaluate_f4_lane_selection(
        {"requested_lane": "STANDARD"},
        authority=QUALIFIED_EVALUATOR_BOUNDARY,
    )
    assert ok_d0.state is GateState.SATISFIED
    assert ok_d0.explain == {
        "computed_lane": "STANDARD",
        "requested_lane": "STANDARD",
        "effective_depth": "D0",
        "independence_floor": INDEPENDENCE_FLOOR_TABLE["D0"],
        "budget_triple": {
            "depth": "D1",
            "max_assignments": 128,
            "adapter_resource_limits_class": "EVAL-SMALL",
            "interruption_budget": 0,
        },
    }
    assert "canonical_profile_revision" not in ok_d0.explain
    assert "replayed_profile_revision" not in ok_d0.explain

    # Exact explain payload with pinned_rev, replay match, and eff_depth == D3
    ok_d3 = evaluate_f4_lane_selection(
        {
            "profile_derived_depth": "D1",
            "policy_floor": "D3",
            "replayed_profile_revision": 5,
            "recorded_lane": "STANDARD",
            "requested_lane": "STANDARD",
        },
        authority=QUALIFIED_EVALUATOR_BOUNDARY,
        canonical_profile_revision=5,
    )
    assert ok_d3.state is GateState.SATISFIED
    assert ok_d3.explain == {
        "computed_lane": "STANDARD",
        "requested_lane": "STANDARD",
        "effective_depth": "D3",
        "independence_floor": INDEPENDENCE_FLOOR_TABLE["D3"],
        "budget_triple": {
            "depth": "D3",
            "max_assignments": 8192,
            "adapter_resource_limits_class": "EVAL-LARGE",
            "interruption_budget": 2,
        },
        "canonical_profile_revision": 5,
        "replayed_profile_revision": 5,
    }
