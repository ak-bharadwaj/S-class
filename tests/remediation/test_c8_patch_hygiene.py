"""Permanent CI guard for C8 (TD-27) test patching & private-import hygiene."""
from __future__ import annotations

import pathlib
import sys

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
for _p in (REPO_ROOT, REPO_ROOT / "tools"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from check_test_hygiene_c8 import audit_test_hygiene  # noqa: E402


def test_c8_all_patches_and_private_imports_justified() -> None:
    """Every monkeypatch/mock.patch and private SUT import/attr access is justified in CSV."""
    res = audit_test_hygiene()
    assert res["unjustified"] == [], f"Unjustified test patches/private imports: {res['unjustified']}"
    assert res["stale"] == [], f"Stale entries in tests/PATCH-JUSTIFICATIONS.csv: {res['stale']}"
    assert res["after"]["total_occurrences"] < res["before"]["total_occurrences"]


def test_no_untracked_sqlite_left_in_repo_root() -> None:
    """tests/interfaces/test_mcp_server.py and other suites must not write .sqlite artifacts to repo root."""
    leftovers = sorted(p.name for p in REPO_ROOT.glob("*.sqlite*"))
    assert leftovers == [], f"Leftover sqlite files in repo root: {leftovers}"
