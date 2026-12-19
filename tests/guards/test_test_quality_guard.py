"""CI Guard Test: Test Quality AST Scanner, Justifications (unjustified=0), and Revert-Mutants (X2)."""
from __future__ import annotations

import pathlib
import sys

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
for _p in (REPO_ROOT, REPO_ROOT / "tools"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import audit_test_quality as atq  # noqa: E402


def test_test_quality_unjustified_zero_and_no_drift() -> None:
    """Every scanner finding must be justified with a non-empty reason; CSV must have zero drift."""
    rows = atq.scan_test_quality()
    just = atq.load_justifications()
    unjustified, stale = atq.check_justifications(rows, just)
    assert unjustified == [], f"Unjustified weak tests found: {unjustified}"
    assert stale == [], f"Stale justifications found: {stale}"
    committed = (REPO_ROOT / "product" / "TEST-QUALITY-AUDIT.csv").read_text(encoding="utf-8")
    assert committed == atq.render_csv(rows), "product/TEST-QUALITY-AUDIT.csv drifted from scan"
    assert len(rows) == len(just)


def test_test_quality_revert_mutant_zero_assert(tmp_path: pathlib.Path) -> None:
    """Revert-mutant: removing an assertion causes the detector to count ZERO_ASSERT."""
    tdir = tmp_path / "tests"
    tdir.mkdir()
    tf = tdir / "test_sample.py"

    tf.write_text("def test_add():\n    assert 1 + 1 == 2\n", encoding="utf-8")
    assert atq.scan_root(tmp_path) == []

    tf.write_text("def test_add():\n    _ = 1 + 1\n", encoding="utf-8")
    mutated_rows = atq.scan_root(tmp_path)
    assert len(mutated_rows) == 1
    assert mutated_rows[0]["kind"] == "ZERO_ASSERT"
    assert mutated_rows[0]["test_name"] == "test_add"


def test_test_quality_revert_mutant_truthiness_only(tmp_path: pathlib.Path) -> None:
    """Revert-mutant: weakening 'assert ok is True' to 'assert ok' triggers TRUTHINESS_ONLY."""
    tdir = tmp_path / "tests"
    tdir.mkdir()
    tf = tdir / "test_truth.py"

    tf.write_text("def test_flag():\n    ok = True\n    assert ok is True\n", encoding="utf-8")
    assert atq.scan_root(tmp_path) == []

    tf.write_text("def test_flag():\n    ok = True\n    assert ok\n", encoding="utf-8")
    mutated_rows = atq.scan_root(tmp_path)
    assert len(mutated_rows) == 1
    assert mutated_rows[0]["kind"] == "TRUTHINESS_ONLY"
    assert mutated_rows[0]["test_name"] == "test_flag"


def test_test_quality_revert_mutant_patch_uut(tmp_path: pathlib.Path) -> None:
    """Revert-mutant: patching a UUT symbol via monkeypatch or mock.patch triggers PATCH_UUT."""
    tdir = tmp_path / "tests"
    tdir.mkdir()
    tf = tdir / "test_patch.py"

    tf.write_text("def test_clean():\n    assert 2 == 2\n", encoding="utf-8")
    assert atq.scan_root(tmp_path) == []

    tf.write_text(
        "def test_mp(monkeypatch):\n"
        "    monkeypatch.setattr('sclass_semantics_v6_0_1.evaluate_release', lambda *a: None)\n"
        "    assert 2 == 2\n",
        encoding="utf-8",
    )
    rows_mp = atq.scan_root(tmp_path)
    assert len(rows_mp) == 1
    assert rows_mp[0]["kind"] == "PATCH_UUT"

    tf.write_text(
        "from unittest.mock import patch\n"
        "def test_mock():\n"
        "    with patch('sclass_semantics_v6_0_1.evaluate_release'):\n"
        "        assert 2 == 2\n",
        encoding="utf-8",
    )
    rows_mock = atq.scan_root(tmp_path)
    assert len(rows_mock) == 1
    assert rows_mock[0]["kind"] == "PATCH_UUT"


def test_test_quality_revert_mutant_unjustified_fails_closed(tmp_path: pathlib.Path) -> None:
    """Revert-mutant: an unjustified finding fails check_justifications (unjustified=1)."""
    tdir = tmp_path / "tests"
    tdir.mkdir()
    tf = tdir / "test_unjust.py"
    tf.write_text("def test_missing_assert():\n    x = 1\n", encoding="utf-8")
    rows = atq.scan_root(tmp_path)
    unjustified, stale = atq.check_justifications(rows, {})
    assert len(unjustified) == 1
    assert unjustified[0]["test_name"] == "test_missing_assert"
    assert stale == []
