"""Read-only structural check for docs/block6/ACCEPTANCE-MATRIX.md (zero mocks)."""
from __future__ import annotations

import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[2]
MATRIX = ROOT / "docs" / "block6" / "ACCEPTANCE-MATRIX.md"

_EXPECTED_R34 = [f"R34-{i:02d}" for i in range(1, 12)]
_EXPECTED_WIS = ["WI-200", "WI-210", "WI-220", "WI-230", "WI-240", "WI-250", "WI-290"]
_EXPECTED_BLOCKS = ["**B0**", "**B1**", "**B2**", "**B3**", "**B4**", "**B5**", "**B5R**"]
_EXPECTED_MUSTS = [
    "PD-CH2-013",
    "PD-CH2-020",
    "PD-CH2-024",
    "PD-CH2-033",
    "PD-CH2-040",
    "PD-CH2-042",
    "PD-CH2-045",
    "PD-CH2-050",
    "PD-CH2-053",
    "PD-CH2-054",
    "PD-CH2-056",
    "PD-F1-004",
    "PD-F7-003",
    "PD-F7-006",
    "PD-CH4-002",
    "PD-CH2-018",
    "PD-CH2-029",
    "PD-CH2-036",
    "PD-CH2-047",
    "PD-CH2-057",
]


def test_acceptance_matrix_contains_all_required_ids_and_lf_endings() -> None:
    raw = MATRIX.read_bytes()
    assert b"\r\n" not in raw, "ACCEPTANCE-MATRIX.md must use LF line endings"
    text = raw.decode("utf-8")

    missing_r34 = [rid for rid in _EXPECTED_R34 if f"`{rid}`" not in text]
    assert missing_r34 == [], f"Missing R34 rows: {missing_r34}"

    missing_wis = [wi for wi in _EXPECTED_WIS if f"**{wi}**" not in text]
    assert missing_wis == [], f"Missing WI rows: {missing_wis}"

    missing_blocks = [blk for blk in _EXPECTED_BLOCKS if blk not in text]
    assert missing_blocks == [], f"Missing block integration rows: {missing_blocks}"

    missing_musts = [mid for mid in _EXPECTED_MUSTS if f"`{mid}`" not in text]
    assert missing_musts == [], f"Missing chosen MUST rows: {missing_musts}"


def test_acceptance_matrix_stop_defects_include_options() -> None:
    text = MATRIX.read_text(encoding="utf-8")
    sections = re.split(r"\n- \*\*`SD-(\d+)`", text)
    # sections[0] is preamble; pairs (num, body) follow
    assert len(sections) >= 3, "Expected documented SD-* entries"
    for i in range(1, len(sections), 2):
        sd_num, body = sections[i], sections[i + 1]
        assert "Options:" in body, f"SD-{sd_num} is missing explicit Options:"
