#!/usr/bin/env python3
"""Repro for MF-04: strict canonical JSON rejects duplicate keys.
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
        from sclass.config.canonical import strict_json_loads

        try:
            strict_json_loads('{"a": 1, "a": 2}')
        except ValueError as exc:
            print(f"FIXED MF-04: duplicate JSON key rejected ({exc})")
            return 0
        print("DEFECT MF-04: strict_json_loads accepted duplicate JSON keys")
        return 1
    except Exception as exc:
        print(f"ERROR MF-04: {type(exc).__name__}: {exc}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
