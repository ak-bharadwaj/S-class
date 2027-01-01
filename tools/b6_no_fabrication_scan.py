#!/usr/bin/env python3
"""No-fabrication scan for Block 6 T0 audit bundles (6e-3).

For every raw artifact referenced in the bundle:
  1. Locates the content-addressed file under <evidence_dir> (sha256/<hex> or <hex>).
  2. Re-hashes raw bytes and confirms exact digest equality.
Also verifies `raw_artifacts_digest` and the canonical `bundle_sha256` payload digest.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import sys
from typing import Any, Mapping


def _sha256_prefixed(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def _locate_artifact(evidence_dir: pathlib.Path, digest: str) -> pathlib.Path | None:
    hex_part = digest.split(":", 1)[1] if digest.startswith("sha256:") else digest
    candidates = [
        evidence_dir / hex_part,
        evidence_dir / "sha256" / hex_part,
        evidence_dir / hex_part[:2] / hex_part,
        evidence_dir / "objects" / hex_part[:2] / hex_part,
        evidence_dir / "blobs" / hex_part,
    ]
    for c in candidates:
        if c.is_file():
            return c
    for hit in evidence_dir.rglob(hex_part):
        if hit.is_file():
            return hit
    return None


def _scan_knowledge_section(bundle: Mapping[str, Any]) -> list[str]:
    errors: list[str] = []
    know = bundle.get("knowledge")
    if know is None:
        return errors
    if not isinstance(know, Mapping):
        return ["knowledge section must be a mapping"]
    for pack in know.get("packs", ()):
        if not isinstance(pack, Mapping):
            errors.append("knowledge.packs entry must be mapping")
            continue
        for dk in ("content_digest", "manifest_bytes_digest", "evidence_digest"):
            if dk == "evidence_digest" and dk not in pack:
                continue
            dv = pack.get(dk)
            if dv is None:
                errors.append(f"knowledge.packs.{dk} missing or None")
            elif not isinstance(dv, str) or not dv.startswith("sha256:") or len(dv) != 71:
                errors.append(f"knowledge.packs.{dk} invalid digest: {dv!r}")
            elif len(set(dv.split(":", 1)[1])) == 1:
                errors.append(f"knowledge.packs.{dk} repeated-hex placeholder: {dv!r}")
    dec_log = know.get("decision_log")
    if dec_log is not None:
        if not isinstance(dec_log, Mapping):
            errors.append("knowledge.decision_log must be a mapping")
        else:
            hd = dec_log.get("head_digest")
            if hd != "GENESIS" and (
                not isinstance(hd, str) or not hd.startswith("sha256:") or len(hd) != 71 or len(set(hd.split(":", 1)[1])) == 1
            ):
                errors.append(f"knowledge.decision_log.head_digest invalid: {hd!r}")
            if "records" in dec_log and not isinstance(dec_log.get("records"), list):
                errors.append("knowledge.decision_log.records must be a list")
    for adv in know.get("advisory_packs", ()):
        if not isinstance(adv, Mapping):
            errors.append("knowledge.advisory_packs entry must be mapping")
            continue
        dv = adv.get("manifest_digest")
        if dv is not None:
            if not isinstance(dv, str) or not dv.startswith("sha256:") or len(dv) != 71:
                errors.append(f"knowledge.advisory_packs.manifest_digest invalid: {dv!r}")
            elif len(set(dv.split(":", 1)[1])) == 1:
                errors.append(f"knowledge.advisory_packs.manifest_digest repeated-hex placeholder: {dv!r}")
    return errors


def scan_bundle(bundle_path: pathlib.Path, evidence_dir: pathlib.Path) -> tuple[bool, list[str]]:
    errors: list[str] = []
    bundle: Mapping[str, Any] = json.loads(bundle_path.read_text(encoding="utf-8"))
    raw_map = bundle.get("raw_artifacts")
    if not isinstance(raw_map, dict) or not raw_map:
        return False, ["missing or empty raw_artifacts map in bundle"]
    expected_raw_dig = bundle.get("raw_artifacts_digest")
    actual_raw_dig = _sha256_prefixed(json.dumps(raw_map, sort_keys=True).encode("utf-8"))
    if expected_raw_dig != actual_raw_dig:
        errors.append(f"raw_artifacts_digest mismatch: expected={expected_raw_dig} actual={actual_raw_dig}")
    for name, dig in sorted(raw_map.items()):
        if not isinstance(dig, str) or not dig.startswith("sha256:") or len(dig) != 71:
            errors.append(f"{name}: invalid digest format {dig!r}")
            continue
        fp = _locate_artifact(evidence_dir, dig)
        if fp is None:
            errors.append(f"{name}: raw artifact missing for {dig}")
            continue
        actual = _sha256_prefixed(fp.read_bytes())
        if actual != dig:
            errors.append(f"{name}: raw artifact hash mismatch expected={dig} actual={actual}")
    # Verify bundle event_store_digest / replay_digest equality (fail closed when absent)
    ev_dig = bundle.get("event_store_digest") or (
        bundle.get("sources", {}).get("EventStore", {}).get("digest")
        if isinstance(bundle.get("sources"), dict)
        else None
    )
    rep_dig = bundle.get("replay_digest")
    rep2_dig = bundle.get("replay_2_digest")
    if rep_dig and ev_dig and ev_dig != "GENESIS":
        if rep_dig != ev_dig:
            errors.append("replay_digest != event_store_digest")
    elif bundle.get("event_count", 0):
        errors.append("missing event_store_digest or replay_digest for non-empty event_count")
    if rep2_dig is not None and ev_dig and ev_dig != "GENESIS":
        if rep2_dig != ev_dig:
            errors.append("replay_2_digest != event_store_digest")
    if "bundle_sha256" in bundle:
        from sclass.product.audit_export import _compute_bundle_sha256
        expected_bsha = bundle.get("bundle_sha256")
        actual_bsha = _compute_bundle_sha256({k: v for k, v in bundle.items() if k != "bundle_sha256"})
        if expected_bsha != actual_bsha:
            errors.append(f"bundle_sha256 mismatch: expected={expected_bsha} actual={actual_bsha}")
    errors.extend(_scan_knowledge_section(bundle))
    return len(errors) == 0, errors


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Verify Block 6 audit bundle against content-addressed raw artifacts")
    ap.add_argument("--bundle", required=True, help="Path to audit bundle JSON")
    ap.add_argument("--evidence-dir", required=True, help="Path to content-addressed raw artifact store")
    args = ap.parse_args(argv)
    ok, errors = scan_bundle(pathlib.Path(args.bundle), pathlib.Path(args.evidence_dir))
    if ok:
        print("NO_FABRICATION_SCAN: PASS unresolved=0")
        return 0
    print(f"NO_FABRICATION_SCAN: FAIL unresolved={len(errors)}")
    for err in errors:
        print(f"  ERROR: {err}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
