"""TEST-ONLY ephemeral Ed25519 pack-signing helper (Block 7, Rule L11).

NEVER imported from src/. Generates ephemeral in-memory Ed25519 keys for temp rehearsal
packs only; never writes private keys under the repository tree.
"""
from __future__ import annotations

import json
import pathlib
from typing import Any, Mapping, Optional

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from sclass.config.canonical import sha256_prefixed
from sclass.knowledge.digest import compute_manifest_signing_bytes, compute_pack_content_digest, compute_pack_evidence_digest, compute_pack_transformation_digest


def generate_rehearsal_publisher(
    tmp_path: pathlib.Path,
    *,
    publisher_key_ref: str = "rehearsal-pub-1",
    key_id: str = "rehearsal-key-1",
    trust_root: str = "rehearsal-root",
    principal_id: str = "rehearsal-publisher",
) -> tuple[Ed25519PrivateKey, pathlib.Path]:
    """Create an ephemeral Ed25519 keypair and a temp TRUSTED-PUBLISHERS.json file."""
    priv = Ed25519PrivateKey.generate()
    pub_hex = priv.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex()
    tmp_path.mkdir(parents=True, exist_ok=True)
    tp = tmp_path / "TRUSTED-PUBLISHERS.json"
    tp.write_text(
        json.dumps(
            {
                "schema_version": "1.0",
                "publishers": {
                    publisher_key_ref: {
                        "key_id": key_id,
                        "trust_root": trust_root,
                        "principal_id": principal_id,
                        "public_key_hex": pub_hex,
                        "status": "ACTIVE",
                    }
                },
            },
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
    return priv, tp


def write_signed_rehearsal_pack(
    pack_dir: pathlib.Path,
    *,
    private_key: Optional[Ed25519PrivateKey],
    pack_id: str = "demo-pack",
    version: str = "1.0.0",
    publisher_key_ref: str = "rehearsal-pub-1",
    license_id: str = "Apache-2.0",
    license_text: bytes = (pathlib.Path(__file__).resolve().parents[2] / "product" / "knowledge" / "spdx" / "Apache-2.0.txt").read_bytes(),
    content_files: Optional[Mapping[str, bytes]] = None,
    check_refs: Optional[list[str]] = None,
    capabilities: Optional[list[str]] = None,
    supported_work_types: Optional[list[str]] = None,
    minimum_kernel_version: str = "6.0.1",
    maximum_kernel_version: Optional[str] = "6.0.x",
    declared_floors: Optional[dict[str, int]] = None,
    provenance_override: Optional[dict[str, Any]] = None,
    extra_manifest_fields: Optional[dict[str, Any]] = None,
) -> pathlib.Path:
    """Write a complete temp knowledge pack (optionally Ed25519-signed) for Block 7 tests."""
    pack_dir.mkdir(parents=True, exist_ok=True)
    content_dir = pack_dir / "content"
    content_dir.mkdir(exist_ok=True)
    if content_files is not None:
        files = content_files
    else:
        _src_checks = pathlib.Path(__file__).resolve().parents[2] / "packs" / "python-backend" / "content" / "checks.json"
        files = {
            "guide.md": b"# Rehearsal Guide\n",
            "checks.json": _src_checks.read_bytes(),
        }
    file_hashes: dict[str, str] = {}
    for rel, data in sorted(files.items()):
        fpath = content_dir / rel
        fpath.parent.mkdir(parents=True, exist_ok=True)
        fpath.write_bytes(data)
        file_hashes[f"content/{rel}"] = sha256_prefixed(data)

    (pack_dir / "LICENSE").write_bytes(license_text)
    prov_dir = pack_dir / "provenance"
    prov_dir.mkdir(exist_ok=True)
    (prov_dir / "license.json").write_text(
        json.dumps({"license_id": license_id, "license_sha256": sha256_prefixed(license_text)}, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    prov_doc = provenance_override if provenance_override is not None else {
        "source_url": "https://example.invalid/sclass/rehearsal-pack",
        "revision": "0" * 39 + "1",
        "author_review_ref": "review-rehearsal-1",
        "file_sha256": file_hashes,
        "transformation_digest": compute_pack_transformation_digest(pack_dir),
        "transformation_scope": "sorted per-file sha256 digests under content/",
        "third_party_material": [],
    }
    (prov_dir / "source.json").write_text(json.dumps(prov_doc, sort_keys=True) + "\n", encoding="utf-8")

    manifest: dict[str, Any] = {
        "pack_id": pack_id,
        "version": version,
        "content_digest": compute_pack_content_digest(pack_dir),
        "evidence_digest": compute_pack_evidence_digest(pack_dir),
        "publisher_key_ref": publisher_key_ref,
        "supported_work_types": supported_work_types if supported_work_types is not None else ["FEATURE"],
        "minimum_kernel_version": minimum_kernel_version,
        "adapter_refs": [],
        "check_refs": check_refs if check_refs is not None else ["P4-ENTRY-APPLICABILITY"],
        "provenance_refs": ["provenance/source.json"],
        "license_id": license_id,
        "trust_tier": "CANDIDATE",
        "capabilities": capabilities if capabilities is not None else ["feature-playbook"],
    }
    if maximum_kernel_version is not None:
        manifest["maximum_kernel_version"] = maximum_kernel_version
    if declared_floors is not None:
        manifest["declared_floors"] = declared_floors
    if extra_manifest_fields:
        manifest.update(extra_manifest_fields)
    if private_key is not None:
        msg = compute_manifest_signing_bytes(manifest)
        sig_hex = private_key.sign(msg).hex()
        manifest["signature"] = f"ed25519:{sig_hex}"

    (pack_dir / "pack.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return pack_dir
