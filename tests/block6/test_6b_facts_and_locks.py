"""PR 6b-1, 6b-2, 6b-5 tests: facts hashes, --require-hashes lockfiles, records, empty tracked registry."""
from __future__ import annotations

import hashlib
import json
import pathlib
import sys

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
FACTS_DIR = REPO_ROOT / "product" / "qualification" / "facts"
LOCKS_DIR = REPO_ROOT / "product" / "qualification" / "locks"
RECORDS_DIR = REPO_ROOT / "product" / "qualification" / "records_b6"
REGISTRY_PATH = REPO_ROOT / "product" / "qualification" / "qualified_adapters.json"


def test_qualified_adapters_remains_empty_l21() -> None:
    data = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
    assert data["adapters"] == {}


def test_facts_files_present_hashed_and_valid() -> None:
    manifest_path = FACTS_DIR / "manifest.json"
    assert manifest_path.is_file()
    m_sha_file = FACTS_DIR / "manifest.json.sha256"
    assert m_sha_file.read_text(encoding="utf-8").split()[0] == hashlib.sha256(manifest_path.read_bytes()).hexdigest()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert len(manifest["engines"]) == 10
    for row in manifest["engines"]:
        eng = row["engine"]
        f_path = FACTS_DIR / eng / "facts.json"
        s_path = FACTS_DIR / eng / "facts.json.sha256"
        assert f_path.is_file() and s_path.is_file()
        expected_sha = hashlib.sha256(f_path.read_bytes()).hexdigest()
        assert s_path.read_text(encoding="utf-8").split()[0] == expected_sha
        assert row["raw_files"]["facts.json"] == expected_sha


def test_lockfiles_pinned_and_records_unverified_reviewer() -> None:
    from sclass.qualification.record_generator import verify_qualification_record

    manifest = json.loads((FACTS_DIR / "manifest.json").read_text(encoding="utf-8"))
    for row in manifest["engines"]:
        eng = row["engine"]
        lock_path = LOCKS_DIR / f"{eng}.txt"
        assert lock_path.is_file()
        lock_txt = lock_path.read_text(encoding="utf-8")
        if row["kind"] == "pypi":
            assert "==" in lock_txt and "--hash=sha256:" in lock_txt
        rec_path = RECORDS_DIR / f"{eng}.json"
        assert rec_path.is_file()
        rec = json.loads(rec_path.read_text(encoding="utf-8"))
        ok, detail = verify_qualification_record(rec)
        assert ok is True, f"{eng}: {detail}"
        assert rec["reviewer_reference"] == "UNVERIFIED"
        assert rec["_header"]["qualification_status"] if "qualification_status" in rec["_header"] else rec["qualification_status"]


def test_non_pypi_checksum_manifests_verified() -> None:
    manifest = json.loads((FACTS_DIR / "manifest.json").read_text(encoding="utf-8"))
    by_eng = {r["engine"]: r for r in manifest["engines"]}
    for eng in ("ripgrep", "gitleaks"):
        row = by_eng[eng]
        assert row["kind"] != "pypi"
        lock_path = LOCKS_DIR / f"{eng}.txt"
        sha_path = LOCKS_DIR / f"{eng}.txt.sha256"
        assert lock_path.is_file() and sha_path.is_file()
        lock_txt = lock_path.read_text(encoding="utf-8")
        assert "sha256:" in lock_txt and "linux" in lock_txt
        assert sha_path.read_text(encoding="utf-8").split()[0] == hashlib.sha256(lock_path.read_bytes()).hexdigest()
