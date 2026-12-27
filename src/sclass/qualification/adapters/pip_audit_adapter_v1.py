"""F10 Protocol v1 Adapter for pip-audit (parses pip-audit JSON strictly)."""
from __future__ import annotations

from typing import Any, Dict, Mapping, Tuple

from sclass.qualification.adapters.b6_common import (
    compute_adapter_digest,
    handle_structured_request,
    parse_strict_json,
)

ADAPTER_ID = "pip-audit"
ADAPTER_VERSION = "2.10.1"
ADAPTER_CATEGORY = "security/supply-chain"


def _parse_pip_audit(payload: Mapping[str, Any]) -> Tuple[str, Dict[str, Any], str]:
    raw = payload.get("pip_audit_json")
    if type(raw) is not str or not raw.strip():
        return "MISSING", {}, "missing_pip_audit_json"
    try:
        doc = parse_strict_json(raw)
    except ValueError as exc:
        return "MISSING", {}, f"malformed_pip_audit_json:{exc}"
    if not isinstance(doc, dict) or not isinstance(doc.get("dependencies"), list):
        return "MISSING", {}, "missing_dependencies_list"
    vulns: list[dict[str, str]] = []
    for dep in doc["dependencies"]:
        if isinstance(dep, dict):
            for v in dep.get("vulns") or []:
                if isinstance(v, dict):
                    vulns.append({"name": str(dep.get("name", "")), "id": str(v.get("id", ""))})
    verdict = "FAIL" if vulns else "PASS"
    return verdict, {"vuln_count": len(vulns), "vulns": vulns}, "vulnerabilities_found" if vulns else "pip_audit_clean"


def handle_request_text(raw_request: str) -> Dict[str, Any]:
    return handle_structured_request(
        raw_request,
        adapter_id=ADAPTER_ID,
        adapter_version=ADAPTER_VERSION,
        adapter_digest=compute_adapter_digest(__file__, ADAPTER_VERSION),
        category=ADAPTER_CATEGORY,
        parse_payload=_parse_pip_audit,
    )
