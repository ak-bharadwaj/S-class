#!/usr/bin/env python3
"""Repro for X3-F1 & Addendum E: DepthLevel enum unwrap and D0..D5 range bound.
Exit codes: 0 = fixed, 1 = defect reproduced, 2 = unexpected error.
"""
from __future__ import annotations

import pathlib
import sys

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
for _p in (REPO_ROOT / "10-CONFORMANCE", REPO_ROOT / "src"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))


def main() -> int:
    try:
        from sclass.config.canonical import QUALIFIED_EVALUATOR_BOUNDARY as AUTH
        from sclass.product.f4_lane_selection import DepthLevel, _parse_depth_value
        from sclass.product.gate import GateState
        from sclass.product.registry_adapters import evaluate_pd_f4_006

        # 1. Enum unwrapping
        spoof = evaluate_pd_f4_006(
            {"policy_floor": DepthLevel.D2, "profile_depth": DepthLevel.D3, "claimed_effective_depth": "D0"},
            authority=AUTH,
        )
        if spoof.state is GateState.SATISFIED:
            print("DEFECT X3-F1: PD-F4-006 accepted spoofed D0 for DepthLevel.D2/D3")
            return 1
        # 2. Range bound D0..D5 (Addendum E)
        for bad in ("D6", "D99", "D999", "6", "-1"):
            try:
                got = _parse_depth_value(bad)
            except ValueError:
                continue
            print(f"DEFECT Addendum-E: _parse_depth_value({bad!r}) returned {got} instead of raising ValueError")
            return 1
        print("FIXED X3-F1/Addendum-E: enum unwrap ok and D0..D5 bound enforced")
        return 0
    except Exception as exc:
        print(f"ERROR X3-F1/Addendum-E: {type(exc).__name__}: {exc}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
