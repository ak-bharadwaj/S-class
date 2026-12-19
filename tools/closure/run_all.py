#!/usr/bin/env python3
"""Run all permanent Block 5R closure checks."""
from __future__ import annotations

import pathlib
import sys

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))

from tools.closure.audit_bypass_symbols import audit_bypass_symbols  # noqa: E402
from tools.closure.audit_completeness_v4 import audit_completeness_v4  # noqa: E402
from tools.closure.audit_duplicate_constants import audit_duplicate_constants  # noqa: E402
from tools.closure.audit_import_dag import audit_import_dag  # noqa: E402
from tools.closure.audit_schema_map import audit_schema_map  # noqa: E402
from tools.cross_must_scan import scan_cross_must_aliasing  # noqa: E402
from tools.public_gaming_scan import scan_public_gaming  # noqa: E402


def run_closure_suite() -> int:
    checks = [
        ("import_dag", audit_import_dag()),
        ("completeness_v4", audit_completeness_v4()),
        ("schema_map", audit_schema_map()),
        ("duplicate_constants", audit_duplicate_constants()),
        ("bypass_symbols", audit_bypass_symbols()),
        ("cross_must_scan", scan_cross_must_aliasing()),
        ("public_gaming_scan", scan_public_gaming()),
    ]
    all_ok = True
    for name, res in checks:
        print(f"[closure:{name}] {res}")
        if not res.get("ok"):
            all_ok = False
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(run_closure_suite())
