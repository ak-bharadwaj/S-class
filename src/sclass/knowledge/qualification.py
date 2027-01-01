"""16-field OSS qualification envelope and scope-specific activation facts (6.8, PD-CH6-014/003)."""
from __future__ import annotations

from typing import Any, Mapping, Optional, Sequence

from sclass.qualification.contract_constants import OSS_QUALIFICATION_FIELDS

REQUIRED_16_FIELDS: tuple[str, ...] = tuple(OSS_QUALIFICATION_FIELDS)
PACK_QUALIFICATION_STATUS_KEY = "status"


def build_pack_qualification_record(
    *,
    pack_id: str,
    version: str,
    evidence_refs: Optional[Mapping[str, Any]] = None,
    verified_fields: Optional[Mapping[str, Any]] = None,
) -> dict[str, Any]:
    """Build a 16-field qualification record envelope; fields remain UNVERIFIED unless evidenced."""
    ev_map = evidence_refs if isinstance(evidence_refs, Mapping) else {}
    ver_map = verified_fields if isinstance(verified_fields, Mapping) else {}
    fields: dict[str, dict[str, Any]] = {}
    for fname in REQUIRED_16_FIELDS:
        ref = ev_map.get(fname)
        claimed = ver_map.get(fname)
        if claimed == "VERIFIED" and type(ref) is str and ref.strip():
            fields[fname] = {"status": "VERIFIED", "evidence_ref": ref}
        else:
            fields[fname] = {
                "status": "UNVERIFIED",
                "evidence_ref": ref if (type(ref) is str and ref.strip()) else None,
            }
    return {
        "pack_id": pack_id,
        "version": version,
        PACK_QUALIFICATION_STATUS_KEY: "UNVERIFIED",
        "fields": fields,
    }


def derive_activation_facts(
    *,
    pack_id: str,
    version: str,
    kernel_version: str,
    stack_id: str,
    adapter_families: Sequence[str],
    qualification_records: Sequence[Mapping[str, Any]],
    revocation_records: Sequence[Mapping[str, Any]],
) -> tuple[bool, bool]:
    """Derive ``(scope_specific_qualification, effective_revocation_present)``."""
    target_scope = (pack_id, version, kernel_version, stack_id, tuple(sorted(adapter_families)))
    scope_qualified = False
    for rec in qualification_records:
        if not isinstance(rec, Mapping):
            continue
        if rec.get(PACK_QUALIFICATION_STATUS_KEY) != "QUALIFIED":
            continue
        # B5: bare self-asserted QUALIFIED dict cannot qualify activation; require all 16 §6.8 fields
        if not all(type(rec.get(f)) is str and bool(rec[f].strip()) for f in REQUIRED_16_FIELDS):
            continue
        if not all(
            len(rec[df]) == 71 and rec[df].startswith("sha256:")
            and all(c in "0123456789abcdef" for c in rec[df][7:])
            and rec[df] != "sha256:" + "0" * 64
            for df in ("install_digest", "record_digest")
        ):
            continue
        rec_fams = rec.get("adapter_families")
        rec_scope = (
            rec.get("pack_id"),
            rec.get("version"),
            rec.get("kernel_version"),
            rec.get("stack_id"),
            tuple(sorted(rec_fams)) if isinstance(rec_fams, (list, tuple)) else (),
        )
        if rec_scope == target_scope:
            scope_qualified = True
            break

    has_effective_revocation = any(
        isinstance(rev, Mapping)
        and rev.get("pack_id") == pack_id
        and rev.get("version") == version
        and rev.get("effective") is True
        for rev in revocation_records
    )
    return scope_qualified, has_effective_revocation
