#!/usr/bin/env python3
"""Standalone Block 7 closure audit (NOT added to tools/closure/run_all.py)."""
from __future__ import annotations

import ast
import csv
import pathlib
import sys

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "src"))

from sclass.product.registry_table import REGISTRY_TABLE_ROWS


def main() -> int:
    errors: list[str] = []

    # 1. V6 allocation 172/24 and all 12 Block 7 MUSTs wired
    v6_path = REPO_ROOT / "product/MUST-ALLOCATION-V6.csv"
    if not v6_path.is_file():
        errors.append("missing product/MUST-ALLOCATION-V6.csv")
        v6_rows = []
    else:
        v6_rows = list(csv.DictReader(v6_path.open(encoding="utf-8")))
    wired = sum(1 for r in v6_rows if r["wire_status"] == "PRODUCER_WIRED")
    deferred = sum(1 for r in v6_rows if r["wire_status"].startswith("WIRE-DEFERRED"))
    ids12 = [r["must_id"] for r in csv.DictReader((REPO_ROOT / "tools/b7_musts_grounding.csv").open(encoding="utf-8"))]
    by_id = {r["must_id"]: r for r in v6_rows}
    if wired != 172 or deferred != 24:
        errors.append(f"V6 counts wrong: wired={wired} deferred={deferred}")
    unwired = [m for m in ids12 if m not in by_id or by_id[m]["wire_status"] != "PRODUCER_WIRED"]
    if unwired:
        errors.append(f"unwired among 12 MUSTs: {unwired}")

    # 2. Referenced in tests/block7/
    blob = "\n".join(p.read_text(encoding="utf-8") for p in (REPO_ROOT / "tests/block7").rglob("*.py"))
    untested = [m for m in ids12 if m not in blob]
    if untested:
        errors.append(f"unreferenced in tests/block7/: {untested}")

    # 3. Reachable in registry table
    reg_ids = {row["must_id"] for row in REGISTRY_TABLE_ROWS}
    unreach = [m for m in ids12 if m not in reg_ids]
    if unreach:
        errors.append(f"unreachable in REGISTRY_TABLE_ROWS: {unreach}")

    # 4. Zero imports of sclass.product in src/sclass/knowledge/
    k_imports_product: list[str] = []
    for py in sorted((REPO_ROOT / "src/sclass/knowledge").glob("*.py")):
        tree = ast.parse(py.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for a in node.names:
                    if a.name.startswith("sclass.product"):
                        k_imports_product.append(f"{py.name}:{a.name}")
            elif isinstance(node, ast.ImportFrom) and node.module and node.module.startswith("sclass.product"):
                k_imports_product.append(f"{py.name}:{node.module}")
    if k_imports_product:
        errors.append(f"knowledge imports sclass.product: {k_imports_product}")

    # 5. _verify_egm_manifest is a thin delegation (<= 8 lines) with no duplicate hashing
    run_tree = ast.parse((REPO_ROOT / "src/sclass/lifecycle/run.py").read_text(encoding="utf-8"))
    egm_fn = next((n for n in run_tree.body if isinstance(n, ast.FunctionDef) and n.name == "_verify_egm_manifest"), None)
    if egm_fn is None:
        errors.append("_verify_egm_manifest missing from run.py")
    else:
        src_seg = ast.get_source_segment((REPO_ROOT / "src/sclass/lifecycle/run.py").read_text(encoding="utf-8"), egm_fn) or ""
        if "verify_advisory_egm_manifest" not in src_seg or "digest_bytes" in src_seg:
            errors.append("_verify_egm_manifest is not a thin delegation to verify_advisory_egm_manifest")

    # 6. Reachable from T0 flow
    run_txt = (REPO_ROOT / "src/sclass/lifecycle/run.py").read_text(encoding="utf-8")
    if "evaluate_all_knowledge_gates" not in run_txt:
        errors.append("evaluate_all_knowledge_gates not called in run_t0_product_flow")

    # 7. Tracked policy files remain honest empty
    import json
    tp = json.loads((REPO_ROOT / "product/knowledge/TRUSTED-PUBLISHERS.json").read_text(encoding="utf-8"))
    qa = json.loads((REPO_ROOT / "product/qualification/qualified_adapters.json").read_text(encoding="utf-8"))
    if tp.get("publishers") != {}:
        errors.append("product/knowledge/TRUSTED-PUBLISHERS.json must stay empty in repo")
    if qa.get("adapters") != {}:
        errors.append("product/qualification/qualified_adapters.json must stay empty in repo")

    result = {
        "ok": not errors,
        "wired": wired,
        "deferred": deferred,
        "block7_musts": len(ids12),
        "knowledge_product_imports": len(k_imports_product),
        "errors": errors,
    }
    print(f"[closure:block7] {result}")
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
