"""F10 Protocol v1 Adapter for Bandit (parses Bandit JSON strictly)."""
from __future__ import annotations

from typing import Any, Dict, Mapping, Tuple

from sclass.qualification.adapters.b6_common import (
    compute_adapter_digest,
    handle_structured_request,
    parse_strict_json,
)

ADAPTER_ID = "bandit"
ADAPTER_VERSION = "1.9.4"
ADAPTER_CATEGORY = "security/supply-chain"


def _parse_bandit(payload: Mapping[str, Any]) -> Tuple[str, Dict[str, Any], str]:
    raw = payload.get("bandit_json")
    if type(raw) is not str or not raw.strip():
        return "MISSING", {}, "missing_bandit_json"
    try:
        doc = parse_strict_json(raw)
    except ValueError as exc:
        return "MISSING", {}, f"malformed_bandit_json:{exc}"
    if not isinstance(doc, dict) or not isinstance(doc.get("results"), list):
        return "MISSING", {}, "missing_bandit_results"
    findings = [
        {"test_id": str(r.get("test_id", "")), "severity": str(r.get("issue_severity", ""))}
        for r in doc["results"]
        if isinstance(r, dict)
    ]
    verdict = "FAIL" if findings else "PASS"
    return verdict, {"finding_count": len(findings), "findings": findings}, "bandit_findings" if findings else "bandit_clean"


def handle_request_text(raw_request: str) -> Dict[str, Any]:
    return handle_structured_request(
        raw_request,
        adapter_id=ADAPTER_ID,
        adapter_version=ADAPTER_VERSION,
        adapter_digest=compute_adapter_digest(__file__, ADAPTER_VERSION),
        category=ADAPTER_CATEGORY,
        parse_payload=_parse_bandit,
    )
