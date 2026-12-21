#!/usr/bin/env python3
"""Verify Master fixture parity strictly through sclass.product.registry.evaluate().

Unlike legacy per-block fixture runners that called internal evaluators directly
(missing adapter bugs such as PD-F5-005 discarding F5Result.combined), this scan
routes every covered Master PAIR and SINGLE fixture through the public registry
entry point and compares state/must_id (and combined/explain state where Master
uses non-GateState labels such as DENIED or NOT_APPLICABLE).
"""
from __future__ import annotations

import argparse
import csv
import pathlib
import sys
from typing import Any, Dict, List, Mapping, Optional, Tuple

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
for _p in (str(REPO_ROOT), str(REPO_ROOT / "src"), str(REPO_ROOT / "tools"), str(REPO_ROOT / "10-CONFORMANCE"), str(REPO_ROOT / "20-RUNTIME")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from fixture_runner import DEFAULT_MASTER_SHA256, parse_master_fixtures  # noqa: E402
from pair_evidence_inputs import PAIR_EVIDENCE_INPUTS  # noqa: E402
from sclass.product.gate import GateOutput, GateState  # noqa: E402
from sclass.product.registry import evaluate  # noqa: E402
from tests.helpers.qualification_helpers import (  # noqa: E402
    attach_test_adapter_ref,
    test_only_registry_authority,
    use_test_only_qualified_registry,
)

DEFAULT_MASTER = REPO_ROOT / "docs" / "design" / "S-CLASS-v6.0.2-MASTER-PRODUCT-DESIGN.md"
DEFAULT_EXEMPTIONS = REPO_ROOT / "product" / "FIXTURE-PARITY-EXEMPTIONS.csv"

_DIG_1 = "sha256:" + "1" * 64
_DIG_2 = "sha256:" + "2" * 64
_DIG_3 = "sha256:" + "3" * 64
_DIG_4 = "sha256:" + "4" * 64

_BASE_F5 = {
    "phase": "P7",
    "canonical_state_binding": {"id": "SB-2"},
    "pinned_guidance": {"id": "G-4"},
    "policy_version": "P-7",
    "evaluator_version": "EV-3",
    "evaluation_instant": "2026-11-07T00:00:00Z",
}

_BASE_CACHE = {
    "phase": "P2",
    "canonical_state_binding": {"policy_version": "V1"},
    "task_ref": "t1",
    "spec_anchor_digest": _DIG_1,
    "input_digests": [_DIG_2],
    "pinned_guidance": "G1",
    "policy_version": "V1",
    "evaluator_version": "E1",
    "evaluation_instant": "2026-11-07T00:00:00Z",
}

# Canonical evidence inputs for the 17 Block-2 SINGLE fixtures evaluated via registry.evaluate().
SINGLE_FIXTURE_INPUTS: Dict[str, Mapping[str, Any]] = {
    "F5-T1": dict(_BASE_F5),
    "F5-T2": {
        **_BASE_F5,
        "checks": [
            {"check_id": "C-01", "status": "MISSING", "must_id": "PD-F5-002", "inputs_digest": "D1"},
            {"check_id": "C-02", "status": "MISSING", "must_id": "PD-F5-002", "inputs_digest": "D2"},
            {"check_id": "C-09", "status": "BLOCKED", "must_id": "PD-F5-002"},
        ],
    },
    "F5-T3": {
        **_BASE_F5,
        "pinned_evaluator_version": "v7",
        "timeout_ms": 100,
        "elapsed_ms": 150,
        "budget_exhausted": False,
    },
    "F5-T4": {
        **_BASE_F5,
        "pinned_evaluator_version": "EV-3",
        "relevant_input_digests": [_DIG_1],
    },
    "F5-T5a": {
        **_BASE_F5,
        "kernel_execution_gate": "DENIED",
    },
    "F5-T5b": {
        **_BASE_F5,
        "kernel_execution_gate": "ALLOWED",
        "checks": [{"check_id": "CHK_FAIL", "status": "MISSING", "must_id": "PD-F5-005"}],
    },
    "F5-T5c": {
        **_BASE_F5,
        "kernel_execution_gate": "ALLOWED",
        "checks": [{"check_id": "CHK_BLOCK", "status": "BLOCKED_ON_HUMAN", "must_id": "PD-F5-005"}],
        "skill_added_checks": [{"check_id": "SKILL_1", "status": "SATISFIED", "must_id": "PD-F5-005"}],
    },
    "F5-T6": {
        **_BASE_F5,
        "evaluation_instant": "2026-01-01T00:00:00Z",
    },
    "F5-T7": {
        **_BASE_F5,
        "evaluation_instant": "",
    },
    "F9-T1": {
        "events": ["WORK_ASSIGNED", "VERIFICATION_COMPLETED", "EVIDENCE_ACCEPTED", "OBLIGATION_SATISFIED"],
    },
    "F9-T2": {
        "envelope": {
            "envelope_version": "1.0",
            "report": {"metric": "false_completion_rate", "numerator": 1, "denominator": None},
            "event_basis": "invalidated_after_satisfaction",
        },
    },
    "F9-T3": {
        "false_completion_rate_old": 0.10,
        "false_completion_rate_new": 0.05,
        "false_block_rate_old": 0.08,
        "false_block_rate_new": 0.20,
        "paired_evaluation": True,
    },
    "F9-T4": {
        "agent_reported_cost": 1,
        "agent_reported_time_seconds": 2,
        "canonical_cost": 10,
        "canonical_time_seconds": 20,
        "expected_metric_cost": 10,
        "expected_metric_time_seconds": 20,
    },
    "CH5-T3": {
        "guidance_binding_checked": True,
        "evaluation_tuple": _BASE_CACHE,
        "cached_entry": dict(_BASE_CACHE, pinned_guidance="G0"),
        "cached_guidance_digest": _DIG_3,
        "current_guidance_digest": _DIG_4,
    },
    "CH5-T4": {
        "claim": "p95 under 100 ms",
        "benchmark_corpus": "absent",
        "measurement_window": "absent",
    },
    "CH5-T5": {
        "numerator": 0,
        "denominator": 0,
    },
    "CH5-T6": {
        "check_id": "PRODUCT-UNREGISTERED-CHECK",
    },
}


def _matches_expected(out: GateOutput, expected: str) -> Tuple[bool, str]:
    """Compare registry.evaluate() GateOutput against Master expected string."""
    actual = str(out)
    if expected == "DENIED":
        # GateState has no DENIED member; fail-closed parity requires non-SATISFIED with
        # combined=="DENIED" and action_result=="BLOCKED" preserved in explain.
        ok = (
            out.state is not GateState.SATISFIED
            and out.explain.get("combined") == "DENIED"
            and out.explain.get("action_result") == "BLOCKED"
        )
        return ok, f"{actual} (combined={out.explain.get('combined')!r}, action_result={out.explain.get('action_result')!r})"
    if expected == "NOT_APPLICABLE":
        # CH5-T5 metric 0/0 returns explain["state"] == "NOT_APPLICABLE" (never falsely counted as SATISFIED failure or missing).
        ok = out.explain.get("state") == "NOT_APPLICABLE"
        return ok, f"{actual} (explain.state={out.explain.get('state')!r})"
    return actual == expected, actual


def _load_exemptions(path: pathlib.Path) -> Dict[Tuple[str, str], str]:
    if not path.is_file():
        return {}
    out: Dict[Tuple[str, str], str] = {}
    with path.open(encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            fid = (row.get("fixture_id") or "").strip()
            mid = (row.get("must_id") or "").strip()
            reason = (row.get("reason") or "").strip()
            if fid and mid:
                out[(fid, mid)] = reason
    return out


def run_scan(
    master_path: pathlib.Path = DEFAULT_MASTER,
    exemptions_path: pathlib.Path = DEFAULT_EXEMPTIONS,
    expected_sha256: str = DEFAULT_MASTER_SHA256,
    *,
    print_rows: bool = True,
) -> int:
    pairs, singles = parse_master_fixtures(str(master_path), expected_sha256)
    exemptions = _load_exemptions(exemptions_path)
    test_auth = test_only_registry_authority()

    total = 0
    matched = 0
    mismatches: List[Tuple[str, str, int, str, str]] = []
    exempt_hits = 0

    with use_test_only_qualified_registry():
        # 1. All 132 PAIR fixtures (66 pairs) via registry.evaluate()
        for fix in pairs:
            total += 1
            ev = PAIR_EVIDENCE_INPUTS[fix.fixture_id]
            out = evaluate(fix.must_id, attach_test_adapter_ref(fix.must_id, ev), authority=test_auth)
            ok, actual_disp = _matches_expected(out, fix.expected_gate_output)
            mline = getattr(fix, "master_line", getattr(fix, "line_number", 0))
            if ok:
                matched += 1
                status = "MATCH"
            elif (fix.fixture_id, fix.must_id) in exemptions:
                exempt_hits += 1
                status = "EXEMPT"
            else:
                mismatches.append((fix.fixture_id, fix.must_id, mline, fix.expected_gate_output, actual_disp))
                status = "MISMATCH"
            if print_rows:
                print(f"{fix.fixture_id:<12} | {fix.must_id:<11} | L{mline:<5} | {fix.expected_gate_output:<28} | {actual_disp:<34} | {status}")

        # 2. All 17 Block-2 SINGLE fixtures via registry.evaluate()
        for sfix in singles:
            total += 1
            ev = SINGLE_FIXTURE_INPUTS[sfix.fixture_id]
            out = evaluate(sfix.must_id, attach_test_adapter_ref(sfix.must_id, ev), authority=test_auth)
            ok, actual_disp = _matches_expected(out, sfix.expected_gate_output)
            mline = getattr(sfix, "master_line", getattr(sfix, "line_number", 0))
            if ok:
                matched += 1
                status = "MATCH"
            elif (sfix.fixture_id, sfix.must_id) in exemptions:
                exempt_hits += 1
                status = "EXEMPT"
            else:
                mismatches.append((sfix.fixture_id, sfix.must_id, mline, sfix.expected_gate_output, actual_disp))
                status = "MISMATCH"
            if print_rows:
                print(f"{sfix.fixture_id:<12} | {sfix.must_id:<11} | L{mline:<5} | {sfix.expected_gate_output:<28} | {actual_disp:<34} | {status}")

    print(
        f"FIXTURE_PARITY_SCAN: total={total} pairs={len(pairs)} singles={len(singles)} "
        f"matched={matched} exempt={exempt_hits} mismatches={len(mismatches)}"
    )
    if mismatches:
        print("MISMATCH_DETAILS:")
        for fid, mid, mline, exp, act in mismatches:
            print(f"  {fid} ({mid}, Master L{mline}): expected={exp!r} actual={act!r}")
        return 1
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify Master fixture parity via registry.evaluate().")
    parser.add_argument("--master-path", default=str(DEFAULT_MASTER))
    parser.add_argument("--exemptions-csv", default=str(DEFAULT_EXEMPTIONS))
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args()
    return run_scan(
        pathlib.Path(args.master_path),
        pathlib.Path(args.exemptions_csv),
        print_rows=not args.quiet,
    )


if __name__ == "__main__":
    raise SystemExit(main())
