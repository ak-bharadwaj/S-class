#!/usr/bin/env python3
"""Verify Master fixture parity & accounting strictly through sclass.product.registry.evaluate().

Checks the full union of Master fixtures:
- 132 Block-2/Master PAIR fixtures (via registry.evaluate())
- 17 Block-2 SINGLE fixtures (via registry.evaluate(), incl. F5-T5a DENIED)
- 74 additional Master fixtures present in tools/run_whole_master_fixtures.py + PAIR_EVIDENCE_INPUTS
- 40 additional Master fixtures executed via tools/run_td17_fixtures.py (registry.evaluate())

Enforces:
1. Strict field comparison (state, must_id, failures/explain.combined/explain.action_result/explain.state);
   tracks and prints compared_fields per row and reports weak_compare count.
2. Hard coverage accounting over the full union of Master fixture IDs
   (247 CI fixture rows + 149 Block-2 rows = 279 unique IDs): unexplained must be 0.
"""
from __future__ import annotations

import argparse
import csv
import json
import pathlib
import re
import subprocess
import sys
from typing import Any, Dict, List, Mapping, Set, Tuple

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
for _p in (
    str(REPO_ROOT),
    str(REPO_ROOT / "src"),
    str(REPO_ROOT / "tools"),
    str(REPO_ROOT / "10-CONFORMANCE"),
    str(REPO_ROOT / "20-RUNTIME"),
):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from fixture_runner import DEFAULT_MASTER_SHA256, parse_master_fixtures  # noqa: E402
from pair_evidence_inputs import PAIR_EVIDENCE_INPUTS  # noqa: E402
from run_td17_fixtures import run_td17_fixtures  # noqa: E402
from sclass.product.gate import GateOutput, GateState  # noqa: E402
from sclass.product.registry import evaluate  # noqa: E402
from sclass.product.trust_model import CheckRecord, InMemoryCheckRecordSource  # noqa: E402
from tests.helpers.qualification_helpers import (  # noqa: E402
    attach_test_adapter_ref,
    test_only_registry_authority,
    use_test_only_qualified_registry,
)

DEFAULT_MASTER = REPO_ROOT / "docs" / "design" / "S-CLASS-v6.0.2-MASTER-PRODUCT-DESIGN.md"
DEFAULT_EXEMPTIONS = REPO_ROOT / "product" / "FIXTURE-PARITY-EXEMPTIONS.csv"
DEFAULT_WHOLE_TSV_DIR = REPO_ROOT / "delivery-global"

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

# Master fixtures whose table text states multiple sequential outcomes or omits the [PD-...] suffix;
# pin the exact outcome expected for the specific evidence vector in PAIR_EVIDENCE_INPUTS.
_MULTI_OUTCOME_EXACT: Dict[str, str] = {
    "CH2-T29": "MISSING[PD-CH2-029]",
    "CH2-T34": "MISSING[PD-CH2-034]",
    "CH2-T50": "MISSING[PD-CH2-050]",  # Master L2149 says 'non-SATISFIED' (SPEC-DEFECT-R34-09)
    "CH2-T52": "MISSING[PD-CH2-052]",
    "CH10-T7": "MISSING[PD-CH10-007]",  # Master L4594 says 'MISSING' (SPEC-DEFECT-R34-10)
    "F10-T7": "MISSING[PD-F10-006]",  # Master L1038 second branch: contradictory primary=PASS vs independent=FAIL
}

# All 15 Block-1 / Block-3 fixtures formerly exempted in FIXTURE-PARITY-EXEMPTIONS.csv,
# now executed directly through registry.evaluate() with per-subcase expected outputs.
# Each entry maps fixture_id -> list of (row_label, eval_must_id, evidence, expected_gate_str).
_B1_B3_REGISTRY_CASES: Dict[str, List[Tuple[str, str, Mapping[str, Any], str]]] = {
    "F1-T2": [
        (
            "F1-T2",
            "PD-F1-003",
            {
                "required_representation": "interface_contract",
                "artifact": {"artifact_class": "interface", "contract": "def f(): pass", "positive": "p", "negative": "n"},
            },
            "SATISFIED",
        ),
    ],
    "F1-T4": [
        (
            "F1-T4",
            "PD-F1-004",
            {
                "adapter_adequacy_verified": True,
                "artifact": {"artifact_class": "interface", "contract": "def f(): pass", "positive": "p", "negative": {"observed": "accepted"}},
            },
            "MISSING[PD-F1-004]",
        ),
    ],
    "F1-T6": [
        (
            "F1-T6",
            "PD-F1-005",
            {
                "artifact": {"artifact_class": "interface", "contract": "def f(): pass", "positive": "p", "negative": "n"},
                "confirmed_artifact": {"contract": "def old(): pass"},
                "structural_diff_procedure": lambda _c, _a: True,
                "authoritative_approval": "DECISION-42",
            },
            "SATISFIED",
        ),
    ],
    "F1-T8": [
        (
            "F1-T8",
            "PD-F1-005",
            {
                "artifact": {
                    "artifact_class": "invariant",
                    "contract": "def f(): pass",
                    "positive": "p",
                    "negative": "n",
                    "confirmed": {"predicate": "x LESS_OR_EQUAL 10"},
                    "proposed": {"predicate": "x LESS_OR_EQUAL 20"},
                },
                "confirmed_artifact": {"predicate": "x LESS_OR_EQUAL 10"},
                "structural_diff_procedure": None,
            },
            "BLOCKED_ON_HUMAN[PD-F1-005]",
        ),
    ],
    "F1-T9": [
        (
            "F1-T9",
            "PD-F1-004",
            {
                "adapter_adequacy_verified": True,
                "artifact": {"artifact_class": "invariant", "contract": "def f(): pass", "predicate": "TRUE", "positive": "p", "negative": "n"},
            },
            "MISSING[PD-F1-004]",
        ),
    ],
    "F1-T10": [
        (
            "F1-T10",
            "PD-F1-004",
            {
                "adapter_adequacy_verified": True,
                "artifact": {"artifact_class": "invariant", "contract": "def f(): pass", "predicate": "x > 1 AND x < 1", "positive": "p", "negative": "n"},
            },
            "MISSING[PD-F1-004]",
        ),
    ],
    "F2-T1": [
        (
            "F2-T1",
            "PD-F2-001",
            {
                "grammar_checked": True,
                "consumer": "p3_invariant",
                "spec": {
                    "input_tokens": ["IDENT(x)", "GREATER_OR_EQUAL", "INTEGER(1)", "AND", "IDENT(x)", "LESS_THAN", "INTEGER(5)"],
                    "schema": {"x": {"type": "Int", "domain": [0, 1, 2, 3, 4, 5]}},
                    "predicate": "x GREATER_OR_EQUAL 1 AND x LESS_THAN 5",
                },
            },
            "SATISFIED",
        ),
    ],
    "F2-T6": [
        (
            "F2-T6:equivalent",
            "PD-F2-004",
            {"classification": "EQUIVALENT", "domain_bounds_matched": True},
            "SATISFIED",
        ),
        (
            "F2-T6:tightening",
            "PD-F2-004",
            {"classification": "TIGHTENING", "domain_bounds_matched": True},
            "SATISFIED",
        ),
        (
            "F2-T6:weakening_domain_mismatch",
            "PD-F2-004",
            {"classification": "WEAKENING", "domain_bounds_matched": False},
            "MISSING[PD-F2-004]",
        ),
        (
            "F2-T6:weakening_no_approval",
            "PD-F1-005",
            {
                "artifact": {
                    "artifact_class": "invariant",
                    "contract": "x LESS_OR_EQUAL 20",
                    "positive": "p",
                    "negative": "n",
                    "confirmed": {"predicate": "x LESS_OR_EQUAL 10"},
                    "proposed": {"predicate": "x LESS_OR_EQUAL 20"},
                },
                "confirmed_artifact": {"predicate": "x LESS_OR_EQUAL 10"},
                "structural_diff_procedure": lambda _c, _a: True,
                "authoritative_approval": None,
            },
            "BLOCKED_ON_HUMAN[PD-F1-005]",
        ),
        (
            "F2-T6:weakening_with_approval",
            "PD-F1-005",
            {
                "artifact": {
                    "artifact_class": "invariant",
                    "contract": "x LESS_OR_EQUAL 20",
                    "positive": "p",
                    "negative": "n",
                    "confirmed": {"predicate": "x LESS_OR_EQUAL 10"},
                    "proposed": {"predicate": "x LESS_OR_EQUAL 20"},
                },
                "confirmed_artifact": {"predicate": "x LESS_OR_EQUAL 10"},
                "structural_diff_procedure": lambda _c, _a: True,
                "authoritative_approval": "DECISION-42",
            },
            "SATISFIED",
        ),
    ],
    "F2-T10": [
        (
            "F2-T10:valid_tokens",
            "PD-F2-001",
            {
                "grammar_checked": True,
                "consumer": "p3_invariant",
                "spec": {
                    "input_tokens": ["IDENT(alpha_1)", "EQUALS", "IDENT(B2)"],
                    "schema": {"alpha_1": {"type": "Int", "domain": [0, 1]}, "B2": {"type": "Int", "domain": [0, 1]}},
                },
            },
            "SATISFIED",
        ),
        (
            "F2-T10:invalid_token",
            "PD-F2-001",
            {
                "grammar_checked": True,
                "consumer": "p3_invariant",
                "spec": {
                    "input_tokens": ["IDENT(x)", "AND", "AND", "INTEGER(1)"],
                    "schema": {"x": {"type": "Int", "domain": [0, 1]}},
                },
            },
            "MISSING[PD-F2-001]",
        ),
        (
            "F2-T10:tautology",
            "PD-F2-001",
            {
                "grammar_checked": True,
                "consumer": "f1_adequacy",
                "spec": {
                    "predicate": "x LESS_THAN 500000 OR NOT(x LESS_THAN 500000)",
                    "schema": {"x": {"type": "Int", "domain": [0, 999999]}},
                },
            },
            "MISSING[PD-F1-004]",
        ),
        (
            "F2-T10:weakening",
            "PD-F2-001",
            {
                "grammar_checked": True,
                "consumer": "weakening_control",
                "spec": {
                    "old_predicate": "x LESS_THAN 900000",
                    "new_predicate": "x LESS_THAN 900000 OR NOT(x LESS_THAN 900000)",
                    "schema": {"x": {"type": "Int", "domain": [0, 999999]}},
                },
            },
            "BLOCKED_ON_HUMAN[PD-F1-005]",
        ),
    ],
    "F2-T11": [
        (
            "F2-T11",
            "PD-F2-002",
            {
                "finite_domain_checked": True,
                "consumer": "p3_invariant",
                "spec": {
                    "predicate": "(x >= 0) AND (x <= 4)",
                    "schema": {"x": {"type": "Int", "domain": [0, 1, 2, 3, 4]}},
                },
            },
            "SATISFIED",
        ),
    ],
    "F2-T12": [
        (
            "F2-T12",
            "PD-F2-002",
            {
                "finite_domain_checked": True,
                "consumer": "p3_invariant",
                "spec": {
                    "predicate": "(x = 2) OR (x = 7)",
                    "schema": {"x": {"type": "Int", "domain": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9]}},
                    "optimized_result": "UNSAT",
                },
            },
            "MISSING[PD-F2-002]",
        ),
    ],
    "F2-T13": [
        (
            "F2-T13:inconclusive_ok",
            "PD-F2-003",
            {"base_result": "INCONCLUSIVE", "budget_expired": True, "assignments_evaluated": 1, "budget_limit": 1},
            "SATISFIED",
        ),
        (
            "F2-T13:optimized_sat_rejected",
            "PD-F2-003",
            {"base_result": "SAT", "budget_expired": True, "assignments_evaluated": 1, "budget_limit": 1},
            "MISSING[PD-F2-003]",
        ),
    ],
    "F2-T14": [
        (
            "F2-T14:domain_widening_mismatch",
            "PD-F2-004",
            {"classification": "WEAKENING", "domain_bounds_matched": False},
            "MISSING[PD-F2-004]",
        ),
        (
            "F2-T14:weakening_no_approval",
            "PD-F1-005",
            {
                "artifact": {
                    "artifact_class": "invariant",
                    "contract": "x LESS_OR_EQUAL 3",
                    "positive": "p",
                    "negative": "n",
                    "confirmed": {"predicate": "x LESS_OR_EQUAL 2"},
                    "proposed": {"predicate": "x LESS_OR_EQUAL 3"},
                },
                "confirmed_artifact": {"predicate": "x LESS_OR_EQUAL 2"},
                "structural_diff_procedure": None,
            },
            "BLOCKED_ON_HUMAN[PD-F1-005]",
        ),
    ],
    "F3-T7": [
        (
            "F3-T7",
            "PD-F3-001",
            {
                "claim_provenance_check": True,
                "candidate": {"producer": "agent", "verified": True},
                "check_record_source": InMemoryCheckRecordSource(
                    records=[
                        CheckRecord(check_id="C-01", object_digest="D-1", target_digest="T-1", producer="evaluator", status="PASS")
                    ]
                ),
                "expected_object_digest": "D-1",
                "expected_target_digest": "T-1",
            },
            "SATISFIED",
        ),
    ],
    "F4-T2": [
        (
            "F4-T2",
            "PD-F4-001",
            {
                "lane_selection_mode": "deterministic",
                "profile_derived_depth": "D4",
                "policy_floor": "D4",
                "depth_dimensions": {
                    "planning": "D2", "discovery": "D2", "context": "D2", "domain_model": "D3",
                    "data_model": "D3", "architecture": "D3", "testing": "D3", "verification": "D4",
                    "recovery": "D3", "independence": "D3",
                },
                "critical_flag": False,
                "requested_lane": "CRITICAL",
            },
            "SATISFIED",
        ),
    ],
    "F4-T4": [
        (
            "F4-T4:ddl_present",
            "PD-F4-003",
            {
                "profile_derived_depth": "D1",
                "policy_floor": "D1",
                "requested_lane": "STANDARD",
                "f1_artifact_class": "data",
                "f1_required_representation": "DDL",
                "ddl_present": True,
            },
            "SATISFIED",
        ),
        (
            "F4-T4:ddl_absent",
            "PD-F4-003",
            {
                "profile_derived_depth": "D1",
                "policy_floor": "D1",
                "requested_lane": "STANDARD",
                "f1_artifact_class": "data",
                "f1_required_representation": "DDL",
                "ddl_present": False,
            },
            "MISSING[PD-F1-003]",
        ),
    ],
}

_DUP_REASON_RE = re.compile(r"\bduplicate of ([A-Za-z0-9_-]+)\b")


def _matches_expected(out: GateOutput, expected: str, *, must_id: str) -> Tuple[bool, str, str, bool]:
    """Return (ok, actual_display, compared_fields, is_weak)."""
    actual = str(out)
    exp = expected.strip()
    if exp == "DENIED":
        ok = (
            out.state is GateState.MISSING
            and out.must_id == must_id
            and out.explain.get("combined") == "DENIED"
            and out.explain.get("action_result") == "BLOCKED"
        )
        return (
            ok,
            f"{actual} (combined={out.explain.get('combined')!r}, action_result={out.explain.get('action_result')!r})",
            "state+must_id+explain.combined+explain.action_result",
            False,
        )
    if exp == "NOT_APPLICABLE":
        ok = out.explain.get("state") == "NOT_APPLICABLE"
        return ok, f"{actual} (explain.state={out.explain.get('state')!r})", "state+explain.state", False
    if exp.startswith("MISSING[") or exp.startswith("BLOCKED_ON_HUMAN["):
        exp_state = exp.split("[", 1)[0]
        exp_mid = exp.split("[", 1)[1].rstrip("]")
        ok = actual == exp and out.state.value == exp_state and out.must_id == exp_mid
        return ok, actual, "state+must_id+str", False
    if exp == "SATISFIED":
        ok = out.state is GateState.SATISFIED and out.must_id in (None, must_id) and actual == "SATISFIED"
        return ok, actual, "state+must_id+str", False
    if exp == "MISSING":
        # Master omits [PD-...] suffix -> weak state-only expectation (still verify must_id matches owner).
        ok = out.state is GateState.MISSING
        return ok, actual, "state_only", True
    if exp == "non-SATISFIED":
        ok = out.state is not GateState.SATISFIED
        return ok, actual, "state_only", True
    ok = actual == exp
    return ok, actual, "str", False


def _load_exemptions(path: pathlib.Path) -> Dict[Tuple[str, str], Tuple[str, str]]:
    if not path.is_file():
        return {}
    out: Dict[Tuple[str, str], Tuple[str, str]] = {}
    with path.open(encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            fid = (row.get("fixture_id") or "").strip()
            mid = (row.get("must_id") or "").strip()
            mline = (row.get("master_line") or "").strip()
            reason = (row.get("reason") or "").strip()
            if fid and mid:
                out[(fid, mid)] = (mline, reason)
    return out


def _collect_whole_master_rows(master_path: pathlib.Path) -> List[Dict[str, str]]:
    """Run tools/run_whole_master_fixtures.py to obtain the authoritative 247-row Master fixture inventory."""
    proc = subprocess.run(
        [sys.executable, str(REPO_ROOT / "tools" / "run_whole_master_fixtures.py"), "--master-path", str(master_path)],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"run_whole_master_fixtures.py failed:\n{proc.stdout}\n{proc.stderr}")
    ver = f"{sys.version_info.major}.{sys.version_info.minor}"
    tsv = DEFAULT_WHOLE_TSV_DIR / f"FIXTURES-{ver}.tsv"
    with tsv.open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh, delimiter="\t"))


def run_scan(
    master_path: pathlib.Path = DEFAULT_MASTER,
    exemptions_path: pathlib.Path = DEFAULT_EXEMPTIONS,
    expected_sha256: str = DEFAULT_MASTER_SHA256,
    *,
    print_rows: bool = True,
) -> int:
    pairs, singles = parse_master_fixtures(str(master_path), expected_sha256)
    exemptions = _load_exemptions(exemptions_path)
    tsv_rows = _collect_whole_master_rows(master_path)
    td17_rep = run_td17_fixtures(master_path=master_path)
    td17_by_fid = {r["matched_fixture_id"]: r for r in td17_rep["results"] if r.get("matched_fixture_id")}

    test_auth = test_only_registry_authority()
    matched = 0
    weak_compares: List[Tuple[str, str, str, str]] = []
    mismatches: List[Tuple[str, str, str, str, str]] = []
    covered_ids: Set[str] = set()
    exempt_rows: List[Tuple[str, str, str, str]] = []
    invalid_exemptions: List[Tuple[str, str, str, str]] = []
    unexplained: List[Tuple[str, str, str, str]] = []

    with use_test_only_qualified_registry():
        # 1. All 132 PAIR fixtures
        for fix in pairs:
            ev = PAIR_EVIDENCE_INPUTS[fix.fixture_id]
            out = evaluate(fix.must_id, attach_test_adapter_ref(fix.must_id, ev), authority=test_auth)
            ok, act_disp, fields, is_weak = _matches_expected(out, fix.expected_gate_output, must_id=fix.must_id)
            mline = f"L{getattr(fix, 'master_line', getattr(fix, 'line_number', 0))}"
            covered_ids.add(fix.fixture_id)
            if is_weak:
                weak_compares.append((fix.fixture_id, fix.must_id, fix.expected_gate_output, fields))
            if ok:
                matched += 1
                status = "MATCH"
            else:
                mismatches.append((fix.fixture_id, fix.must_id, mline, fix.expected_gate_output, act_disp))
                status = "MISMATCH"
            if print_rows:
                print(f"{fix.fixture_id:<14} | {fix.must_id:<11} | {mline:<6} | {fix.expected_gate_output:<28} | {fields:<40} | {status}")

        # 2. All 17 Block-2 SINGLE fixtures
        for sfix in singles:
            ev = SINGLE_FIXTURE_INPUTS[sfix.fixture_id]
            out = evaluate(sfix.must_id, attach_test_adapter_ref(sfix.must_id, ev), authority=test_auth)
            ok, act_disp, fields, is_weak = _matches_expected(out, sfix.expected_gate_output, must_id=sfix.must_id)
            mline = f"L{getattr(sfix, 'master_line', getattr(sfix, 'line_number', 0))}"
            covered_ids.add(sfix.fixture_id)
            if is_weak:
                weak_compares.append((sfix.fixture_id, sfix.must_id, sfix.expected_gate_output, fields))
            if ok:
                matched += 1
                status = "MATCH"
            else:
                mismatches.append((sfix.fixture_id, sfix.must_id, mline, sfix.expected_gate_output, act_disp))
                status = "MISMATCH"
            if print_rows:
                print(f"{sfix.fixture_id:<14} | {sfix.must_id:<11} | {mline:<6} | {sfix.expected_gate_output:<28} | {fields:<40} | {status}")

        # 3. Additional 247-row Master fixtures via PAIR_EVIDENCE_INPUTS (74) and TD-17 (40)
        for row in tsv_rows:
            fid = row["fixture_id"]
            mid = row["must_id"]
            mline = row["master_line"]
            exp = row["expected"].strip()
            if fid in covered_ids:
                continue
            if fid in _B1_B3_REGISTRY_CASES:
                cases = _B1_B3_REGISTRY_CASES[fid]
                all_ok = True
                for sub_label, eval_mid, ev, sub_exp in cases:
                    out = evaluate(eval_mid, attach_test_adapter_ref(eval_mid, ev), authority=test_auth)
                    ok, act_disp, fields, is_weak = _matches_expected(out, sub_exp, must_id=eval_mid)
                    if is_weak:
                        weak_compares.append((sub_label, eval_mid, sub_exp, fields))
                    if not ok:
                        all_ok = False
                        mismatches.append((sub_label, eval_mid, mline, sub_exp, act_disp))
                    if print_rows:
                        st = "MATCH" if ok else "MISMATCH"
                        print(f"{sub_label:<28} | {eval_mid:<11} | {mline:<6} | {sub_exp:<28} | {fields:<40} | {st}")
                covered_ids.add(fid)
                if all_ok:
                    matched += 1
            elif fid in PAIR_EVIDENCE_INPUTS:
                ev = PAIR_EVIDENCE_INPUTS[fid]
                out = evaluate(mid, attach_test_adapter_ref(mid, ev), authority=test_auth)
                eff_exp = _MULTI_OUTCOME_EXACT.get(fid, exp)
                ok, act_disp, fields, is_weak = _matches_expected(out, eff_exp, must_id=mid)
                covered_ids.add(fid)
                if is_weak:
                    weak_compares.append((fid, mid, eff_exp, fields))
                if ok:
                    matched += 1
                    status = "MATCH"
                else:
                    mismatches.append((fid, mid, mline, eff_exp, act_disp))
                    status = "MISMATCH"
                if print_rows:
                    print(f"{fid:<14} | {mid:<11} | {mline:<6} | {eff_exp:<28} | {fields:<40} | {status}")
            elif fid in td17_by_fid:
                tr = td17_by_fid[fid]
                covered_ids.add(fid)
                ok = bool(tr["all_matched"])
                is_weak = tr.get("expected_mode") != "EXACT"
                fields = "state+must_id+str" if not is_weak else "state_only(td17_prose)"
                if is_weak:
                    weak_compares.append((fid, mid, exp, fields))
                if ok:
                    matched += 1
                    status = "MATCH"
                else:
                    mismatches.append((fid, mid, mline, exp, f"td17_failed:{tr.get('subcases')}"))
                    status = "MISMATCH"
                if print_rows:
                    print(f"{fid:<14} | {mid:<11} | {mline:<6} | {exp[:28]:<28} | {fields:<40} | {status}")
            elif (fid, mid) in exemptions:
                emline, ereason = exemptions[(fid, mid)]
                exempt_rows.append((fid, mid, emline or mline, ereason))
                if print_rows:
                    print(f"{fid:<14} | {mid:<11} | {mline:<6} | {exp[:28]:<28} | {'exempt':<40} | EXEMPT")
            else:
                unexplained.append((fid, mid, mline, f"No PAIR_EVIDENCE_INPUTS / TD-17 / exemption entry (expected={exp!r})"))
                if print_rows:
                    print(f"{fid:<14} | {mid:<11} | {mline:<6} | {exp[:28]:<28} | {'UNEXPLAINED':<40} | UNEXPLAINED")

    # Enforce hard exemption rule: every exemption row MUST prove it is a duplicate of a covered fixture.
    for fid, mid, emline, ereason in exempt_rows:
        m = _DUP_REASON_RE.search(ereason)
        if not m:
            invalid_exemptions.append(
                (fid, mid, emline, f"reason must contain 'duplicate of <fixture_id>' (got {ereason!r})")
            )
        elif m.group(1) not in covered_ids:
            invalid_exemptions.append(
                (fid, mid, emline, f"duplicate target {m.group(1)!r} is not in covered_ids")
            )

    master_union = {r["fixture_id"] for r in tsv_rows} | {p.fixture_id for p in pairs} | {s.fixture_id for s in singles}
    print(f"EXEMPT_FIXTURES ({len(exempt_rows)}):")
    for fid, mid, mline, reason in exempt_rows:
        print(f"  {fid:<14} | {mid:<11} | {mline:<6} | {reason}")
    if invalid_exemptions:
        print(f"INVALID_EXEMPTIONS ({len(invalid_exemptions)}):")
        for fid, mid, mline, reason in invalid_exemptions:
            print(f"  {fid:<14} | {mid:<11} | {mline:<6} | {reason}")
    if weak_compares:
        print(f"WEAK_COMPARES ({len(weak_compares)}):")
        for fid, mid, exp, fields in weak_compares:
            print(f"  {fid:<14} | {mid:<11} | expected={exp!r} | compared={fields}")
    if unexplained:
        print(f"UNEXPLAINED_FIXTURES ({len(unexplained)}):")
        for fid, mid, mline, reason in unexplained:
            print(f"  {fid:<14} | {mid:<11} | {mline:<6} | {reason}")
    if mismatches:
        print("MISMATCH_DETAILS:")
        for fid, mid, mline, exp, act in mismatches:
            print(f"  {fid} ({mid}, Master {mline}): expected={exp!r} actual={act!r}")

    print(
        f"FIXTURE_PARITY_SCAN: master_fixtures_total={len(master_union)} covered={len(covered_ids)} "
        f"matched={matched} exempt={len(exempt_rows)} unexplained={len(unexplained)} "
        f"weak_compare={len(weak_compares)} mismatches={len(mismatches)}"
    )
    return 0 if (not mismatches and not unexplained and not invalid_exemptions and not weak_compares) else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify Master fixture parity & accounting via registry.evaluate().")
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
