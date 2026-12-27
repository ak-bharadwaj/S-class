"""F10 Protocol v1 Adapter for cyclonedx-bom (parses CycloneDX JSON SBOM strictly)."""
from __future__ import annotations

from typing import Any, Dict, Mapping, Tuple

from sclass.qualification.adapters.b6_common import (
    compute_adapter_digest,
    handle_structured_request,
    parse_strict_json,
)

ADAPTER_ID = "cyclonedx-bom"
ADAPTER_VERSION = "9.0.2"
ADAPTER_CATEGORY = "security/supply-chain"


def _parse_cdx(payload: Mapping[str, Any]) -> Tuple[str, Dict[str, Any], str]:
    raw = payload.get("sbom_json")
    if type(raw) is not str or not raw.strip():
        return "MISSING", {}, "missing_sbom_json"
    try:
        doc = parse_strict_json(raw)
    except ValueError as exc:
        return "MISSING", {}, f"malformed_sbom_json:{exc}"
    if not isinstance(doc, dict) or doc.get("bomFormat") != "CycloneDX" or not isinstance(doc.get("components"), list):
        return "MISSING", {}, "invalid_cyclonedx_sbom"
    return "PASS", {"component_count": len(doc["components"]), "spec_version": str(doc.get("specVersion", ""))}, "sbom_valid"


def handle_request_text(raw_request: str) -> Dict[str, Any]:
    return handle_structured_request(
        raw_request,
        adapter_id=ADAPTER_ID,
        adapter_version=ADAPTER_VERSION,
        adapter_digest=compute_adapter_digest(__file__, ADAPTER_VERSION),
        category=ADAPTER_CATEGORY,
        parse_payload=_parse_cdx,
    )
