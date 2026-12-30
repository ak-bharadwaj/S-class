#!/usr/bin/env python3
"""Build/verify content digest for a knowledge pack and optionally sign with a caller-supplied key.

Never embeds or generates signing keys (Rule L11). Production signing is BLOCKED_ON_OWNER.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))

from sclass.knowledge.digest import compute_manifest_signing_bytes, compute_pack_content_digest, compute_pack_evidence_digest


def build_pack(pack_dir: pathlib.Path, *, key_pem_path: pathlib.Path | None = None, write: bool = False) -> dict[str, object]:
    mpath = pack_dir / "pack.json"
    manifest = json.loads(mpath.read_text(encoding="utf-8"))
    computed = compute_pack_content_digest(pack_dir)
    manifest["content_digest"] = computed
    computed_ev = compute_pack_evidence_digest(pack_dir)
    manifest["evidence_digest"] = computed_ev
    if key_pem_path is not None:
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        from cryptography.hazmat.primitives.serialization import load_pem_private_key

        key = load_pem_private_key(key_pem_path.read_bytes(), password=None)
        if not isinstance(key, Ed25519PrivateKey):
            raise ValueError("signing key must be Ed25519")
        msg = compute_manifest_signing_bytes(manifest)
        manifest["signature"] = "ed25519:" + key.sign(msg).hex()
    if write:
        mpath.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    return manifest


def main() -> int:
    ap = argparse.ArgumentParser(description="Compute canonical digest (and optionally sign) a knowledge pack.")
    ap.add_argument("pack_dir", type=pathlib.Path)
    ap.add_argument("--key-pem", type=pathlib.Path, default=None, help="Optional Ed25519 private key PEM (never in repo)")
    ap.add_argument("--write", action="store_true", help="Write updated pack.json")
    args = ap.parse_args()
    out = build_pack(args.pack_dir, key_pem_path=args.key_pem, write=args.write)
    print(json.dumps({"pack_id": out["pack_id"], "content_digest": out["content_digest"], "evidence_digest": out["evidence_digest"], "signed": "signature" in out}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
