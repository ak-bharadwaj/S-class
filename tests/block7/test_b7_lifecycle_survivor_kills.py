"""Targeted behavioural survivor-kill tests for lifecycle phases, t0_inputs, and MCP handlers (SD-8, zero mocks)."""
from __future__ import annotations

import pathlib

from sclass.lifecycle.phases.p11 import run_p11
from sclass.lifecycle.phases.p7 import run_p7
from sclass.lifecycle import t0_inputs as t0i
from sclass.mcp.wire.handlers import MCPWireRouter
from sclass.product.gate import GateState
from tests.block7.test_7e_real_path import _env, _make_canonical_state
from tests.helpers.qualification_helpers import test_only_registry_authority

_REG_AUTH = test_only_registry_authority()
_DIG = "sha256:" + "a" * 64
_DIG2 = "sha256:" + "b" * 64


def test_p7_boundary_raw_digest_ordering_and_adapter_refs() -> None:
    res_bad = run_p7(
        evidence_identity_bound=True,
        current_target_bound=True,
        current_step_bound=True,
        adapter_name="pytest",
        independence_level=2,
        required_floor=1,
        depth="D2",
        evidence_digest=_DIG,
        current_code_digest=_DIG,
        recorded_evaluation_instant=100,
        evidence_recorded_at=100,
        rerun_results=("PASS", "PASS"),
        rerun_cap=1,
        has_execution_claim=True,
        has_structured_results=True,
        raw_result_digest="not-a-digest",
        adapter_refs={"PD-CH2-045": {"adapter_id": "a1", "adapter_digest": _DIG, "category": "test-runner"}},
        authority=_REG_AUTH,
    )
    by_mid = dict(res_bad.gate_outputs)
    assert by_mid["PD-CH4-002"].state is GateState.MISSING
    assert by_mid["PD-CH4-002"].must_id == "PD-CH4-002"
    assert by_mid["PD-CH4-002"].failures == ["MISSING[PD-CH4-002]"]
    order = [mid for mid, _ in res_bad.gate_outputs]
    assert order.index("PD-CH2-045") < order.index("PD-CH2-050")
    assert order.count("PD-CH2-045") == 1
    assert by_mid["PD-CH2-045"].must_id == "PD-CH2-045" or by_mid["PD-CH2-045"].state is not None

    res_one = run_p7(
        evidence_identity_bound=True,
        current_target_bound=True,
        current_step_bound=True,
        adapter_name="pytest",
        independence_level=2,
        required_floor=1,
        depth="D2",
        evidence_digest=_DIG,
        current_code_digest=_DIG,
        recorded_evaluation_instant=100,
        evidence_recorded_at=100,
        rerun_results=("PASS",),
        rerun_cap=None,
        has_execution_claim=True,
        has_structured_results=True,
        raw_result_digest=_DIG,
        authority=_REG_AUTH,
    )
    by_mid_one = dict(res_one.gate_outputs)
    assert by_mid_one["PD-CH2-050"].state is GateState.MISSING
    assert by_mid_one["PD-CH4-002"].state is GateState.MISSING
    assert by_mid_one["PD-CH4-002"].detail == "ENGINE_NOT_QUALIFIED"
    assert "canonical non-zero sha256" in by_mid["PD-CH4-002"].detail


def test_p11_noncanonical_digest_forced_missing() -> None:
    res = run_p11(
        digest_binding="not-canonical",
        source_event_ref="ev-1",
        terminal_state="COMPLETE",
        proposed_action="propose_p0_reentry",
        authority=_REG_AUTH,
    )
    out = dict(res.gate_outputs)["PD-CH2-054"]
    assert out.state is GateState.MISSING
    assert out.must_id == "PD-CH2-054"
    assert out.failures == ["MISSING[PD-CH2-054]"]
    assert res.artifacts["digest_binding_valid"] is False


def test_mcp_handlers_pin_resolver_and_blocked_envelopes(tmp_path: pathlib.Path) -> None:
    (tmp_path / "mod.py").write_text("x = 1\n", encoding="utf-8")
    state, lineage = _make_canonical_state(tmp_path, ws_id="ws-kill")
    so_pl = {
        "task_ref": "TASK-1",
        "principal_ref": "human:alice",
        "target_snapshot_ref": state.workspace_snapshot_id,
        "requested_capabilities": ["guidance.read"],
    }
    ns_pl = {"phase": "P5", "task_ref": "TASK-1", "last_gate_digest": "sha256:" + "a" * 64}

    router_none = MCPWireRouter(db_path=tmp_path / "none.sqlite", workspace_id="ws-kill")
    try:
        router_none.set_pack_resolver(lambda: "not-a-mapping")  # type: ignore[arg-type,return-value]
        assert router_none._resolve_current_pins() is None
        resp_none = router_none.handle_request(
            _env("session_open", so_pl, req_id="req-none", idem="i-none"),
            canonical_state=state,
            governing_budget_lineage_id=lineage.lineage_id,
        )
        env_none = resp_none.envelope
        assert env_none["result"] == "BLOCKED"
        assert env_none["next_action"] == "RESOLVE_KNOWLEDGE_PACKS"
        assert env_none["error"]["code"] == "ADAPTER_UNAVAILABLE"
        assert env_none["error"]["retryable"] is False
        assert "PINNED_PACKS_UNAVAILABLE" in env_none["error"]["message"]
        # next_step blocked with REFRESH_KNOWLEDGE_PACK_PINS
        resp_ns = router_none.handle_request(
            _env("next_step", ns_pl, req_id="req-ns", idem="i-ns"),
            canonical_state=state,
            governing_budget_lineage_id=lineage.lineage_id,
        )
        assert resp_ns.envelope["result"] == "BLOCKED"
        assert resp_ns.envelope["next_action"] == "REFRESH_KNOWLEDGE_PACK_PINS"
        assert resp_ns.envelope["error"]["code"] == "ADAPTER_UNAVAILABLE"
        assert resp_ns.envelope["error"]["retryable"] is False
    finally:
        router_none.close()

    router_rev = MCPWireRouter(db_path=tmp_path / "rev.sqlite", workspace_id="ws-kill")
    try:
        router_rev.set_pack_resolver(lambda: {
            "skill_digests": (), "pack_digests": (), "resolution_status": "REVOKED",
            "projection_state": "REVOKED", "trusted": False, "revoked": True, "reasons": ("revoked",),
        })
        pins_rev = router_rev._resolve_current_pins()
        assert pins_rev is not None
        assert pins_rev["revoked"] is True
        assert pins_rev["trusted"] is False
        assert pins_rev["projection_state"] == "REVOKED"
        assert pins_rev["reasons"] == ("revoked",)
        resp_rev = router_rev.handle_request(
            _env("session_open", so_pl, req_id="req-rev", idem="i-rev"),
            canonical_state=state,
            governing_budget_lineage_id=lineage.lineage_id,
        )
        env_rev = resp_rev.envelope
        assert env_rev["result"] == "BLOCKED"
        assert env_rev["error"]["code"] == "STALE_BINDING"
        assert env_rev["error"]["retryable"] is False
        assert "PACK_REVOKED" in env_rev["error"]["message"]
        # next_step blocked with STALE_BINDING on revocation
        resp_ns_rev = router_rev.handle_request(
            _env("next_step", ns_pl, req_id="req-nsr", idem="i-nsr"),
            canonical_state=state,
            governing_budget_lineage_id=lineage.lineage_id,
        )
        assert resp_ns_rev.envelope["error"]["code"] == "STALE_BINDING"
        assert "PACK_REVOKED" in resp_ns_rev.envelope["error"]["message"]
        assert resp_ns_rev.envelope["error"]["retryable"] is False
    finally:
        router_rev.close()

    router_inv = MCPWireRouter(db_path=tmp_path / "inv.sqlite", workspace_id="ws-kill")
    try:
        router_inv.set_pack_resolver(lambda: {"skill_digests": (), "pack_digests": ()})
        pins_inv = router_inv._resolve_current_pins()
        assert pins_inv is not None
        assert pins_inv["resolution_status"] == "INVALID"
        assert pins_inv["trusted"] is False
        assert pins_inv["revoked"] is False
        assert pins_inv["projection_state"] == ""
        assert pins_inv["reasons"] == ()
    finally:
        router_inv.close()

    router_half = MCPWireRouter(db_path=tmp_path / "half.sqlite", workspace_id="ws-kill", pinned_skill_digests=(_DIG,))
    try:
        assert router_half._resolve_current_pins() is None
    finally:
        router_half.close()

    router_exp = MCPWireRouter(
        db_path=tmp_path / "exp.sqlite", workspace_id="ws-kill",
        pinned_skill_digests=(_DIG,), pinned_pack_digests=(_DIG2,),
    )
    try:
        pins_exp = router_exp._resolve_current_pins()
        assert pins_exp is not None
        assert pins_exp["trusted"] is False
        assert pins_exp["resolution_status"] == "EXPLICIT_PIN"
        assert pins_exp["projection_state"] == ""
        assert pins_exp["reasons"] == ()
    finally:
        router_exp.close()


def test_t0_inputs_derive_p1_f7_policy_floor_and_graph_ratio() -> None:
    class _G:
        forward = {"target": ()}

    out_ok = t0i._derive_p1_f7_evidence(
        snap_dig_str=_DIG, policy_dig_str=_DIG2, egm_dig=None, egm_manifest_valid=None,
        target_rel="src/target.py", claimed_sym="fn", post_syms=["fn"], pre_syms=set(),
        import_graph=_G(), open_hiq=0, spec_id="s1",
        derived={"pack_policy_floor": 2, "depth": "D2", "is_exec": True, "finite_dom": True},
    )
    assert out_ok["discovery"]["policy_floor_respected"] is True
    assert out_ok["discovery"]["index_coverage_ratio"] == 1.0

    out_low = t0i._derive_p1_f7_evidence(
        snap_dig_str=_DIG, policy_dig_str=_DIG2, egm_dig=None, egm_manifest_valid=None,
        target_rel="src/target.py", claimed_sym="fn", post_syms=["fn"], pre_syms=set(),
        import_graph=_G(), open_hiq=0, spec_id="s1",
        derived={"pack_policy_floor": 3, "depth": "D2", "is_exec": True, "finite_dom": True},
    )
    assert out_low["discovery"]["policy_floor_respected"] is False

    out_none = t0i._derive_p1_f7_evidence(
        snap_dig_str=_DIG, policy_dig_str=_DIG2, egm_dig=None, egm_manifest_valid=None,
        target_rel="src/target.py", claimed_sym="fn", post_syms=["fn"], pre_syms=set(),
        import_graph=None, open_hiq=None, spec_id="s1",
        derived={"pack_policy_floor": 2, "depth": "X2", "is_exec": True, "finite_dom": True},
    )
    assert out_none["discovery"]["policy_floor_respected"] is None
    assert out_none["discovery"]["index_coverage_ratio"] is None
