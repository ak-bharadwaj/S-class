#!/usr/bin/env python3
"""N8: EGM Advisory Review Pack Provenance & 11-File Hash Verifier."""
from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import subprocess
import sys
from typing import Any, Dict, List, Mapping, Tuple

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
PROVENANCE_PATH = REPO_ROOT / "product/oss-evidence/egm-review-provenance.json"
MANIFEST_PATH = REPO_ROOT / "packs/egm-review/MANIFEST.json"
LICENSE_PATH = REPO_ROOT / "packs/egm-review/upstream/LICENSE"
NOTICE_PATH = REPO_ROOT / "packs/egm-review/upstream/NOTICE"
PR23_TEST_REL = "tests/test_egm_review_pack.py"

UPSTREAM_REPO_URL = "https://github.com/google/elephant-goldfish-model"
UPSTREAM_COMMIT_SHA = "0997679a1cc3cfe09206160a85f9379f47101053"
VENDORING_PR = "#23"
VENDORING_MERGE_COMMIT = "4af5aba9"
VENDORING_SOURCE_COMMIT = "f707158c"


def _sha256_file(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _discover_pack_files(repo_root: pathlib.Path = REPO_ROOT) -> List[str]:
    pack_dir = repo_root / "packs/egm-review"
    rels = [
        p.relative_to(repo_root).as_posix()
        for p in sorted(pack_dir.rglob("*"))
        if p.is_file() and "__pycache__" not in p.parts
    ]
    return sorted(rels)


def build_provenance_record(repo_root: pathlib.Path = REPO_ROOT) -> Dict[str, Any]:
    manifest = json.loads((repo_root / "packs/egm-review/MANIFEST.json").read_text(encoding="utf-8"))
    license_text = (repo_root / "packs/egm-review/upstream/LICENSE").read_text(encoding="utf-8")
    notice_text = (repo_root / "packs/egm-review/upstream/NOTICE").read_text(encoding="utf-8")
    if "Apache License" not in license_text or "Version 2.0" not in license_text:
        raise AssertionError("packs/egm-review/upstream/LICENSE does not contain Apache License Version 2.0")
    if UPSTREAM_COMMIT_SHA not in notice_text:
        raise AssertionError("packs/egm-review/upstream/NOTICE missing pinned upstream commit")
    if manifest.get("commit_sha") != UPSTREAM_COMMIT_SHA:
        raise AssertionError("MANIFEST.json commit_sha mismatch")

    pack_rels = _discover_pack_files(repo_root)
    if len(pack_rels) != 10:
        raise AssertionError(f"Expected 10 tracked files under packs/egm-review, got {len(pack_rels)}: {pack_rels}")
    all_11_rels = sorted(pack_rels + [PR23_TEST_REL])
    if len(all_11_rels) != 11:
        raise AssertionError(f"Expected 11 PR #23 files, got {len(all_11_rels)}")

    files_entries: Dict[str, Dict[str, str]] = {}
    for rel in all_11_rels:
        fp = repo_root / rel
        if not fp.is_file():
            raise FileNotFoundError(f"Missing EGM provenance target: {rel}")
        raw = fp.read_bytes()
        if b"\r\n" in raw:
            raise AssertionError(f"CRLF line endings forbidden in {rel}")
        files_entries[rel] = {
            "scope": "packs/egm-review" if rel.startswith("packs/egm-review/") else "pr23-pack-test",
            "sha256": hashlib.sha256(raw).hexdigest(),
        }

    return {
        "schema": "sclass/egm-review-provenance/v1",
        "pack_id": "egm-review",
        "upstream_repo_url": UPSTREAM_REPO_URL,
        "upstream_commit_sha": manifest["commit_sha"],
        "license": {
            "name": "Apache License, Version 2.0",
            "spdx": "Apache-2.0",
            "license_file_path": "packs/egm-review/upstream/LICENSE",
            "license_sha256": files_entries["packs/egm-review/upstream/LICENSE"]["sha256"],
            "notice_file_path": "packs/egm-review/upstream/NOTICE",
            "notice_sha256": files_entries["packs/egm-review/upstream/NOTICE"]["sha256"],
            "usable_status": "ESTABLISHED_ADVISORY_ONLY",
        },
        "vendoring_pr": {
            "pr": VENDORING_PR,
            "merge_commit": VENDORING_MERGE_COMMIT,
            "source_commit": VENDORING_SOURCE_COMMIT,
        },
        "role": "advisory-only (L1 advisory design-review pack for P2-P4; untrusted claim, never gate authority; UNQUALIFIED under F10)",
        "qualification_status": "UNQUALIFIED",
        "file_count_reconciliation": {
            "packs_egm_review_tracked_count": len(pack_rels),
            "wi014_pr23_total_count": len(all_11_rels),
            "manifest_upstream_subset_count": len(manifest.get("files", {})),
            "explanation": (
                "git ls-tree -r --name-only HEAD packs/egm-review contains 10 tracked files "
                "(MANIFEST.json, PROPOSED-MUSTS.md, README.md, upstream/LICENSE, upstream/NOTICE, "
                "and 5 upstream/agents/*.md). PR #23 (4af5aba9 / f707158c) vendored those 10 pack files "
                "plus tests/test_egm_review_pack.py = 11 files referenced by WI-014; MANIFEST.json maps "
                "the 7 upstream files copied from Google EGM commit 0997679a1cc3cfe09206160a85f9379f47101053."
            ),
        },
        "files": files_entries,
    }


def verify_provenance(
    provenance_path: pathlib.Path = PROVENANCE_PATH,
    *,
    repo_root: pathlib.Path = REPO_ROOT,
    check_git_tree: bool = True,
) -> Tuple[bool, Dict[str, Any]]:
    if not provenance_path.is_file():
        return False, {"status": "FAIL", "error": f"Missing provenance record: {provenance_path}"}
    raw_prov = provenance_path.read_bytes()
    if b"\r\n" in raw_prov:
        return False, {"status": "FAIL", "error": "CRLF line endings in provenance record"}

    data = json.loads(raw_prov.decode("utf-8"))
    files_map: Mapping[str, Any] = data.get("files") or {}
    errors: List[str] = []

    if len(files_map) != 11:
        errors.append(f"Expected 11 file entries, got {len(files_map)}")

    pack_keys = sorted(k for k in files_map if k.startswith("packs/egm-review/"))
    if len(pack_keys) != 10:
        errors.append(f"Expected 10 packs/egm-review/ entries, got {len(pack_keys)}")

    # Verify live directory tree matches recorded pack keys (no extra/missing files)
    # Block 7 task 7d-3 adds the machine-readable sidecar packs/egm-review/PROVENANCE.json.
    BLOCK7_SIDECAR_FILES = frozenset({"packs/egm-review/PROVENANCE.json"})
    actual_pack = sorted(p for p in _discover_pack_files(repo_root) if p not in BLOCK7_SIDECAR_FILES)
    if actual_pack != pack_keys:
        errors.append(f"Pack tree mismatch: disk={actual_pack} != provenance={pack_keys}")

    if check_git_tree and (repo_root / ".git").exists():
        ls_proc = subprocess.run(
            ["git", "ls-tree", "-r", "--name-only", "HEAD", "packs/egm-review"],
            cwd=str(repo_root),
            capture_output=True,
            text=True,
        )
        if ls_proc.returncode == 0:
            git_pack = sorted(ln.strip() for ln in ls_proc.stdout.splitlines() if ln.strip() and ln.strip() not in BLOCK7_SIDECAR_FILES)
            if git_pack != pack_keys:
                errors.append(f"git ls-tree mismatch: git={git_pack} != provenance={pack_keys}")

    # Verify license/notice/manifest
    lic_info = data.get("license") or {}
    if lic_info.get("spdx") != "Apache-2.0":
        errors.append(f"Unexpected SPDX: {lic_info.get('spdx')!r}")
    lic_fp = repo_root / str(lic_info.get("license_file_path") or "")
    if not lic_fp.is_file() or "Apache License" not in lic_fp.read_text(encoding="utf-8"):
        errors.append("Missing or invalid upstream LICENSE file")
    if data.get("upstream_commit_sha") != UPSTREAM_COMMIT_SHA:
        errors.append(f"Unexpected upstream_commit_sha: {data.get('upstream_commit_sha')!r}")

    manifest_data = json.loads((repo_root / "packs/egm-review/MANIFEST.json").read_text(encoding="utf-8"))
    if manifest_data.get("commit_sha") != data.get("upstream_commit_sha"):
        errors.append("MANIFEST.json commit_sha does not match provenance record")

    verified_count = 0
    for rel, meta in sorted(files_map.items()):
        fp = repo_root / rel
        if not fp.is_file():
            errors.append(f"Missing file: {rel}")
            continue
        actual_sha = _sha256_file(fp)
        expected_sha = str((meta or {}).get("sha256") or "")
        if actual_sha != expected_sha:
            errors.append(f"SHA-256 mismatch for {rel}: expected {expected_sha}, got {actual_sha}")
            continue
        verified_count += 1

    ok = len(errors) == 0 and verified_count == 11
    summary = {
        "status": "PASS" if ok else "FAIL",
        "packs_egm_review_count": len(pack_keys),
        "wi014_pr23_total_count": len(files_map),
        "verified_files_count": verified_count,
        "upstream_repo_url": data.get("upstream_repo_url"),
        "upstream_commit_sha": data.get("upstream_commit_sha"),
        "license_spdx": lic_info.get("spdx"),
        "vendoring_pr": (data.get("vendoring_pr") or {}).get("pr"),
        "role": data.get("role"),
        "errors": errors,
    }
    return ok, summary


def main() -> int:
    ap = argparse.ArgumentParser(description="Verify or generate EGM pack provenance & 11 file hashes.")
    ap.add_argument("--generate", action="store_true", help="Write product/oss-evidence/egm-review-provenance.json.")
    ap.add_argument("--json", action="store_true", help="Emit JSON summary.")
    args = ap.parse_args()

    if args.generate:
        rec = build_provenance_record(REPO_ROOT)
        PROVENANCE_PATH.parent.mkdir(parents=True, exist_ok=True)
        PROVENANCE_PATH.write_text(json.dumps(rec, indent=2) + "\n", encoding="utf-8", newline="\n")

    ok, summary = verify_provenance(PROVENANCE_PATH, repo_root=REPO_ROOT)
    if args.json:
        print(json.dumps(summary, indent=2))
    else:
        print("=== EGM PACK PROVENANCE VERIFIER (N8) ===")
        print(
            f"status={summary['status']} | packs/egm-review={summary['packs_egm_review_count']} "
            f"| pr23_wi014_total={summary['wi014_pr23_total_count']} | verified={summary['verified_files_count']}/11"
        )
        print(
            f"upstream={summary['upstream_repo_url']}@{summary['upstream_commit_sha']} "
            f"| spdx={summary['license_spdx']} | pr={summary['vendoring_pr']}"
        )
        if summary["errors"]:
            for err in summary["errors"]:
                print(f"ERROR: {err}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
