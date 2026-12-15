"""Repo-wide zero-digest guard test (WI-120)."""
from __future__ import annotations

import pathlib
import sys

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))

from sclass.guidance.zero_digest_guard import scan_zero_digests, verify_zero_digest_guard  # noqa: E402


def test_repo_src_sclass_has_zero_unallowlisted_zero_digests() -> None:
    ok, findings = verify_zero_digest_guard()
    violations = [f for f in findings if f.status != "ALLOWLISTED"]
    assert ok is True, f"Zero-digest violations detected: {violations}"
    assert len(findings) >= 8


def test_zero_digest_guard_fails_on_seeded_zero_dig(tmp_path: pathlib.Path) -> None:
    seeded = tmp_path / "src" / "sclass" / "bad_module.py"
    seeded.parent.mkdir(parents=True, exist_ok=True)
    seeded.write_text('x = "0" * 64\n', encoding="utf-8")

    ok, findings = verify_zero_digest_guard(tmp_path / "src" / "sclass", repo_root=tmp_path)
    assert ok is False
    assert any(f.status == "VIOLATION" and "bad_module.py" in f.rel_path for f in findings)


def test_zero_digest_guard_nonexistent_root_and_sha_mismatch(tmp_path: pathlib.Path) -> None:
    """Missing scan root returns empty; allowlisted rel_path with mismatched file hash fails."""
    assert scan_zero_digests(tmp_path / "does_not_exist", repo_root=tmp_path) == []

    fake_canon = tmp_path / "src" / "sclass" / "config" / "canonical.py"
    fake_canon.parent.mkdir(parents=True, exist_ok=True)
    fake_canon.write_text('if not allow_zero and cleaned == "0" * 64:\n    pass\n', encoding="utf-8")

    ok, findings = verify_zero_digest_guard(tmp_path / "src" / "sclass", repo_root=tmp_path)
    assert ok is False
    assert any(
        f.status == "VIOLATION" and "SHA-256 mismatch" in f.reason for f in findings
    )
