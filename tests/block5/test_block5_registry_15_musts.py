"""Strict per-MUST parametrized tests (positive, asserted-reason negative, true twin, unauthorized) & Table M generator."""
from __future__ import annotations

import pathlib
import sys
import tempfile
import time
from typing import Any, Callable, Dict, List, Tuple

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
for _p in (REPO_ROOT, REPO_ROOT / "src", REPO_ROOT / "10-CONFORMANCE", REPO_ROOT / "20-RUNTIME"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import sclass_semantics_v6_0_1 as S  # noqa: E402
from sclass_runtime_v6_0_1 import SClassControlPlane, SQLiteEventStore, command_signature_message  # noqa: E402
from sclass.guidance.developer_actions import (  # noqa: E402
    DeveloperActionService,
    IDEHostCapabilityDeclaration,
    PrincipalDirectory,
    PrincipalRecord,
)
from sclass.guidance.producers import (  # noqa: E402
    BLOCK5_MUST_IDS,
    BLOCK5_MUST_PRODUCERS,
    produce_pd_ch2_060,
    produce_pd_ch2_063,
    produce_pd_ch3_003,
    produce_pd_ch3_007,
    produce_pd_ch3_009,
    produce_pd_ch3_012,
    produce_pd_ch3_018,
    produce_pd_ch4_007,
    produce_pd_ch7_008,
    produce_pd_ch7_009,
    produce_pd_ch7_011,
    produce_pd_ch7_012,
    produce_pd_ch7_013,
    produce_pd_ch7_014,
    produce_pd_ch7_016,
)
from sclass.guidance.provenance import resolve_state_binding_provenance  # noqa: E402
from sclass.guidance.steppack import GuidanceResource  # noqa: E402
from sclass.product.gate import GateOutput, GateState  # noqa: E402
from sclass.product.registry import evaluate, list_musts, release_verdict  # noqa: E402
from tests.block5.test_mcp_wire_contract import _make_deterministic_conformance_state, _make_envelope  # noqa: E402
from tests.helpers.qualification_helpers import test_only_registry_authority  # noqa: E402

EXPECTED_NEEDS_ENGINE_11 = frozenset({
    "PD-CH2-034",
    "PD-CH2-036",
    "PD-CH2-039",
    "PD-CH2-042",
    "PD-CH2-047",
    "PD-CH4-002",
    "PD-CH9-007",
    "PD-F1-004",
    "PD-F7-003",
    "PD-F7-004",
    "PD-F7-006",
})

# Explicit Table M producer classification per N3/N5:
# Decision-based StepPack projections read canonical state that frozen reducer omits (TD-22);
# DeveloperActionService commits approve/reject/escalate while waive stays blocked (TD-23).
TABLE_M_STATUS_OVERRIDES: Dict[str, str] = {
    "PD-CH3-003": "PRODUCER READY; INPUT FROM HAND-BUILT CANONICAL STATE (TD-22)",
    "PD-CH3-007": "PRODUCER READY; INPUT FROM HAND-BUILT CANONICAL STATE (TD-22)",
    "PD-CH3-018": "PRODUCER READY; INPUT FROM HAND-BUILT CANONICAL STATE (TD-22)",
    "PD-CH7-013": "APPROVE/REJECT/ESCALATE COMMITTED; WAIVE BLOCKED (TD-23)",
}

TABLE_M_INPUT_SOURCES: Dict[str, str] = {
    "PD-CH7-009": "TransportIdempotencyStore replay/conflict outcomes",
    "PD-CH7-012": "SessionRegistry + detect_transport_authority_claim",
    "PD-CH7-016": "MCPRequestEnvelope / MCPResponseEnvelope pair",
    "PD-CH2-060": "F4 compute_lane P0..P11 ceremony schedule",
    "PD-CH2-063": "QuestionBatchTracker counter + open blockers digest",
    "PD-CH3-003": "Hand-built canonical Decision in EngineeringState (TD-22)",
    "PD-CH3-007": "Hand-built canonical Decision+Outcome in EngineeringState (TD-22)",
    "PD-CH3-009": "F4 compute_lane ignoring agent_selected_lane",
    "PD-CH3-012": "QuestionBatchTracker interruption budget state",
    "PD-CH3-018": "Hand-built canonical DecisionOutcome digest + created_by (TD-22)",
    "PD-CH4-007": "Canonical StateBindingProvenance after deleted transcript",
    "PD-CH7-008": "GuidanceResourceRegistry bounded/versioned resource",
    "PD-CH7-011": "IDEHostCapabilityDeclaration E0/E1/E2 matrix",
    "PD-CH7-013": "ControlPlane.submit (approve/reject/escalate) + replay (waive TD-23)",
    "PD-CH7-014": "NotificationProjector canonical GateOutput projections",
}


def test_registry_allocation_and_master_line_mapping_for_all_15_musts() -> None:
    """All 15 Block 5 MUSTs have needs_engine=False, registered producers, and Master Design line anchors."""
    entries = {e.must_id: e for e in list_musts()}
    needs_eng = {e.must_id for e in list_musts() if e.needs_engine}
    assert needs_eng == EXPECTED_NEEDS_ENGINE_11

    master_text = (REPO_ROOT / "docs/design/S-CLASS-v6.0.2-MASTER-PRODUCT-DESIGN.md").read_text(encoding="utf-8")
    assert len(BLOCK5_MUST_IDS) == 15
    assert set(BLOCK5_MUST_PRODUCERS.keys()) == set(BLOCK5_MUST_IDS)

    for mid in BLOCK5_MUST_IDS:
        assert mid in entries, f"Missing {mid} from registry"
        assert entries[mid].needs_engine is False
        assert entries[mid].block == "Block 5"
        assert mid in master_text, f"Missing {mid} in MASTER-PRODUCT-DESIGN"


def _build_per_must_case(
    must_id: str,
    tmp_path: pathlib.Path,
) -> Tuple[
    Callable[[], GateOutput],
    Tuple[Callable[[], GateOutput], GateState, str],
    Tuple[Callable[[], GateOutput], GateState, str],
    Any,
    Callable[[], None],
]:
    reg_auth = test_only_registry_authority()
    state, lineage = _make_deterministic_conformance_state("ws-b5-reg")
    prov = resolve_state_binding_provenance(state, execution_generation=1, governing_budget_lineage_id=lineage.lineage_id)
    assert prov.status == "SOURCED" and prov.binding is not None

    dec_opt = S.DecisionOption("opt-feat", "Feature branch", 10, 9000)
    dec = S.Decision("dec-r1", "Scope change?", (dec_opt,), "opt-feat", "Approved", ("CON-1",), (), "6.0.1", "scope", (), None, "human-dev-1")
    out = S.DecisionOutcome("dec-r1", "APPROVED", 10, 9000, S.UtcInstant(20))
    st_dec = S.replace(
        state,
        decisions=S.FrozenMap.from_items(((dec.decision_id, dec),)),
        decision_outcomes=S.FrozenMap.from_items(((out.decision_id, out),)),
    )

    cleanups: List[Callable[[], None]] = []

    def _cleanup() -> None:
        for fn in cleanups:
            fn()

    req_ok = _make_envelope("status", {"task_ref": "TASK-10"})
    resp_ok = {
        "protocol_version": "1.0",
        "request_id": "req-1",
        "result": "OK",
        "next_action": "NONE",
        "resource_refs": ["sclass://status/ok"],
        "gate_output": {"state": "SATISFIED", "failures": [], "explain": {"blocked": []}},
        "error": None,
        "authority_class": "PROJECTION",
    }

    if must_id == "PD-CH7-009":
        return (
            lambda: produce_pd_ch7_009(idempotent_replay_bytes_equal=True, conflict_detected=False, version_conflict_typed_error=True, registry_authority=reg_auth),
            (lambda: produce_pd_ch7_009(idempotent_replay_bytes_equal=False, conflict_detected=False, version_conflict_typed_error=True, registry_authority=reg_auth), GateState.MISSING, "not idempotent under request identity"),
            (lambda: produce_pd_ch7_009(idempotent_replay_bytes_equal=True, conflict_detected=True, version_conflict_typed_error=False, registry_authority=reg_auth), GateState.MISSING, "Version conflict failed to return typed protocol error"),
            reg_auth,
            _cleanup,
        )

    if must_id == "PD-CH7-012":
        valid_bindings = {
            "task_id": "TASK-10",
            "target_snapshot": state.workspace_snapshot_id,
            "canonical_revision": state.work_graph.revision_id,
            "pinned_skill_digests": ["sha256:" + "1" * 64],
            "pinned_pack_digests": ["sha256:" + "2" * 64],
        }
        twin_bindings = {k: v for k, v in valid_bindings.items() if k != "pinned_pack_digests"}
        return (
            lambda: produce_pd_ch7_012(session_bindings=valid_bindings, transport_claims_canonical_authority=False, registry_authority=reg_auth),
            (lambda: produce_pd_ch7_012(session_bindings=valid_bindings, transport_claims_canonical_authority=True, registry_authority=reg_auth), GateState.MISSING, "transport_claims_canonical_authority must be explicitly False"),
            (lambda: produce_pd_ch7_012(session_bindings=twin_bindings, transport_claims_canonical_authority=False, registry_authority=reg_auth), GateState.MISSING, "missing required binding: pinned_pack_digests"),
            reg_auth,
            _cleanup,
        )

    if must_id == "PD-CH7-016":
        return (
            lambda: produce_pd_ch7_016(raw_request=req_ok, response_envelope=resp_ok, registry_authority=reg_auth),
            (lambda: produce_pd_ch7_016(raw_request={**req_ok, "protocol_version": "9.9"}, response_envelope=resp_ok, registry_authority=reg_auth), GateState.MISSING, "Unsupported wire protocol version"),
            (lambda: produce_pd_ch7_016(raw_request={**req_ok, "task_ref": None}, response_envelope=resp_ok, registry_authority=reg_auth), GateState.MISSING, "Wire request missing canonical task or session reference"),
            reg_auth,
            _cleanup,
        )

    if must_id == "PD-CH2-060":
        return (
            lambda: produce_pd_ch2_060(lane_inputs={"depth_dimensions": {"d1": "D2"}}, defect_origin_phase="P2", replay_start_phase="P2", registry_authority=reg_auth),
            (lambda: produce_pd_ch2_060(lane_inputs={"depth_dimensions": {"d1": "D2"}}, defect_origin_phase="P2", replay_start_phase="P5", registry_authority=reg_auth), GateState.MISSING, "routes to mismatched replay start"),
            (lambda: produce_pd_ch2_060(lane_inputs={"depth_dimensions": {"d1": "D2"}}, defect_origin_phase="", replay_start_phase="P2", registry_authority=reg_auth), GateState.MISSING, "defect_origin_phase must be provided"),
            reg_auth,
            _cleanup,
        )

    if must_id == "PD-CH2-063":
        return (
            lambda: produce_pd_ch2_063(question_budget=5, non_blocking_count=5, treated_as_complete=False, registry_authority=reg_auth),
            (lambda: produce_pd_ch2_063(question_budget=5, non_blocking_count=6, blocking_question_ids=("Q-1",), treated_as_complete=True, registry_authority=reg_auth), GateState.MISSING, "unresolved blockers must remain open"),
            (lambda: produce_pd_ch2_063(question_budget=5, non_blocking_count=2, blocking_question_ids=("Q-1",), treated_as_complete=True, registry_authority=reg_auth), GateState.MISSING, "Cannot mark completion as treated_as_complete=True while unresolved open_blockers remain"),
            reg_auth,
            _cleanup,
        )

    if must_id == "PD-CH3-003":
        return (
            lambda: produce_pd_ch3_003(state=st_dec, decision_id="dec-r1", scope_changed=True, human_confirmed=True, registry_authority=reg_auth),
            (lambda: produce_pd_ch3_003(state=st_dec, decision_id="dec-missing", scope_changed=True, human_confirmed=True, registry_authority=reg_auth), GateState.MISSING, "not entered in canonical Decision"),
            (lambda: produce_pd_ch3_003(state=st_dec, decision_id="dec-r1", scope_changed=True, human_confirmed=False, registry_authority=reg_auth), GateState.BLOCKED_ON_HUMAN, "Absent human confirmation blocks scope change"),
            reg_auth,
            _cleanup,
        )

    if must_id == "PD-CH3-007":
        return (
            lambda: produce_pd_ch3_007(state=st_dec, decision_id="dec-r1", projected_work_type="FEATURE", agent_override_attempted=False, registry_authority=reg_auth),
            (lambda: produce_pd_ch3_007(state=st_dec, decision_id="dec-r1", projected_work_type="FEATURE", agent_override_attempted=True, registry_authority=reg_auth), GateState.MISSING, "Agent-only work-type label change rejected"),
            (lambda: produce_pd_ch3_007(state=st_dec, decision_id="dec-r1", projected_work_type="UNSUPPORTED_KIND", agent_override_attempted=False, registry_authority=reg_auth), GateState.MISSING, "Invalid projected work type"),
            reg_auth,
            _cleanup,
        )

    if must_id == "PD-CH3-009":
        return (
            lambda: produce_pd_ch3_009(lane_inputs={"depth_dimensions": {"d1": "D2"}}, contract_tests_present=True, registry_authority=reg_auth),
            (lambda: produce_pd_ch3_009(lane_inputs={"depth_dimensions": {"d1": "D2"}}, contract_tests_present=False, registry_authority=reg_auth), GateState.MISSING, "omits required contract test"),
            (lambda: evaluate("PD-CH3-009", {"flow_identity": "steppack-lane-STANDARD", "contract_tests_present": True, "computed_lane": "STANDARD_LANE", "agent_selected_lane": True}, authority=reg_auth), GateState.MISSING, "Policy-computed lane bypassed by agent-selected lane"),
            reg_auth,
            _cleanup,
        )

    if must_id == "PD-CH3-012":
        return (
            lambda: produce_pd_ch3_012(question_budget=5, non_blocking_count=5, registry_authority=reg_auth),
            (lambda: produce_pd_ch3_012(question_budget=5, non_blocking_count=6, blocking_question_ids=("Q-1",), registry_authority=reg_auth), GateState.BLOCKED_ON_HUMAN, "suppressed by turn/token budget cap"),
            (lambda: produce_pd_ch3_012(question_budget=5, non_blocking_count=5, interruption_budget_attested=False, registry_authority=reg_auth), GateState.MISSING, "interruption_budget_exceeded must be explicitly False"),
            reg_auth,
            _cleanup,
        )

    if must_id == "PD-CH3-018":
        dec_agent = S.replace(dec, created_by="agent-bot-1")
        st_dec_agent = S.replace(
            st_dec,
            decisions=S.FrozenMap.from_items(((dec_agent.decision_id, dec_agent),)),
        )
        return (
            lambda: produce_pd_ch3_018(state=st_dec, decision_id="dec-r1", clarification_id="clr-1", is_model_inference=False, is_silent=False, registry_authority=reg_auth),
            (lambda: produce_pd_ch3_018(state=st_dec, decision_id="dec-r1", clarification_id="clr-1", is_model_inference=True, is_silent=False, registry_authority=reg_auth), GateState.MISSING, "relies on model inference/silence"),
            (lambda: produce_pd_ch3_018(state=st_dec_agent, decision_id="dec-r1", clarification_id="clr-1", is_model_inference=False, is_silent=False, registry_authority=reg_auth), GateState.MISSING, "recorded by an agent-reachable key rather than authorized human"),
            reg_auth,
            _cleanup,
        )

    if must_id == "PD-CH4-007":
        return (
            lambda: produce_pd_ch4_007(phase="P5", task_ref="TASK-10", provenance=prov, pinned_skills=("SK-1",), context_budget_bytes=4096, spec_anchor_digest=str(prov.binding.target_snapshot_digest), pinned_guidance_digests=("SK-1",), registry_authority=reg_auth),
            (lambda: produce_pd_ch4_007(phase="P5", task_ref="TASK-10", provenance=prov, pinned_skills=("SK-1",), context_budget_bytes=4096, spec_anchor_digest=str(prov.binding.target_snapshot_digest), transcript_only_authority=True, pinned_guidance_digests=("SK-1",), registry_authority=reg_auth), GateState.MISSING, "TRANSCRIPT_ONLY_AUTHORITY_REJECTED"),
            (lambda: produce_pd_ch4_007(phase="P5", task_ref="TASK-10", provenance=prov, pinned_skills=("SK-1",), context_budget_bytes=4096, spec_anchor_digest=str(prov.binding.target_snapshot_digest), pinned_guidance_digests=(), registry_authority=reg_auth), GateState.MISSING, "EMPTY_PINNED_GUIDANCE_DIGESTS"),
            reg_auth,
            _cleanup,
        )

    if must_id == "PD-CH7-008":
        return (
            lambda: produce_pd_ch7_008(resource=GuidanceResource("gr-ok", "1.0", "ok", ("r1",), conflicts_with_policy=False), registry_authority=reg_auth),
            (lambda: produce_pd_ch7_008(resource=GuidanceResource("gr-bad", "1.0", "bad", ("r1",), conflicts_with_policy=True), registry_authority=reg_auth), GateState.MISSING, "POLICY_SUBORDINATION_CONFLICT"),
            (lambda: produce_pd_ch7_008(resource=GuidanceResource("gr-unver", "", "ok", ("r1",), conflicts_with_policy=False), registry_authority=reg_auth), GateState.MISSING, "UNVERSIONED_GUIDANCE_RESOURCE"),
            reg_auth,
            _cleanup,
        )

    if must_id == "PD-CH7-011":
        return (
            lambda: produce_pd_ch7_011(declaration=IDEHostCapabilityDeclaration("vscode", "1.95", "E1", True), registry_authority=reg_auth),
            (lambda: produce_pd_ch7_011(declaration=IDEHostCapabilityDeclaration("vscode", "1.95", "E1", False), registry_authority=reg_auth), GateState.MISSING, "HOST_NOT_QUALIFIED"),
            (lambda: produce_pd_ch7_011(declaration=IDEHostCapabilityDeclaration("vscode", "1.95", "E9", True), registry_authority=reg_auth), GateState.MISSING, "INVALID_CAPABILITY_TIER"),
            reg_auth,
            _cleanup,
        )

    if must_id == "PD-CH7-013":
        db_path = tmp_path / "reg_dev.sqlite"
        store = SQLiteEventStore(str(db_path))
        cleanups.append(store.close)
        cp = SClassControlPlane(store)
        priv = Ed25519PrivateKey.generate()
        cp.keys.add_root("root-r")
        cp.keys.register("key-r", "root-r", priv.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw))
        svc = DeveloperActionService(cp, PrincipalDirectory((PrincipalRecord("human-r", S.ActorKind.HUMAN, "human-r", "key-r"),)))
        human_actor = S.ActorIdentity("human-r", S.ActorKind.HUMAN, None)
        raw_cmd = S.Command(
            command_id="cmd-reg-esc",
            workspace_id="ws-b5-reg",
            actor=human_actor,
            event_type=S.EventType.DECISION_CREATED,
            payload=S.FrozenMap.from_items((("decision", dec),)),
            expected_head=S.GENESIS_EVENT_HASH,
            actor_signature=None,
            aggregate_id="dec-r1",
        )
        signed_cmd = S.replace(raw_cmd, actor_signature=S.SignatureBlock("ed25519", "key-r", "root-r", "c1", priv.sign(command_signature_message(raw_cmd))))
        forged_cmd = S.replace(
            raw_cmd,
            command_id="cmd-reg-esc-forged",
            actor_signature=S.SignatureBlock("ed25519", "key-r", "root-r", "c1", b"\x01" * 64),
        )
        return (
            lambda: produce_pd_ch7_013(service=svc, action="escalate", principal_id="human-r", command=signed_cmd, registry_authority=reg_auth),
            (lambda: produce_pd_ch7_013(service=svc, action="escalate", principal_id="agent-1", command=signed_cmd, registry_authority=reg_auth), GateState.MISSING, "NOT_AUTHORIZED"),
            (lambda: produce_pd_ch7_013(service=svc, action="escalate", principal_id="human-r", command=forged_cmd, registry_authority=reg_auth), GateState.MISSING, "CONTROL_PLANE_DENIED"),
            reg_auth,
            _cleanup,
        )

    assert must_id == "PD-CH7-014"
    g_src = (("PD-CH7-016", "ENV", GateOutput(GateState.SATISFIED, "PD-CH7-016", "ok")),)
    return (
        lambda: produce_pd_ch7_014(gate_projections=g_src, binding_digest=str(prov.binding_digest), registry_authority=reg_auth),
        (lambda: produce_pd_ch7_014(gate_projections=g_src, binding_digest=str(prov.binding_digest), model_text_source=False, implies_approval_on_model_message=True, registry_authority=reg_auth), GateState.MISSING, "implies_approval_on_model_message must be explicitly False"),
        (lambda: produce_pd_ch7_014(gate_projections=g_src, binding_digest=str(prov.binding_digest), model_text_source=True, implies_approval_on_model_message=False, registry_authority=reg_auth), GateState.MISSING, "not derived from gate projections"),
        reg_auth,
        _cleanup,
    )


@pytest.mark.parametrize("must_id", BLOCK5_MUST_IDS, ids=list(BLOCK5_MUST_IDS))
def test_block5_must_pos_neg_twin_and_authority(must_id: str, tmp_path: pathlib.Path) -> None:
    """Per-MUST check: positive SATISFIED, negative with asserted condition, true twin flip, unauthorized."""
    pos_fn, (neg_fn, neg_state, neg_sub), (twin_fn, twin_state, twin_sub), _reg_auth, cleanup = _build_per_must_case(must_id, tmp_path)
    try:
        pos_out = pos_fn()
        assert pos_out.state == GateState.SATISFIED, f"{must_id} positive failed: {pos_out}"

        neg_out = neg_fn()
        assert neg_out.state == neg_state, f"{must_id} negative state mismatch: {neg_out}"
        assert neg_sub in neg_out.detail, f"{must_id} negative detail {neg_out.detail!r} missing {neg_sub!r}"

        twin_out = twin_fn()
        assert twin_out.state == twin_state, f"{must_id} twin state mismatch: {twin_out}"
        assert twin_sub in twin_out.detail, f"{must_id} twin detail {twin_out.detail!r} missing {twin_sub!r}"
        assert neg_sub != twin_sub, f"{must_id} negative and twin asserted reason substrings must differ: {neg_sub!r}"
        assert neg_out.detail != twin_out.detail, f"{must_id} negative and twin details must differ: {neg_out.detail!r}"

        unauth_out = evaluate(must_id, {}, authority=object())
        assert unauth_out.state == GateState.MISSING
        assert "missing_or_invalid_authority" in unauth_out.detail
    finally:
        cleanup()


def test_release_verdict_partial_on_block5_subset() -> None:
    """release_verdict returns PARTIAL (complete=False) when evaluating a proper subset of 195 MUSTs."""
    reg_auth = test_only_registry_authority()
    rv = release_verdict(
        {"PD-CH7-009": {"idempotent_under_request_identity": True, "conflict_detected": False, "version_conflict_typed_error": True}},
        authority=reg_auth,
        required=("PD-CH7-009",),
    )
    assert rv.verdict == "PARTIAL"
    assert rv.complete is False


def collect_table_m_rows() -> List[Dict[str, str]]:
    """Execute all 15 parametrized MUST checks and return script-verified Table M rows."""
    entries = {e.must_id: e for e in list_musts()}
    master_lines = (REPO_ROOT / "docs/design/S-CLASS-v6.0.2-MASTER-PRODUCT-DESIGN.md").read_text(encoding="utf-8").splitlines()
    rows: List[Dict[str, str]] = []
    with tempfile.TemporaryDirectory() as td:
        base_tmp = pathlib.Path(td)
        for mid in BLOCK5_MUST_IDS:
            sub = base_tmp / mid
            sub.mkdir()
            pos_fn, (neg_fn, neg_state, neg_sub), (twin_fn, twin_state, twin_sub), _auth, cleanup = _build_per_must_case(mid, sub)
            try:
                p = pos_fn()
                n = neg_fn()
                t = twin_fn()
                u = evaluate(mid, {}, authority=object())
                assert p.state == GateState.SATISFIED
                assert n.state == neg_state and neg_sub in n.detail
                assert t.state == twin_state and twin_sub in t.detail
                assert neg_sub != twin_sub and n.detail != t.detail
                assert u.state == GateState.MISSING and "missing_or_invalid_authority" in u.detail
            finally:
                cleanup()

            e = entries[mid]
            b = BLOCK5_MUST_PRODUCERS[mid]
            m_line = next(i for i, txt in enumerate(master_lines, 1) if mid in txt)
            rows.append({
                "must_id": mid,
                "wi": e.wi,
                "master_line": str(m_line),
                "producer": f"{b.producer_module}:{b.producer_name}",
                "evaluator": f"{e.module}.{e.function_name}",
                "input_source": TABLE_M_INPUT_SOURCES[mid],
                "test_id": f"tests/block5/test_block5_registry_15_musts.py::test_block5_must_pos_neg_twin_and_authority[{mid}]",
                "negative_reason": neg_sub,
                "twin_reason": twin_sub,
                "status": TABLE_M_STATUS_OVERRIDES.get(mid, "REAL PRODUCER"),
            })
    return rows
