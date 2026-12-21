"""X3-F1 regression tests: PEP 663 (str, Enum) .value unwrapping, fail-closed depth parsing, and class-wide AST scan guard."""
from __future__ import annotations

import enum
import pathlib
import subprocess
import sys

import pytest

from sclass.config.canonical import QUALIFIED_EVALUATOR_BOUNDARY as AUTH
from sclass.product.f4_lane_selection import (
    DepthLevel,
    Lane,
    _parse_depth_value,
    compute_lane,
    evaluate_f4_lane_selection,
    get_depth_budget,
    resolve_effective_depth,
)
from sclass.product.gate import GateState
from sclass.product.registry_adapters import evaluate_pd_f4_006

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]


def test_depth_level_enum_equals_str_across_all_f4_helpers() -> None:
    """Pin DepthLevel enum inputs strictly equal to string inputs across all 4 F4 helpers (X3-F1)."""
    for member in DepthLevel:
        s = member.value
        assert _parse_depth_value(member) == _parse_depth_value(s) == int(s[1:])
        assert get_depth_budget(member) == get_depth_budget(s)
        assert get_depth_budget(member).depth == s

        for other in DepthLevel:
            assert resolve_effective_depth(member, other) == resolve_effective_depth(s, other.value)
            expected_max = f"D{max(int(s[1:]), int(other.value[1:]))}"
            assert resolve_effective_depth(member, other)[0] == expected_max

        lane_enum = compute_lane({"profile_derived_depth": member})
        lane_str = compute_lane({"profile_derived_depth": s})
        assert lane_enum is lane_str
        if int(s[1:]) >= 4:
            assert lane_enum is Lane.CRITICAL
        else:
            assert lane_enum is Lane.STANDARD

        # Also check policy_floor arg and depth_dimensions dict values
        assert compute_lane({}, policy_floor=member) is compute_lane({}, policy_floor=s)  # type: ignore[arg-type]
        assert compute_lane({"depth_dimensions": {"d": member}}) is compute_lane({"depth_dimensions": {"d": s}})

    # Also verify non-str Enum members unwrap via .value (catches removal of enum.Enum unwrap)
    class _PlainDepthEnum(enum.Enum):
        D3 = "D3"
        D4 = "D4"

    assert _parse_depth_value(_PlainDepthEnum.D3) == 3
    assert get_depth_budget(_PlainDepthEnum.D3).depth == "D3"
    assert resolve_effective_depth(_PlainDepthEnum.D3, _PlainDepthEnum.D4)[0] == "D4"
    assert compute_lane({"profile_derived_depth": _PlainDepthEnum.D4}) is Lane.CRITICAL


def test_pd_f4_006_rejects_claimed_d0_when_floor_d2_and_profile_d3() -> None:
    """Repro for X3-F1: claiming D0 with DepthLevel.D2 floor and DepthLevel.D3 profile must fail closed."""
    spoof = evaluate_pd_f4_006(
        {
            "policy_floor": DepthLevel.D2,
            "profile_depth": DepthLevel.D3,
            "claimed_effective_depth": "D0",
        },
        authority=AUTH,
    )
    assert spoof.state is GateState.MISSING
    assert spoof.must_id == "PD-F4-006"
    assert spoof.detail == "claimed effective depth D0 != resolved D3"

    honest_str = evaluate_pd_f4_006(
        {
            "policy_floor": DepthLevel.D2,
            "profile_depth": DepthLevel.D3,
            "claimed_effective_depth": "D3",
        },
        authority=AUTH,
    )
    assert honest_str.state is GateState.SATISFIED
    assert honest_str.explain["effective_depth"] == "D3"

    honest_enum = evaluate_pd_f4_006(
        {
            "policy_floor": DepthLevel.D2,
            "profile_depth": DepthLevel.D3,
            "claimed_effective_depth": DepthLevel.D3,
        },
        authority=AUTH,
    )
    assert honest_enum.state is GateState.SATISFIED
    assert honest_enum.explain["effective_depth"] == "D3"
    assert honest_enum.explain["independence_floor"] == honest_str.explain["independence_floor"]


@pytest.mark.parametrize("bad_val", [True, False, -1, "D-1", "D6", "D99", "6", "99", "NON_EXISTENT", "INVALID", "", "   ", None, 1.5, []])
def test_depth_helpers_fail_closed_on_bool_and_unparseable_values(bad_val: object) -> None:
    """Reject booleans, negative ints, and unparseable values fail-closed (never silent 0)."""
    with pytest.raises(ValueError, match="Invalid depth value"):
        _parse_depth_value(bad_val)
    with pytest.raises(ValueError, match="Invalid depth value"):
        get_depth_budget(bad_val)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="Invalid depth value"):
        resolve_effective_depth(bad_val, "D1")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="Invalid depth value"):
        compute_lane({"profile_derived_depth": bad_val})


def test_evaluate_f4_lane_selection_enum_lane_and_invalid_depth_fail_closed() -> None:
    """Lane enums work on Python 3.11+ and invalid depth values return MISSING instead of crashing or downgrading."""
    ok = evaluate_f4_lane_selection(
        {
            "profile_derived_depth": DepthLevel.D4,
            "policy_floor": DepthLevel.D2,
            "requested_lane": Lane.CRITICAL,
            "recorded_lane": Lane.CRITICAL,
            "replayed_profile_revision": 1,
        },
        authority=AUTH,
        canonical_profile_revision=1,
    )
    assert ok.state is GateState.SATISFIED
    assert ok.explain["computed_lane"] == "CRITICAL"
    assert ok.explain["requested_lane"] == "CRITICAL"
    assert ok.explain["effective_depth"] == "D4"

    bad_compute = evaluate_f4_lane_selection(
        {"profile_derived_depth": "BOGUS", "requested_lane": "STANDARD"},
        authority=AUTH,
    )
    assert bad_compute.state is GateState.MISSING
    assert bad_compute.must_id == "PD-F4-001"
    assert "Invalid depth value" in (bad_compute.detail or "")

    bad_bool_floor = evaluate_f4_lane_selection(
        {"policy_floor": True, "requested_lane": "STANDARD"},
        authority=AUTH,
    )
    assert bad_bool_floor.state is GateState.MISSING
    assert bad_bool_floor.must_id == "PD-F4-001"
    assert "bool not allowed" in (bad_bool_floor.detail or "")


def test_str_enum_ast_audit_has_all_dispositions() -> None:
    """Class-wide AST scan verifies all 23 (str, Enum) classes and zero undispositioned hits."""
    proc = subprocess.run(
        [
            sys.executable,
            str(REPO_ROOT / "tools" / "scan_str_enum_safety.py"),
            "--check-dispositions",
            str(REPO_ROOT / "product" / "STR-ENUM-AUDIT.csv"),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"scan_str_enum_safety failed:\n{proc.stdout}\n{proc.stderr}"
    assert "STR_ENUM_CLASSES=23" in proc.stdout
    assert "missing=0 stale=0" in proc.stdout
