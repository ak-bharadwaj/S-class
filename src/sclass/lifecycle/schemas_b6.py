"""Strict schema validators for Block 6 lifecycle artifacts (Appendix A subset)."""
from __future__ import annotations

from typing import Any, Mapping

import jsonschema

from sclass.lifecycle.collectors.digests import is_canonical_digest

WORK_TYPES = frozenset({"BUGFIX", "FEATURE", "REFACTOR", "MAINTENANCE", "SECURITY"})
LANES = frozenset({"MICRO", "STANDARD", "EXPANDED"})
RISK_TIERS = frozenset({"LOW", "MEDIUM", "HIGH", "CRITICAL"})


class SchemaValidationError(ValueError):
    """Raised when a Block 6 artifact fails strict type, enum, or digest validation."""


def _req_str(obj: Mapping[str, Any], key: str) -> str:
    val = obj.get(key)
    if type(val) is not str or not val.strip():
        raise SchemaValidationError(f"{key} must be a non-empty exact str")
    return val


def _req_enum(obj: Mapping[str, Any], key: str, allowed: frozenset[str]) -> str:
    val = _req_str(obj, key)
    if val not in allowed:
        raise SchemaValidationError(f"{key} invalid enum {val!r}")
    return val


def _req_bool(obj: Mapping[str, Any], key: str) -> bool:
    val = obj.get(key)
    if type(val) is not bool:
        raise SchemaValidationError(f"{key} must be an exact bool")
    return val


def _req_digest(obj: Mapping[str, Any], key: str) -> str:
    val = _req_str(obj, key)
    if not is_canonical_digest(val):
        raise SchemaValidationError(f"{key} must be a canonical non-zero sha256 digest")
    return val


def validate_intake_profile(profile: object) -> dict[str, Any]:
    """Validate a P0 EngineeringProfile / IntakeRecord payload."""
    if not isinstance(profile, Mapping):
        raise SchemaValidationError("profile must be a mapping")
    return {
        "workspace_id": _req_str(profile, "workspace_id"),
        "work_type": _req_enum(profile, "work_type", WORK_TYPES),
        "lane": _req_enum(profile, "lane", LANES),
        "risk_tier": _req_enum(profile, "risk_tier", RISK_TIERS),
        "target_snapshot_digest": _req_digest(profile, "target_snapshot_digest"),
        "human_gate_required": _req_bool(profile, "human_gate_required"),
    }


def validate_discovery_bundle(bundle: object) -> dict[str, Any]:
    """Validate a P1 DiscoveryRecord summary payload."""
    if not isinstance(bundle, Mapping):
        raise SchemaValidationError("discovery bundle must be a mapping")
    ratio = bundle.get("index_coverage_ratio")
    if type(ratio) is bool or not isinstance(ratio, (int, float)) or ratio < 0.0 or ratio > 1.0:
        raise SchemaValidationError("index_coverage_ratio must be a number in [0, 1]")
    return {
        "target_snapshot_digest": _req_digest(bundle, "target_snapshot_digest"),
        "index_coverage_ratio": float(ratio),
        "high_impact_unknowns_resolved": _req_bool(bundle, "high_impact_unknowns_resolved"),
        "policy_floor_respected": _req_bool(bundle, "policy_floor_respected"),
    }


F6_MODE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "required": ["mode"],
    "properties": {
        "mode": {"type": "string", "enum": ["planned", "realized"]},
    },
    "additionalProperties": True,
}
_F6_MODE_VALIDATOR = jsonschema.Draft202012Validator(F6_MODE_SCHEMA)


def validate_f6_mode(record: object) -> str:
    """Validate F6 traceability ``mode`` strictly against JSON Schema (planned|realized)."""
    if not isinstance(record, Mapping):
        raise SchemaValidationError("F6 record must be a mapping")
    plain = dict(record)
    raw_mode = plain.get("mode")
    if raw_mode is not None and type(raw_mode) is not str:
        raise SchemaValidationError("mode must be an exact str")
    errors = sorted(_F6_MODE_VALIDATOR.iter_errors(plain), key=lambda e: list(e.path))
    if errors:
        raise SchemaValidationError(f"invalid F6 mode schema: {errors[0].message}")
    return str(raw_mode)
