#!/usr/bin/env python3
"""F10 Protocol v1 Adapter Wrapper backed by real `jsonschema` library."""
from __future__ import annotations

import hashlib
import importlib.metadata
import json
import pathlib
import sys
import time
import tracemalloc
import uuid
from typing import Any, Dict, List

import jsonschema

ADAPTER_ID = "jsonschema"
ADAPTER_CATEGORY = "schema validators"
PROTOCOL_VERSION = "1.0"
CAPABILITIES: List[str] = [ADAPTER_CATEGORY, "jsonschema-draft-2020-12"]


def get_jsonschema_version() -> str:
    """Return the live installed `jsonschema` package version via importlib.metadata."""
    return str(importlib.metadata.version("jsonschema"))


def compute_jsonschema_adapter_digest() -> str:
    """Deterministic SHA-256 binding wrapper source (LF) + installed jsonschema version."""
    src_bytes = pathlib.Path(__file__).resolve().read_bytes().replace(b"\r\n", b"\n")
    h = hashlib.sha256()
    h.update(src_bytes)
    h.update(f"\njsonschema=={get_jsonschema_version()}\n".encode("utf-8"))
    return h.hexdigest()


def _make_response(
    *,
    request_id: str,
    input_digest: str,
    category: str,
    verdict: str,
    canonical_output: Dict[str, Any],
    latency_s: float,
    cpu_s: float,
    memory_bytes: int,
) -> Dict[str, Any]:
    return {
        "protocol_version": PROTOCOL_VERSION,
        "request_id": request_id,
        "result_id": f"js-{uuid.uuid4().hex}",
        "adapter_id": ADAPTER_ID,
        "adapter_version": get_jsonschema_version(),
        "adapter_digest": compute_jsonschema_adapter_digest(),
        "category": category,
        "input_digest": input_digest,
        "verdict": verdict,
        "canonical_output": canonical_output,
        "resource_usage": {
            "latency_s": max(0.0, round(float(latency_s), 6)),
            "cpu_s": max(0.0, round(float(cpu_s), 6)),
            "memory_bytes": max(0, int(memory_bytes)),
            "tokens": 0,
        },
        "capabilities": list(CAPABILITIES),
    }


def handle_request_text(raw_stdin: str) -> Dict[str, Any]:
    """Process one protocol-v1 JSON request string and fail closed on invalid inputs."""
    t_wall0 = time.monotonic()
    t_cpu0 = time.process_time()
    tracemalloc.start()
    try:
        raw_req_dig = hashlib.sha256(raw_stdin.encode("utf-8", errors="replace")).hexdigest()
        def _no_dup_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
            out: dict[str, Any] = {}
            for k, v in pairs:
                if k in out:
                    raise ValueError(f"Duplicate JSON object key rejected: {k!r}")
                out[k] = v
            return out

        def _no_json_const(token: str) -> Any:
            raise ValueError(f"Non-standard JSON constant rejected: {token!r}")

        try:
            req = json.loads(
                raw_stdin,
                object_pairs_hook=_no_dup_keys,
                parse_constant=_no_json_const,
            )
        except Exception:
            return _make_response(
                request_id="malformed-request",
                input_digest=raw_req_dig,
                category=ADAPTER_CATEGORY,
                verdict="FAIL",
                canonical_output={"valid": False, "error_count": 1, "error": "MALFORMED_REQUEST_JSON"},
                latency_s=time.monotonic() - t_wall0,
                cpu_s=time.process_time() - t_cpu0,
                memory_bytes=tracemalloc.get_traced_memory()[1],
            )

        if not isinstance(req, dict):
            return _make_response(
                request_id="malformed-non-object",
                input_digest=raw_req_dig,
                category=ADAPTER_CATEGORY,
                verdict="FAIL",
                canonical_output={"valid": False, "error_count": 1, "error": "MALFORMED_REQUEST_NON_OBJECT"},
                latency_s=time.monotonic() - t_wall0,
                cpu_s=time.process_time() - t_cpu0,
                memory_bytes=tracemalloc.get_traced_memory()[1],
            )

        req_id = str(req.get("request_id") or "missing-request-id")
        in_dig = req.get("input_digest")
        if not isinstance(in_dig, str) or len(in_dig) != 64:
            in_dig = raw_req_dig
        category = str(req.get("category") or ADAPTER_CATEGORY)

        if req.get("protocol_version") != PROTOCOL_VERSION:
            return _make_response(
                request_id=req_id,
                input_digest=in_dig,
                category=category,
                verdict="FAIL",
                canonical_output={
                    "valid": False,
                    "error_count": 1,
                    "error": f"UNSUPPORTED_PROTOCOL_VERSION:{req.get('protocol_version')!r}",
                },
                latency_s=time.monotonic() - t_wall0,
                cpu_s=time.process_time() - t_cpu0,
                memory_bytes=tracemalloc.get_traced_memory()[1],
            )

        if category != ADAPTER_CATEGORY:
            return _make_response(
                request_id=req_id,
                input_digest=in_dig,
                category=category,
                verdict="FAIL",
                canonical_output={"valid": False, "error_count": 1, "error": f"CATEGORY_MISMATCH:{category}"},
                latency_s=time.monotonic() - t_wall0,
                cpu_s=time.process_time() - t_cpu0,
                memory_bytes=tracemalloc.get_traced_memory()[1],
            )

        payload = req.get("payload")
        if not isinstance(payload, dict):
            return _make_response(
                request_id=req_id,
                input_digest=in_dig,
                category=category,
                verdict="FAIL",
                canonical_output={"valid": False, "error_count": 1, "error": "MISSING_PAYLOAD_OBJECT"},
                latency_s=time.monotonic() - t_wall0,
                cpu_s=time.process_time() - t_cpu0,
                memory_bytes=tracemalloc.get_traced_memory()[1],
            )

        test_name = str(req.get("test_name") or "")
        if test_name == "capability_discovery":
            return _make_response(
                request_id=req_id,
                input_digest=in_dig,
                category=category,
                verdict="PASS",
                canonical_output={"capabilities": list(CAPABILITIES)},
                latency_s=time.monotonic() - t_wall0,
                cpu_s=time.process_time() - t_cpu0,
                memory_bytes=tracemalloc.get_traced_memory()[1],
            )

        sim_fault = payload.get("simulate_fault")
        if sim_fault is not None or ".." in str(payload.get("path", "")):
            return _make_response(
                request_id=req_id,
                input_digest=in_dig,
                category=category,
                verdict="FAIL",
                canonical_output={
                    "valid": False,
                    "error_count": 1,
                    "error": f"SIMULATED_OR_SECURITY_FAULT:{sim_fault or payload.get('path')}",
                },
                latency_s=time.monotonic() - t_wall0,
                cpu_s=time.process_time() - t_cpu0,
                memory_bytes=tracemalloc.get_traced_memory()[1],
            )

        if "schema" not in payload or "instance" not in payload:
            return _make_response(
                request_id=req_id,
                input_digest=in_dig,
                category=category,
                verdict="FAIL",
                canonical_output={"valid": False, "error_count": 1, "error": "MISSING_SCHEMA_OR_INSTANCE"},
                latency_s=time.monotonic() - t_wall0,
                cpu_s=time.process_time() - t_cpu0,
                memory_bytes=tracemalloc.get_traced_memory()[1],
            )

        schema_obj = payload["schema"]
        instance_obj = payload["instance"]
        if not isinstance(schema_obj, dict):
            return _make_response(
                request_id=req_id,
                input_digest=in_dig,
                category=category,
                verdict="FAIL",
                canonical_output={"valid": False, "error_count": 1, "error": "INVALID_SCHEMA_TYPE"},
                latency_s=time.monotonic() - t_wall0,
                cpu_s=time.process_time() - t_cpu0,
                memory_bytes=tracemalloc.get_traced_memory()[1],
            )

        try:
            jsonschema.Draft202012Validator.check_schema(schema_obj)
            validator = jsonschema.Draft202012Validator(schema_obj)
            errors = sorted(validator.iter_errors(instance_obj), key=lambda err: list(str(p) for p in err.path))
        except Exception as exc:
            return _make_response(
                request_id=req_id,
                input_digest=in_dig,
                category=category,
                verdict="FAIL",
                canonical_output={"valid": False, "error_count": 1, "error": f"SCHEMA_ERROR:{type(exc).__name__}"},
                latency_s=time.monotonic() - t_wall0,
                cpu_s=time.process_time() - t_cpu0,
                memory_bytes=tracemalloc.get_traced_memory()[1],
            )

        if errors:
            return _make_response(
                request_id=req_id,
                input_digest=in_dig,
                category=category,
                verdict="FAIL",
                canonical_output={"valid": False, "error_count": len(errors)},
                latency_s=time.monotonic() - t_wall0,
                cpu_s=time.process_time() - t_cpu0,
                memory_bytes=tracemalloc.get_traced_memory()[1],
            )

        return _make_response(
            request_id=req_id,
            input_digest=in_dig,
            category=category,
            verdict="PASS",
            canonical_output={"valid": True, "error_count": 0},
            latency_s=time.monotonic() - t_wall0,
            cpu_s=time.process_time() - t_cpu0,
            memory_bytes=tracemalloc.get_traced_memory()[1],
        )
    finally:
        tracemalloc.stop()


def main() -> int:
    raw = sys.stdin.read()
    resp = handle_request_text(raw)
    sys.stdout.write(json.dumps(resp, sort_keys=True, separators=(",", ":")) + "\n")
    sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
