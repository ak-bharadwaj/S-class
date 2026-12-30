"""Knowledge-pack provenance and licence verification (Master 6.5, PD-CH6-011)."""
from __future__ import annotations

from dataclasses import dataclass
import pathlib
from typing import Any, Mapping, Optional

from sclass.config.canonical import (
    is_nonzero_sha256_digest_any,
    sha256_prefixed,
    strict_json_loads,
)
from sclass.knowledge.manifest import LoadedPack

_REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
DEFAULT_LICENSE_POLICY_PATH = _REPO_ROOT / "product" / "knowledge" / "LICENSE-POLICY.json"


@dataclass(frozen=True)
class ProvenanceLicenseOutcome:
    """Derived facts for PD-CH6-011."""

    license_verified: bool
    provenance_verified: bool
    public_url_only: bool
    reasons: tuple[str, ...]


def _load_allowed_spdx(path: pathlib.Path) -> frozenset[str]:
    if not path.is_file():
        return frozenset()
    try:
        data = strict_json_loads(path.read_text(encoding="utf-8"))
    except Exception:
        return frozenset()
    if not isinstance(data, Mapping) or data.get("schema_version") != "1.0":
        return frozenset()
    allowed = data.get("allowed_spdx")
    if not isinstance(allowed, list):
        return frozenset()
    return frozenset(x for x in allowed if type(x) is str and x.strip())


def _safe_pack_file(pack_dir: pathlib.Path, rel: str) -> Optional[pathlib.Path]:
    if type(rel) is not str or not rel.strip() or rel.startswith("/") or ".." in pathlib.PurePosixPath(rel).parts:
        return None
    target = (pack_dir / rel).resolve()
    try:
        target.relative_to(pack_dir.resolve())
    except ValueError:
        return None
    return target if target.is_file() else None


def verify_pack_provenance_and_license(
    pack: LoadedPack,
    *,
    license_policy_path: Optional[pathlib.Path | str] = None,
) -> ProvenanceLicenseOutcome:
    """Derive ``license_verified``, ``provenance_verified``, and ``public_url_only`` from pack files."""
    reasons: list[str] = []
    pol_path = pathlib.Path(license_policy_path) if license_policy_path is not None else DEFAULT_LICENSE_POLICY_PATH
    allowed_spdx = _load_allowed_spdx(pol_path)

    lic_id = pack.manifest.get("license_id")
    lic_ok = False
    if type(lic_id) is not str or not lic_id.strip():
        reasons.append("license_id_missing")
    elif lic_id not in allowed_spdx:
        reasons.append(f"license_not_allowed:{lic_id}")
    else:
        lic_file = _safe_pack_file(pack.pack_dir, "LICENSE")
        lic_rec_file = _safe_pack_file(pack.pack_dir, "provenance/license.json")
        if lic_file is None or lic_rec_file is None:
            reasons.append("license_evidence_file_missing")
        else:
            try:
                lic_rec = strict_json_loads(lic_rec_file.read_text(encoding="utf-8"))
                actual_dig = sha256_prefixed(lic_file.read_bytes())
                if (
                    isinstance(lic_rec, Mapping)
                    and lic_rec.get("license_id") == lic_id
                    and lic_rec.get("license_sha256") == actual_dig
                ):
                    lic_ok = True
                else:
                    reasons.append("license_digest_mismatch")
            except Exception:
                reasons.append("license_record_invalid")

    prov_refs = pack.manifest.get("provenance_refs")
    prov_ok = False
    url_only = False
    if not isinstance(prov_refs, list) or not prov_refs:
        reasons.append("provenance_refs_missing")
    else:
        all_ok = True
        for ref in prov_refs:
            pfile = _safe_pack_file(pack.pack_dir, ref) if type(ref) is str else None
            if pfile is None:
                reasons.append(f"provenance_file_missing:{ref}")
                all_ok = False
                continue
            try:
                rec = strict_json_loads(pfile.read_text(encoding="utf-8"))
            except Exception:
                reasons.append(f"provenance_record_invalid:{ref}")
                all_ok = False
                continue
            if not isinstance(rec, Mapping):
                reasons.append(f"provenance_record_not_object:{ref}")
                all_ok = False
                continue
            has_url = type(rec.get("source_url")) is str and bool(rec["source_url"].strip())
            has_rev = type(rec.get("revision")) is str and bool(rec["revision"].strip())
            has_review = type(rec.get("author_review_ref")) is str and bool(rec["author_review_ref"].strip())
            file_hashes = rec.get("file_sha256")
            has_hashes = isinstance(file_hashes, Mapping) and bool(file_hashes) and all(
                type(k) is str and is_nonzero_sha256_digest_any(v, lowercase_only=True)
                for k, v in file_hashes.items()
            )
            if has_url and not (has_rev and has_review and has_hashes):
                url_only = True
                reasons.append(f"provenance_public_url_only:{ref}")
                all_ok = False
            elif not (has_url and has_rev and has_review and has_hashes):
                reasons.append(f"provenance_incomplete:{ref}")
                all_ok = False
        prov_ok = all_ok

    return ProvenanceLicenseOutcome(
        license_verified=lic_ok,
        provenance_verified=prov_ok,
        public_url_only=url_only,
        reasons=tuple(reasons),
    )
