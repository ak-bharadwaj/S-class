"""Block 6 PR 6h behavioural survivor-kill tests for changed lines (fast, pure, zero bwrap)."""
from __future__ import annotations

import dataclasses
import pathlib
import sys
from types import SimpleNamespace

import pytest

_ROOT = pathlib.Path(__file__).resolve().parents[2]
for _p in (str(_ROOT / "10-CONFORMANCE"), str(_ROOT / "20-RUNTIME"), str(_ROOT / "src")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import sclass_semantics_v6_0_1 as S

from sclass.lifecycle.phases.p1 import run_p1
from sclass.lifecycle.phases.p4 import run_p4
from sclass.lifecycle.phases.p7 import run_p7
from sclass.lifecycle.phases.p10 import _derive_release_bindings, _digest_str, run_p10
from sclass.product.gate import GateState
from sclass.product.lifecycle_p1_p4 import (
    QUALIFIED_EVALUATOR_BOUNDARY as AUTH,
    _is_valid_digest_or_opaque,
    evaluate_pd_ch2_029_task_caps,
    evaluate_pd_ch2_031_work_graph_acyclic,
    evaluate_pd_ch2_032_write_set_overlap,
    evaluate_pd_ch2_056_discovery_completeness,
    evaluate_pd_ch2_057_skill_depth_precedence,
)
from sclass.product.lifecycle_p3a import (
    evaluate_pd_ch2_013_requirement_coverage,
    evaluate_pd_ch2_014_domain_invariants,
    evaluate_pd_ch2_015_architecture_provenance,
    evaluate_pd_ch2_016_dependency_relationships,
    evaluate_pd_ch2_017_domain_model_substance,
    evaluate_pd_ch2_018_architecture_record_substance,
)
from sclass.product.lifecycle_p3b import (
    evaluate_pd_ch2_020_decidable_invariants,
    evaluate_pd_ch2_021_cross_entity_constraints,
    evaluate_pd_ch2_022_change_surface_boundary_closure,
    evaluate_pd_ch2_023_boundary_data_flow_contracts,
    evaluate_pd_ch2_024_interface_signatures_typed_contracts,
)
from sclass.product.lifecycle_p3c_p8_p10 import (
    evaluate_pd_ch2_026_adr_design_digest_binding,
    evaluate_pd_ch2_028_unique_must_ids,
    evaluate_pd_ch2_052_p9_task_aggregation_findings_closure,
)
from sclass.product.lifecycle_p5 import (
    evaluate_pd_ch2_033_delta_sequence,
    evaluate_pd_ch2_034_red_run_validity,
    evaluate_pd_ch2_046_test_input_set_binding,
    evaluate_pd_ch2_047_red_classification_source,
)
from sclass.product.lifecycle_p6 import (
    evaluate_pd_ch2_038_scope_growth_stop,
    evaluate_pd_ch2_039_implementation_claims,
)
from sclass.product.lifecycle_p7 import (
    evaluate_pd_ch2_045_closure_ownership,
    evaluate_pd_ch2_050_deterministic_rerun,
)
from sclass.product.lifecycle_p11 import evaluate_pd_ch2_054_signal
from sclass.product.registry import evaluate
from tests.helpers.qualification_helpers import (
    test_adapter_ref_for as _adapter_ref,
    test_only_registry_authority,
    use_test_only_qualified_registry,
)

DIG = "sha256:" + "a" * 64
DIG2 = "sha256:" + "b" * 64
DIG3 = "sha256:" + "c" * 64
ZERO = "sha256:" + "0" * 64


def test_kill_p1_boundary_and_artifacts() -> None:
    auth = test_only_registry_authority()
    with use_test_only_qualified_registry():
        res = run_p1(
            discovery={"target_snapshot_digest": DIG, "target_snapshot_resolved": True, "index_coverage_ratio": 1.0, "high_impact_unknowns_resolved": True, "policy_floor_respected": True},
            target_snapshot_resolved=True,
            skills_resolved=True,
            pinned_skill_digests=["opaque-skill"],
            target_snapshot_digest="opaque-snap",
            policy_digest=DIG2,
            evaluator_record_ref="rec-1",
            profile_digest=DIG,
            policy_floor_digest=DIG3,
            f7_003_evidence=None,
            f7_004_evidence=None,
            f7_006_evidence=None,
            authority=auth,
        )
        o56 = res.by_must()["PD-CH2-056"]
        assert o56.state is GateState.MISSING and o56.must_id == "PD-CH2-056" and o56.failures == ["MISSING[PD-CH2-056]"]
        o57 = res.by_must()["PD-CH2-057"]
        assert o57.state is GateState.MISSING and o57.must_id == "PD-CH2-057" and o57.failures == ["MISSING[PD-CH2-057]"]
        assert res.artifacts["target_snapshot_digest"] == "opaque-snap"
        assert res.artifacts["policy_digest"] == DIG2
        assert res.artifacts["profile_digest"] == DIG
        assert res.artifacts["policy_floor_digest"] == DIG3
        assert res.artifacts["evaluator_record_ref"] == "rec-1"

        res_bad_pol = run_p1(
            discovery={"target_snapshot_digest": DIG, "target_snapshot_resolved": True, "index_coverage_ratio": 1.0, "high_impact_unknowns_resolved": True, "policy_floor_respected": True},
            target_snapshot_resolved=True,
            skills_resolved=True,
            pinned_skill_digests=[DIG],
            target_snapshot_digest=DIG,
            policy_digest="opaque-pol",
            evaluator_record_ref="rec-1",
            profile_digest=DIG,
            policy_floor_digest=DIG3,
            f7_003_evidence=None,
            f7_004_evidence=None,
            f7_006_evidence=None,
            authority=auth,
        )
        assert res_bad_pol.by_must()["PD-CH2-056"].state is GateState.MISSING

        res_empty_sk = run_p1(
            discovery={"target_snapshot_digest": DIG, "target_snapshot_resolved": True, "index_coverage_ratio": 1.0, "high_impact_unknowns_resolved": True, "policy_floor_respected": True},
            target_snapshot_resolved=True,
            skills_resolved=True,
            pinned_skill_digests=[],
            target_snapshot_digest=DIG,
            policy_digest=DIG2,
            evaluator_record_ref="rec-1",
            profile_digest=DIG,
            policy_floor_digest=DIG3,
            f7_003_evidence=None,
            f7_004_evidence=None,
            f7_006_evidence=None,
            authority=auth,
        )
        assert res_empty_sk.by_must()["PD-CH2-057"].state is GateState.MISSING


def test_kill_p4_omitted_total_units() -> None:
    auth = test_only_registry_authority()
    with use_test_only_qualified_registry():
        res = run_p4(
            lane_type="MICRO",
            task_units=2,
            task_count=2,
            total_units=None,
            graph_edges={"n1": []},
            tasks=[{"task_id": "n1", "declared_write_set": ["a.py"]}],
            authority=auth,
        )
        assert res.state is GateState.SATISFIED


def _ev_state_and_events():
    ev_state = dataclasses.replace(
        S.genesis_engineering_state("ws-6h"),
        evidence=S.FrozenMap.from_items([("ev-1", SimpleNamespace(verdict="SATISFIED"))]),
    )
    _obl_obj = S.Obligation(
        obligation_id="ob-1", objective_id="obj-1", revision=1, description="d",
        kind=S.ObligationKind.FUNCTIONAL, risk_tier=S.RiskTier.LOW, status=S.ObligationStatus.PENDING,
        depends_on=frozenset(), acceptance_contract_id="ac-1", satisfied_by=None,
    )
    _actor = S.ActorIdentity("v1", S.ActorKind.VERIFIER, None)
    _e1 = S.CanonicalEvent.create(
        "e-1", "c-1", "ws-6h", 1, S.EventType.OBLIGATION_CREATED, 1, "ob-1", _actor,
        "", "cor-1", S.FrozenMap.from_items([("obligation", _obl_obj), ("obligation_id", "ob-1")]),
        S.GENESIS_EVENT_HASH, "1", "6.0.1", S.UtcInstant(1),
    )
    _e2 = S.CanonicalEvent.create(
        "e-2", "c-2", "ws-6h", 2, S.EventType.OBLIGATION_SATISFIED, 1, "ob-1", _actor,
        "e-1", "cor-1", S.FrozenMap.from_items([("obligation_id", "ob-1"), ("evidence_id", "ev-1"), ("assessment_id", "ass-1")]),
        _e1.event_hash, "1", "6.0.1", S.UtcInstant(2),
    )
    return ev_state, (_e1, _e2)


def test_kill_p7_boundary_order_and_rerun_cap() -> None:
    auth = test_only_registry_authority()
    with use_test_only_qualified_registry():
        ev_state, ev_events = _ev_state_and_events()
        # Non-canonical raw_result_digest with has_execution_claim=True -> P7 boundary overrides PD-CH4-002
        res_bad = run_p7(
            evidence_identity_bound=True,
            current_target_bound=True,
            current_step_bound=True,
            adapter_name=_adapter_ref("PD-CH2-042")["adapter_id"],
            adapter_digest=_adapter_ref("PD-CH2-042")["adapter_digest"],
            category=_adapter_ref("PD-CH2-042")["category"],
            independence_level=2,
            required_floor=2,
            evidence_digest=DIG,
            current_code_digest=DIG,
            recorded_evaluation_instant=1_000,
            state=ev_state,
            events=ev_events,
            evidence_id="ev-1",
            obligation_id="ob-1",
            rerun_results=["PASS"],
            rerun_cap=0,
            has_execution_claim=True,
            has_structured_results=True,
            raw_result_digest="opaque-not-sha256",
            adapter_refs={
                "PD-CH2-042": _adapter_ref("PD-CH2-042"),
                "PD-CH4-002": _adapter_ref("PD-CH4-002"),
                "PD-CH2-045": _adapter_ref("PD-CH2-045"),
            },
            authority=auth,
        )
        o402 = res_bad.by_must()["PD-CH4-002"]
        assert o402.state is GateState.MISSING and o402.must_id == "PD-CH4-002" and o402.failures == ["MISSING[PD-CH4-002]"]
        assert "canonical non-zero sha256" in o402.detail
        # PD-CH2-050 must be SATISFIED because rerun_cap=0 was passed through
        assert res_bad.by_must()["PD-CH2-050"].state is GateState.SATISFIED
        # Kill p7 M0129/M0131/M0132: PD-CH2-045 adapter_ref forwarded when present in refs
        assert res_bad.by_must()["PD-CH2-045"].detail == "unexpected evidence key: ['adapter_ref']"
        # Canonical ordering: PD-CH2-045 strictly before PD-CH2-050 and appears exactly once
        mids = [mid for mid, _ in res_bad.gate_outputs]
        assert mids.count("PD-CH2-045") == 1
        assert mids.index("PD-CH2-045") < mids.index("PD-CH2-050")
        assert mids == ["PD-CH2-041", "PD-CH2-042", "PD-CH2-043", "PD-CH2-044", "PD-CH2-045", "PD-CH2-050", "PD-CH4-002"]

        # Without rerun_cap, single rerun must fail PD-CH2-050
        res_nocap = run_p7(
            evidence_identity_bound=True,
            current_target_bound=True,
            current_step_bound=True,
            adapter_name=_adapter_ref("PD-CH2-042")["adapter_id"],
            adapter_digest=_adapter_ref("PD-CH2-042")["adapter_digest"],
            category=_adapter_ref("PD-CH2-042")["category"],
            independence_level=2,
            required_floor=2,
            evidence_digest=DIG,
            current_code_digest=DIG,
            recorded_evaluation_instant=1_000,
            state=ev_state,
            events=ev_events,
            evidence_id="ev-1",
            obligation_id="ob-1",
            rerun_results=["PASS"],
            has_execution_claim=False,
            has_structured_results=False,
            raw_result_digest=None,
            adapter_refs={"PD-CH2-042": _adapter_ref("PD-CH2-042"), "PD-CH4-002": _adapter_ref("PD-CH4-002")},
            authority=auth,
        )
        assert res_nocap.by_must()["PD-CH2-050"].state is GateState.MISSING
        # has_execution_claim=False with None digest keeps PD-CH4-002 SATISFIED
        assert res_nocap.by_must()["PD-CH4-002"].state is GateState.SATISFIED


def _make_ts(snapshot_id: str = "ts-1") -> S.TargetSnapshot:
    return S.TargetSnapshot(
        snapshot_id=snapshot_id,
        workspace_id="ws-6h",
        repository_identity_digest=S.Digest(DIG),
        workspace_state_digest=S.Digest(DIG),
        dependency_lock_digest=S.Digest(DIG3),
        generated_state_digest=None,
        untracked_manifest_digest=S.Digest(DIG2),
        environment_digest=S.Digest(DIG2),
        toolchain_digest=S.Digest(DIG3),
        external_state_reference_digests=(),
        dependency_digests=S.FrozenMap(()),
        target_policy_version="1",
        created_at=S.UtcInstant(0),
    )


def _make_eng_snap(snapshot_id: str = "snap-A") -> S.EngineeringSnapshot:
    return S.EngineeringSnapshot(
        snapshot_id=snapshot_id,
        snapshot_schema_version=1,
        baseline_state_hash=S.Digest(DIG),
        workspace_state=S.GitCommitState("a" * 40, "b" * 40, S.Digest(DIG2)),
        world_model_revision="1",
        policy_version="1",
        risk_classifier_version="1",
        sdk_version="6.0.1",
        toolchain_version="3.12",
        platform_fingerprint=S.Digest(DIG3),
    )


def _make_rel_state(
    rel_policy_ver: str = "1",
    eng_snap_id: str = "snap-B",
    asnap_id: str = "as-1",
    asnap_dig: str = DIG,
) -> S.ReleaseState:
    return S.ReleaseState(
        release_id="r1",
        release_policy_version=rel_policy_ver,
        artifact_digest=S.Digest(DIG),
        target_environment="prod",
        blocking_obligations=(),
        waivers=(),
        final_assessments=(),
        provenance=(S.Digest(DIG),),
        engineering_snapshot=_make_eng_snap(eng_snap_id),
        acceptance_snapshot_id=asnap_id,
        acceptance_snapshot_digest=S.Digest(asnap_dig),
    )


def _make_asnap(asnap_id: str, td: str) -> S.AcceptanceSnapshot:
    return S.AcceptanceSnapshot(
        snapshot_id=asnap_id,
        workspace_id="ws-6h",
        causal_frontier_digest=S.Digest(DIG),
        target_snapshot_digest=S.Digest(td),
        objective_revision="1",
        obligation_graph_revision="1",
        workgraph_revision="1",
        policy_digest=S.Digest(DIG),
        authorization_lineage_digest=S.Digest(DIG),
        evidence_set_digest=S.Digest(DIG),
        assessment_strategy_digest=S.Digest(DIG),
        external_state_reference_digest=S.Digest(DIG),
        canonical_event_sequence=0,
        canonical_event_head_hash=S.Digest(S.GENESIS_EVENT_HASH),
    )


def test_kill_p10_digest_str_and_release_bindings() -> None:
    assert _digest_str(None) is None
    assert _digest_str("abc") == "abc"
    assert _digest_str(S.Digest(DIG)) == DIG
    assert _digest_str(SimpleNamespace(value="xyz")) is None
    assert _digest_str(123) is None

    # Non-EngineeringState inputs fail closed to empty bindings (DEBT-17 / kernel_view contract)
    assert _derive_release_bindings(None, "r1") == {}
    assert _derive_release_bindings(SimpleNamespace(), "") == {}
    assert _derive_release_bindings(SimpleNamespace(), 123) == {}  # type: ignore[arg-type]
    base_st = S.genesis_engineering_state("ws-6h")
    assert _derive_release_bindings(base_st, "r1") == {}

    # Fallback engineering_snapshot.snapshot_id vs target_snapshot.snapshot_id (missing acceptance_snapshot)
    ts_a = _make_ts("snap-A")
    st_fb = dataclasses.replace(
        base_st,
        policy_version="1",
        target_snapshot=ts_a,
        releases=S.FrozenMap.from_items([("r1", _make_rel_state("1", "snap-B", "missing-id"))]),
        acceptance_snapshots=S.FrozenMap(()),
    )
    assert _derive_release_bindings(st_fb, "r1") == {
        "expected_policy_version": "1",
        "release_policy_version": "1",
        "expected_target_snapshot": "snap-A",
        "release_target_snapshot": "snap-B",
    }

    # Matching engineering_snapshot fallback
    st_fb2 = dataclasses.replace(
        base_st,
        policy_version="1",
        target_snapshot=ts_a,
        releases=S.FrozenMap.from_items([("r1", _make_rel_state("1", "snap-A", "missing-id"))]),
        acceptance_snapshots=S.FrozenMap(()),
    )
    assert _derive_release_bindings(st_fb2, "r1")["release_target_snapshot"] == "snap-A"

    # Real S.TargetSnapshot + AcceptanceSnapshot digest binding + READY ReleaseEvaluation
    ts = _make_ts("ts-1")
    td = S.target_snapshot_digest(ts)
    rel_eval = S.ReleaseEvaluation(
        release_id="r1",
        acceptance_snapshot_digest=S.Digest(td),
        derived_obligation_results=S.FrozenMap(()),
        derived_assessment_results=S.FrozenMap(()),
        derived_waiver_results=S.FrozenMap(()),
        artifact_provenance_digest=S.Digest(DIG),
        evaluation_digest=S.Digest(DIG2),
        verdict=S.ReleaseVerdict.READY,
        evaluated_at=S.UtcInstant(1),
    )
    st_real = dataclasses.replace(
        base_st,
        policy_version="1",
        target_snapshot=ts,
        acceptance_snapshots=S.FrozenMap.from_items([("as-1", _make_asnap("as-1", td))]),
        releases=S.FrozenMap.from_items([("r1", _make_rel_state("1", "ts-1", "as-1", td))]),
        release_evaluations=S.FrozenMap.from_items([("r1", rel_eval)]),
    )
    assert _derive_release_bindings(st_real, "r1") == {
        "expected_policy_version": "1",
        "release_policy_version": "1",
        "expected_target_snapshot": td,
        "release_target_snapshot": td,
    }
    auth = test_only_registry_authority()
    with use_test_only_qualified_registry():
        r10 = run_p10(state=st_real, release_id="r1", product_checks_pass=True, authority=auth)
        assert r10.state is GateState.SATISFIED
        assert r10.artifacts["bindings"] == {
            "expected_policy_version": "1",
            "release_policy_version": "1",
            "expected_target_snapshot": td,
            "release_target_snapshot": td,
        }


def test_kill_lifecycle_p1_p4_survivors() -> None:
    assert _is_valid_digest_or_opaque(ZERO) is False
    assert _is_valid_digest_or_opaque(DIG) is True
    assert _is_valid_digest_or_opaque("opaque") is True
    assert _is_valid_digest_or_opaque("   ") is False

    r56 = evaluate_pd_ch2_056_discovery_completeness(True, 1.0, True, target_snapshot_digest=DIG, policy_digest="", evaluator_record_ref="rec", authority=AUTH)
    assert r56.state is GateState.MISSING and r56.must_id == "PD-CH2-056" and "policy_digest must be a non-empty string" == r56.detail
    r56_ref = evaluate_pd_ch2_056_discovery_completeness(True, 1.0, True, target_snapshot_digest=DIG, policy_digest=DIG2, evaluator_record_ref="  ", authority=AUTH)
    assert r56_ref.state is GateState.MISSING and r56_ref.must_id == "PD-CH2-056"
    r56_snap = evaluate_pd_ch2_056_discovery_completeness(True, 1.0, True, target_snapshot_digest=123, policy_digest=DIG2, evaluator_record_ref="rec", authority=AUTH)  # type: ignore[arg-type]
    assert r56_snap.state is GateState.MISSING and "target_snapshot_digest must be a non-empty string" == r56_snap.detail

    r57_p = evaluate_pd_ch2_057_skill_depth_precedence(True, [DIG], True, profile_digest="", policy_floor_digest=DIG2, authority=AUTH)
    assert r57_p.state is GateState.MISSING and r57_p.detail == "profile_digest must be a non-empty string"
    r57_f = evaluate_pd_ch2_057_skill_depth_precedence(True, [DIG], True, profile_digest=DIG, policy_floor_digest="", authority=AUTH)
    assert r57_f.state is GateState.MISSING and r57_f.detail == "policy_floor_digest must be a non-empty string"
    r57_d = evaluate_pd_ch2_057_skill_depth_precedence(True, [ZERO], True, profile_digest=DIG, policy_floor_digest=DIG2, authority=AUTH)
    assert r57_d.state is GateState.MISSING and r57_d.must_id == "PD-CH2-057"

    for bad_tot in (0, -1, True, "4"):
        rc = evaluate_pd_ch2_029_task_caps("MICRO", 1, 1, total_units=bad_tot, authority=AUTH)  # type: ignore[arg-type]
        assert rc.state is GateState.MISSING and rc.must_id == "PD-CH2-029"
    rc_over = evaluate_pd_ch2_029_task_caps("MICRO", 2, 2, total_units=9, authority=AUTH)
    assert rc_over.state is GateState.MISSING and rc_over.must_id == "PD-CH2-029" and rc_over.detail == "MICRO total units 9 exceeds 8-unit total cap"

    rg1 = evaluate_pd_ch2_031_work_graph_acyclic({"": []}, authority=AUTH)
    assert rg1.state is GateState.MISSING and rg1.must_id == "PD-CH2-031"
    rg2 = evaluate_pd_ch2_031_work_graph_acyclic({"A": 123}, authority=AUTH)  # type: ignore[dict-item]
    assert rg2.state is GateState.MISSING and rg2.must_id == "PD-CH2-031" and "must be a sequence/set, not int" in rg2.detail
    rg3 = evaluate_pd_ch2_031_work_graph_acyclic({"A": ["  "]}, authority=AUTH)
    assert rg3.state is GateState.MISSING and rg3.must_id == "PD-CH2-031" and rg3.detail == "Neighbors for A must be non-empty strings"

    rt1 = evaluate_pd_ch2_032_write_set_overlap(["not-a-map"], authority=AUTH)  # type: ignore[list-item]
    assert rt1.state is GateState.MISSING and rt1.must_id == "PD-CH2-032"
    rt2 = evaluate_pd_ch2_032_write_set_overlap([{"task_id": "T1", "declared_write_set": [123]}], authority=AUTH)
    assert rt2.state is GateState.MISSING and rt2.must_id == "PD-CH2-032" and "Task T1 declared_write_set" in rt2.detail
    rt3 = evaluate_pd_ch2_032_write_set_overlap([{"task_id": "T1", "declared_write_set": ["  "]}], authority=AUTH)
    assert rt3.state is GateState.MISSING and "Task T1 declared_write_set" in rt3.detail


def test_kill_lifecycle_p3a_survivors() -> None:
    # PD-CH2-013
    r = evaluate_pd_ch2_013_requirement_coverage(["bad"], authority=AUTH)  # type: ignore[list-item]
    assert r.state is GateState.MISSING and r.must_id == "PD-CH2-013"
    r = evaluate_pd_ch2_013_requirement_coverage([{"id": "R1", "semantic_coverage": "yes", "explicit_applicability": True}], authority=AUTH)
    assert r.state is GateState.MISSING and r.must_id == "PD-CH2-013" and "Requirement R1 semantic_coverage" in r.detail
    r = evaluate_pd_ch2_013_requirement_coverage([{"id": "R1", "semantic_coverage": True, "explicit_applicability": "yes"}], authority=AUTH)
    assert r.state is GateState.MISSING and r.must_id == "PD-CH2-013" and "explicit_applicability" in r.detail
    # PD-CH2-014
    r = evaluate_pd_ch2_014_domain_invariants(["bad"], authority=AUTH)  # type: ignore[list-item]
    assert r.state is GateState.MISSING and r.must_id == "PD-CH2-014"
    # PD-CH2-015
    r = evaluate_pd_ch2_015_architecture_provenance(["bad"], authority=AUTH)  # type: ignore[list-item]
    assert r.state is GateState.MISSING and r.must_id == "PD-CH2-015"
    r = evaluate_pd_ch2_015_architecture_provenance([{"name": "A", "provenance": {}}], authority=AUTH)
    assert r.state is GateState.MISSING and r.must_id == "PD-CH2-015"
    # PD-CH2-016
    r = evaluate_pd_ch2_016_dependency_relationships(["bad"], [("A", "B")], authority=AUTH)  # type: ignore[list-item]
    assert r.state is GateState.MISSING and r.must_id == "PD-CH2-016"
    for bad_edge in ("AB", ("A",), ("A", ""), ("", "B")):
        r = evaluate_pd_ch2_016_dependency_relationships([{"source": "A", "destination": "B"}], [bad_edge], authority=AUTH)  # type: ignore[list-item]
        assert r.state is GateState.MISSING and r.must_id == "PD-CH2-016"
    # PD-CH2-017
    r = evaluate_pd_ch2_017_domain_model_substance("bad", authority=AUTH)  # type: ignore[arg-type]
    assert r.state is GateState.MISSING and r.must_id == "PD-CH2-017"
    r = evaluate_pd_ch2_017_domain_model_substance({"entities": ["bad"]}, authority=AUTH)  # type: ignore[list-item]
    assert r.state is GateState.MISSING and r.must_id == "PD-CH2-017"
    for field in ("attributes", "invariants", "contracts"):
        r = evaluate_pd_ch2_017_domain_model_substance({"entities": [{"name": "E", field: "not-a-seq"}]}, authority=AUTH)
        assert r.state is GateState.MISSING and r.must_id == "PD-CH2-017" and f"Domain entity E substance fields" in r.detail
    # PD-CH2-018: aliases dependencies / data_flow + non-mapping + mapping/pair substance items
    r = evaluate_pd_ch2_018_architecture_record_substance("bad", authority=AUTH)  # type: ignore[arg-type]
    assert r.state is GateState.MISSING and r.must_id == "PD-CH2-018"
    r = evaluate_pd_ch2_018_architecture_record_substance(
        {
            "components": ["A"],
            "interfaces": [{"sig": "f"}],
            "dependencies": [["A", "B"]],
            "data_flow": [{"source": "A", "destination": "B"}],
            "source_refs": ["REQ-1"],
        },
        authority=AUTH,
    )
    assert r.state is GateState.SATISFIED
    for bad_pair in ([{}], [["A"]], [["", "B"]], [["A", ""]]):
        rb = evaluate_pd_ch2_018_architecture_record_substance(
            {"components": ["A"], "interfaces": ["I1"], "dependency_edges": bad_pair, "data_flows": ["f"], "source_refs": ["r"]},
            authority=AUTH,
        )
        assert rb.state is GateState.MISSING and rb.must_id == "PD-CH2-018"


def test_kill_lifecycle_p3b_p3c_survivors() -> None:
    # P3B
    r = evaluate_pd_ch2_020_decidable_invariants(["bad"], authority=AUTH)  # type: ignore[list-item]
    assert r.state is GateState.MISSING and r.must_id == "PD-CH2-020"
    for bad_inv in (
        {"name": "I", "fragment": "", "supported": True},
        {"name": "I", "fragment": "BOUNDED_ARITHMETIC", "supported": "yes"},
        {"name": "I", "fragment": "BOUNDED_ARITHMETIC", "supported": True, "claimed_pass": "yes"},
    ):
        r = evaluate_pd_ch2_020_decidable_invariants([bad_inv], authority=AUTH)
        assert r.state is GateState.MISSING and r.must_id == "PD-CH2-020" and "must specify exact str fragment" in r.detail
    r = evaluate_pd_ch2_020_decidable_invariants([{"name": "I", "fragment": "HIGHER_ORDER", "supported": False}], authority=AUTH)
    assert r.state is GateState.BLOCKED_ON_HUMAN and r.must_id == "PD-CH2-020" and "routes to human judgment" in r.detail

    r = evaluate_pd_ch2_021_cross_entity_constraints(["bad"], authority=AUTH)  # type: ignore[list-item]
    assert r.state is GateState.MISSING and r.must_id == "PD-CH2-021"
    r = evaluate_pd_ch2_022_change_surface_boundary_closure(["  "], [("A", "B")], authority=AUTH)
    assert r.state is GateState.MISSING and r.must_id == "PD-CH2-022"
    for bad_e in ("AB", ("A",), ("", "B"), ("A", "")):
        r = evaluate_pd_ch2_022_change_surface_boundary_closure(["A"], [bad_e], authority=AUTH)  # type: ignore[list-item]
        assert r.state is GateState.MISSING and r.must_id == "PD-CH2-022"
    r = evaluate_pd_ch2_023_boundary_data_flow_contracts(["bad"], authority=AUTH)  # type: ignore[list-item]
    assert r.state is GateState.MISSING and r.must_id == "PD-CH2-023"
    r = evaluate_pd_ch2_024_interface_signatures_typed_contracts(["bad"], authority=AUTH)  # type: ignore[list-item]
    assert r.state is GateState.MISSING and r.must_id == "PD-CH2-024"

    # P3C / P8 / P9
    r = evaluate_pd_ch2_026_adr_design_digest_binding(["bad"], authority=AUTH)  # type: ignore[list-item]
    assert r.state is GateState.MISSING and r.must_id == "PD-CH2-026"
    r = evaluate_pd_ch2_028_unique_must_ids(["M1", "  "], authority=AUTH)
    assert r.state is GateState.MISSING and r.must_id == "PD-CH2-028" and "MUST ID must be a non-empty string" in r.detail
    r = evaluate_pd_ch2_028_unique_must_ids([123], authority=AUTH)  # type: ignore[list-item]
    assert r.state is GateState.MISSING and r.must_id == "PD-CH2-028"

    r = evaluate_pd_ch2_052_p9_task_aggregation_findings_closure(["T1"], ["T1"], [], unauthorized_waiver="yes", authority=AUTH)  # type: ignore[arg-type]
    assert r.state is GateState.MISSING and r.must_id == "PD-CH2-052"
    r = evaluate_pd_ch2_052_p9_task_aggregation_findings_closure(["T1"], ["T1"], [], unauthorized_waiver=True, authority=AUTH)
    assert r.state is GateState.BLOCKED_ON_HUMAN and r.must_id == "PD-CH2-052"
    r = evaluate_pd_ch2_052_p9_task_aggregation_findings_closure(["T1"], ["T1"], [], unauthorized_waiver=False, authority=AUTH)
    assert r.state is GateState.SATISFIED
    for req, agg, fnd in ((["  "], ["T1"], []), ([1], ["T1"], []), (["T1"], ["  "], []), (["T1"], [1], []), (["T1"], ["T1"], ["  "]), (["T1"], ["T1"], [1])):
        r = evaluate_pd_ch2_052_p9_task_aggregation_findings_closure(req, agg, fnd, authority=AUTH)  # type: ignore[arg-type]
        assert r.state is GateState.MISSING and r.must_id == "PD-CH2-052"


def test_kill_lifecycle_p5_p6_p7_p11_and_ra_survivors() -> None:
    # P5
    for ts, im in ((-1, 2), (1, -1)):
        r = evaluate_pd_ch2_033_delta_sequence(ts, im, authority=AUTH)
        assert r.state is GateState.MISSING and r.must_id == "PD-CH2-033"
    assert evaluate_pd_ch2_033_delta_sequence(0, 1, authority=AUTH).state is GateState.SATISFIED
    assert evaluate_pd_ch2_034_red_run_validity(True, True, "", "A", False, False, False, False, authority=AUTH).must_id == "PD-CH2-034"
    assert evaluate_pd_ch2_034_red_run_validity(True, True, "A", 123, False, False, False, False, authority=AUTH).must_id == "PD-CH2-034"  # type: ignore[arg-type]
    assert evaluate_pd_ch2_046_test_input_set_binding(DIG, {"k": ""}, authority=AUTH).state is GateState.MISSING
    assert evaluate_pd_ch2_046_test_input_set_binding(DIG, {"": DIG}, authority=AUTH).state is GateState.MISSING
    assert evaluate_pd_ch2_047_red_classification_source({"failed_test": "t1", "failure_reason": "E"}, ("", "E"), authority=AUTH).must_id == "PD-CH2-047"
    assert evaluate_pd_ch2_047_red_classification_source({"failed_test": "t1", "failure_reason": "E"}, (1, "E"), authority=AUTH).must_id == "PD-CH2-047"  # type: ignore[arg-type]
    assert evaluate_pd_ch2_047_red_classification_source({"failed_test": "", "failure_reason": "E"}, ("t1", "E"), authority=AUTH).must_id == "PD-CH2-047"
    assert evaluate_pd_ch2_047_red_classification_source({"failed_test": "t1", "failure_reason": 1}, ("t1", "E"), authority=AUTH).must_id == "PD-CH2-047"

    # P6
    assert evaluate_pd_ch2_038_scope_growth_stop(False, ["a.py"], ["  "], authority=AUTH).state is GateState.MISSING
    assert evaluate_pd_ch2_038_scope_growth_stop(False, ["  "], ["a.py"], authority=AUTH).state is GateState.MISSING
    assert evaluate_pd_ch2_039_implementation_claims(["  "], {"a"}, authority=AUTH).must_id == "PD-F7-006"
    assert evaluate_pd_ch2_039_implementation_claims(["a"], {"  "}, authority=AUTH).must_id == "PD-F7-006"
    assert evaluate_pd_ch2_039_implementation_claims(["a"], "not-a-set", authority=AUTH).must_id == "PD-F7-006"  # type: ignore[arg-type]

    # P7
    r45 = evaluate_pd_ch2_045_closure_ownership("CLOSED", False, task_gate_output="bad", aggregation_destinations=("P9", "P10"), authority=AUTH)  # type: ignore[arg-type]
    assert r45.state is GateState.MISSING and r45.must_id == "PD-CH2-045"
    r45b = evaluate_pd_ch2_045_closure_ownership("CLOSED", False, task_gate_output={"state": "BOGUS", "failures": [], "explain": {}}, aggregation_destinations=("P9", "P10"), authority=AUTH)
    assert r45b.state is GateState.MISSING and r45b.must_id == "PD-CH2-045"
    r45c = evaluate_pd_ch2_045_closure_ownership("CLOSED", False, task_gate_output={"state": "BLOCKED_ON_HUMAN", "failures": [], "explain": {}}, aggregation_destinations="P9P10", authority=AUTH)  # type: ignore[arg-type]
    assert r45c.state is GateState.MISSING and r45c.must_id == "PD-CH2-045"

    for bad_cap in (-1, True, "0"):
        r50 = evaluate_pd_ch2_050_deterministic_rerun(["PASS"], rerun_cap=bad_cap, authority=AUTH)  # type: ignore[arg-type]
        assert r50.state is GateState.MISSING and r50.must_id == "PD-CH2-050"
    r50_short = evaluate_pd_ch2_050_deterministic_rerun(["PASS"], rerun_cap=1, authority=AUTH)
    assert r50_short.state is GateState.MISSING and r50_short.must_id == "PD-CH2-050" and r50_short.detail == "At least 2 rerun results required, got 1"
    r50_baditem = evaluate_pd_ch2_050_deterministic_rerun([123, "PASS"], authority=AUTH)  # type: ignore[list-item]
    assert r50_baditem.state is GateState.MISSING and r50_baditem.must_id == "PD-CH2-050"
    assert evaluate_pd_ch2_050_deterministic_rerun(["PASS"], rerun_cap=0, authority=AUTH).state is GateState.SATISFIED

    # P11
    r54 = evaluate_pd_ch2_054_signal({"source_event_ref": "ev-1", "digest_binding": 123, "proposed_action": "propose_p0_reentry"}, caller_authority=AUTH)
    assert r54.state is GateState.MISSING and r54.must_id == "PD-CH2-054" and r54.failures == ["MISSING[PD-CH2-054]"]
    assert evaluate_pd_ch2_054_signal({"source_event_ref": "ev-1", "digest_binding": DIG, "proposed_action": "p0_reentry"}, caller_authority=AUTH).state is GateState.SATISFIED

    # registry_adapters PD-F7-006 & PD-CH2-053 via registry.evaluate
    auth = test_only_registry_authority()
    with use_test_only_qualified_registry():
        out_f76 = evaluate(
            "PD-F7-006",
            {
                "post_delta_claim_checked": True,
                "created_by_delta": False,
                "claimed_symbols": ["a"],
                "post_delta_symbols": ["a"],
                "adapter_ref": _adapter_ref("PD-F7-006"),
            },
            authority=auth,
        )
        assert out_f76.state is GateState.MISSING
        assert out_f76.detail == "PD-F7-006 requires created_by_delta=True (exact bool)"

        # PD-CH2-053: missing pair half, blank, non-str, mismatch
        for extra in (
            {"expected_policy_version": "1"},
            {"expected_policy_version": "  ", "release_policy_version": "1"},
            {"expected_policy_version": "1", "release_policy_version": "  "},
            {"expected_policy_version": 1, "release_policy_version": "1"},
            {"expected_policy_version": "1", "release_policy_version": "2"},
            {"expected_target_snapshot": "s1", "release_target_snapshot": "s2"},
            {"expected_target_snapshot": "s1", "release_target_snapshot": 123},
        ):
            out53 = evaluate(
                "PD-CH2-053",
                {"kernel_release_evaluation": "ALLOW", "product_checks_pass": True, **extra},
                authority=auth,
            )
            assert out53.state is GateState.MISSING
            assert out53.failures == ["MISSING[PD-CH2-053]"]
            assert out53.explain == {"combined": "DENIED", "action_result": "BLOCKED"}
            assert "Release binding mismatch:" in out53.detail
        out53_ok = evaluate(
            "PD-CH2-053",
            {
                "kernel_release_evaluation": "ALLOW",
                "product_checks_pass": True,
                "expected_policy_version": "1",
                "release_policy_version": "1",
                "expected_target_snapshot": "s1",
                "release_target_snapshot": "s1",
            },
            authority=auth,
        )
        assert out53_ok.state is GateState.SATISFIED


def test_kill_remaining_wave2_survivors() -> None:
    """Second wave: exact detail assertions & boundary cases killing remaining non-equivalent survivors."""
    # lifecycle_p1_p4: M0155 (total_units=1 passes), M0239 (exact detail), M0314 (exact detail)
    assert evaluate_pd_ch2_029_task_caps("MICRO", 1, 1, total_units=1, authority=AUTH).state is GateState.SATISFIED
    rg2 = evaluate_pd_ch2_031_work_graph_acyclic({"A": 123}, authority=AUTH)  # type: ignore[dict-item]
    assert rg2.detail == "Neighbors for A must be a sequence/set, not int"
    rt2 = evaluate_pd_ch2_032_write_set_overlap([{"task_id": "T1", "declared_write_set": [123]}], authority=AUTH)
    assert rt2.detail == "Task T1 declared_write_set must be a collection of non-empty strings"

    # lifecycle_p3a: M0116 (non-mapping prov), M0158 (edge[0] empty with edge[1] non-empty)
    r15 = evaluate_pd_ch2_015_architecture_provenance([{"name": "A", "provenance": "not-a-map"}], authority=AUTH)
    assert r15.state is GateState.MISSING and r15.must_id == "PD-CH2-015"
    r16 = evaluate_pd_ch2_016_dependency_relationships([{"source": "A", "destination": "B"}], [("", "B")], authority=AUTH)
    assert r16.state is GateState.MISSING and r16.must_id == "PD-CH2-016"

    # lifecycle_p3b: exact details for M0041/M0056, edge[0] empty M0111, boundary empty M0119/M0121
    r20 = evaluate_pd_ch2_020_decidable_invariants([{"name": "I", "fragment": "", "supported": True}], authority=AUTH)
    assert r20.detail == "Invariant I must specify exact str fragment and exact bool supported/claimed_pass"
    r20b = evaluate_pd_ch2_020_decidable_invariants([{"name": "I", "fragment": "HIGHER_ORDER", "supported": False}], authority=AUTH)
    assert r20b.detail == "Unsupported/undecidable invariant I routes to human judgment (J) and cannot PASS"
    r22 = evaluate_pd_ch2_022_change_surface_boundary_closure(["A"], [("", "B")], authority=AUTH)
    assert r22.state is GateState.MISSING and r22.must_id == "PD-CH2-022"
    r22b = evaluate_pd_ch2_022_change_surface_boundary_closure([""], [("A", "B")], authority=AUTH)
    assert r22b.state is GateState.MISSING and r22b.must_id == "PD-CH2-022"

    # lifecycle_p3c_p8_p10: exact detail assertions for M0133..M0151
    assert evaluate_pd_ch2_052_p9_task_aggregation_findings_closure(["  "], ["  "], [], authority=AUTH).detail == "required_p7_tasks items must be non-empty strings"
    assert evaluate_pd_ch2_052_p9_task_aggregation_findings_closure(["T1"], ["  "], [], authority=AUTH).detail == "aggregated_p7_tasks items must be non-empty strings"
    assert evaluate_pd_ch2_052_p9_task_aggregation_findings_closure(["T1"], ["T1"], ["  "], authority=AUTH).detail == "open_mandatory_findings items must be non-empty strings"

    # lifecycle_p5: exact detail assertions for M0208..M0235 & M0019 (impl_delta_seq=-1 with test_delta_seq=0)
    r33 = evaluate_pd_ch2_033_delta_sequence(0, -1, authority=AUTH)
    assert r33.state is GateState.MISSING and r33.must_id == "PD-CH2-033"
    assert evaluate_pd_ch2_033_delta_sequence(0, 0, authority=AUTH).state is GateState.MISSING
    assert evaluate_pd_ch2_033_delta_sequence(1, 2, authority=AUTH).state is GateState.SATISFIED
    r47a = evaluate_pd_ch2_047_red_classification_source({"failed_test": "t1", "failure_reason": "E"}, (123, "E"), agent_assertion_used=False, authority=AUTH)
    assert r47a.detail == "designed_test_tuple must be a 2-element (test_id, failure_reason) sequence of non-empty strings"
    r47b = evaluate_pd_ch2_047_red_classification_source({"failed_test": "t1", "failure_reason": "E"}, ("  ", "E"), agent_assertion_used=False, authority=AUTH)
    assert r47b.detail == "designed_test_tuple must be a 2-element (test_id, failure_reason) sequence of non-empty strings"
    r47c = evaluate_pd_ch2_047_red_classification_source({"failed_test": "", "failure_reason": "E"}, ("t1", "E"), agent_assertion_used=False, authority=AUTH)
    assert r47c.detail == "adapter_structured_result must provide non-empty str failed_test and failure_reason"
    r47d = evaluate_pd_ch2_047_red_classification_source({"failed_test": 123, "failure_reason": "E"}, ("t1", "E"), agent_assertion_used=False, authority=AUTH)
    assert r47d.detail == "adapter_structured_result must provide non-empty str failed_test and failure_reason"

    # lifecycle_p6: non-str items vs blank items for M0052/M0055/M0086/M0089
    assert evaluate_pd_ch2_038_scope_growth_stop(False, [123], ["a.py"], authority=AUTH).state is GateState.MISSING  # type: ignore[list-item]
    assert evaluate_pd_ch2_038_scope_growth_stop(False, ["a.py"], [123], authority=AUTH).state is GateState.MISSING  # type: ignore[list-item]
    assert evaluate_pd_ch2_039_implementation_claims([123], {"a"}, authority=AUTH).state is GateState.MISSING  # type: ignore[list-item]
    assert evaluate_pd_ch2_039_implementation_claims(["a"], {123}, authority=AUTH).state is GateState.MISSING  # type: ignore[arg-type]

    # lifecycle_p7: M0131/M0132 (MISSING & BLOCKED_ON_HUMAN valid f5 states), M0170/M0177 (exact rerun_cap detail)
    assert evaluate_pd_ch2_045_closure_ownership(
        "CLOSED", False, task_gate_output={"state": "MISSING", "failures": [], "explain": {}}, aggregation_destinations=("P9", "P10"), authority=AUTH
    ).state is GateState.SATISFIED
    assert evaluate_pd_ch2_045_closure_ownership(
        "CLOSED", False, task_gate_output={"state": "SATISFIED", "failures": [], "explain": {}}, aggregation_destinations=("P9", "P10"), authority=AUTH
    ).state is GateState.SATISFIED
    assert evaluate_pd_ch2_050_deterministic_rerun(["PASS"], rerun_cap=-1, authority=AUTH).detail == "rerun_cap must be a non-negative exact int when provided"
    assert evaluate_pd_ch2_050_deterministic_rerun(["PASS"], rerun_cap=True, authority=AUTH).detail == "rerun_cap must be a non-negative exact int when provided"  # type: ignore[arg-type]

    # phases/p7: without PD-CH2-045 in refs (M0129/M0131/M0132) + is_stale=True
    auth = test_only_registry_authority()
    with use_test_only_qualified_registry():
        ev_state, ev_events = _ev_state_and_events()
        r7_stale = run_p7(
            evidence_identity_bound=True,
            current_target_bound=True,
            current_step_bound=True,
            adapter_name=_adapter_ref("PD-CH2-042")["adapter_id"],
            adapter_digest=_adapter_ref("PD-CH2-042")["adapter_digest"],
            category=_adapter_ref("PD-CH2-042")["category"],
            independence_level=2,
            required_floor=2,
            evidence_digest=DIG,
            current_code_digest=DIG,
            recorded_evaluation_instant=1_000,
            evidence_recorded_at=2_000,
            state=ev_state,
            events=ev_events,
            evidence_id="ev-1",
            obligation_id="ob-1",
            rerun_results=["PASS", "PASS"],
            has_execution_claim=True,
            has_structured_results=True,
            raw_result_digest=DIG,
            adapter_refs={"PD-CH2-042": _adapter_ref("PD-CH2-042"), "PD-CH4-002": _adapter_ref("PD-CH4-002")},
            authority=auth,
        )
        assert r7_stale.by_must()["PD-CH2-044"].state is GateState.MISSING
        assert r7_stale.by_must()["PD-CH2-045"].state is GateState.SATISFIED

    # phases/p10: non-str / blank release_id & empty EngineeringState
    with use_test_only_qualified_registry():
        r10_none = run_p10(state=None, release_id="r1", product_checks_pass=True, authority=auth)
        assert r10_none.state is GateState.MISSING and r10_none.artifacts["bindings"] == {}
        r10_miss = run_p10(state=S.genesis_engineering_state("ws-6h"), release_id="r1", product_checks_pass=True, authority=auth)
        assert r10_miss.state is GateState.MISSING and r10_miss.artifacts["bindings"] == {}


def test_kill_wave3_final_survivors() -> None:
    """Wave 3: kill remaining killable survivors in p1_p4, p3a, p3b, p5, p7, registry_adapters."""
    # p1_p4 M0314 (exact default 'unknown' task_id in detail)
    rt_unk = evaluate_pd_ch2_032_write_set_overlap([{"declared_write_set": [123]}], authority=AUTH)
    assert rt_unk.detail == "Task unknown declared_write_set must be a collection of non-empty strings"

    # p3a M0158 (represented_edge with non-empty first element and empty second element)
    r16 = evaluate_pd_ch2_016_dependency_relationships([{"source": "A", "destination": "B"}], [("A", "")], authority=AUTH)
    assert r16.state is GateState.MISSING and r16.must_id == "PD-CH2-016"

    # p3b M0111 (edge[1] empty), M0119/M0121 (boundary blank str)
    r22a = evaluate_pd_ch2_022_change_surface_boundary_closure(["A"], [("A", "")], authority=AUTH)
    assert r22a.state is GateState.MISSING and r22a.must_id == "PD-CH2-022"
    r22b = evaluate_pd_ch2_022_change_surface_boundary_closure(["  "], [("A", "B")], authority=AUTH)
    assert r22b.state is GateState.MISSING and r22b.must_id == "PD-CH2-022"

    # p7 M0132 (BLOCKED_ON_HUMAN state accepted in F5 schema)
    assert evaluate_pd_ch2_045_closure_ownership(
        "CLOSED", False, task_gate_output={"state": "BLOCKED_ON_HUMAN", "failures": [], "explain": {}}, aggregation_destinations=("P9", "P10"), authority=AUTH
    ).state is GateState.SATISFIED

    # p5 M0007/M0008/M0011/M0012/M0019/M0057/M0058/M0063/M0176/M0194/M0196/M0197/M0215/M0226
    r33_b = evaluate_pd_ch2_033_delta_sequence(True, 2, authority=AUTH)  # type: ignore[arg-type]
    assert r33_b.state is GateState.MISSING and r33_b.must_id == "PD-CH2-033"
    r33_b2 = evaluate_pd_ch2_033_delta_sequence(1, False, authority=AUTH)  # type: ignore[arg-type]
    assert r33_b2.state is GateState.MISSING and r33_b2.must_id == "PD-CH2-033"
    r34_e = evaluate_pd_ch2_034_red_run_validity(True, True, "", "A", False, False, False, False, authority=AUTH)
    assert r34_e.state is GateState.MISSING and r34_e.must_id == "PD-CH2-034"
    r46_e = evaluate_pd_ch2_046_test_input_set_binding(DIG, {"k": ""}, authority=AUTH)
    assert r46_e.state is GateState.MISSING and r46_e.must_id == "PD-CH2-046"
    r47_s = evaluate_pd_ch2_047_red_classification_source("not-a-map", ("t1", "E"), agent_assertion_used=False, authority=AUTH)  # type: ignore[arg-type]
    assert r47_s.state is GateState.MISSING and r47_s.must_id == "PD-CH2-047"
    r47_t = evaluate_pd_ch2_047_red_classification_source({"failed_test": "t1", "failure_reason": "E"}, ("t1",), agent_assertion_used=False, authority=AUTH)  # type: ignore[arg-type]
    assert r47_t.state is GateState.MISSING and r47_t.must_id == "PD-CH2-047"
    r47_f = evaluate_pd_ch2_047_red_classification_source({"failed_test": "", "failure_reason": "E"}, ("t1", "E"), agent_assertion_used=False, authority=AUTH)
    assert r47_f.state is GateState.MISSING and r47_f.must_id == "PD-CH2-047"

    # registry_adapters M1669/M1672/M1673/M1685/M1686/M1687 (exact detail + neither key present -> SATISFIED)
    auth = test_only_registry_authority()
    with use_test_only_qualified_registry():
        out53_plain = evaluate("PD-CH2-053", {"kernel_release_evaluation": "ALLOW", "product_checks_pass": True}, authority=auth)
        assert out53_plain.state is GateState.SATISFIED
        out53_m = evaluate(
            "PD-CH2-053",
            {"kernel_release_evaluation": "ALLOW", "product_checks_pass": True, "expected_policy_version": "1", "release_policy_version": "2"},
            authority=auth,
        )
        assert out53_m.detail == "Release binding mismatch: expected_policy_version='1' vs release_policy_version='2'"


def test_kill_wave4_last_10() -> None:
    """Wave 4: kill the final 10 killable changed-line survivors."""
    # lifecycle_p11 M0032 (invalid str digest fails is_nonzero_canonical_digest)
    r54 = evaluate_pd_ch2_054_signal(
        {"source_event_ref": "ev-1", "digest_binding": "sha256:bad", "proposed_action": "propose_p0_reentry"},
        caller_authority=AUTH,
    )
    assert r54.state is GateState.MISSING and r54.must_id == "PD-CH2-054"

    # lifecycle_p3a M0158 (edge[0] empty with valid edge[1] alongside matching edge)
    r16 = evaluate_pd_ch2_016_dependency_relationships(
        [{"source": "A", "destination": "B"}],
        [("A", "B"), ("", "B")],
        authority=AUTH,
    )
    assert r16.state is GateState.MISSING and r16.must_id == "PD-CH2-016"

    # lifecycle_p3b M0111, M0119, M0121
    r22a = evaluate_pd_ch2_022_change_surface_boundary_closure(["A"], [("A", "B"), ("", "B")], authority=AUTH)
    assert r22a.state is GateState.MISSING and r22a.must_id == "PD-CH2-022"
    r22b = evaluate_pd_ch2_022_change_surface_boundary_closure(["  "], [("A", "B")], authority=AUTH)
    assert r22b.state is GateState.MISSING and r22b.detail == "Each change_surface_boundaries item must be a non-empty string"

    # lifecycle_p5 M0019 (impl_delta_seq=0 distinct error message vs negative) & M0057/58/63 (equal blank classes!)
    r33 = evaluate_pd_ch2_033_delta_sequence(1, 0, authority=AUTH)
    assert r33.state is GateState.MISSING and "ordered before or at" in r33.detail
    r34 = evaluate_pd_ch2_034_red_run_validity(True, True, "  ", "  ", False, False, False, False, authority=AUTH)
    assert r34.state is GateState.MISSING and r34.detail == "failure_class and designed_class must be non-empty strings"

    # registry_adapters M1312 (exact must_id on PD-F7-006 missing created_by_delta)
    auth = test_only_registry_authority()
    with use_test_only_qualified_registry():
        out_f76 = evaluate(
            "PD-F7-006",
            {
                "post_delta_claim_checked": True,
                "created_by_delta": False,
                "claimed_symbols": ["a"],
                "post_delta_symbols": ["a"],
                "adapter_ref": _adapter_ref("PD-F7-006"),
            },
            authority=auth,
        )
        assert out_f76.state is GateState.MISSING and out_f76.must_id == "PD-F7-006"
        assert out_f76.failures == ["MISSING[PD-F7-006]"]
