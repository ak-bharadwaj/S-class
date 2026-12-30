"""Knowledge-pack lint checks and derived quarantine verdict (Master 6.4, PD-CH6-010)."""
from __future__ import annotations

from dataclasses import dataclass
import re
from typing import AbstractSet, Mapping, Optional

from sclass.knowledge.manifest import LoadedPack
from sclass.knowledge.trust import SignatureVerificationOutcome
import ast as _ast
import pathlib as _pathlib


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
    if active_policy_floors is not None and isinstance(declared_floors, Mapping):
        for floor_key, policy_min in sorted(active_policy_floors.items()):
            if floor_key in declared_floors:
                val = declared_floors[floor_key]
                if type(val) is not int or val < policy_min:
                    weakened.append(f"{floor_key}:{val}<{policy_min}")
        if weakened:
            reasons.append(f"weakened_floors:{','.join(weakened)}")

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
    is_quarantined = bool(unknown) or bool(weakened) or bad_sig or bad_compat or bad_integrity
    return LintOutcome(
        unknown_checks=tuple(unknown),
        weakened_floors=tuple(weakened),
        invalid_signature=bad_sig,
        unsupported_compatibility=bad_compat,
        quarantined=is_quarantined,
        reasons=tuple(reasons),
    )
