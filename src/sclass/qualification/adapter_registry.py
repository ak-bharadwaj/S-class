"""WI-113 Persisted, Digest-Checked Qualified Adapter Registry (S2 -> S1)."""
from __future__ import annotations

import copy
import csv
import json
import pathlib
import re
from typing import Any, Dict, Mapping, Optional, Tuple

from sclass.config.canonical import SHA256_HEX_RE, is_valid_sha256_hex, strict_json_loads
from sclass.qualification.contract_constants import (
    DECLARED_ADAPTER_CATEGORIES,
    EXTENSION_CATEGORIES,
)
from sclass.qualification.f10_validation import (
    compute_sha256_json,
    verify_non_agent_approval_set,
)
from sclass.qualification.record_generator import verify_qualification_record
from sclass.qualification.trust_keys import (
    load_trusted_registry_keys,
    parse_detached_signature_block,
    signature_preimage_bytes,
    verify_ed25519_with_runtime,
)

REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
DEFAULT_REGISTRY_PATH = REPO_ROOT / "product/qualification/qualified_adapters.json"
ADAPTER_ENTRY_SIGNING_DOMAIN = "sclass/qualified-adapter-entry/v1"

_SHA256_HEX_RE = SHA256_HEX_RE

_MUST_NEEDS_ENGINE_RAW_CACHE: Optional[Dict[str, str]] = None


def _resolve_store_path(store_path: Optional[pathlib.Path | str] = None) -> pathlib.Path:
    """Resolve registry store path at call time (no import-time capture or mutable bypass)."""
    if store_path is None:
        return pathlib.Path(DEFAULT_REGISTRY_PATH)
    return pathlib.Path(store_path)


def _get_must_engine_raw_map() -> Dict[str, str]:
    global _MUST_NEEDS_ENGINE_RAW_CACHE
    if _MUST_NEEDS_ENGINE_RAW_CACHE is None:
        v3_csv_path = REPO_ROOT / "product/MUST-ALLOCATION-V3.csv"
        mapping: Dict[str, str] = {}
        if v3_csv_path.is_file():
            with open(v3_csv_path, encoding="utf-8") as f:
                for row in csv.DictReader(f):
                    mapping[row["must_id"]] = row.get("needs_engine", "")
        _MUST_NEEDS_ENGINE_RAW_CACHE = mapping
    return _MUST_NEEDS_ENGINE_RAW_CACHE


def _is_extension_must(must_id: str) -> bool:
    raw = _get_must_engine_raw_map().get(must_id, "")
    return "EXTENSION" in raw or any(ext in raw for ext in EXTENSION_CATEGORIES)


def _extract_f10_category_for_must(must_id: str) -> Optional[str]:
    if _is_extension_must(must_id):
        return None
    raw = _get_must_engine_raw_map().get(must_id, "")
    if "ANY_DECLARED" in raw:
        return "ANY_DECLARED"
    for cat in sorted(DECLARED_ADAPTER_CATEGORIES):
        if cat in raw:
            return cat
    return None


REGISTRY_ENTRY_STATUS_KEY = "status"


def _canonical_entry_tuple(entry: Mapping[str, Any]) -> Tuple[str, ...]:
    return (
        str(entry["adapter_id"]),
        str(entry["adapter_version"]),
        str(entry["adapter_digest"]),
        str(entry["category"]),
        str(entry["qualification_record_ref"]),
        str(entry["record_digest"]),
        str(entry["approval_set_digest"]),
        str(entry[REGISTRY_ENTRY_STATUS_KEY]),
    )


def _is_valid_digest(val: Any) -> bool:
    if type(val) is not str:
        return False
    cleaned = val.strip().lower().removeprefix("sha256:")
    return bool(_SHA256_HEX_RE.match(cleaned)) and cleaned != "0" * 64


def write_empty_registry(store_path: Optional[pathlib.Path | str] = None) -> str:
    """Write an empty, digest-checked canonical registry store (LF-only)."""
    p = _resolve_store_path(store_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    body = {"schema_version": "1.0", "adapters": {}}
    digest = compute_sha256_json(body)
    full = {"schema_version": "1.0", "adapters": {}, "registry_digest": digest}
    p.write_text(json.dumps(full, sort_keys=True, indent=2) + "\n", encoding="utf-8", newline="\n")
    return digest


def load_qualified_adapters(
    store_path: Optional[pathlib.Path | str] = None,
    *,
    trusted_keys_path: Optional[pathlib.Path | str] = None,
) -> Dict[str, Dict[str, Any]]:
    """Read, digest-verify, and Ed25519-verify qualified adapters. Any tamper/untrusted => ignored."""
    p = _resolve_store_path(store_path)
    if not p.is_file():
        return {}
    try:
        data = strict_json_loads(p.read_text(encoding="utf-8"))
    except Exception:
        return {}

    if not isinstance(data, dict):
        return {}
    reg_digest = data.get("registry_digest")
    adapters_raw = data.get("adapters")
    schema_ver = data.get("schema_version")
    if (
        schema_ver != "1.0"
        or not isinstance(adapters_raw, dict)
        or not _is_valid_digest(reg_digest)
    ):
        return {}

    expected_digest = compute_sha256_json({"schema_version": schema_ver, "adapters": adapters_raw})
    if str(reg_digest).strip().lower() != expected_digest:
        return {}

    valid: Dict[str, Dict[str, Any]] = {}
    required_str = (
        "adapter_id",
        "adapter_version",
        "adapter_digest",
        "category",
        "qualification_record_ref",
        "record_digest",
        "approval_set_digest",
        "status",
    )
    for aid, entry in adapters_raw.items():
        if not isinstance(entry, dict):
            continue
        if any(type(entry.get(k)) is not str or not str(entry.get(k)).strip() for k in required_str):
            continue
        if str(entry.get("adapter_id")) != str(aid):
            continue
        cat = entry.get("category")
        if cat in EXTENSION_CATEGORIES or cat not in DECLARED_ADAPTER_CATEGORIES:
            continue
        if entry.get(REGISTRY_ENTRY_STATUS_KEY) != "QUALIFIED":
            continue
        if not _is_valid_digest(entry.get("adapter_digest")) or not _is_valid_digest(entry.get("record_digest")):
            continue
        parsed_sig = parse_detached_signature_block(entry.get("entry_signature"))
        if parsed_sig is None:
            continue
        sig_block, principal_id = parsed_sig
        preimage = signature_preimage_bytes(ADAPTER_ENTRY_SIGNING_DOMAIN, _canonical_entry_tuple(entry))
        ok_sig, _ = verify_ed25519_with_runtime(
            sig_block,
            preimage,
            principal_id=principal_id,
            trusted_keys_path=trusted_keys_path,
        )
        if not ok_sig:
            continue
        valid[str(aid)] = dict(entry)
    return valid


def register_qualified_adapter(
    *,
    store_path: Optional[pathlib.Path | str] = None,
    adapter_id: str,
    adapter_version: str,
    adapter_digest: str,
    category: str,
    qualification_record_ref: str,
    qualification_record: Mapping[str, Any],
    approval_set: Any,
    approval_context: Mapping[str, Any],
    signing_private_key: Any = None,
    signer_key_id: Optional[str] = None,
    signer_trust_root: Optional[str] = None,
    signer_principal_id: Optional[str] = None,
    trusted_keys_path: Optional[pathlib.Path | str] = None,
) -> Dict[str, Any]:
    """Write a qualified adapter entry ONLY via verified non-agent ApprovalSet + Ed25519 entry signature."""
    if type(adapter_id) is not str or not adapter_id.strip():
        raise ValueError("adapter_id must be a non-empty string")
    if type(adapter_version) is not str or not adapter_version.strip():
        raise ValueError("adapter_version must be a non-empty string")
    if not _is_valid_digest(adapter_digest):
        raise ValueError("adapter_digest must be a valid non-zero sha256")
    if category in EXTENSION_CATEGORIES or category not in DECLARED_ADAPTER_CATEGORIES:
        raise ValueError(f"Category '{category}' is not a normative F10 category")

    trusted_keys = load_trusted_registry_keys(trusted_keys_path)
    if not trusted_keys:
        raise PermissionError("No trusted registry signing keys configured (OWNER-DECISION I)")
    if (
        signing_private_key is None
        or type(signer_key_id) is not str
        or not signer_key_id.strip()
        or type(signer_trust_root) is not str
        or not signer_trust_root.strip()
    ):
        raise PermissionError("Ed25519 signing_private_key, signer_key_id, and signer_trust_root are required")
    matched_key = next(
        (k for k in trusted_keys if k.key_id == signer_key_id and k.trust_root == signer_trust_root),
        None,
    )
    if matched_key is None:
        raise PermissionError(f"Signer key {signer_key_id!r} for root {signer_trust_root!r} is not pinned")
    if signer_principal_id is not None and matched_key.principal_id != signer_principal_id:
        raise PermissionError("Signer principal_id does not match pinned key principal")

    ok_auth, auth_msg = verify_non_agent_approval_set(approval_set, approval_context)
    if not ok_auth:
        raise ValueError(f"Unauthorized adapter registration: {auth_msg}")

    ok_rec, rec_msg = verify_qualification_record(qualification_record)
    if not ok_rec:
        raise ValueError(f"Invalid qualification record: {rec_msg}")
    q_status = qualification_record.get("qualification_status")
    if q_status in ("BLOCKED", "DROPPED", "L1_ONLY"):
        raise ValueError(
            f"Cannot register adapter with qualification_status={q_status!r}"
        )

    approval_set_digest = compute_sha256_json(approval_set)
    approvals = list(approval_set.get("approvals") or []) if isinstance(approval_set, Mapping) else []
    first_apr = dict(approvals[0]) if approvals and isinstance(approvals[0], Mapping) else {}
    approval_id = str(first_apr.get("approval_id") or "")
    principal_id = str(first_apr.get("principal_id") or "")
    principal_role = str(first_apr.get("principal_role") or "")
    set_id = str(approval_set.get("set_id") or "") if isinstance(approval_set, Mapping) else ""

    final_record = copy.deepcopy(dict(qualification_record))
    final_record.pop("record_digest", None)
    final_record["reviewer_reference"] = {
        "status": "VERIFIED",
        "value": {
            "set_id": set_id,
            "approval_id": approval_id,
            "principal_id": principal_id,
            "principal_role": principal_role,
            "approval_set_digest": approval_set_digest,
        },
        "evidence_ref": {
            "runner_output_id": f"approval_record:{approval_id}",
            "sha256": approval_set_digest,
        },
    }
    header = dict(final_record.get("_header") or {})
    header["reasons"] = [r for r in (header.get("reasons") or []) if r != "PENDING_REVIEWER_REFERENCE"]
    final_record["_header"] = header
    final_record["qualification_status"] = "QUALIFIED"
    final_record["record_digest"] = compute_sha256_json(final_record)

    ok_final, msg_final = verify_qualification_record(final_record)
    if not ok_final:
        raise ValueError(f"Cannot promote qualification record to QUALIFIED: {msg_final}")

    new_entry: Dict[str, Any] = {
        "adapter_id": adapter_id,
        "adapter_version": adapter_version,
        "adapter_digest": adapter_digest,
        "category": category,
        "qualification_record_ref": qualification_record_ref,
        "record_digest": str(final_record["record_digest"]),
        "approval_set_digest": approval_set_digest,
        "status": "QUALIFIED",
    }
    preimage = signature_preimage_bytes(ADAPTER_ENTRY_SIGNING_DOMAIN, _canonical_entry_tuple(new_entry))
    sig_bytes = signing_private_key.sign(preimage)
    new_entry["entry_signature"] = {
        "algorithm": "ed25519",
        "key_id": matched_key.key_id,
        "trust_root": matched_key.trust_root,
        "principal_id": matched_key.principal_id,
        "canonicalization_version": "c1",
        "signature_hex": sig_bytes.hex(),
    }

    parsed_sig = parse_detached_signature_block(new_entry["entry_signature"])
    assert parsed_sig is not None
    ok_sig, sig_err = verify_ed25519_with_runtime(
        parsed_sig[0],
        preimage,
        principal_id=parsed_sig[1],
        trusted_keys_path=trusted_keys_path,
    )
    if not ok_sig:
        raise PermissionError(f"Detached Ed25519 entry signature verification failed: {sig_err}")

    existing = load_qualified_adapters(store_path, trusted_keys_path=trusted_keys_path)
    existing[adapter_id] = new_entry

    p = _resolve_store_path(store_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    body = {"schema_version": "1.0", "adapters": existing}
    reg_digest = compute_sha256_json(body)
    full = {"schema_version": "1.0", "adapters": existing, "registry_digest": reg_digest}
    p.write_text(json.dumps(full, sort_keys=True, indent=2) + "\n", encoding="utf-8", newline="\n")
    return {**full, "final_qualification_record": final_record}


def is_adapter_qualified(
    adapter_id: str,
    *,
    adapter_digest: Optional[str] = None,
    category: Optional[str] = None,
    store_path: Optional[pathlib.Path | str] = None,
) -> bool:
    """Return True iff adapter_id is registered and QUALIFIED with matching digest & category."""
    if type(adapter_id) is not str or not adapter_id.strip():
        return False
    adapters = load_qualified_adapters(store_path)
    entry = adapters.get(adapter_id)
    if not entry:
        return False
    if entry.get("status") != "QUALIFIED":
        return False
    if adapter_digest is not None and entry.get("adapter_digest") != adapter_digest:
        return False
    if category is not None and entry.get("category") != category:
        return False
    return True


def has_qualified_adapter_for_must(
    must_id: str,
    *,
    adapter_ref: Optional[Mapping[str, Any]] = None,
    store_path: Optional[pathlib.Path | str] = None,
    trusted_keys_path: Optional[pathlib.Path | str] = None,
) -> Tuple[bool, str]:
    """Lookup engine qualification for a needs_engine MUST bound strictly to adapter identity."""
    if _is_extension_must(must_id):
        return False, "ENGINE_NOT_QUALIFIED"

    adapters = load_qualified_adapters(store_path, trusted_keys_path=trusted_keys_path)
    if not adapters:
        return False, "ENGINE_NOT_QUALIFIED"

    if not isinstance(adapter_ref, Mapping):
        return False, "ENGINE_NOT_QUALIFIED"

    aid = adapter_ref.get("adapter_id")
    adig = adapter_ref.get("adapter_digest")
    acat = adapter_ref.get("category")
    if (
        type(aid) is not str
        or not aid.strip()
        or type(adig) is not str
        or not _is_valid_digest(adig)
        or type(acat) is not str
        or not acat.strip()
    ):
        return False, "ENGINE_NOT_QUALIFIED"
    if acat in EXTENSION_CATEGORIES or acat not in DECLARED_ADAPTER_CATEGORIES:
        return False, "ENGINE_NOT_QUALIFIED"

    req_category = _extract_f10_category_for_must(must_id)
    if req_category is None:
        return False, "ENGINE_NOT_QUALIFIED"
    if req_category != "ANY_DECLARED" and acat != req_category:
        return False, "ENGINE_NOT_QUALIFIED"

    entry = adapters.get(aid)
    if (
        entry
        and entry.get("status") == "QUALIFIED"
        and entry.get("adapter_digest") == adig
        and entry.get("category") == acat
    ):
        return True, "QUALIFIED"
    return False, "ENGINE_NOT_QUALIFIED"
