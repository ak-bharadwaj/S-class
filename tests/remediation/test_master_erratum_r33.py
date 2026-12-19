"""Regression tests for PR-K0 Master Product Design Erratum (R33): SD-01..SD-10, D1-D3, M1-M3."""
from __future__ import annotations

import hashlib
import json
import pathlib
import subprocess
import sys

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
MASTER_PATH = REPO_ROOT / "docs" / "design" / "S-CLASS-v6.0.2-MASTER-PRODUCT-DESIGN.md"

for _p in (str(REPO_ROOT / "src"), str(REPO_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from sclass.product.registry import list_musts  # noqa: E402
from tools.chk_ledger_words import check_master_ledger_words  # noqa: E402


def _master_lines() -> list[str]:
    return MASTER_PATH.read_text(encoding="utf-8").splitlines()


def test_k0_chk_ledger_words_passes() -> None:
    ok, report = check_master_ledger_words(MASTER_PATH)
    assert ok is True, f"chk_ledger_words failed: {report}"
    assert report["markers"] == 64
    assert report["ledger_rows"] == 64
    assert report["mismatches"] == []
    assert report["over_limit"] == []
    assert report["ceilings"]["2.7"] == 1320


def test_k0_sd01_to_sd10_and_mechanical_errata_resolved() -> None:
    lines = _master_lines()
    assert len(lines) == 13208

    # SD-01: L376 includes both tautology (MISSING[PD-F1-004]) and contradiction (MISSING[PD-CH2-020])
    assert "MISSING[PD-F1-004]" in lines[375]
    assert "MISSING[PD-CH2-020]" in lines[375]

    # D3: L539 references MISSING[PD-F4-002], not MISSING[PD-F4-001]
    assert "MISSING[PD-F4-002]" in lines[538]
    assert "MISSING[PD-F4-001]" not in lines[538]

    # SD-02: L585 clarifies cross-delegation to PD-F1-003 and PD-F4-002
    assert "PD-F4-003" in lines[584]
    assert "MISSING[PD-F1-003]" not in lines[584]
    assert "PD-F1-003" in lines[584]

    # D1 + M3/SD-08: L1814 excludes retired 019 and cites F3 for PD-F3-001
    assert "`PD-CH2-013`–`018`" in lines[1813]
    assert "`PD-CH2-020`–`026`" in lines[1813]
    assert "`PD-F3-001` is defined only in F3." in lines[1813]

    # SD-03: L1845 attributes F6 cross-owner coverage without F6-T2 claim inside P3
    assert "F6-T2" not in lines[1844]
    assert "PD-F6-001" in lines[1844]

    # SD-04: CH2-T47 (L10314) aligns with L1999 (PD-CH2-047)
    assert "PD-CH2-047" in lines[1998]
    assert "expected_gate_output: MISSING[PD-CH2-047]" in lines[10313]

    # SD-05: L2003 attributes P6/P7 fixtures to their owner sections cleanly
    assert "CH2-T48" in lines[2002]
    assert "owned by §2.12/§2.13/§4.3" in lines[2002]

    # SD-06: L2074 states explicit cross-delegation for PD-CH2-039 while preserving MISSING[PD-F7-006]
    assert "PD-CH2-039" in lines[2073]
    assert "explicit cross-MUST delegation to F7" in lines[2073]
    assert "MISSING[PD-F7-006]" in lines[2073]

    # SD-07: L121 includes T32b matching L10187
    assert "T32b" in lines[120]
    assert "CH2-T32b" in lines[10186]

    # M1: L3207 cites F7-T3 instead of F7-T2
    assert lines[3206].rstrip().endswith("| F7-T3 |")

    # SD-09: L3212/L3214/L3215 map to distinct negative fixtures F3-T1 / CH4-T10 / CH4-T12
    assert lines[3211].rstrip().endswith("| F3-T1 |")
    assert lines[3213].rstrip().endswith("| CH4-T10 |")
    assert lines[3214].rstrip().endswith("| CH4-T12 |")

    # D2: L3470 matches reserved ranges at L95
    assert "001, 003, 004, 011, 013, 015 and 017 are retired duplicates." in lines[3469]

    # SD-10: E2 PD-CH8-008 (L8866) & PD-CH10-013 (L8880) replace boilerplate
    assert "Repeat an unevidenced agent assertion" not in lines[8865]
    assert "Repeat an unevidenced agent assertion" not in lines[8879]
    assert "launch_receipt_digest absent" in lines[8865]
    assert "owner field omitted" in lines[8879]


def test_k0_master_pin_and_195_must_ids_intact() -> None:
    must_ids = [e.must_id for e in list_musts()]
    assert len(must_ids) == 195
    # Verify chk_ledger_words CLI exits 0
    proc = subprocess.run(
        [sys.executable, str(REPO_ROOT / "tools" / "chk_ledger_words.py")],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
