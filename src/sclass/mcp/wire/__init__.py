"""Qualified MCP v1 Wire Contract Package (WI-121 / Appendix A & D)."""
from __future__ import annotations

from sclass.mcp.wire.handlers import MCPWireRouter, WireCallOutcome
from sclass.mcp.wire.idempotency import IdempotencyLookup, TransportIdempotencyStore
from sclass.mcp.wire.producers import (
    evaluate_wire_envelope_must,
    evaluate_wire_idempotency_must,
    evaluate_wire_session_bindings_must,
)
from sclass.mcp.wire.schemas import (
    ALLOWED_GATE_OUTPUTS,
    DEFAULT_PAGE_SIZE,
    MAX_PAGE_SIZE,
    MAX_REQUEST_BYTES,
    MAX_RESPONSE_BYTES,
    MAX_TOP_LEVEL_FIELDS,
    MCP_REQUEST_ENVELOPE_SCHEMA,
    MCP_RESPONSE_ENVELOPE_SCHEMA,
    SUPPORTED_PROTOCOL_VERSIONS,
    WIRE_METHODS,
    WireErrorCode,
    canonical_json_bytes,
    compute_payload_digest,
    validate_wire_request,
    validate_wire_response,
)
from sclass.mcp.wire.session import SessionBindingRecord, SessionRegistry, detect_transport_authority_claim

__all__ = [
    "ALLOWED_GATE_OUTPUTS",
    "DEFAULT_PAGE_SIZE",
    "IdempotencyLookup",
    "MAX_PAGE_SIZE",
    "MAX_REQUEST_BYTES",
    "MAX_RESPONSE_BYTES",
    "MAX_TOP_LEVEL_FIELDS",
    "MCPWireRouter",
    "MCP_REQUEST_ENVELOPE_SCHEMA",
    "MCP_RESPONSE_ENVELOPE_SCHEMA",
    "SUPPORTED_PROTOCOL_VERSIONS",
    "SessionBindingRecord",
    "SessionRegistry",
    "TransportIdempotencyStore",
    "WIRE_METHODS",
    "WireCallOutcome",
    "WireErrorCode",
    "canonical_json_bytes",
    "compute_payload_digest",
    "detect_transport_authority_claim",
    "evaluate_wire_envelope_must",
    "evaluate_wire_idempotency_must",
    "evaluate_wire_session_bindings_must",
    "validate_wire_request",
    "validate_wire_response",
]
