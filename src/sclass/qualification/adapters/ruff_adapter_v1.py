"""L1 CLAIM-ONLY Adapter for ruff (WI-014 memo: NEVER satisfies a gate)."""
from __future__ import annotations
import pathlib

from typing import Any, Dict, Mapping, Sequence, Tuple

from sclass.qualification.adapters.b6_common import (
    compute_adapter_digest,
    handle_structured_request,
    parse_strict_json,
)

ADAPTER_ID = "ruff"
ADAPTER_VERSION = "0.17.8"
ADAPTER_CATEGORY = "L1_CLAIM_ONLY"


def _parse_ruff(payload: Mapping[str, Any]) -> Tuple[str, Dict[str, Any], str]:
    raw = payload.get("ruff_json")
    if type(raw) is not str or not raw.strip():
        return "MISSING", {}, "missing_ruff_json"
    try:
        doc = parse_strict_json(raw)
    except ValueError as exc:
        return "MISSING", {}, f"malformed_ruff_json:{exc}"
    if not isinstance(doc, list):
        return "MISSING", {}, "ruff_output_not_list"
    verdict = "FAIL" if doc else "PASS"
    return verdict, {"diagnostic_count": len(doc), "claim_only": True}, "ruff_claim_recorded"


def handle_request_text(raw_request: str) -> Dict[str, Any]:
    return handle_structured_request(
        raw_request,
        adapter_id=ADAPTER_ID,
        adapter_version=ADAPTER_VERSION,
        adapter_digest=compute_adapter_digest(__file__, ADAPTER_VERSION),
        category=ADAPTER_CATEGORY,
        parse_payload=_parse_ruff,
        claim_class="L1_CLAIM",
        gate_admissible=False,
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

    argv = list(["ruff", "check", "--output-format", "json", *args])
    if binary is not None:
        argv[0] = binary
    return execute_engine_in_bwrap(
        argv,
        cwd=_pl.Path(work_dir),
        request_id=request_id,
        input_digest=input_digest,
        target_snapshot_digest=target_snapshot_digest,
        payload_key="ruff_json",
        handle_request=handle_request_text,
        adapter_id=ADAPTER_ID,
        adapter_version=ADAPTER_VERSION,
        adapter_digest=compute_adapter_digest(__file__, ADAPTER_VERSION),
        category=ADAPTER_CATEGORY,
        output_file=None,
        claim_class="L1_CLAIM",
        timeout_s=timeout_s,
        require_sandbox=require_sandbox,
    )
