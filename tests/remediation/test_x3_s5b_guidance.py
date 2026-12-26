"""X3 Session S5b behavioral kill tests for all 5 guidance modules.

Covers:
- src/sclass/guidance/wire_producers.py
- src/sclass/guidance/provenance.py
- src/sclass/guidance/developer_actions.py
- src/sclass/guidance/steppack.py
- src/sclass/guidance/producers.py
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import sys
from typing import Any

import pytest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
for _p in (REPO_ROOT, REPO_ROOT / "src", REPO_ROOT / "10-CONFORMANCE", REPO_ROOT / "20-RUNTIME"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import sclass_semantics_v6_0_1 as S  # noqa: E402
from sclass.guidance.developer_actions import (  # noqa: E402
    CONSEQUENTIAL_ACTION_KINDS,
    IDE_FALLBACK_MATRIX_SPEC,
    DeveloperActionService,
    IDEFallbackMatrix,
    IDEHostCapabilityDeclaration,
    NotificationProjector,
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
from sclass.guidance.provenance import (  # noqa: E402
    StateBindingProvenance,
    load_state_binding_provenance,
    resolve_state_binding_provenance,
)
from sclass.guidance.steppack import (  # noqa: E402
    ALL_PHASES_ORDERED,
    LANE_TO_CANONICAL_LANE_NAME,
    MAX_GUIDANCE_RESOURCE_BYTES,
    MAX_GUIDANCE_RESOURCE_REFS,
    MAX_OPEN_BLOCKERS,
    GuidanceResource,
    GuidanceResourceRegistry,
    QuestionBatchTracker,
    compile_canonical_step_pack,
    compile_step_pack_for_mcp,
    resume_canonical_step_pack,
)
from sclass_runtime_v6_0_1 import SClassControlPlane, SQLiteEventStore  # noqa: E402
from sclass.guidance.wire_producers import (  # noqa: E402
    evaluate_wire_envelope_must,
    evaluate_wire_idempotency_must,
    evaluate_wire_session_bindings_must,
)
from sclass.intelligence.compiler import IntentCompiler  # noqa: E402
from sclass.intelligence.world_model import EngineeringWorldModelBuilder  # noqa: E402
from sclass.product.f4_lane_selection import Lane  # noqa: E402
from sclass.product.gate import GateOutput, GateState  # noqa: E402
from tests.helpers.qualification_helpers import test_only_registry_authority  # noqa: E402

AUTH = test_only_registry_authority()
NZ_DIG = "sha256:" + "a" * 64
NZ_DIG_2 = "sha256:" + "b" * 64
ZERO_DIG = "sha256:" + "0" * 64


def _make_canonical_state(ws_path: pathlib.Path, ws_id: str = "ws-s5b") -> tuple[S.EngineeringState, S.GoverningBudgetLineage]:
    (ws_path / "mod.py").write_text("def f() -> int:\n    return 1\n", encoding="utf-8")
    wm = EngineeringWorldModelBuilder.build(ws_path, workspace_id=ws_id)
    prog = IntentCompiler().compile("build s5b sample", wm)
    st0 = S.genesis_engineering_state(ws_id)
    indep = S.IndependenceProfile(
        S.IndependenceLevel.NONE,
        S.IndependenceLevel.NONE,
        S.IndependenceLevel.NONE,
        S.IndependenceLevel.NONE,
        S.IndependenceLevel.NONE,
    )
    ctrl_prof = S.ControlProfile(S.AuthorizationMode.AUTO, S.IsolationLevel.PROCESS, (), indep, 3, True)
    profiles = S.FrozenMap.from_items(((t, ctrl_prof) for t in S.RiskTier))
    d1 = S.digest("sclass/test-s5b/v1", "seed")
    pol = S.Policy(
        "pol-s5b",
        "6.0.1",
        S.RiskMapping("rm-1", (), profiles),
        S.AuthorizationRules(60000, 60000, ("worker",), False, ()),
        S.EvidenceRules((), False, 1024),
        S.RetryRules(3, 1),
        S.BudgetRules(S.ResourceBudget(10, 1024, 1000, 60000, 100000, 64, 100, 1000, 10, 1000, 10), 5000),
        S.ProviderEgressPolicy((), S.DataClassification.SECRET, (), False, True),
        S.ReleaseRules(("test",), (), True, 1000),
        S.WaiverRules(("sec",), 1000, False),
        S.DependencyRules(False, True),
        S.DataClassificationPolicy(S.DataClassification.PUBLIC, ()),
        S.RedactionPolicy((), "[R]", False),
        S.RetentionPolicy(1, 1, 1),
        S.TelemetryPrivacyPolicy((), True, True),
        1,
        "floor-1",
        S.Digest("sha256:" + "f" * 64),
    )
    pol_dig = S.digest("sclass/policy/v1", pol)
    node_id = prog.work_graph._graph.nodes[0]
    node = prog.work_graph._nodes[node_id]
    decision = S.AuthorizationDecision(
        decision_id="dec-auth-1",
        proposal_id="prop-1",
        request_content_digest=S.digest("sclass/req/v1", "build s5b sample"),
        state_binding_digest=d1,
        decision=S.AuthorizationState.ALLOW,
        authority=S.Authority.USER,
        principal="principal-human-1",
        decision_basis=("RULE-S5B",),
        rationale="canonical authorized decision",
        decided_at=S.UtcInstant(10),
        expires_at=S.UtcInstant(10**12),
        objective_revision=prog.objective.revisions[-1].revision_id,
        worker_identity="worker-1",
        capability_attestation_digest=S.digest("sclass/cap/v1", "cap"),
        policy_version="6.0.1",
        effect_scope=node.effect_scope,
        workspace_snapshot_id=wm.target_snapshot.snapshot_id,
        risk_tier=S.RiskTier.LOW,
    )
    lineage = S.GoverningBudgetLineage(
        lineage_id=f"lineage-s5b-{node_id}",
        workspace_id=ws_id,
        objective_budget_id="obj-b-1",
        consumed_digest=d1,
        reserved_digest=d1,
        retry_budget_ids=(),
        recovery_reservation_ids=(),
        verification_reservation_ids=(),
        model_spend_reservation_ids=(),
        revision=1,
    )
    st1 = S.replace(
        st0,
        objective=prog.objective,
        work_graph=prog.work_graph,
        target_snapshot=wm.target_snapshot,
        workspace_snapshot_id=wm.target_snapshot.snapshot_id,
        active_policy=pol,
        policy_version="6.0.1",
        policy_digest=pol_dig,
        event_sequence=5,
        event_head_hash=S.digest("sclass/event-head/v1", "evt-5"),
        governing_budget_lineages=S.FrozenMap.from_items(((lineage.lineage_id, lineage),)),
    )
    frontier = S.canonical_causal_frontier(st1, decision, lineage, S.RiskTier.LOW)
    return S.replace(st1, causal_frontier=frontier), lineage


# =============================================================================
# wire_producers
# =============================================================================


def test_wire_producers_all_paths() -> None:
    # PD-CH7-016 envelope
    r_env_ok = evaluate_wire_envelope_must(
        raw_request={"protocol_version": "1.0", "task_ref": "T-1", "session_binding_ref": "S-1"},
        response_envelope={"status": "OK", "canonical_authority_claim": False},
        registry_authority=AUTH,
    )
    assert r_env_ok.must_id == "PD-CH7-016"
    assert r_env_ok.state == GateState.MISSING  # missing full wire envelope fields
    r_env_bad = evaluate_wire_envelope_must(
        raw_request="not-a-map",  # type: ignore[arg-type]
        response_envelope={},
        registry_authority=AUTH,
    )
    assert r_env_bad.state == GateState.MISSING
    assert r_env_bad.must_id == "PD-CH7-016"

    # PD-CH7-009 idempotency
    r_idem_ok = evaluate_wire_idempotency_must(
        idempotent_replay_bytes_equal=True,
        conflict_detected=True,
        version_conflict_typed_error=True,
        registry_authority=AUTH,
    )
    assert r_idem_ok.state == GateState.SATISFIED
    assert r_idem_ok.must_id == "PD-CH7-009"

    r_idem_bad = evaluate_wire_idempotency_must(
        idempotent_replay_bytes_equal=False,
        conflict_detected=True,
        version_conflict_typed_error=True,
        registry_authority=AUTH,
    )
    assert r_idem_bad.state == GateState.MISSING

    # PD-CH7-012 session bindings
    good_bindings = {
        "task_id": "T-1",
        "target_snapshot": NZ_DIG,
        "canonical_revision": "rev-1",
        "pinned_skill_digests": [NZ_DIG],
        "pinned_pack_digests": [NZ_DIG_2],
    }
    ok_sb = evaluate_wire_session_bindings_must(
        session_bindings=good_bindings,
        transport_claims_canonical_authority=False,
        registry_authority=AUTH,
    )
    assert ok_sb.state == GateState.SATISFIED

    # None bindings and non-mapping bindings
    assert evaluate_wire_session_bindings_must(
        session_bindings=None,
        transport_claims_canonical_authority=False,
        registry_authority=AUTH,
    ).state == GateState.MISSING
    assert evaluate_wire_session_bindings_must(
        session_bindings=good_bindings,
        transport_claims_canonical_authority=True,
        registry_authority=AUTH,
    ).state == GateState.MISSING

    # Missing/blank each string binding
    for fld in ("task_id", "target_snapshot", "canonical_revision"):
        bad = dict(good_bindings, **{fld: "   "})
        res = evaluate_wire_session_bindings_must(
            session_bindings=bad,
            transport_claims_canonical_authority=False,
            registry_authority=AUTH,
        )
        assert res.state == GateState.MISSING
        assert res.must_id == "PD-CH7-012"
        assert res.detail == f"Session identity missing required string binding: {fld}"

    # Zero or malformed target_snapshot digest
    res_z = evaluate_wire_session_bindings_must(
        session_bindings=dict(good_bindings, target_snapshot=ZERO_DIG),
        transport_claims_canonical_authority=False,
        registry_authority=AUTH,
    )
    assert res_z.state == GateState.MISSING
    assert res_z.detail == "ZERO_DIGEST_EVIDENCE:session_bindings.target_snapshot"
    for bad_snap in ("sha256:ZZZZ", "A" * 64, "sha256:" + "A" * 64):
        res = evaluate_wire_session_bindings_must(
            session_bindings=dict(good_bindings, target_snapshot=bad_snap),
            transport_claims_canonical_authority=False,
            registry_authority=AUTH,
        )
        assert res.state == GateState.MISSING
        assert res.detail == "Session identity target_snapshot must not be a zero or malformed digest"

    # Non-digest snapshot string (e.g. snap-id) is allowed
    assert evaluate_wire_session_bindings_must(
        session_bindings=dict(good_bindings, target_snapshot="snap-1"),
        transport_claims_canonical_authority=False,
        registry_authority=AUTH,
    ).state == GateState.SATISFIED

    # Missing / empty / bad digest collections
    for fld in ("pinned_skill_digests", "pinned_pack_digests"):
        m = {k: v for k, v in good_bindings.items() if k != fld}
        res_m = evaluate_wire_session_bindings_must(
            session_bindings=m,
            transport_claims_canonical_authority=False,
            registry_authority=AUTH,
        )
        assert res_m.state == GateState.MISSING
        assert res_m.detail == f"Session identity missing required binding: {fld}"

        res_e = evaluate_wire_session_bindings_must(
            session_bindings=dict(good_bindings, **{fld: []}),
            transport_claims_canonical_authority=False,
            registry_authority=AUTH,
        )
        assert res_e.state == GateState.MISSING
        assert res_e.detail == f"Session identity {fld} must be a non-empty digest collection"

        res_d = evaluate_wire_session_bindings_must(
            session_bindings=dict(good_bindings, **{fld: [NZ_DIG, ZERO_DIG]}),
            transport_claims_canonical_authority=False,
            registry_authority=AUTH,
        )
        assert res_d.state == GateState.MISSING
        assert res_d.detail == f"ZERO_DIGEST_EVIDENCE:session_bindings.{fld}[1]"

        res_m2 = evaluate_wire_session_bindings_must(
            session_bindings=dict(good_bindings, **{fld: [NZ_DIG, "sha256:ZZZZ"]}),
            transport_claims_canonical_authority=False,
            registry_authority=AUTH,
        )
        assert res_m2.state == GateState.MISSING
        assert res_m2.detail == f"Session identity {fld}[1] must be a non-zero lowercase canonical sha256 digest"

    # Tuple / frozenset accepted
    assert evaluate_wire_session_bindings_must(
        session_bindings=dict(good_bindings, pinned_skill_digests=(NZ_DIG,), pinned_pack_digests=frozenset({NZ_DIG_2})),
        transport_claims_canonical_authority=False,
        registry_authority=AUTH,
    ).state == GateState.SATISFIED


def test_wire_producers_second_layer_guards_direct(monkeypatch: pytest.MonkeyPatch) -> None:
    """Stub central evaluate() to return SATISFIED so every second-layer guard in wire_producers.py is killed directly."""
    import sclass.guidance.wire_producers as wp

    monkeypatch.setattr(
        wp,
        "evaluate",
        lambda *a, **kw: GateOutput(state=GateState.SATISFIED, must_id="PD-CH7-012", detail="stub"),
    )
    good = {
        "task_id": "T-1",
        "target_snapshot": NZ_DIG,
        "canonical_revision": "rev-1",
        "pinned_skill_digests": [NZ_DIG],
        "pinned_pack_digests": [NZ_DIG_2],
    }
    # Baseline valid passes through to stubbed SATISFIED
    assert wp.evaluate_wire_session_bindings_must(
        session_bindings=good, transport_claims_canonical_authority=False, registry_authority=AUTH
    ).state == GateState.SATISFIED

    # Valid non-digest snapshot (incl. surrounding whitespace) passes through
    for snap in ("snap-v1", "  snap-v1  "):
        assert wp.evaluate_wire_session_bindings_must(
            session_bindings=dict(good, target_snapshot=snap),
            transport_claims_canonical_authority=False,
            registry_authority=AUTH,
        ).state == GateState.SATISFIED

    # Required string bindings: missing, None, wrong types (incl. bool/int/subclass), empty, whitespace
    for fld in ("task_id", "target_snapshot", "canonical_revision"):
        for bad_val in (None, 123, True, False, [], "", "   "):
            sb = dict(good, **{fld: bad_val})
            res = wp.evaluate_wire_session_bindings_must(
                session_bindings=sb, transport_claims_canonical_authority=False, registry_authority=AUTH
            )
            assert res.state == GateState.MISSING
            assert res.must_id == "PD-CH7-012"
            assert res.detail == f"Session identity missing required string binding: {fld}"
        sb_miss = {k: v for k, v in good.items() if k != fld}
        res_m = wp.evaluate_wire_session_bindings_must(
            session_bindings=sb_miss, transport_claims_canonical_authority=False, registry_authority=AUTH
        )
        assert res_m.state == GateState.MISSING
        assert res_m.must_id == "PD-CH7-012"
        assert res_m.detail == f"Session identity missing required string binding: {fld}"

    # target_snapshot: zero digest, bare 64-hex zero, uppercase prefix/hex, malformed sha256:
    for bad_snap in (
        ZERO_DIG,
        "0" * 64,
        "sha256:" + "A" * 64,
        "SHA256:" + "a" * 64,
        "A" * 64,
        "sha256:bad",
        f"  {NZ_DIG}  ",
        f"  {ZERO_DIG}  ",
        "  sha256:bad  ",
        "  " + "A" * 64 + "  ",
        "  SHA256:" + "a" * 64 + "  ",
    ):
        res = wp.evaluate_wire_session_bindings_must(
            session_bindings=dict(good, target_snapshot=bad_snap),
            transport_claims_canonical_authority=False,
            registry_authority=AUTH,
        )
        assert res.state == GateState.MISSING, bad_snap
        assert res.must_id == "PD-CH7-012"
        assert res.detail == "Session identity target_snapshot must not be a zero or malformed digest"

    # pinned_skill_digests / pinned_pack_digests: missing, None, wrong types, empty collections, invalid elements
    for fld in ("pinned_skill_digests", "pinned_pack_digests"):
        sb_miss = {k: v for k, v in good.items() if k != fld}
        for sb in (sb_miss, dict(good, **{fld: None})):
            res = wp.evaluate_wire_session_bindings_must(
                session_bindings=sb, transport_claims_canonical_authority=False, registry_authority=AUTH
            )
            assert res.state == GateState.MISSING
            assert res.must_id == "PD-CH7-012"
            assert res.detail == f"Session identity missing required binding: {fld}"

        for bad_col in ("not-a-col", 123, {"a": NZ_DIG}, [], (), set(), frozenset()):
            res = wp.evaluate_wire_session_bindings_must(
                session_bindings=dict(good, **{fld: bad_col}),
                transport_claims_canonical_authority=False,
                registry_authority=AUTH,
            )
            assert res.state == GateState.MISSING, (fld, bad_col)
            assert res.must_id == "PD-CH7-012"
            assert res.detail == f"Session identity {fld} must be a non-empty digest collection"

        # Invalid digest at index 0 and index 1
        for bad_items, exp_idx in (
            ([ZERO_DIG, NZ_DIG], 0),
            ([NZ_DIG, ZERO_DIG], 1),
            ([NZ_DIG, "sha256:" + "A" * 64], 1),
            ([NZ_DIG, "not-a-digest"], 1),
        ):
            res = wp.evaluate_wire_session_bindings_must(
                session_bindings=dict(good, **{fld: bad_items}),
                transport_claims_canonical_authority=False,
                registry_authority=AUTH,
            )
            assert res.state == GateState.MISSING, (fld, bad_items)
            assert res.must_id == "PD-CH7-012"
            assert res.detail == f"Session identity {fld}[{exp_idx}] must be a non-zero lowercase canonical sha256 digest"

        # Valid list, tuple, set, frozenset
        for ok_col in ([NZ_DIG, NZ_DIG_2], (NZ_DIG,), {NZ_DIG, NZ_DIG_2}, frozenset({NZ_DIG})):
            res = wp.evaluate_wire_session_bindings_must(
                session_bindings=dict(good, **{fld: ok_col}),
                transport_claims_canonical_authority=False,
                registry_authority=AUTH,
            )
            assert res.state == GateState.SATISFIED, (fld, ok_col)

        # Unsorted set vs sorted list order check (kills set sorting ternary mutant)
        res_set = wp.evaluate_wire_session_bindings_must(
            session_bindings=dict(good, **{fld: {"zzz-bad", "aaa-bad"}}),
            transport_claims_canonical_authority=False,
            registry_authority=AUTH,
        )
        assert res_set.state == GateState.MISSING
        assert res_set.detail == f"Session identity {fld}[0] must be a non-zero lowercase canonical sha256 digest"

    # Also cover unsorted list (first element 'zzz-bad' sorts AFTER 'sha256:...' — kills iter_seq sorting mutant)
    res_list = wp.evaluate_wire_session_bindings_must(
        session_bindings=dict(good, pinned_skill_digests=["zzz-bad", NZ_DIG]),
        transport_claims_canonical_authority=False,
        registry_authority=AUTH,
    )
    assert res_list.detail == "Session identity pinned_skill_digests[0] must be a non-zero lowercase canonical sha256 digest"
    res_list2 = wp.evaluate_wire_session_bindings_must(
        session_bindings=dict(good, pinned_skill_digests=[NZ_DIG, "zzz-bad"]),
        transport_claims_canonical_authority=False,
        registry_authority=AUTH,
    )
    assert res_list2.detail == "Session identity pinned_skill_digests[1] must be a non-zero lowercase canonical sha256 digest"

    # None session_bindings is normalized to {} by L70 -> missing task_id
    res_none = wp.evaluate_wire_session_bindings_must(
        session_bindings=None,
        transport_claims_canonical_authority=False,
        registry_authority=AUTH,
    )
    assert res_none.state == GateState.MISSING
    assert res_none.detail == "Session identity missing required string binding: task_id"

    # Check non-zero lowercase canonical digest check inside wire_producers: uppercase prefix rejected
    res_upper = wp.evaluate_wire_session_bindings_must(
        session_bindings=dict(good, pinned_pack_digests=[NZ_DIG.upper()]),
        transport_claims_canonical_authority=False,
        registry_authority=AUTH,
    )
    assert res_upper.detail == "Session identity pinned_pack_digests[0] must be a non-zero lowercase canonical sha256 digest"

    # Non-Mapping object with .get() and __getitem__ exercises L106 isinstance(bindings_payload, Mapping) False branch
    class _HasGet:
        def get(self, k: str) -> Any:
            return good.get(k)

        def __getitem__(self, k: str) -> Any:
            return good[k]

    res_hg = wp.evaluate_wire_session_bindings_must(
        session_bindings=_HasGet(),  # type: ignore[arg-type]
        transport_claims_canonical_authority=False,
        registry_authority=AUTH,
    )
    assert res_hg.state == GateState.MISSING
    assert res_hg.detail == "Session identity missing required binding: pinned_skill_digests"



# =============================================================================
# provenance
# =============================================================================


def test_provenance_all_paths(tmp_path: pathlib.Path) -> None:
    # Non-EngineeringState
    p_none = resolve_state_binding_provenance(None)
    assert p_none.status == "BLOCKED"
    assert p_none.reason_code == "MISSING_CANONICAL_ENGINEERING_STATE"
    assert p_none.missing_fields == ("engineering_state",)

    state, lineage = _make_canonical_state(tmp_path)

    # Invalid execution_generation (exact detail kills provenance M0066)
    for bad_gen in (0, -1, True, "1"):
        pg = resolve_state_binding_provenance(state, execution_generation=bad_gen)  # type: ignore[arg-type]
        assert pg.status == "BLOCKED"
        assert pg.reason_code == "INVALID_EXECUTION_GENERATION"
        assert pg.missing_fields == ("execution_generation",)
        assert pg.detail == f"execution_generation must be positive int, got {bad_gen!r}"

    # Happy path (auto-resolved lineage from governing_budget_lineages); StateBindingProvenance is frozen (kills M0001)
    ok = resolve_state_binding_provenance(state)
    assert ok.status == "SOURCED"
    with pytest.raises(AttributeError):
        ok.status = "BLOCKED"  # type: ignore[misc]
    assert ok.reason_code == "OK"
    assert ok.missing_fields == ()
    assert ok.binding is not None
    assert ok.binding.execution_generation == 1
    assert ok.binding_digest is not None
    assert ok.causal_frontier is state.causal_frontier
    assert ok.causal_frontier_digest == ok.binding.causal_frontier_digest
    # Two lineages in governing_budget_lineages is ambiguous -> falls back (kills provenance M0016-M0022)
    lin2 = S.replace(lineage, lineage_id="lineage-extra")
    p_amb = resolve_state_binding_provenance(
        S.replace(state, governing_budget_lineages=S.FrozenMap.from_items(((lineage.lineage_id, lineage), (lin2.lineage_id, lin2))))
    )
    assert p_amb.status == "SOURCED"  # falls back cleanly to single work_graph node lineage
    p_amb_nocf = resolve_state_binding_provenance(
        S.replace(
            state,
            causal_frontier=None,
            governing_budget_lineages=S.FrozenMap.from_items(((lineage.lineage_id, lineage), (lin2.lineage_id, lin2))),
        )
    )
    assert p_amb_nocf.status == "BLOCKED"
    assert "governing_budget_lineage_id" in p_amb_nocf.missing_fields
    # Empty governing_budget_lineages AND causal_frontier=None -> governing_budget_lineage_id missing (kills M0026)
    p_nocf_nolin = resolve_state_binding_provenance(
        S.replace(state, causal_frontier=None, governing_budget_lineages=S.FrozenMap.from_items())
    )
    assert p_nocf_nolin.status == "BLOCKED"
    assert "governing_budget_lineage_id" in p_nocf_nolin.missing_fields
    # Missing causal_frontier + 2 other missing fields (len=3 > 2) must NOT report MISSING_CANONICAL_CAUSAL_FRONTIER (kills M0111-M0113)
    p_cf3 = resolve_state_binding_provenance(S.replace(state, causal_frontier=None, objective=None, work_graph=None))
    assert p_cf3.reason_code == "MISSING_CANONICAL_OBJECTIVE"
    assert p_cf3.detail == "Canonical StateBinding blocked; missing or unverified fields: objective_revision, workgraph_revision, causal_frontier_digest"
    # Missing causal_frontier + 1 other missing field (len=2 <= 2) STILL reports MISSING_CANONICAL_CAUSAL_FRONTIER
    p_cf2 = resolve_state_binding_provenance(S.replace(state, causal_frontier=None, objective=None))
    assert p_cf2.reason_code == "MISSING_CANONICAL_CAUSAL_FRONTIER"

    # Explicit lineage id (valid, whitespace-only, and non-str -> kills M0005, M0007)
    assert resolve_state_binding_provenance(state, governing_budget_lineage_id=f" {lineage.lineage_id} ").status == "SOURCED"
    bad_lin = resolve_state_binding_provenance(state, governing_budget_lineage_id="   ")
    assert bad_lin.status == "BLOCKED"
    assert bad_lin.reason_code == "MISSING_GOVERNING_BUDGET_LINEAGE"
    assert bad_lin.missing_fields == ("governing_budget_lineage_id",)
    bad_lin_int = resolve_state_binding_provenance(state, governing_budget_lineage_id=123)  # type: ignore[arg-type]
    assert bad_lin_int.status == "BLOCKED"
    assert bad_lin_int.reason_code == "MISSING_GOVERNING_BUDGET_LINEAGE"
    assert bad_lin_int.missing_fields == ("governing_budget_lineage_id",)

    # Missing causal_frontier alone -> MISSING_CANONICAL_CAUSAL_FRONTIER
    p_cf = resolve_state_binding_provenance(S.replace(state, causal_frontier=None))
    assert p_cf.status == "BLOCKED"
    assert p_cf.reason_code == "MISSING_CANONICAL_CAUSAL_FRONTIER"

    # Missing objective or empty revisions -> MISSING_CANONICAL_OBJECTIVE (kills M0069)
    p_obj = resolve_state_binding_provenance(S.replace(state, objective=None))
    assert p_obj.status == "BLOCKED"
    assert p_obj.reason_code == "MISSING_CANONICAL_OBJECTIVE"
    p_obj_empty = resolve_state_binding_provenance(S.replace(state, objective=S.replace(state.objective, revisions=())))
    assert p_obj_empty.status == "BLOCKED"
    assert p_obj_empty.reason_code == "MISSING_CANONICAL_OBJECTIVE"

    # Missing work_graph or empty revision_id -> MISSING_CANONICAL_WORKGRAPH (kills M0076)
    p_wg = resolve_state_binding_provenance(S.replace(state, work_graph=None))
    assert p_wg.status == "BLOCKED"
    assert p_wg.reason_code == "MISSING_CANONICAL_WORKGRAPH"
    p_wg_empty = resolve_state_binding_provenance(S.replace(state, work_graph=S.replace(state.work_graph, revision_id="")))
    assert p_wg_empty.status == "BLOCKED"
    assert p_wg_empty.reason_code == "MISSING_CANONICAL_WORKGRAPH"

    # Missing target_snapshot or workspace_snapshot_id -> MISSING_CANONICAL_TARGET_SNAPSHOT
    assert resolve_state_binding_provenance(S.replace(state, target_snapshot=None)).reason_code == "MISSING_CANONICAL_TARGET_SNAPSHOT"
    assert resolve_state_binding_provenance(S.replace(state, workspace_snapshot_id="")).reason_code == "MISSING_CANONICAL_TARGET_SNAPSHOT"

    # Invalid event_head_hash -> INVALID_EVENT_HEAD_HASH
    p_eh = resolve_state_binding_provenance(S.replace(state, event_head_hash=S.Digest(ZERO_DIG)))
    assert p_eh.status == "BLOCKED"
    assert p_eh.workspace_id == "ws-s5b"
    assert p_eh.reason_code == "INVALID_EVENT_HEAD_HASH"
    assert p_eh.missing_fields == ("event_head_hash",)

    # Empty governing_budget_lineages falls back to work_graph node lineage_id (covers provenance L57->59)
    p_no_lin = resolve_state_binding_provenance(S.replace(state, governing_budget_lineages=S.FrozenMap.from_items()))
    assert p_no_lin.status == "SOURCED"
    assert p_no_lin.workspace_id == "ws-s5b"

    # load_state_binding_provenance with bad path (directory) -> STORE_UNAVAILABLE (exact prefix kills M0160)
    bad_db = tmp_path / "dbdir"
    bad_db.mkdir()
    p_err = load_state_binding_provenance(str(bad_db), "ws-s5b")
    assert p_err.status == "BLOCKED"
    assert p_err.reason_code == "STORE_UNAVAILABLE"
    assert p_err.missing_fields == ("sqlite_store",)
    assert p_err.detail.startswith("Failed to open authoritative SQLiteEventStore: ") and len(p_err.detail) > len("Failed to open authoritative SQLiteEventStore: ")

    # load_state_binding_provenance on empty fresh sqlite db -> BLOCKED
    fresh_db = tmp_path / "fresh.db"
    p_fresh = load_state_binding_provenance(str(fresh_db), "ws-empty")
    assert p_fresh.status == "BLOCKED"

    # Non-mapping governing_budget_lineages must not AttributeError (kills provenance M0012, M0014)
    for bad_lin in (None, "bad"):
        p_bl = resolve_state_binding_provenance(S.replace(state, governing_budget_lineages=bad_lin))  # type: ignore[arg-type]
        assert p_bl.status == "SOURCED"
        assert p_bl.workspace_id == "ws-s5b"


def test_provenance_zero_digest_post_check_direct(monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path) -> None:
    """Stub is_nonzero_canonical_digest to kill provenance L142-L148 (M0147, M0149-M0153)."""
    import sclass.guidance.provenance as pv_mod

    state, _lin = _make_canonical_state(tmp_path)
    calls = [0]

    def _stub_nz(_v: Any) -> bool:
        calls[0] += 1
        return calls[0] == 1  # pass event_head_hash check, fail L142 post-check

    monkeypatch.setattr(pv_mod, "is_nonzero_canonical_digest", _stub_nz)
    p = pv_mod.resolve_state_binding_provenance(state)
    assert p.status == "BLOCKED"
    assert p.workspace_id == "ws-s5b"
    assert p.reason_code == "ZERO_OR_INVALID_CANONICAL_DIGEST"
    assert p.missing_fields == ("target_snapshot_digest",)
    assert p.detail == "Canonical StateBinding field 'target_snapshot_digest' failed non-zero digest check"
    assert p.binding is None


# =============================================================================
# developer_actions
# =============================================================================


def test_principal_directory_notification_and_ide_fallback() -> None:
    assert CONSEQUENTIAL_ACTION_KINDS == ("approve", "reject", "waive", "escalate")
    assert IDE_FALLBACK_MATRIX_SPEC == {
        "E0": {
            "effective_mode": "ADVISORY_READ_ONLY",
            "can_intercept_writes": False,
            "claims_host_prevention": False,
            "supported_actions": ("next_step", "status", "guidance.read"),
        },
        "E1": {
            "effective_mode": "GUARDED_PATCH_VALIDATION",
            "can_intercept_writes": False,
            "claims_host_prevention": False,
            "supported_actions": ("session_open", "next_step", "patch_validate", "artifact_submit", "failure_report", "developer_question", "status"),
        },
        "E2": {
            "effective_mode": "QUALIFIED_HOST_ENFORCED",
            "can_intercept_writes": True,
            "claims_host_prevention": True,
            "supported_actions": ("session_open", "next_step", "patch_validate", "artifact_submit", "failure_report", "developer_question", "status", "host.write_gate"),
        },
    }

    # PrincipalDirectory
    with pytest.raises(ValueError, match="principal_id must be non-empty"):
        PrincipalDirectory([PrincipalRecord("", S.ActorKind.HUMAN, "auth", "k1")])

    human_rec = PrincipalRecord("alice", S.ActorKind.HUMAN, "auth-h", "key-1", is_agent=False)
    agent_rec = PrincipalRecord("svc-x", S.ActorKind.HUMAN, "auth-s", "key-2", is_agent=True)
    # PrincipalRecord immutability (kills developer_actions M0059)
    with pytest.raises(AttributeError):
        human_rec.principal_id = "mallory"  # type: ignore[misc]
    pd = PrincipalDirectory([human_rec, agent_rec])

    # Forbidden actor kind (exact messages kill M0066, M0074, M0081, M0089, M0099, M0108)
    ok, msg = pd.is_authorized_non_agent("alice", S.ActorIdentity("alice", S.ActorKind.WORKER, "exec-1"))
    assert ok is False and msg == "Principal 'alice' has forbidden actor kind WORKER"
    ok, msg = pd.is_authorized_non_agent("alice", S.ActorIdentity("alice", S.ActorKind.SYSTEM, None))
    assert ok is False and msg == "Principal 'alice' has forbidden actor kind SYSTEM"

    # Agent-reserved prefixes and empty id
    for bad_id in ("  ", "Agent-1", "worker-x", "Bot-9", "subagent-0"):
        ok, msg = pd.is_authorized_non_agent(bad_id, S.ActorIdentity(bad_id, S.ActorKind.HUMAN, None))
        assert ok is False and msg == f"Principal '{bad_id}' uses agent-reserved identity"

    # Unregistered principal
    ok, msg = pd.is_authorized_non_agent("bob", S.ActorIdentity("bob", S.ActorKind.HUMAN, None))
    assert ok is False and msg == "Principal 'bob' is not registered in PrincipalDirectory"

    # Marked as agent in record
    ok, msg = pd.is_authorized_non_agent("svc-x", S.ActorIdentity("svc-x", S.ActorKind.HUMAN, None))
    assert ok is False and msg == "Principal 'svc-x' is marked as agent/non-human"

    # Actor id mismatch
    ok, msg = pd.is_authorized_non_agent("alice", S.ActorIdentity("other", S.ActorKind.HUMAN, None))
    assert ok is False and msg == "Actor identity mismatch for principal 'alice'"

    # Signing key_id mismatch
    ok, msg = pd.is_authorized_non_agent("alice", S.ActorIdentity("alice", S.ActorKind.HUMAN, None), signature_key_id="wrong-key")
    assert ok is False and msg == "Signing key_id mismatch for principal 'alice'"

    # Authorized
    assert pd.is_authorized_non_agent("alice", S.ActorIdentity("alice", S.ActorKind.HUMAN, None), signature_key_id="key-1") == (True, "OK")
    assert pd.is_authorized_non_agent("alice", S.ActorIdentity("alice", S.ActorKind.HUMAN, None)) == (True, "OK")

    # NotificationProjector (non-ASCII verifies ensure_ascii=False, kills developer_actions M0054)
    g_sat = GateOutput(GateState.SATISFIED, must_id="PD-CH7-013", detail="ok-\u00e9")
    g_miss = GateOutput(GateState.MISSING, must_id="PD-CH7-011", detail="missing")
    # Model text source or empty fails closed
    raw, dig, v = NotificationProjector.project([("PD-CH7-013", "c1", g_sat)], binding_digest=NZ_DIG, model_text_source=True, registry_authority=AUTH)
    assert raw is None and dig is None and v.state == GateState.MISSING
    raw, dig, v = NotificationProjector.project([], binding_digest=NZ_DIG, registry_authority=AUTH)
    assert raw is None and dig is None and v.state == GateState.MISSING
    raw, dig, v = NotificationProjector.project([("PD-CH7-013", "c1", g_sat)], binding_digest=NZ_DIG, implies_approval_on_model_message=True, registry_authority=AUTH)
    assert raw is None and dig is None and v.state == GateState.MISSING
    # Non-GateOutput element fails closed (exact must_id/detail kills M0267-M0271)
    raw, dig, v = NotificationProjector.project([("PD-CH7-013", "c1", "not-gate")], binding_digest=NZ_DIG, registry_authority=AUTH)  # type: ignore[list-item]
    assert raw is None and dig is None and v.state == GateState.MISSING
    assert v.must_id == "PD-CH7-014"
    assert v.detail == "Notification is not derived from gate projections or improperly implies approval/closure on model-generated message"
    # Deduplication & deterministic canonical UTF-8 bytes (kills M0273: first entry wins on identical key)
    g_sat_dup = GateOutput(GateState.SATISFIED, must_id="PD-CH7-013", detail="SECOND-SHOULD-NOT-WIN")
    raw, dig, v = NotificationProjector.project(
        [
            ("PD-CH7-013", "c2", g_sat),
            ("PD-CH7-011", "c1", g_miss),
            ("PD-CH7-013", "c2", g_sat_dup),  # duplicate key with different detail
            ("PD-CH7-013", "c2", g_miss),  # same check_id, different state must NOT dedup
        ],
        binding_digest=NZ_DIG,
        registry_authority=AUTH,
    )
    assert v.state == GateState.SATISFIED
    assert raw is not None and dig == f"sha256:{hashlib.sha256(raw).hexdigest()}"
    assert "\u00e9".encode("utf-8") in raw
    doc = json.loads(raw.decode("utf-8"))
    assert doc["schema"] == "sclass/notification-projection/v1"
    assert doc["binding_digest"] == NZ_DIG
    assert doc["dedup_count"] == 3
    assert [(n["check_id"], n["state"], n["must_id"], n["detail"], n["binding_digest"]) for n in doc["notifications"]] == [
        ("c1", "MISSING", "PD-CH7-011", "missing", NZ_DIG),
        ("c2", "MISSING", "PD-CH7-013", "missing", NZ_DIG),
        ("c2", "SATISFIED", "PD-CH7-013", "ok-\u00e9", NZ_DIG),
    ]

    # IDEFallbackMatrix (immutability kills M0389, M0400)
    decl_unq = IDEHostCapabilityDeclaration("h1", "1.0", "E2", host_qualified=False)
    with pytest.raises(AttributeError):
        decl_unq.host_id = "h2"  # type: ignore[misc]
    unq = IDEFallbackMatrix.resolve(decl_unq, registry_authority=AUTH)
    with pytest.raises(AttributeError):
        unq.effective_mode = "X"  # type: ignore[misc]
    assert unq.verification_status == "UNVERIFIED"
    assert unq.effective_mode == "ADVISORY_READ_ONLY"
    assert unq.can_intercept_writes is False
    assert unq.claims_host_prevention is False
    assert unq.verdict.state == GateState.MISSING
    assert unq.verdict.must_id == "PD-CH7-011"
    assert unq.verdict.detail == "HOST_NOT_QUALIFIED: IDE host 'h1' is not qualified (IDE mode host not qualified or invalid capability tier (must declare E0, E1, or E2))"

    bad_tier = IDEFallbackMatrix.resolve(
        IDEHostCapabilityDeclaration("h1", "1.0", "E9", host_qualified=True),
        registry_authority=AUTH,
    )
    assert bad_tier.verification_status == "UNVERIFIED"
    assert bad_tier.effective_mode == "ADVISORY_READ_ONLY"
    assert bad_tier.verdict.must_id == "PD-CH7-011"
    assert bad_tier.verdict.detail == "INVALID_CAPABILITY_TIER: declared_tier='E9' must be E0, E1, or E2 (IDE mode host not qualified or invalid capability tier (must declare E0, E1, or E2))"

    # Qualified E0 with missing registry_authority must NOT be rewritten to INVALID_CAPABILITY_TIER (kills developer_actions M0303)
    no_auth_ide = IDEFallbackMatrix.resolve(
        IDEHostCapabilityDeclaration("h1", "1.0", "E0", host_qualified=True),
        registry_authority=None,
    )
    assert no_auth_ide.verification_status == "UNVERIFIED"
    assert no_auth_ide.verdict.state == GateState.MISSING
    assert no_auth_ide.verdict.detail == "missing_or_invalid_authority"

    for tier, mode, intercept in [
        ("E0", "ADVISORY_READ_ONLY", False),
        ("E1", "GUARDED_PATCH_VALIDATION", False),
        ("E2", "QUALIFIED_HOST_ENFORCED", True),
    ]:
        res = IDEFallbackMatrix.resolve(
            IDEHostCapabilityDeclaration("h1", "1.0", tier, host_qualified=True),
            registry_authority=AUTH,
        )
        assert res.host_id == "h1"
        assert res.host_version == "1.0"
        assert res.declared_tier == tier
        assert res.host_qualified is True
        assert res.verdict.state == GateState.SATISFIED
        assert res.verdict.must_id == "PD-CH7-011"
        assert res.verification_status == "QUALIFIED_HOST"
        assert res.effective_mode == mode
        assert res.can_intercept_writes is intercept
        assert res.claims_host_prevention is intercept
        assert res.supported_actions == IDE_FALLBACK_MATRIX_SPEC[tier]["supported_actions"]


# =============================================================================
# steppack & producers
# =============================================================================


def test_steppack_and_producers_all_paths(tmp_path: pathlib.Path) -> None:
    assert ALL_PHASES_ORDERED[0] == "P0"
    assert LANE_TO_CANONICAL_LANE_NAME[Lane.MICRO] == "FAST_LANE"
    assert LANE_TO_CANONICAL_LANE_NAME[Lane.STANDARD] == "STANDARD_LANE"
    assert LANE_TO_CANONICAL_LANE_NAME[Lane.CRITICAL] == "CRITICAL_LANE"
    assert MAX_OPEN_BLOCKERS == 64
    assert MAX_GUIDANCE_RESOURCE_BYTES == 2 * 1024 * 1024
    assert MAX_GUIDANCE_RESOURCE_REFS == 10_000

    state, _lineage = _make_canonical_state(tmp_path)
    prov = resolve_state_binding_provenance(state)
    assert prov.status == "SOURCED"

    # BLOCKED provenance (immutability kills steppack M0027)
    blocked = StateBindingProvenance(status="BLOCKED", workspace_id="ws", reason_code="R1", detail="blocked")
    r_blk = compile_canonical_step_pack(
        phase="P5", task_ref="T1", provenance=blocked, pinned_skills=(), context_budget_bytes=4096, spec_anchor_digest=NZ_DIG
    )
    assert r_blk.gate_output == "MISSING" and r_blk.reason_code == "R1"
    with pytest.raises(AttributeError):
        r_blk.gate_output = "SATISFIED"  # type: ignore[misc]
    # GuidanceResource immutability & conflict default (kills steppack M0507)
    gr_mut = GuidanceResource("g", "1.0", "hi", ("a",))
    with pytest.raises(AttributeError):
        gr_mut.version = "2.0"  # type: ignore[misc]

    # Empty reason_code/detail fallback defaults (kills steppack M0038, M0039, M0040)
    blocked_empty = StateBindingProvenance(status="BLOCKED", workspace_id="ws", reason_code="", detail="")
    r_blke = compile_canonical_step_pack(
        phase="P5", task_ref="T1", provenance=blocked_empty, pinned_skills=(), context_budget_bytes=4096, spec_anchor_digest=NZ_DIG
    )
    assert r_blke.gate_output == "MISSING"
    assert r_blke.reason_code == "MISSING_CANONICAL_STATE_BINDING"
    assert r_blke.detail == "Cannot compile StepPack with BLOCKED StateBindingProvenance"

    # Invalid budget / compiler_version / phase / task_ref / spec_anchor_digest (kills M0046-M0078)
    for bad_b in (0, -5, True, "100"):
        r = compile_canonical_step_pack(
            phase="P5", task_ref="T1", provenance=prov, pinned_skills=(), context_budget_bytes=bad_b, spec_anchor_digest=NZ_DIG  # type: ignore[arg-type]
        )
        assert r.gate_output == "MISSING" and r.reason_code == "INVALID_CONTEXT_BUDGET_BYTES"
    # Boundary budget=1 passes >0 check and hits mandatory overflow
    r_b1 = compile_canonical_step_pack(
        phase="P5", task_ref="T1", provenance=prov, pinned_skills=(), context_budget_bytes=1, spec_anchor_digest=NZ_DIG
    )
    assert r_b1.reason_code.startswith("MANDATORY_ANCHOR_BUDGET_OVERFLOW:")
    r_cv = compile_canonical_step_pack(
        phase="P5", task_ref="T1", provenance=prov, pinned_skills=(), context_budget_bytes=4096, compiler_version="", spec_anchor_digest=NZ_DIG
    )
    assert r_cv.gate_output == "MISSING" and r_cv.reason_code == "MISSING_COMPILER_VERSION"
    r_ph = compile_canonical_step_pack(
        phase="P99", task_ref="T1", provenance=prov, pinned_skills=(), context_budget_bytes=4096, spec_anchor_digest=NZ_DIG
    )
    assert r_ph.gate_output == "MISSING" and r_ph.reason_code == "INVALID_PHASE_OR_TASK_REF" and r_ph.detail == "Invalid phase='P99' or task_ref='T1'"
    r_tr = compile_canonical_step_pack(
        phase="P5", task_ref="", provenance=prov, pinned_skills=(), context_budget_bytes=4096, spec_anchor_digest=NZ_DIG
    )
    assert r_tr.gate_output == "MISSING" and r_tr.reason_code == "INVALID_PHASE_OR_TASK_REF" and r_tr.detail == "Invalid phase='P5' or task_ref=''"
    r_sa = compile_canonical_step_pack(
        phase="P5", task_ref="T1", provenance=prov, pinned_skills=(), context_budget_bytes=4096, spec_anchor_digest=""
    )
    assert r_sa.gate_output == "MISSING" and r_sa.reason_code == "MISSING_MANDATORY_ANCHOR:spec_anchor_digest"
    # Verify exact default anchors/fields on CompiledStepPackResult (kills steppack M0025-M0121)
    assert r_blk.anchors == ()
    assert r_blk.mandatory_bytes == 0
    assert r_blk.agent_lane_ignored is False
    assert r_blk.required_phases == ()
    assert r_blk.selected_context_items == ()
    assert r_blk.dropped_context_items == ()
    # Exact optional_context precedence tie-break and non-truncated marker (kills M0114-M0135)
    r_opt_fit = compile_canonical_step_pack(
        phase="P5",
        task_ref="T1",
        provenance=prov,
        pinned_skills=("SK-1",),
        context_budget_bytes=4096,
        spec_anchor_digest=NZ_DIG,
        optional_context_items=[("z", "1"), ("a", "2"), ("p", "3")],
        optional_precedence=("p",),
    )
    assert r_opt_fit.selected_context_items == ("p", "a", "z")
    assert r_opt_fit.dropped_context_items == ()
    assert r_opt_fit.truncation_marker == {
        "dropped_item_ids": [],
        "kept_item_ids": ["p", "a", "z"],
        "truncated": False,
    }
    # Assert exact canonical JSON keys & lane in compiled bytes
    parsed_sp = json.loads(r_opt_fit.canonical_bytes.decode("utf-8"))  # type: ignore[union-attr]
    assert set(parsed_sp.keys()) == {
        "anchors", "compiler_version", "computed_lane", "optional_context",
        "phase", "required_phases", "task_ref", "truncation_marker",
    }
    assert set(parsed_sp["anchors"].keys()) == {
        "compiler_version", "task_ref", "objective_revision", "state_binding_digest",
        "spec_anchor_digest", "requirement_refs", "obligation_refs",
        "verification_step_refs", "decision_approval_refs", "selected_skill_pack_digests",
    }
    assert parsed_sp["optional_context"] == {"p": "3", "a": "2", "z": "1"}
    # Exact mandatory_bytes check pins base_doc["truncation_marker"] keys/bool (kills steppack M0097-M0100)
    expected_mand_doc = dict(
        parsed_sp,
        optional_context={},
        truncation_marker={"dropped_item_ids": [], "kept_item_ids": [], "truncated": False},
    )
    expected_mand_bytes = len(json.dumps(expected_mand_doc, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))
    assert r_opt_fit.mandatory_bytes == expected_mand_bytes

    # Mandatory anchor overflow (escalating agent_selected_lane must be ignored -> kills M0078, M0109, M0112)
    r_ovf = compile_canonical_step_pack(
        phase="P5", task_ref="T1", provenance=prov, pinned_skills=(), context_budget_bytes=10, spec_anchor_digest=NZ_DIG, lane_inputs={"agent_selected_lane": "CRITICAL"}
    )
    assert r_ovf.gate_output == "MISSING"
    assert r_ovf.reason_code.startswith("MANDATORY_ANCHOR_BUDGET_OVERFLOW:")
    assert r_ovf.detail == (
        f"Mandatory anchor '{r_ovf.overflowed_anchor}' caused StepPack size ({r_ovf.mandatory_bytes} bytes) "
        "to exceed context_budget_bytes (10)"
    )
    assert r_ovf.agent_lane_ignored is True
    assert r_ovf.computed_lane != "CRITICAL"
    assert r_ovf.overflowed_anchor is not None

    # Full compile + optional context truncation
    r_full = compile_canonical_step_pack(
        phase="P5",
        task_ref="T1",
        provenance=prov,
        pinned_skills=("SK-2", "SK-1"),
        context_budget_bytes=4096,
        spec_anchor_digest=NZ_DIG,
        optional_context_items=[("opt-low", "x" * 5000), ("opt-high", "ok"), ("opt-third", "also-dropped")],
        optional_precedence=("opt-high", "opt-low", "opt-third"),
    )
    assert r_full.gate_output == "SATISFIED"
    assert r_full.selected_context_items == ("opt-high",)
    assert r_full.dropped_context_items == ("opt-low", "opt-third")
    assert r_full.truncation_marker == {
        "dropped_item_ids": ["opt-low", "opt-third"],
        "kept_item_ids": ["opt-high"],
        "truncated": True,
    }
    assert r_full.canonical_bytes is not None
    assert r_full.step_pack_digest == f"sha256:{hashlib.sha256(r_full.canonical_bytes).hexdigest()}"

    # Exact 1-byte optional_context budget boundary (kills steppack M0121-M0135)
    r_one_opt = compile_canonical_step_pack(
        phase="P5",
        task_ref="T1",
        provenance=prov,
        pinned_skills=("SK-2", "SK-1"),
        context_budget_bytes=4096,
        spec_anchor_digest=NZ_DIG,
        optional_context_items=[("a", "ok")],
        optional_precedence=("a",),
    )
    assert r_one_opt.canonical_bytes is not None
    exact_one_bytes = len(r_one_opt.canonical_bytes)
    r_exact_fit = compile_canonical_step_pack(
        phase="P5",
        task_ref="T1",
        provenance=prov,
        pinned_skills=("SK-2", "SK-1"),
        context_budget_bytes=exact_one_bytes,
        spec_anchor_digest=NZ_DIG,
        optional_context_items=[("a", "ok")],
        optional_precedence=("a",),
    )
    assert r_exact_fit.selected_context_items == ("a",)
    assert r_exact_fit.dropped_context_items == ()
    r_exact_minus1 = compile_canonical_step_pack(
        phase="P5",
        task_ref="T1",
        provenance=prov,
        pinned_skills=("SK-2", "SK-1"),
        context_budget_bytes=exact_one_bytes - 1,
        spec_anchor_digest=NZ_DIG,
        optional_context_items=[("a", "ok")],
        optional_precedence=("a",),
    )
    assert r_exact_minus1.selected_context_items == ()
    assert r_exact_minus1.dropped_context_items == ("a",)
    # Two items where first fits with 1 remaining item exercises remaining_ids & truncated=True (kills M0121-M0130)
    r_two_doc = json.loads(r_one_opt.canonical_bytes.decode("utf-8"))
    r_two_doc["truncation_marker"] = {"dropped_item_ids": ["b"], "kept_item_ids": ["a"], "truncated": True}
    two_fit_bytes = len(json.dumps(r_two_doc, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))
    r_two_exact = compile_canonical_step_pack(
        phase="P5",
        task_ref="T1",
        provenance=prov,
        pinned_skills=("SK-2", "SK-1"),
        context_budget_bytes=two_fit_bytes,
        spec_anchor_digest=NZ_DIG,
        optional_context_items=[("a", "ok"), ("b", "zz")],
        optional_precedence=("a", "b"),
    )
    assert r_two_exact.selected_context_items == ("a",)
    assert r_two_exact.dropped_context_items == ("b",)
    r_two_minus1 = compile_canonical_step_pack(
        phase="P5",
        task_ref="T1",
        provenance=prov,
        pinned_skills=("SK-2", "SK-1"),
        context_budget_bytes=two_fit_bytes - 1,
        spec_anchor_digest=NZ_DIG,
        optional_context_items=[("a", "ok"), ("b", "zz")],
        optional_precedence=("a", "b"),
    )
    assert r_two_minus1.selected_context_items == ()
    assert r_two_minus1.dropped_context_items == ("a", "b")

    # resume_canonical_step_pack
    res_t, ok_t = resume_canonical_step_pack(
        phase="P5", task_ref="T1", provenance=prov, pinned_skills=(), context_budget_bytes=4096, spec_anchor_digest=NZ_DIG, transcript_only_authority=True
    )
    assert ok_t is False and res_t.reason_code == "TRANSCRIPT_ONLY_AUTHORITY_REJECTED"

    res_st, ok_st = resume_canonical_step_pack(
        phase="P5", task_ref="T1", provenance=prov, pinned_skills=(), context_budget_bytes=4096, spec_anchor_digest=NZ_DIG, expected_objective_revision="wrong-rev"
    )
    assert ok_st is False and res_st.reason_code == "STALE_MANDATORY_OBJECTIVE_ANCHOR"
    assert res_st.detail == f"Expected objective_revision='wrong-rev', got {prov.binding.objective_revision!r}"  # type: ignore[union-attr]

    res_ok, ok_ok = resume_canonical_step_pack(
        phase="P5",
        task_ref="T1",
        provenance=prov,
        pinned_skills=(),
        context_budget_bytes=4096,
        spec_anchor_digest=NZ_DIG,
        expected_objective_revision=prov.binding.objective_revision,  # type: ignore[union-attr]
    )
    assert ok_ok is True and res_ok.gate_output == "SATISFIED"

    # QuestionBatchTracker validation and states (boundary 0 kills M0196, M0202, M0214, M0218, M0234, M0238)
    qt_zero = QuestionBatchTracker(question_budget=0, max_open_blockers=0)
    assert qt_zero.question_budget == 0 and qt_zero.max_open_blockers == 0
    with pytest.raises(ValueError, match="question_budget must be non-negative int"):
        QuestionBatchTracker(question_budget=-1)
    with pytest.raises(ValueError, match="max_open_blockers must be non-negative int"):
        QuestionBatchTracker(max_open_blockers=True)  # type: ignore[arg-type]
    qt = QuestionBatchTracker(question_budget=2)
    b1 = qt.submit_batch(non_blocking_count=1, registry_authority=AUTH)
    assert b1["effective_status"] == "OK" and b1["over_budget"] is False
    assert b1["question_budget"] == 2
    assert b1["pd_ch3_012"].state == GateState.SATISFIED
    b1_no_auth = qt.submit_batch(non_blocking_count=0)
    assert b1_no_auth["pd_ch2_063"] is None and b1_no_auth["pd_ch3_012"] is None
    b2 = qt.submit_batch(non_blocking_count=2, registry_authority=AUTH)
    assert b2["effective_status"] == "OVER_BUDGET" and b2["over_budget"] is True
    b3 = qt.submit_batch(non_blocking_count=-5, blocking_question_ids=["BQ-1", "BQ-1"], registry_authority=AUTH)
    assert b3["effective_status"] == "BLOCKED_ON_HUMAN"
    assert b3["open_blockers"] == ["BQ-1"]
    expected_blockers_dig = hashlib.sha256(b'["BQ-1"]').hexdigest()
    assert b3["open_blockers_digest"] == f"sha256:{expected_blockers_dig}"
    assert b3["questions_asked"] == 3  # negative non_blocking clamped to 0
    assert b3["pd_ch2_063"].state == GateState.SATISFIED
    assert b3["pd_ch3_012"].state == GateState.BLOCKED_ON_HUMAN
    assert b3["pd_ch3_012"].must_id == "PD-CH3-012"

    # Non-over-budget blocker batch keeps PD-CH3-012 SATISFIED (kills steppack M0231)
    qt_nb = QuestionBatchTracker(question_budget=2)
    b_nb = qt_nb.submit_batch(non_blocking_count=1, blocking_question_ids=["BQ-1"], registry_authority=AUTH)
    assert b_nb["pd_ch3_012"].state == GateState.SATISFIED

    # project_proportional_ceremony defaults, no-authority, and flow_identity detail (kills M0172-M0177, M0189)
    from sclass.guidance.steppack import project_proportional_ceremony

    p_lane, p_phases, p_60_none, p_09_none = project_proportional_ceremony(lane_inputs={})
    assert p_lane == "STANDARD"
    assert p_phases[0] == "P0"
    assert p_60_none is None and p_09_none is None
    _, _, p_60_ok, p_09_ok = project_proportional_ceremony(lane_inputs={}, registry_authority=AUTH)
    assert p_60_ok is not None and p_60_ok.state == GateState.SATISFIED
    assert p_09_ok is not None and p_09_ok.state == GateState.SATISFIED
    assert p_09_ok.detail == "User-facing flow 'steppack-lane-STANDARD' preserves gates with computed lane 'STANDARD_LANE'"
    _, _, _, p_09_miss = project_proportional_ceremony(lane_inputs={}, contract_tests_present=False, registry_authority=AUTH)
    assert p_09_miss is not None and p_09_miss.state == GateState.MISSING
    assert p_09_miss.detail == "User-facing flow 'steppack-lane-STANDARD' omits required contract test"

    # GuidanceResourceRegistry (exact messages + _resources state kills M0298-M0313)
    greg = GuidanceResourceRegistry(max_bytes=10, max_refs=1)
    gr_pol = greg.register(GuidanceResource("r-pol", "1.0", "ok", ("a",), conflicts_with_policy=True), registry_authority=AUTH)
    assert gr_pol.detail == "POLICY_SUBORDINATION_CONFLICT: resource 'r-pol' conflicts with frozen policy (Guidance resource must be versioned, bounded, and subordinate to policy and kernel authorization)"
    assert "r-pol" not in greg._resources
    gr_ver = greg.register(GuidanceResource("r-ver", "  ", "ok", ("a",)), registry_authority=AUTH)
    assert gr_ver.detail == "UNVERSIONED_GUIDANCE_RESOURCE: resource 'r-ver' must declare a non-empty version (Guidance resource must be versioned, bounded, and subordinate to policy and kernel authorization)"
    assert "r-ver" not in greg._resources
    gr_bnd = greg.register(GuidanceResource("r-bnd", "1.0", "x" * 11, ("a",)), registry_authority=AUTH)
    assert gr_bnd.detail == "RESOURCE_BOUND_EXCEEDED: resource 'r-bnd' exceeds byte/ref cap (Guidance resource must be versioned, bounded, and subordinate to policy and kernel authorization)"
    assert "r-bnd" not in greg._resources
    assert greg.register(GuidanceResource("r-ref", "1.0", "ok", ("a", "b")), registry_authority=AUTH).detail.startswith("RESOURCE_BOUND_EXCEEDED:")
    assert greg.register(GuidanceResource("r1", "1.0", "ok", ("a",)), registry_authority=AUTH).state == GateState.SATISFIED
    assert "r1" in greg._resources

    # compile_step_pack_for_mcp with state=None and empty-requirements state exercises defaults (kills steppack M0315-M0333)
    mcp_res = compile_step_pack_for_mcp(phase="P5", task_ref="T1", provenance=prov, state=state, pinned_skills=("SK-1",))
    assert mcp_res["gate_output"] == "SATISFIED"
    assert mcp_res["canonical_bytes_hex"] is not None
    assert mcp_res["step_pack_digest"].startswith("sha256:")
    mcp_res_doc = json.loads(bytes.fromhex(mcp_res["canonical_bytes_hex"]).decode("utf-8"))
    assert mcp_res_doc["anchors"]["requirement_refs"] == ["REQ-1"]
    assert mcp_res_doc["anchors"]["obligation_refs"] == []
    assert mcp_res_doc["anchors"]["decision_approval_refs"] == []
    mcp_keys = {
        "canonical_bytes_hex", "computed_lane", "detail", "gate_output",
        "mandatory_bytes", "overflowed_anchor", "reason_code",
        "required_phases", "step_pack_digest",
    }
    assert set(mcp_res.keys()) == mcp_keys
    assert mcp_res["reason_code"] == "OK"
    assert mcp_res["overflowed_anchor"] is None
    mcp_none = compile_step_pack_for_mcp(phase="P5", task_ref="T1", provenance=prov, state=None, pinned_skills=("SK-1",))
    assert mcp_none["gate_output"] == "SATISFIED"
    mcp_doc = json.loads(bytes.fromhex(mcp_none["canonical_bytes_hex"]).decode("utf-8"))
    assert mcp_doc["anchors"]["requirement_refs"] == ["REQ-1"]
    assert mcp_doc["anchors"]["obligation_refs"] == ["OBL-1"]
    assert mcp_doc["anchors"]["verification_step_refs"] == ["pytest"]
    assert mcp_doc["anchors"]["decision_approval_refs"] == []
    # Boundary context_budget_bytes=8192 default check (not smaller)
    assert compile_step_pack_for_mcp(phase="P5", task_ref="T1", provenance=prov, state=state, pinned_skills=("SK-1",), context_budget_bytes=8192)["gate_output"] == "SATISFIED"
    # Non-empty requirements/obligations/approval_records forwarded to anchors (kills steppack M0316, M0317, M0320, M0321, M0324, M0325)
    class _FakeObls:
        _obligations = {"OBL-REAL-1": object()}

    class _FakeState:
        requirements = {"REQ-REAL-1": object()}
        obligations = _FakeObls()
        approval_records = {"APR-REAL-1": object()}

    mcp_pop = compile_step_pack_for_mcp(phase="P5", task_ref="T1", provenance=prov, state=_FakeState(), pinned_skills=("SK-1",))  # type: ignore[arg-type]
    assert mcp_pop["gate_output"] == "SATISFIED"
    mcp_pop_doc = json.loads(bytes.fromhex(mcp_pop["canonical_bytes_hex"]).decode("utf-8"))
    assert mcp_pop_doc["anchors"]["requirement_refs"] == ["REQ-REAL-1"]
    assert mcp_pop_doc["anchors"]["obligation_refs"] == ["OBL-REAL-1"]
    assert mcp_pop_doc["anchors"]["decision_approval_refs"] == ["APR-REAL-1"]

    # producers module bindings & wrappers (Block5ProducerBinding immutability kills producers M0016)
    assert BLOCK5_MUST_IDS == (
        "PD-CH7-009",
        "PD-CH7-012",
        "PD-CH7-016",
        "PD-CH2-060",
        "PD-CH2-063",
        "PD-CH3-003",
        "PD-CH3-007",
        "PD-CH3-009",
        "PD-CH3-012",
        "PD-CH3-018",
        "PD-CH4-007",
        "PD-CH7-008",
        "PD-CH7-011",
        "PD-CH7-013",
        "PD-CH7-014",
    )
    assert set(BLOCK5_MUST_PRODUCERS.keys()) == set(BLOCK5_MUST_IDS)
    expected_bindings = {
        "PD-CH7-009": ("WI-121", "sclass.mcp.wire.producers", "evaluate_wire_idempotency_must"),
        "PD-CH7-012": ("WI-121", "sclass.mcp.wire.producers", "evaluate_wire_session_bindings_must"),
        "PD-CH7-016": ("WI-121", "sclass.mcp.wire.producers", "evaluate_wire_envelope_must"),
        "PD-CH2-060": ("WI-122", "sclass.guidance.steppack", "project_proportional_ceremony"),
        "PD-CH2-063": ("WI-122", "sclass.guidance.steppack", "QuestionBatchTracker.submit_batch"),
        "PD-CH3-003": ("WI-122", "sclass.guidance.steppack", "evaluate_clarification_scope_from_state"),
        "PD-CH3-007": ("WI-122", "sclass.guidance.steppack", "evaluate_work_type_projection_from_state"),
        "PD-CH3-009": ("WI-122", "sclass.guidance.steppack", "project_proportional_ceremony"),
        "PD-CH3-012": ("WI-122", "sclass.guidance.steppack", "QuestionBatchTracker.submit_batch"),
        "PD-CH3-018": ("WI-122", "sclass.guidance.steppack", "evaluate_clarification_authorized_outcome_from_state"),
        "PD-CH4-007": ("WI-122", "sclass.guidance.steppack", "resume_canonical_step_pack"),
        "PD-CH7-008": ("WI-122", "sclass.guidance.steppack", "GuidanceResourceRegistry.register"),
        "PD-CH7-011": ("WI-123", "sclass.guidance.developer_actions", "IDEFallbackMatrix.resolve"),
        "PD-CH7-013": ("WI-123", "sclass.guidance.developer_actions", "DeveloperActionService"),
        "PD-CH7-014": ("WI-123", "sclass.guidance.developer_actions", "NotificationProjector.project"),
    }
    for mid, (wi, pmod, pname) in expected_bindings.items():
        b = BLOCK5_MUST_PRODUCERS[mid]
        assert b.must_id == mid
        assert b.wi == wi
        assert b.producer_module == pmod
        assert b.producer_name == pname
        assert callable(b.producer_callable)
    with pytest.raises(AttributeError):
        BLOCK5_MUST_PRODUCERS["PD-CH7-009"].wi = "WI-999"  # type: ignore[misc]

    assert produce_pd_ch7_009(
        idempotent_replay_bytes_equal=True,
        conflict_detected=True,
        version_conflict_typed_error=True,
        registry_authority=AUTH,
    ).state == GateState.SATISFIED
    assert produce_pd_ch7_012(
        session_bindings={
            "task_id": "T1",
            "target_snapshot": NZ_DIG,
            "canonical_revision": "r1",
            "pinned_skill_digests": [NZ_DIG],
            "pinned_pack_digests": [NZ_DIG_2],
        },
        transport_claims_canonical_authority=False,
        registry_authority=AUTH,
    ).state == GateState.SATISFIED
    assert produce_pd_ch7_016(raw_request={}, response_envelope={}, registry_authority=AUTH).must_id == "PD-CH7-016"
    assert produce_pd_ch2_060(
        lane_inputs={}, defect_origin_phase="P2", replay_start_phase="P2", registry_authority=AUTH
    ).state == GateState.SATISFIED
    assert produce_pd_ch3_009(
        lane_inputs={}, contract_tests_present=True, registry_authority=AUTH
    ).state == GateState.SATISFIED
    assert produce_pd_ch2_063(
        question_budget=2, non_blocking_count=1, registry_authority=AUTH
    ).state == GateState.SATISFIED
    assert produce_pd_ch2_063(
        question_budget=2, non_blocking_count=3, blocking_question_ids=["BQ-1"], treated_as_complete=True, registry_authority=AUTH
    ).state == GateState.MISSING
    assert produce_pd_ch2_063(
        question_budget=2, non_blocking_count=1, blocking_question_ids=["BQ-1"], registry_authority=AUTH
    ).state == GateState.SATISFIED
    assert produce_pd_ch3_012(
        question_budget=2, non_blocking_count=1, interruption_budget_attested=False, registry_authority=AUTH
    ).state == GateState.MISSING
    assert produce_pd_ch3_012(
        question_budget=2, non_blocking_count=1, blocking_question_ids=["BQ-1"], interruption_budget_attested=False, registry_authority=AUTH
    ).state == GateState.MISSING
    assert produce_pd_ch3_012(
        question_budget=2, non_blocking_count=1, interruption_budget_attested=True, registry_authority=AUTH
    ).state == GateState.SATISFIED
    assert produce_pd_ch3_003(
        state=state, decision_id="none", scope_changed=True, human_confirmed=False, registry_authority=AUTH
    ).state == GateState.BLOCKED_ON_HUMAN
    assert produce_pd_ch3_007(
        state=state, decision_id="none", projected_work_type="FEATURE", agent_override_attempted=False, registry_authority=AUTH
    ).state == GateState.MISSING
    assert produce_pd_ch3_018(
        state=state, decision_id="none", clarification_id="c1", is_model_inference=False, is_silent=False, registry_authority=AUTH
    ).state == GateState.MISSING
    # produce_pd_ch4_007: transcript_only_authority, empty pinned_guidance_digests, and satisfied
    g407_tr = produce_pd_ch4_007(
        pinned_guidance_digests=[NZ_DIG],
        registry_authority=AUTH,
        phase="P5", task_ref="T1", provenance=prov, pinned_skills=(), context_budget_bytes=4096, spec_anchor_digest=NZ_DIG, transcript_only_authority=True,
    )
    assert g407_tr.state == GateState.MISSING and g407_tr.detail.startswith("TRANSCRIPT_ONLY_AUTHORITY_REJECTED:")
    g407_ep = produce_pd_ch4_007(
        pinned_guidance_digests=[],
        registry_authority=AUTH,
        phase="P5", task_ref="T1", provenance=prov, pinned_skills=(), context_budget_bytes=4096, spec_anchor_digest=NZ_DIG,
    )
    assert g407_ep.state == GateState.MISSING and g407_ep.detail == (
        "EMPTY_PINNED_GUIDANCE_DIGESTS: pinned_guidance_digests must be non-empty "
        "(Invalid type or empty value for key 'pinned_guidance_digests': expected non-empty Sequence, got list)"
    )
    g407_ok = produce_pd_ch4_007(
        pinned_guidance_digests=[NZ_DIG],
        registry_authority=AUTH,
        phase="P5", task_ref="T1", provenance=prov, pinned_skills=(), context_budget_bytes=4096, spec_anchor_digest=NZ_DIG,
    )
    assert g407_ok.state == GateState.SATISFIED
    assert produce_pd_ch7_008(resource=GuidanceResource("g1", "1.0", "hi", ("r1",)), registry_authority=AUTH).state == GateState.SATISFIED
    assert produce_pd_ch7_011(declaration=IDEHostCapabilityDeclaration("h", "1", "E1", True), registry_authority=AUTH).state == GateState.SATISFIED
    assert produce_pd_ch7_014(gate_projections=[("PD-CH7-013", "c1", g407_ok)], binding_digest=NZ_DIG, registry_authority=AUTH).state == GateState.SATISFIED


def test_developer_action_service_error_paths_and_producer(tmp_path: pathlib.Path) -> None:
    store = SQLiteEventStore(str(tmp_path / "da.sqlite"))
    try:
        cp = SClassControlPlane(store)
        pdir = PrincipalDirectory([PrincipalRecord("alice", S.ActorKind.HUMAN, "alice", "key-1", is_agent=False)])
        svc = DeveloperActionService(cp, pdir)
        human = S.ActorIdentity("alice", S.ActorKind.HUMAN, None)
        worker = S.ActorIdentity("agent-1", S.ActorKind.WORKER, "exec-1")

        def _cmd(ev_type: S.EventType, actor: S.ActorIdentity, payload: dict) -> S.Command:
            return S.Command(
                command_id="cmd-1",
                workspace_id="ws-da",
                actor=actor,
                event_type=ev_type,
                payload=S.FrozenMap.from_items(payload.items()),
                expected_head=S.Digest(ZERO_DIG),
                actor_signature=None,
                aggregate_id="agg-1",
            )

        # Wrong event type for approve / waive / escalate (exact messages & defaults kill M0106-M0135)
        out_bad_app = svc.approve(principal_id="alice", command=_cmd(S.EventType.DECISION_CREATED, human, {}), registry_authority=AUTH)
        assert out_bad_app.action == "approve"
        assert out_bad_app.authorized is False
        assert out_bad_app.reason_code == "INVALID_ACTION_EVENT_TYPE"
        assert out_bad_app.event_head_sequence == 0
        assert out_bad_app.replay_verified is False
        assert out_bad_app.detail == "Action 'approve' expected event type APPROVAL_RECORDED, got DECISION_CREATED"
        assert out_bad_app.pd_ch7_013 is not None
        assert out_bad_app.pd_ch7_013.must_id == "PD-CH7-013"
        assert out_bad_app.pd_ch7_013.detail == "INVALID_ACTION_EVENT_TYPE: Action 'approve' expected event type APPROVAL_RECORDED, got DECISION_CREATED (Consequential developer action failed authorization/scope gate or did not emit admissible observation)"
        with pytest.raises(AttributeError):
            out_bad_app.authorized = True  # type: ignore[misc]

        out_bad_waive = svc.waive(principal_id="alice", command=_cmd(S.EventType.DECISION_CREATED, human, {}), registry_authority=None)
        assert out_bad_waive.reason_code == "INVALID_ACTION_EVENT_TYPE"
        assert out_bad_waive.pd_ch7_013 is None

        out_bad_esc = svc.escalate(principal_id="alice", command=_cmd(S.EventType.APPROVAL_RECORDED, human, {}), registry_authority=AUTH)
        assert out_bad_esc.reason_code == "INVALID_ACTION_EVENT_TYPE"

        # Invalid reject outcome (with and without authority -> kills M0235, M0237)
        out_bad_rej = svc.reject(principal_id="alice", command=_cmd(S.EventType.DECISION_OUTCOME_RECORDED, human, {}), registry_authority=AUTH)
        assert out_bad_rej.action == "reject"
        assert out_bad_rej.authorized is False
        assert out_bad_rej.reason_code == "INVALID_REJECTION_OUTCOME"
        assert out_bad_rej.detail == "reject requires DecisionOutcome with outcome_status='REJECTED'"
        assert out_bad_rej.pd_ch7_013 is not None
        assert out_bad_rej.pd_ch7_013.must_id == "PD-CH7-013"
        assert out_bad_rej.pd_ch7_013.detail == "INVALID_REJECTION_OUTCOME: reject requires DecisionOutcome with outcome_status='REJECTED' (Consequential developer action failed authorization/scope gate or did not emit admissible observation)"
        out_bad_rej_no_auth = svc.reject(principal_id="alice", command=_cmd(S.EventType.DECISION_OUTCOME_RECORDED, human, {}), registry_authority=None)
        assert out_bad_rej_no_auth.pd_ch7_013 is None

        # Unauthorized principal (worker)
        out_unauth = svc.approve(principal_id="agent-1", command=_cmd(S.EventType.APPROVAL_RECORDED, worker, {}), registry_authority=AUTH)
        assert out_unauth.authorized is False
        assert out_unauth.reason_code == "NOT_AUTHORIZED"
        assert out_unauth.pd_ch7_013 is not None
        assert out_unauth.pd_ch7_013.must_id == "PD-CH7-013"
        assert out_unauth.pd_ch7_013.detail == "NOT_AUTHORIZED: Principal 'agent-1' has forbidden actor kind WORKER (Consequential developer action failed authorization/scope gate or did not emit admissible observation)"

        # produce_pd_ch7_013 wrapper routes through DeveloperActionService
        g713 = produce_pd_ch7_013(
            service=svc,
            action="approve",
            principal_id="agent-1",
            command=_cmd(S.EventType.APPROVAL_RECORDED, worker, {}),
            registry_authority=AUTH,
        )
        assert g713.state == GateState.MISSING
        assert g713.detail.startswith("NOT_AUTHORIZED:")

        # Authorized principal submitting unsigned command hits ControlPlane rejection (kills M0181-M0193)
        out_cp = svc.escalate(principal_id="alice", command=_cmd(S.EventType.DECISION_CREATED, human, {}), registry_authority=AUTH)
        assert out_cp.authorized is False
        assert out_cp.reason_code in ("FROZEN_REDUCER_REJECTED",) or out_cp.reason_code.startswith("CONTROL_PLANE_")
        assert out_cp.pd_ch7_013 is not None and out_cp.pd_ch7_013.state == GateState.MISSING
        assert out_cp.pd_ch7_013.must_id == "PD-CH7-013"
        assert out_cp.pd_ch7_013.detail == (
            f"{out_cp.reason_code}: {out_cp.detail} "
            "(Consequential developer action failed authorization/scope gate or did not emit admissible observation)"
        )
        out_cp_no_auth = svc.escalate(principal_id="alice", command=_cmd(S.EventType.DECISION_CREATED, human, {}), registry_authority=None)
        assert out_cp_no_auth.pd_ch7_013 is None

        # ValueError from control plane submit -> FROZEN_REDUCER_REJECTED (kills M0160-M0175)
        class _RaisingCP:
            def __init__(self, s: SQLiteEventStore) -> None:
                self.store = s

            def submit(self, _cmd_arg: S.Command) -> None:
                raise ValueError("boom-reducer")

        svc_val = DeveloperActionService(_RaisingCP(store), pdir)  # type: ignore[arg-type]
        out_val = svc_val.escalate(principal_id="alice", command=_cmd(S.EventType.DECISION_CREATED, human, {}), registry_authority=AUTH)
        assert out_val.authorized is False
        assert out_val.reason_code == "FROZEN_REDUCER_REJECTED"
        assert out_val.detail == "boom-reducer"
        assert out_val.pd_ch7_013 is not None
        assert out_val.pd_ch7_013.must_id == "PD-CH7-013"
        assert out_val.pd_ch7_013.detail == (
            "FROZEN_REDUCER_REJECTED: boom-reducer "
            "(Consequential developer action failed authorization/scope gate or did not emit admissible observation)"
        )
        out_val_no_auth = svc_val.escalate(principal_id="alice", command=_cmd(S.EventType.DECISION_CREATED, human, {}), registry_authority=None)
        assert out_val_no_auth.authorized is False
        assert out_val_no_auth.reason_code == "FROZEN_REDUCER_REJECTED"
        assert out_val_no_auth.pd_ch7_013 is None

        # IDEMPOTENT_REPLAY on empty store -> REPLAY_MISMATCH (kills developer_actions M0196, M0201, M0214-M0217)
        import types as _types
        from sclass_runtime_v6_0_1 import RuntimeDisposition

        class _ReplayCP:
            def __init__(self, s: SQLiteEventStore) -> None:
                self.store = s

            def submit(self, _cmd_arg: S.Command) -> _types.SimpleNamespace:
                return _types.SimpleNamespace(disposition=RuntimeDisposition.IDEMPOTENT_REPLAY, detail="replay-dup")

        svc_rep = DeveloperActionService(_ReplayCP(store), pdir)  # type: ignore[arg-type]
        out_rep = svc_rep.escalate(principal_id="alice", command=_cmd(S.EventType.DECISION_CREATED, human, {}), registry_authority=AUTH)
        assert out_rep.authorized is False
        assert out_rep.replay_verified is False
        assert out_rep.reason_code == "REPLAY_MISMATCH"
        assert out_rep.detail == "Action 'escalate' committed via ControlPlane (IDEMPOTENT_REPLAY) and verified from genesis"
        assert out_rep.pd_ch7_013 is not None and out_rep.pd_ch7_013.state == GateState.MISSING

        # Fake store controlling pre/post sequence, verify_chain, and replay (kills developer_actions M0196, M0205, M0207, M0213)
        def _run_fake_seq(pre_seq: int, post_seq: int, chain_status: S.ChainStatus, disp: RuntimeDisposition) -> Any:
            calls = [0]

            class _FakeStore:
                def _load_canonical_state(self, ws: str) -> Any:
                    calls[0] += 1
                    return S.replace(store._load_canonical_state(ws), event_sequence=pre_seq if calls[0] == 1 else post_seq)

                def verify_chain(self, ws: str, start: int, end: int) -> S.ChainStatus:
                    return chain_status

                def replay(self, ws: str) -> Any:
                    return S.replace(store._load_canonical_state(ws), event_sequence=post_seq)

            class _FakeCP:
                store = _FakeStore()

                def submit(self, _cmd_arg: S.Command) -> _types.SimpleNamespace:
                    return _types.SimpleNamespace(disposition=disp, detail="ok")

            return DeveloperActionService(_FakeCP(), pdir).escalate(  # type: ignore[arg-type]
                principal_id="alice",
                command=_cmd(S.EventType.DECISION_CREATED, human, {}),
                registry_authority=AUTH,
            )

        # Kills M0196 (and -> or): broken chain with post_seq >= 1 must fail replay_ok
        o_m196 = _run_fake_seq(0, 1, S.ChainStatus.BROKEN_HASH, RuntimeDisposition.APPLIED)
        assert o_m196.authorized is False and o_m196.replay_verified is False and o_m196.reason_code == "REPLAY_MISMATCH"
        # Kills M0205 (>= -> <=): APPLIED without advancing sequence must fail replay_ok
        o_m205 = _run_fake_seq(1, 1, S.ChainStatus.VALID, RuntimeDisposition.APPLIED)
        assert o_m205.authorized is False and o_m205.replay_verified is False and o_m205.reason_code == "REPLAY_MISMATCH"
        # Kills M0207 (0 -> 1) and M0213 ('OK' -> ''): IDEMPOTENT_REPLAY keeping sequence passes
        o_m207 = _run_fake_seq(1, 1, S.ChainStatus.VALID, RuntimeDisposition.IDEMPOTENT_REPLAY)
        assert o_m207.authorized is True and o_m207.replay_verified is True and o_m207.reason_code == "OK"
        # Kills M0213 ('OK' -> ''): APPLIED advancing sequence passes with reason_code == 'OK'
        o_m213 = _run_fake_seq(0, 1, S.ChainStatus.VALID, RuntimeDisposition.APPLIED)
        assert o_m213.authorized is True and o_m213.replay_verified is True and o_m213.reason_code == "OK"

        # steppack M0324: compile_step_pack_for_mcp with non-object state='bad' must not AttributeError
        from sclass.guidance.provenance import resolve_state_binding_provenance
        from sclass.guidance.steppack import compile_step_pack_for_mcp
        st_mcp, _ = _make_canonical_state(tmp_path)
        prov_mcp = resolve_state_binding_provenance(st_mcp)
        res_mcp_bad = compile_step_pack_for_mcp(
            phase="P5", task_ref="T1", provenance=prov_mcp, state="bad", pinned_skills=("SK-1",)  # type: ignore[arg-type]
        )
        assert isinstance(res_mcp_bad, dict) and res_mcp_bad["computed_lane"] is not None
    finally:
        store.close()


def test_guidance_cl_behavioural_kills(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Behavioural kill-tests for 9 steppack + 1 developer_actions + 3 provenance mutants surfaced by CL-class fuzzing."""
    import types as _types
    import sclass.guidance.developer_actions as da_mod
    import sclass.guidance.provenance as pv_mod
    from sclass.guidance.steppack import (
        compile_step_pack_for_mcp,
        evaluate_clarification_authorized_outcome_from_state,
        evaluate_clarification_scope_from_state,
        evaluate_work_type_projection_from_state,
    )

    # developer_actions M0051: _canonical_utf8 must sort keys deterministically
    assert da_mod._canonical_utf8({"z": 1, "a": 2, "m": 3}) == b'{"a":2,"m":3,"z":1}'

    # provenance M0030, M0032: work_graph without _nodes must not AttributeError
    st_pv, _ = _make_canonical_state(tmp_path)
    st_no_nodes = S.replace(
        st_pv,
        governing_budget_lineages=S.FrozenMap.from_items(),
        work_graph=_types.SimpleNamespace(revision_id="rev-1"),
    )
    p_nn = pv_mod.resolve_state_binding_provenance(st_no_nodes)
    assert p_nn.status == "BLOCKED"
    assert p_nn.workspace_id == "ws-s5b"

    # provenance M0156: load_state_binding_provenance default execution_generation must be 1 (not 2)
    class _MockStore:
        def __init__(self, _p: str) -> None:
            pass

        def _load_canonical_state(self, _ws: str) -> S.EngineeringState:
            return st_pv

        def close(self) -> None:
            pass

    monkeypatch.setattr(pv_mod, "SQLiteEventStore", _MockStore)
    p_def = pv_mod.load_state_binding_provenance(str(tmp_path / "pop.db"), "ws-s5b")
    assert p_def.status == "SOURCED"
    assert p_def.binding is not None
    assert p_def.binding.execution_generation == 1

    # steppack M0240, M0247, M0249, M0253, M0256, M0261, M0263, M0267: duck-typed states
    class _Duck:
        def __init__(self, **kw: Any) -> None:
            for k, v in kw.items():
                setattr(self, k, v)

    assert evaluate_clarification_scope_from_state(
        _Duck(), decision_id="d1", scope_changed=True, human_confirmed=False, registry_authority=AUTH  # type: ignore[arg-type]
    ).state == GateState.BLOCKED_ON_HUMAN
    assert evaluate_work_type_projection_from_state(
        _Duck(), decision_id="d1", projected_work_type="FEATURE", agent_override_attempted=False, registry_authority=AUTH  # type: ignore[arg-type]
    ).state == GateState.MISSING
    assert evaluate_clarification_authorized_outcome_from_state(
        _Duck(), decision_id="d1", clarification_id="c1", is_model_inference=False, is_silent=False, registry_authority=AUTH  # type: ignore[arg-type]
    ).state == GateState.MISSING

    fake_dec = _types.SimpleNamespace(selected_option_id="OPT-A", decision_id="d1")
    fake_out = _types.SimpleNamespace(outcome_status="APPROVED", decision_id="d1")
    # Decision present without outcome must not AttributeError (kills M0253, M0267)
    assert evaluate_work_type_projection_from_state(
        _Duck(decisions={"d1": fake_dec}, decision_outcomes={}),  # type: ignore[arg-type]
        decision_id="d1", projected_work_type="FEATURE", agent_override_attempted=False, registry_authority=AUTH,
    ).state == GateState.MISSING
    assert evaluate_clarification_authorized_outcome_from_state(
        _Duck(decisions={"d1": fake_dec}, decision_outcomes={}),  # type: ignore[arg-type]
        decision_id="d1", clarification_id="c1", is_model_inference=False, is_silent=False, registry_authority=AUTH,
    ).state == GateState.MISSING
    # Both present: verify exact ':' separator in canonical_decision_outcome (kills M0256)
    g_007 = evaluate_work_type_projection_from_state(
        _Duck(decisions={"d1": fake_dec}, decision_outcomes={"d1": fake_out}),  # type: ignore[arg-type]
        decision_id="d1", projected_work_type="FEATURE", agent_override_attempted=False, registry_authority=AUTH,
    )
    assert g_007.state == GateState.SATISFIED
    assert "OPT-A:APPROVED" in g_007.detail

    # steppack M0315: exact default context_budget_bytes=8192 boundary (kills 8192 -> 8193)
    prov_mcp = pv_mod.resolve_state_binding_provenance(st_pv)
    r_8192 = compile_step_pack_for_mcp(
        phase="P5", task_ref="T1", provenance=prov_mcp, state=st_pv, pinned_skills=("SK-" + "x" * 7800,)
    )
    assert r_8192["reason_code"] == "MANDATORY_ANCHOR_BUDGET_OVERFLOW:selected_skill_pack_digests"
    assert "exceed context_budget_bytes (8192)" in r_8192["detail"]
    assert r_8192["mandatory_bytes"] > 8192


def test_guidance_hold_fix_behavioural_kills() -> None:
    """Behavioural kill-tests for provenance M0036/M0038 and steppack M0175."""
    import types as _types
    import sclass.guidance.provenance as pv_mod
    from sclass.guidance.steppack import project_proportional_ceremony

    # provenance M0036 (L70 branch_true_false) and M0038 (L70 bool_op_swap):
    # (a) empty work_graph._nodes must return None (mutants raise IndexError)
    st_empty = _types.SimpleNamespace(
        governing_budget_lineages={},
        causal_frontier=object(),
        work_graph=_types.SimpleNamespace(_nodes={}),
    )
    assert pv_mod._resolve_budget_lineage_id(st_empty, None) is None  # type: ignore[arg-type]

    # (b) ambiguous distinct lineage_ids must return None (mutants return 'L1')
    st_ambig = _types.SimpleNamespace(
        governing_budget_lineages={},
        causal_frontier=object(),
        work_graph=_types.SimpleNamespace(
            _nodes={
                "n1": _types.SimpleNamespace(governing_budget_lineage_id="L1"),
                "n2": _types.SimpleNamespace(governing_budget_lineage_id="L2"),
            }
        ),
    )
    assert pv_mod._resolve_budget_lineage_id(st_ambig, None) is None  # type: ignore[arg-type]

    # (c) single whitespace-only lineage_id must return None (M0038 returns '')
    st_ws = _types.SimpleNamespace(
        governing_budget_lineages={},
        causal_frontier=object(),
        work_graph=_types.SimpleNamespace(
            _nodes={"n1": _types.SimpleNamespace(governing_budget_lineage_id="   ")}
        ),
    )
    assert pv_mod._resolve_budget_lineage_id(st_ws, None) is None  # type: ignore[arg-type]

    # steppack M0175 (L315 cmp_flip in project_proportional_ceremony):
    # Must drop agent_selected_lane and preserve depth_dimensions -> CRITICAL lane.
    lane, _phases, _g060, _g009 = project_proportional_ceremony(
        lane_inputs={"agent_selected_lane": "standard", "depth_dimensions": {"d1": "D4"}},
        registry_authority=AUTH,
    )
    assert lane == "CRITICAL"


