"""Permanent lint-hygiene gate over src/ (F3).

Enforces zero unused locals (F841), zero undefined names (F821), and zero
placeholder-less f-strings (F541) across src/ via ruff (pinned in requirements-linux.txt).
"""
from __future__ import annotations

import pathlib
import shutil
import subprocess
import sys

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]


def _run_ruff(target: pathlib.Path) -> subprocess.CompletedProcess[str]:
    ruff_bin = shutil.which("ruff")
    cmd = [ruff_bin] if ruff_bin else [sys.executable, "-m", "ruff"]
    cmd.extend(["check", "--no-cache", "--select", "F841,F821,F541", str(target)])
    return subprocess.run(cmd, capture_output=True, text=True, check=False)


def test_src_zero_unused_locals_undefined_names_and_bare_fstrings() -> None:
    proc = _run_ruff(REPO_ROOT / "src")
    assert proc.returncode == 0, f"ruff F841/F821/F541 failed:\n{proc.stdout}\n{proc.stderr}"


def test_lint_hygiene_detector_catches_seeded_violations(tmp_path: pathlib.Path) -> None:
    bad = tmp_path / "seeded_bad.py"
    bad.write_text(
        "def f():\n"
        "    unused_val = 1\n"
        "    msg = f'no placeholder'\n"
        "    return missing_name + 1\n",
        encoding="utf-8",
    )
    proc = _run_ruff(bad)
    assert proc.returncode != 0
    assert "F841" in proc.stdout
    assert "F541" in proc.stdout
    assert "F821" in proc.stdout
