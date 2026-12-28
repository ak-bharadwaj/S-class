"""F10 Protocol v1 Adapter for coverage.py (parses coverage JSON strictly)."""
from __future__ import annotations
import pathlib

from typing import Any, Dict, Mapping, Sequence, Tuple

from sclass.qualification.adapters.b6_common import (
    compute_adapter_digest,
    handle_structured_request,
    parse_strict_json,
)

ADAPTER_ID = "coverage.py"
ADAPTER_VERSION = "7.18.1"
ADAPTER_CATEGORY = "contract testers"


def _parse_coverage(payload: Mapping[str, Any]) -> Tuple[str, Dict[str, Any], str]:
    raw_json = payload.get("coverage_json")
    if type(raw_json) is not str or not raw_json.strip():
        return "MISSING", {}, "empty_coverage_json"
    try:
        doc = parse_strict_json(raw_json)
    except ValueError as exc:
        return "MISSING", {}, f"malformed_coverage_json:{exc}"
    if not isinstance(doc, dict) or not isinstance(doc.get("totals"), dict):
        return "MISSING", {}, "missing_coverage_totals"
    pct = doc["totals"].get("percent_covered")
    if type(pct) not in (int, float):
        return "MISSING", {}, "missing_percent_covered"
    min_pct = payload.get("min_percent_covered", 0.0)
    if type(min_pct) not in (int, float):
        return "MISSING", {}, "invalid_threshold"
    verdict = "PASS" if float(pct) >= float(min_pct) else "FAIL"
    return verdict, {"percent_covered": float(pct), "min_percent_covered": float(min_pct)}, "coverage_evaluated"


def handle_request_text(raw_request: str) -> Dict[str, Any]:
    return handle_structured_request(
        raw_request,
        adapter_id=ADAPTER_ID,
        adapter_version=ADAPTER_VERSION,
        adapter_digest=compute_adapter_digest(__file__, ADAPTER_VERSION),
        category=ADAPTER_CATEGORY,
        parse_payload=_parse_coverage,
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

    out_file = output_file if output_file is not None else (_pl.Path(work_dir) / "coverage_json.out")
    argv = list(["coverage", "json", "-o", str(out_file), *args])
    if binary is not None:
        argv[0] = binary
    return execute_engine_in_bwrap(
        argv,
        cwd=_pl.Path(work_dir),
        request_id=request_id,
        input_digest=input_digest,
        target_snapshot_digest=target_snapshot_digest,
        payload_key="coverage_json",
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
