"""A1 reference fixtures and independent A2 second reference for jsonschema_adapter_v1."""
from __future__ import annotations

from typing import Any, Dict, List, Mapping, Tuple

from sclass.qualification.conformance_runner import ReferenceFixture

INDEPENDENT_SECOND_REFERENCE_ID = "INDEPENDENT_SECOND_REFERENCE_PY"


def _matches_type(val: Any, expected: str) -> bool:
    if expected == "object":
        return isinstance(val, dict)
    if expected == "array":
        return isinstance(val, list)
    if expected == "string":
        return isinstance(val, str)
    if expected == "integer":
        return isinstance(val, int) and not isinstance(val, bool)
    if expected == "number":
        return isinstance(val, (int, float)) and not isinstance(val, bool)
    if expected == "boolean":
        return isinstance(val, bool)
    if expected == "null":
        return val is None
    return False


def _validate_subset(schema: Mapping[str, Any], instance: Any, path: str = "$") -> List[str]:
    """Independent pure-Python Draft 2020-12 subset validator (no `jsonschema` import)."""
    errors: List[str] = []
    if "enum" in schema and instance not in schema["enum"]:
        errors.append(f"{path}: not in enum")
    if "const" in schema and instance != schema["const"]:
        errors.append(f"{path}: != const")
    if "type" in schema:
        expected_types = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
        if not any(_matches_type(instance, t) for t in expected_types):
            errors.append(f"{path}: expected type {expected_types!r}")
            return errors

    if isinstance(instance, dict):
        for req_key in schema.get("required", ()):
            if req_key not in instance:
                errors.append(f"{path}.{req_key}: required property missing")
        props = schema.get("properties") or {}
        for k, v in instance.items():
            if k in props and isinstance(props[k], Mapping):
                errors.extend(_validate_subset(props[k], v, f"{path}.{k}"))
            elif schema.get("additionalProperties") is False and k not in props:
                errors.append(f"{path}.{k}: additional property not allowed")

    if isinstance(instance, list) and isinstance(schema.get("items"), Mapping):
        for idx, item in enumerate(instance):
            errors.extend(_validate_subset(schema["items"], item, f"{path}[{idx}]"))

    if isinstance(instance, (int, float)) and not isinstance(instance, bool):
        if "minimum" in schema and instance < schema["minimum"]:
            errors.append(f"{path}: < minimum")
        if "maximum" in schema and instance > schema["maximum"]:
            errors.append(f"{path}: > maximum")

    if isinstance(instance, str) and "minLength" in schema and len(instance) < int(schema["minLength"]):
        errors.append(f"{path}: < minLength")

    return errors


def evaluate_jsonschema_independent_ref(payload: Mapping[str, Any]) -> Tuple[str, Dict[str, Any]]:
    """Evaluate A1 schema/instance payload with independent pure-Python reference."""
    errs = _validate_subset(payload["schema"], payload["instance"])
    valid = len(errs) == 0
    return ("PASS" if valid else "FAIL"), {"valid": valid, "error_count": len(errs)}


_RECORD_SCHEMA: Dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "type": "object",
    "additionalProperties": False,
    "required": ["adapter_id", "version", "count"],
    "properties": {
        "adapter_id": {"type": "string", "minLength": 1},
        "version": {"type": "string", "minLength": 1},
        "count": {"type": "integer", "minimum": 1},
    },
}

JSONSCHEMA_A1_REFERENCE_FIXTURES: Tuple[ReferenceFixture, ...] = (
    ReferenceFixture(
        fixture_id="JS-A1-VALID-OBJECT",
        payload={
            "schema": _RECORD_SCHEMA,
            "instance": {"adapter_id": "jsonschema", "version": "4.26.0", "count": 3},
        },
        expected_verdict="PASS",
        expected_canonical_output={"valid": True, "error_count": 0},
    ),
    ReferenceFixture(
        fixture_id="JS-A1-INVALID-TYPE",
        payload={
            "schema": _RECORD_SCHEMA,
            "instance": {"adapter_id": "jsonschema", "version": "4.26.0", "count": "bad"},
        },
        expected_verdict="FAIL",
        expected_canonical_output={"valid": False, "error_count": 1},
    ),
    ReferenceFixture(
        fixture_id="JS-A1-MISSING-REQUIRED",
        payload={
            "schema": _RECORD_SCHEMA,
            "instance": {"adapter_id": "jsonschema", "count": 2},
        },
        expected_verdict="FAIL",
        expected_canonical_output={"valid": False, "error_count": 1},
    ),
)
