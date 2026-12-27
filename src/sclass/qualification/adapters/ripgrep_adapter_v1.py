"""F10 Protocol v1 Adapter for ripgrep (parses rg --json lines strictly)."""
from __future__ import annotations

from typing import Any, Dict, Mapping, Tuple

from sclass.qualification.adapters.b6_common import (
    compute_adapter_digest,
    handle_structured_request,
    parse_strict_json,
)

ADAPTER_ID = "ripgrep"
ADAPTER_VERSION = "16.0.0"
ADAPTER_CATEGORY = "repository-intelligence"


def _parse_rg(payload: Mapping[str, Any]) -> Tuple[str, Dict[str, Any], str]:
    raw = payload.get("rg_jsonl")
    if type(raw) is not str or not raw.strip():
        return "MISSING", {}, "missing_rg_output"
    matches = 0
    saw_summary = False
    for line in raw.splitlines():
        if not line.strip():
            continue
        try:
            obj = parse_strict_json(line)
        except ValueError as exc:
            return "MISSING", {}, f"malformed_rg_json:{exc}"
        if not isinstance(obj, dict) or type(obj.get("type")) is not str:
            return "MISSING", {}, "invalid_rg_record"
        if obj["type"] == "match":
            matches += 1
        elif obj["type"] == "summary":
            saw_summary = True
    if not saw_summary:
        return "MISSING", {}, "truncated_rg_output"
    return "PASS", {"match_count": matches}, "rg_summary_ok"


def handle_request_text(raw_request: str) -> Dict[str, Any]:
    return handle_structured_request(
        raw_request,
        adapter_id=ADAPTER_ID,
        adapter_version=ADAPTER_VERSION,
        adapter_digest=compute_adapter_digest(__file__, ADAPTER_VERSION),
        category=ADAPTER_CATEGORY,
        parse_payload=_parse_rg,
    )
