"""Single owner for Appendix A knowledge-pack work-type enum and mapping (B7-R2, B7-R10)."""
from __future__ import annotations

MASTER_WORK_TYPES: tuple[str, ...] = (
    "FEATURE",
    "BUG_FIX",
    "REFACTOR",
    "MIGRATION_UPGRADE",
    "SPIKE_RESEARCH",
    "INCIDENT_HOTFIX",
    "MAINTENANCE",
)
_MASTER_WORK_TYPE_SET = frozenset(MASTER_WORK_TYPES)
_ALIASES: dict[str, str] = {
    "BUGFIX": "BUG_FIX",
}


def normalize_work_type(value: object) -> str:
    """Map a work-type token to the authoritative Appendix A enum; reject unknowns (incl. SECURITY)."""
    if type(value) is not str or not value.strip():
        raise ValueError(f"work_type must be a non-empty exact str, got {value!r}")
    token = value.strip()
    mapped = _ALIASES.get(token, token)
    if mapped not in _MASTER_WORK_TYPE_SET:
        raise ValueError(
            f"work_type {value!r} is not a Master Appendix A work type (allowed: {sorted(_MASTER_WORK_TYPE_SET)})"
        )
    return mapped


def is_valid_work_type(value: object) -> bool:
    """Return True iff ``value`` maps cleanly to an Appendix A work type."""
    try:
        normalize_work_type(value)
    except ValueError:
        return False
    return True
