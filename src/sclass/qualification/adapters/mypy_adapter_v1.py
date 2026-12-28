"""F10 Protocol v1 Adapter for mypy (parses structured JSON-lines; exit code never decides)."""
from __future__ import annotations
import pathlib

from typing import Any, Dict, Mapping, Sequence, Tuple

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

    argv = list(["mypy", "--output", "json", *args])
    if binary is not None:
        argv[0] = binary
    return execute_engine_in_bwrap(
        argv,
        cwd=_pl.Path(work_dir),
        request_id=request_id,
        input_digest=input_digest,
        target_snapshot_digest=target_snapshot_digest,
        payload_key="mypy_jsonl",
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
