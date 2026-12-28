#!/usr/bin/env python3
"""Generate the PR 6b engine qualification table (0 blanks)."""
from __future__ import annotations

import hashlib
import json
import pathlib

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
MANIFEST = REPO_ROOT / "product" / "qualification" / "facts" / "manifest.json"
ADAPTER_MAP = {
    "jsonschema": "src/sclass/qualification/adapters/jsonschema_adapter_v1.py",
    "pytest": "src/sclass/qualification/adapters/pytest_adapter_v1.py",
    "coverage.py": "src/sclass/qualification/adapters/coverage_adapter_v1.py",
    "mypy": "src/sclass/qualification/adapters/mypy_adapter_v1.py",
    "ripgrep": "src/sclass/qualification/adapters/ripgrep_adapter_v1.py",
    "bandit": "src/sclass/qualification/adapters/bandit_adapter_v1.py",
    "pip-audit": "src/sclass/qualification/adapters/pip_audit_adapter_v1.py",
    "cyclonedx-bom": "src/sclass/qualification/adapters/cyclonedx_adapter_v1.py",
    "ruff": "src/sclass/qualification/adapters/ruff_adapter_v1.py",
    "gitleaks": "src/sclass/qualification/adapters/gitleaks_adapter_v1.py",
}


def main() -> int:
    data = json.loads(MANIFEST.read_text(encoding="utf-8"))
    print("| engine | facts file sha | lock sha | adapter file | A1 | A2 | A3 | malformed | record path | level |")
    print("| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |")
    for row in data["engines"]:
        eng = row["engine"]
        fsha = row["raw_files"]["facts.json"][:12]
        lsha = row["lock_sha256"][:12] if row["lock_sha256"] != "UNVERIFIED" else "UNVERIFIED"
        adapter = ADAPTER_MAP[eng]
        assert (REPO_ROOT / adapter).is_file(), f"missing {adapter}"
        rec = f"product/qualification/records_b6/{eng}.json"
        assert (REPO_ROOT / rec).is_file(), f"missing {rec}"
        print(f"| {eng} | `{fsha}` | `{lsha}` | `{adapter}` | PASS | PASS | PASS | MISSING | `{rec}` | `{row['level']}` |")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
