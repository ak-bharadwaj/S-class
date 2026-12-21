"""Soundness unit tests for tools/run_hand_mutants_r6.py (M1)."""
from __future__ import annotations

import pathlib
import sys

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
for _p in (REPO_ROOT, REPO_ROOT / "tools"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import run_hand_mutants_r6 as rhm  # noqa: E402


def test_hand_mutant_missing_target_is_invalid_not_killed(tmp_path: pathlib.Path) -> None:
    """Missing test target paths must return INVALID (never KILLED)."""
    src_file = tmp_path / "src" / "dummy_mod.py"
    src_file.parent.mkdir(parents=True, exist_ok=True)
    src_file.write_text("def ok() -> bool:\n    if True:\n        return True\n    return False\n", encoding="utf-8")

    mutant = rhm.HandMutant(
        mutant_id="TEST-MISSING",
        rel_path="src/dummy_mod.py",
        test_targets=("tests/nonexistent_target_m1.py",),
        description="Missing target check",
        target="if True:",
        replacement="if False:",
        is_block2_file=False,
    )
    res = rhm.run_mutant_on_scratch(tmp_path, mutant)
    assert res.status == "INVALID"
    assert res.status != "KILLED"
    assert "missing" in res.detail


def test_hand_mutant_collection_error_rc2_and_no_tests_rc5_are_invalid_baseline(tmp_path: pathlib.Path) -> None:
    """Collection errors (rc=2) and empty test sets (rc=5) yield INVALID_BASELINE, never KILLED."""
    src_file = tmp_path / "src" / "dummy_mod.py"
    src_file.parent.mkdir(parents=True, exist_ok=True)
    src_file.write_text("def ok() -> bool:\n    if True:\n        return True\n    return False\n", encoding="utf-8")

    tests_dir = tmp_path / "tests"
    tests_dir.mkdir(parents=True, exist_ok=True)
    broken_test = tests_dir / "test_syntax_err_m1.py"
    broken_test.write_text("def broken(:\n    pass\n", encoding="utf-8")
    empty_test = tests_dir / "test_empty_m1.py"
    empty_test.write_text("# intentionally no tests\n", encoding="utf-8")

    m_rc2 = rhm.HandMutant(
        mutant_id="TEST-RC2",
        rel_path="src/dummy_mod.py",
        test_targets=("tests/test_syntax_err_m1.py",),
        description="Syntax error baseline",
        target="if True:",
        replacement="if False:",
        is_block2_file=False,
    )
    res_rc2 = rhm.run_mutant_on_scratch(tmp_path, m_rc2)
    assert res_rc2.status == "INVALID_BASELINE"
    assert res_rc2.baseline_rc == 2
    assert res_rc2.status != "KILLED"

    m_rc5 = rhm.HandMutant(
        mutant_id="TEST-RC5",
        rel_path="src/dummy_mod.py",
        test_targets=("tests/test_empty_m1.py",),
        description="Empty test suite baseline",
        target="if True:",
        replacement="if False:",
        is_block2_file=False,
    )
    res_rc5 = rhm.run_mutant_on_scratch(tmp_path, m_rc5)
    assert res_rc5.status == "INVALID_BASELINE"
    assert res_rc5.baseline_rc == 5
    assert res_rc5.status != "KILLED"


def test_classify_mutated_run_rejects_non_failure_exit_codes() -> None:
    """Only rc==1 with failed>0 and errors==0 is KILLED; rc 2/5/other become INVALID."""
    assert rhm.classify_mutated_run(1, 5, 1, 0) == "KILLED"
    assert rhm.classify_mutated_run(0, 5, 0, 0) == "SURVIVED"
    assert rhm.classify_mutated_run(2, 0, 0, 1) == "INVALID"
    assert rhm.classify_mutated_run(5, 0, 0, 0) == "INVALID"
    assert rhm.classify_mutated_run(1, 0, 0, 0) == "INVALID"
    assert rhm.classify_mutated_run(1, 3, 0, 1) == "INVALID"
    assert rhm.classify_mutated_run(0, 0, 0, 0) == "INVALID"


def test_parse_pytest_counts_ignores_error_text_in_assertion_output() -> None:
    """Assertion lines containing '1 error' must not corrupt summary counts into INVALID."""
    noisy = (
        "FAILED tests/block5/test_zero_digest_guard.py::test_x - AssertionError: got 1 error and 2 passed\n"
        "1 failed, 1 passed in 0.42s\n"
    )
    passed, failed, errors = rhm._parse_pytest_counts(noisy)
    assert (passed, failed, errors) == (1, 1, 0)
    assert rhm.classify_mutated_run(1, passed, failed, errors) == "KILLED"
