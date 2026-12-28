"""F10 Protocol v1 Adapter for ripgrep (parses rg --json lines strictly)."""
from __future__ import annotations
import pathlib

from typing import Any, Dict, Mapping, Sequence, Tuple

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


def execute_in_sandbox(
    work_dir: pathlib.Path,
    *,
    request_id: str,
    input_digest: str,
    target_snapshot_digest: str,
    args: Sequence[str] = (),
    binary: str | None = None,
    timeout_s: int = 30,
    require_sandbox: bool = True,
) -> Dict[str, Any]:
    """Execute tool inside real bwrap and parse its structured stdout."""
    import pathlib as _pl
    from sclass.qualification.adapters.b6_common import execute_engine_in_bwrap

    argv = list(["rg", "--json", *args])
    if binary is not None:
        argv[0] = binary
    return execute_engine_in_bwrap(
        argv,
        cwd=_pl.Path(work_dir),
        request_id=request_id,
        input_digest=input_digest,
        target_snapshot_digest=target_snapshot_digest,
        payload_key="rg_jsonl",
        handle_request=handle_request_text,
        adapter_id=ADAPTER_ID,
        adapter_version=ADAPTER_VERSION,
        adapter_digest=compute_adapter_digest(__file__, ADAPTER_VERSION),
        category=ADAPTER_CATEGORY,
        output_file=None,
        claim_class="EVIDENCE_CANDIDATE",
        timeout_s=timeout_s,
        require_sandbox=require_sandbox,
    )
