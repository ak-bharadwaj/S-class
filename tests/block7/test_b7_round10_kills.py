"""Round 10 surgical real-path survivor kills for the final 15 killable run.py mutants (zero mocks)."""
from __future__ import annotations

import json
import pathlib

import pytest

from sclass.lifecycle import run as lrun
from sclass.lifecycle.t0_authority import validate_t0_authority_bundle
from tests.block6.test_6e_t0_vertical_slice import _write_rehearsal_bundle
from tests.block7.test_b7_round8_run_exact import _load_events

_REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]


def test_r10_nested_wt_mkdir_parents(tmp_path: pathlib.Path) -> None:
    """Kill run.py M0257: wt.mkdir(parents=True, exist_ok=True) creates nested parents."""
    raw = lrun.RawArtifactStore(tmp_path / "ev")
    nested = tmp_path / "deep" / "nested" / "wt"
    rg = lrun._run_bwrap_red_green_t0_target(nested, raw, require_sandbox=True)
    assert nested.is_dir()
    assert rg["green_res_1"]["verdict"] == "PASS"


def test_r10_authoritative_bundle_accepted(tmp_path: pathlib.Path) -> None:
    """Kill run.py M0369: authority_mode='AUTHORITATIVE' is accepted by run_t0_product_flow."""
    bp = _write_rehearsal_bundle(tmp_path / "auth", authority_mode="AUTHORITATIVE")
    auth = validate_t0_authority_bundle(bp, expected_mode="AUTHORITATIVE")
    res = lrun.run_t0_product_flow(
        workspace_root=_REPO_ROOT,
        db_path=tmp_path / "t0.sqlite",
        evidence_dir=tmp_path / "ev",
        bundle_path=tmp_path / "bundle.json",
        workspace_id="ws-r10-auth",
        authority=auth,
    )
    assert res.authority_mode == "AUTHORITATIVE"
    assert res.replays_equal is True


def test_r10_exact_fields_sandbox_plan_and_empty_packs(tmp_path: pathlib.Path) -> None:
    """Kill run.py M0376..M0378, M0442, M0453, M0579, M0580, M0807, M0814, M0815, M0817, M0828, M0830."""
    bp = _write_rehearsal_bundle(tmp_path / "auth", authority_mode="REHEARSAL")
    auth = validate_t0_authority_bundle(bp, expected_mode="REHEARSAL")

    # 1. Default run with require_sandbox=None (must enable bwrap on Linux)
    bpath = tmp_path / "bundle.json"
    ev_dir = tmp_path / "ev"
    db_path = tmp_path / "t0.sqlite"
    lrun.run_t0_product_flow(
        workspace_root=_REPO_ROOT,
        db_path=db_path,
        evidence_dir=ev_dir,
        bundle_path=bpath,
        workspace_id="ws-r10-def",
        authority=auth,
        require_sandbox=None,
    )
    bundle = json.loads(bpath.read_text(encoding="utf-8"))
    evs = _load_events(db_path)

    # M0453: TargetSnapshot.target_policy_version
    assert evs[1][1]["target_snapshot"]["target_policy_version"] == "pol-t0"
    # M0579, M0580: SemanticGraph nodes tuple
    assert evs[11][1]["work_graph"]["_graph"]["nodes"] == ["n-1", "n-boot"]
    # M0442: ReleaseState artifact_digest matches pytest_green_junit_1
    assert evs[31][1]["release"]["artifact_digest"] == bundle["raw_artifacts"]["pytest_green_junit_1"]

    # M0814: ruff_res flows into phases[0]["ruff_l1_claim_verdict"]
    assert bundle["phases"][0]["ruff_l1_claim_verdict"] == "PASS"
    # M0815: mypy_res flows into PD-CH2-052 open_mandatory_findings
    gates = {g["must_id"]: g for g in bundle["gates"]}
    assert gates["PD-CH2-052"]["inputs"]["open_mandatory_findings"] == ["mypy:MISSING:missing_binary"]
    # M0817: pre_delta_symbols flows into PD-F7-004 pre_delta_symbol_checked
    assert gates["PD-F7-004"]["inputs"]["pre_delta_symbol_checked"] is True

    # M0376..M0378: require_sandbox=None on Linux must match require_sandbox=True binary_digest,
    # and differ from require_sandbox=False binary_digest.
    g1_hex = bundle["raw_artifacts"]["t0_green_result_1"].split(":", 1)[1]
    g1_def = json.loads(next(p for p in ev_dir.rglob("*") if p.is_file() and p.name == g1_hex).read_text(encoding="utf-8"))
    raw_cmp = lrun.RawArtifactStore(tmp_path / "ev_cmp")
    g1_false = lrun._run_bwrap_red_green_t0_target(tmp_path / "wt_f", raw_cmp, require_sandbox=False)["green_res_1"]
    assert g1_def["binary_digest"] != g1_false["binary_digest"]

    # 2. Nonexistent custom plan_path (M0807): must raise ValueError instead of falling back to default
    with pytest.raises(ValueError, match="T0 plan file not found"):
        lrun.run_t0_product_flow(
            workspace_root=_REPO_ROOT,
            db_path=tmp_path / "t0_p.sqlite",
            evidence_dir=tmp_path / "ev_p",
            bundle_path=tmp_path / "bundle_p.json",
            workspace_id="ws-r10-plan",
            authority=auth,
            plan_path=tmp_path / "missing_custom_plan.json",
        )

    # 3. Empty packs_root (M0828, M0830): must NOT raise trying to build StepPack with empty pinned_skill_digests
    empty_packs = tmp_path / "empty_packs"
    empty_packs.mkdir()
    res_ep = lrun.run_t0_product_flow(
        workspace_root=_REPO_ROOT,
        db_path=tmp_path / "t0_ep.sqlite",
        evidence_dir=tmp_path / "ev_ep",
        bundle_path=tmp_path / "bundle_ep.json",
        workspace_id="ws-r10-ep",
        authority=auth,
        packs_root=empty_packs,
    )
    assert res_ep.replays_equal is True
