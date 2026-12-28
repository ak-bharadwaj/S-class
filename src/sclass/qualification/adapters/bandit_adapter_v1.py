"""F10 Protocol v1 Adapter for Bandit (parses Bandit JSON strictly)."""
from __future__ import annotations
import pathlib

from typing import Any, Dict, Mapping, Sequence, Tuple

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


def execute_in_sandbox(
    work_dir: pathlib.Path,
    *,
    request_id: str,
    input_digest: str,
    target_snapshot_digest: str,
    args: Sequence[str] = (),
    binary: str | None = None,
    output_file: pathlib.Path | None = None,
    timeout_s: int = 30,
    require_sandbox: bool = True,
) -> Dict[str, Any]:
    """Execute tool inside real bwrap and parse its structured output file."""
    import pathlib as _pl
    from sclass.qualification.adapters.b6_common import execute_engine_in_bwrap

    out_file = output_file if output_file is not None else (_pl.Path(work_dir) / "bandit_json.out")
    argv = list(["bandit", "-f", "json", "-o", str(out_file), *args])
    if binary is not None:
        argv[0] = binary
    return execute_engine_in_bwrap(
        argv,
        cwd=_pl.Path(work_dir),
        request_id=request_id,
        input_digest=input_digest,
        target_snapshot_digest=target_snapshot_digest,
        payload_key="bandit_json",
        handle_request=handle_request_text,
        adapter_id=ADAPTER_ID,
        adapter_version=ADAPTER_VERSION,
        adapter_digest=compute_adapter_digest(__file__, ADAPTER_VERSION),
        category=ADAPTER_CATEGORY,
        output_file=out_file,
        claim_class="EVIDENCE_CANDIDATE",
        timeout_s=timeout_s,
        require_sandbox=require_sandbox,
    )
