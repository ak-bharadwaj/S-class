#!/usr/bin/env python3
"""Definition conformance audit for the 25 re-derived Block 6 MUSTs (6h-2 F4).

For each of the 25 MUST IDs, extracts:
- the exact Master row (LF line number + verbatim text) from docs/design/S-CLASS-v6.0.2-MASTER-PRODUCT-DESIGN.md
- the evaluator file, function name, and line range from src/sclass/product/registry_table.py
- every semantic clause token (field name, number, enum token, cross-MUST ref) in the Master row
  mapped to exact evaluator line(s), JUSTIFIED: <reason>, or UNIMPLEMENTED (DEBT-XX).

Outputs: docs/block6/DEFINITION-CONFORMANCE-25.csv
Prints a 10-row random sample with seed 62.
"""
from __future__ import annotations

import csv
import importlib
import inspect
import pathlib
import random
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

MASTER_PATH = ROOT / "docs" / "design" / "S-CLASS-v6.0.2-MASTER-PRODUCT-DESIGN.md"
OUT_CSV = ROOT / "docs" / "block6" / "DEFINITION-CONFORMANCE-25.csv"

MUSTS_25 = [
    "PD-CH2-014", "PD-CH2-015", "PD-CH2-016", "PD-CH2-017",
    "PD-CH2-021", "PD-CH2-022", "PD-CH2-023", "PD-CH2-025",
    "PD-CH2-026", "PD-CH2-028", "PD-CH2-031", "PD-CH2-032",
    "PD-CH2-034", "PD-CH2-035", "PD-CH2-037", "PD-CH2-038",
    "PD-CH2-039", "PD-CH2-041", "PD-CH2-043", "PD-CH2-044",
    "PD-CH2-046", "PD-CH2-048", "PD-CH2-051", "PD-CH2-052",
    "PD-F7-004",
]

# Explicit clause tokens to verify in each evaluator (derived directly from the Master row text).
CLAUSE_TOKENS: dict[str, list[str]] = {
    "PD-CH2-014": ["invariants", "required_invariants"],
    "PD-CH2-015": ["architecture_elements", "provenance", "source_digest"],
    "PD-CH2-016": ["material_dependencies", "represented_edges"],
    "PD-CH2-017": ["domain_model", "attributes", "invariants", "contracts"],
    "PD-CH2-021": ["constraints", "relationship", "cardinality"],
    "PD-CH2-022": ["change_surface_boundaries", "dependency_edges"],
    "PD-CH2-023": ["data_flows", "source", "destination", "contract", "transformation"],
    "PD-CH2-025": ["has_unknown_contradiction", "human_waiver_attempted"],
    "PD-CH2-026": ["adr_sources", "digest", "lint_passed", "is_stale"],
    "PD-CH2-028": ["must_ids", "seen"],
    "PD-CH2-031": ["graph_edges", "has_cycle"],
    "PD-CH2-032": ["declared_write_set", "serialized", "BLOCKED_ON_HUMAN"],
    "PD-CH2-034": [
        "adapter_qualified", "run_failed_designed_test", "failure_class",
        "designed_class", "harness_error", "skipped_or_xfail", "timeout", "unstable_flaky",
    ],
    "PD-CH2-035": ["is_executable_f1_f2", "finite_domain", "is_prose_only"],
    "PD-CH2-037": ["has_execution_gate_auth", "task_id", "scope", "target"],
    "PD-CH2-038": ["is_out_of_scope", "delta_files", "declared_scope"],
    "PD-CH2-039": ["claimed_symbols", "post_delta_symbols", "type", "created_by_delta"],
    "PD-CH2-041": ["evidence_identity_bound", "current_target_bound", "current_step_bound"],
    "PD-CH2-043": ["independence_level", "required_floor"],
    "PD-CH2-044": ["evidence_digest", "current_code_digest", "recorded_evaluation_instant", "evidence_recorded_at"],
    "PD-CH2-046": ["primary_test_digest", "bound_test_input_set", "PD-CH4-009"],
    "PD-CH2-048": ["p6_tests_frozen_invoked", "p6_modifies_test_input_set", "PD-CH4-010"],
    "PD-CH2-051": ["retry_budget_remaining", "earliest_affected_phase", "routed_phase", "BLOCKED_ON_HUMAN"],
    "PD-CH2-052": ["required_p7_tasks", "aggregated_p7_tasks", "open_mandatory_findings", "BLOCKED_ON_HUMAN"],
    "PD-F7-004": ["pre_delta_symbol_checked", "created_by_delta", "TargetSnapshot"],
}

JUSTIFIED_NOTES: dict[tuple[str, str], str] = {
    ("PD-CH2-014", "required_invariants"): (
        "UNIMPLEMENTED (DEBT-22: evaluator checks each domain entity has a non-empty invariants sequence, "
        "does not derive/subset-check required invariants from Requirement/DomainModel)"
    ),
    ("PD-CH2-039", "created_by_delta"): (
        "JUSTIFIED: explicit cross-MUST delegation to PD-F7-006 (registry_adapters.py) which enforces created_by_delta"
    ),
    ("PD-CH2-046", "PD-CH4-009"): "JUSTIFIED: cross-reference; completeness owned by PD-CH4-009",
    ("PD-CH2-048", "PD-CH4-010"): "JUSTIFIED: invoked directly via evaluate_must('PD-CH4-010', ...) in src/sclass/lifecycle/phases/p6.py",
    ("PD-F7-004", "pre_delta_symbol_checked"): "JUSTIFIED: checked in claim_ledger.py via registry_adapters.py wrapper",
    ("PD-F7-004", "created_by_delta"): "JUSTIFIED: checked in claim_ledger.py via registry_adapters.py wrapper",
    ("PD-F7-004", "TargetSnapshot"): "JUSTIFIED: pre-delta view bound in claim_ledger.py via registry_adapters.py",
}


def _extract_master_rows(must_ids: list[str]) -> dict[str, tuple[int, str]]:
    text = MASTER_PATH.read_bytes().replace(b"\r\n", b"\n").decode("utf-8")
    lines = text.splitlines()
    found: dict[str, tuple[int, str]] = {}
    for mid in must_ids:
        pat = re.compile(rf"^\|\s*`?{re.escape(mid)}`?\s*\|")
        for idx, line in enumerate(lines, 1):
            if pat.match(line):
                found[mid] = (idx, line.strip())
                break
        if mid not in found:
            raise ValueError(f"Master row not found for {mid}")
    return found


def _get_evaluator_info(entry: dict) -> tuple[str, str, int, int, list[str]]:
    mod = importlib.import_module(entry["module"])
    fn = getattr(mod, entry["function_name"])
    src_file = pathlib.Path(inspect.getsourcefile(fn) or "").resolve().relative_to(ROOT).as_posix()
    src_lines, start_line = inspect.getsourcelines(fn)
    end_line = start_line + len(src_lines) - 1
    return src_file, entry["function_name"], start_line, end_line, src_lines


def _locate_token(must_id: str, token: str, src_file: str, start_line: int, src_lines: list[str]) -> str:
    if (must_id, token) in JUSTIFIED_NOTES:
        return JUSTIFIED_NOTES[(must_id, token)]
    hits: list[int] = []
    for offset, line in enumerate(src_lines):
        if token in line:
            hits.append(start_line + offset)
    if hits:
        shown = ",".join(str(h) for h in hits[:4])
        return f"EVAL:{src_file}:L{shown}"
    raise ValueError(f"Token {token!r} not found in {src_file} for {must_id} and no JUSTIFIED/DEBT note provided")


def main() -> int:
    from sclass.product.registry_table import REGISTRY_TABLE_ROWS

    by_id = {e["must_id"]: e for e in REGISTRY_TABLE_ROWS}
    master_rows = _extract_master_rows(MUSTS_25)

    rows: list[dict[str, str]] = []
    debt_count = 0
    for mid in MUSTS_25:
        mline, mtext = master_rows[mid]
        entry = by_id[mid]
        src_file, fn_name, sline, eline, src_lines = _get_evaluator_info(entry)
        tokens = CLAUSE_TOKENS[mid]
        mapped: list[str] = []
        status = "CONFORMANT"
        for tok in tokens:
            loc = _locate_token(mid, tok, src_file, sline, src_lines)
            mapped.append(f"{tok} => {loc}")
            if loc.startswith("UNIMPLEMENTED"):
                status = "GAP_DEBT_22"
                debt_count += 1
        rows.append({
            "must_id": mid,
            "master_line": str(mline),
            "master_text": mtext,
            "evaluator_file": src_file,
            "evaluator_fn": fn_name,
            "evaluator_lines": f"L{sline}-L{eline}",
            "clause_tokens_count": str(len(tokens)),
            "clause_mapping": " | ".join(mapped),
            "status": status,
        })

    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    with OUT_CSV.open("w", encoding="utf-8", newline="\n") as f:
        w = csv.DictWriter(
            f,
            fieldnames=[
                "must_id", "master_line", "master_text", "evaluator_file",
                "evaluator_fn", "evaluator_lines", "clause_tokens_count",
                "clause_mapping", "status",
            ],
        )
        w.writeheader()
        w.writerows(rows)

    print(f"WROTE {OUT_CSV.relative_to(ROOT).as_posix()} rows={len(rows)} unimplemented_debts={debt_count}")
    rng = random.Random(62)
    sample = rng.sample(rows, 10)
    print("RANDOM_SAMPLE seed=62 count=10:")
    for r in sample:
        print(f"  {r['must_id']} | M:L{r['master_line']} | {r['evaluator_file']}:{r['evaluator_lines']} | {r['status']} | {r['clause_mapping']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
