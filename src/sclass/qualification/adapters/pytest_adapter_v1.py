"""F10 Protocol v1 Adapter for pytest (parses structured JUnit XML; exit code never decides)."""
from __future__ import annotations
import pathlib

import xml.etree.ElementTree as ET
from typing import Any, Dict, Mapping, Sequence, Tuple

from sclass.qualification.adapters.b6_common import compute_adapter_digest, handle_structured_request

ADAPTER_ID = "pytest"
ADAPTER_VERSION = "9.2.0"
ADAPTER_CATEGORY = "contract testers"


def _parse_junit(payload: Mapping[str, Any]) -> Tuple[str, Dict[str, Any], str]:
    raw_xml = payload.get("junit_xml")
    if type(raw_xml) is not str or not raw_xml.strip():
        return "MISSING", {}, "missing_junit_xml"
    try:
        root = ET.fromstring(raw_xml)
    except ET.ParseError as exc:
        return "MISSING", {}, f"malformed_junit_xml:{exc}"
    cases = list(root.iter("testcase"))
    if not cases:
        return "MISSING", {}, "no_testcases_in_junit"
    failures: list[str] = []
    errors: list[str] = []
    skipped = 0
    for tc in cases:
        tid = f"{tc.attrib.get('classname', '')}::{tc.attrib.get('name', '')}".strip(":")
        if tc.find("failure") is not None:
            failures.append(tid)
        if tc.find("error") is not None:
            errors.append(tid)
        if tc.find("skipped") is not None:
            skipped += 1
    # P5-RED-VALID: collection/import errors are NOT valid red.
    has_collection_error = len(errors) > 0
    valid_red = bool(failures) and not has_collection_error
    verdict = "FAIL" if (failures or errors) else "PASS"
    out = {
        "total": len(cases),
        "failed_ids": sorted(failures),
        "error_ids": sorted(errors),
        "skipped": skipped,
        "valid_red": valid_red,
        "exit_code_ignored": True,
    }
    return verdict, out, "junit_errors" if errors else ("junit_failures" if failures else "junit_passed")


def handle_request_text(raw_request: str) -> Dict[str, Any]:
    return handle_structured_request(
        raw_request,
        adapter_id=ADAPTER_ID,
        adapter_version=ADAPTER_VERSION,
        adapter_digest=compute_adapter_digest(__file__, ADAPTER_VERSION),
        category=ADAPTER_CATEGORY,
        parse_payload=_parse_junit,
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

    out_file = output_file if output_file is not None else (_pl.Path(work_dir) / "junit_xml.out")
    argv = list(["pytest", "-q", f"--junitxml={out_file}", *args])
    if binary is not None:
        argv[0] = binary
    return execute_engine_in_bwrap(
        argv,
        cwd=_pl.Path(work_dir),
        request_id=request_id,
        input_digest=input_digest,
        target_snapshot_digest=target_snapshot_digest,
        payload_key="junit_xml",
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
