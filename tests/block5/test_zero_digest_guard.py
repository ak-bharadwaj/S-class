"""Repo-wide zero-digest guard test (WI-120)."""
from __future__ import annotations

import pathlib
import sys

import pytest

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


def test_zero_digest_guard_c3_invariants(tmp_path: pathlib.Path) -> None:
    """Assert ZERO_DIGEST_ALLOWLIST metadata integrity, frozen records, exact line_number, and unallowlisted lines in allowlisted files."""
    from dataclasses import FrozenInstanceError
    from sclass.guidance.zero_digest_guard import AllowlistEntry, ZERO_DIGEST_ALLOWLIST, ZeroDigestFinding

    assert len(ZERO_DIGEST_ALLOWLIST) >= 8
    for entry in ZERO_DIGEST_ALLOWLIST:
        assert entry.rel_path.startswith("src/sclass/")
        assert entry.classification in ("REJECTION-CHECK", "JUSTIFIED-WITH-QUOTE")
        assert len(entry.justification.strip()) > 0
        assert len(entry.quoted_code.strip()) >= 5
        assert len(entry.file_sha256) == 64

    _, repo_findings = verify_zero_digest_guard()
    assert all(len(f.classification) > 0 for f in repo_findings if f.status == "ALLOWLISTED")
    assert all(f.line_number >= 1 and len(f.pattern_name) > 0 and len(f.line_text) > 0 for f in repo_findings)

    seeded = tmp_path / "src" / "sclass" / "reference_impl" / "worker.py"
    seeded.parent.mkdir(parents=True, exist_ok=True)
    seeded.write_text('bad = "0" * 64\n', encoding="utf-8")
    ok_seed, seed_findings = verify_zero_digest_guard(tmp_path / "src" / "sclass", repo_root=tmp_path)
    assert ok_seed is False and len(seed_findings) == 1
    f0 = seed_findings[0]
    assert f0.line_number == 1 and f0.status == "VIOLATION" and f0.pattern_name == "hex_zero_repeat"
    assert f0.rel_path == "src/sclass/reference_impl/worker.py" and f0.line_text == 'bad = "0" * 64'

    ae = ZERO_DIGEST_ALLOWLIST[0]
    with pytest.raises(FrozenInstanceError):
        ae.quoted_code = ""  # type: ignore[misc]
    zf = ZeroDigestFinding("a.py", 1, "pat", "code", "VIOLATION")
    assert zf.classification == "" and zf.reason == ""
    with pytest.raises(FrozenInstanceError):
        zf.status = "ALLOWLISTED"  # type: ignore[misc]

    # Exercise zero_dig_ident, hex_64_zeros, bytes_zero_64 patterns and default root resolution
    from sclass.guidance.zero_digest_guard import SRC_SCLASS_ROOT

    assert SRC_SCLASS_ROOT.as_posix().endswith("/src/sclass")
    pat_file = tmp_path / "src" / "sclass" / "pats.py"
    pat_file.write_text(
        f'a = zero_dig\nb = "{"0" * 64}"\nc = b"\\x00" * 64\n',
        encoding="utf-8",
    )
    ok_p, f_p = verify_zero_digest_guard(tmp_path / "src" / "sclass", repo_root=tmp_path)
    assert ok_p is False
    assert {"zero_dig_ident", "hex_64_zeros", "bytes_zero_64"}.issubset({f.pattern_name for f in f_p})
    assert all(f.reason == "Unallowlisted zero-digest / zero-signature placeholder pattern" for f in f_p)

    # Allowlisted file SHA-256 mismatch includes expected & actual digests
    fake_canon = tmp_path / "src" / "sclass" / "config" / "canonical.py"
    fake_canon.parent.mkdir(parents=True, exist_ok=True)
    fake_canon.write_text('if not allow_zero and cleaned == "0" * 64:\n    pass\n', encoding="utf-8")
    _, sha_mm = verify_zero_digest_guard(tmp_path / "src" / "sclass", repo_root=tmp_path)
    assert any("Allowlisted file SHA-256 mismatch: expected " in f.reason and ", got " in f.reason for f in sha_mm)
