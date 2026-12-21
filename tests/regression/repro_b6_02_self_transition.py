#!/usr/bin/env python3
"""Repro for B6-02 / E-SEM-3: kernel reducer must reject illegal RequirementStatus CONFIRMED->CONFIRMED self-transition.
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
        import sclass_semantics_v6_0_1 as S

        actor = S.ActorIdentity("dev-1", S.ActorKind.HUMAN, None)
        base = S.genesis_engineering_state("ws-repro-b602")
        req_obj = S.Requirement(
            "req-1", "stmt", S.Authority.USER, S.SourceType.USER_INPUT,
            S.digest("sclass/req-src/v1", "req"), S.DiscoveryMethod.USER_STATED,
            10, "r1", None, (),
        )
        e1 = S.CanonicalEvent.create(
            "e1", "c1", "ws-repro-b602", 1, S.EventType.REQUIREMENT_DISCOVERED, 1, "req-1",
            actor, "ca", "co", S.FrozenMap.from_items((("requirement", req_obj),)),
            S.GENESIS_EVENT_HASH, "pol", "sdk", S.UtcInstant(10),
        )
        s1 = S.REFERENCE_REDUCER.reduce(base, e1)
        e2 = S.CanonicalEvent.create(
            "e2", "c2", "ws-repro-b602", 2, S.EventType.REQUIREMENT_CONFIRMED, 1, "req-1",
            actor, "ca", "co", S.FrozenMap.from_items((("requirement_id", "req-1"),)),
            e1.event_hash, "pol", "sdk", S.UtcInstant(11),
        )
        s2 = S.REFERENCE_REDUCER.reduce(s1, e2)
        e3 = S.CanonicalEvent.create(
            "e3", "c3", "ws-repro-b602", 3, S.EventType.REQUIREMENT_CONFIRMED, 1, "req-1",
            actor, "ca", "co", S.FrozenMap.from_items((("requirement_id", "req-1"),)),
            e2.event_hash, "pol", "sdk", S.UtcInstant(12),
        )
        try:
            S.REFERENCE_REDUCER.reduce(s2, e3)
        except ValueError as exc:
            if "CONFIRMED->CONFIRMED" in str(exc):
                print(f"FIXED B6-02: self-transition rejected ({exc})")
                return 0
            print(f"DEFECT B6-02: unexpected ValueError: {exc}")
            return 1
        print("DEFECT B6-02: reduce() allowed CONFIRMED->CONFIRMED self-transition")
        return 1
    except Exception as exc:
        print(f"ERROR B6-02: {type(exc).__name__}: {exc}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
