#!/usr/bin/env python3
"""Closure Audit: Authority / Bypass Symbol Scan in src/sclass (W4)."""
from __future__ import annotations

import pathlib
from typing import Dict, List

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
SRC_SCLASS_DIR = REPO_ROOT / "src" / "sclass"


def audit_bypass_symbols() -> Dict[str, object]:
    violations: List[str] = []
    for py in sorted(SRC_SCLASS_DIR.rglob("*.py")):
        rel = py.relative_to(REPO_ROOT).as_posix()
        txt = py.read_text(encoding="utf-8")
        if "_BOUNDARY_TEST_TOKEN" in txt:
            violations.append(f"{rel}: _BOUNDARY_TEST_TOKEN")
        if "Ed25519PrivateKey.generate" in txt:
            violations.append(f"{rel}: Ed25519PrivateKey.generate")
        if "_submit_internal" in txt:
            violations.append(f"{rel}: _submit_internal")
        if "_gate_capability" in txt and rel not in (
            "src/sclass/reference_impl/gate.py",
            "src/sclass/workers/harness.py",
        ):
            violations.append(f"{rel}: _gate_capability")

    return {"ok": not violations, "violations": violations}


def main() -> int:
    res = audit_bypass_symbols()
    print(f"BYPASS_SCAN_OK={res['ok']} VIOLATIONS={res['violations']}")
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
