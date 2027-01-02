"""Block 6 PR 6h behavioural survivor-kill tests for changed lines (fast, pure, zero bwrap)."""
from __future__ import annotations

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


def test_kill_p7_boundary_order_and_rerun_cap() -> None:
    auth = test_only_registry_authority()
    with use_test_only_qualified_registry():
        import dataclasses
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
        ev_events = (_e1, _e2)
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

    # phases/p10: non-str / blank release_id & None rel
    with use_test_only_qualified_registry():
        r10_none = run_p10(state=None, release_id="r1", product_checks_pass=True, authority=auth)
        assert r10_none.state is GateState.MISSING and r10_none.artifacts["bindings"] == {}
        r10_miss = run_p10(state=SimpleNamespace(releases={}, release_evaluations={}), release_id="r1", product_checks_pass=True, authority=auth)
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
