"""Block 6 PR 6h slow bwrap tests (SD-01 & SD-05), split out for fast unit mutation sweeps."""
from __future__ import annotations

import json
import pathlib
import sys

import pytest

_ROOT = pathlib.Path(__file__).resolve().parents[2]
REPO_ROOT = _ROOT
for _p in (str(_ROOT / "10-CONFORMANCE"), str(_ROOT / "20-RUNTIME"), str(_ROOT / "src")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from sclass.lifecycle.run import run_t0_product_flow
from sclass.lifecycle.t0_authority import validate_t0_authority_bundle
from sclass.qualification.adapters import b6_common
from tests.block6.test_6e_t0_vertical_slice import _write_rehearsal_bundle

def test_sd01_t0_product_flow_runs_all_12_phases_ruff_and_mypy(tmp_path: pathlib.Path) -> None:
    bp = _write_rehearsal_bundle(tmp_path / "auth", authority_mode="REHEARSAL")
    auth = validate_t0_authority_bundle(bp, expected_mode="REHEARSAL")
    db_path = tmp_path / "t0.sqlite"
    bundle_path = tmp_path / "bundle.json"
    ev_dir = tmp_path / "evidence"
    res = run_t0_product_flow(
        workspace_root=REPO_ROOT,
        db_path=db_path,
        evidence_dir=ev_dir,
        bundle_path=bundle_path,
        workspace_id="ws-6h-sd01",
        authority=auth,
    )
    assert res.replays_equal is True
    assert res.event_count > 0
    bundle = json.loads(bundle_path.read_text(encoding="utf-8"))
    phases = bundle.get("phases")
    assert isinstance(phases, list)
    phase_names = [p["phase"] for p in phases]
    assert phase_names == [f"P{i}" for i in range(12)]
    raw_map = bundle["raw_artifacts"]
    assert "ruff_l1_claim_json" in raw_map
    assert "mypy_adapter_result" in raw_map
    assert bundle.get("ruff_l1_claim", {}).get("claim_class") == "L1_CLAIM"
    assert bundle.get("ruff_l1_claim", {}).get("gate_admissible") is False
    assert "verdict" in bundle.get("mypy_adapter", {})
    for g in bundle.get("gates", []):
        assert g.get("inputs"), f"Empty inputs for gate {g}"
        assert g["inputs"].get("_sources"), f"Empty _sources for gate {g}"


# ---------------------------------------------------------------------------
# SD-04: MUST-ALLOCATION-V5 producer_ref matches actual phases/p*.py modules
# ---------------------------------------------------------------------------

def test_sd05_b6_common_bwrap_no_network_and_readonly_mounts(tmp_path: pathlib.Path) -> None:
    work = tmp_path / "work"
    work.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    target_ro = outside / "escape.txt"
    probe_py = (
        "import pathlib, socket, sys\n"
        f"ro = pathlib.Path({str(target_ro)!r})\n"
        "try:\n"
        "    ro.write_text('pwned', encoding='utf-8')\n"
        "    print('RO_FAIL')\n"
        "    sys.exit(2)\n"
        "except OSError:\n"
        "    pass\n"
        "s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)\n"
        "try:\n"
        "    s.connect(('8.8.8.8', 53))\n"
        "    print('NET_FAIL')\n"
        "    sys.exit(3)\n"
        "except OSError:\n"
        "    pass\n"
        "finally:\n"
        "    s.close()\n"
        "print('SANDBOX_OK')\n"
    )
    res = b6_common.run_in_bwrap(
        [sys.executable, "-c", probe_py],
        cwd=work,
        timeout_s=15,
        allow_network=False,
        require_sandbox=True,
    )
    assert res["ok"] is True, res
    assert res["returncode"] == 0, res
    assert "SANDBOX_OK" in res["stdout"]
    assert not target_ro.exists()


# ---------------------------------------------------------------------------
# SD-06: PD-CH2-013 rejects truthy strings and non-mapping elements
# ---------------------------------------------------------------------------
