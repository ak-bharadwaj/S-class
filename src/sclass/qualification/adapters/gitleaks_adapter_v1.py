"""Optional L1 Adapter for gitleaks (parses Gitleaks JSON array strictly)."""
from __future__ import annotations

from typing import Any, Dict, Mapping, Tuple

from sclass.qualification.adapters.b6_common import (
    compute_adapter_digest,
    handle_structured_request,
    parse_strict_json,
)

ADAPTER_ID = "gitleaks"
ADAPTER_VERSION = "v8.30.1"
ADAPTER_CATEGORY = "security/supply-chain"


def _parse_gitleaks(payload: Mapping[str, Any]) -> Tuple[str, Dict[str, Any], str]:
    raw = payload.get("gitleaks_json")
    if type(raw) is not str or not raw.strip():
        return "MISSING", {}, "missing_gitleaks_json"
    try:
        doc = parse_strict_json(raw)
    except ValueError as exc:
        return "MISSING", {}, f"malformed_gitleaks_json:{exc}"
    if not isinstance(doc, list):
        return "MISSING", {}, "gitleaks_output_not_list"
    verdict = "FAIL" if doc else "PASS"
    return verdict, {"secret_count": len(doc)}, "gitleaks_findings" if doc else "gitleaks_clean"


def handle_request_text(raw_request: str) -> Dict[str, Any]:
    return handle_structured_request(
        raw_request,
        adapter_id=ADAPTER_ID,
        adapter_version=ADAPTER_VERSION,
        adapter_digest=compute_adapter_digest(__file__, ADAPTER_VERSION),
        category=ADAPTER_CATEGORY,
        parse_payload=_parse_gitleaks,
        claim_class="L1_CLAIM",
        gate_admissible=False,
    )
