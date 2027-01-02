"""Explicit pack migration and revocation-invalidation projection (SD-12, Master §6.6).

Rank 7 — zero imports from ``sclass.product``, ``sclass.lifecycle``, or ``sclass.mcp``.

Migration is strictly explicit: this module never re-pins StepPacks or mutates state.
"""
from __future__ import annotations

from typing import Any, Mapping, Sequence

from sclass.config.canonical import canonical_json_bytes, is_nonzero_sha256_digest_any, sha256_prefixed

PHASE_ORDER: tuple[str, ...] = tuple(f"P{i}" for i in range(12))
_PHASE_RANK: dict[str, int] = {phase: idx for idx, phase in enumerate(PHASE_ORDER)}


class PackMigrationError(ValueError):
    """Raised when migration projection inputs are malformed or equal."""


def _require_digest(value: object, name: str) -> str:
    if type(value) is not str or not is_nonzero_sha256_digest_any(value, lowercase_only=True):
        raise PackMigrationError(f"{name} must be a non-zero lowercase sha256 digest: {value!r}")
    return value


def _extract_step_pack_fields(entry: Any) -> tuple[str, str, tuple[str, ...]]:
    """Extract ``(task_ref, phase, pinned_skill_digests)`` from a Mapping or StepPack result."""
    if isinstance(entry, Mapping):
        task_ref = entry.get("task_ref")
        phase = entry.get("phase")
        pinned = entry.get("pinned_skill_digests")
        if pinned is None and isinstance(entry.get("anchors"), Mapping):
            pinned = entry["anchors"].get("selected_skill_pack_digests")
    else:
        task_ref = getattr(entry, "task_ref", None)
        phase = getattr(entry, "phase", None)
        anchors = getattr(entry, "anchors", None)
        pinned = None
        if isinstance(anchors, Mapping):
            pinned = anchors.get("selected_skill_pack_digests")
            if task_ref is None:
                task_ref = anchors.get("task_ref")
            if phase is None:
                phase = anchors.get("phase")
        elif isinstance(anchors, (list, tuple)) or hasattr(anchors, "items"):
            try:
                amap = dict(anchors)
            except (TypeError, ValueError):
                amap = {}
            pinned = amap.get("selected_skill_pack_digests")
            if task_ref is None:
                task_ref = amap.get("task_ref")
            if phase is None:
                phase = amap.get("phase")

    if type(task_ref) is not str or not task_ref.strip():
        raise PackMigrationError(f"step_pack missing valid task_ref: {task_ref!r}")
    if type(phase) is not str or phase not in _PHASE_RANK:
        raise PackMigrationError(f"step_pack has invalid phase: {phase!r}")
    if pinned is None:
        return task_ref, phase, ()
    if not isinstance(pinned, (list, tuple, set, frozenset)):
        raise PackMigrationError(f"step_pack pinned_skill_digests must be a sequence: {type(pinned).__name__}")
    out_digs = tuple(str(d) for d in pinned if type(d) is str)
    return task_ref, phase, out_digs


def _find_affected(target_digest: str, step_packs: Sequence[Any]) -> tuple[list[str], str | None]:
    affected: set[str] = set()
    earliest_rank: int | None = None
    earliest_phase: str | None = None
    for entry in step_packs:
        task_ref, phase, pinned = _extract_step_pack_fields(entry)
        if target_digest in pinned:
            affected.add(task_ref)
            rank = _PHASE_RANK[phase]
            if earliest_rank is None or rank < earliest_rank:
                earliest_rank = rank
                earliest_phase = phase
    return sorted(affected), earliest_phase


def project_pack_migration(
    *,
    old_digest: str,
    new_digest: str,
    step_packs: Sequence[Any],
) -> dict[str, Any]:
    """Compute an explicit migration impact projection without re-pinning anything."""
    old_d = _require_digest(old_digest, "old_digest")
    new_d = _require_digest(new_digest, "new_digest")
    if old_d == new_d:
        raise PackMigrationError("old_digest and new_digest must differ for migration projection")
    affected_tasks, replay_point = _find_affected(old_d, step_packs)
    return {
        "old_digest": old_d,
        "new_digest": new_d,
        "affected_tasks": affected_tasks,
        "replay_point": replay_point,
        "requires_approval": True,
    }


def project_revocation_invalidation(
    *,
    revoked_digest: str,
    step_packs: Sequence[Any],
) -> dict[str, Any]:
    """Compute earliest-phase invalidation for a revoked pinned digest (Master §6.6)."""
    rev_d = _require_digest(revoked_digest, "revoked_digest")
    affected_tasks, replay_point = _find_affected(rev_d, step_packs)
    return {
        "revoked_digest": rev_d,
        "affected_tasks": affected_tasks,
        "replay_point": replay_point,
        "requires_approval": True,
    }


def compute_migration_projection_digest(projection: Mapping[str, Any]) -> str:
    """Canonical SHA-256 digest of a migration projection dict (used in decision log)."""
    return sha256_prefixed(canonical_json_bytes(dict(projection)))
