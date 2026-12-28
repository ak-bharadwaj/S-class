#!/usr/bin/env python3
"""Block 6 PR 6b-5: Generate 16-field qualification records for the 10 captured engines.

Leaves ``product/qualification/qualified_adapters.json`` untouched (L21).
Sets ``reviewer_reference="UNVERIFIED"`` (requires Ak's ApprovalRecord, OWNER-DECISION I).
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import sys

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))

from sclass.qualification.record_generator import generate_qualification_record, verify_qualification_record

MANIFEST_PATH = REPO_ROOT / "product" / "qualification" / "facts" / "manifest.json"
RECORDS_DIR = REPO_ROOT / "product" / "qualification" / "records_b6"


def main() -> int:
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    as_of = str(manifest["captured_at_utc"])[:10]
    manifest_sha = hashlib.sha256(MANIFEST_PATH.read_bytes()).hexdigest()
    RECORDS_DIR.mkdir(parents=True, exist_ok=True)
    for row in manifest["engines"]:
        eng = row["engine"]
        facts_rel = f"product/qualification/facts/{eng}/facts.json"
        facts_sha = row["raw_files"]["facts.json"]
        ref = {"file_path": facts_rel, "sha256": facts_sha}
        lock_ref = {"file_path": row["lock_file"], "sha256": row["lock_sha256"]} if row["lock_sha256"] != "UNVERIFIED" else {"file_path": MANIFEST_PATH.relative_to(REPO_ROOT).as_posix(), "sha256": manifest_sha}
        reasons = ["BLOCK6_L1_CANDIDATE_NO_OWNER_GRANT", "NO_OWNER_APPROVAL_RECORD"]
        if eng == "ruff":
            reasons.append("L1_CLAIM_ONLY_NEVER_GATE_EVIDENCE")
        if eng == "gitleaks":
            reasons.append("OPTIONAL_L1_BINARY_UNQUALIFIED")
        if "CLASSIFIER_ONLY" in str(row["license"]):
            reasons.append("SPDX_UNVERIFIED_CLASSIFIER_ONLY")
        rec = generate_qualification_record(
            tool_id=eng,
            category=row["category"],
            as_of=as_of,
            field_values={
                "upstream_repository": f"https://github.com/{row['repo']}",
                "immutable_ref": row["version"],
                "license_obligations": row["license"],
                "dependency_summary": {"version": row["version"], "lock_file": row["lock_file"], "lock_sha256": row["lock_sha256"]},
                "security_review": "UNVERIFIED",
                "test_ci_evidence": "UNVERIFIED",
                "install_digest": row["lock_sha256"],
                "os_runtime_assumptions": "Linux x86_64 + bubblewrap sandbox (PASS 1)",
                "consumed_api": "F10 Protocol v1 JSON envelope",
                "adapter_contract_version": "1.0",
                "replacement_candidate": "UNVERIFIED",
                "fallback": "MISSING (fail-closed)",
                "known_failure_modes": "malformed/truncated/timeout/missing-binary -> MISSING",
                "qualification_status": row["level"],
                "reviewer_reference": "UNVERIFIED",
            },
            field_evidence_refs={
                "upstream_repository": ref,
                "immutable_ref": ref,
                "license_obligations": ref,
                "dependency_summary": lock_ref,
                "install_digest": lock_ref,
                "qualification_status": {"file_path": MANIFEST_PATH.relative_to(REPO_ROOT).as_posix(), "sha256": manifest_sha},
            },
            extra_reasons=reasons,
        )
        ok, detail = verify_qualification_record(rec)
        if not ok:
            print(f"FAIL verify record for {eng}: {detail}", file=sys.stderr)
            return 1
        out_path = RECORDS_DIR / f"{eng}.json"
        out_path.write_text(json.dumps(rec, sort_keys=True, indent=2) + "\n", encoding="utf-8", newline="\n")
        print(f"RECORD_OK {eng:14s} -> {out_path.relative_to(REPO_ROOT).as_posix()} level={row['level']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
