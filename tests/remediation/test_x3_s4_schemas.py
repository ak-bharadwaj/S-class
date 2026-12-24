"""X3 Session S4 kill-tests for src/sclass/mcp/wire/schemas.py."""
from __future__ import annotations

import copy
import hashlib
from typing import Any, Dict

import pytest

from sclass.config.canonical import canonical_json_bytes
from sclass.mcp.wire import schemas
from sclass.mcp.wire.schemas import (
    ALLOWED_GATE_OUTPUTS,
    DEFAULT_PAGE_SIZE,
    MAX_PAGE_SIZE,
    MAX_REQUEST_BYTES,
    MAX_RESPONSE_BYTES,
    MAX_TOP_LEVEL_FIELDS,
    MCP_REQUEST_ENVELOPE_SCHEMA,
    MCP_RESPONSE_ENVELOPE_SCHEMA,
    WIRE_METHODS,
    WireErrorCode,
    compute_payload_digest,
    validate_wire_request,
    validate_wire_response,
)

EXPECTED_AUTHORITY_CLASSES = [
    "PROCESS_ARTIFACT",
    "DOCUMENTATION",
    "PROJECTION",
    "GUIDANCE",
    "IMPLEMENTATION_METADATA",
]

EXPECTED_ARTIFACT_TYPES = [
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

EXPECTED_PHASES = [f"P{i}" for i in range(12)]

EXPECTED_WIRE_METHODS = (
    "session_open",
    "next_step",
    "artifact_submit",
    "patch_validate",
    "failure_report",
    "developer_question",
    "status",
)

EXPECTED_ERROR_CODES = {
    "INVALID_REQUEST": "INVALID_REQUEST",
    "UNSUPPORTED_VERSION": "UNSUPPORTED_VERSION",
    "NOT_AUTHORIZED": "NOT_AUTHORIZED",
    "STALE_BINDING": "STALE_BINDING",
    "DUPLICATE_REQUEST": "DUPLICATE_REQUEST",
    "RESOURCE_LIMIT": "RESOURCE_LIMIT",
    "NOT_FOUND": "NOT_FOUND",
    "ADAPTER_UNAVAILABLE": "ADAPTER_UNAVAILABLE",
    "BLOCKED_ON_HUMAN": "BLOCKED_ON_HUMAN",
    "INTERNAL_ERROR": "INTERNAL_ERROR",
}

EXPECTED_RESULTS = ["OK", "ACCEPTED", "REJECTED", "PENDING", "BLOCKED", "NOT_FOUND"]

EXPECTED_METHOD_RULES: Dict[str, tuple[list[str], list[str]]] = {
    "session_open": (
        ["task_ref", "principal_ref", "target_snapshot_ref", "requested_capabilities"],
        ["task_ref", "principal_ref", "target_snapshot_ref", "requested_capabilities"],
    ),
    "next_step": (
        ["task_ref", "phase", "last_gate_digest"],
        ["task_ref", "phase", "last_gate_digest"],
    ),
    "artifact_submit": (
        ["artifact_type", "artifact_digest", "task_ref", "authority_class"],
        ["artifact_type", "artifact_digest", "task_ref", "authority_class", "artifact_ref"],
    ),
    "patch_validate": (
        ["delta_ref", "target_snapshot_ref", "scope_digest", "test_input_set_digest"],
        ["delta_ref", "target_snapshot_ref", "scope_digest", "test_input_set_digest", "patch_ref"],
    ),
    "failure_report": (
        ["task_ref", "adapter_result_ref", "failure_fingerprint_inputs"],
        ["task_ref", "adapter_result_ref", "failure_fingerprint_inputs", "failure_ref"],
    ),
    "developer_question": (
        ["question_batch_digest", "question_refs", "answer_payload"],
        ["question_batch_digest", "question_refs", "answer_payload", "question_batch_ref"],
    ),
    "status": (
        ["task_ref", "cursor", "page_size"],
        ["task_ref", "cursor", "page_size"],
    ),
}


def _valid_req(method: str = "status", payload: Dict[str, Any] | None = None) -> Dict[str, Any]:
    pl = payload if payload is not None else {"task_ref": "T1", "cursor": None, "page_size": 10}
    return {
        "protocol_version": "1.0",
        "method": method,
        "request_id": "req-1",
        "principal_ref": "human:a",
        "task_ref": "T1",
        "session_binding_ref": "sb-1",
        "idempotency_key": "idem-1",
        "request_digest": compute_payload_digest(method, pl),
        "payload": pl,
        "authority_class": "PROJECTION",
    }


def _valid_resp() -> Dict[str, Any]:
    return {
        "protocol_version": "1.0",
        "request_id": "req-1",
        "result": "OK",
        "next_action": None,
        "resource_refs": [],
        "gate_output": {
            "state": "SATISFIED",
            "failures": [{"must_id": "PD-CH7-016", "check_id": "CHK", "inputs_digest": "sha256:" + "a" * 64}],
            "explain": {"blocked": ["none"]},
        },
        "error": {"code": "INVALID_REQUEST", "message": "msg", "retryable": False},
        "authority_class": "PROJECTION",
    }


def test_schema_module_constants_and_error_enum_exact() -> None:
    assert MAX_REQUEST_BYTES == 1_048_576
    assert MAX_RESPONSE_BYTES == 1_048_576
    assert MAX_TOP_LEVEL_FIELDS == 128
    assert DEFAULT_PAGE_SIZE == 50
    assert MAX_PAGE_SIZE == 200
    assert WIRE_METHODS == EXPECTED_WIRE_METHODS
    assert ALLOWED_GATE_OUTPUTS == frozenset({"SATISFIED", "MISSING", "BLOCKED_ON_HUMAN"})
    assert {e.name: e.value for e in WireErrorCode} == EXPECTED_ERROR_CODES
    assert len(WireErrorCode) == 10


def test_request_envelope_schema_exact_normative_structure() -> None:
    s = MCP_REQUEST_ENVELOPE_SCHEMA
    assert s["$schema"] == "https://json-schema.org/draft/2020-12/schema"
    assert s["$id"] == "urn:sclass:v6.0.2:mcprequestenvelope"
    assert s["title"] == "MCPRequestEnvelope"
    assert s["description"] == (
        "Canonical MCP request envelope (Appendix D method table is normative for required "
        "payload fields; this schema is the single envelope definition). Payload is closed and "
        "method-specific; it does not carry authority."
    )
    assert s["type"] == "object"
    assert s["additionalProperties"] is False
    assert s["required"] == [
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
    ]
    props = s["properties"]
    assert props["protocol_version"] == {"type": "string", "minLength": 1}
    assert props["method"] == {"enum": list(EXPECTED_WIRE_METHODS)}
    assert props["request_id"] == {"type": "string", "minLength": 1}
    assert props["principal_ref"] == {"type": "string", "minLength": 1}
    assert props["task_ref"] == {"type": ["string", "null"]}
    assert props["session_binding_ref"] == {"type": "string", "minLength": 1}
    assert props["idempotency_key"] == {"type": ["string", "null"]}
    assert props["request_digest"] == {"type": "string", "minLength": 1}
    assert props["authority_class"] == {"enum": EXPECTED_AUTHORITY_CLASSES}

    pl = props["payload"]
    assert pl["type"] == "object"
    assert pl["additionalProperties"] is False
    assert pl["properties"] == {
        "task_ref": {"type": "string", "minLength": 1},
        "principal_ref": {"type": "string", "minLength": 1},
        "target_snapshot_ref": {"type": "string", "minLength": 1},
        "requested_capabilities": {"type": "array", "items": {"type": "string", "minLength": 1}},
        "phase": {"enum": EXPECTED_PHASES},
        "last_gate_digest": {"type": "string", "minLength": 1},
        "artifact_type": {"enum": EXPECTED_ARTIFACT_TYPES},
        "artifact_digest": {"type": "string", "minLength": 1},
        "artifact_ref": {"type": "string", "minLength": 1},
        "authority_class": {"enum": EXPECTED_AUTHORITY_CLASSES},
        "delta_ref": {"type": "string", "minLength": 1},
        "scope_digest": {"type": "string", "minLength": 1},
        "test_input_set_digest": {"type": "string", "minLength": 1},
        "patch_ref": {"type": "string", "minLength": 1},
        "adapter_result_ref": {"type": "string", "minLength": 1},
        "failure_ref": {"type": "string", "minLength": 1},
        "failure_fingerprint_inputs": {"type": "array", "items": {"type": "string", "minLength": 1}},
        "question_batch_digest": {"type": "string", "minLength": 1},
        "question_batch_ref": {"type": "string", "minLength": 1},
        "question_refs": {"type": "array", "items": {"type": "string", "minLength": 1}},
        "answer_payload": {"type": "object"},
        "cursor": {"type": ["string", "null"]},
        "page_size": {"type": "integer", "minimum": 1, "maximum": 200},
    }

    expected_all_of = [
        {
            "if": {"properties": {"method": {"const": m}}, "required": ["method"]},
            "then": {
                "properties": {
                    "payload": {
                        "required": req,
                        "propertyNames": {"enum": names},
                    }
                }
            },
        }
        for m, (req, names) in EXPECTED_METHOD_RULES.items()
    ]
    assert s["allOf"] == expected_all_of


def test_response_envelope_schema_exact_normative_structure() -> None:
    s = MCP_RESPONSE_ENVELOPE_SCHEMA
    assert s["$schema"] == "https://json-schema.org/draft/2020-12/schema"
    assert s["$id"] == "urn:sclass:v6.0.2:mcpresponseenvelope"
    assert s["title"] == "MCPResponseEnvelope"
    assert s["description"] == "Strict response wrapper; gate output is a product projection and cannot replace kernel authority."
    assert s["type"] == "object"
    assert s["additionalProperties"] is False
    assert s["required"] == [
        "protocol_version",
        "request_id",
        "result",
        "next_action",
        "resource_refs",
        "gate_output",
        "error",
        "authority_class",
    ]
    assert s["properties"] == {
        "protocol_version": {"type": "string", "minLength": 1},
        "request_id": {"type": "string", "minLength": 1},
        "result": {"enum": EXPECTED_RESULTS},
        "next_action": {"type": ["string", "null"]},
        "resource_refs": {"type": "array", "items": {"type": "string", "minLength": 1}},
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
                        "blocked": {"type": "array", "items": {"type": "string", "minLength": 1}},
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
        "authority_class": {"enum": EXPECTED_AUTHORITY_CLASSES},
    }


def test_compute_payload_digest_exact_format() -> None:
    pl = {"b": 2, "a": 1}
    expected = f"sha256:{hashlib.sha256(canonical_json_bytes({'method': 'status', 'payload': pl})).hexdigest()}"
    assert compute_payload_digest("status", pl) == expected


def test_validate_wire_request_all_branches_and_boundaries(monkeypatch: pytest.MonkeyPatch) -> None:
    # Non-mapping
    assert validate_wire_request(["not-a-dict"]) == (
        False,
        WireErrorCode.INVALID_REQUEST,
        "Wire request envelope must be a JSON object",
    )
    # Non-JSON-serializable
    ok, code, msg = validate_wire_request({"bad": object()})
    assert (ok, code) == (False, WireErrorCode.INVALID_REQUEST)
    assert msg.startswith("Non-JSON-serializable request envelope:")

    # Byte cap exact boundary (== allowed, +1 rejected)
    req = _valid_req()
    encoded_len = len(canonical_json_bytes(req))
    assert validate_wire_request(req, max_request_bytes=encoded_len) == (True, None, "")
    ok_cap, code_cap, msg_cap = validate_wire_request(req, max_request_bytes=encoded_len - 1)
    assert (ok_cap, code_cap) == (False, WireErrorCode.RESOURCE_LIMIT)
    assert f"Request payload {encoded_len} bytes exceeds cap of {encoded_len - 1} bytes" == msg_cap

    # Top-level field count boundary (==128 fails schema not count; 129 hits count check)
    extra_128 = dict(req)
    for i in range(128 - len(req)):
        extra_128[f"k{i}"] = i
    assert len(extra_128) == 128
    ok_128, code_128, msg_128 = validate_wire_request(extra_128)
    assert (ok_128, code_128) == (False, WireErrorCode.INVALID_REQUEST)
    assert "exceeds max 128" not in msg_128
    extra_129 = dict(extra_128, k_overflow=1)
    assert validate_wire_request(extra_129) == (
        False,
        WireErrorCode.INVALID_REQUEST,
        "Request top-level field count 129 exceeds max 128",
    )

    # Missing/non-str/blank protocol_version
    for bad_proto in (None, 1.0, "", "   "):
        r_bp = dict(req, protocol_version=bad_proto)
        assert validate_wire_request(r_bp) == (
            False,
            WireErrorCode.INVALID_REQUEST,
            "Missing or invalid protocol_version",
        )

    # Unsupported protocol_version
    r_uv = dict(req, protocol_version="9.9")
    ok_uv, code_uv, msg_uv = validate_wire_request(r_uv)
    assert (ok_uv, code_uv) == (False, WireErrorCode.UNSUPPORTED_VERSION)
    assert "Unsupported protocol_version '9.9'" in msg_uv

    # Schema violation with nested path vs <root>
    r_bad_path = _valid_req("status", {"task_ref": "T1", "cursor": None, "page_size": 0})
    ok_bp, code_bp, msg_bp = validate_wire_request(r_bad_path)
    assert (ok_bp, code_bp) == (False, WireErrorCode.INVALID_REQUEST)
    assert "MCPRequestEnvelope violation at payload.page_size:" in msg_bp

    r_bad_root = dict(req)
    r_bad_root.pop("request_id")
    ok_br, code_br, msg_br = validate_wire_request(r_bad_root)
    assert (ok_br, code_br) == (False, WireErrorCode.INVALID_REQUEST)
    assert "MCPRequestEnvelope violation at <root>:" in msg_br

    # Fallback branch when registry rejects but local validator accepts
    class _FakeRegRes:
        is_valid = False
        errors = ["synthetic-reg-error"]

    class _FakeReg:
        def validate(self, doc: Any, uri: str) -> Any:
            return _FakeRegRes()

    monkeypatch.setattr(schemas, "get_registry", lambda: _FakeReg())
    assert validate_wire_request(req) == (
        False,
        WireErrorCode.INVALID_REQUEST,
        "MCPRequestEnvelope violation: synthetic-reg-error",
    )
    monkeypatch.undo()

    # Digest mismatch
    r_dig = dict(req, request_digest="sha256:" + "0" * 64)
    ok_d, code_d, msg_d = validate_wire_request(r_dig)
    assert (ok_d, code_d) == (False, WireErrorCode.INVALID_REQUEST)
    expected_dig = compute_payload_digest("status", req["payload"])
    assert msg_d == f"request_digest mismatch: expected {expected_dig}, got sha256:{'0' * 64}"


def test_validate_wire_response_all_branches_and_boundaries(monkeypatch: pytest.MonkeyPatch) -> None:
    resp = _valid_resp()
    assert validate_wire_response(resp) == (True, "")

    # Non-serializable
    ok_ns, msg_ns = validate_wire_response({"bad": object()})
    assert ok_ns is False
    assert msg_ns.startswith("Response not serializable:")

    # Byte cap exact boundary
    enc_len = len(canonical_json_bytes(resp))
    assert validate_wire_response(resp, max_response_bytes=enc_len) == (True, "")
    assert validate_wire_response(resp, max_response_bytes=enc_len - 1) == (
        False,
        f"Response {enc_len} bytes exceeds cap of {enc_len - 1} bytes",
    )

    # Nested path violation
    r_nested = copy.deepcopy(resp)
    r_nested["error"]["code"] = "NO_SUCH_CODE"
    ok_n, msg_n = validate_wire_response(r_nested)
    assert ok_n is False
    assert msg_n.startswith("MCPResponseEnvelope violation at error.code:")

    # Root violation
    r_root = copy.deepcopy(resp)
    r_root.pop("result")
    ok_r, msg_r = validate_wire_response(r_root)
    assert ok_r is False
    assert msg_r.startswith("MCPResponseEnvelope violation at <root>:")

    # Fallback branch when registry rejects but local validator accepts
    class _FakeRegRes:
        is_valid = False
        errors = ["synthetic-resp-reg-error"]

    class _FakeReg:
        def validate(self, doc: Any, uri: str) -> Any:
            return _FakeRegRes()

    monkeypatch.setattr(schemas, "get_registry", lambda: _FakeReg())
    assert validate_wire_response(resp) == (
        False,
        "MCPResponseEnvelope violation: synthetic-resp-reg-error",
    )
    monkeypatch.undo()

    # Validate validators directly for boundary enforcement
    assert schemas._REQUEST_VALIDATOR.is_valid(_valid_req()) is True
    assert schemas._RESPONSE_VALIDATOR.is_valid(_valid_resp()) is True
