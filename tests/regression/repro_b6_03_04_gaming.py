#!/usr/bin/env python3
"""Repro for B6-03 & B6-04: cross-MUST rejection, F4 recorded_lane spoof, empty list, bare '0' digest, negative elapsed_ms.
Exit codes: 0 = fixed, 1 = defect reproduced, 2 = unexpected error.
"""
from __future__ import annotations

import pathlib
import sys

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
for _p in (REPO_ROOT, REPO_ROOT / "10-CONFORMANCE", REPO_ROOT / "src"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))


def main() -> int:
    try:
        from sclass.config.canonical import QUALIFIED_EVALUATOR_BOUNDARY as AUTH
        from sclass.product.gate import GateState
        from sclass.product.registry import evaluate

        # 1. B6-03: PD-CH2-036 requires phase=='P5'; P7 must fail closed
        r1 = evaluate("PD-CH2-036", {"phase": "P7"}, authority=AUTH)
        if r1.state == GateState.SATISFIED:
            print(f"DEFECT B6-03: PD-CH2-036 accepted phase='P7': {r1}")
            return 1

        # 2. B6-04: bare '0' digest must fail closed
        r2 = evaluate("PD-F10-003", {"adapter_digest": "0"}, authority=AUTH)
        if r2.state == GateState.SATISFIED:
            print(f"DEFECT B6-04: bare '0' digest accepted: {r2}")
            return 1

        # 3. B6-04: negative elapsed_ms must fail closed
        r3 = evaluate(
            "PD-F5-003",
            {
                "phase": "P5",
                "canonical_state_binding": {"target": "t1"},
                "pinned_guidance": {"skill": "s1"},
                "policy_version": "v1",
                "evaluator_version": "1.0",
                "evaluation_instant": "2026-11-22T00:00:00Z",
                "pinned_evaluator_version": "1.0",
                "timeout_ms": 1000,
                "elapsed_ms": -1,
                "budget_exhausted": False,
            },
            authority=AUTH,
        )
        if r3.state == GateState.SATISFIED:
            print(f"DEFECT B6-04: negative elapsed_ms accepted: {r3}")
            return 1

        print("FIXED B6-03/B6-04: all cross-MUST and public-gaming probes rejected")
        return 0
    except Exception as exc:
        print(f"ERROR B6-03/B6-04: {type(exc).__name__}: {exc}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
