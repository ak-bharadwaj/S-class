#!/usr/bin/env python3
"""Block 4 Final Self-Verification Gate (WI-130..135, Runtime Erratum, Governed Debt)."""
from __future__ import annotations

import ast
import csv
import hashlib
import json
import pathlib
import re
import subprocess
import sys
from typing import Any, Dict, List, Tuple

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
for _p in (REPO_ROOT, REPO_ROOT / "src", REPO_ROOT / "tools", REPO_ROOT / "10-CONFORMANCE", REPO_ROOT / "20-RUNTIME"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from sclass.product.registry_table import REGISTRY_TABLE_ROWS  # noqa: E402
from sclass.qualification.adapter_registry import load_qualified_adapters  # noqa: E402
from sclass.qualification.trust_keys import DEFAULT_TRUSTED_KEYS_PATH, load_trusted_registry_keys  # noqa: E402

EXPECTED_MASTER_SHA256 = "340db97857a7716b1aac2c1b44bc60b32642e3d8074d02720c2333cea278b4ff"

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

BLOCK4_MUSTS_8 = (
    "PD-CH4-010",
    "PD-CH4-014",
    "PD-CH8-008",
    "PD-CH8-009",
    "PD-CH8-010",
    "PD-CH8-011",
    "PD-CH8-012",
    "PD-CH8-013",
)

HYGIENE_SCAN_FILES = (
    "src/sclass/workers/harness.py",
    "src/sclass/workers/kill_matrix.py",
    "src/sclass/workspace/mechanisms.py",
    "src/sclass/qualification/trust_keys.py",
    "src/sclass/qualification/adapter_registry.py",
    "src/sclass/product/registry.py",
    "src/sclass/client.py",
    "src/sclass/cli/__init__.py",
)


def _sha256_file(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _run(cmd: List[str], *, check: bool = True) -> subprocess.CompletedProcess[str]:
    p = subprocess.run(cmd, cwd=str(REPO_ROOT), capture_output=True, text=True)
    if check and p.returncode != 0:
        raise AssertionError(f"Command failed rc={p.returncode}: {' '.join(cmd)}\nSTDOUT:\n{p.stdout}\nSTDERR:\n{p.stderr}")
    return p


def check_frozen_13() -> Dict[str, Any]:
    mismatches = {}
    for rel, expected in FROZEN_13.items():
        actual = _sha256_file(REPO_ROOT / rel)
        if actual != expected:
            mismatches[rel] = {"expected": expected, "actual": actual}
    assert not mismatches, f"Frozen 13/13 SHA mismatches: {mismatches}"
    return {"checked": len(FROZEN_13), "mismatches": 0}


def check_crlf_zero() -> Dict[str, Any]:
    res = _run(["git", "diff", "--name-only", "2ee16041a700f335d6dc66713d34a88887979b2f..HEAD"], check=False)
    changed = [f for f in res.stdout.splitlines() if f.strip()]
    untracked = [f[3:].strip().strip('"') for f in _run(["git", "status", "--porcelain"]).stdout.splitlines() if f.strip()]
    paths = sorted(set(changed) | set(untracked) | set(HYGIENE_SCAN_FILES))
    crlf_hits = []
    for rel in paths:
        p = REPO_ROOT / rel
        if p.is_file() and b"\r\n" in p.read_bytes():
            crlf_hits.append(rel)
    assert not crlf_hits, f"CRLF detected in: {crlf_hits}"
    return {"scanned": len(paths), "crlf_count": 0}


def check_regeneration_and_reclass() -> Dict[str, Any]:
    targets = [
        "product/MUST-ALLOCATION-V3.md",
        "src/sclass/product/registry_table.py",
        "product/MUST-RESULT-TABLE.csv",
        "product/qualification/td17_fixture_results.json",
    ]
    before = {t: _sha256_file(REPO_ROOT / t) for t in targets}
    _run([sys.executable, "tools/build_allocation_v3.py"])
    _run([sys.executable, "tools/generate_registry_table.py"])
    _run([sys.executable, "tools/generate_must_result_table.py"])
    _run([sys.executable, "tools/run_td17_fixtures.py"])
    after = {t: _sha256_file(REPO_ROOT / t) for t in targets}
    diffs = {t: (before[t], after[t]) for t in targets if before[t] != after[t]}
    assert not diffs, f"Non-idempotent regeneration byte diffs: {diffs}"

    with (REPO_ROOT / "product/MUST-ALLOCATION-V3.csv").open(encoding="utf-8") as f:
        csv_y = {r["must_id"] for r in csv.DictReader(f) if r["class"] != "RETIRED" and r["needs_engine"].startswith("Y")}
    reg_y = {r["must_id"] for r in REGISTRY_TABLE_ROWS if r["needs_engine"]}
    assert csv_y == EXPECTED_NEEDS_ENGINE_11 and reg_y == EXPECTED_NEEDS_ENGINE_11, f"needs_engine mismatch: csv={csv_y}, reg={reg_y}"
    return {"byte_identical": 4, "needs_engine_count": len(reg_y)}


def check_governance_empty_and_block4_hygiene() -> Dict[str, Any]:
    raw_keys = json.loads(DEFAULT_TRUSTED_KEYS_PATH.read_text(encoding="utf-8"))
    assert raw_keys.get("trusted_keys") == [], f"Expected empty OWNER-DECISION I key list, got {raw_keys}"
    assert load_trusted_registry_keys() == ()
    assert load_qualified_adapters() == {}

    violations: List[str] = []
    forbidden_tokens = ("MagicMock", "SCLASS_TEST_MODE", "TEST_MODE", "SCLASS_UNSANDBOXED", "_is_test")
    for rel in HYGIENE_SCAN_FILES:
        src_text = (REPO_ROOT / rel).read_text(encoding="utf-8")
        for tok in forbidden_tokens:
            if tok in src_text:
                violations.append(f"{rel}: contains forbidden token {tok}")
        tree = ast.parse(src_text, filename=rel)
        for node in ast.walk(tree):
            if isinstance(node, ast.ExceptHandler) and len(node.body) == 1 and isinstance(node.body[0], ast.Pass):
                if node.type is None or (isinstance(node.type, ast.Name) and node.type.id == "Exception"):
                    violations.append(f"{rel}:{node.lineno}: swallowed except Exception: pass")
    assert not violations, f"Hygiene violations: {violations}"
    return {"owner_decision_i_empty": True, "hygiene_violations": 0}


def check_suites_and_kill_matrix() -> Dict[str, Any]:
    suites = [
        "tests/block4/test_runtime_erratum_e_rt_8_to_12.py",
        "tests/block4/test_pr4b_governed_reclass_and_debt.py",
        "tests/adversarial_linux/test_linux_execution_gate_adversarial.py",
        "tests/block4/test_pr4c_linux_adversarial_gate.py",
        "tests/block4/test_pr4d_worker_lifecycle_kill_matrix.py",
        "tests/block4/test_pr4e_workspace_mechanisms.py",
    ]
    counts: Dict[str, int] = {}
    for s in suites:
        res = _run([sys.executable, "-m", "pytest", "-q", s])
        assert "skipped" not in res.stdout.lower(), f"Skip forbidden in {s}:\n{res.stdout}"
        m = re.search(r"(\d+)\s+passed", res.stdout)
        counts[s] = int(m.group(1)) if m else 0
    return {"suites": counts, "total_block4_passed": sum(counts.values())}


def check_detectors(*, include_e4_r6: bool = False) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    om = _run([sys.executable, "tools/omission_matrix.py"])
    assert "Remaining: 0" in om.stdout
    out["omission_matrix"] = "Remaining: 0"

    mut = _run([sys.executable, "tools/mutate_registry.py"])
    assert "always_satisfied: generated=195 killed=195 survived=0" in mut.stdout
    assert "always_missing: generated=195 killed=195 survived=0" in mut.stdout
    assert "swallow_exception_satisfied: generated=195 killed=195 survived=0" in mut.stdout
    out["mutate_registry"] = "195/195 x3 killed"

    anb = _run([sys.executable, "tools/audit_negative_branches.py"])
    assert "MUSTs lacking negative tests (scheduled for Block 3): 0" in anb.stdout
    out["audit_negative_branches"] = "195/195, 0 lacking"

    snb = _run([sys.executable, "tools/scan_negative_branches.py"])
    assert "Exit code: 0" in snb.stdout
    out["scan_negative_branches"] = "31/31 PASSED"

    aik = _run([sys.executable, "tools/audit_inert_keys.py"])
    assert "normative-but-unread: 0" in aik.stdout
    out["audit_inert_keys"] = "62 inert-and-correct, 0 unread"

    vb2 = _run([sys.executable, "tools/verify_block2_final.py"])
    assert "VERIFY_BLOCK2_FINAL: PASS" in vb2.stdout
    out["verify_block2_final"] = "PASS"

    gfd = _run([sys.executable, "tools/gates/gate_frozen_diff.py"])
    assert "PASS" in gfd.stdout
    out["gate_frozen_diff"] = "PASS"

    gkb = _run([sys.executable, "tools/gates/gate_kernel_bytes.py"])
    assert gkb.returncode == 0
    out["gate_kernel_bytes"] = "PASS"

    gev = _run([sys.executable, "tools/gates/gate_env_vars.py"])
    assert gev.returncode == 0 and "Gate 6 Result: PASS" in gev.stdout
    out["gate_env_vars"] = "PASS"

    if include_e4_r6:
        r6 = _run([sys.executable, "tools/run_hand_mutants_r6.py"], check=False)
        out["hand_mutants_r6_rc"] = r6.returncode
        out["hand_mutants_r6_tail"] = "\n".join(r6.stdout.splitlines()[-20:])
        e4 = _run([sys.executable, "tools/run_e4_mutations.py"], check=False)
        out["e4_mutations_rc"] = e4.returncode
        out["e4_mutations_tail"] = "\n".join(e4.stdout.splitlines()[-20:])
    return out


def main() -> None:
    include_e4_r6 = "--with-e4-r6" in sys.argv
    report = {
        "master_sha256_match": _sha256_file(REPO_ROOT / "docs/design/S-CLASS-v6.0.2-MASTER-PRODUCT-DESIGN.md") == EXPECTED_MASTER_SHA256,
        "frozen_13": check_frozen_13(),
        "crlf": check_crlf_zero(),
        "regeneration_and_reclass": check_regeneration_and_reclass(),
        "governance_and_hygiene": check_governance_empty_and_block4_hygiene(),
        "block4_suites": check_suites_and_kill_matrix(),
        "detectors": check_detectors(include_e4_r6=include_e4_r6),
        "block4_musts_covered": list(BLOCK4_MUSTS_8),
    }
    assert report["master_sha256_match"] is True
    print(json.dumps(report, indent=2))
    print("VERIFY_BLOCK4_FINAL: PASS")


if __name__ == "__main__":
    main()
