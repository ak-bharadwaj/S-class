#!/usr/bin/env python3
"""Build product/MUST-ALLOCATION-V6.csv from V5 by AST-scanning Block 7 producers (7e-5).

- Leaves V4 and V5 byte-identical (V14).
- Wires the 12 Block 7 MUSTs from src/sclass/lifecycle/knowledge_gates.py (160 + 12 = 172 wired, 24 deferred).
- Corrects PD-CH8-009..013 producer_ref to verified symbols in src/sclass/product/workspace_producers.py.
"""
from __future__ import annotations

import ast
import csv
import pathlib
import sys

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
V5_PATH = REPO_ROOT / "product/MUST-ALLOCATION-V5.csv"
V6_PATH = REPO_ROOT / "product/MUST-ALLOCATION-V6.csv"
GROUNDING_PATH = REPO_ROOT / "tools/b7_musts_grounding.csv"
KG_PATH = REPO_ROOT / "src/sclass/lifecycle/knowledge_gates.py"
WP_PATH = REPO_ROOT / "src/sclass/product/workspace_producers.py"

EXPECTED_PRODUCER_FUNCS = {
    "PD-CH3-006": "produce_pd_ch3_006_external_tool_candidate_trust",
    "PD-CH6-003": "produce_pd_ch6_003_pack_activation",
    "PD-CH6-006": "produce_pd_ch6_006_playbook_content",
    "PD-CH6-007": "produce_pd_ch6_007_package_metadata",
    "PD-CH6-008": "produce_pd_ch6_008_precedence_and_conflicts",
    "PD-CH6-009": "produce_pd_ch6_009_lifecycle_projection",
    "PD-CH6-010": "produce_pd_ch6_010_quarantine_conditions",
    "PD-CH6-011": "produce_pd_ch6_011_license_provenance_verification",
    "PD-CH6-012": "produce_pd_ch6_012_steppack_digest_pinning",
    "PD-CH6-013": "produce_pd_ch6_013_stack_pack_adapters",
    "PD-CH6-014": "produce_pd_ch6_014_oss_qualification_record",
    "PD-CH7-015": "produce_pd_ch7_015_external_skill_normalization",
}

CH8_FIXES = {
    "PD-CH8-009": ("WorkspacePromotionManager", "promote_with_rollback_evidence"),
    "PD-CH8-010": ("OutOfBandSnapshotGuard", "check_before_continue"),
    "PD-CH8-011": ("ParallelWorkMergeCoordinator", "check_and_merge"),
    "PD-CH8-012": ("AstRepositoryIntelligenceIndex", None),
    "PD-CH8-013": ("AuthoritativeBudgetGate", "evaluate_budget_and_retry"),
}


def _collect_ast_symbols(path: pathlib.Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    syms: set[str] = set()
    for node in tree.body:
        if isinstance(node, ast.FunctionDef):
            syms.add(node.name)
        elif isinstance(node, ast.ClassDef):
            syms.add(node.name)
            for item in node.body:
                if isinstance(item, ast.FunctionDef):
                    syms.add(f"{node.name}.{item.name}")
    return syms


def main() -> int:
    kg_syms = _collect_ast_symbols(KG_PATH)
    wp_syms = _collect_ast_symbols(WP_PATH)

    for mid, fn in EXPECTED_PRODUCER_FUNCS.items():
        if fn not in kg_syms:
            print(f"ERROR: {fn} missing from {KG_PATH}", file=sys.stderr)
            return 1

    for mid, (cls_name, meth_name) in CH8_FIXES.items():
        ref = f"{cls_name}.{meth_name}" if meth_name else cls_name
        if ref not in wp_syms:
            print(f"ERROR: {ref} missing from {WP_PATH}", file=sys.stderr)
            return 1

    grounding_ids = {r["must_id"] for r in csv.DictReader(GROUNDING_PATH.open(encoding="utf-8"))}
    assert grounding_ids == set(EXPECTED_PRODUCER_FUNCS.keys()), f"grounding mismatch: {grounding_ids}"

    with V5_PATH.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        fieldnames = reader.fieldnames
        assert fieldnames is not None
        rows = list(reader)

    for row in rows:
        mid = row["must_id"]
        if mid in EXPECTED_PRODUCER_FUNCS:
            fn = EXPECTED_PRODUCER_FUNCS[mid]
            pref = f"sclass.lifecycle.knowledge_gates:{fn}"
            row["producer_present"] = "Y"
            row["producer_ref"] = pref
            row["wire_status"] = "PRODUCER_WIRED"
            row["deferred_to_wi"] = "NONE"
            row["reason"] = f"Wired in Block 7 ({pref}); verified by tests/block7/test_7e_real_path.py"
        elif mid in CH8_FIXES:
            cls_name, meth_name = CH8_FIXES[mid]
            sym = f"{cls_name}.{meth_name}" if meth_name else cls_name
            new_ref = f"sclass.product.workspace_producers:{sym}"
            old_ref = row["producer_ref"]
            row["producer_ref"] = new_ref
            if old_ref in row["reason"]:
                row["reason"] = row["reason"].replace(old_ref, new_ref)
            print(f"CH8_REF_FIX | {mid} | {old_ref} -> {new_ref}")

    with V6_PATH.open("w", encoding="utf-8", newline="\n") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)

    wired = sum(1 for r in rows if r["wire_status"] == "PRODUCER_WIRED")
    deferred = sum(1 for r in rows if r["wire_status"].startswith("WIRE-DEFERRED"))
    print(f"V6_BUILT rows={len(rows)} wired={wired} deferred={deferred}")
    if wired != 172 or deferred != 24:
        print(f"ERROR: expected wired=172 deferred=24, got {wired}/{deferred}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
