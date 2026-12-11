"""Normative Appendix A/D MCPRequestEnvelope & MCPResponseEnvelope JSON Schemas and Chapter 7 error codes."""
from __future__ import annotations

import hashlib
import json
from enum import Enum
from typing import Any, Dict, Mapping, Optional, Tuple

import jsonschema

from sclass.config.canonical import (
    DEFAULT_PROTOCOL_VERSION,
    SUPPORTED_PROTOCOL_VERSIONS,
    canonical_json_bytes,
    sha256_hex_bytes,
)
from sclass.product.artifacts import get_registry

MAX_REQUEST_BYTES = 1_048_576  # 1 MiB (Master §7.1 / Appendix D)
MAX_RESPONSE_BYTES = 1_048_576  # 1 MiB (Master §7.1 / Appendix D)
MAX_TOP_LEVEL_FIELDS = 128
DEFAULT_PAGE_SIZE = 50
MAX_PAGE_SIZE = 200

WIRE_METHODS: Tuple[str, ...] = (
    "session_open",
    "next_step",
    "artifact_submit",
    "patch_validate",
    "failure_report",
    "developer_question",
    "status",
)

ALLOWED_GATE_OUTPUTS = frozenset({"SATISFIED", "MISSING", "BLOCKED_ON_HUMAN"})


class WireErrorCode(str, Enum):
    """Exact Chapter 7 §7.2 (master L3926) error code vocabulary."""

    INVALID_REQUEST = "INVALID_REQUEST"
    UNSUPPORTED_VERSION = "UNSUPPORTED_VERSION"
    NOT_AUTHORIZED = "NOT_AUTHORIZED"
    STALE_BINDING = "STALE_BINDING"
    DUPLICATE_REQUEST = "DUPLICATE_REQUEST"
    RESOURCE_LIMIT = "RESOURCE_LIMIT"
    NOT_FOUND = "NOT_FOUND"
    ADAPTER_UNAVAILABLE = "ADAPTER_UNAVAILABLE"
    BLOCKED_ON_HUMAN = "BLOCKED_ON_HUMAN"
    INTERNAL_ERROR = "INTERNAL_ERROR"


# Normative Draft 2020-12 schema from docs/design/S-CLASS-v6.0.2-MASTER-PRODUCT-DESIGN.md L6766-L7207
MCP_REQUEST_ENVELOPE_SCHEMA: Dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$id": "urn:sclass:v6.0.2:mcprequestenvelope",
    "title": "MCPRequestEnvelope",
    "description": (
        "Canonical MCP request envelope (Appendix D method table is normative for required "
        "payload fields; this schema is the single envelope definition). Payload is closed and "
        "method-specific; it does not carry authority."
    ),
    "type": "object",
    "additionalProperties": False,
    "required": [
        "protocol_version",
        "method",
        "request_id",
        "principal_ref",
        "task_ref",
        "session_binding_ref",
        "idempotency_key",
        "request_digest",
        "payload",
        "authority_class",
    ],
    "properties": {
        "protocol_version": {"type": "string", "minLength": 1},
        "method": {"enum": list(WIRE_METHODS)},
        "request_id": {"type": "string", "minLength": 1},
        "principal_ref": {"type": "string", "minLength": 1},
        "task_ref": {"type": ["string", "null"]},
        "session_binding_ref": {"type": "string", "minLength": 1},
        "idempotency_key": {"type": ["string", "null"]},
        "request_digest": {"type": "string", "minLength": 1},
        "payload": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "task_ref": {"type": "string", "minLength": 1},
                "principal_ref": {"type": "string", "minLength": 1},
                "target_snapshot_ref": {"type": "string", "minLength": 1},
                "requested_capabilities": {
                    "type": "array",
                    "items": {"type": "string", "minLength": 1},
                },
                "phase": {"enum": ["P0", "P1", "P2", "P3", "P4", "P5", "P6", "P7", "P8", "P9", "P10", "P11"]},
                "last_gate_digest": {"type": "string", "minLength": 1},
                "artifact_type": {
                    "enum": [
                        "IntakeRecord",
                        "EngineeringProfile",
                        "QuestionBatch",
                        "DiscoveryRecord",
                        "AssumptionRecord",
                        "ChangeSurfaceAnalysis",
                        "RequirementSet",
                        "ClarificationRecord",
                        "OutOfScopeRecord",
                        "DomainModel",
                        "ArchitectureRecord",
                        "Plan",
                        "WorkGraphRecord",
                        "TestDesignRecord",
                        "ImplementationRecord",
                        "VerificationEvidenceSet",
                        "RepairRecord",
                        "ReviewRecord",
                        "ReleaseRecord",
                        "ContinuationRecord",
                    ]
                },
                "artifact_digest": {"type": "string", "minLength": 1},
                "artifact_ref": {"type": "string", "minLength": 1},
                "authority_class": {
                    "enum": [
                        "PROCESS_ARTIFACT",
                        "DOCUMENTATION",
                        "PROJECTION",
                        "GUIDANCE",
                        "IMPLEMENTATION_METADATA",
                    ]
                },
                "delta_ref": {"type": "string", "minLength": 1},
                "scope_digest": {"type": "string", "minLength": 1},
                "test_input_set_digest": {"type": "string", "minLength": 1},
                "patch_ref": {"type": "string", "minLength": 1},
                "adapter_result_ref": {"type": "string", "minLength": 1},
                "failure_ref": {"type": "string", "minLength": 1},
                "failure_fingerprint_inputs": {
                    "type": "array",
                    "items": {"type": "string", "minLength": 1},
                },
                "question_batch_digest": {"type": "string", "minLength": 1},
                "question_batch_ref": {"type": "string", "minLength": 1},
                "question_refs": {
                    "type": "array",
                    "items": {"type": "string", "minLength": 1},
                },
                "answer_payload": {"type": "object"},
                "cursor": {"type": ["string", "null"]},
                "page_size": {"type": "integer", "minimum": 1, "maximum": 200},
            },
        },
        "authority_class": {
            "enum": [
                "PROCESS_ARTIFACT",
                "DOCUMENTATION",
                "PROJECTION",
                "GUIDANCE",
                "IMPLEMENTATION_METADATA",
            ]
        },
    },
    "allOf": [
        {
            "if": {"properties": {"method": {"const": "session_open"}}, "required": ["method"]},
            "then": {
                "properties": {
                    "payload": {
                        "required": ["task_ref", "principal_ref", "target_snapshot_ref", "requested_capabilities"],
                        "propertyNames": {
                            "enum": ["task_ref", "principal_ref", "target_snapshot_ref", "requested_capabilities"]
                        },
                    }
                }
            },
        },
        {
            "if": {"properties": {"method": {"const": "next_step"}}, "required": ["method"]},
            "then": {
                "properties": {
                    "payload": {
                        "required": ["task_ref", "phase", "last_gate_digest"],
                        "propertyNames": {"enum": ["task_ref", "phase", "last_gate_digest"]},
                    }
                }
            },
        },
        {
            "if": {"properties": {"method": {"const": "artifact_submit"}}, "required": ["method"]},
            "then": {
                "properties": {
                    "payload": {
                        "required": ["artifact_type", "artifact_digest", "task_ref", "authority_class"],
                        "propertyNames": {
                            "enum": ["artifact_type", "artifact_digest", "task_ref", "authority_class", "artifact_ref"]
                        },
                    }
                }
            },
        },
        {
            "if": {"properties": {"method": {"const": "patch_validate"}}, "required": ["method"]},
            "then": {
                "properties": {
                    "payload": {
                        "required": ["delta_ref", "target_snapshot_ref", "scope_digest", "test_input_set_digest"],
                        "propertyNames": {
                            "enum": [
                                "delta_ref",
                                "target_snapshot_ref",
                                "scope_digest",
                                "test_input_set_digest",
                                "patch_ref",
                            ]
                        },
                    }
                }
            },
        },
        {
            "if": {"properties": {"method": {"const": "failure_report"}}, "required": ["method"]},
            "then": {
                "properties": {
                    "payload": {
                        "required": ["task_ref", "adapter_result_ref", "failure_fingerprint_inputs"],
                        "propertyNames": {
                            "enum": ["task_ref", "adapter_result_ref", "failure_fingerprint_inputs", "failure_ref"]
                        },
                    }
                }
            },
        },
        {
            "if": {"properties": {"method": {"const": "developer_question"}}, "required": ["method"]},
            "then": {
                "properties": {
                    "payload": {
                        "required": ["question_batch_digest", "question_refs", "answer_payload"],
                        "propertyNames": {
                            "enum": ["question_batch_digest", "question_refs", "answer_payload", "question_batch_ref"]
                        },
                    }
                }
            },
        },
        {
            "if": {"properties": {"method": {"const": "status"}}, "required": ["method"]},
            "then": {
                "properties": {
                    "payload": {
                        "required": ["task_ref", "cursor", "page_size"],
                        "propertyNames": {"enum": ["task_ref", "cursor", "page_size"]},
                    }
                }
            },
        },
    ],
}

# Normative Draft 2020-12 schema from docs/design/S-CLASS-v6.0.2-MASTER-PRODUCT-DESIGN.md L7211-L7367
MCP_RESPONSE_ENVELOPE_SCHEMA: Dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$id": "urn:sclass:v6.0.2:mcpresponseenvelope",
    "title": "MCPResponseEnvelope",
    "description": "Strict response wrapper; gate output is a product projection and cannot replace kernel authority.",
    "type": "object",
    "additionalProperties": False,
    "required": [
        "protocol_version",
        "request_id",
        "result",
        "next_action",
        "resource_refs",
        "gate_output",
        "error",
        "authority_class",
    ],
    "properties": {
        "protocol_version": {"type": "string", "minLength": 1},
        "request_id": {"type": "string", "minLength": 1},
        "result": {"enum": ["OK", "ACCEPTED", "REJECTED", "PENDING", "BLOCKED", "NOT_FOUND"]},
        "next_action": {"type": ["string", "null"]},
        "resource_refs": {
            "type": "array",
            "items": {"type": "string", "minLength": 1},
        },
        "gate_output": {
            "type": ["object", "null"],
            "additionalProperties": False,
            "required": ["state", "failures", "explain"],
            "properties": {
                "state": {"enum": ["SATISFIED", "MISSING", "BLOCKED_ON_HUMAN"]},
                "failures": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "additionalProperties": False,
                        "required": ["must_id", "check_id", "inputs_digest"],
                        "properties": {
                            "must_id": {"type": "string", "minLength": 1},
                            "check_id": {"type": "string", "minLength": 1},
                            "inputs_digest": {"type": "string", "minLength": 1},
                        },
                    },
                },
                "explain": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["blocked"],
                    "properties": {
                        "blocked": {
                            "type": "array",
                            "items": {"type": "string", "minLength": 1},
                        }
                    },
                },
            },
        },
        "error": {
            "type": ["object", "null"],
            "additionalProperties": False,
            "required": ["code", "message"],
            "properties": {
                "code": {"enum": [e.value for e in WireErrorCode]},
                "message": {"type": "string", "minLength": 1},
                "retryable": {"type": "boolean"},
            },
        },
        "authority_class": {
            "enum": [
                "PROCESS_ARTIFACT",
                "DOCUMENTATION",
                "PROJECTION",
                "GUIDANCE",
                "IMPLEMENTATION_METADATA",
            ]
        },
    },
}

_REQUEST_VALIDATOR = jsonschema.Draft202012Validator(MCP_REQUEST_ENVELOPE_SCHEMA)
_RESPONSE_VALIDATOR = jsonschema.Draft202012Validator(MCP_RESPONSE_ENVELOPE_SCHEMA)


def compute_payload_digest(method: str, payload: Mapping[str, Any]) -> str:
    """Compute canonical SHA-256 request_digest over method and closed payload."""
    raw = canonical_json_bytes({"method": method, "payload": payload})
    return f"sha256:{sha256_hex_bytes(raw)}"


def validate_wire_request(
    raw_request: Any,
    *,
    max_request_bytes: int = MAX_REQUEST_BYTES,
) -> Tuple[bool, Optional[WireErrorCode], str]:
    """Validate raw request against size bounds, supported protocol_version, Appendix A schema, and digest."""
    if not isinstance(raw_request, Mapping):
        return False, WireErrorCode.INVALID_REQUEST, "Wire request envelope must be a JSON object"

    try:
        encoded = canonical_json_bytes(raw_request)
    except (TypeError, ValueError) as exc:
        return False, WireErrorCode.INVALID_REQUEST, f"Non-JSON-serializable request envelope: {exc}"

    if len(encoded) > max_request_bytes:
        return (
            False,
            WireErrorCode.RESOURCE_LIMIT,
            f"Request payload {len(encoded)} bytes exceeds cap of {max_request_bytes} bytes",
        )

    if len(raw_request) > MAX_TOP_LEVEL_FIELDS:
        return (
            False,
            WireErrorCode.INVALID_REQUEST,
            f"Request top-level field count {len(raw_request)} exceeds max {MAX_TOP_LEVEL_FIELDS}",
        )

    proto = raw_request.get("protocol_version")
    if type(proto) is not str or not proto.strip():
        return False, WireErrorCode.INVALID_REQUEST, "Missing or invalid protocol_version"
    if proto not in SUPPORTED_PROTOCOL_VERSIONS:
        return (
            False,
            WireErrorCode.UNSUPPORTED_VERSION,
            f"Unsupported protocol_version {proto!r}; supported={sorted(SUPPORTED_PROTOCOL_VERSIONS)}",
        )

    reg_res = get_registry().validate(dict(raw_request), "urn:sclass:v6.0.2:mcprequestenvelope")
    if not reg_res.is_valid:
        errors = sorted(_REQUEST_VALIDATOR.iter_errors(raw_request), key=lambda e: list(e.path))
        if errors:
            first = errors[0]
            path = ".".join(str(p) for p in first.path) or "<root>"
            return False, WireErrorCode.INVALID_REQUEST, f"MCPRequestEnvelope violation at {path}: {first.message}"
        return False, WireErrorCode.INVALID_REQUEST, f"MCPRequestEnvelope violation: {reg_res.errors[0]}"

    # Verify request_digest matches canonical payload digest when sha256:-prefixed
    req_dig = raw_request["request_digest"]
    expected_dig = compute_payload_digest(str(raw_request["method"]), raw_request["payload"])
    if req_dig != expected_dig:
        return (
            False,
            WireErrorCode.INVALID_REQUEST,
            f"request_digest mismatch: expected {expected_dig}, got {req_dig}",
        )

    return True, None, ""


def validate_wire_response(
    response: Mapping[str, Any],
    *,
    max_response_bytes: int = MAX_RESPONSE_BYTES,
) -> Tuple[bool, str]:
    """Validate response against MCPResponseEnvelope schema and byte cap."""
    try:
        encoded = canonical_json_bytes(response)
    except (TypeError, ValueError) as exc:
        return False, f"Response not serializable: {exc}"
    if len(encoded) > max_response_bytes:
        return False, f"Response {len(encoded)} bytes exceeds cap of {max_response_bytes} bytes"
    reg_res = get_registry().validate(dict(response), "urn:sclass:v6.0.2:mcpresponseenvelope")
    if not reg_res.is_valid:
        errors = sorted(_RESPONSE_VALIDATOR.iter_errors(response), key=lambda e: list(e.path))
        if errors:
            first = errors[0]
            path = ".".join(str(p) for p in first.path) or "<root>"
            return False, f"MCPResponseEnvelope violation at {path}: {first.message}"
        return False, f"MCPResponseEnvelope violation: {reg_res.errors[0]}"
    return True, ""
