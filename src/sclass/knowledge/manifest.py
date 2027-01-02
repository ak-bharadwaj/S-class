"""Strict knowledge-pack manifest loader (Master 6.1, Appendix A, B7-R1, B7-R11).

Reads schema files by filesystem path only — zero imports from ``sclass.product``.
"""
from __future__ import annotations

from dataclasses import dataclass
import os
import pathlib
import stat
from typing import Any, Mapping, Optional

from jsonschema import Draft202012Validator

from sclass.config.canonical import (
    is_nonzero_sha256_digest_any,
    sha256_prefixed,
    strict_json_loads,
)
from sclass.knowledge.digest import (
    MAX_ARTIFACT_BYTES,
    MAX_REFERENCE_COUNT,
    compute_pack_content_digest,
    compute_pack_evidence_digest,
)
from sclass.knowledge.work_types import normalize_work_type

_REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
DEFAULT_EXT_SCHEMA_PATH = _REPO_ROOT / "src" / "sclass" / "product" / "schemas" / "knowledge_pack_manifest_v1_ext.json"

TRUST_TIERS = frozenset({"CANDIDATE", "QUARANTINED", "QUALIFIED", "ACTIVE", "REVOKED", "REPLACED"})
_REQUIRED_KEYS = frozenset({
    "pack_id",
    "version",
    "content_digest",
    "evidence_digest",
    "publisher_key_ref",
    "supported_work_types",
    "minimum_kernel_version",
    "adapter_refs",
    "check_refs",
    "provenance_refs",
    "license_id",
    "trust_tier",
    "capabilities",
})
_OPTIONAL_KEYS = frozenset({
    "signature",
    "maximum_kernel_version",
    "revocation_ref",
    "supported_stack_ids",
    "created_at",
    "declared_floors",
})
_ALLOWED_KEYS = _REQUIRED_KEYS | _OPTIONAL_KEYS


@dataclass(frozen=True)
class LoadedPack:
    """Strictly loaded pack metadata and computed integrity facts."""

    pack_dir: pathlib.Path
    manifest: dict[str, Any]
    manifest_bytes_digest: str
    computed_content_digest: Optional[str]
    content_digest_matches: bool
    signature_present: bool
    errors: tuple[str, ...]
    computed_evidence_digest: Optional[str] = None
    evidence_digest_matches: bool = False

    @property
    def pack_id(self) -> Optional[str]:
        v = self.manifest.get("pack_id")
        return v if type(v) is str else None

    @property
    def version(self) -> Optional[str]:
        v = self.manifest.get("version")
        return v if type(v) is str else None

    @property
    def ok_schema(self) -> bool:
        return len(self.errors) == 0


def _is_nonempty_str(val: Any) -> bool:
    return type(val) is str and bool(val.strip())


def _validate_str_list(obj: Mapping[str, Any], key: str, *, allow_empty: bool) -> list[str]:
    val = obj.get(key)
    if not isinstance(val, list):
        return [f"field_type_invalid:{key}:expected_list"]
    if len(val) > MAX_REFERENCE_COUNT:
        return [f"reference_bound_exceeded:{key}:{len(val)}"]
    if not allow_empty and len(val) == 0:
        return [f"field_empty:{key}"]
    for item in val:
        if not _is_nonempty_str(item):
            return [f"field_item_invalid:{key}"]
    return []


def _load_schema_allowed_keys(schema_path: pathlib.Path) -> frozenset[str]:
    raw = strict_json_loads(schema_path.read_text(encoding="utf-8"))
    props = raw.get("properties") if isinstance(raw, Mapping) else None
    if not isinstance(props, Mapping):
        raise ValueError(f"invalid schema properties in {schema_path}")
    return frozenset(str(k) for k in props.keys())


def load_pack_manifest(
    pack_dir: pathlib.Path | str,
    *,
    manifest_filename: str = "pack.json",
    schema_path: Optional[pathlib.Path | str] = None,
) -> LoadedPack:
    """Load and strictly validate a knowledge pack directory and its ``pack.json``."""
    base = pathlib.Path(pack_dir)
    mpath = base / manifest_filename
    errors: list[str] = []

    if not mpath.exists():
        return LoadedPack(
            pack_dir=base, manifest={}, manifest_bytes_digest="",
            computed_content_digest=None, content_digest_matches=False,
            signature_present=False, errors=("manifest_missing",),
        )
    st = os.lstat(mpath)
    if stat.S_ISLNK(st.st_mode) or not stat.S_ISREG(st.st_mode):
        return LoadedPack(
            pack_dir=base, manifest={}, manifest_bytes_digest="",
            computed_content_digest=None, content_digest_matches=False,
            signature_present=False, errors=("manifest_not_regular_file",),
        )
    if st.st_size > MAX_ARTIFACT_BYTES:
        return LoadedPack(
            pack_dir=base, manifest={}, manifest_bytes_digest="",
            computed_content_digest=None, content_digest_matches=False,
            signature_present=False, errors=("manifest_size_exceeded",),
        )

    raw_bytes = mpath.read_bytes()
    m_digest = sha256_prefixed(raw_bytes)
    try:
        parsed = strict_json_loads(raw_bytes)
    except Exception as exc:
        return LoadedPack(
            pack_dir=base, manifest={}, manifest_bytes_digest=m_digest,
            computed_content_digest=None, content_digest_matches=False,
            signature_present=False, errors=(f"manifest_json_invalid:{type(exc).__name__}",),
        )
    if not isinstance(parsed, dict):
        return LoadedPack(
            pack_dir=base, manifest={}, manifest_bytes_digest=m_digest,
            computed_content_digest=None, content_digest_matches=False,
            signature_present=False, errors=("manifest_not_object",),
        )

    eff_schema = pathlib.Path(schema_path) if schema_path is not None else DEFAULT_EXT_SCHEMA_PATH
    if eff_schema.is_file():
        schema_doc = strict_json_loads(eff_schema.read_text(encoding="utf-8"))
        for err in sorted(Draft202012Validator(schema_doc).iter_errors(parsed), key=lambda e: list(e.path)):
            errors.append(f"schema_invalid:{'.'.join(str(x) for x in err.path) or '<root>'}:{err.validator}")
        allowed = _load_schema_allowed_keys(eff_schema)
    else:
        allowed = _ALLOWED_KEYS
    extra_keys = sorted(set(parsed.keys()) - allowed)
    if extra_keys:
        errors.append(f"unexpected_keys:{','.join(extra_keys)}")
    missing_keys = sorted(_REQUIRED_KEYS - set(parsed.keys()))
    if missing_keys:
        errors.append(f"missing_required_keys:{','.join(missing_keys)}")

    for sk in ("pack_id", "version", "publisher_key_ref", "minimum_kernel_version", "license_id"):
        if sk in parsed and not _is_nonempty_str(parsed[sk]):
            errors.append(f"field_type_invalid:{sk}:expected_nonempty_str")
    if "maximum_kernel_version" in parsed and not _is_nonempty_str(parsed["maximum_kernel_version"]):
        errors.append("field_type_invalid:maximum_kernel_version:expected_nonempty_str")
    if "revocation_ref" in parsed and parsed["revocation_ref"] is not None and not _is_nonempty_str(parsed["revocation_ref"]):
        errors.append("field_type_invalid:revocation_ref")
    if "created_at" in parsed and not _is_nonempty_str(parsed["created_at"]):
        errors.append("field_type_invalid:created_at")

    cd = parsed.get("content_digest")
    if type(cd) is not str or not is_nonzero_sha256_digest_any(cd, lowercase_only=True) or not cd.startswith("sha256:"):
        errors.append("invalid_content_digest_format")

    ed = parsed.get("evidence_digest")
    if type(ed) is not str or not is_nonzero_sha256_digest_any(ed, lowercase_only=True) or not ed.startswith("sha256:"):
        errors.append("invalid_evidence_digest_format")

    sig_present = "signature" in parsed
    if sig_present and not _is_nonempty_str(parsed["signature"]):
        errors.append("field_type_invalid:signature")

    tt = parsed.get("trust_tier")
    if type(tt) is not str or tt not in TRUST_TIERS:
        errors.append("invalid_trust_tier")

    wt_raw = parsed.get("supported_work_types")
    if not isinstance(wt_raw, list) or not wt_raw:
        errors.append("invalid_supported_work_types")
    else:
        if len(wt_raw) > MAX_REFERENCE_COUNT:
            errors.append(f"reference_bound_exceeded:supported_work_types:{len(wt_raw)}")
        for item in wt_raw:
            try:
                normalize_work_type(item)
            except ValueError:
                errors.append(f"invalid_work_type:{item!r}")

    for lk in ("adapter_refs", "check_refs", "provenance_refs", "capabilities"):
        if lk in parsed:
            errors.extend(_validate_str_list(parsed, lk, allow_empty=(lk == "adapter_refs")))
    if "supported_stack_ids" in parsed:
        errors.extend(_validate_str_list(parsed, "supported_stack_ids", allow_empty=True))

    total_refs = sum(
        len(parsed[k]) for k in ("adapter_refs", "check_refs", "provenance_refs", "capabilities", "supported_work_types")
        if isinstance(parsed.get(k), list)
    )
    if total_refs > MAX_REFERENCE_COUNT:
        errors.append(f"total_reference_bound_exceeded:{total_refs}")

    if "declared_floors" in parsed:
        df = parsed["declared_floors"]
        if not isinstance(df, dict):
            errors.append("field_type_invalid:declared_floors")
        else:
            for fk, fv in df.items():
                if type(fk) is not str or type(fv) is not int or fv < 0:
                    errors.append(f"invalid_declared_floor:{fk}")

    computed_cd: Optional[str] = None
    digest_matches = False
    try:
        computed_cd = compute_pack_content_digest(base)
        digest_matches = (type(cd) is str and cd == computed_cd)
        if not digest_matches:
            errors.append("content_digest_mismatch")
    except ValueError as exc:
        errors.append(f"content_digest_error:{exc}")

    computed_ed: Optional[str] = None
    ev_digest_matches = False
    try:
        computed_ed = compute_pack_evidence_digest(base)
        ev_digest_matches = (type(ed) is str and ed == computed_ed)
        if not ev_digest_matches:
            errors.append("evidence_digest_mismatch")
    except ValueError as exc:
        errors.append(f"evidence_digest_error:{exc}")

    return LoadedPack(
        pack_dir=base,
        manifest=parsed,
        manifest_bytes_digest=m_digest,
        computed_content_digest=computed_cd,
        content_digest_matches=digest_matches,
        signature_present=sig_present,
        errors=tuple(errors),
        computed_evidence_digest=computed_ed,
        evidence_digest_matches=ev_digest_matches,
    )
