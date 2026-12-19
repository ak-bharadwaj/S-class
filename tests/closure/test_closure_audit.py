"""Permanent Closure Audit Suite executed in CI via tools/closure/* and gen_docs_counts (W8)."""
from __future__ import annotations

import pathlib

import tools.gen_docs_counts as gen_docs_counts
from tools.closure.audit_bypass_symbols import audit_bypass_symbols
from tools.closure.audit_completeness_v4 import audit_completeness_v4
from tools.closure.audit_duplicate_constants import audit_duplicate_constants
from tools.closure.audit_import_dag import audit_import_dag
from tools.closure.audit_schema_map import audit_schema_map
from tools.gen_docs_counts import SRC_SCLASS_DIR, compute_repo_counts, main as gen_docs_main

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]


def test_closure_import_dag_acyclic_and_ledger_complete() -> None:
    res = audit_import_dag()
    assert res["ok"] is True, res


def test_closure_completeness_v4() -> None:
    res = audit_completeness_v4()
    assert res["ok"], res
    assert res["wired_y"] == 115
    assert res["wire_deferred"] == 81


def test_closure_schema_map() -> None:
    res = audit_schema_map()
    assert res["ok"], res
    assert res["total"] == 49
    assert res["active"] == 22
    assert res["deferred"] == 27


def test_closure_single_definitions() -> None:
    res = audit_duplicate_constants()
    assert res["ok"] is True, res


def test_closure_no_bypass_symbols_in_src() -> None:
    res = audit_bypass_symbols()
    assert res["ok"] is True, res


def test_closure_docs_counts_no_drift_and_all_packages_listed() -> None:
    assert gen_docs_main(["--check"]) == 0
    counts = compute_repo_counts()
    readme_text = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    prod_text = (REPO_ROOT / "PRODUCT-STRUCTURE.md").read_text(encoding="utf-8")
    for pkg in counts["subpackages"]:
        assert f"{pkg}/" in readme_text, f"{pkg}/ missing in README.md"
        assert f"{pkg}/" in prod_text, f"{pkg}/ missing in PRODUCT-STRUCTURE.md"
    assert len(list(SRC_SCLASS_DIR.iterdir())) >= 16


def test_closure_docs_counts_rejects_drifted_docs(tmp_path: pathlib.Path, monkeypatch) -> None:
    orig_readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    orig_prod = (REPO_ROOT / "PRODUCT-STRUCTURE.md").read_text(encoding="utf-8")

    counts = compute_repo_counts()
    # 1. Drifted counts in README.md -> fail
    drifted_readme = tmp_path / "README.md"
    drifted_readme.write_text(orig_readme.replace(str(counts["test_functions"]), "999999", 1), encoding="utf-8")
    drifted_prod = tmp_path / "PRODUCT-STRUCTURE.md"
    drifted_prod.write_text(orig_prod, encoding="utf-8")
    monkeypatch.setattr(gen_docs_counts, "README_PATH", drifted_readme)
    monkeypatch.setattr(gen_docs_counts, "PROD_STRUCT_PATH", drifted_prod)
    assert gen_docs_main(["--check"]) == 1

    # 2. Drifted header version in README.md -> fail
    drifted_readme.write_text(
        orig_readme.replace("Kernel v6.0.1 / Product Design v6.0.2", "v6.0.1 Canonical", 1),
        encoding="utf-8",
    )
    assert gen_docs_main(["--check"]) == 1

    # 3. Drifted conformance test count in PRODUCT-STRUCTURE.md -> fail
    drifted_readme.write_text(orig_readme, encoding="utf-8")
    drifted_prod.write_text(orig_prod.replace("(57 tests)", "(81 tests)", 1), encoding="utf-8")
    assert gen_docs_main(["--check"]) == 1
