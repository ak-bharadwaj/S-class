# ==============================================================================
# TEST-ONLY HELPER — NOT FOR PRODUCTION USE (L11 / L21)
# Creates a temporary rehearsal adapter registry using ephemeral test keys.
# Every artifact produced under this registry carries authority_mode="REHEARSAL".
# Production verification MUST reject REHEARSAL exports.
# ==============================================================================
"""Temporary rehearsal adapter registry for Block 6 tests."""
from __future__ import annotations

import hashlib
import json
import pathlib
from typing import Any, Dict, Iterable, Mapping

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey


class RehearsalRegistryError(ValueError):
    """Raised when a REHEARSAL export is presented to a production verifier."""


def create_rehearsal_registry(
    temp_dir: pathlib.Path,
    adapter_ids: Iterable[str],
) -> Dict[str, Any]:
    """Create a temp rehearsal registry JSON file granting rehearsal-QUALIFIED status."""
    priv = Ed25519PrivateKey.generate()
    pub_hex = priv.public_key().public_bytes_raw().hex()
    adapters: Dict[str, Dict[str, Any]] = {}
    for aid in sorted(set(adapter_ids)):
        entry = {
            "adapter_id": aid,
            "status": "QUALIFIED",
            "authority_mode": "REHEARSAL",
            "rehearsal_key_pub": pub_hex,
        }
        raw = json.dumps(entry, sort_keys=True, separators=(",", ":")).encode("utf-8")
        entry["signature_hex"] = priv.sign(raw).hex()
        adapters[aid] = entry
    reg = {
        "schema_version": "1.0",
        "authority_mode": "REHEARSAL",
        "adapters": adapters,
    }
    reg_bytes = json.dumps(reg, sort_keys=True, indent=2).encode("utf-8")
    reg["registry_digest"] = hashlib.sha256(reg_bytes).hexdigest()
    out_path = temp_dir / "rehearsal_qualified_adapters.json"
    out_path.write_text(json.dumps(reg, sort_keys=True, indent=2) + "\n", encoding="utf-8", newline="\n")
    return reg


def tag_rehearsal_export(export_dict: Mapping[str, Any]) -> Dict[str, Any]:
    """Mark an audit export dictionary as REHEARSAL-scoped."""
    out = dict(export_dict)
    out["authority_mode"] = "REHEARSAL"
    return out


def verify_production_export(export_dict: Mapping[str, Any]) -> bool:
    """Fail closed if an export carries REHEARSAL authority mode."""
    mode = export_dict.get("authority_mode", "PRODUCTION")
    if mode != "PRODUCTION":
        raise RehearsalRegistryError(f"production verifier rejected non-PRODUCTION export: authority_mode={mode!r}")
    for rec in export_dict.get("gate_records") or []:
        if isinstance(rec, Mapping) and rec.get("authority_mode") == "REHEARSAL":
            raise RehearsalRegistryError("production verifier rejected REHEARSAL gate record")
    return True
