"""W24 Hand Mutants Runner (M03, M05 + 12 deterministic seed-20261125 mutants on scratch copy)."""
from __future__ import annotations

import os
import pathlib
import random
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
SEED = 20261125


@dataclass(frozen=True)
class HandMutant:
    mutant_id: str
    rel_path: str
    test_targets: Tuple[str, ...]
    description: str
    target: str
    replacement: str
    is_block2_file: bool


M03_M05: List[HandMutant] = [
    HandMutant(
        "M03",
        "src/sclass/product/architecture_governance.py",
        ("tests/product/test_architecture_governance.py", "tests/block2/test_hand_mutant_guards.py"),
        "Drop asserts_authority_over_target check in PD-CH1-006",
        'if source_namespace != target_namespace and evidence.get("asserts_authority_over_target", False):',
        "if False:",
        is_block2_file=True,
    ),
    HandMutant(
        "M05",
        "src/sclass/product/f4_lane_selection.py",
        ("tests/product/test_f4_lane_selection.py", "tests/block2/test_hand_mutant_guards.py"),
        "Invert p_val > max_dim_val -> p_val < max_dim_val in compute_lane",
        "        if p_val > max_dim_val:\n            max_dim_val = p_val",
        "        if p_val < max_dim_val:\n            max_dim_val = p_val",
        is_block2_file=True,
    ),
]


NEW_12_MUTANTS: List[HandMutant] = [
    HandMutant(
        "R6-M01",
        "src/sclass/product/trust_model.py",
        ("tests/product/test_trust_model.py", "tests/block2/test_hand_mutant_guards.py"),
        "Bypass check_record_source callable check in evaluate_claim",
        'if not (hasattr(check_record_source, "get_check_records") and callable(getattr(check_record_source, "get_check_records"))):',
        "if False:",
        is_block2_file=True,
    ),
    HandMutant(
        "R6-M02",
        "src/sclass/product/adapter_diff_spec_anchors.py",
        ("tests/product/test_adapter_diff_spec_anchors.py", "tests/block2/test_hand_mutant_guards.py"),
        "Bypass VALID_THRESHOLD_UNITS check in PD-CH3-017",
        "if threshold_unit.strip().lower() not in VALID_THRESHOLD_UNITS:",
        "if False:",
        is_block2_file=False,
    ),
    HandMutant(
        "R6-M03",
        "src/sclass/product/lifecycle_p0a.py",
        ("tests/product/test_lifecycle_p0a.py", "tests/block2/test_hand_mutant_guards.py"),
        "Bypass downstream_invalidated check in evaluate_pd_ch2_055",
        'if payload.get("downstream_invalidated") is not True:',
        "if False:",
        is_block2_file=True,
    ),
    HandMutant(
        "R6-M04",
        "src/sclass/product/performance_claims.py",
        ("tests/product/test_performance_claims.py", "tests/block2/test_hand_mutant_guards.py"),
        "Bypass min_samples_p99 < 1 validation in PerformancePolicy.__post_init__",
        "if self.min_samples_p99 < 1:",
        "if False:",
        is_block2_file=False,
    ),
    HandMutant(
        "R6-M05",
        "src/sclass/product/architecture_governance.py",
        ("tests/product/test_architecture_governance.py", "tests/block2/test_hand_mutant_guards.py"),
        "Bypass owns_ide_semantics check in PD-CH1-001",
        "if owns_ide_semantics is not False:",
        "if False:",
        is_block2_file=True,
    ),
    HandMutant(
        "R6-M06",
        "src/sclass/product/lifecycle_p3b.py",
        ("tests/product/test_lifecycle_p3b.py", "tests/block2/test_hand_mutant_guards.py"),
        "Bypass data flow contract field check in evaluate_pd_ch2_023",
        """if not (
            _is_nonempty_str(src)
            and _is_nonempty_str(dst)
            and _is_nonempty_str(contract)
            and _is_nonempty_str(transform)
        ):""",
        "if False:",
        is_block2_file=False,
    ),
    HandMutant(
        "R6-M07",
        "src/sclass/product/lifecycle_phase_admission.py",
        ("tests/product/test_lifecycle_phase_admission.py", "tests/block2/test_hand_mutant_guards.py"),
        "Bypass expected_objective_revision mismatch check in PD-CH3-001",
        "if str(objective_revision) != str(expected_objective_revision):",
        "if False:",
        is_block2_file=False,
    ),
    HandMutant(
        "R6-M08",
        "src/sclass/product/stratum_sampling_compatibility.py",
        ("tests/product/test_stratum_sampling_compatibility.py", "tests/block2/test_hand_mutant_guards.py"),
        "Bypass missing evidence/unverified check in PD-CH10-008",
        "if not has_evidence and not is_unverified:",
        "if False:",
        is_block2_file=False,
    ),
    HandMutant(
        "R6-M09",
        "src/sclass/product/claim_ledger.py",
        ("tests/product/test_claim_ledger.py", "tests/block2/test_hand_mutant_guards.py"),
        "Bypass empty evidence_refs check in evaluate_pd_f7_002 (BEHAVIORAL)",
        '                detail="Behavioral claim requires a caller-injected KernelEvidenceResolver; non-empty evidence_refs is not proof",\n            )\n        if not evidence_refs:',
        '                detail="Behavioral claim requires a caller-injected KernelEvidenceResolver; non-empty evidence_refs is not proof",\n            )\n        if False:',
        is_block2_file=False,
    ),
    HandMutant(
        "R6-M10",
        "src/sclass/product/architecture_governance.py",
        ("tests/product/test_architecture_governance.py", "tests/block2/test_hand_mutant_guards.py"),
        "Bypass cross_namespace_redefinition check in PD-CH1-006",
        "if cross_namespace_redefinition:",
        "if False:",
        is_block2_file=True,
    ),
    HandMutant(
        "R6-M11",
        "src/sclass/product/trust_model.py",
        ("tests/product/test_trust_model.py", "tests/block2/test_hand_mutant_guards.py"),
        "Bypass approval_forwarding_tool_available check in confirmation spec",
        'if spec.get("approval_forwarding_tool_available") is True:',
        "if False:",
        is_block2_file=True,
    ),
    HandMutant(
        "R6-M12",
        "src/sclass/product/wire_session_consequential_gate.py",
        ("tests/product/test_wire_session_consequential_gate.py", "tests/block2/test_hand_mutant_guards.py"),
        "Bypass empty session_bindings check in PD-CH7-012",
        "if not session_bindings:",
        "if False:",
        is_block2_file=False,
    ),
]


@dataclass(frozen=True)
class MutantRunResult:
    """Structured outcome of a single hand-mutant evaluation."""

    mutant_id: str
    rel_path: str
    status: str
    rc: int
    passed: int
    failed: int
    baseline_rc: int
    baseline_passed: int
    baseline_failed: int
    detail: str = ""


_RE_PASSED = re.compile(r"(\d+)\s+passed\b")
_RE_FAILED = re.compile(r"(\d+)\s+failed\b")
_RE_ERRORS = re.compile(r"(\d+)\s+errors?\b")


def _parse_pytest_counts(output: str) -> Tuple[int, int, int]:
    """Extract (passed, failed, errors) counts from the pytest summary line."""
    # Prefer the final pytest summary line so assertion messages like "0 errors" cannot corrupt counts.
    summary = ""
    for line in reversed(output.splitlines()):
        stripped = line.strip()
        if not stripped:
            continue
        if (
            (_RE_PASSED.search(stripped) or _RE_FAILED.search(stripped) or _RE_ERRORS.search(stripped))
            and re.search(r"\bin\s+\d+(?:\.\d+)?s\b", stripped)
        ):
            summary = stripped
            break
    target = summary or output
    passed_m = _RE_PASSED.search(target)
    failed_m = _RE_FAILED.search(target)
    errors_m = _RE_ERRORS.search(target)
    passed = int(passed_m.group(1)) if passed_m else 0
    failed = int(failed_m.group(1)) if failed_m else 0
    errors = int(errors_m.group(1)) if errors_m else 0
    return passed, failed, errors


def classify_mutated_run(rc: int, passed: int, failed: int, errors: int = 0) -> str:
    """Classify a mutated pytest run; only genuine test failures (rc==1, failed>0, errors==0) count as KILLED."""
    if rc == 1 and failed > 0 and errors == 0:
        return "KILLED"
    if rc == 0 and passed > 0 and failed == 0 and errors == 0:
        return "SURVIVED"
    return "INVALID"


def _scratch_env(scratch: pathlib.Path) -> Dict[str, str]:
    """Build deterministic subprocess environment for running pytest inside a scratch repo."""
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONPATH"] = os.pathsep.join([
        str(scratch),
        str(scratch / "src"),
        str(scratch / "10-CONFORMANCE"),
        str(scratch / "20-RUNTIME"),
    ])
    return env


def _make_scratch_repo(tmp_dir: pathlib.Path) -> pathlib.Path:
    scratch = tmp_dir / "repo"
    scratch.mkdir(parents=True, exist_ok=True)
    for sub in (
        "src",
        "tests",
        "tools",
        "00-SPEC",
        "10-CONFORMANCE",
        "20-RUNTIME",
        "product",
        "packs",
        "docs",
        "governance",
        "delivery-1-03",
        "delivery-1-04",
    ):
        src_sub = REPO_ROOT / sub
        if src_sub.exists():
            shutil.copytree(src_sub, scratch / sub, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    for fname in ("pyproject.toml", "conftest.py", "sitecustomize.py", "README.md", "PRODUCT-STRUCTURE.md", "sclass.config.json", "policies.json"):
        fsrc = REPO_ROOT / fname
        if fsrc.exists():
            shutil.copy2(fsrc, scratch / fname)
    return scratch


def _run_pytest_targets(scratch: pathlib.Path, test_targets: Tuple[str, ...]) -> Tuple[int, int, int, int, str]:
    """Run pytest on test_targets in scratch and return (rc, passed, failed, errors, tail_output)."""
    try:
        proc = subprocess.run(
            [sys.executable, "-B", "-m", "pytest", *test_targets, "-q", "--no-header", "--tb=no"],
            cwd=str(scratch),
            env=_scratch_env(scratch),
            capture_output=True,
            text=True,
            timeout=60,
        )
    except subprocess.TimeoutExpired as exc:
        return -1, 0, 0, 1, f"timeout after {exc.timeout}s"
    combined = f"{proc.stdout or ''}\n{proc.stderr or ''}".strip()
    passed, failed, errors = _parse_pytest_counts(combined)
    tail = combined.splitlines()[-1] if combined else ""
    return proc.returncode, passed, failed, errors, tail


def run_baseline_on_scratch(
    scratch: pathlib.Path, test_targets: Tuple[str, ...]
) -> Tuple[bool, int, int, int, str]:
    """Verify every target exists and passes unmutated (rc==0, passed>0, failed==0, errors==0)."""
    if not test_targets:
        return False, -1, 0, 0, "empty test_targets"
    missing = [t for t in test_targets if not (scratch / t).exists()]
    if missing:
        return False, -1, 0, 0, f"missing target(s): {', '.join(missing)}"
    rc, passed, failed, errors, tail = _run_pytest_targets(scratch, test_targets)
    ok = rc == 0 and passed > 0 and failed == 0 and errors == 0
    detail = "" if ok else f"unmutated baseline failed rc={rc} ({passed}p/{failed}f/{errors}e): {tail}"
    return ok, rc, passed, failed, detail


def run_mutant_on_scratch(
    scratch: pathlib.Path,
    m: HandMutant,
    baseline_cache: Optional[Dict[Tuple[str, ...], Tuple[bool, int, int, int, str]]] = None,
) -> MutantRunResult:
    """Validate targets and baseline, apply mutation, and classify pytest exit cleanly."""
    if not m.test_targets:
        return MutantRunResult(m.mutant_id, m.rel_path, "INVALID", -1, 0, 0, -1, 0, 0, "empty test_targets")
    missing = [t for t in m.test_targets if not (scratch / t).exists()]
    if missing:
        return MutantRunResult(
            m.mutant_id,
            m.rel_path,
            "INVALID",
            -1,
            0,
            0,
            -1,
            0,
            0,
            f"missing target(s): {', '.join(missing)}",
        )

    fpath = scratch / m.rel_path
    if not fpath.exists():
        return MutantRunResult(m.mutant_id, m.rel_path, "INVALID", -1, 0, 0, -1, 0, 0, f"missing file: {m.rel_path}")
    orig_text = fpath.read_text(encoding="utf-8")
    cnt = orig_text.count(m.target)
    if cnt != 1:
        return MutantRunResult(m.mutant_id, m.rel_path, "INVALID", -1, 0, 0, -1, 0, 0, f"target count={cnt}")

    if baseline_cache is not None and m.test_targets in baseline_cache:
        base_ok, base_rc, base_p, base_f, base_detail = baseline_cache[m.test_targets]
    else:
        base_ok, base_rc, base_p, base_f, base_detail = run_baseline_on_scratch(scratch, m.test_targets)
        if baseline_cache is not None:
            baseline_cache[m.test_targets] = (base_ok, base_rc, base_p, base_f, base_detail)

    if not base_ok:
        return MutantRunResult(
            m.mutant_id,
            m.rel_path,
            "INVALID_BASELINE",
            base_rc,
            base_p,
            base_f,
            base_rc,
            base_p,
            base_f,
            base_detail,
        )

    mutated = orig_text.replace(m.target, m.replacement, 1)
    try:
        fpath.write_text(mutated, encoding="utf-8")
        rc, passed, failed, errors, tail = _run_pytest_targets(scratch, m.test_targets)
        status = classify_mutated_run(rc, passed, failed, errors)
        detail = "" if status in ("KILLED", "SURVIVED") else f"non-failure exit rc={rc} ({passed}p/{failed}f/{errors}e): {tail}"
        return MutantRunResult(
            m.mutant_id,
            m.rel_path,
            status,
            rc,
            passed,
            failed,
            base_rc,
            base_p,
            base_f,
            detail,
        )
    finally:
        fpath.write_text(orig_text, encoding="utf-8")


def main() -> int:
    # Touch RNG with SEED for reproducible audit attribution
    rng = random.Random(SEED)
    _ = rng.random()

    only_m03_m05 = "--m03-m05-only" in sys.argv
    mutants = M03_M05 if only_m03_m05 else (M03_M05 + NEW_12_MUTANTS)

    print(f"=== W24 SCRATCH-COPY HAND MUTANTS (seed={SEED}) ===")
    survivors: List[HandMutant] = []
    invalid_results: List[MutantRunResult] = []
    invalid_baselines: List[MutantRunResult] = []
    killed_count = 0
    baseline_cache: Dict[Tuple[str, ...], Tuple[bool, int, int, int, str]] = {}
    with tempfile.TemporaryDirectory() as td:
        scratch = _make_scratch_repo(pathlib.Path(td))
        for m in mutants:
            r = run_mutant_on_scratch(scratch, m, baseline_cache=baseline_cache)
            owner = "Block 2 (FIX NOW)" if m.is_block2_file else "TD-19 (Block 6)"
            counts = f"rc={r.rc} ({r.passed}p/{r.failed}f) base={r.baseline_rc}({r.baseline_passed}p/{r.baseline_failed}f)"
            extra = f" | {r.detail}" if r.detail else ""
            print(f"  {r.mutant_id:<7} | {r.rel_path:<52} | {r.status:<16} | {counts:<28} | {owner} | {m.description}{extra}")
            if r.status == "KILLED":
                killed_count += 1
            elif r.status == "SURVIVED":
                survivors.append(m)
            elif r.status == "INVALID_BASELINE":
                invalid_baselines.append(r)
            else:
                invalid_results.append(r)

    b2_surv = [s for s in survivors if s.is_block2_file]
    td19_surv = [s for s in survivors if not s.is_block2_file]
    print(
        f"\nSummary: Total={len(mutants)} | Killed={killed_count} | "
        f"Survived={len(survivors)} (Block2={len(b2_surv)}, TD-19={len(td19_surv)}) | "
        f"Invalid={len(invalid_results)} | InvalidBaseline={len(invalid_baselines)}"
    )
    if invalid_results or invalid_baselines or b2_surv:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
