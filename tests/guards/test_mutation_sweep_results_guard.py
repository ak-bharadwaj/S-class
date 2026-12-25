"""CI Guard: verify X3 mutation sweep CSV, coverage JSON, and evidence SHA256SUMS integrity."""
from __future__ import annotations

import csv
import hashlib
import json
import pathlib

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
RESULTS_CSV = REPO_ROOT / "product" / "MUTATION-SWEEP-RESULTS.csv"
EQUIV_CSV = REPO_ROOT / "product" / "MUTATION-EQUIVALENTS.csv"
COV_EXC_CSV = REPO_ROOT / "product" / "COVERAGE-EXCEPTIONS.csv"
EVIDENCE_DIR = REPO_ROOT / "product" / "evidence"
VALID_STATUSES = frozenset({"KILLED", "SURVIVED", "UNCOVERED", "TIMEOUT", "INVALID"})


def test_x3_mutation_sweep_results_schema_and_zero_baseline_failures() -> None:
    assert RESULTS_CSV.is_file() is True
    assert EQUIV_CSV.is_file() is True
    rows = list(csv.DictReader(RESULTS_CSV.open(encoding="utf-8")))
    assert len(rows) == 20726
    mods = {r["module"] for r in rows}
    assert len(mods) == 61
    assert all(r["status"] in VALID_STATUSES for r in rows) is True
    baseline_fails = [r for r in rows if r["status"] == "INVALID" and "baseline-fail" in r["description"]]
    assert baseline_fails == []

    # Batch B1b + Session S3 (B2) + Session S4 (B3) + Session S5a-1 (B4a lifecycle_*) + Session S5a-2 (B4a-2) closure guard: all 61 modules have 0 unexplained non-KILLED mutants.
    b1_mods = frozenset({
        "src/sclass/product/gate.py",
        "src/sclass/product/gate_cache.py",
        "src/sclass/product/gate_evaluator.py",
        "src/sclass/product/registry.py",
        "src/sclass/product/registry_adapters.py",
        "src/sclass/product/registry_single_dict_keys.py",
        "src/sclass/guidance/zero_digest_guard.py",
        "src/sclass/reference_impl/gate.py",
        "src/sclass/product/f4_lane_selection.py",
    })
    s3_mods = frozenset({
        "src/sclass/product/predicate_evaluator.py",
        "src/sclass/product/trust_model.py",
        "src/sclass/qualification/conformance_runner.py",
        "src/sclass/product/metrics.py",
        "src/sclass/qualification/sandbox_runner.py",
        "src/sclass/qualification/facts.py",
        "src/sclass/qualification/f10_validation.py",
        "src/sclass/qualification/adapter_registry.py",
        "src/sclass/qualification/record_generator.py",
        "src/sclass/qualification/trust_keys.py",
        "src/sclass/qualification/contract_constants.py",
    })
    s4_mods = frozenset({
        "src/sclass/mcp/wire/schemas.py",
        "src/sclass/mcp/wire/handlers.py",
        "src/sclass/mcp/wire/session.py",
        "src/sclass/mcp/wire/idempotency.py",
    })
    s5a1_mods = frozenset({
        "src/sclass/product/lifecycle_p0a.py",
        "src/sclass/product/lifecycle_p0b.py",
        "src/sclass/product/lifecycle_p1_p4.py",
        "src/sclass/product/lifecycle_p3a.py",
        "src/sclass/product/lifecycle_p3b.py",
        "src/sclass/product/lifecycle_p3c_p8_p10.py",
        "src/sclass/product/lifecycle_p5.py",
        "src/sclass/product/lifecycle_p6.py",
        "src/sclass/product/lifecycle_p7.py",
        "src/sclass/product/lifecycle_p11.py",
        "src/sclass/product/lifecycle_phase_admission.py",
    })
    s5a2_mods = frozenset({
        "src/sclass/product/claim_ledger.py",
        "src/sclass/product/performance_claims.py",
        "src/sclass/product/isolation_claims.py",
        "src/sclass/product/enforcement_workspace_gate.py",
        "src/sclass/product/wire_session_consequential_gate.py",
        "src/sclass/product/replay.py",
        "src/sclass/product/stratum_sampling_compatibility.py",
        "src/sclass/product/knowledge_package_quarantine.py",
        "src/sclass/product/execution_flow_testinput.py",
        "src/sclass/product/oss_qualification_playbook.py",
        "src/sclass/product/threat_eval_regression_gate.py",
    })
    s5b_mods = frozenset({
        "src/sclass/product/adapter_qualification_contract.py",
        "src/sclass/product/artifacts.py",
        "src/sclass/product/traceability.py",
        "src/sclass/product/adapter_diff_spec_anchors.py",
        "src/sclass/product/architecture_governance.py",
        "src/sclass/guidance/steppack.py",
        "src/sclass/guidance/developer_actions.py",
        "src/sclass/guidance/producers.py",
        "src/sclass/guidance/provenance.py",
        "src/sclass/guidance/wire_producers.py",
        "src/sclass/product/f8_step_pack.py",
        "src/sclass/product/erratum_issue_registry.py",
        "src/sclass/product/invalidation.py",
        "src/sclass/product/context_resume_threats.py",
        "src/sclass/product/notification_skill_normalization.py",
    })
    nonterminating_allowlist = frozenset({
        # Infinite loop: re.match('', text[pos:]) matches 0 chars forever so pos never advances in while pos < n:.
        ("src/sclass/product/predicate_evaluator.py", "src_sclass_product_predicate_evaluator-M0761"),
    })
    closed_mods = b1_mods | s3_mods | s4_mods | s5a1_mods | s5a2_mods | s5b_mods
    eq_rows = list(csv.DictReader(EQUIV_CSV.open(encoding="utf-8")))
    assert all(r["proof"].strip() != "" for r in eq_rows) is True
    eq_keys = {(r["module"], r["mutant_id"]) for r in eq_rows}
    unexplained = [
        (r["module"], r["mutant_id"], r["status"])
        for r in rows
        if r["module"] in closed_mods
        and r["status"] != "KILLED"
        and not (r["status"] == "SURVIVED" and (r["module"], r["mutant_id"]) in eq_keys)
        and not (
            r["status"] == "TIMEOUT"
            and (r["module"], r["mutant_id"]) in nonterminating_allowlist
            and "TIMEOUT-NONTERMINATING" in r["description"]
        )
    ]
    assert unexplained == []

    # Verify zero OPEN-FOLLOWUP coverage exceptions remain across all 61 closed B1 + S3 + S4 + S5a-1 + S5a-2 + S5b modules.
    exc_rows = list(csv.DictReader(COV_EXC_CSV.open(encoding="utf-8")))
    open_closed_exc = [
        (r["module"], r["from_line"], r["to_line"])
        for r in exc_rows
        if r["module"] in closed_mods and r["disposition"] == "OPEN-FOLLOWUP"
    ]
    assert open_closed_exc == []


def test_x3_coverage_json_and_exceptions_consistent() -> None:
    cov_path = EVIDENCE_DIR / "coverage.json"
    assert cov_path.is_file() is True
    assert COV_EXC_CSV.is_file() is True
    data = json.loads(cov_path.read_text(encoding="utf-8"))
    assert len(data["files"]) >= 130
    exc_rows = list(csv.DictReader(COV_EXC_CSV.open(encoding="utf-8")))
    assert len(exc_rows) >= 1
    assert all(r["disposition"] and r["reason"] for r in exc_rows) is True


def test_x3_evidence_sha256sums_match() -> None:
    sums_path = EVIDENCE_DIR / "SHA256SUMS"
    assert sums_path.is_file() is True
    checked = 0
    for line in sums_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        expected_hex, rel_name = line.split(None, 1)
        target = EVIDENCE_DIR / rel_name
        assert target.is_file() is True, f"Missing evidence file: {rel_name}"
        actual_hex = hashlib.sha256(target.read_bytes()).hexdigest()
        assert actual_hex == expected_hex, f"SHA256 mismatch for {rel_name}"
        checked += 1
    assert checked >= 8
