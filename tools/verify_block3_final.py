#!/usr/bin/env python3
"""T8 Final Self-Verification Gate for Block 3 (S2 Qualification Factory + Debt)."""
from __future__ import annotations

import csv
import hashlib
import json
import pathlib
import re
import subprocess
import sys
from typing import Dict, List, Tuple

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
for _p in (REPO_ROOT, REPO_ROOT / "src", REPO_ROOT / "tools"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from sclass.product.oss_qualification_playbook import OSS_QUALIFICATION_FIELDS
from sclass.product.registry_table import REGISTRY_TABLE_ROWS
from sclass.qualification.adapter_registry import load_qualified_adapters
from sclass.qualification.record_generator import verify_qualification_record
from tests.guards.test_no_personal_paths_guard import FORBIDDEN_PATTERNS

EXPECTED_MASTER_SHA256 = "340db97857a7716b1aac2c1b44bc60b32642e3d8074d02720c2333cea278b4ff"

FROZEN_13: Dict[str, str] = {
    "00-SPEC/S-CLASS-v6.0.1-FINAL-FIXED-DESIGN.md": "53c02b13085dc3e1dcf75b9e8c306704d83bf37175b73a6be1a4b6ab7823ebb1",
    "10-CONFORMANCE/c1-vectors.v6.0.1.json": "db58744d9829f7cac2ec7715a93d30d20a0d9ba6912d01f563504564e85b2da8",
    "10-CONFORMANCE/c1_independent.js": "3d70c4791c63d8c6d1dc2724fac5012424067a2c0dd39f6432c1edf0af1abcec",
    "10-CONFORMANCE/coverage-map.v6.0.1.json": "722893054b29448238cb7cca5a149b6262d3cc606a4aeb2711c91e45a7dd6a20",
    "10-CONFORMANCE/sclass_kernel_v6_0_1.py": "d0f8f124dd55aab5cfb68d8c7d644eccf2694f52016c2e4a2132e6d6cef5575c",
    "10-CONFORMANCE/sclass_semantics_v6_0_1.py": "c47c012eedf496bcc50e35d9380334f193ca2afb71e6dfd6e92e6f5cdc0d2c84",
    "10-CONFORMANCE/spec_integrity.py": "c3c68772e2b4ae2a945d88c9cb71e2609d5626541f7bfacbc1294e628a384932",
    "10-CONFORMANCE/state-machines.v6.0.1.json": "0ae2a05cfdaf67afd94b0364187fc33caadaacee448b5ef09fea0f1546c2e176",
    "10-CONFORMANCE/test_sclass_v6_0_1_conformance.py": "ca4dafd9ab75096e9d92a3b15fbbac8693d03c172da444847657d42fd3b79158",
    "20-RUNTIME/README.md": "254c1a31d9a10a308c96d9c9212c487168c690f269c156bc3076b3ffdf19901f",
    "20-RUNTIME/requirements.txt": "ceeace8d072b469f31ba1a26f2c40677f225d090f76fee996ffe0f7498023c15",
    "20-RUNTIME/sclass_runtime_v6_0_1.py": "cf8199ca836d547b8375063335191325394feb1cf74644f981cc15febfac43c4",
    "20-RUNTIME/test_sclass_runtime_v6_0_1.py": "53d20129e7003c7b19b4bbf62f1f71a68001acfacd4818446063ca58f90b0455",
}

PROTECTED_PATHS = (
    ".github",
    "governance/",
    "tools/gates",
    "tests/guards",
    "docs/KERNEL-CHANGES.md",
    "tools/baseline_hashes.py",
    "tools/evaluate_branch_baselines.py",
)

NAMING_TRAP_PREFIXES = (
    "tools/block3_",
    "tools/b3_",
    "tools/run_b3_",
    "delivery-b4-b9",
)

BLOCK3_MUSTS_9 = (
    "PD-CH2-062",
    "PD-CH3-011",
    "PD-F10-001",
    "PD-F10-002",
    "PD-F10-003",
    "PD-F10-004",
    "PD-F10-005",
    "PD-F10-006",
    "PD-F10-007",
)

T6_EXPECTED_18 = (
    "jsonschema", "pytest", "coverage.py", "mypy", "ripgrep",
    "stdlib-ast", "bandit", "pip-audit", "cyclonedx-bom", "stdlib-unittest",
    "hypothesis", "cosmic-ray", "tree-sitter", "ast-grep", "pyright",
    "gitleaks", "pr-agent", "coderabbit",
)


def _sha256_file(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _run_cmd(args: List[str], *, check_zero: bool = True) -> Tuple[int, str]:
    proc = subprocess.run(
        args,
        cwd=str(REPO_ROOT),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    if check_zero and proc.returncode != 0:
        raise AssertionError(
            f"Command failed (rc={proc.returncode}): {' '.join(args)}\n{proc.stdout}"
        )
    return proc.returncode, proc.stdout


def _resolve_base_ref() -> str | None:
    """Resolve integration-r30-b1 locally, fetching shallowly from origin if absent."""
    for candidate in ("integration-r30-b1", "origin/integration-r30-b1"):
        rc, _ = _run_cmd(["git", "rev-parse", "--verify", candidate], check_zero=False)
        if rc == 0:
            return candidate
    _run_cmd(
        ["git", "fetch", "--no-tags", "--depth=1", "origin", "integration-r30-b1:refs/remotes/origin/integration-r30-b1"],
        check_zero=False,
    )
    rc, _ = _run_cmd(["git", "rev-parse", "--verify", "origin/integration-r30-b1"], check_zero=False)
    return "origin/integration-r30-b1" if rc == 0 else None


def _verify_block3_9_must_coverage() -> None:
    """Verify all 9 Block 3 MUSTs have positive, negative, and reason assertions in executed tests."""
    p11 = (REPO_ROOT / "tests/product/test_lifecycle_p11.py").read_text(encoding="utf-8")
    p3_neg = (REPO_ROOT / "tests/block3/test_missing_negative_musts.py").read_text(encoding="utf-8")
    exec_flow = (REPO_ROOT / "tests/product/test_execution_flow_testinput.py").read_text(encoding="utf-8")
    f10_contract = (REPO_ROOT / "tests/product/test_adapter_qualification_contract.py").read_text(encoding="utf-8")
    f10_diff = (REPO_ROOT / "tests/product/test_adapter_diff_spec_anchors.py").read_text(encoding="utf-8")

    # PD-CH2-062 in lifecycle_p11 (pos + neg + res.detail)
    assert "test_pd_ch2_062_happy_fixture_ch2_t70" in p11
    assert "test_pd_ch2_062_gaming_fixture_ch2_t69_variant_a1" in p11
    assert 'assert res.detail and "fit_evidence_digest" in res.detail' in p11
    assert 'assert res.detail and "Repository size" in res.detail' in p11
    assert 'assert res.detail and "qualification_record_digest" in res.detail' in p11

    # PD-CH3-011 in execution_flow + test_missing_negative_musts
    assert "test_ch3_011_happy_qualified" in exec_flow
    assert 'assert "presented as supported" in out.detail' in exec_flow
    assert '"PD-CH3-011"' in p3_neg and "expected_reason" in p3_neg

    # PD-F10-001..005 in test_adapter_qualification_contract + test_missing_negative_musts
    for idx in range(1, 6):
        fn_tag = f"f10_00{idx}"
        assert f"test_{fn_tag}_happy_path" in f10_contract, f"Missing positive test for PD-F10-00{idx}"
        assert f'"PD-F10-00{idx}"' in p3_neg, f"Missing negative+reason test for PD-F10-00{idx}"
    assert "expected_reason" in p3_neg

    # PD-F10-006 in test_adapter_qualification_contract (pos + neg + Contradiction reason)
    assert "test_f10_006_happy_path_critical" in f10_contract
    assert 'assert "Contradiction" in out.detail' in f10_contract

    # PD-F10-007 in test_adapter_diff_spec_anchors (pos + neg + Semantic/Evidence reasons)
    assert "test_f10_007_happy_path" in f10_diff
    assert 'assert "Semantic mismatch" in out.detail' in f10_diff
    assert 'assert "Evidence binding mismatch" in out.detail' in f10_diff


def main() -> int:
    print("=== VERIFY BLOCK 3 FINAL ===")
    partial_reasons: List[str] = []

    # 1. Frozen 13/13 + Master SHA-256
    for rel, exp_sha in FROZEN_13.items():
        got = _sha256_file(REPO_ROOT / rel)
        assert got == exp_sha, f"Frozen hash mismatch for {rel}: {got} != {exp_sha}"
    master_sha = _sha256_file(REPO_ROOT / "docs/design/S-CLASS-v6.0.2-MASTER-PRODUCT-DESIGN.md")
    assert master_sha == EXPECTED_MASTER_SHA256, f"Master sha mismatch: {master_sha}"
    print(f"[PASS] Frozen files: {len(FROZEN_13)}/13 verified; Master SHA-256 verified")

    # 2. Protected paths & naming-trap files unchanged vs integration-r30-b1
    base_ref = _resolve_base_ref()
    if base_ref is not None:
        _, diff_prot = _run_cmd(["git", "diff", "--name-only", base_ref, "--", *PROTECTED_PATHS])
        assert not diff_prot.strip(), f"Protected paths modified vs {base_ref}:\n{diff_prot}"
        _, diff_all = _run_cmd(["git", "diff", "--name-only", base_ref])
        for rel in diff_all.splitlines():
            for pref in NAMING_TRAP_PREFIXES:
                assert not rel.startswith(pref), f"Naming-trap file modified: {rel}"
        print(f"[PASS] Protected-path diff empty and naming-trap files untouched vs {base_ref}")
    else:
        msg = "integration-r30-b1 ref could not be resolved locally or fetched from origin"
        print(f"[PARTIAL] {msg}")
        partial_reasons.append(msg)

    # 3. LF-only (0 CRLF) on Block 3 code, tests, tools, and generated artifacts
    lf_targets: List[pathlib.Path] = []
    for folder, pat in (
        (REPO_ROOT / "src/sclass/qualification", "*.py"),
        (REPO_ROOT / "src/sclass/qualification/adapters", "*.py"),
        (REPO_ROOT / "src/sclass/qualification/schemas", "*.json"),
        (REPO_ROOT / "tests/block3", "*.py"),
        (REPO_ROOT / "product/qualification", "*.json"),
        (REPO_ROOT / "product/qualification/evidence", "*.json"),
        (REPO_ROOT / "product/qualification/records", "*.json"),
        (REPO_ROOT / "product/qualification/transcripts", "*.txt"),
    ):
        if folder.is_dir():
            lf_targets.extend(sorted(folder.glob(pat)))
    for extra in (
        "product/MUST-ALLOCATION-V3.csv",
        "product/MUST-ALLOCATION-V3.md",
        "product/MUST-RESULT-TABLE.csv",
        "product/oss-evidence/sweep/generate_qualification_records.py",
        "product/oss-evidence/sweep/qualification_records_r32.md",
        "src/sclass/product/adapter_diff_spec_anchors.py",
        "src/sclass/product/adapter_qualification_contract.py",
        "src/sclass/product/audit_export.py",
        "src/sclass/product/lifecycle_p5.py",
        "src/sclass/product/lifecycle_p7.py",
        "src/sclass/product/registry.py",
        "src/sclass/product/registry_table.py",
        "tests/helpers/qualification_helpers.py",
        "tools/audit_negative_branches.py",
        "tools/run_qualification_factory.py",
        "tools/run_td17_fixtures.py",
        "tools/verify_block3_final.py",
    ):
        p = REPO_ROOT / extra
        if p.is_file():
            lf_targets.append(p)
    crlf_hits = [str(p.relative_to(REPO_ROOT)) for p in lf_targets if b"\r" in p.read_bytes()]
    assert not crlf_hits, f"CRLF detected in Block 3 files: {crlf_hits}"
    print(f"[PASS] LF-only (0 CRLF) verified across {len(lf_targets)} Block 3 files")

    # 4. Forbidden hardcoded adapters / caller boolean / test_only overrides absent in src/
    src_hits_default: List[str] = []
    src_hits_test_only: List[str] = []
    for pyf in (REPO_ROOT / "src").rglob("*.py"):
        txt = pyf.read_text(encoding="utf-8")
        if "DEFAULT_QUALIFIED_ADAPTERS" in txt:
            src_hits_default.append(str(pyf.relative_to(REPO_ROOT)))
        if re.search(r"test_only", txt, flags=re.IGNORECASE):
            src_hits_test_only.append(str(pyf.relative_to(REPO_ROOT)))
    assert not src_hits_default, f"DEFAULT_QUALIFIED_ADAPTERS still in src: {src_hits_default}"
    assert not src_hits_test_only, f"test_only symbol/reference still in src: {src_hits_test_only}"
    reg_src = (REPO_ROOT / "src/sclass/product/registry.py").read_text(encoding="utf-8")
    assert "adapter_qualified" not in reg_src, "adapter_qualified caller boolean still in registry.py"
    adapters = load_qualified_adapters(REPO_ROOT / "product/qualification/qualified_adapters.json")
    assert adapters == {}, f"Expected 0 qualified adapters by default, got {adapters}"
    print("[PASS] DEFAULT_QUALIFIED_ADAPTERS absent, test_only absent in src/, adapter_qualified absent in registry.py, qualified_adapters == {}")

    # 5. All 9 Block 3 MUSTs present in REGISTRY_TABLE_ROWS, pos+neg+reason covered, and needs_engine == 57
    row_map = {r["must_id"]: r for r in REGISTRY_TABLE_ROWS}
    for mid in BLOCK3_MUSTS_9:
        assert mid in row_map, f"Missing Block 3 MUST {mid} in REGISTRY_TABLE_ROWS"
    _verify_block3_9_must_coverage()
    with (REPO_ROOT / "product/MUST-ALLOCATION-V3.csv").open(encoding="utf-8") as fh:
        csv_needs_engine = [
            row["must_id"] for row in csv.DictReader(fh) if str(row.get("needs_engine", "")).startswith("Y")
        ]
    reg_needs_engine = [r["must_id"] for r in REGISTRY_TABLE_ROWS if r["needs_engine"]]
    assert len(csv_needs_engine) == 57, f"Expected 57 needs_engine=Y in V3 CSV, got {len(csv_needs_engine)}"
    assert len(reg_needs_engine) == len(csv_needs_engine), (
        f"REGISTRY_TABLE_ROWS needs_engine count {len(reg_needs_engine)} != V3 CSV count {len(csv_needs_engine)}"
    )
    assert set(reg_needs_engine) == set(csv_needs_engine), "Mismatch between REGISTRY_TABLE_ROWS and V3 CSV needs_engine MUST sets"
    print(f"[PASS] All 9 Block 3 MUSTs in REGISTRY_TABLE_ROWS + pos/neg/reason tests verified; needs_engine == 57 (CSV == REGISTRY)")

    # 5b. Zero personal paths in tracked files + Linux transcript headers
    _, ls_out = _run_cmd(["git", "ls-files", "-z", "product", "src", "tests", "tools"])
    personal_hits: List[str] = []
    for rel in [s for s in ls_out.split("\0") if s]:
        if rel == "tests/guards/test_no_personal_paths_guard.py":
            continue
        fp = REPO_ROOT / rel
        if not fp.is_file():
            continue
        raw = fp.read_bytes()
        if b"\x00" in raw:
            continue
        txt = raw.decode("utf-8", errors="ignore")
        for pat in FORBIDDEN_PATTERNS:
            if pat.search(txt):
                personal_hits.append(f"{rel} ({pat.pattern})")
    assert not personal_hits, f"Personal path pattern(s) detected: {personal_hits}"
    transcript_files = sorted((REPO_ROOT / "product/qualification/transcripts").glob("*.txt"))
    assert transcript_files, "No transcript files found under product/qualification/transcripts/"
    bad_transcripts = [
        str(tf.relative_to(REPO_ROOT))
        for tf in transcript_files
        if not tf.read_text(encoding="utf-8").startswith("Linux ")
    ]
    assert not bad_transcripts, f"Transcripts missing Linux host header: {bad_transcripts}"
    print(f"[PASS] Zero personal paths in tracked files; {len(transcript_files)} transcripts carry Linux headers")

    # 6. All 18 qualification records verified with 16 fields and valid record_digest
    for tid in T6_EXPECTED_18:
        rec_p = REPO_ROOT / "product/qualification/records" / f"{tid}.json"
        rec = json.loads(rec_p.read_text(encoding="utf-8"))
        for f in OSS_QUALIFICATION_FIELDS:
            assert f in rec, f"{tid} missing 16-field key {f}"
        ok, msg = verify_qualification_record(rec)
        assert ok, f"{tid} verification failed: {msg}"
    td17 = json.loads((REPO_ROOT / "product/qualification/td17_fixture_results.json").read_text(encoding="utf-8"))
    assert td17["executed_count"] + td17["not_executable_count"] == 129
    assert td17["mismatches"] == []
    assert td17.get("exact_mismatch_count", 0) == 0
    print(f"[PASS] 18 T6 records digest-verified (16 fields) + TD-17 129/129 verified (exact={td17.get('exact_match_count')}, prose={td17.get('prose_only_count')})")

    # 7. Run pytest (Block 3 suite + guards + registry completeness + result table regeneration drift + audit export)
    pytest_args = [
        sys.executable, "-m", "pytest", "-q",
        "tests/block3/",
        "tests/guards/",
        "tests/block2/test_registry_completeness.py",
        "tests/block2/test_result_table_outcomes.py",
        "tests/block2/test_audit_export.py",
        "tests/product/test_adapter_qualification_contract.py",
        "tests/product/test_adapter_diff_spec_anchors.py",
        "tests/product/test_execution_flow_testinput.py",
        "tests/product/test_block4_9_integration.py",
        "tests/product/test_lifecycle_p5.py",
        "tests/product/test_lifecycle_p7.py",
        "tests/product/test_lifecycle_p11.py",
        "tests/independent/test_w4_block3.py",
    ]
    if sys.platform == "win32":
        pytest_args.append("--ignore=tests/guards/test_offline_install_guard.py")
        msg = "win32 skipped tests/guards/test_offline_install_guard.py"
        print(f"[PARTIAL] {msg}", flush=True)
        partial_reasons.append(msg)
    _run_cmd(pytest_args)
    print("[PASS] Pytest Block 3 + guards + drift + contract/lifecycle suites green", flush=True)

    # 8. Run all Block 2 & Block 3-9 detectors/runners
    _run_cmd([sys.executable, "tools/verify_block2_final.py"])
    _, anb_out = _run_cmd([sys.executable, "tools/audit_negative_branches.py"])
    assert "MUSTs lacking negative tests (scheduled for Block 3): 0" in anb_out, anb_out
    _run_cmd([sys.executable, "tools/scan_negative_branches.py"])
    _run_cmd([sys.executable, "tools/run_hand_mutants_r6.py"])
    _run_cmd([sys.executable, "tools/audit_inert_keys.py"])
    _run_cmd([
        sys.executable, "tools/run_all_b3_fixtures.py",
        "--master-path", "docs/design/S-CLASS-v6.0.2-MASTER-PRODUCT-DESIGN.md",
    ])
    _run_cmd([
        sys.executable, "tools/run_all_b4_b9_fixtures.py",
        "--master-path", "docs/design/S-CLASS-v6.0.2-MASTER-PRODUCT-DESIGN.md",
    ])
    print("[PASS] All detectors & fixture runners (verify_block2_final, audit_negative_branches=0, scan_negative_branches, hand_mutants, inert_keys, B3, B4-B9) PASSED")
    if partial_reasons:
        for reason in partial_reasons:
            print(f"[PARTIAL-REASON] {reason}")
        print("VERIFY_BLOCK3_FINAL: PARTIAL")
        return 1
    print("VERIFY_BLOCK3_FINAL: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
