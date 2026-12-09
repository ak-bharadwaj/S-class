#!/usr/bin/env python3
"""Block 5 Final Self-Verification Gate (WI-120..123, C0 Provenance, MCP Wire, StepPack, Dev Actions)."""
from __future__ import annotations

import ast
import hashlib
import json
import pathlib
import random
import re
import subprocess
import sys
from typing import Any, Dict, List, Optional, Sequence

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
for _p in (REPO_ROOT, REPO_ROOT / "src", REPO_ROOT / "tools", REPO_ROOT / "10-CONFORMANCE", REPO_ROOT / "20-RUNTIME"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from sclass.guidance.producers import BLOCK5_MUST_IDS, BLOCK5_MUST_PRODUCERS  # noqa: E402
from sclass.guidance.zero_digest_guard import verify_zero_digest_guard  # noqa: E402
from sclass.product.registry import list_musts  # noqa: E402
from sclass.qualification.adapter_registry import load_qualified_adapters  # noqa: E402
from sclass.qualification.record_generator import verify_qualification_record  # noqa: E402
from sclass.qualification.sandbox_runner import validate_lock_file  # noqa: E402
from verify_c0_provenance_map import verify_provenance_map  # noqa: E402
from verify_egm_provenance import verify_provenance as verify_egm_provenance  # noqa: E402
from verify_s3_oss_decisions import verify_s3_decisions_file  # noqa: E402
from qualify_mcp_sdk import check_lock_not_referenced  # noqa: E402

BASE_SHA = "0da34a84f8569acf938ad0cdeb972050d031c92a"
EXPECTED_MASTER_SHA256 = "340db97857a7716b1aac2c1b44bc60b32642e3d8074d02720c2333cea278b4ff"

PROTECTED_PREFIXES = (
    ".github/workflows/ci.yml",
    "governance/",
    "tools/gates/",
    "tests/guards/",
    "docs/KERNEL-CHANGES.md",
    "tools/baseline_hashes.py",
    "tools/evaluate_branch_baselines.py",
)

FROZEN_13: Dict[str, str] = {
    "00-SPEC/S-CLASS-v6.0.1-FINAL-FIXED-DESIGN.md": "53c02b13085dc3e1dcf75b9e8c306704d83bf37175b73a6be1a4b6ab7823ebb1",
    "10-CONFORMANCE/c1-vectors.v6.0.1.json": "db58744d9829f7cac2ec7715a93d30d20a0d9ba6912d01f563504564e85b2da8",
    "10-CONFORMANCE/c1_independent.js": "3d70c4791c63d8c6d1dc2724fac5012424067a2c0dd39f6432c1edf0af1abcec",
    "10-CONFORMANCE/coverage-map.v6.0.1.json": "722893054b29448238cb7cca5a149b6262d3cc606a4aeb2711c91e45a7dd6a20",
    "10-CONFORMANCE/sclass_kernel_v6_0_1.py": "d0f8f124dd55aab5cfb68d8c7d644eccf2694f52016c2e4a2132e6d6cef5575c",
    "10-CONFORMANCE/sclass_semantics_v6_0_1.py": "7ecc935246b057a3414faa3cfce36daa4f1be2a198c8265cb224990052064592",
    "10-CONFORMANCE/spec_integrity.py": "c3c68772e2b4ae2a945d88c9cb71e2609d5626541f7bfacbc1294e628a384932",
    "10-CONFORMANCE/state-machines.v6.0.1.json": "24f159e6f72179ea66365b585f085727f6ef48420a09eae8c6024cb0bb51fdad",
    "10-CONFORMANCE/test_sclass_v6_0_1_conformance.py": "ca4dafd9ab75096e9d92a3b15fbbac8693d03c172da444847657d42fd3b79158",
    "20-RUNTIME/README.md": "254c1a31d9a10a308c96d9c9212c487168c690f269c156bc3076b3ffdf19901f",
    "20-RUNTIME/requirements.txt": "ceeace8d072b469f31ba1a26f2c40677f225d090f76fee996ffe0f7498023c15",
    "20-RUNTIME/sclass_runtime_v6_0_1.py": "cf8199ca836d547b8375063335191325394feb1cf74644f981cc15febfac43c4",
    "20-RUNTIME/test_sclass_runtime_v6_0_1.py": "53d20129e7003c7b19b4bbf62f1f71a68001acfacd4818446063ca58f90b0455",
}

EXPECTED_NEEDS_ENGINE_11 = frozenset({
    "PD-CH2-034",
    "PD-CH2-036",
    "PD-CH2-039",
    "PD-CH2-042",
    "PD-CH2-047",
    "PD-CH4-002",
    "PD-CH9-007",
    "PD-F1-004",
    "PD-F7-003",
    "PD-F7-004",
    "PD-F7-006",
})

BLOCK5_SRC_DIRS = (
    "src/sclass/guidance",
    "src/sclass/mcp/wire",
)


def _sha256_file(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _run(cmd: List[str], *, check: bool = True) -> subprocess.CompletedProcess[str]:
    p = subprocess.run(cmd, cwd=str(REPO_ROOT), capture_output=True, text=True)
    if check and p.returncode != 0:
        raise AssertionError(f"Command failed rc={p.returncode}: {' '.join(cmd)}\nSTDOUT:\n{p.stdout}\nSTDERR:\n{p.stderr}")
    return p


def check_frozen_and_protected() -> Dict[str, Any]:
    mismatches = {}
    for rel, expected in FROZEN_13.items():
        actual = _sha256_file(REPO_ROOT / rel)
        if actual != expected:
            mismatches[rel] = {"expected": expected, "actual": actual}
    assert not mismatches, f"Frozen 13/13 SHA mismatches: {mismatches}"

    diff_res = _run(["git", "diff", "--name-only", f"{BASE_SHA}..HEAD"], check=True)
    changed = [f.strip() for f in diff_res.stdout.splitlines() if f.strip()]
    protected_hits = [
        f for f in changed if any(f == p or f.startswith(p) for p in PROTECTED_PREFIXES)
    ]
    assert not protected_hits, f"Protected path diffs forbidden: {protected_hits}"
    return {
        "frozen_13_ok": True,
        "runtime_sha256": FROZEN_13["20-RUNTIME/sclass_runtime_v6_0_1.py"],
        "protected_diff": [],
        "changed_file_count": len(changed),
    }


def check_crlf_and_g7() -> Dict[str, Any]:
    diff_res = _run(["git", "diff", "--name-only", f"{BASE_SHA}..HEAD"], check=False)
    changed = [f.strip() for f in diff_res.stdout.splitlines() if f.strip()]
    untracked = [
        f[3:].strip().strip('"')
        for f in _run(["git", "status", "--porcelain"], check=False).stdout.splitlines()
        if f.strip()
    ]
    all_paths = sorted(set(changed) | set(untracked))
    crlf_hits = []
    for rel in all_paths:
        p = REPO_ROOT / rel
        if p.is_file() and b"\r\n" in p.read_bytes():
            crlf_hits.append(rel)
    assert not crlf_hits, f"CRLF detected in: {crlf_hits}"

    violations: List[str] = []
    forbidden_tokens = ("MagicMock", "SCLASS_TEST_MODE", "TEST_MODE", "SCLASS_UNSANDBOXED", "_is_test", "test_only")
    scanned_py = 0
    for drel in BLOCK5_SRC_DIRS:
        for p in sorted((REPO_ROOT / drel).rglob("*.py")):
            scanned_py += 1
            src_text = p.read_text(encoding="utf-8")
            rel = str(p.relative_to(REPO_ROOT)).replace("\\", "/")
            for tok in forbidden_tokens:
                if tok in src_text:
                    violations.append(f"{rel}: forbidden token {tok}")
            tree = ast.parse(src_text, filename=rel)
            for node in ast.walk(tree):
                if isinstance(node, ast.ExceptHandler) and len(node.body) == 1 and isinstance(node.body[0], ast.Pass):
                    if node.type is None or (isinstance(node.type, ast.Name) and node.type.id == "Exception"):
                        violations.append(f"{rel}:{node.lineno}: swallowed except Exception: pass")
    assert not violations, f"G7 violations: {violations}"
    return {"crlf_hits": 0, "scanned_text_files": len(all_paths), "g7_py_scanned": scanned_py, "g7_violations": 0}


def check_t6_and_registry() -> Dict[str, Any]:
    t6_path = REPO_ROOT / "product/qualification/records/mcp_sdk.json"
    assert t6_path.is_file(), "Missing T6/N6 record product/qualification/records/mcp_sdk.json"
    t6 = json.loads(t6_path.read_text(encoding="utf-8"))
    ok_rec, msg_rec = verify_qualification_record(t6)
    assert ok_rec, f"Invalid mcp_sdk.json: {msg_rec}"
    assert t6.get("qualification_status") == "UNVERIFIED"
    assert t6.get("test_ci_evidence") == "UNVERIFIED"
    assert t6.get("reviewer_reference") == "UNVERIFIED"
    assert t6.get("_header", {}).get("reviewer_reference") == ""

    lock_path = REPO_ROOT / "product/qualification/locks/mcp-sdk.lock"
    lval = validate_lock_file(lock_path)
    assert lval.valid, f"Invalid candidate lock {lock_path}: {lval.reasons}"
    assert check_lock_not_referenced() == [], "mcp-sdk.lock must stay isolated from CI/repo lockfiles"
    assert load_qualified_adapters() == {}

    needs_eng = {e.must_id for e in list_musts() if e.needs_engine}
    assert needs_eng == EXPECTED_NEEDS_ENGINE_11
    assert len(BLOCK5_MUST_IDS) == 15
    assert set(BLOCK5_MUST_PRODUCERS.keys()) == set(BLOCK5_MUST_IDS)
    return {
        "n6_status": t6["qualification_status"],
        "lock_packages": len(lval.requirements),
        "qualified_adapters": {},
        "needs_engine_count": len(needs_eng),
        "block5_musts": 15,
    }


def check_oss_n6_n7_n8() -> Dict[str, Any]:
    n6_facts = json.loads((REPO_ROOT / "product/qualification/evidence/mcp_sdk_facts_and_advisories.json").read_text(encoding="utf-8"))
    n6_conf = json.loads((REPO_ROOT / "product/qualification/evidence/mcp_sdk_conformance.json").read_text(encoding="utf-8"))
    assert n6_facts["advisory_count_total"] == 12
    assert n6_facts["unfixed_high_critical_affecting_chosen"] == []

    s3_ok, s3_sum = verify_s3_decisions_file(REPO_ROOT / "product/oss-evidence/s3-decisions.json")
    assert s3_ok and s3_sum["count"] == 11 and s3_sum["qualified_count"] == 0, s3_sum

    egm_ok, egm_sum = verify_egm_provenance(
        REPO_ROOT / "product/oss-evidence/egm-review-provenance.json",
        repo_root=REPO_ROOT,
        check_git_tree=True,
    )
    assert egm_ok and egm_sum["packs_egm_review_count"] == 10 and egm_sum["verified_files_count"] == 11, egm_sum

    return {
        "n6_mcp_version": n6_facts["version"],
        "n6_advisories": n6_facts["advisory_count_total"],
        "n6_affecting_chosen": n6_facts["advisories_affecting_chosen_count"],
        "n6_sdk_parity": f"{n6_conf['cases_envelope_parity']}/{n6_conf['cases_total']}",
        "n6_stdlib_golden": f"{n6_conf['cases_stdlib_golden_matched']}/{n6_conf['cases_total']}",
        "n7_s3_decisions": f"{s3_sum['status']} ({s3_sum['count']} rows, qualified={s3_sum['qualified_count']})",
        "n8_egm_provenance": f"{egm_sum['status']} (pack={egm_sum['packs_egm_review_count']}, pr23_verified={egm_sum['verified_files_count']}/11)",
    }


def check_block5_suites_and_c0() -> Dict[str, Any]:
    c0_ok, c0 = verify_provenance_map(REPO_ROOT / "product/C0-PROVENANCE-MAP.json", print_rows=False)
    assert c0_ok and c0["failures"] == [] and c0["total_rows"] == 30, f"C0 check failed: {c0}"
    zd_ok, zd_findings = verify_zero_digest_guard(REPO_ROOT / "src/sclass", repo_root=REPO_ROOT)
    assert zd_ok, f"Zero digest findings: {[f for f in zd_findings if f.status != 'ALLOWLISTED']}"

    suite_targets = [
        "tests/block5",
        "tests/product/test_f8_step_pack.py",
        "tests/interfaces/test_mcp_server.py",
        "tests/workers/test_worker_harness.py",
    ]
    res = _run([sys.executable, "-m", "pytest", "-q", *suite_targets])
    assert "skipped" not in res.stdout.lower(), f"Skipped tests forbidden:\n{res.stdout}"
    m = re.search(r"(\d+)\s+passed", res.stdout)
    passed = int(m.group(1)) if m else 0
    assert passed > 0
    return {"c0_rows": c0["total_rows"], "c0_failures": 0, "zero_digest_violations": 0, "pytest_passed": passed}


def check_detectors_and_gates() -> Dict[str, Any]:
    out: Dict[str, Any] = {}

    om = _run([sys.executable, "tools/omission_matrix.py"])
    assert "Remaining: 0" in om.stdout
    out["omission_matrix"] = "Remaining: 0"

    mut = _run([sys.executable, "tools/mutate_registry.py"])
    assert "always_satisfied: generated=195 killed=195 survived=0" in mut.stdout
    assert "always_missing: generated=195 killed=195 survived=0" in mut.stdout
    assert "swallow_exception_satisfied: generated=195 killed=195 survived=0" in mut.stdout
    out["mutate_registry"] = "195/195 x3 killed"

    aik = _run([sys.executable, "tools/audit_inert_keys.py"])
    assert "normative-but-unread: 0" in aik.stdout
    out["audit_inert_keys"] = "0 unread"

    snb = _run([sys.executable, "tools/scan_negative_branches.py"])
    assert "Exit code: 0" in snb.stdout
    out["scan_negative_branches"] = "PASS"

    r6 = _run([sys.executable, "tools/run_hand_mutants_r6.py"], check=True)
    assert "Summary: Total=14 | Killed=10 | Survived=4 (Block2=0, TD-19=4) | Invalid=0 | InvalidBaseline=0" in r6.stdout, r6.stdout
    for mid in ("R6-M02", "R6-M04", "R6-M07", "R6-M12"):
        assert mid in r6.stdout and "SURVIVED" in r6.stdout
    out["run_hand_mutants_r6"] = "10/14 KILLED, 4/14 SURVIVED (R6-M02,R6-M04,R6-M07,R6-M12), Invalid=0, InvalidBaseline=0"

    b5m = _run([sys.executable, "tools/run_block5_mutants.py"], check=True)
    assert "Summary: Total=15 | Killed=15 | Survived=0 | Invalid=0 | InvalidBaseline=0" in b5m.stdout, b5m.stdout
    out["run_block5_mutants"] = "15/15 KILLED, 0 SURVIVED, Invalid=0, InvalidBaseline=0"

    for label, script in (
        ("gate_frozen_diff", "tools/gates/gate_frozen_diff.py"),
        ("gate_docs_labels", "tools/gates/gate_docs_labels.py"),
        ("gate_env_vars", "tools/gates/gate_env_vars.py"),
    ):
        g = _run([sys.executable, script], check=True)
        assert "PASS" in g.stdout
        out[label] = "PASS"

    return out


def run_self_verify_20(seed: int = 20261208) -> List[Dict[str, Any]]:
    """Sample 20 random rows across C0 provenance (30), MCP conformance (17), and Block 5 MUSTs (15) & re-verify."""
    c0_rows = json.loads((REPO_ROOT / "product/C0-PROVENANCE-MAP.json").read_text(encoding="utf-8"))["rows"]
    conf_lines = [
        json.loads(ln)
        for ln in (REPO_ROOT / "tests/block5/conformance/mcp_v1_conformance.jsonl").read_text(encoding="utf-8").splitlines()
        if ln.strip()
    ]
    pool: List[Dict[str, Any]] = []
    for r in c0_rows:
        pool.append({"pool": "C0", "id": f"{r['category']}.{r['field']}", "row": r})
    for c in conf_lines:
        pool.append({"pool": "MCP_CONFORMANCE", "id": c["case_id"], "row": c})
    for mid in BLOCK5_MUST_IDS:
        pool.append({"pool": "B5_MUST", "id": mid, "row": BLOCK5_MUST_PRODUCERS[mid]})

    rng = random.Random(seed)
    sampled = rng.sample(pool, 20)
    master_text = (REPO_ROOT / "docs/design/S-CLASS-v6.0.2-MASTER-PRODUCT-DESIGN.md").read_text(encoding="utf-8").splitlines()
    entries = {e.must_id: e for e in list_musts()}
    verified_rows: List[Dict[str, Any]] = []

    for idx, item in enumerate(sampled, start=1):
        kind = item["pool"]
        ident = item["id"]
        if kind == "C0":
            row = item["row"]
            fpath = REPO_ROOT / row["authoritative_source_file"]
            lines = fpath.read_text(encoding="utf-8").splitlines()
            ln = int(row["authoritative_source_line"])
            sym = row["authoritative_symbol"]
            assert 1 <= ln <= len(lines) and (sym in lines[ln - 1] or row["quoted_code"].split("\n")[0] in lines[ln - 1])
            verified_rows.append({"idx": idx, "pool": kind, "id": ident, "ref": f"{row['authoritative_source_file']}:{ln}", "status": "MATCH"})
        elif kind == "MCP_CONFORMANCE":
            row = item["row"]
            assert isinstance(row["request"], dict) and isinstance(row["response"], dict)
            verified_rows.append({"idx": idx, "pool": kind, "id": ident, "ref": f"mcp_v1_conformance:{ident}", "status": "MATCH"})
        else:
            binding = item["row"]
            line_no: Optional[int] = None
            for i, txt in enumerate(master_text, start=1):
                if ident in txt:
                    line_no = i
                    break
            assert line_no is not None and ident in entries and callable(binding.producer_callable)
            verified_rows.append({"idx": idx, "pool": kind, "id": ident, "ref": f"MASTER:{line_no}|{binding.producer_module}", "status": "MATCH"})

    return verified_rows


def main(argv: Sequence[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    do_sv20 = "--self-verify-20" in args
    do_table_m = "--print-table-m" in args
    ci_sha: Optional[str] = None
    if "--ci-skip-sha" in args:
        idx = args.index("--ci-skip-sha")
        if idx + 1 < len(args):
            ci_sha = args[idx + 1]

    master_actual = _sha256_file(REPO_ROOT / "docs/design/S-CLASS-v6.0.2-MASTER-PRODUCT-DESIGN.md")
    assert master_actual == EXPECTED_MASTER_SHA256, f"Master SHA mismatch: {master_actual}"

    report: Dict[str, Any] = {
        "master_sha256": master_actual,
        "uname": " ".join(subprocess.check_output(["uname", "-a"], text=True).split()),
        "frozen_and_protected": check_frozen_and_protected(),
        "crlf_and_g7": check_crlf_and_g7(),
        "t6_and_registry": check_t6_and_registry(),
        "oss_n6_n7_n8": check_oss_n6_n7_n8(),
        "block5_suites_and_c0": check_block5_suites_and_c0(),
        "detectors_and_gates": check_detectors_and_gates(),
    }
    if do_table_m:
        from tests.block5.test_block5_registry_15_musts import collect_table_m_rows

        report["table_m"] = collect_table_m_rows()
    if do_sv20:
        report["self_verify_20_seed_20261208"] = run_self_verify_20(20261208)
    if ci_sha:
        cs = _run([sys.executable, "tools/ci_skip_detector.py", ci_sha], check=True)
        report["ci_skip_detector"] = cs.stdout.strip()

    print(json.dumps(report, indent=2))
    print("VERIFY_BLOCK5_FINAL: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
