"""Knowledge-pack lint checks and derived quarantine verdict (Master 6.4, PD-CH6-010)."""
from __future__ import annotations

from dataclasses import dataclass
import re
from typing import AbstractSet, Mapping, Optional

from sclass.config.canonical import strict_json_loads
from sclass.knowledge.manifest import LoadedPack
from sclass.knowledge.trust import SignatureVerificationOutcome
import ast as _ast
import pathlib as _pathlib

_REPO_ROOT = _pathlib.Path(__file__).resolve().parents[3]
DEFAULT_ALLOWED_CAPABILITIES_PATH = _REPO_ROOT / "product" / "knowledge" / "ALLOWED-CAPABILITIES.json"


def load_allowed_capabilities(path: Optional[_pathlib.Path | str] = None) -> frozenset[str]:
    """Load the closed allowed capability vocabulary (FO5 G7)."""
    p = _pathlib.Path(path) if path is not None else DEFAULT_ALLOWED_CAPABILITIES_PATH
    if not p.is_file():
        return frozenset()
    try:
        doc = strict_json_loads(p.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError, TypeError):
        return frozenset()
    if not isinstance(doc, Mapping):
        return frozenset()
    raw = doc.get("allowed_capabilities")
    if not isinstance(raw, list):
        return frozenset()
    return frozenset(x.strip() for x in raw if type(x) is str and x.strip())


def _read_kernel_baseline_version() -> str:
    """Read authoritative KERNEL_BASELINE_VERSION from src/sclass/version.py without <root> import."""
    vp = _pathlib.Path(__file__).resolve().parents[1] / "version.py"
    tree = _ast.parse(vp.read_text(encoding="utf-8"), filename=str(vp))
    for node in tree.body:
        if isinstance(node, _ast.AnnAssign) and isinstance(node.target, _ast.Name) and node.target.id == "KERNEL_BASELINE_VERSION":
            if isinstance(node.value, _ast.Constant) and type(node.value.value) is str:
                return node.value.value
    raise RuntimeError("KERNEL_BASELINE_VERSION not found in src/sclass/version.py")


def get_kernel_baseline_version() -> str:
    """Return authoritative KERNEL_BASELINE_VERSION read from src/sclass/version.py."""
    return _read_kernel_baseline_version()

_VER_EXACT_RE = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")
_VER_PATCH_WILD_RE = re.compile(r"^(\d+)\.(\d+)\.x$")
_VER_MINOR_WILD_RE = re.compile(r"^(\d+)\.x$")


def _parse_exact_version(ver: str) -> Optional[tuple[int, int, int]]:
    if type(ver) is not str:
        return None
    m = _VER_EXACT_RE.match(ver.strip())
    if not m:
        return None
    return (int(m.group(1)), int(m.group(2)), int(m.group(3)))


def parse_kernel_version_range(spec: str) -> Optional[tuple[str, tuple[int, ...]]]:
    """Parse explicit kernel version grammar (``X.Y.Z``, ``X.Y.x``, ``X.x``); None if malformed."""
    if type(spec) is not str or not spec.strip():
        return None
    s = spec.strip()
    m = _VER_EXACT_RE.match(s)
    if m:
        return ("exact", (int(m.group(1)), int(m.group(2)), int(m.group(3))))
    m = _VER_PATCH_WILD_RE.match(s)
    if m:
        return ("patch_wild", (int(m.group(1)), int(m.group(2))))
    m = _VER_MINOR_WILD_RE.match(s)
    if m:
        return ("minor_wild", (int(m.group(1)),))
    return None


def is_kernel_version_compatible(
    minimum_kernel_version: str,
    maximum_kernel_version: Optional[str] = None,
    *,
    current_version: Optional[str] = None,
) -> bool:
    """Return True iff ``current_version`` satisfies ``[minimum, maximum]`` version grammar."""
    eff_cur = get_kernel_baseline_version() if current_version is None else current_version
    cur = _parse_exact_version(eff_cur)
    if cur is None:
        return False
    min_spec = parse_kernel_version_range(minimum_kernel_version)
    if min_spec is None:
        return False
    min_kind, min_nums = min_spec
    if min_kind == "exact":
        if cur < min_nums:
            return False
    elif min_kind == "patch_wild":
        if cur[:2] != min_nums:
            return False
    elif min_kind == "minor_wild":
        if cur[0] != min_nums[0]:
            return False
    if maximum_kernel_version is not None:
        max_spec = parse_kernel_version_range(maximum_kernel_version)
        if max_spec is None:
            return False
        max_kind, max_nums = max_spec
        if max_kind == "exact":
            if cur > max_nums:
                return False
        elif max_kind == "patch_wild":
            if cur[:2] > max_nums:
                return False
        elif max_kind == "minor_wild":
            if cur[0] > max_nums[0]:
                return False
    return True


@dataclass(frozen=True)
class LintOutcome:
    """Derived lint facts for PD-CH6-010 (``quarantined`` is derived from the four predicates)."""

    unknown_checks: tuple[str, ...]
    weakened_floors: tuple[str, ...]
    invalid_signature: bool
    unsupported_compatibility: bool
    quarantined: bool
    reasons: tuple[str, ...]


def lint_knowledge_pack(
    pack: LoadedPack,
    *,
    signature_outcome: SignatureVerificationOutcome,
    known_check_ids: AbstractSet[str],
    active_policy_floors: Optional[Mapping[str, int]] = None,
    kernel_version: Optional[str] = None,
    allowed_capabilities_path: Optional[_pathlib.Path | str] = None,
) -> LintOutcome:
    """Lint pack references, monotonic non-widening floors, signature, and kernel compatibility."""
    reasons: list[str] = []
    refs = pack.manifest.get("check_refs")
    unknown: list[str] = []
    if not isinstance(refs, list):
        unknown.append("<missing_check_refs>")
        reasons.append("check_refs_missing")
    else:
        for ref in sorted(set(str(r) for r in refs)):
            if ref not in known_check_ids:
                unknown.append(ref)
        if unknown:
            reasons.append(f"unknown_checks:{','.join(unknown)}")

    weakened: list[str] = []
    declared_floors = pack.manifest.get("declared_floors")
    if active_policy_floors:
        df_map = declared_floors if isinstance(declared_floors, Mapping) else {}
        for floor_key, policy_min in sorted(active_policy_floors.items()):
            if floor_key not in df_map:
                # FO5 G7: policy floor absent from pack's declared_floors counts as weakened
                weakened.append(f"{floor_key}:absent<{policy_min}")
            else:
                val = df_map[floor_key]
                if type(val) is not int or val < policy_min:
                    weakened.append(f"{floor_key}:{val}<{policy_min}")
        if weakened:
            reasons.append(f"weakened_floors:{','.join(weakened)}")

    # FO5 G7: declared capabilities must sit inside the closed allowed vocabulary file
    bad_caps: list[str] = []
    raw_caps = pack.manifest.get("capabilities")
    allowed_caps = load_allowed_capabilities(allowed_capabilities_path)
    if isinstance(raw_caps, list):
        for cap in sorted(set(str(c) for c in raw_caps)):
            if not allowed_caps or cap not in allowed_caps:
                bad_caps.append(cap)
    elif raw_caps is not None:
        bad_caps.append("<invalid_capabilities_type>")
    if bad_caps:
        reasons.append(f"unknown_capabilities:{','.join(bad_caps)}")

    # FO5 G4: manifest trust_tier in {REVOKED, QUARANTINED} or non-null revocation_ref
    tt_raw = pack.manifest.get("trust_tier")
    manifest_quarantined_or_revoked = False
    if tt_raw in ("REVOKED", "QUARANTINED"):
        reasons.append(f"manifest_trust_tier:{tt_raw}")
        manifest_quarantined_or_revoked = True
    if pack.manifest.get("revocation_ref") is not None:
        reasons.append("manifest_revocation_ref_present")
        manifest_quarantined_or_revoked = True

    bad_sig = not signature_outcome.valid
    if bad_sig:
        reasons.append(signature_outcome.verdict)

    min_kv = pack.manifest.get("minimum_kernel_version")
    max_kv = pack.manifest.get("maximum_kernel_version")
    eff_kv = get_kernel_baseline_version() if kernel_version is None else kernel_version
    compat_ok = (
        type(min_kv) is str
        and (max_kv is None or type(max_kv) is str)
        and is_kernel_version_compatible(min_kv, max_kv, current_version=eff_kv)
    )
    bad_compat = not compat_ok
    if bad_compat:
        reasons.append(f"unsupported_compatibility:{min_kv}..{max_kv}@kernel={eff_kv}")

    bad_integrity = (not pack.content_digest_matches) or (not pack.evidence_digest_matches)
    if not pack.content_digest_matches:
        reasons.append("content_digest_mismatch")
    if not pack.evidence_digest_matches:
        reasons.append("evidence_digest_mismatch")
    is_quarantined = (
        bool(unknown)
        or bool(weakened)
        or bool(bad_caps)
        or manifest_quarantined_or_revoked
        or bad_sig
        or bad_compat
        or bad_integrity
    )
    return LintOutcome(
        unknown_checks=tuple(unknown),
        weakened_floors=tuple(weakened),
        invalid_signature=bad_sig,
        unsupported_compatibility=bad_compat,
        quarantined=is_quarantined,
        reasons=tuple(reasons),
    )
