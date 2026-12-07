"""WI-113 Persisted, Digest-Checked Qualified Adapter Registry (S2 -> S1)."""
from __future__ import annotations

import copy
import csv
import json
import pathlib
import re
from typing import Any, Dict, Mapping, Optional, Tuple

from sclass.product.adapter_qualification_contract import (
    DECLARED_ADAPTER_CATEGORIES,
    EXTENSION_CATEGORIES,
)
from sclass.qualification.f10_validation import (
    compute_sha256_json,
    verify_non_agent_approval_set,
)
from sclass.qualification.record_generator import verify_qualification_record

REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
DEFAULT_REGISTRY_PATH = REPO_ROOT / "product/qualification/qualified_adapters.json"
_V3_CSV_PATH = REPO_ROOT / "product/MUST-ALLOCATION-V3.csv"

_SHA256_HEX_RE = re.compile(r"^[0-9a-fA-F]{64}$")

_MUST_NEEDS_ENGINE_RAW_CACHE: Optional[Dict[str, str]] = None


def _resolve_store_path(store_path: Optional[pathlib.Path | str] = None) -> pathlib.Path:
    """Resolve registry store path at call time (no import-time capture or mutable bypass)."""
    if store_path is None:
        return pathlib.Path(DEFAULT_REGISTRY_PATH)
    return pathlib.Path(store_path)


def _get_must_engine_raw_map() -> Dict[str, str]:
    global _MUST_NEEDS_ENGINE_RAW_CACHE
    if _MUST_NEEDS_ENGINE_RAW_CACHE is None:
        mapping: Dict[str, str] = {}
        if _V3_CSV_PATH.is_file():
            with open(_V3_CSV_PATH, encoding="utf-8") as f:
                for row in csv.DictReader(f):
                    mapping[row["must_id"]] = row.get("needs_engine", "")
        _MUST_NEEDS_ENGINE_RAW_CACHE = mapping
    return _MUST_NEEDS_ENGINE_RAW_CACHE


def _extract_f10_category_for_must(must_id: str) -> Optional[str]:
    raw = _get_must_engine_raw_map().get(must_id, "")
    for cat in DECLARED_ADAPTER_CATEGORIES:
        if cat in raw:
            return cat
    return None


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
) -> Dict[str, Dict[str, Any]]:
    """Read and digest-verify qualified adapters. Absent or tampered store => empty dict (0 qualified)."""
    p = _resolve_store_path(store_path)
    if not p.is_file():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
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
    for aid, entry in adapters_raw.items():
        if not isinstance(entry, dict):
            continue
        cat = entry.get("category")
        if cat in EXTENSION_CATEGORIES or cat not in DECLARED_ADAPTER_CATEGORIES:
            continue
        if entry.get("status") != "QUALIFIED":
            continue
        if not _is_valid_digest(entry.get("adapter_digest")) or not _is_valid_digest(entry.get("record_digest")):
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
) -> Dict[str, Any]:
    """Write a qualified adapter entry ONLY via verified non-agent ApprovalSet + QUALIFIED 16-field record."""
    if type(adapter_id) is not str or not adapter_id.strip():
        raise ValueError("adapter_id must be a non-empty string")
    if type(adapter_version) is not str or not adapter_version.strip():
        raise ValueError("adapter_version must be a non-empty string")
    if not _is_valid_digest(adapter_digest):
        raise ValueError("adapter_digest must be a valid non-zero sha256")
    if category in EXTENSION_CATEGORIES or category not in DECLARED_ADAPTER_CATEGORIES:
        raise ValueError(f"Category '{category}' is not a normative F10 category")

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

    existing = load_qualified_adapters(store_path)
    existing[adapter_id] = {
        "adapter_id": adapter_id,
        "adapter_version": adapter_version,
        "adapter_digest": adapter_digest,
        "category": category,
        "qualification_record_ref": qualification_record_ref,
        "record_digest": str(final_record["record_digest"]),
        "approval_set_digest": approval_set_digest,
        "status": "QUALIFIED",
    }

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
) -> Tuple[bool, str]:
    """Lookup engine qualification for a needs_engine MUST bound strictly to adapter identity."""
    adapters = load_qualified_adapters(store_path)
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
    if req_category is None or acat != req_category:
        return False, "ENGINE_NOT_QUALIFIED"

    if is_adapter_qualified(aid, adapter_digest=adig, category=acat, store_path=store_path):
        return True, "QUALIFIED"
    return False, "ENGINE_NOT_QUALIFIED"
