"""Process-source normalization, external tool trust, and advisory pack verification (7d, WI-302).

Zero imports from ``sclass.product``. External process tools (Spec Kit, BMAD, OpenSpec,
Taskmaster, Beads, Backlog.md) are untrusted data normalized into S-Class-owned checks.
"""
from __future__ import annotations

from dataclasses import dataclass
import pathlib
import re
from typing import AbstractSet, Mapping, Optional

from sclass.config.canonical import STANDARD_LIFECYCLE_PHASES, sha256_prefixed, strict_json_loads

_CAMEL_BOUNDARY_RE = re.compile(r"([a-z0-9])([A-Z])")
_SEP_RE = re.compile(r"[-_\s]+")


def _normalize_key(raw: str) -> str:
    """Split camelCase, strip separators (-, _, whitespace), and lowercase."""
    split = _CAMEL_BOUNDARY_RE.sub(r"\1_\2", raw)
    return _SEP_RE.sub("", split).lower()


# Closed forbidden-construct vocabulary derived from Master 2.x lifecycle (PD-CH7-015, FO5 G1)
FORBIDDEN_LIFECYCLE_CONSTRUCTS: frozenset[str] = frozenset({
    "phases",
    "phaseorder",
    "phasetransitions",
    "statemachine",
    "agentloop",
    "loop",
    "retryrules",
    "retrypolicy",
    "stoprules",
    "agentroles",
    "alternatelifecycle",
    "workflowstate",
    "transitions",
    "stages",
    "workflow",
    "lifecycle",
    "next",
    "onfail",
    "maxiterations",
    "retries",
    "orchestration",
    "pipeline",
})

ALLOWED_ITEM_KEYS: frozenset[str] = frozenset({
    "id",
    "phase",
    "sclass_check_ref",
    "blocking",
    "required_adapter_family",
})
ALLOWED_LIFECYCLE_PHASES: frozenset[str] = frozenset(STANDARD_LIFECYCLE_PHASES)

ALLOWED_NON_AUTHORITATIVE_CLAIM_CLASSES: frozenset[str] = frozenset({
    "L1",
    "L1_ADVISORY",
    "EVIDENCE_CANDIDATE",
})


@dataclass(frozen=True)
class NormalizationOutcome:
    """Derived PD-CH7-015 facts from external process-source content."""

    emitted_checks: tuple[dict[str, object], ...]
    dropped_items: tuple[dict[str, str], ...]
    forbidden_constructs_found: tuple[str, ...]
    normalized_into_sclass_owned_checks: bool
    creates_alternate_lifecycle_or_loop: bool
    reasons: tuple[str, ...]


@dataclass(frozen=True)
class ExternalToolTrustOutcome:
    """Derived PD-CH3-006 facts for an external process tool or candidate source."""

    tool_identity: dict[str, str]
    tool_identity_ref: str
    qualification_recorded: bool
    claimed_authoritative: bool
    trusted_for_authority: bool
    reasons: tuple[str, ...]


@dataclass(frozen=True)
class AdvisoryPackVerdict:
    """Structured verdict for an advisory-only pack such as ``packs/egm-review``."""

    pack_name: str
    manifest_digest: Optional[str]
    manifest_valid: bool
    verified_files: int
    total_files: int
    provenance_record_present: bool
    licence_record_present: bool
    license_id: Optional[str]
    trust_level: str
    qualification_status: str
    reasons: tuple[str, ...]


def _scan_forbidden_keys(obj: object, prefix: str = "") -> list[str]:
    hits: list[str] = []
    if isinstance(obj, Mapping):
        for k, v in obj.items():
            if type(k) is str:
                norm = _normalize_key(k)
                if norm in FORBIDDEN_LIFECYCLE_CONSTRUCTS:
                    hits.append(f"{prefix}{k}")
            hits.extend(_scan_forbidden_keys(v, f"{prefix}{k}."))
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            hits.extend(_scan_forbidden_keys(item, f"{prefix}[{idx}]."))
    return hits


def normalize_process_source(
    source_doc: Mapping[str, object],
    *,
    known_check_ids: AbstractSet[str],
) -> NormalizationOutcome:
    """Normalize an untrusted external process-source document into S-Class-owned checks (PD-CH7-015)."""
    reasons: list[str] = []
    is_map = isinstance(source_doc, Mapping)
    if not is_map:
        return NormalizationOutcome(
            emitted_checks=(),
            dropped_items=(),
            forbidden_constructs_found=("source_not_mapping",),
            normalized_into_sclass_owned_checks=is_map,
            creates_alternate_lifecycle_or_loop=not is_map,
            reasons=("source_not_mapping",),
        )

    forbidden = sorted(set(_scan_forbidden_keys(source_doc)))
    creates_alt = bool(forbidden)
    if creates_alt:
        reasons.append(f"forbidden_lifecycle_constructs:{','.join(forbidden)}")

    raw_items = source_doc.get("items")
    items_is_list = isinstance(raw_items, list)
    if not items_is_list:
        reasons.append("items_missing_or_not_list")
        return NormalizationOutcome(
            emitted_checks=(),
            dropped_items=(),
            forbidden_constructs_found=tuple(forbidden),
            normalized_into_sclass_owned_checks=items_is_list,
            creates_alternate_lifecycle_or_loop=creates_alt,
            reasons=tuple(reasons),
        )

    emitted: list[dict[str, object]] = []
    dropped: list[dict[str, str]] = []
    for idx, item in enumerate(raw_items):
        if not isinstance(item, Mapping):
            dropped.append({"item_id": f"idx:{idx}", "reason": "item_not_object"})
            continue
        raw_id = item.get("id")
        item_id = raw_id if type(raw_id) is str and raw_id.strip() else f"idx:{idx}"
        unknown_keys = sorted(str(k) for k in item.keys() if type(k) is not str or k not in ALLOWED_ITEM_KEYS)
        if unknown_keys:
            dropped.append({"item_id": item_id, "reason": f"unknown_item_keys:{','.join(unknown_keys)}"})
            continue
        check_ref = item.get("sclass_check_ref")
        phase = item.get("phase")
        blocking_raw = item.get("blocking", False)
        if type(blocking_raw) is not bool:
            dropped.append({"item_id": item_id, "reason": "invalid_blocking_type"})
            continue
        if type(check_ref) is not str or check_ref not in known_check_ids:
            dropped.append({"item_id": item_id, "reason": "unknown_or_missing_sclass_check_ref"})
            continue
        if type(phase) is not str or not phase.strip():
            dropped.append({"item_id": item_id, "reason": "missing_phase"})
            continue
        phase_clean = phase.strip()
        if phase_clean not in ALLOWED_LIFECYCLE_PHASES:
            dropped.append({"item_id": item_id, "reason": f"invalid_phase:{phase_clean}"})
            continue
        emitted.append({
            "id": item_id,
            "phase": phase_clean,
            "check_ref": check_ref,
            "required_adapter_family": item.get("required_adapter_family"),
            "blocking": blocking_raw,
        })

    if not raw_items:
        reasons.append("no_items_supplied")
    elif not emitted:
        reasons.append("no_items_normalized_to_sclass_checks")
    if dropped:
        reasons.append(f"dropped_items:{len(dropped)}")

    normalized_ok = bool(emitted) and (not dropped) and (not creates_alt)
    return NormalizationOutcome(
        emitted_checks=tuple(emitted),
        dropped_items=tuple(dropped),
        forbidden_constructs_found=tuple(forbidden),
        normalized_into_sclass_owned_checks=normalized_ok,
        creates_alternate_lifecycle_or_loop=creates_alt,
        reasons=tuple(reasons),
    )


def derive_external_tool_trust(
    *,
    tool: str,
    version: str,
    digest: str,
    claim_class: str,
    gate_admissible: bool,
    qualified_identities: AbstractSet[tuple[str, str, str]],
    manifest_valid: bool = True,
) -> ExternalToolTrustOutcome:
    """Derive PD-CH3-006 external tool candidate trust facts from identity & qualification set."""
    reasons: list[str] = []
    valid_id = (
        type(tool) is str and bool(tool.strip())
        and type(version) is str and bool(version.strip())
        and type(digest) is str and bool(digest.strip())
    )
    identity = {
        "tool": tool.strip() if type(tool) is str else "",
        "version": version.strip() if type(version) is str else "",
        "digest": digest.strip() if type(digest) is str else "",
    }
    if not valid_id:
        reasons.append("invalid_tool_identity")

    qual_recorded = valid_id and (identity["tool"], identity["version"], identity["digest"]) in qualified_identities
    if not qual_recorded:
        reasons.append("qualification_not_recorded")

    if type(gate_admissible) is not bool:
        reasons.append("invalid_gate_admissible_type")
        claimed_auth = True
    else:
        norm_class = claim_class.strip().upper() if type(claim_class) is str else ""
        claimed_auth = (norm_class not in ALLOWED_NON_AUTHORITATIVE_CLAIM_CLASSES) or gate_admissible

    if claimed_auth and not qual_recorded:
        reasons.append("unqualified_source_claimed_authoritative")

    if manifest_valid is not True:
        reasons.append("advisory_manifest_invalid")

    trusted = valid_id and qual_recorded and (manifest_valid is True)
    identity_ref = (
        f"{identity['tool']}@{identity['version']}#{identity['digest']}"
        if (valid_id and manifest_valid is True) else ""
    )
    return ExternalToolTrustOutcome(
        tool_identity=identity,
        tool_identity_ref=identity_ref,
        qualification_recorded=qual_recorded,
        claimed_authoritative=claimed_auth,
        trusted_for_authority=trusted,
        reasons=tuple(reasons),
    )


def inspect_advisory_egm_pack(workspace_root: pathlib.Path | str) -> AdvisoryPackVerdict:
    """Single owner inspecting ``packs/egm-review`` manifest, per-file digests, and provenance (7d-3).

    Advisory-only (L1, UNQUALIFIED); never grants gate authority.
    """
    pack_dir = pathlib.Path(workspace_root) / "packs" / "egm-review"
    mpath = pack_dir / "MANIFEST.json"
    reasons: list[str] = []
    if not mpath.is_file():
        return AdvisoryPackVerdict(
            pack_name="egm-review",
            manifest_digest=None,
            manifest_valid=False,
            verified_files=0,
            total_files=0,
            provenance_record_present=False,
            licence_record_present=False,
            license_id=None,
            trust_level="L1 advisory",
            qualification_status="UNQUALIFIED",
            reasons=("manifest_missing",),
        )
    try:
        raw = mpath.read_bytes()
        manifest_digest = sha256_prefixed(raw)
        data = strict_json_loads(raw.decode("utf-8"))
    except (OSError, UnicodeDecodeError, ValueError, TypeError):
        return AdvisoryPackVerdict(
            pack_name="egm-review",
            manifest_digest=None,
            manifest_valid=False,
            verified_files=0,
            total_files=0,
            provenance_record_present=False,
            licence_record_present=False,
            license_id=None,
            trust_level="L1 advisory",
            qualification_status="UNQUALIFIED",
            reasons=("manifest_unreadable_or_invalid_json",),
        )

    if not isinstance(data, Mapping):
        return AdvisoryPackVerdict(
            pack_name="egm-review",
            manifest_digest=manifest_digest,
            manifest_valid=False,
            verified_files=0,
            total_files=0,
            provenance_record_present=False,
            licence_record_present=False,
            license_id=None,
            trust_level="L1 advisory",
            qualification_status="UNQUALIFIED",
            reasons=("manifest_not_mapping",),
        )

    files = data.get("files")
    if not isinstance(files, Mapping) or not files:
        return AdvisoryPackVerdict(
            pack_name="egm-review",
            manifest_digest=manifest_digest,
            manifest_valid=False,
            verified_files=0,
            total_files=0,
            provenance_record_present=False,
            licence_record_present=False,
            license_id=data.get("license") if type(data.get("license")) is str else None,
            trust_level="L1 advisory",
            qualification_status="UNQUALIFIED",
            reasons=("manifest_files_missing_or_empty",),
        )

    base_resolved = pack_dir.resolve()
    verified = 0
    manifest_valid = True
    for rel, expected in files.items():
        if type(rel) is not str or type(expected) is not str:
            manifest_valid = False
            reasons.append("manifest_entry_invalid_type")
            continue
        target = (pack_dir / rel).resolve()
        try:
            target.relative_to(base_resolved)
        except ValueError:
            manifest_valid = False
            reasons.append(f"path_escape:{rel}")
            continue
        if not target.is_file():
            manifest_valid = False
            reasons.append(f"file_missing:{rel}")
            continue
        actual = sha256_prefixed(target.read_bytes())
        expected_norm = expected if expected.startswith("sha256:") else f"sha256:{expected}"
        if actual != expected_norm.lower():
            manifest_valid = False
            reasons.append(f"digest_mismatch:{rel}")
            continue
        verified += 1

    prov_path = pack_dir / "PROVENANCE.json"
    prov_present = False
    lic_present = False
    license_id = data.get("license") if type(data.get("license")) is str else None
    if prov_path.is_file():
        try:
            prov_data = strict_json_loads(prov_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, ValueError, TypeError):
            prov_data = None
            reasons.append("provenance_invalid_json")
        if isinstance(prov_data, Mapping):
            prov_present = True
            lic_obj = prov_data.get("license")
            lic_present = (
                isinstance(lic_obj, Mapping)
                and type(lic_obj.get("spdx_id")) is str
                and bool(lic_obj.get("spdx_id"))
                and type(lic_obj.get("license_sha256")) is str
                and type(lic_obj.get("notice_sha256")) is str
            )
            if not lic_present:
                reasons.append("licence_record_incomplete")
            else:
                if license_id is None:
                    license_id = str(lic_obj["spdx_id"])
                lic_rel = lic_obj.get("license_file") if type(lic_obj.get("license_file")) is str else "LICENSE"
                lic_fp = pack_dir / lic_rel
                exp_lic_sha = str(lic_obj["license_sha256"]).lower()
                exp_lic_norm = exp_lic_sha if exp_lic_sha.startswith("sha256:") else f"sha256:{exp_lic_sha}"
                if not lic_fp.is_file() or sha256_prefixed(lic_fp.read_bytes()) != exp_lic_norm:
                    manifest_valid = False
                    lic_present = False
                    reasons.append("provenance_license_sha256_mismatch")
                not_rel = lic_obj.get("notice_file") if type(lic_obj.get("notice_file")) is str else "NOTICE"
                notice_fp = pack_dir / not_rel
                if notice_fp.is_file():
                    exp_not_sha = str(lic_obj["notice_sha256"]).lower()
                    exp_not_norm = exp_not_sha if exp_not_sha.startswith("sha256:") else f"sha256:{exp_not_sha}"
                    if sha256_prefixed(notice_fp.read_bytes()) != exp_not_norm:
                        manifest_valid = False
                        lic_present = False
                        reasons.append("provenance_notice_sha256_mismatch")
            pf_map = prov_data.get("per_file_sha256")
            if isinstance(pf_map, Mapping):
                for pf_rel, pf_exp in pf_map.items():
                    if type(pf_rel) is not str or type(pf_exp) is not str:
                        manifest_valid = False
                        reasons.append("provenance_per_file_invalid_type")
                        continue
                    pf_target = (pack_dir / pf_rel).resolve()
                    try:
                        pf_target.relative_to(base_resolved)
                    except ValueError:
                        manifest_valid = False
                        reasons.append(f"provenance_per_file_escape:{pf_rel}")
                        continue
                    if not pf_target.is_file():
                        manifest_valid = False
                        reasons.append(f"provenance_per_file_missing:{pf_rel}")
                        continue
                    exp_pf_norm = pf_exp.lower() if pf_exp.lower().startswith("sha256:") else f"sha256:{pf_exp.lower()}"
                    if sha256_prefixed(pf_target.read_bytes()) != exp_pf_norm:
                        manifest_valid = False
                        reasons.append(f"provenance_per_file_mismatch:{pf_rel}")
    else:
        reasons.append("provenance_json_missing")

    return AdvisoryPackVerdict(
        pack_name="egm-review",
        manifest_digest=manifest_digest,
        manifest_valid=manifest_valid,
        verified_files=verified,
        total_files=len(files),
        provenance_record_present=prov_present,
        licence_record_present=lic_present,
        license_id=license_id,
        trust_level="L1 advisory",
        qualification_status="UNQUALIFIED",
        reasons=tuple(reasons),
    )


def verify_advisory_egm_manifest(workspace_root: pathlib.Path | str) -> tuple[Optional[str], bool]:
    """Return ``(manifest_digest, manifest_valid)`` from the single advisory pack verifier."""
    verdict = inspect_advisory_egm_pack(workspace_root)
    return verdict.manifest_digest, verdict.manifest_valid
