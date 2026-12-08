"""Unified registry integration tests covering all 15 Block 5 MUSTs through real producers."""
from __future__ import annotations

import pathlib
import sys
import time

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
from sclass.product.registry import RegistryAuthority, evaluate, list_musts, release_verdict  # noqa: E402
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


def test_all_15_block5_musts_end_to_end_positive_negative_and_authority(tmp_path: pathlib.Path) -> None:
    """Every one of the 15 Block 5 MUSTs exercises positive, negative-with-reason, and authority checks."""
    reg_auth = test_only_registry_authority()
    bad_auth = object()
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

    # Real ControlPlane for PD-CH7-013
    db_path = tmp_path / "reg_dev.sqlite"
    store = SQLiteEventStore(str(db_path))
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

    try:
        cases = {
            "PD-CH7-009": (
                produce_pd_ch7_009(idempotent_replay_bytes_equal=True, conflict_detected=False, version_conflict_typed_error=True, registry_authority=reg_auth),
                produce_pd_ch7_009(idempotent_replay_bytes_equal=False, conflict_detected=True, version_conflict_typed_error=False, registry_authority=reg_auth),
            ),
            "PD-CH7-012": (
                produce_pd_ch7_012(
                    session_bindings={
                        "task_id": "TASK-10",
                        "target_snapshot": state.workspace_snapshot_id,
                        "canonical_revision": state.work_graph.revision_id,
                        "pinned_skill_digests": ["sha256:" + "1" * 64],
                        "pinned_pack_digests": ["sha256:" + "2" * 64],
                    },
                    transport_claims_canonical_authority=False,
                    registry_authority=reg_auth,
                ),
                produce_pd_ch7_012(session_bindings={}, transport_claims_canonical_authority=True, registry_authority=reg_auth),
            ),
            "PD-CH7-016": (
                produce_pd_ch7_016(raw_request=req_ok, response_envelope=resp_ok, registry_authority=reg_auth),
                produce_pd_ch7_016(raw_request={"protocol_version": "9.9"}, response_envelope=resp_ok, registry_authority=reg_auth),
            ),
            "PD-CH2-060": (
                produce_pd_ch2_060(lane_inputs={"depth_dimensions": {"d1": "D2"}}, defect_origin_phase="P2", replay_start_phase="P2", registry_authority=reg_auth),
                produce_pd_ch2_060(lane_inputs={"depth_dimensions": {"d1": "D2"}}, defect_origin_phase="P2", replay_start_phase="P5", registry_authority=reg_auth),
            ),
            "PD-CH2-063": (
                produce_pd_ch2_063(question_budget=5, non_blocking_count=5, treated_as_complete=False, registry_authority=reg_auth),
                produce_pd_ch2_063(question_budget=5, non_blocking_count=6, blocking_question_ids=("Q-1",), treated_as_complete=True, registry_authority=reg_auth),
            ),
            "PD-CH3-003": (
                produce_pd_ch3_003(state=st_dec, decision_id="dec-r1", scope_changed=True, human_confirmed=True, registry_authority=reg_auth),
                produce_pd_ch3_003(state=st_dec, decision_id="dec-missing", scope_changed=True, human_confirmed=True, registry_authority=reg_auth),
            ),
            "PD-CH3-007": (
                produce_pd_ch3_007(state=st_dec, decision_id="dec-r1", projected_work_type="FEATURE", agent_override_attempted=False, registry_authority=reg_auth),
                produce_pd_ch3_007(state=st_dec, decision_id="dec-r1", projected_work_type="FEATURE", agent_override_attempted=True, registry_authority=reg_auth),
            ),
            "PD-CH3-009": (
                produce_pd_ch3_009(lane_inputs={"depth_dimensions": {"d1": "D2"}}, contract_tests_present=True, registry_authority=reg_auth),
                produce_pd_ch3_009(lane_inputs={"depth_dimensions": {"d1": "D2"}}, contract_tests_present=False, registry_authority=reg_auth),
            ),
            "PD-CH3-012": (
                produce_pd_ch3_012(question_budget=5, non_blocking_count=5, registry_authority=reg_auth),
                produce_pd_ch3_012(question_budget=5, non_blocking_count=6, blocking_question_ids=("Q-1",), registry_authority=reg_auth),
            ),
            "PD-CH3-018": (
                produce_pd_ch3_018(state=st_dec, decision_id="dec-r1", clarification_id="clr-1", is_model_inference=False, is_silent=False, registry_authority=reg_auth),
                produce_pd_ch3_018(state=st_dec, decision_id="dec-r1", clarification_id="clr-1", is_model_inference=True, is_silent=False, registry_authority=reg_auth),
            ),
            "PD-CH4-007": (
                produce_pd_ch4_007(phase="P5", task_ref="TASK-10", provenance=prov, pinned_skills=("SK-1",), context_budget_bytes=4096, spec_anchor_digest=str(prov.binding.target_snapshot_digest), pinned_guidance_digests=("SK-1",), registry_authority=reg_auth),
                produce_pd_ch4_007(phase="P5", task_ref="TASK-10", provenance=prov, pinned_skills=("SK-1",), context_budget_bytes=4096, spec_anchor_digest=str(prov.binding.target_snapshot_digest), transcript_only_authority=True, pinned_guidance_digests=("SK-1",), registry_authority=reg_auth),
            ),
            "PD-CH7-008": (
                produce_pd_ch7_008(resource=GuidanceResource("gr-ok", "1.0", "ok", ("r1",), conflicts_with_policy=False), registry_authority=reg_auth),
                produce_pd_ch7_008(resource=GuidanceResource("gr-bad", "1.0", "bad", ("r1",), conflicts_with_policy=True), registry_authority=reg_auth),
            ),
            "PD-CH7-011": (
                produce_pd_ch7_011(declaration=IDEHostCapabilityDeclaration("vscode", "1.95", "E1", True), registry_authority=reg_auth),
                produce_pd_ch7_011(declaration=IDEHostCapabilityDeclaration("vscode", "1.95", "E1", False), registry_authority=reg_auth),
            ),
            "PD-CH7-013": (
                produce_pd_ch7_013(service=svc, action="escalate", principal_id="human-r", command=signed_cmd, registry_authority=reg_auth),
                produce_pd_ch7_013(service=svc, action="escalate", principal_id="agent-1", command=signed_cmd, registry_authority=reg_auth),
            ),
            "PD-CH7-014": (
                produce_pd_ch7_014(gate_projections=(("PD-CH7-016", "ENV", GateOutput(GateState.SATISFIED, "PD-CH7-016", "ok")),), binding_digest=str(prov.binding_digest), registry_authority=reg_auth),
                produce_pd_ch7_014(gate_projections=(("PD-CH7-016", "ENV", GateOutput(GateState.SATISFIED, "PD-CH7-016", "ok")),), binding_digest=str(prov.binding_digest), model_text_source=True, implies_approval_on_model_message=True, registry_authority=reg_auth),
            ),
        }

        assert set(cases.keys()) == set(BLOCK5_MUST_IDS)
        for mid, (pos_out, neg_out) in cases.items():
            assert pos_out.state == GateState.SATISFIED, f"{mid} positive failed: {pos_out}"
            assert neg_out.state in (GateState.MISSING, GateState.BLOCKED_ON_HUMAN), f"{mid} negative did not block: {neg_out}"
            assert bool(neg_out.detail.strip()), f"{mid} negative missing reason detail"
            unauth = evaluate(mid, {}, authority=bad_auth)
            assert unauth.state == GateState.MISSING
            assert "authority" in unauth.detail.lower()

        # ReleaseVerdict over all 15 fails when one fails, and is PARTIAL (complete=False) on 15-MUST subset
        partial_ev = {
            "PD-CH7-009": {"idempotent_under_request_identity": True, "conflict_detected": False, "version_conflict_typed_error": True},
        }
        rv = release_verdict(partial_ev, authority=reg_auth, required=("PD-CH7-009",))
        assert rv.verdict == "PARTIAL"
        assert rv.complete is False
    finally:
        store.close()
