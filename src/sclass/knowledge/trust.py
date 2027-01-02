"""Knowledge-pack signature and trusted-publisher verification (7b-3, B7-R3, B7-R11).

Reuses ``sclass.qualification.trust_keys.verify_ed25519_with_runtime`` (rank 6).
Never generates signing keys in src/ (L11). Default trusted-publishers file ships empty.
"""
from __future__ import annotations

from dataclasses import dataclass
import json
import os
import pathlib
import stat
import tempfile
from typing import Any, Mapping, Optional

from sclass.config.canonical import is_valid_sha256_hex, strict_json_loads
from sclass.knowledge.digest import compute_manifest_signing_bytes
from sclass.knowledge.manifest import LoadedPack
from sclass.qualification.trust_keys import parse_detached_signature_block, verify_ed25519_with_runtime

_REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
DEFAULT_TRUSTED_PUBLISHERS_PATH = _REPO_ROOT / "product" / "knowledge" / "TRUSTED-PUBLISHERS.json"


@dataclass(frozen=True)
class SignatureVerificationOutcome:
    """Typed outcome of pack signature verification."""

    valid: bool
    verdict: str
    publisher_key_ref: Optional[str]


def _load_trusted_publishers(path: pathlib.Path) -> tuple[dict[str, dict[str, str]], Optional[str]]:
    if not path.exists():
        return {}, "trusted_publishers_missing"
    st = os.lstat(path)
    if stat.S_ISLNK(st.st_mode) or not stat.S_ISREG(st.st_mode):
        return {}, "trusted_publishers_invalid"
    try:
        data = strict_json_loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}, "trusted_publishers_invalid_json"
    if not isinstance(data, Mapping) or data.get("schema_version") != "1.0":
        return {}, "trusted_publishers_invalid_schema"
    pubs = data.get("publishers")
    if not isinstance(pubs, Mapping):
        return {}, "trusted_publishers_invalid_schema"
    out: dict[str, dict[str, str]] = {}
    for ref, rec in pubs.items():
        if not isinstance(rec, Mapping):
            return {}, "trusted_publishers_invalid_entry"
        pub_hex = rec.get("public_key_hex")
        key_id = rec.get("key_id")
        trust_root = rec.get("trust_root")
        principal_id = rec.get("principal_id")
        status = rec.get("status")
        if (
            type(ref) is not str or not ref.strip()
            or type(key_id) is not str or not key_id.strip()
            or type(trust_root) is not str or not trust_root.strip()
            or type(principal_id) is not str or not principal_id.strip()
            or type(pub_hex) is not str
            or type(status) is not str or not status.strip()
        ):
            return {}, "trusted_publishers_invalid_entry"
        if not is_valid_sha256_hex(pub_hex, allow_zero=False):
            return {}, "invalid_publisher_key"
        if status != "ACTIVE":
            continue
        out[ref] = {
            "key_id": key_id,
            "trust_root": trust_root,
            "principal_id": principal_id,
            "public_key_hex": pub_hex.strip().lower(),
            "status": "ACTIVE",
        }
    return out, None


def verify_pack_signature(
    pack: LoadedPack,
    *,
    trusted_publishers_path: Optional[pathlib.Path | str] = None,
) -> SignatureVerificationOutcome:
    """Verify Ed25519 signature over canonical manifest bytes excluding ``signature``."""
    key_ref = pack.manifest.get("publisher_key_ref")
    ref_str = key_ref if type(key_ref) is str and key_ref.strip() else None

    if not pack.signature_present:
        return SignatureVerificationOutcome(valid=False, verdict="signature_missing", publisher_key_ref=ref_str)
    if ref_str is None:
        return SignatureVerificationOutcome(valid=False, verdict="missing_publisher_key_ref", publisher_key_ref=None)

    tp_path = pathlib.Path(trusted_publishers_path) if trusted_publishers_path is not None else DEFAULT_TRUSTED_PUBLISHERS_PATH
    publishers, load_err = _load_trusted_publishers(tp_path)
    if load_err is not None:
        return SignatureVerificationOutcome(valid=False, verdict=load_err, publisher_key_ref=ref_str)
    if not publishers:
        return SignatureVerificationOutcome(valid=False, verdict="untrusted_publisher", publisher_key_ref=ref_str)

    pub_entry = publishers.get(ref_str)
    if pub_entry is None:
        return SignatureVerificationOutcome(valid=False, verdict="unknown_publisher", publisher_key_ref=ref_str)
    if not is_valid_sha256_hex(pub_entry["public_key_hex"], allow_zero=False):
        return SignatureVerificationOutcome(valid=False, verdict="invalid_publisher_key", publisher_key_ref=ref_str)

    raw_sig = pack.manifest.get("signature")
    if type(raw_sig) is not str or not raw_sig.strip():
        return SignatureVerificationOutcome(valid=False, verdict="invalid_signature_format", publisher_key_ref=ref_str)
    if ":" not in raw_sig:
        return SignatureVerificationOutcome(valid=False, verdict="invalid_algorithm", publisher_key_ref=ref_str)
    alg, sig_hex = raw_sig.split(":", 1)
    if alg != "ed25519":
        return SignatureVerificationOutcome(valid=False, verdict="invalid_algorithm", publisher_key_ref=ref_str)
    if len(sig_hex) != 128 or sig_hex != sig_hex.lower():
        return SignatureVerificationOutcome(valid=False, verdict="invalid_signature_format", publisher_key_ref=ref_str)
    try:
        bytes.fromhex(sig_hex)
    except ValueError:
        return SignatureVerificationOutcome(valid=False, verdict="invalid_signature_format", publisher_key_ref=ref_str)

    parsed = parse_detached_signature_block({
        "algorithm": "ed25519",
        "key_id": pub_entry["key_id"],
        "trust_root": pub_entry["trust_root"],
        "canonicalization_version": "c1",
        "signature_hex": sig_hex,
        "principal_id": pub_entry["principal_id"],
    })
    if parsed is None:
        return SignatureVerificationOutcome(valid=False, verdict="invalid_signature_format", publisher_key_ref=ref_str)
    sig_block, principal_id = parsed
    message = compute_manifest_signing_bytes(pack.manifest)

    # Adapt trusted-publishers entry to the trust_keys.py pinned-key JSON contract in a temp file.
    with tempfile.NamedTemporaryFile("w", suffix=".json", encoding="utf-8", delete=False) as tf:
        temp_keys_path = pathlib.Path(tf.name)
        json.dump(
            {"schema_version": "1.0", "trusted_keys": [pub_entry]},
            tf,
            sort_keys=True,
        )
    try:
        ok, reason = verify_ed25519_with_runtime(
            sig_block,
            message,
            principal_id=principal_id,
            trusted_keys_path=temp_keys_path,
        )
    finally:
        temp_keys_path.unlink(missing_ok=True)
    if not ok:
        return SignatureVerificationOutcome(valid=False, verdict=f"invalid_signature:{reason}", publisher_key_ref=ref_str)
    return SignatureVerificationOutcome(valid=True, verdict="valid", publisher_key_ref=ref_str)
