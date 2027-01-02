"""Final Round 11 kills: run.py M0828, M0830, M0835 (zero mocks, real path)."""
from __future__ import annotations

import json
import pathlib

from sclass.lifecycle import run as lrun
from sclass.lifecycle.t0_authority import validate_t0_authority_bundle
from tests.block6.test_6e_t0_vertical_slice import _write_rehearsal_bundle
from tests.helpers.qualification_helpers import test_only_registry_authority

_REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]


def test_r11_registry_authority_and_empty_packs_steppacks(tmp_path: pathlib.Path) -> None:
    """Kill run.py M0828, M0830, M0835 via real run_t0_product_flow."""
    bp = _write_rehearsal_bundle(tmp_path / "auth", authority_mode="REHEARSAL")
    auth = validate_t0_authority_bundle(bp, expected_mode="REHEARSAL")
    empty_packs = tmp_path / "empty_packs"
    empty_packs.mkdir()
    bpath = tmp_path / "bundle.json"
    lrun.run_t0_product_flow(
        workspace_root=_REPO_ROOT,
        db_path=tmp_path / "t0.sqlite",
        evidence_dir=tmp_path / "ev",
        bundle_path=bpath,
        workspace_id="ws-r11-ra",
        authority=auth,
        packs_root=empty_packs,
        registry_authority=test_only_registry_authority(),
    )
    bundle = json.loads(bpath.read_text(encoding="utf-8"))
    k_gates = {g["must_id"]: g for g in bundle["gates"] if g["must_id"].startswith("PD-CH6-")}
    assert k_gates
    assert all(g["output"]["detail"] != "missing_or_invalid_authority" for g in k_gates.values())
    assert k_gates["PD-CH6-012"]["inputs"]["_sources"]["source_ref"] == "steppacks:0"
