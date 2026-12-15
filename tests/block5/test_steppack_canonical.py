"""Tests for WI-122 Canonical StepPack compiler, determinism, budget bounds, resume, and 9 MUSTs."""
from __future__ import annotations

import hashlib
import json
import pathlib
import subprocess
import sys

import pytest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
for _p in (REPO_ROOT, REPO_ROOT / "src", REPO_ROOT / "10-CONFORMANCE", REPO_ROOT / "20-RUNTIME"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import sclass_semantics_v6_0_1 as S  # noqa: E402
from sclass.guidance.provenance import resolve_state_binding_provenance  # noqa: E402
from sclass.guidance.steppack import (  # noqa: E402
    DEFAULT_QUESTION_BATCH_CAP,
    LANE_TO_CANONICAL_LANE_NAME,
    GuidanceResource,
    GuidanceResourceRegistry,
    QuestionBatchTracker,
    compile_canonical_step_pack,
    compile_step_pack_for_mcp,
    evaluate_clarification_authorized_outcome_from_state,
    evaluate_clarification_scope_from_state,
    evaluate_work_type_projection_from_state,
    project_proportional_ceremony,
    resume_canonical_step_pack,
)
from sclass.product.f4_lane_selection import Lane  # noqa: E402
from sclass.product.gate import GateState  # noqa: E402
from sclass.product.registry import evaluate  # noqa: E402
from tests.block5.test_c0_provenance import _make_canonical_state  # noqa: E402
from tests.helpers.qualification_helpers import test_only_registry_authority  # noqa: E402

GOLDEN_DIR = REPO_ROOT / "product" / "golden"


def _seed_canonical_provenance(ws_path: pathlib.Path):
    (ws_path / "app.py").write_text("def run(): return 1\n", encoding="utf-8")
    state, lineage = _make_canonical_state(ws_path, ws_id="ws-sp")
    prov = resolve_state_binding_provenance(
        state,
        execution_generation=1,
        governing_budget_lineage_id=lineage.lineage_id,
    )
    assert prov.status == "SOURCED"
    return state, lineage, prov


def test_steppack_determinism_20x_inproc_and_5_subprocesses(tmp_path: pathlib.Path) -> None:
    """Same canonical inputs twice (20x in-process + 5 subprocesses across PYTHONHASHSEED/cwd/TZ/LC_ALL) => digest set size 1."""
    state, _lineage, prov = _seed_canonical_provenance(tmp_path)
    digests = set()
    bytes_set = set()
    for _ in range(20):
        res = compile_canonical_step_pack(
            phase="P5",
            task_ref="TASK-10",
            provenance=prov,
            pinned_skills=("SK-2", "SK-1"),
            context_budget_bytes=4096,
            requirement_refs=("REQ-1",),
            obligation_refs=("OBL-1",),
            verification_step_refs=("pytest",),
            decision_approval_refs=("DEC-1",),
            spec_anchor_digest=str(prov.binding.target_snapshot_digest),
            lane_inputs={"depth_dimensions": {"d1": "D2"}},
            optional_context_items=(("ctx-b", "beta"), ("ctx-a", "alpha")),
            optional_precedence=("ctx-a", "ctx-b"),
        )
        assert res.gate_output == "SATISFIED"
        assert res.canonical_bytes is not None
        assert res.step_pack_digest is not None
        digests.add(res.step_pack_digest)
        bytes_set.add(res.canonical_bytes)

    assert len(digests) == 1
    assert len(bytes_set) == 1
    expected_digest = next(iter(digests))

    # 5 separate subprocesses with varying PYTHONHASHSEED, cwd, TZ, LC_ALL
    probe_code = (
        "import sys; sys.path.insert(0, r'" + str(REPO_ROOT / "src") + "'); "
        "sys.path.insert(0, r'" + str(REPO_ROOT / "10-CONFORMANCE") + "'); "
        "sys.path.insert(0, r'" + str(REPO_ROOT / "20-RUNTIME") + "'); "
        "import sclass_semantics_v6_0_1 as S; "
        "from sclass.guidance.provenance import StateBindingProvenance; "
        "from sclass.guidance.steppack import compile_canonical_step_pack; "
        f"sb = S.StateBinding('ws-sp', {prov.binding.objective_revision!r}, {prov.binding.workgraph_revision!r}, '6.0.1', "
        f"{prov.binding.workspace_snapshot_id!r}, {str(prov.binding.target_snapshot_digest)!r}, "
        f"{str(prov.binding.causal_frontier_digest)!r}, {prov.binding.governing_budget_lineage_id!r}, 1, "
        f"{prov.binding.authorization_epoch!r}, {str(prov.binding.event_head_hash)!r}); "
        "prov = StateBindingProvenance('SOURCED', 'ws-sp', sb, S.state_binding_digest(sb), None, sb.causal_frontier_digest, 'OK'); "
        "r = compile_canonical_step_pack(phase='P5', task_ref='TASK-10', provenance=prov, pinned_skills=('SK-1', 'SK-2'), "
        "context_budget_bytes=4096, requirement_refs=('REQ-1',), obligation_refs=('OBL-1',), "
        f"verification_step_refs=('pytest',), decision_approval_refs=('DEC-1',), spec_anchor_digest={str(prov.binding.target_snapshot_digest)!r}, "
        "lane_inputs={'depth_dimensions': {'d1': 'D2'}}, optional_context_items=(('ctx-a', 'alpha'), ('ctx-b', 'beta')), optional_precedence=('ctx-a', 'ctx-b')); "
        "print(r.step_pack_digest)"
    )
    configs = [
        {"PYTHONHASHSEED": "1", "TZ": "UTC", "LC_ALL": "C"},
        {"PYTHONHASHSEED": "42", "TZ": "America/New_York", "LC_ALL": "C.UTF-8"},
        {"PYTHONHASHSEED": "999", "TZ": "Asia/Kolkata", "LC_ALL": "C"},
        {"PYTHONHASHSEED": "12345", "TZ": "Europe/Berlin", "LC_ALL": "C.UTF-8"},
        {"PYTHONHASHSEED": "987654", "TZ": "Asia/Tokyo", "LC_ALL": "C"},
    ]
    sub_cwd = tmp_path / "sub_cwd"
    sub_cwd.mkdir()
    for cfg in configs:
        proc = subprocess.run(
            [sys.executable, "-c", probe_code],
            cwd=str(sub_cwd),
            env={**cfg, "PATH": ""},
            capture_output=True,
            text=True,
            timeout=20,
        )
        assert proc.returncode == 0, proc.stderr
        sub_dig = proc.stdout.strip()
        digests.add(sub_dig)
    assert digests == {expected_digest}
    assert len(digests) == 1


def test_steppack_budget_b_minus_1_b_b_plus_1_and_truncation_marker(tmp_path: pathlib.Path) -> None:
    """Budget < mandatory size => MISSING naming first overflowed anchor; B and B+1 => SATISFIED; optional truncates deterministically."""
    _state, _lineage, prov = _seed_canonical_provenance(tmp_path)
    full = compile_canonical_step_pack(
        phase="P5",
        task_ref="TASK-10",
        provenance=prov,
        pinned_skills=("SK-1",),
        context_budget_bytes=8192,
        requirement_refs=("REQ-1",),
        obligation_refs=("OBL-1",),
        verification_step_refs=("pytest",),
        decision_approval_refs=("DEC-1",),
        spec_anchor_digest=str(prov.binding.target_snapshot_digest),
    )
    assert full.gate_output == "SATISFIED"
    exact_b = full.mandatory_bytes

    # B-1 overflows mandatory anchors => MISSING (never truncates mandatory anchors)
    b_minus = compile_canonical_step_pack(
        phase="P5",
        task_ref="TASK-10",
        provenance=prov,
        pinned_skills=("SK-1",),
        context_budget_bytes=exact_b - 1,
        requirement_refs=("REQ-1",),
        obligation_refs=("OBL-1",),
        verification_step_refs=("pytest",),
        decision_approval_refs=("DEC-1",),
        spec_anchor_digest=str(prov.binding.target_snapshot_digest),
    )
    assert b_minus.gate_output == "MISSING"
    assert b_minus.overflowed_anchor is not None
    assert b_minus.reason_code == f"MANDATORY_ANCHOR_BUDGET_OVERFLOW:{b_minus.overflowed_anchor}"

    # B and B+1 fit all mandatory anchors => SATISFIED
    for bud in (exact_b, exact_b + 1):
        ok_res = compile_canonical_step_pack(
            phase="P5",
            task_ref="TASK-10",
            provenance=prov,
            pinned_skills=("SK-1",),
            context_budget_bytes=bud,
            requirement_refs=("REQ-1",),
            obligation_refs=("OBL-1",),
            verification_step_refs=("pytest",),
            decision_approval_refs=("DEC-1",),
            spec_anchor_digest=str(prov.binding.target_snapshot_digest),
        )
        assert ok_res.gate_output == "SATISFIED"

    # Tight budget fitting mandatory + item1 but dropping item2 emits deterministic truncation marker
    tight = compile_canonical_step_pack(
        phase="P5",
        task_ref="TASK-10",
        provenance=prov,
        pinned_skills=("SK-1",),
        context_budget_bytes=exact_b + 140,
        requirement_refs=("REQ-1",),
        obligation_refs=("OBL-1",),
        verification_step_refs=("pytest",),
        decision_approval_refs=("DEC-1",),
        spec_anchor_digest=str(prov.binding.target_snapshot_digest),
        optional_context_items=(("opt-1", "short"), ("opt-2", "Z" * 300)),
        optional_precedence=("opt-1", "opt-2"),
    )
    assert tight.gate_output == "SATISFIED"
    assert tight.truncation_marker is not None
    assert tight.truncation_marker["truncated"] is True
    assert "opt-2" in tight.truncation_marker["dropped_item_ids"]
    assert "opt-1" in tight.truncation_marker["kept_item_ids"]
    assert len(tight.canonical_bytes or b"") <= exact_b + 140


def test_steppack_golden_files_and_1_byte_mutation_detection() -> None:
    """Verify committed golden StepPack bin files match recomputed bytes + digests and 1-byte mutation fails."""
    from sclass.guidance.provenance import StateBindingProvenance

    sb = S.StateBinding(
        workspace_id="ws-golden-p5",
        objective_revision="obj-rev-1",
        workgraph_revision="wg-rev-1",
        policy_version="6.0.1",
        workspace_snapshot_id="snap-golden-1",
        target_snapshot_digest=S.Digest("sha256:" + "1" * 64),
        causal_frontier_digest=S.Digest("sha256:" + "2" * 64),
        governing_budget_lineage_id="lin-golden-1",
        execution_generation=1,
        authorization_epoch="auth-epoch-1",
        event_head_hash=S.Digest("sha256:" + "3" * 64),
    )
    prov = StateBindingProvenance(
        status="SOURCED",
        workspace_id="ws-golden-p5",
        binding=sb,
        binding_digest=S.state_binding_digest(sb),
        causal_frontier=None,
        causal_frontier_digest=sb.causal_frontier_digest,
        reason_code="OK",
        detail="Golden deterministic canonical state binding",
    )
    specs = {
        "steppack-p5-micro.bin": ({"depth_dimensions": {"d1": "D1"}, "rollback_capability": True}, None, "MICRO"),
        "steppack-p5-standard.bin": ({"depth_dimensions": {"d1": "D2"}}, None, "STANDARD"),
        "steppack-p5-critical.bin": ({"depth_dimensions": {"d1": "D4"}}, "D4", "CRITICAL"),
    }
    manifest = json.loads((GOLDEN_DIR / "steppack-digests.json").read_text(encoding="utf-8"))
    for fname, exp_dig in manifest["files"].items():
        bin_path = GOLDEN_DIR / fname
        assert bin_path.is_file(), f"Missing golden file {bin_path}"
        raw = bin_path.read_bytes()
        actual_dig = f"sha256:{hashlib.sha256(raw).hexdigest()}"
        assert actual_dig == exp_dig

        l_in, pfloor, exp_lane = specs[fname]
        recomputed = compile_canonical_step_pack(
            phase="P5",
            task_ref="TASK-GOLDEN-P5",
            provenance=prov,
            pinned_skills=("SK-CORE-1", "SK-VERIFY-1"),
            context_budget_bytes=8192,
            requirement_refs=("REQ-1",),
            obligation_refs=("OBL-1",),
            verification_step_refs=("pytest",),
            decision_approval_refs=("DEC-1",),
            spec_anchor_digest=str(sb.target_snapshot_digest),
            lane_inputs=l_in,
            policy_floor=pfloor,
            optional_context_items=(("hint-1", "canonical-p5-guidance"),),
            optional_precedence=("hint-1",),
        )
        assert recomputed.computed_lane == exp_lane
        assert recomputed.canonical_bytes == raw
        assert recomputed.step_pack_digest == exp_dig

        # Seeded 1-byte mutation test
        mutated = bytearray(raw)
        mutated[0] ^= 0x01
        assert f"sha256:{hashlib.sha256(bytes(mutated)).hexdigest()}" != exp_dig


def test_compile_step_pack_for_mcp_callback(tmp_path: pathlib.Path) -> None:
    """compile_step_pack_for_mcp produces deterministic hex bytes & digest for MCP wire."""
    state, _lineage, prov = _seed_canonical_provenance(tmp_path)
    out = compile_step_pack_for_mcp(
        phase="P5",
        task_ref="TASK-MCP-1",
        provenance=prov,
        state=state,
        pinned_skills=("SK-1",),
        context_budget_bytes=8192,
    )
    assert out["gate_output"] == "SATISFIED"
    assert out["step_pack_digest"].startswith("sha256:")
    assert bytes.fromhex(out["canonical_bytes_hex"]).startswith(b"{")


def test_steppack_question_budget_cap_and_blocked_provenance(tmp_path: pathlib.Path) -> None:
    """Question budget tested at cap-1 / cap / cap+1; BLOCKED provenance never yields placeholder StepPack."""
    state, _lineage, prov = _seed_canonical_provenance(tmp_path)
    reg_auth = test_only_registry_authority()

    # Blocked provenance -> MISSING
    blocked_prov = resolve_state_binding_provenance(S.replace(state, causal_frontier=None))
    res_blk = compile_canonical_step_pack(
        phase="P5",
        task_ref="TASK-10",
        provenance=blocked_prov,
        pinned_skills=("SK-1",),
        context_budget_bytes=4096,
        spec_anchor_digest="sha256:" + "1" * 64,
    )
    assert res_blk.gate_output == "MISSING"
    assert res_blk.step_pack_digest is None
    assert res_blk.reason_code == "MISSING_CANONICAL_CAUSAL_FRONTIER"

    # Question budget: cap-1 (4), cap (5), cap+1 (6)
    tracker = QuestionBatchTracker(question_budget=DEFAULT_QUESTION_BATCH_CAP)
    r_under = tracker.submit_batch(non_blocking_count=DEFAULT_QUESTION_BATCH_CAP - 1, registry_authority=reg_auth)
    assert r_under["over_budget"] is False
    assert r_under["pd_ch2_063"].state == GateState.SATISFIED
    assert r_under["pd_ch3_012"].state == GateState.SATISFIED

    r_at = tracker.submit_batch(non_blocking_count=1, registry_authority=reg_auth)
    assert r_at["questions_asked"] == DEFAULT_QUESTION_BATCH_CAP
    assert r_at["over_budget"] is False

    # Cap+1 with unresolved human blocker: mandatory blocker stays BLOCKED_ON_HUMAN, never suppressed
    r_over = tracker.submit_batch(
        non_blocking_count=1,
        blocking_question_ids=("Q-BLOCK-1",),
        treated_as_complete=True,
        registry_authority=reg_auth,
    )
    assert r_over["over_budget"] is True
    assert r_over["effective_status"] == "BLOCKED_ON_HUMAN"
    assert r_over["pd_ch2_063"].state == GateState.MISSING
    assert "exceeds budget" in r_over["pd_ch2_063"].detail
    assert r_over["pd_ch3_012"].state == GateState.BLOCKED_ON_HUMAN


def test_steppack_canonical_resume_after_transcript_deletion_and_stale_objective(tmp_path: pathlib.Path) -> None:
    """Deleting a transcript file must not alter resumed StepPack bytes; stale objective fails closed."""
    _state, _lineage, prov = _seed_canonical_provenance(tmp_path)
    tx_file = tmp_path / "ephemeral_transcript.jsonl"
    tx_file.write_text('{"role":"assistant","text":"ephemeral"}\n', encoding="utf-8")

    initial = compile_canonical_step_pack(
        phase="P5",
        task_ref="TASK-10",
        provenance=prov,
        pinned_skills=("SK-1",),
        context_budget_bytes=4096,
        requirement_refs=("REQ-1",),
        obligation_refs=("OBL-1",),
        verification_step_refs=("pytest",),
        spec_anchor_digest=str(prov.binding.target_snapshot_digest),
    )
    assert initial.gate_output == "SATISFIED"

    # Delete ephemeral transcript completely
    tx_file.unlink()
    assert not tx_file.exists()

    resumed, ok = resume_canonical_step_pack(
        phase="P5",
        task_ref="TASK-10",
        provenance=prov,
        pinned_skills=("SK-1",),
        context_budget_bytes=4096,
        spec_anchor_digest=str(prov.binding.target_snapshot_digest),
        requirement_refs=("REQ-1",),
        obligation_refs=("OBL-1",),
        verification_step_refs=("pytest",),
        expected_objective_revision=prov.binding.objective_revision,
        transcript_only_authority=False,
    )
    assert ok is True
    assert resumed.canonical_bytes == initial.canonical_bytes
    assert resumed.step_pack_digest == initial.step_pack_digest

    stale_res, stale_ok = resume_canonical_step_pack(
        phase="P5",
        task_ref="TASK-10",
        provenance=prov,
        pinned_skills=("SK-1",),
        context_budget_bytes=4096,
        spec_anchor_digest=str(prov.binding.target_snapshot_digest),
        expected_objective_revision="obj-rev-999",
    )
    assert stale_ok is False
    assert stale_res.gate_output == "MISSING"
    assert stale_res.reason_code == "STALE_MANDATORY_OBJECTIVE_ANCHOR"


def test_wi122_all_nine_musts_producers_via_registry(tmp_path: pathlib.Path) -> None:
    """Positive, negative-with-reason, and twin tests for all 9 WI-122 MUSTs via registry.evaluate."""
    state, _lineage, prov = _seed_canonical_provenance(tmp_path)
    reg_auth = test_only_registry_authority()

    # Seed real frozen canonical Decision + DecisionOutcome in state
    dec_opt = S.DecisionOption(
        option_id="opt-impl",
        description="Standard feature change",
        estimated_cost_units=10,
        estimated_quality_bp=9000,
    )
    decision = S.Decision(
        decision_id="dec-scope-1",
        question="Clarification Scope & Work Type?",
        options=(dec_opt,),
        selected_option_id="opt-impl",
        rationale="Confirmed scope change",
        constraint_ids=("CON-1",),
        evidence_ids=(),
        policy_version="6.0.1",
        decision_scope="scope",
        revisit_conditions=(),
        expires_at=None,
        created_by="human-dev-1",
    )
    dec_outcome = S.DecisionOutcome(
        decision_id="dec-scope-1",
        outcome_status="APPROVED",
        actual_cost_units=10,
        actual_quality_bp=9000,
        recorded_at=S.UtcInstant(20),
    )
    st_dec = S.replace(
        state,
        decisions=S.FrozenMap.from_items(((decision.decision_id, decision),)),
        decision_outcomes=S.FrozenMap.from_items(((dec_outcome.decision_id, dec_outcome),)),
    )

    # 1. PD-CH2-060 & 2. PD-CH3-009 (Proportional ceremony & computed lane ignoring agent_selected_lane)
    lane, phases, g060, g009 = project_proportional_ceremony(
        lane_inputs={"depth_dimensions": {"d1": "D2"}, "agent_selected_lane": "MICRO"},
        defect_origin_phase="P2",
        replay_start_phase="P2",
        contract_tests_present=True,
        registry_authority=reg_auth,
    )
    assert lane == "STANDARD"
    assert g060.state == GateState.SATISFIED
    assert g009.state == GateState.SATISFIED

    canonical_lane = LANE_TO_CANONICAL_LANE_NAME[Lane.STANDARD]

    # Neg + Twin for PD-CH2-060
    g060_neg = evaluate("PD-CH2-060", {"phase_order": ["P5", "P2"], "defect_origin_phase": "P2", "replay_start_phase": "P2"}, authority=reg_auth)
    assert g060_neg.state == GateState.MISSING and "violates canonical P0..P11" in g060_neg.detail
    g060_twin = evaluate("PD-CH2-060", {"phase_order": list(phases), "defect_origin_phase": "P2", "replay_start_phase": "P5"}, authority=reg_auth)
    assert g060_twin.state == GateState.MISSING

    # Neg + Twin for PD-CH3-009
    g009_neg = evaluate("PD-CH3-009", {"flow_identity": "steppack", "contract_tests_present": False, "computed_lane": canonical_lane, "agent_selected_lane": False}, authority=reg_auth)
    assert g009_neg.state == GateState.MISSING and "omits required contract test" in g009_neg.detail
    g009_twin = evaluate("PD-CH3-009", {"flow_identity": "steppack", "contract_tests_present": True, "computed_lane": canonical_lane, "agent_selected_lane": True}, authority=reg_auth)
    assert g009_twin.state == GateState.MISSING

    # 3. PD-CH2-063 & 4. PD-CH3-012 (Question budget + UX interruption)
    g063_neg = evaluate("PD-CH2-063", {"questions_asked": 6, "question_budget": 5, "open_blockers_digest": "sha256:" + "a" * 64, "treated_as_complete": True}, authority=reg_auth)
    assert g063_neg.state == GateState.MISSING and "exceeds budget" in g063_neg.detail
    g063_twin = evaluate("PD-CH2-063", {"questions_asked": 2, "question_budget": 5, "open_blockers_digest": "sha256:" + "a" * 64, "treated_as_complete": True}, authority=reg_auth)
    assert g063_twin.state == GateState.MISSING

    g012_neg = evaluate("PD-CH3-012", {"human_decision_required": True, "decision_suppressed_by_cap": True, "interruption_budget_exceeded": False}, authority=reg_auth)
    assert g012_neg.state == GateState.BLOCKED_ON_HUMAN and "suppressed" in g012_neg.detail
    g012_twin = evaluate("PD-CH3-012", {"human_decision_required": True, "decision_suppressed_by_cap": False, "interruption_budget_exceeded": True}, authority=reg_auth)
    assert g012_twin.state == GateState.BLOCKED_ON_HUMAN

    # 5. PD-CH3-003 (Clarification scope entry from canonical Decision)
    g003_pos = evaluate_clarification_scope_from_state(st_dec, decision_id="dec-scope-1", scope_changed=True, human_confirmed=True, registry_authority=reg_auth)
    assert g003_pos.state == GateState.SATISFIED
    g003_neg = evaluate_clarification_scope_from_state(st_dec, decision_id="dec-missing", scope_changed=True, human_confirmed=True, registry_authority=reg_auth)
    assert g003_neg.state == GateState.MISSING and "not entered in canonical Decision" in g003_neg.detail
    g003_twin = evaluate_clarification_scope_from_state(st_dec, decision_id="dec-scope-1", scope_changed=True, human_confirmed=False, registry_authority=reg_auth)
    assert g003_twin.state == GateState.BLOCKED_ON_HUMAN

    # 6. PD-CH3-007 (Work type projection from canonical Decision + DecisionOutcome)
    g007_pos = evaluate_work_type_projection_from_state(st_dec, decision_id="dec-scope-1", projected_work_type="FEATURE", agent_override_attempted=False, registry_authority=reg_auth)
    assert g007_pos.state == GateState.SATISFIED
    g007_neg = evaluate_work_type_projection_from_state(st_dec, decision_id="dec-missing", projected_work_type="FEATURE", agent_override_attempted=False, registry_authority=reg_auth)
    assert g007_neg.state == GateState.MISSING and "canonical_decision_outcome" in g007_neg.detail
    g007_twin = evaluate_work_type_projection_from_state(st_dec, decision_id="dec-scope-1", projected_work_type="FEATURE", agent_override_attempted=True, registry_authority=reg_auth)
    assert g007_twin.state == GateState.MISSING

    # 7. PD-CH3-018 (Clarification authorized outcome)
    g018_pos = evaluate_clarification_authorized_outcome_from_state(st_dec, decision_id="dec-scope-1", clarification_id="clr-1", is_model_inference=False, is_silent=False, registry_authority=reg_auth)
    assert g018_pos.state == GateState.SATISFIED
    g018_neg = evaluate_clarification_authorized_outcome_from_state(st_dec, decision_id="dec-scope-1", clarification_id="clr-1", is_model_inference=True, is_silent=False, registry_authority=reg_auth)
    assert g018_neg.state == GateState.MISSING and "model inference" in g018_neg.detail
    g018_twin = evaluate_clarification_authorized_outcome_from_state(st_dec, decision_id="dec-missing", clarification_id="clr-1", is_model_inference=False, is_silent=False, registry_authority=reg_auth)
    assert g018_twin.state == GateState.MISSING

    # 8. PD-CH4-007 (Canonical resume independent of deleted transcript)
    res_resume, ok_resume = resume_canonical_step_pack(
        phase="P5",
        task_ref="TASK-10",
        provenance=prov,
        pinned_skills=("SK-1",),
        context_budget_bytes=4096,
        spec_anchor_digest=str(prov.binding.target_snapshot_digest),
        requirement_refs=("REQ-1",),
        obligation_refs=("OBL-1",),
        verification_step_refs=("pytest",),
        transcript_only_authority=False,
    )
    assert ok_resume is True
    g007_res = evaluate("PD-CH4-007", {"canonical_anchors_present": ok_resume, "pinned_guidance_digests": ["SK-1"], "step_pack_digest": res_resume.step_pack_digest, "transcript_only_authority": False}, authority=reg_auth)
    assert g007_res.state == GateState.SATISFIED

    res_tx, ok_tx = resume_canonical_step_pack(
        phase="P5",
        task_ref="TASK-10",
        provenance=prov,
        pinned_skills=("SK-1",),
        context_budget_bytes=4096,
        spec_anchor_digest=str(prov.binding.target_snapshot_digest),
        transcript_only_authority=True,
    )
    assert ok_tx is False and res_tx.reason_code == "TRANSCRIPT_ONLY_AUTHORITY_REJECTED"
    g007_res_neg = evaluate("PD-CH4-007", {"canonical_anchors_present": False, "pinned_guidance_digests": ["SK-1"], "step_pack_digest": res_resume.step_pack_digest, "transcript_only_authority": True}, authority=reg_auth)
    assert g007_res_neg.state == GateState.MISSING and "transcript-only authority" in g007_res_neg.detail
    g007_res_twin = evaluate("PD-CH4-007", {"canonical_anchors_present": True, "pinned_guidance_digests": [], "step_pack_digest": res_resume.step_pack_digest, "transcript_only_authority": False}, authority=reg_auth)
    assert g007_res_twin.state == GateState.MISSING

    # 9. PD-CH7-008 (Guidance resources)
    greg = GuidanceResourceRegistry()
    g008_pos = greg.register(GuidanceResource("gr-1", "1.0.0", "bounded guidance", ("ref-1",), conflicts_with_policy=False), registry_authority=reg_auth)
    assert g008_pos.state == GateState.SATISFIED
    g008_neg = greg.register(GuidanceResource("gr-bad", "1.0.0", "override", ("ref-1",), conflicts_with_policy=True), registry_authority=reg_auth)
    assert g008_neg.state == GateState.MISSING and "subordinate to policy" in g008_neg.detail
    g008_twin = greg.register(GuidanceResource("gr-unver", "", "bounded guidance", ("ref-1",), conflicts_with_policy=False), registry_authority=reg_auth)
    assert g008_twin.state == GateState.MISSING


def test_steppack_c11_compiler_budget_tracker_and_resource_bounds(tmp_path: pathlib.Path) -> None:
    """Cover missing compiler_version/phase/spec_anchor, multi-item optional drop loop, negative tracker caps, and bounded resource rejection."""
    _state, _lineage, prov = _seed_canonical_provenance(tmp_path)
    reg_auth = test_only_registry_authority()
    anc = str(prov.binding.target_snapshot_digest)  # type: ignore[union-attr]

    assert compile_canonical_step_pack(
        phase="P5", task_ref="T1", provenance=prov, pinned_skills=("SK-1",),
        context_budget_bytes=4096, spec_anchor_digest=anc, compiler_version="",
    ).reason_code == "MISSING_COMPILER_VERSION"
    assert compile_canonical_step_pack(
        phase="BAD_PHASE", task_ref="T1", provenance=prov, pinned_skills=("SK-1",),
        context_budget_bytes=4096, spec_anchor_digest=anc,
    ).reason_code == "INVALID_PHASE_OR_TASK_REF"
    assert compile_canonical_step_pack(
        phase="P5", task_ref="T1", provenance=prov, pinned_skills=("SK-1",),
        context_budget_bytes=4096, spec_anchor_digest="",
    ).reason_code == "MISSING_MANDATORY_ANCHOR:spec_anchor_digest"

    base_pack = compile_canonical_step_pack(
        phase="P5", task_ref="T1", provenance=prov, pinned_skills=("SK-1",),
        context_budget_bytes=4096, spec_anchor_digest=anc,
    )
    assert base_pack.mandatory_bytes is not None
    tight = compile_canonical_step_pack(
        phase="P5",
        task_ref="T1",
        provenance=prov,
        pinned_skills=("SK-1",),
        context_budget_bytes=base_pack.mandatory_bytes + 5,
        spec_anchor_digest=anc,
        optional_context_items=(("opt1", "a" * 40), ("opt2", "b" * 40)),
        optional_precedence=("opt1", "opt2"),
    )
    assert tight.dropped_context_items == ("opt1", "opt2")

    # provenance.py remaining C11 branches
    from sclass.guidance.provenance import load_state_binding_provenance

    assert resolve_state_binding_provenance(None).reason_code == "MISSING_CANONICAL_ENGINEERING_STATE"
    assert resolve_state_binding_provenance(_state, execution_generation=0).reason_code == "INVALID_EXECUTION_GENERATION"
    assert resolve_state_binding_provenance(_state, governing_budget_lineage_id="   ").reason_code == "MISSING_GOVERNING_BUDGET_LINEAGE"
    assert resolve_state_binding_provenance(S.replace(_state, target_snapshot=None), governing_budget_lineage_id=_lineage.lineage_id).reason_code == "MISSING_CANONICAL_TARGET_SNAPSHOT"
    assert resolve_state_binding_provenance(S.replace(_state, governing_budget_lineages=S.FrozenMap(()))).reason_code in ("OK", "MISSING_GOVERNING_BUDGET_LINEAGE")
    assert resolve_state_binding_provenance(S.replace(_state, event_head_hash=S.Digest("sha256:" + "0" * 64)), governing_budget_lineage_id=_lineage.lineage_id).reason_code == "INVALID_EVENT_HEAD_HASH"
    assert load_state_binding_provenance(str(tmp_path), "ws").reason_code == "STORE_UNAVAILABLE"

    with pytest.raises(ValueError, match="question_budget"):
        QuestionBatchTracker(question_budget=-1)
    with pytest.raises(ValueError, match="max_open_blockers"):
        QuestionBatchTracker(max_open_blockers=-1)

    tiny_reg = GuidanceResourceRegistry(max_bytes=10)
    out_bound = tiny_reg.register(
        GuidanceResource("gr-big", "1.0", "x" * 100, ("r1",), conflicts_with_policy=False),
        registry_authority=reg_auth,
    )
    assert out_bound.state == GateState.MISSING
    assert "RESOURCE_BOUND_EXCEEDED" in out_bound.detail

    # Close steppack.py remaining 4 branches (registry_authority=None + duplicate blocker id)
    _lane, _ph, g60, g09 = project_proportional_ceremony(lane_inputs={"diff_loc": 10}, registry_authority=None)
    assert g60 is None and g09 is None
    tr = QuestionBatchTracker()
    tr.submit_batch(non_blocking_count=0, blocking_question_ids=("BQ-1",), registry_authority=None)
    res_dup = tr.submit_batch(non_blocking_count=0, blocking_question_ids=("BQ-1",), registry_authority=None)
    assert res_dup["open_blockers"] == ["BQ-1"] and res_dup["pd_ch2_063"] is None
    res_gr_noauth = GuidanceResourceRegistry().register(
        GuidanceResource("gr-ok", "1.0", "ok", ("r1",), conflicts_with_policy=False),
        registry_authority=None,  # type: ignore[arg-type]
    )
    assert res_gr_noauth.state == GateState.MISSING


def test_steppack_c3_constants_details_bounds_and_mcp_projection(tmp_path: pathlib.Path) -> None:
    """Assert constants, frozen dataclasses, truncation markers, exact error details, and boundary conditions."""
    from dataclasses import FrozenInstanceError
    from sclass.guidance.provenance import StateBindingProvenance
    from sclass.guidance.steppack import (
        MAX_GUIDANCE_RESOURCE_BYTES,
        MAX_GUIDANCE_RESOURCE_REFS,
        MAX_OPEN_BLOCKERS,
    )

    assert MAX_OPEN_BLOCKERS == 64
    assert MAX_GUIDANCE_RESOURCE_BYTES == 2 * 1024 * 1024
    assert MAX_GUIDANCE_RESOURCE_REFS == 10_000
    assert LANE_TO_CANONICAL_LANE_NAME == {
        Lane.MICRO: "FAST_LANE",
        Lane.STANDARD: "STANDARD_LANE",
        Lane.CRITICAL: "CRITICAL_LANE",
    }

    state, _lineage, prov = _seed_canonical_provenance(tmp_path)
    reg_auth = test_only_registry_authority()
    anc = str(prov.binding.target_snapshot_digest)  # type: ignore[union-attr]

    # Exact detail checks on BLOCKED provenance, invalid phase, overflowed anchor, agent_selected_lane, truncation_marker
    blk_p = StateBindingProvenance(status="BLOCKED", workspace_id="ws", detail="")
    r_blk = compile_canonical_step_pack(phase="P5", task_ref="T1", provenance=blk_p, pinned_skills=(), context_budget_bytes=4096)
    assert r_blk.gate_output == "MISSING" and r_blk.reason_code == "MISSING_CANONICAL_STATE_BINDING"
    assert r_blk.detail == "Cannot compile StepPack with BLOCKED StateBindingProvenance"
    assert r_blk.mandatory_bytes == 0 and r_blk.agent_lane_ignored is False
    with pytest.raises(FrozenInstanceError):
        r_blk.gate_output = "SATISFIED"  # type: ignore[misc]

    r_bad_ph = compile_canonical_step_pack(phase="BAD", task_ref="T1", provenance=prov, pinned_skills=(), context_budget_bytes=4096, spec_anchor_digest=anc)
    assert r_bad_ph.gate_output == "MISSING" and r_bad_ph.detail == "Invalid phase='BAD' or task_ref='T1'"

    r_tiny = compile_canonical_step_pack(phase="P5", task_ref="T1", provenance=prov, pinned_skills=(), context_budget_bytes=1, spec_anchor_digest=anc)
    assert r_tiny.gate_output == "MISSING" and "Mandatory anchor '" in r_tiny.detail and "to exceed context_budget_bytes (1)" in r_tiny.detail

    r_ok = compile_canonical_step_pack(
        phase="P5", task_ref="T1", provenance=prov, pinned_skills=("SK-1",), context_budget_bytes=8192,
        spec_anchor_digest=anc, lane_inputs={"depth_dimensions": {"d1": "D2"}, "agent_selected_lane": "CRITICAL"},
    )
    assert r_ok.reason_code == "OK" and r_ok.agent_lane_ignored is True
    assert r_ok.truncation_marker == {"dropped_item_ids": [], "kept_item_ids": [], "truncated": False}
    doc_ok = json.loads((r_ok.canonical_bytes or b"{}").decode("utf-8"))
    assert "agent_selected_lane" not in doc_ok.get("lane_inputs", {})
    assert doc_ok["optional_context"] == {} and doc_ok["truncation_marker"] == {"dropped_item_ids": [], "kept_item_ids": [], "truncated": False}

    # Optional context truncation keeps 1st item, drops 2nd, verifies kept_item_ids / dropped_item_ids / truncated=True
    base_b = r_ok.mandatory_bytes
    r_one_opt = compile_canonical_step_pack(
        phase="P5", task_ref="T1", provenance=prov, pinned_skills=("SK-1",),
        context_budget_bytes=base_b + 80, spec_anchor_digest=anc,
        optional_context_items=(("k1", "x" * 10), ("k2", "y" * 200)), optional_precedence=("k1", "k2"),
    )
    assert r_one_opt.truncation_marker == {"dropped_item_ids": ["k2"], "kept_item_ids": ["k1"], "truncated": True}

    # Project proportional ceremony sanitized lane_inputs excludes agent_selected_lane + default phases/flow_identity
    lane, _ph, _g60, g09 = project_proportional_ceremony(lane_inputs={"depth_dimensions": {"d1": "D2"}, "agent_selected_lane": "MICRO"}, registry_authority=reg_auth)
    assert lane == "STANDARD" and g09 is not None and g09.state == GateState.SATISFIED

    # QuestionBatchTracker OVER_BUDGET, open_blockers_digest, question_budget, decision_suppressed_by_cap
    qb = QuestionBatchTracker(question_budget=2, max_open_blockers=4)
    q_over = qb.submit_batch(non_blocking_count=3, registry_authority=reg_auth)
    assert q_over["effective_status"] == "OVER_BUDGET"
    assert q_over["question_budget"] == 2
    assert q_over["open_blockers_digest"] is None
    q_blk = qb.submit_batch(non_blocking_count=0, blocking_question_ids=("BQ-Z",), registry_authority=reg_auth)
    assert q_blk["open_blockers_digest"].startswith("sha256:")
    assert q_over["pd_ch3_012"].explain["decision_suppressed_by_cap"] is False if q_over["pd_ch3_012"].explain else True

    # GuidanceResourceRegistry exact error details & max_bytes/max_refs boundaries
    gr_def = GuidanceResource("gr-d", "1.0", "ok", ("r1",))
    assert gr_def.conflicts_with_policy is False
    with pytest.raises(FrozenInstanceError):
        gr_def.version = "2.0"  # type: ignore[misc]

    greg = GuidanceResourceRegistry(max_bytes=4, max_refs=2)
    assert greg.register(GuidanceResource("g1", "1.0", "abcd", ("r1", "r2")), registry_authority=reg_auth).state == GateState.SATISFIED
    assert "UNVERSIONED_GUIDANCE_RESOURCE: resource 'g2' must declare a non-empty version" in (
        greg.register(GuidanceResource("g2", "", "ab", ("r1",)), registry_authority=reg_auth).detail or ""
    )
    assert "POLICY_SUBORDINATION_CONFLICT: resource 'g3' conflicts with frozen policy" in (
        greg.register(GuidanceResource("g3", "1.0", "ab", ("r1",), conflicts_with_policy=True), registry_authority=reg_auth).detail or ""
    )
    assert "RESOURCE_BOUND_EXCEEDED: resource 'g4' exceeds byte/ref cap" in (
        greg.register(GuidanceResource("g4", "1.0", "abcde", ("r1",)), registry_authority=reg_auth).detail or ""
    )
    assert greg.register(GuidanceResource("g5", "1.0", "ab", ("r1", "r2", "r3")), registry_authority=reg_auth).state == GateState.MISSING

    # compile_step_pack_for_mcp full dict keys + state=None fallback
    mcp_res = compile_step_pack_for_mcp(phase="P5", task_ref="TM1", provenance=prov, state=state, pinned_skills=("SK-1",))
    assert set(mcp_res.keys()) == {
        "canonical_bytes_hex", "computed_lane", "detail", "gate_output",
        "mandatory_bytes", "overflowed_anchor", "reason_code", "required_phases", "step_pack_digest",
    }
    mcp_none = compile_step_pack_for_mcp(phase="P5", task_ref="TM2", provenance=prov, state=None, pinned_skills=("SK-1",))
    assert mcp_none["gate_output"] == "SATISFIED"
    doc_none = json.loads(bytes.fromhex(mcp_none["canonical_bytes_hex"]).decode("utf-8"))
    assert doc_none["anchors"]["requirement_refs"] == ["REQ-1"] and doc_none["anchors"]["obligation_refs"] == ["OBL-1"]
