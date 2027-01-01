"""Playbook and stack-pack strict loaders/verifiers (Master 6.7, App B, PD-CH6-006/013).

Zero imports from ``sclass.product``. Qualification status is injected by caller (derived
from ``adapter_registry.is_adapter_qualified``), never asserted inside this module.
"""
from __future__ import annotations

from dataclasses import dataclass
import pathlib
from typing import AbstractSet, Mapping, Optional, Sequence

import os
import stat
from sclass.config.canonical import strict_json_loads
from sclass.knowledge.digest import MAX_ARTIFACT_BYTES, MAX_REFERENCE_COUNT
from sclass.knowledge.manifest import LoadedPack

ALL_LIFECYCLE_PHASES: tuple[str, ...] = tuple(f"P{i}" for i in range(12))

KNOWN_CAPABILITY_FAMILIES: frozenset[str] = frozenset({
    "schema",
    "type",
    "contract",
    "property",
    "mutation-calibration",
    "repository-intelligence",
    "test-runner",
    "lint",
    "coverage",
    "security",
})

# Brand names forbidden where capability families are required (Master 6.7 / PD-CH6-006)
FORBIDDEN_BRAND_NAMES: frozenset[str] = frozenset({
    "pytest",
    "mypy",
    "ruff",
    "bandit",
    "jsonschema",
    "ripgrep",
    "gitleaks",
    "pip-audit",
    "pip_audit",
    "cyclonedx",
    "coverage.py",
    "hypothesis",
    "mutmut",
    "semgrep",
})

# Authoritative mapping from capability family -> adapter IDs under src/sclass/qualification/adapters/
FAMILY_TO_ADAPTER_IDS: Mapping[str, tuple[str, ...]] = {
    "schema": ("jsonschema",),
    "type": ("mypy",),
    "contract": ("pytest", "coverage.py"),
    "property": (),
    "mutation-calibration": (),
    "repository-intelligence": ("ripgrep",),
    "test-runner": ("pytest",),
    "lint": ("ruff",),
    "coverage": ("coverage.py",),
    "security": ("bandit", "gitleaks", "pip-audit", "cyclonedx-bom"),
}


@dataclass(frozen=True)
class PlaybookCheckResult:
    """Derived PD-CH6-006 facts for ``evaluate_pd_ch6_006_playbook_content``."""

    phases_covered: tuple[str, ...]
    missing_phases: tuple[str, ...]
    brand_violations: tuple[str, ...]
    unknown_check_refs: tuple[str, ...]
    unqualified_claimed_usable: tuple[str, ...]
    playbook_content: dict[str, object]
    valid: bool
    reasons: tuple[str, ...]
    invalid_items: tuple[str, ...] = ()


@dataclass(frozen=True)
class StackPackCheckResult:
    """Derived PD-CH6-013 facts for ``evaluate_pd_ch6_013_stack_pack_adapters``."""

    declared_families: tuple[str, ...]
    qualified_families: tuple[str, ...]
    blocked_families: tuple[str, ...]
    unblocked_unqualified_families: tuple[str, ...]
    explicitly_blocks_applicable_checks: bool
    stack_pack: dict[str, object]
    valid: bool
    reasons: tuple[str, ...]


def _try_load_checks_document(pack_dir: pathlib.Path | str) -> tuple[Optional[dict[str, object]], tuple[str, ...]]:
    """Safely load ``content/checks.json`` enforcing bounds; never raises on pack defects (SD-4)."""
    base = pathlib.Path(pack_dir)
    cpath = base / "content" / "checks.json"
    try:
        st = os.lstat(cpath)
    except OSError:
        return None, ("checks_json_missing",)
    if stat.S_ISLNK(st.st_mode) or not stat.S_ISREG(st.st_mode):
        return None, ("checks_json_not_regular_file",)
    try:
        cpath.resolve(strict=True).relative_to(base.resolve(strict=True))
    except (OSError, ValueError):
        return None, ("checks_json_path_escape",)
    if st.st_size > MAX_ARTIFACT_BYTES:
        return None, (f"checks_json_size_bound_exceeded:{st.st_size}",)
    try:
        data = strict_json_loads(cpath.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError, TypeError) as exc:
        return None, (f"checks_json_invalid:{type(exc).__name__}",)
    if not isinstance(data, dict):
        return None, ("checks_json_not_object",)
    total_refs = sum(
        len(v) for k, v in data.items() if k in ("feature_checks", "bugfix_checks", "blocked_checks") and isinstance(v, list)
    )
    if total_refs > MAX_REFERENCE_COUNT:
        return None, (f"checks_json_reference_bound_exceeded:{total_refs}",)
    return data, ()


def load_checks_document(pack_dir: pathlib.Path | str) -> dict[str, object]:
    """Load and strictly validate ``content/checks.json`` inside a pack directory."""
    doc, errs = _try_load_checks_document(pack_dir)
    if doc is None:
        if errs == ("checks_json_not_object",):
            raise ValueError("checks.json must be a JSON object")
        raise ValueError(f"checks.json invalid: {','.join(errs)}")
    return doc


def verify_playbook_content(
    pack: LoadedPack,
    *,
    known_check_ids: AbstractSet[str],
    qualified_adapter_ids: AbstractSet[str],
    checks_doc: Optional[Mapping[str, object]] = None,
) -> PlaybookCheckResult:
    """Derive PD-CH6-006 verification facts from ``content/checks.json`` (A1 / Master §6.7).

    ``feature_checks`` and ``bugfix_checks`` must EACH cover P0..P11 independently.
    ``blocked_checks`` NEVER count as phase coverage and must declare policy, reason,
    and a valid known capability family.
    """
    if checks_doc is not None:
        doc = dict(checks_doc)
        load_errs: tuple[str, ...] = ()
    else:
        loaded_doc, load_errs = _try_load_checks_document(pack.pack_dir)
        if loaded_doc is None:
            return PlaybookCheckResult(
                phases_covered=(), missing_phases=ALL_LIFECYCLE_PHASES,
                brand_violations=(), unknown_check_refs=(), unqualified_claimed_usable=(),
                playbook_content={}, valid=False, reasons=load_errs,
            )
        doc = loaded_doc
    reasons: list[str] = list(load_errs)
    feature_items = doc.get("feature_checks")
    if not isinstance(feature_items, list):
        reasons.append("feature_checks_missing")
        feature_items = []
    bugfix_items = doc.get("bugfix_checks")
    if not isinstance(bugfix_items, list):
        reasons.append("bugfix_checks_missing")
        bugfix_items = []
    blocked_items = doc.get("blocked_checks")
    if not isinstance(blocked_items, list):
        if blocked_items is not None:
            reasons.append("blocked_checks_invalid_type")
        blocked_items = []

    feature_phases: set[str] = set()
    bugfix_phases: set[str] = set()
    brands: list[str] = []
    unknown_refs: list[str] = []
    unqual_usable: list[str] = []
    invalid_items: list[str] = []
    phase_checklists: dict[str, list[str]] = {}
    referenced_families: set[str] = set()

    blocked_fams: set[str] = set()
    for bitem in blocked_items:
        if not isinstance(bitem, Mapping):
            invalid_items.append("blocked_checks:not_object")
            reasons.append("blocked_item_not_object")
            continue
        bpolicy = bitem.get("policy")
        breason = bitem.get("reason")
        bfam = bitem.get("required_adapter_family")
        b_ok = True
        if bpolicy != "BLOCK_APPLICABLE_CHECKS":
            invalid_items.append(f"blocked_checks:{bitem.get('id')}:missing_policy")
            reasons.append("blocked_item_missing_policy")
            b_ok = False
        if type(breason) is not str or not breason.strip():
            invalid_items.append(f"blocked_checks:{bitem.get('id')}:missing_reason")
            reasons.append("blocked_item_missing_reason")
            b_ok = False
        if type(bfam) is not str or not bfam.strip():
            brands.append(str(bfam) if bfam is not None else "")
            reasons.append("blocked_item_invalid_family")
        elif bfam.lower() in FORBIDDEN_BRAND_NAMES or bfam not in KNOWN_CAPABILITY_FAMILIES:
            brands.append(bfam)
        else:
            referenced_families.add(bfam)
            if b_ok:
                blocked_fams.add(bfam)
        # Note (A1): blocked_checks NEVER add to feature_phases or bugfix_phases.

    for list_name, items, phase_set in (
        ("feature_checks", feature_items, feature_phases),
        ("bugfix_checks", bugfix_items, bugfix_phases),
    ):
        for item in items:
            if not isinstance(item, Mapping):
                invalid_items.append(f"{list_name}:not_object")
                reasons.append("check_item_not_object")
                continue
            item_id = item.get("id")
            phase = item.get("phase")
            check_ref = item.get("check_ref")
            fam = item.get("required_adapter_family")
            if "claimed_usable" in item and type(item["claimed_usable"]) is not bool:
                invalid_items.append(f"{list_name}:{item_id}:claimed_usable_not_bool")
                reasons.append("invalid_claimed_usable_type")
                claimed_usable = False
            else:
                claimed_usable = item.get("claimed_usable", False)
            if type(phase) is str and phase in ALL_LIFECYCLE_PHASES:
                phase_set.add(phase)
                if type(item_id) is str:
                    phase_checklists.setdefault(phase, []).append(item_id)
            if type(check_ref) is not str or not check_ref.strip() or check_ref not in known_check_ids:
                unknown_refs.append(str(check_ref) if check_ref is not None else "")
            if fam is not None:
                if type(fam) is not str or not fam.strip():
                    brands.append(str(fam))
                elif fam.lower() in FORBIDDEN_BRAND_NAMES or fam not in KNOWN_CAPABILITY_FAMILIES:
                    brands.append(fam)
                else:
                    referenced_families.add(fam)
                    mapped = FAMILY_TO_ADAPTER_IDS.get(fam, ())
                    fam_is_qual = any(aid in qualified_adapter_ids for aid in mapped)
                    # FO5 G2: derive usable from non-blocked checks referencing an unqualified family
                    if not fam_is_qual and (claimed_usable is True or fam not in blocked_fams):
                        unqual_usable.append(f"{item_id}:{fam}")

    missing_feature = tuple(p for p in ALL_LIFECYCLE_PHASES if p not in feature_phases)
    missing_bugfix = tuple(p for p in ALL_LIFECYCLE_PHASES if p not in bugfix_phases)
    phases_both = feature_phases & bugfix_phases
    missing_phases = tuple(p for p in ALL_LIFECYCLE_PHASES if p not in phases_both)
    if missing_feature:
        reasons.append(f"missing_feature_phases:{','.join(missing_feature)}")
    if missing_bugfix:
        reasons.append(f"missing_bugfix_phases:{','.join(missing_bugfix)}")
    if missing_phases:
        reasons.append(f"missing_phases:{','.join(missing_phases)}")
    if brands:
        reasons.append(f"brand_names_forbidden:{','.join(sorted(set(brands)))}")
    if unknown_refs:
        reasons.append(f"unknown_check_refs:{','.join(sorted(set(unknown_refs)))}")
    if unqual_usable:
        reasons.append(f"unqualified_claimed_usable:{','.join(sorted(unqual_usable))}")

    qualified_fams = sorted(
        f for f in referenced_families if any(aid in qualified_adapter_ids for aid in FAMILY_TO_ADAPTER_IDS.get(f, ()))
    )
    playbook_payload: dict[str, object] = {
        "phase_checklists": {p: phase_checklists.get(p, []) for p in ALL_LIFECYCLE_PHASES if p in phase_checklists},
        "adapter_families": sorted(referenced_families),
        "qualified_adapter_families": qualified_fams,
        "claims_unqualified_usable": bool(unqual_usable),
    }
    valid = (
        not missing_feature
        and not missing_bugfix
        and not missing_phases
        and not brands
        and not unknown_refs
        and not unqual_usable
        and not invalid_items
        and "feature_checks_missing" not in reasons
        and "bugfix_checks_missing" not in reasons
        and "blocked_checks_invalid_type" not in reasons
    )
    return PlaybookCheckResult(
        phases_covered=tuple(sorted(phases_both, key=lambda p: int(p[1:]))),
        missing_phases=missing_phases,
        brand_violations=tuple(sorted(set(brands))),
        unknown_check_refs=tuple(sorted(set(unknown_refs))),
        unqualified_claimed_usable=tuple(sorted(unqual_usable)),
        playbook_content=playbook_payload,
        valid=valid,
        reasons=tuple(dict.fromkeys(reasons)),
        invalid_items=tuple(invalid_items),
    )


def verify_stack_pack_adapters(
    pack: LoadedPack,
    *,
    qualified_adapter_ids: AbstractSet[str],
    checks_doc: Optional[Mapping[str, object]] = None,
) -> StackPackCheckResult:
    """Derive PD-CH6-013 facts comparing declared families against qualified adapters and blocked_checks."""
    if checks_doc is not None:
        doc = dict(checks_doc)
        sp_load_errs: tuple[str, ...] = ()
    else:
        loaded_doc, sp_load_errs = _try_load_checks_document(pack.pack_dir)
        if loaded_doc is None:
            return StackPackCheckResult(
                declared_families=(), qualified_families=(), blocked_families=(),
                unblocked_unqualified_families=(), explicitly_blocks_applicable_checks=False,
                stack_pack={}, valid=False, reasons=sp_load_errs,
            )
        doc = loaded_doc
    reasons: list[str] = list(sp_load_errs)
    stack_section = doc.get("stack_pack")
    if not isinstance(stack_section, Mapping):
        return StackPackCheckResult(
            declared_families=(),
            qualified_families=(),
            blocked_families=(),
            unblocked_unqualified_families=(),
            explicitly_blocks_applicable_checks=False,
            stack_pack={},
            valid=False,
            reasons=("stack_pack_section_missing",),
        )

    raw_fams = stack_section.get("adapter_capability_families")
    declared = tuple(sorted(set(f for f in raw_fams if type(f) is str and f))) if isinstance(raw_fams, list) else ()
    blocked_items = doc.get("blocked_checks")
    blocked_fams: set[str] = set()
    if isinstance(blocked_items, list):
        for bitem in blocked_items:
            if (
                isinstance(bitem, Mapping)
                and bitem.get("policy") == "BLOCK_APPLICABLE_CHECKS"
                and type(bitem.get("required_adapter_family")) is str
            ):
                blocked_fams.add(bitem["required_adapter_family"])

    qual_fams: list[str] = []
    unblocked_unqual: list[str] = []
    for fam in declared:
        mapped = FAMILY_TO_ADAPTER_IDS.get(fam, ())
        is_q = any(aid in qualified_adapter_ids for aid in mapped)
        if is_q:
            qual_fams.append(fam)
        elif fam not in blocked_fams:
            unblocked_unqual.append(fam)

    explicitly_blocks = (not unblocked_unqual) and bool(declared)
    if unblocked_unqual:
        reasons.append(f"unblocked_unqualified_families:{','.join(sorted(unblocked_unqual))}")
    if not declared:
        reasons.append("declared_capability_families_empty")

    stack_payload: dict[str, object] = {
        "adapter_capability_families": list(declared),
        "qualified_adapter_families": sorted(qual_fams),
        "blocked_adapter_families": sorted(blocked_fams),
        "explicitly_blocks_applicable_checks": explicitly_blocks,
    }
    return StackPackCheckResult(
        declared_families=declared,
        qualified_families=tuple(sorted(qual_fams)),
        blocked_families=tuple(sorted(blocked_fams)),
        unblocked_unqualified_families=tuple(sorted(unblocked_unqual)),
        explicitly_blocks_applicable_checks=explicitly_blocks,
        stack_pack=stack_payload,
        valid=explicitly_blocks,
        reasons=tuple(reasons),
    )
