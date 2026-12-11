#!/usr/bin/env python3
"""Build product/MUST-ALLOCATION-V4.csv from V3 and verify W2 / R4 completeness invariants."""
from __future__ import annotations

import csv
import pathlib
import sys
from collections import Counter
from typing import Dict, Tuple

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))
if str(REPO_ROOT / "10-CONFORMANCE") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "10-CONFORMANCE"))
if str(REPO_ROOT / "20-RUNTIME") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "20-RUNTIME"))

from sclass.guidance.producers import BLOCK5_MUST_PRODUCERS  # noqa: E402
from sclass.product.producers import B2_B3_PRODUCER_BINDINGS  # noqa: E402

V3_PATH = REPO_ROOT / "product" / "MUST-ALLOCATION-V3.csv"
V4_PATH = REPO_ROOT / "product" / "MUST-ALLOCATION-V4.csv"

BLOCK4_PRODUCERS: Dict[str, Tuple[str, str]] = {
    "PD-CH4-010": (
        "tools.workspace_isolation:run_bwrap_ro_test_input_isolation",
        "tests/block4/test_pr4e_workspace_mechanisms.py::test_pd_ch4_010_real_bwrap_ro_and_negatives_and_twin",
    ),
    "PD-CH4-014": (
        "sclass.product.workspace_producers:observe_git_snapshot_delta_and_check_scope",
        "tests/block4/test_pr4e_workspace_mechanisms.py::test_pd_ch4_014_snapshot_delta_and_twin",
    ),
    "PD-CH8-008": (
        "sclass.product.workspace_producers:evaluate_prevention_boundary_gate",
        "tests/block4/test_pr4c_linux_adversarial_gate.py::test_pd_ch8_008_real_launched_linux_boundary_positive_and_negatives",
    ),
    "PD-CH8-009": (
        "sclass.product.workspace_producers:WorkspacePromotionManager.promote_candidate",
        "tests/block4/test_pr4e_workspace_mechanisms.py::test_pd_ch8_009_promotion_rollback_evidence_and_twin",
    ),
    "PD-CH8-010": (
        "sclass.product.workspace_producers:OutOfBandSnapshotGuard.check_and_reconcile",
        "tests/block4/test_pr4e_workspace_mechanisms.py::test_pd_ch8_010_oob_edit_resnapshot_and_twin",
    ),
    "PD-CH8-011": (
        "sclass.product.workspace_producers:ParallelWorkMergeCoordinator.coordinate_merge",
        "tests/block4/test_pr4e_workspace_mechanisms.py::test_pd_ch8_011_parallel_worktrees_and_twin",
    ),
    "PD-CH8-012": (
        "sclass.product.workspace_producers:AstRepositoryIntelligenceIndex.evaluate_resolution_and_coverage",
        "tests/block4/test_pr4e_workspace_mechanisms.py::test_pd_ch8_012_ast_indexer_disclosure_and_twin",
    ),
    "PD-CH8-013": (
        "sclass.product.workspace_producers:AuthoritativeBudgetGate.evaluate_budget",
        "tests/block4/test_pr4e_workspace_mechanisms.py::test_pd_ch8_013_authoritative_budget_gate_and_twin",
    ),
}

ENGINE_BOUND_BLOCK2_MISSING_INPUTS: Dict[str, Tuple[str, str, str]] = {
    "PD-CH4-002": (
        "WI-220",
        "REQUIRES_QUALIFIED_ADAPTER_EXECUTION_SUBSTRATE_LOGS",
        "Qualified execution adapter returning structured raw_result_digest and claim output (needs_engine=Y; OWNER-DECISION I).",
    ),
    "PD-F1-004": (
        "WI-200",
        "REQUIRES_QUALIFIED_CONTRACT_TESTER_AND_VERIFIER_ADAPTER",
        "Qualified independent contract tester adapter for positive/negative adequacy runs (needs_engine=Y; OWNER-DECISION I).",
    ),
    "PD-F7-003": (
        "WI-200",
        "REQUIRES_QUALIFIED_REPO_INTEL_SYMBOL_RESOLVER_ADAPTER",
        "Qualified repository-intelligence symbol resolution engine (Block 6/SCIP adapter; needs_engine=Y).",
    ),
    "PD-F7-004": (
        "WI-200",
        "REQUIRES_QUALIFIED_REPO_INTEL_DELTA_RESOLVER_ADAPTER",
        "Qualified post-delta repository-intelligence symbol resolver engine (needs_engine=Y).",
    ),
    "PD-F7-006": (
        "WI-200",
        "REQUIRES_QUALIFIED_REPO_INTEL_POST_DELTA_DIFF_ENGINE",
        "Qualified AST/SCIP symbol diff adapter computing post-delta symbol closure (needs_engine=Y).",
    ),
}


def build_v4_rows() -> tuple[list[str], list[dict[str, str]]]:
    with V3_PATH.open(encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        v3_fields = list(reader.fieldnames or [])
        v3_rows = list(reader)

    new_fields = v3_fields + [
        "producer_present",
        "producer_ref",
        "wire_status",
        "deferred_to_wi",
        "reason",
    ]
    out_rows: list[dict[str, str]] = []

    for row in v3_rows:
        mid = row["must_id"]
        block = row["block"]
        wi = row["wi"]
        out = dict(row)

        if mid in B2_B3_PRODUCER_BINDINGS:
            b = B2_B3_PRODUCER_BINDINGS[mid]
            out["producer_present"] = "Y"
            out["producer_ref"] = f"{b.producer_module}:{b.producer_name}"
            out["wire_status"] = "PRODUCER_WIRED"
            out["deferred_to_wi"] = "NONE"
            out["reason"] = (
                f"Wired via {b.producer_module}:{b.producer_name}; "
                f"verified by tests/remediation/test_block2_3_producers.py::test_b2_b3_producer[{mid}]"
            )
        elif mid in BLOCK4_PRODUCERS:
            pref, tref = BLOCK4_PRODUCERS[mid]
            out["producer_present"] = "Y"
            out["producer_ref"] = pref
            out["wire_status"] = "PRODUCER_WIRED"
            out["deferred_to_wi"] = "NONE"
            out["reason"] = f"Wired in Block 4 ({pref}); verified by {tref}"
        elif mid in BLOCK5_MUST_PRODUCERS:
            b5 = BLOCK5_MUST_PRODUCERS[mid]
            out["producer_present"] = "Y"
            out["producer_ref"] = f"{b5.producer_module}:{b5.producer_name}"
            out["wire_status"] = "PRODUCER_WIRED"
            out["deferred_to_wi"] = "NONE"
            td_note = ""
            if mid in ("PD-CH3-003", "PD-CH3-007", "PD-CH3-018"):
                td_note = " (decision reducer erratum E-SEM-2 landed in R1)"
            elif mid == "PD-CH7-013":
                td_note = " (WAIVED transition erratum E-SM-1 landed in R1)"
            out["reason"] = (
                f"Wired via {b5.producer_module}:{b5.producer_name}{td_note}; "
                f"verified by tests/block5/test_block5_registry_15_musts.py::test_block5_must_pos_neg_twin_and_authority[{mid}]"
            )
        elif block == "Block 2" and row["needs_engine"].startswith("Y"):
            def_wi, code, desc = ENGINE_BOUND_BLOCK2_MISSING_INPUTS[mid]
            out["producer_present"] = "N"
            out["producer_ref"] = "NONE"
            out["wire_status"] = f"WIRE-DEFERRED:{def_wi}:{code}"
            out["deferred_to_wi"] = def_wi
            out["reason"] = desc
        elif block == "RETIRED":
            out["producer_present"] = "N"
            out["producer_ref"] = "NONE"
            out["wire_status"] = "WIRE-DEFERRED:RETIRED:REPLACED_BY_PD-CH4-014"
            out["deferred_to_wi"] = "RETIRED"
            out["reason"] = "Retired in S-CLASS-v6.0.2; superseded by active gate PD-CH4-014."
        elif block in ("Block 6", "Block 7", "Block 8", "Block 9", "Block 12"):
            code = f"REQUIRES_{block.upper().replace(' ', '_')}_PHASE_OR_PLANE_PRODUCER"
            out["producer_present"] = "N"
            out["producer_ref"] = "NONE"
            out["wire_status"] = f"WIRE-DEFERRED:{wi}:{code}"
            out["deferred_to_wi"] = wi
            out["reason"] = (
                f"Owned by {block} ({wi}); upstream phase/plane artifacts (e.g. {row['owning_plane_or_pack']}) "
                f"are scheduled for {wi} rather than pre-Block-6."
            )
        else:
            raise ValueError(f"Unhandled MUST allocation row: {mid} block={block} needs_engine={row['needs_engine']}")

        out_rows.append(out)

    return new_fields, out_rows


def main() -> int:
    fields, rows = build_v4_rows()
    with V4_PATH.open("w", encoding="utf-8", newline="\n") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)

    by_status = Counter("Y" if r["producer_present"] == "Y" else "DEFERRED" for r in rows)
    by_block = Counter((r["block"], r["producer_present"]) for r in rows)
    print(f"WROTE {V4_PATH.relative_to(REPO_ROOT)}: rows={len(rows)} counts={dict(by_status)}")
    for (blk, pres), n in sorted(by_block.items()):
        print(f"  {blk} | producer_present={pres}: {n}")
    return 0 if len(rows) == 196 and by_status["Y"] == 115 and by_status["DEFERRED"] == 81 else 1


if __name__ == "__main__":
    raise SystemExit(main())
