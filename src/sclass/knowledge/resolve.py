"""Deterministic knowledge precedence and conflict resolution (Master 6.2, PD-CH6-008, A3).

Precedence order: Policy -> selected qualified pack -> org overlay -> project overlay -> defaults.
Lower tiers can NEVER remove a mandatory check (from Policy OR selected pack) or weaken a floor.
When ``known_check_ids`` is supplied, overlay ``add_checks`` entries not in that set are rejected
as conflicts and excluded from ``effective_checks``.
"""
from __future__ import annotations

from dataclasses import dataclass
import pathlib
from typing import AbstractSet, Any, Mapping, Optional, Sequence

from sclass.config.canonical import canonical_json_bytes, sha256_prefixed, strict_json_loads

PRECEDENCE_ORDER: tuple[str, ...] = (
    "policy",
    "selected_pack",
    "org_overlay",
    "project_overlay",
    "defaults",
)


@dataclass(frozen=True)
class ResolutionOutcome:
    """Resolved effective check set plus derived PD-CH6-008 determinism and floor facts."""

    effective_checks: tuple[str, ...]
    mandatory_checks: tuple[str, ...]
    effective_floors: dict[str, int]
    resolution_digest: str
    precedence_deterministic: bool
    lower_tier_removes_mandatory: bool
    rejected_conflicts: tuple[str, ...]


def _resolve_once(
    *,
    policy_checks: Sequence[str],
    policy_floors: Mapping[str, int],
    selected_pack_checks: Sequence[str],
    selected_pack_floors: Mapping[str, int],
    org_overlay: Optional[Mapping[str, Any]],
    project_overlay: Optional[Mapping[str, Any]],
    defaults_checks: Sequence[str],
    known_check_ids: Optional[AbstractSet[str]] = None,
) -> tuple[tuple[str, ...], tuple[str, ...], dict[str, int], bool, tuple[str, ...], str]:
    # Master §6.2: both policy and explicitly selected qualified pack sit above overlays.
    mandatory = set(policy_checks) | set(selected_pack_checks)
    effective = set(policy_checks) | set(selected_pack_checks) | set(defaults_checks)
    floors = dict(policy_floors)
    mandatory_floors = dict(policy_floors)
    for k, v in sorted(selected_pack_floors.items()):
        if type(v) is int:
            floors[k] = max(floors.get(k, v), v)
            mandatory_floors[k] = max(mandatory_floors.get(k, v), v)

    removed_mandatory = False
    conflicts: list[str] = []
    for tier_name, overlay in (("org_overlay", org_overlay), ("project_overlay", project_overlay)):
        if overlay is None:
            continue
        rem = overlay.get("remove_checks")
        if isinstance(rem, list):
            for cid in sorted(str(x) for x in rem):
                if cid in mandatory:
                    removed_mandatory = True
                    conflicts.append(f"{tier_name}:attempted_remove_mandatory:{cid}")
                else:
                    effective.discard(cid)
        add = overlay.get("add_checks")
        if isinstance(add, list):
            for cid in add:
                if type(cid) is not str or not cid.strip():
                    conflicts.append(f"{tier_name}:invalid_check_id:{cid!r}")
                    continue
                c_clean = cid.strip()
                if known_check_ids is not None and c_clean not in known_check_ids:
                    conflicts.append(f"{tier_name}:unknown_check:{c_clean}")
                    continue
                effective.add(c_clean)
        ov_floors = overlay.get("floors")
        if isinstance(ov_floors, Mapping):
            for fk, fv in sorted(ov_floors.items()):
                if fk in mandatory_floors and (type(fv) is not int or fv < mandatory_floors[fk]):
                    removed_mandatory = True
                    conflicts.append(f"{tier_name}:attempted_weaken_floor:{fk}:{fv}<{mandatory_floors[fk]}")
                elif type(fv) is int:
                    floors[fk] = max(floors.get(fk, fv), fv)

    eff_sorted = tuple(sorted(effective))
    mand_sorted = tuple(sorted(mandatory))
    dig = sha256_prefixed(canonical_json_bytes({
        "effective_checks": list(eff_sorted),
        "mandatory_checks": list(mand_sorted),
        "effective_floors": floors,
        "rejected_conflicts": conflicts,
    }))
    return eff_sorted, mand_sorted, floors, removed_mandatory, tuple(conflicts), dig


def load_overlay_file(path: pathlib.Path | str) -> Optional[dict[str, Any]]:
    """Strictly load an overlay JSON file under ``.sclass/overlays/``."""
    p = pathlib.Path(path)
    if not p.is_file():
        return None
    data = strict_json_loads(p.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"overlay must be a JSON object: {p}")
    allowed = {"add_checks", "remove_checks", "floors"}
    extra = sorted(set(data.keys()) - allowed)
    if extra:
        raise ValueError(f"overlay has unexpected keys {extra}: {p}")
    return data


def _resolve_independent_priority_map(
    *,
    policy_checks: Sequence[str],
    policy_floors: Mapping[str, int],
    selected_pack_checks: Sequence[str],
    selected_pack_floors: Mapping[str, int],
    org_overlay: Optional[Mapping[str, Any]],
    project_overlay: Optional[Mapping[str, Any]],
    defaults_checks: Sequence[str],
    known_check_ids: Optional[AbstractSet[str]] = None,
) -> str:
    """Independent bottom-up tier-rank resolver used to cross-check ``_resolve_once`` (FO5 G8)."""
    # Rank 4 (highest) = policy, 3 = selected_pack, 2 = org_overlay, 1 = project_overlay, 0 = defaults
    check_state: dict[str, int] = {}
    for cid in defaults_checks:
        check_state[cid] = max(check_state.get(cid, -1), 0)
    mandatory_set = frozenset(policy_checks) | frozenset(selected_pack_checks)
    for cid in selected_pack_checks:
        check_state[cid] = max(check_state.get(cid, -1), 3)
    for cid in policy_checks:
        check_state[cid] = 4

    floor_caps: dict[str, int] = {}
    for fk, fv in list(policy_floors.items()) + list(selected_pack_floors.items()):
        if type(fv) is int:
            floor_caps[fk] = max(floor_caps.get(fk, fv), fv)
    eff_floors = dict(floor_caps)
    alt_conflicts: list[str] = []

    for rank, tier_name, overlay in ((2, "org_overlay", org_overlay), (1, "project_overlay", project_overlay)):
        if overlay is None:
            continue
        rem = overlay.get("remove_checks")
        if isinstance(rem, list):
            for cid in sorted(str(x) for x in rem):
                if cid in mandatory_set:
                    alt_conflicts.append(f"{tier_name}:attempted_remove_mandatory:{cid}")
                elif check_state.get(cid, -1) <= rank:
                    check_state.pop(cid, None)
        add = overlay.get("add_checks")
        if isinstance(add, list):
            for cid in add:
                if type(cid) is not str or not cid.strip():
                    alt_conflicts.append(f"{tier_name}:invalid_check_id:{cid!r}")
                    continue
                c_clean = cid.strip()
                if known_check_ids is not None and c_clean not in known_check_ids:
                    alt_conflicts.append(f"{tier_name}:unknown_check:{c_clean}")
                    continue
                check_state[c_clean] = max(check_state.get(c_clean, -1), rank)
        ov_floors = overlay.get("floors")
        if isinstance(ov_floors, Mapping):
            for fk, fv in sorted(ov_floors.items()):
                if fk in floor_caps and (type(fv) is not int or fv < floor_caps[fk]):
                    alt_conflicts.append(f"{tier_name}:attempted_weaken_floor:{fk}:{fv}<{floor_caps[fk]}")
                elif type(fv) is int:
                    eff_floors[fk] = max(eff_floors.get(fk, fv), fv)

    return sha256_prefixed(canonical_json_bytes({
        "effective_checks": sorted(check_state.keys()),
        "mandatory_checks": sorted(mandatory_set),
        "effective_floors": eff_floors,
        "rejected_conflicts": alt_conflicts,
    }))


def resolve_knowledge_packs(
    *,
    policy_checks: Sequence[str],
    policy_floors: Optional[Mapping[str, int]] = None,
    selected_pack_checks: Sequence[str] = (),
    selected_pack_floors: Optional[Mapping[str, int]] = None,
    org_overlay: Optional[Mapping[str, Any]] = None,
    project_overlay: Optional[Mapping[str, Any]] = None,
    defaults_checks: Sequence[str] = (),
    known_check_ids: Optional[AbstractSet[str]] = None,
    policy_source_missing: bool = False,
) -> ResolutionOutcome:
    """Resolve knowledge precedence using two independent algorithms (FO5 G8)."""
    pf = dict(policy_floors) if policy_floors is not None else {}
    sf = dict(selected_pack_floors) if selected_pack_floors is not None else {}
    r1 = _resolve_once(
        policy_checks=list(policy_checks),
        policy_floors=pf,
        selected_pack_checks=list(selected_pack_checks),
        selected_pack_floors=sf,
        org_overlay=org_overlay,
        project_overlay=project_overlay,
        defaults_checks=list(defaults_checks),
        known_check_ids=known_check_ids,
    )
    alt_dig = _resolve_independent_priority_map(
        policy_checks=list(reversed(list(policy_checks))),
        policy_floors=dict(reversed(list(pf.items()))),
        selected_pack_checks=list(reversed(list(selected_pack_checks))),
        selected_pack_floors=dict(reversed(list(sf.items()))),
        org_overlay=org_overlay,
        project_overlay=project_overlay,
        defaults_checks=list(reversed(list(defaults_checks))),
        known_check_ids=known_check_ids,
    )
    eff, mand, floors, removed, conflicts, dig1 = r1
    all_conflicts = list(conflicts)
    if policy_source_missing:
        all_conflicts.append("policy_file_missing")
    return ResolutionOutcome(
        effective_checks=eff,
        mandatory_checks=mand,
        effective_floors=floors,
        resolution_digest=dig1,
        precedence_deterministic=(dig1 == alt_dig) and (not policy_source_missing),
        lower_tier_removes_mandatory=removed,
        rejected_conflicts=tuple(all_conflicts),
    )
