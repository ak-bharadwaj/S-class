"""F10 Protocol v1 Adapter for mypy (parses structured JSON-lines; exit code never decides)."""
from __future__ import annotations

from typing import Any, Dict, Mapping, Tuple

from sclass.qualification.adapters.b6_common import (
    compute_adapter_digest,
    handle_structured_request,
    parse_strict_json,
)

ADAPTER_ID = "mypy"
ADAPTER_VERSION = "2.5.0"
ADAPTER_CATEGORY = "type checkers"


def _parse_mypy(payload: Mapping[str, Any]) -> Tuple[str, Dict[str, Any], str]:
    raw = payload.get("mypy_jsonl")
    if type(raw) is not str:
        return "MISSING", {}, "missing_mypy_output"
    if not raw.strip():
        return "MISSING", {}, "empty_mypy_output"
    errors: list[dict[str, Any]] = []
    notes = 0
    for line in raw.splitlines():
        if not line.strip():
            continue
        try:
            obj = parse_strict_json(line)
        except ValueError as exc:
            return "MISSING", {}, f"malformed_mypy_json:{exc}"
        if not isinstance(obj, dict) or type(obj.get("severity")) is not str:
            return "MISSING", {}, "invalid_mypy_record"
        if obj["severity"] == "error":
            errors.append({"file": str(obj.get("file", "")), "line": obj.get("line"), "message": str(obj.get("message", ""))})
        else:
            notes += 1
    verdict = "FAIL" if errors else "PASS"
    return verdict, {"error_count": len(errors), "note_count": notes, "errors": errors}, "mypy_errors" if errors else "mypy_clean"


def handle_request_text(raw_request: str) -> Dict[str, Any]:
    return handle_structured_request(
        raw_request,
        adapter_id=ADAPTER_ID,
        adapter_version=ADAPTER_VERSION,
        adapter_digest=compute_adapter_digest(__file__, ADAPTER_VERSION),
        category=ADAPTER_CATEGORY,
        parse_payload=_parse_mypy,
    )
