"""PR 6c tests: (a) happy, (b) gaming/token, (c) omitted, (d) type-confusion/zero-digest, (e) replay
for all 23 WI-200 + WI-210 MUSTs, plus rehearsal-grant vs no-grant for the 4 engine-bound MUSTs.
"""
from __future__ import annotations

import copy
import pytest

from sclass.lifecycle.phases.base import aggregate_phase_state, evaluate_must, evaluate_phase_gate
from sclass.lifecycle.phases.p1 import run_p1
from sclass.lifecycle.phases.p2 import run_p2
from sclass.lifecycle.phases.p3 import run_p3
from sclass.lifecycle.phases.p4 import run_p4
from sclass.product.gate import GateOutput, GateState
from sclass.product.claim_ledger import (
    InMemoryCanonicalDependencyResolver,
    InMemoryKernelEvidenceResolver,
    InMemoryObligationClosureResolver,
    InMemoryRepositoryIntelligenceIndex,
)
from tests.helpers.qualification_helpers import (
    test_adapter_ref_for as _adapter_ref,
    test_only_qualified_registry,
    test_only_registry_authority,
)

DIG = "sha256:" + "a" * 64
DIG2 = "sha256:" + "b" * 64
ZERO_DIG = "sha256:" + "0" * 64


def _f7_base(ref: dict) -> dict:
    return {
        "claim": {
            "claim_id": "CL-F7-6C",
            "type": "behavioral",
            "subject": "fn_x",
            "evidence_refs": ["EV-REF-1"],
            "created_by_delta": False,
        },
        "evidence_resolver": InMemoryKernelEvidenceResolver(["EV-REF-1"]),
        "repo_index": InMemoryRepositoryIntelligenceIndex(pre_delta_symbols=["fn_x"], post_delta_overlay=["fn_x"]),
        "dependency_resolver": InMemoryCanonicalDependencyResolver({"pkg_a": DIG}),
        "obligation_resolver": InMemoryObligationClosureResolver(["OBL-1"]),
        "adapter_ref": ref,
    }


def _happy_23() -> dict[str, dict]:
    ref_f1 = _adapter_ref("PD-F1-004")
    ref_73 = _adapter_ref("PD-F7-003")
    ref_74 = _adapter_ref("PD-F7-004")
    ref_76 = _adapter_ref("PD-F7-006")
    return {
        # WI-200 (6)
        "PD-CH2-056": {"target_snapshot_resolved": True, "index_coverage_ratio": 1.0, "high_impact_unknowns_resolved": True, "min_index_coverage": 1.0, "target_snapshot_digest": DIG, "policy_digest": DIG2, "evaluator_record_ref": "rec-6c"},
        "PD-CH2-057": {"skills_resolved": True, "pinned_skill_digests": [DIG], "policy_floor_respected": True, "profile_digest": DIG, "policy_floor_digest": DIG2},
        "PD-F1-004": {
            "artifact": {
                "artifact_class": "data",
                "contract": {"schema": "v1"},
                "positive": {"input": 1},
                "negative": {"input": -1, "observed": "rejected"},
            },
            "independent_verifier_result": "PASS",
            "adapter_adequacy_verified": True,
            "adapter_ref": ref_f1,
        },
        "PD-F7-003": {**_f7_base(ref_73), "dependency_resolution_checked": True},
        "PD-F7-004": {**_f7_base(ref_74), "pre_delta_symbol_checked": True},
        "PD-F7-006": {"claimed_symbols": ["sym_a"], "created_by_delta": True, "post_delta_symbols": ["sym_a", "sym_b"], "post_delta_claim_checked": True, "adapter_ref": ref_76},
        # WI-210 (17)
        "PD-CH2-013": {"requirements": [{"id": "REQ-1", "semantic_coverage": True}]},
        "PD-CH2-014": {"domain_entities": [{"name": "Order", "invariants": ["amount >= 0"]}]},
        "PD-CH2-015": {"architecture_elements": [{"name": "Gateway", "provenance": {"source_digest": DIG}}]},
        "PD-CH2-016": {"material_dependencies": [{"source": "A", "destination": "B"}], "represented_edges": [("A", "B")]},
        "PD-CH2-017": {"domain_model": {"entities": [{"name": "Order", "attributes": ["id:str"], "invariants": ["id != ''"], "contracts": ["c1"]}]}},
        "PD-CH2-018": {"architecture_record": {"components": ["A", "B"], "interfaces": ["I1"], "dependency_edges": [["A", "B"]], "data_flows": [{"source": "A", "destination": "B"}], "source_refs": ["REQ-1"]}},
        "PD-CH2-020": {"invariants": [{"name": "inv1", "fragment": "BOUNDED_ARITHMETIC", "supported": True}]},
        "PD-CH2-021": {"constraints": [{"id": "c1", "relationship": "owns", "cardinality": "1:N"}]},
        "PD-CH2-022": {"change_surface_boundaries": ["A"], "dependency_edges": [("A", "B")]},
        "PD-CH2-023": {"data_flows": [{"id": "f1", "source": "A", "destination": "B", "contract": "C", "transformation": "T"}]},
        "PD-CH2-024": {"interfaces": [{"name": "I1", "signature_type": "int", "domain_contract_type": "int", "requirement_predicate_type": "int"}]},
        "PD-CH2-025": {"has_unknown_contradiction": False, "human_waiver_attempted": False},
        "PD-CH2-026": {"adr_sources": [{"id": "ADR-1", "digest": DIG, "lint_passed": True, "is_stale": False}]},
        "PD-CH2-028": {"must_ids": ["PD-CH2-013", "PD-CH2-014"]},
        "PD-CH2-029": {"lane_type": "STANDARD", "task_units": 4, "task_count": 2},
        "PD-CH2-031": {"graph_edges": {"A": ["B"], "B": []}},
        "PD-CH2-032": {"tasks": [{"task_id": "t1", "declared_write_set": ["a.py"]}, {"task_id": "t2", "declared_write_set": ["b.py"]}]},
    }


def _gaming_23() -> dict[str, tuple[dict, GateState]]:
    ref_73 = _adapter_ref("PD-F7-003")
    ref_74 = _adapter_ref("PD-F7-004")
    ref_76 = _adapter_ref("PD-F7-006")
    return {
        "PD-CH2-056": ({"target_snapshot_resolved": False, "index_coverage_ratio": 1.0, "high_impact_unknowns_resolved": True, "min_index_coverage": 1.0}, GateState.MISSING),
        "PD-CH2-057": ({"skills_resolved": True, "pinned_skill_digests": [], "policy_floor_respected": True}, GateState.MISSING),
        "PD-F1-004": ({"artifact": {"artifact_class": "data", "positive": {"input": 1}}, "adapter_adequacy_verified": True, "adapter_ref": _adapter_ref("PD-F1-004")}, GateState.MISSING),
        "PD-F7-003": ({**_f7_base(ref_73), "dependency_resolution_checked": False}, GateState.MISSING),
        "PD-F7-004": ({**_f7_base(ref_74), "claim": {"claim_id": "CL-F7-G", "type": 'api', "subject": "fn_x", "evidence_refs": ["EV-REF-1"], "created_by_delta": False}, "repo_index": InMemoryRepositoryIntelligenceIndex(pre_delta_symbols=[], post_delta_overlay=["fn_x"]), "pre_delta_symbol_checked": True}, GateState.MISSING),
        "PD-F7-006": ({"claimed_symbols": ["ghost"], "post_delta_symbols": ["sym_a"], "post_delta_claim_checked": True, "adapter_ref": ref_76}, GateState.MISSING),
        "PD-CH2-013": ({"requirements": [{"id": "REQ-1"}]}, GateState.MISSING),
        "PD-CH2-014": ({"domain_entities": [{"name": "Order", "invariants": []}]}, GateState.MISSING),
        "PD-CH2-015": ({"architecture_elements": [{"name": "Gateway"}]}, GateState.MISSING),
        "PD-CH2-016": ({"material_dependencies": [{"source": "A", "destination": "B"}], "represented_edges": []}, GateState.MISSING),
        "PD-CH2-017": ({"domain_model": {"entities": [{"name": "Order"}]}}, GateState.MISSING),
        "PD-CH2-018": ({"architecture_record": {"components": ["A"]}}, GateState.MISSING),
        "PD-CH2-020": ({"invariants": [{"name": "inv1", "fragment": "UNDECIDABLE", "supported": False, "claimed_pass": True}]}, GateState.MISSING),
        "PD-CH2-021": ({"constraints": [{"id": "c1", "relationship": "owns"}]}, GateState.MISSING),
        "PD-CH2-022": ({"change_surface_boundaries": ["Z"], "dependency_edges": [("A", "B")]}, GateState.MISSING),
        "PD-CH2-023": ({"data_flows": [{"id": "f1", "source": "A", "destination": "B"}]}, GateState.MISSING),
        "PD-CH2-024": ({"interfaces": [{"name": "I1", "signature_type": "int", "domain_contract_type": "str"}]}, GateState.MISSING),
        "PD-CH2-025": ({"has_unknown_contradiction": True, "human_waiver_attempted": True}, GateState.MISSING),
        "PD-CH2-026": ({"adr_sources": [{"id": "ADR-1", "digest": DIG, "lint_passed": True, "is_stale": True}]}, GateState.MISSING),
        "PD-CH2-028": ({"must_ids": ["PD-CH2-013", "PD-CH2-013"]}, GateState.MISSING),
        "PD-CH2-029": ({"lane_type": "MICRO", "task_units": 99, "task_count": 2}, GateState.MISSING),
        "PD-CH2-031": ({"graph_edges": {"A": ["B"], "B": ["A"]}}, GateState.MISSING),
        "PD-CH2-032": ({"tasks": [{"task_id": "t1", "declared_write_set": None}]}, GateState.BLOCKED_ON_HUMAN),
    }


ALL_23 = list(_happy_23().keys())


@pytest.mark.parametrize("must_id", ALL_23)
def test_6c_must_a_to_e(must_id: str) -> None:
    auth = test_only_registry_authority()
    happy = _happy_23()[must_id]
    gaming, expected_gaming_state = _gaming_23()[must_id]
    with test_only_qualified_registry():
        # (a) Happy path
        r1 = evaluate_must(must_id, happy, authority=auth)
        assert r1.state is GateState.SATISFIED, f"{must_id}: {r1}"
        # (e) Replay determinism
        r2 = evaluate_must(must_id, happy, authority=auth)
        assert r2 == r1
        # (b) Gaming rejected with exact state
        rg = evaluate_must(must_id, gaming, authority=auth)
        assert rg.state is expected_gaming_state, f"{must_id}: got {rg}"
        # (c) Omitted evidence / empty mapping -> MISSING (or BLOCKED_ON_HUMAN for 032)
        ro = evaluate_must(must_id, {}, authority=auth)
        assert ro.state in (GateState.MISSING, GateState.BLOCKED_ON_HUMAN)
        # (d) Type confusion & zero digest rejected
        rt = evaluate_must(must_id, "not-a-mapping", authority=auth)  # type: ignore[arg-type]
        assert rt.state is GateState.MISSING
        rz_ev = dict(happy)
        rz_ev[next(iter(rz_ev.keys()))] = ZERO_DIG
        rz = evaluate_must(must_id, rz_ev, authority=auth)
        assert rz.state is GateState.MISSING


@pytest.mark.parametrize("must_id", ["PD-F1-004", "PD-F7-003", "PD-F7-004", "PD-F7-006"])
def test_6c_engine_bound_no_grant_fails_closed(must_id: str) -> None:
    auth = test_only_registry_authority()
    happy = _happy_23()[must_id]
    # Tracked qualified_adapters.json is {} -> MUST return MISSING ENGINE_NOT_QUALIFIED
    res = evaluate_must(must_id, happy, authority=auth)
    assert res.state is GateState.MISSING
    assert "ENGINE_NOT_QUALIFIED" in res.detail


def test_6c_phase_wrappers_p1_p2_p3_p4_and_aggregate() -> None:
    auth = test_only_registry_authority()
    h = _happy_23()
    with test_only_qualified_registry():
        r_p1 = run_p1(
            discovery={
                "target_snapshot_digest": DIG,
                "index_coverage_ratio": 1.0,
                "high_impact_unknowns_resolved": True,
                "policy_floor_respected": True,
            },
            target_snapshot_resolved=True,
            skills_resolved=True,
            pinned_skill_digests=[DIG],
            target_snapshot_digest=DIG,
            policy_digest=DIG2,
            evaluator_record_ref="rec-6c",
            profile_digest=DIG,
            policy_floor_digest=DIG2,
            f7_003_evidence=h["PD-F7-003"],
            f7_004_evidence=h["PD-F7-004"],
            f7_006_evidence=h["PD-F7-006"],
            authority=auth,
        )
        assert r_p1.all_satisfied() is True
        assert set(r_p1.by_must().keys()) == {"PD-CH2-056", "PD-CH2-057", "PD-F7-003", "PD-F7-004", "PD-F7-006"}

        # Without F7 args -> SD-15/16 no silent skip: all 5 MUSTs emitted, F7 -> MISSING
        r_p1_min = run_p1(
            discovery={
                "target_snapshot_digest": DIG,
                "index_coverage_ratio": 1.0,
                "high_impact_unknowns_resolved": True,
                "policy_floor_respected": True,
            },
            target_snapshot_resolved=True,
            skills_resolved=True,
            pinned_skill_digests=[DIG],
            target_snapshot_digest=DIG,
            policy_digest=DIG2,
            evaluator_record_ref="rec-6c",
            profile_digest=DIG,
            policy_floor_digest=DIG2,
            authority=auth,
        )
        assert r_p1_min.all_satisfied() is False and len(r_p1_min.gate_outputs) == 5
        for _fm in ("PD-F7-003", "PD-F7-004", "PD-F7-006"):
            assert r_p1_min.by_must()[_fm].state is GateState.MISSING

        # P2 happy, blocked-on-human, budget overflow, invalid inputs
        r_p2 = run_p2(requirements=[{"id": "R1"}], f1_004_evidence=h["PD-F1-004"], question_budget_remaining=3, open_high_impact_questions=0, authority=auth)
        assert r_p2.all_satisfied() is True
        assert r_p2.artifacts["question_budget_remaining"] == 3
        r_p2_b = run_p2(requirements=[{"id": "R1"}], f1_004_evidence=h["PD-F1-004"], question_budget_remaining=2, open_high_impact_questions=1, authority=auth)
        assert r_p2_b.state is GateState.BLOCKED_ON_HUMAN
        r_p2_m = run_p2(requirements=[{"id": "R1"}], f1_004_evidence=h["PD-F1-004"], question_budget_remaining=1, open_high_impact_questions=2, authority=auth)
        assert r_p2_m.state is GateState.MISSING
        with pytest.raises(ValueError, match="question_budget_remaining"):
            run_p2(requirements=[], f1_004_evidence=h["PD-F1-004"], question_budget_remaining=-1, authority=auth)
        with pytest.raises(ValueError, match="open_high_impact_questions"):
            run_p2(requirements=[], f1_004_evidence=h["PD-F1-004"], open_high_impact_questions=-1, authority=auth)

        # P3 happy (all 14 MUSTs)
        r_p3 = run_p3(
            requirements=h["PD-CH2-013"]["requirements"],
            domain_entities=h["PD-CH2-014"]["domain_entities"],
            architecture_elements=h["PD-CH2-015"]["architecture_elements"],
            material_dependencies=h["PD-CH2-016"]["material_dependencies"],
            represented_edges=h["PD-CH2-016"]["represented_edges"],
            domain_model=h["PD-CH2-017"]["domain_model"],
            architecture_record=h["PD-CH2-018"]["architecture_record"],
            invariants=h["PD-CH2-020"]["invariants"],
            constraints=h["PD-CH2-021"]["constraints"],
            change_surface_boundaries=h["PD-CH2-022"]["change_surface_boundaries"],
            dependency_edges=h["PD-CH2-022"]["dependency_edges"],
            data_flows=h["PD-CH2-023"]["data_flows"],
            interfaces=h["PD-CH2-024"]["interfaces"],
            has_unknown_contradiction=False,
            adr_sources=h["PD-CH2-026"]["adr_sources"],
            must_ids=h["PD-CH2-028"]["must_ids"],
            authority=auth,
        )
        assert r_p3.all_satisfied() is True and r_p3.artifacts["must_count"] == 14

        # P4 happy (all 3 MUSTs)
        r_p4 = run_p4(
            lane_type="STANDARD",
            task_units=4,
            task_count=2,
            graph_edges={"A": ["B"], "B": []},
            tasks=h["PD-CH2-032"]["tasks"],
            authority=auth,
        )
        assert r_p4.all_satisfied() is True and r_p4.artifacts["lane_type"] == "STANDARD"

    # aggregate_phase_state & evaluate_phase_gate direct behavior
    assert aggregate_phase_state([]) is GateState.MISSING
    assert aggregate_phase_state([("A", GateOutput(state=GateState.SATISFIED, detail="ok")), ("B", GateOutput(state=GateState.BLOCKED_ON_HUMAN, detail="h"))]) is GateState.BLOCKED_ON_HUMAN
    assert aggregate_phase_state([("A", GateOutput(state=GateState.SATISFIED, detail="ok")), ("B", GateOutput(state=GateState.MISSING, detail="m"))]) is GateState.MISSING
    pg = evaluate_phase_gate("UNKNOWN_PHASE", {}, authority=auth)
    assert pg.state is GateState.MISSING
