"""Knowledge-pack provenance and licence verification (Master 6.5, PD-CH6-011, SD-1/B7-R15, SD-13)."""
from __future__ import annotations

from dataclasses import dataclass
import os
import pathlib
import stat
from typing import Mapping, Optional

from sclass.config.canonical import (
    is_nonzero_sha256_digest_any,
    sha256_prefixed,
    strict_json_loads,
)
from sclass.knowledge.digest import compute_pack_content_entries, compute_pack_transformation_digest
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


def _load_license_policy(path: pathlib.Path) -> tuple[frozenset[str], dict[str, str]]:
    if not path.is_file():
        return frozenset(), {}
    try:
        data = strict_json_loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError, TypeError):
        return frozenset(), {}
    if not isinstance(data, Mapping) or data.get("schema_version") != "1.0":
        return frozenset(), {}
    allowed = data.get("allowed_spdx")
    if not isinstance(allowed, list):
        return frozenset(), {}
    allowed_set = frozenset(x for x in allowed if type(x) is str and x.strip())
    pinned_raw = data.get("spdx_text_sha256")
    pinned: dict[str, str] = {}
    if isinstance(pinned_raw, Mapping):
        for k, v in pinned_raw.items():
            if type(k) is str and is_nonzero_sha256_digest_any(v, lowercase_only=True):
                pinned[k] = v
    return allowed_set, pinned


def _load_allowed_spdx(path: pathlib.Path) -> frozenset[str]:
    allowed_set, _ = _load_license_policy(path)
    return allowed_set


def _safe_pack_file(pack_dir: pathlib.Path, rel: str) -> Optional[pathlib.Path]:
    if type(rel) is not str or not rel.strip() or rel.startswith("/") or ".." in pathlib.PurePosixPath(rel).parts:
        return None
    target = pack_dir / rel
    try:
        st = os.lstat(target)
    except OSError:
        return None
    if stat.S_ISLNK(st.st_mode) or not stat.S_ISREG(st.st_mode):
        return None
    try:
        resolved = target.resolve(strict=True)
        resolved.relative_to(pack_dir.resolve(strict=True))
    except (OSError, ValueError):
        return None
    return resolved


def _verify_third_party_material(
    raw_tp: object,
    allowed_spdx: frozenset[str],
    ref: str,
    reasons: list[str],
) -> tuple[bool, bool]:
    """Validate ``third_party_material`` list; returns ``(prov_ok, license_ok)``."""
    if not isinstance(raw_tp, list):
        reasons.append(f"provenance_third_party_material_missing:{ref}")
        return False, True
    prov_ok = True
    lic_ok = True
    for idx, entry in enumerate(raw_tp):
        if not isinstance(entry, Mapping):
            reasons.append(f"third_party_material_invalid:{ref}[{idx}]")
            prov_ok = False
            continue
        src_url = entry.get("source_url")
        spdx = entry.get("spdx")
        dig = entry.get("sha256")
        if type(src_url) is not str or not src_url.strip():
            reasons.append(f"third_party_material_invalid:{ref}[{idx}]:source_url")
            prov_ok = False
        if type(spdx) is not str or not spdx.strip():
            reasons.append(f"third_party_license_not_allowed:{ref}[{idx}]:missing")
            prov_ok = False
            lic_ok = False
        elif spdx not in allowed_spdx:
            reasons.append(f"third_party_license_not_allowed:{spdx}")
            prov_ok = False
            lic_ok = False
        if not is_nonzero_sha256_digest_any(dig, lowercase_only=True):
            reasons.append(f"third_party_material_invalid:{ref}[{idx}]:sha256")
            prov_ok = False
    return prov_ok, lic_ok


def verify_pack_provenance_and_license(
    pack: LoadedPack,
    *,
    license_policy_path: Optional[pathlib.Path | str] = None,
) -> ProvenanceLicenseOutcome:
    """Derive ``license_verified``, ``provenance_verified``, and ``public_url_only`` from real pack bytes."""
    reasons: list[str] = []
    pol_path = pathlib.Path(license_policy_path) if license_policy_path is not None else DEFAULT_LICENSE_POLICY_PATH
    allowed_spdx, pinned_spdx_digests = _load_license_policy(pol_path)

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
                pinned_dig = pinned_spdx_digests.get(lic_id)
                if not (
                    isinstance(lic_rec, Mapping)
                    and lic_rec.get("license_id") == lic_id
                    and lic_rec.get("license_sha256") == actual_dig
                ):
                    reasons.append("license_digest_mismatch")
                elif pinned_dig is not None and actual_dig != pinned_dig:
                    reasons.append(f"license_spdx_text_digest_mismatch:{lic_id}")
                else:
                    lic_ok = True
            except (OSError, UnicodeDecodeError, ValueError, TypeError):
                reasons.append("license_record_invalid")

    prov_refs = pack.manifest.get("provenance_refs")
    prov_ok = False
    url_only = False
    covered_content_files: set[str] = set()
    if not isinstance(prov_refs, list) or not prov_refs:
        reasons.append("provenance_refs_missing")
    else:
        expected_transform: Optional[str] = None
        try:
            expected_transform = compute_pack_transformation_digest(pack.pack_dir)
        except ValueError as exc:
            reasons.append(f"provenance_incomplete:{exc}")

        all_ok = expected_transform is not None
        for ref in prov_refs:
            pfile = _safe_pack_file(pack.pack_dir, ref) if type(ref) is str else None
            if pfile is None:
                reasons.append(f"provenance_file_missing:{ref}")
                all_ok = False
                continue
            try:
                rec = strict_json_loads(pfile.read_text(encoding="utf-8"))
            except (OSError, UnicodeDecodeError, ValueError, TypeError):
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
            has_hashes_shape = isinstance(file_hashes, Mapping) and bool(file_hashes) and all(
                type(k) is str and is_nonzero_sha256_digest_any(v, lowercase_only=True)
                for k, v in file_hashes.items()
            )
            if has_url and not (has_rev and has_review and has_hashes_shape):
                url_only = True
                reasons.append(f"provenance_public_url_only:{ref}")
                all_ok = False
                continue
            if not (has_url and has_rev and has_review and has_hashes_shape):
                reasons.append(f"provenance_incomplete:{ref}")
                all_ok = False
                continue

            # SD-13 (Master §6.5): transformation_digest must be valid non-zero lowercase sha256 AND match recomputation
            if "transformation_digest" not in rec:
                reasons.append(f"provenance_transformation_digest_missing:{ref}")
                all_ok = False
            else:
                t_dig = rec.get("transformation_digest")
                if not is_nonzero_sha256_digest_any(t_dig, lowercase_only=True):
                    reasons.append(f"provenance_transformation_digest_invalid:{ref}")
                    all_ok = False
                elif expected_transform is not None and t_dig != expected_transform:
                    reasons.append(f"provenance_transformation_digest_mismatch:{ref}")
                    all_ok = False

            # SD-13 (Master §6.5): third_party_material list required (explicit [] if none declared)
            tp_ok, tp_lic_ok = _verify_third_party_material(
                rec.get("third_party_material"),
                allowed_spdx,
                ref,
                reasons,
            )
            if not tp_ok:
                all_ok = False
            if not tp_lic_ok:
                lic_ok = False

            # SD-1(b): every named file must exist inside the pack and match its real raw SHA-256 bytes
            assert isinstance(file_hashes, Mapping)
            for rel, expected_dig in sorted(file_hashes.items()):
                fp = _safe_pack_file(pack.pack_dir, rel)
                if fp is None:
                    reasons.append(f"provenance_incomplete:{rel}")
                    all_ok = False
                    continue
                actual_file_dig = sha256_prefixed(fp.read_bytes())
                if actual_file_dig != expected_dig:
                    reasons.append(f"provenance_hash_mismatch:{rel}")
                    all_ok = False
                    continue
                covered_content_files.add(pathlib.PurePosixPath(rel).as_posix())

        # SD-1(b): every file under content/ must be named by at least one provenance record
        try:
            content_entries = compute_pack_content_entries(pack.pack_dir)
            for rel_under_content, _ in content_entries:
                full_rel = f"content/{rel_under_content}"
                if full_rel not in covered_content_files:
                    reasons.append(f"provenance_incomplete:{full_rel}")
                    all_ok = False
        except ValueError as exc:
            reasons.append(f"provenance_incomplete:{exc}")
            all_ok = False

        prov_ok = all_ok

    return ProvenanceLicenseOutcome(
        license_verified=lic_ok,
        provenance_verified=prov_ok,
        public_url_only=url_only,
        reasons=tuple(reasons),
    )
