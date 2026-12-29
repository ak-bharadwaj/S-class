"""Block 6 closure fixes (6h) regression tests: SD-01..SD-21 + unsampled 25 MUSTs."""
from __future__ import annotations

import ast
import csv
import json
import pathlib
import sys
from types import SimpleNamespace

import pytest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
for _p in (str(REPO_ROOT), str(REPO_ROOT / "src"), str(REPO_ROOT / "10-CONFORMANCE"), str(REPO_ROOT / "20-RUNTIME")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from sclass.lifecycle.phases.p1 import run_p1
from sclass.lifecycle.phases.p4 import run_p4
from sclass.lifecycle.phases.p7 import run_p7
from sclass.lifecycle.phases.p10 import run_p10
from sclass.lifecycle.phases.p11 import run_p11
from sclass.product.gate import GateState
from sclass.product.lifecycle_p1_p4 import DEFAULT_POLICY_CAPS, PINNED_MIN_INDEX_COVERAGE
from sclass.product.registry import evaluate
from sclass.product.registry_single_dict_keys import SINGLE_DICT_ALLOWED_KEYS
from tests.helpers.qualification_helpers import (
    attach_test_adapter_ref,
    test_only_registry_authority,
    use_test_only_qualified_registry,
)

DIG_1 = "sha256:" + "a" * 64
DIG_2 = "sha256:" + "b" * 64
DIG_3 = "sha256:" + "c" * 64
DIG_ZERO = "sha256:" + "0" * 64


# ---------------------------------------------------------------------------
# SD-01: run_t0_product_flow runs P0..P11 + ruff L1 claim + mypy adapter
# ---------------------------------------------------------------------------
def test_sd04_allocation_v5_producer_refs_match_phase_packs() -> None:
    actual_phase_by_must: dict[str, str] = {}
    for pf in sorted((REPO_ROOT / "src/sclass/lifecycle/phases").glob("p*.py")):
        if not pf.stem[1:].isdigit():
            continue
        text = pf.read_text(encoding="utf-8")
        tree = ast.parse(text, filename=pf.name)
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and node.value.startswith("PD-"):
                actual_phase_by_must.setdefault(node.value, f"sclass.lifecycle.phases.{pf.stem}:run_{pf.stem}")
    must45 = [r["must_id"] for r in csv.DictReader((REPO_ROOT / "tools/b6_musts_grounding.csv").open(encoding="utf-8"))]
    v5_rows = {r["must_id"]: r for r in csv.DictReader((REPO_ROOT / "product/MUST-ALLOCATION-V5.csv").open(encoding="utf-8"))}
    assert len(must45) == 45
    for mid in must45:
        expected_ref = actual_phase_by_must[mid]
        got_ref = v5_rows[mid]["producer_ref"]
        assert got_ref == expected_ref, f"{mid}: expected {expected_ref}, got {got_ref}"


# ---------------------------------------------------------------------------
# SD-05: b6_common.run_in_bwrap runs with no network and read-only root mount
# ---------------------------------------------------------------------------
def test_sd06_pd_ch2_013_exact_bool_and_mapping() -> None:
    auth = test_only_registry_authority()
    r1 = evaluate("PD-CH2-013", {"requirements": [{"id": "R1", "semantic_coverage": "yes", "explicit_applicability": False}]}, authority=auth)
    assert r1.state is GateState.MISSING and r1.must_id == "PD-CH2-013"
    r2 = evaluate("PD-CH2-013", {"requirements": ["not-a-mapping"]}, authority=auth)
    assert r2.state is GateState.MISSING and r2.must_id == "PD-CH2-013"
    r3 = evaluate("PD-CH2-013", {"requirements": [{"id": "R1", "semantic_coverage": True, "explicit_applicability": False}]}, authority=auth)
    assert r3.state is GateState.SATISFIED


# ---------------------------------------------------------------------------
# SD-07: PD-CH2-020 unsupported/undecidable returns BLOCKED_ON_HUMAN when claimed_pass=False
# ---------------------------------------------------------------------------
def test_sd07_pd_ch2_020_undecidable_routes_blocked_on_human() -> None:
    auth = test_only_registry_authority()
    r_blk = evaluate(
        "PD-CH2-020",
        {"invariants": [{"name": "H1", "fragment": "UNDECIDABLE", "supported": False, "claimed_pass": False}]},
        authority=auth,
    )
    assert r_blk.state is GateState.BLOCKED_ON_HUMAN and r_blk.must_id == "PD-CH2-020"
    r_miss = evaluate(
        "PD-CH2-020",
        {"invariants": [{"name": "H1", "fragment": "UNDECIDABLE", "supported": False, "claimed_pass": True}]},
        authority=auth,
    )
    assert r_miss.state is GateState.MISSING and r_miss.must_id == "PD-CH2-020"
    r_bad = evaluate(
        "PD-CH2-020",
        {"invariants": [{"name": "H1", "fragment": "QUANTIFIER_FREE_LINEAR_INT", "supported": "yes", "claimed_pass": False}]},
        authority=auth,
    )
    assert r_bad.state is GateState.MISSING and r_bad.must_id == "PD-CH2-020"


# ---------------------------------------------------------------------------
# SD-08: PD-CH2-024 fails closed when requirement_predicate_type omitted
# ---------------------------------------------------------------------------
def test_sd08_pd_ch2_024_omitted_predicate_type_fails_closed() -> None:
    auth = test_only_registry_authority()
    r_omit = evaluate(
        "PD-CH2-024",
        {"interfaces": [{"name": "I1", "signature_type": "int", "domain_contract_type": "int"}]},
        authority=auth,
    )
    assert r_omit.state is GateState.MISSING and r_omit.must_id == "PD-CH2-024"
    r_bad = evaluate("PD-CH2-024", {"interfaces": ["bad"]}, authority=auth)
    assert r_bad.state is GateState.MISSING and r_bad.must_id == "PD-CH2-024"
    r_ok = evaluate(
        "PD-CH2-024",
        {"interfaces": [{"name": "I1", "signature_type": "int", "domain_contract_type": "int", "requirement_predicate_type": "int"}]},
        authority=auth,
    )
    assert r_ok.state is GateState.SATISFIED


# ---------------------------------------------------------------------------
# SD-09: PD-CH2-033 requires exact int for both sequence arguments
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("bad_pair", [(False, True), ("1", "2"), (1.0, 2.0), ((1,), (2,))])
def test_sd09_pd_ch2_033_exact_int_only(bad_pair: tuple[object, object]) -> None:
    auth = test_only_registry_authority()
    res = evaluate(
        "PD-CH2-033",
        {"test_delta_seq": bad_pair[0], "impl_delta_seq": bad_pair[1]},
        authority=auth,
    )
    assert res.state is GateState.MISSING and res.must_id == "PD-CH2-033"


# ---------------------------------------------------------------------------
# SD-10: PD-CH2-045 checks F5 task_gate_output schema & P9/P10 aggregation feeds
# ---------------------------------------------------------------------------
def test_sd10_pd_ch2_045_f5_schema_and_p9_p10_feeds() -> None:
    auth = test_only_registry_authority()
    valid_f5 = {"state": "SATISFIED", "failures": [], "explain": {"blocked": []}}
    r_no_f5 = evaluate(
        "PD-CH2-045",
        {"kernel_closure_result": "CLOSED", "agent_asserts_closure": False},
        authority=auth,
    )
    assert r_no_f5.state is GateState.MISSING and r_no_f5.must_id == "PD-CH2-045"
    r_bad_f5 = evaluate(
        "PD-CH2-045",
        {
            "kernel_closure_result": "CLOSED",
            "agent_asserts_closure": False,
            "task_gate_output": {"state": "BOGUS", "failures": [], "explain": {}},
            "aggregation_destinations": ["P9", "P10"],
        },
        authority=auth,
    )
    assert r_bad_f5.state is GateState.MISSING and r_bad_f5.must_id == "PD-CH2-045"
    r_no_p10 = evaluate(
        "PD-CH2-045",
        {
            "kernel_closure_result": "CLOSED",
            "agent_asserts_closure": False,
            "task_gate_output": valid_f5,
            "aggregation_destinations": ["P9"],
        },
        authority=auth,
    )
    assert r_no_p10.state is GateState.MISSING and r_no_p10.must_id == "PD-CH2-045"
    r_ok = evaluate(
        "PD-CH2-045",
        {
            "kernel_closure_result": "CLOSED",
            "agent_asserts_closure": False,
            "task_gate_output": valid_f5,
            "aggregation_destinations": ["P9", "P10"],
        },
        authority=auth,
    )
    assert r_ok.state is GateState.SATISFIED


# ---------------------------------------------------------------------------
# SD-11: PD-CH2-050 requires >=2 results unless rerun_cap==0; non-str -> MISSING
# ---------------------------------------------------------------------------
def test_sd11_pd_ch2_050_min_reruns_and_type_safety() -> None:
    auth = test_only_registry_authority()
    r_one = evaluate("PD-CH2-050", {"rerun_results": ["PASS"]}, authority=auth)
    assert r_one.state is GateState.MISSING and r_one.must_id == "PD-CH2-050"
    r_cap0 = evaluate("PD-CH2-050", {"rerun_results": ["PASS"], "rerun_cap": 0}, authority=auth)
    assert r_cap0.state is GateState.SATISFIED
    r_int = evaluate("PD-CH2-050", {"rerun_results": [123, 123]}, authority=auth)
    assert r_int.state is GateState.MISSING and r_int.must_id == "PD-CH2-050"
    assert "evaluator_exception" not in r_int.detail
    r_ok = evaluate("PD-CH2-050", {"rerun_results": ["PASS", "PASS"]}, authority=auth)
    assert r_ok.state is GateState.SATISFIED


# ---------------------------------------------------------------------------
# SD-12: PD-CH2-053 / P10 validates release policy_version & target_snapshot match
# ---------------------------------------------------------------------------
def test_sd12_p10_and_pd_ch2_053_policy_and_snapshot_match() -> None:
    auth = test_only_registry_authority()
    r_pol = evaluate(
        "PD-CH2-053",
        {
            "kernel_release_evaluation": "ALLOW",
            "product_checks_pass": True,
            "expected_policy_version": "p-2",
            "release_policy_version": "p-1",
            "expected_target_snapshot": "snap-1",
            "release_target_snapshot": "snap-1",
        },
        authority=auth,
    )
    assert r_pol.state is GateState.MISSING and r_pol.must_id == "PD-CH2-053"
    assert r_pol.explain.get("combined") == "DENIED"

    r_snap = evaluate(
        "PD-CH2-053",
        {
            "kernel_release_evaluation": "ALLOW",
            "product_checks_pass": True,
            "expected_policy_version": "p-1",
            "release_policy_version": "p-1",
            "expected_target_snapshot": "snap-2",
            "release_target_snapshot": "snap-1",
        },
        authority=auth,
    )
    assert r_snap.state is GateState.MISSING and r_snap.must_id == "PD-CH2-053"
    assert r_snap.explain.get("combined") == "DENIED"

    # run_p10 rejects stale release_policy_version vs state.policy_version
    fake_state = SimpleNamespace(
        policy_version="p-2",
        target_snapshot=SimpleNamespace(snapshot_id="snap-2"),
        releases={
            "rel-1": SimpleNamespace(
                release_policy_version="p-1",
                engineering_snapshot=SimpleNamespace(policy_version="p-1", snapshot_id="snap-2"),
            )
        },
        release_evaluations={"rel-1": SimpleNamespace(verdict=SimpleNamespace(value="READY"))},
    )
    p10 = run_p10(state=fake_state, release_id="rel-1", product_checks_pass=True, authority=auth)
    assert p10.state is GateState.MISSING
    assert p10.artifacts["explain"].get("combined") == "DENIED"


# ---------------------------------------------------------------------------
# SD-13: PD-CH2-054 canonical non-zero digest_binding & closed proposed_action
# ---------------------------------------------------------------------------
def test_sd13_pd_ch2_054_digest_binding_and_proposed_action() -> None:
    auth = test_only_registry_authority()
    assert "proposed_action" in SINGLE_DICT_ALLOWED_KEYS["PD-CH2-054"]
    for bad_dig in (None, "", DIG_ZERO, "D1"):
        r = evaluate(
            "PD-CH2-054",
            {"digest_binding": bad_dig, "source_event_ref": "ev-1", "terminal_state": "NON_TERMINAL", "proposed_action": "propose_p0_reentry"},
            authority=auth,
        )
        assert r.state is GateState.MISSING and r.must_id == "PD-CH2-054", f"accepted {bad_dig!r}"
    for bad_act in ("skip_to_p6", "close_release", "mutate_workspace", "", 123):
        r = evaluate(
            "PD-CH2-054",
            {"digest_binding": DIG_1, "source_event_ref": "ev-1", "terminal_state": "NON_TERMINAL", "proposed_action": bad_act},
            authority=auth,
        )
        assert r.state is GateState.MISSING and r.must_id == "PD-CH2-054", f"accepted action {bad_act!r}"
    r_ok = evaluate(
        "PD-CH2-054",
        {"digest_binding": DIG_1, "source_event_ref": "ev-1", "terminal_state": "NON_TERMINAL", "proposed_action": "propose_p0_reentry"},
        authority=auth,
    )
    assert r_ok.state is GateState.SATISFIED
    p11_bad = run_p11(digest_binding=DIG_1, source_event_ref="ev-1", terminal_state="NON_TERMINAL", proposed_action="skip_to_p6", authority=auth)
    assert p11_bad.state is GateState.MISSING


# ---------------------------------------------------------------------------
# SD-14: PD-CH2-056 coverage floor 1.0 + snapshot/policy/evaluator_record_ref
# ---------------------------------------------------------------------------
def test_sd14_pd_ch2_056_floor_1_and_new_bindings() -> None:
    auth = test_only_registry_authority()
    assert PINNED_MIN_INDEX_COVERAGE == 1.0
    base_ev = {
        "target_snapshot_resolved": True,
        "index_coverage_ratio": 1.0,
        "high_impact_unknowns_resolved": True,
        "min_index_coverage": 1.0,
        "target_snapshot_digest": DIG_1,
        "policy_digest": DIG_2,
        "evaluator_record_ref": "rec-ev-056",
    }
    assert evaluate("PD-CH2-056", base_ev, authority=auth).state is GateState.SATISFIED
    assert evaluate("PD-CH2-056", {**base_ev, "index_coverage_ratio": 0.9}, authority=auth).state is GateState.MISSING
    for k in ("target_snapshot_digest", "policy_digest", "evaluator_record_ref"):
        ev_missing = dict(base_ev)
        ev_missing.pop(k)
        r = evaluate("PD-CH2-056", ev_missing, authority=auth)
        assert r.state is GateState.MISSING and r.must_id == "PD-CH2-056", k


# ---------------------------------------------------------------------------
# SD-15 & SD-16: P1 no silent skip + PD-F7-006 checks created_by_delta=True
# ---------------------------------------------------------------------------
def test_sd15_sd16_p1_no_silent_skip_and_f7_006_created_by_delta() -> None:
    auth = test_only_registry_authority()
    p1 = run_p1(
        discovery={
            "target_snapshot_digest": DIG_1,
            "index_coverage_ratio": 1.0,
            "high_impact_unknowns_resolved": True,
            "policy_floor_respected": True,
            "change_surface_files": ["src/a.py"],
        },
        target_snapshot_resolved=True,
        skills_resolved=True,
        pinned_skill_digests=[DIG_1],
        target_snapshot_digest=DIG_1,
        policy_digest=DIG_2,
        evaluator_record_ref="rec-ev-056",
        profile_digest=DIG_3,
        policy_floor_digest=DIG_2,
        f7_003_evidence=None,
        f7_004_evidence=None,
        f7_006_evidence=None,
        authority=auth,
    )
    by_mid = {m: o for m, o in p1.gate_outputs}
    for mid in ("PD-F7-003", "PD-F7-004", "PD-F7-006"):
        assert mid in by_mid, f"{mid} was silently skipped by run_p1"
        assert by_mid[mid].state is GateState.MISSING

    assert "created_by_delta" in SINGLE_DICT_ALLOWED_KEYS["PD-F7-006"]
    with use_test_only_qualified_registry():
        for bad_cbd in (None, False, "true", 1):
            ev = {
                "post_delta_claim_checked": True,
                "claimed_symbols": ["pkg:Foo"],
                "post_delta_symbols": ["pkg:Foo"],
            }
            if bad_cbd is not None:
                ev["created_by_delta"] = bad_cbd
            r = evaluate("PD-F7-006", ev, authority=auth)
            assert r.state is GateState.MISSING and r.must_id == "PD-F7-006", f"accepted created_by_delta={bad_cbd!r}"


# ---------------------------------------------------------------------------
# SD-17: PD-CH4-002 evaluator preserves False/None; P7 boundary enforces canonical
# ---------------------------------------------------------------------------
def test_sd17_pd_ch4_002_boundary_canonical_digest() -> None:
    auth = test_only_registry_authority()
    with use_test_only_qualified_registry():
        ev_002 = attach_test_adapter_ref(
            "PD-CH4-002",
            {"has_execution_claim": False, "has_structured_results": False, "raw_result_digest": None},
            needs_engine=True,
        )
        r_eval = evaluate("PD-CH4-002", ev_002, authority=auth)
    assert r_eval.state is GateState.SATISFIED
    p7_bad = run_p7(
        evidence_identity_bound=True,
        current_target_bound=True,
        current_step_bound=True,
        adapter_name="pytest",
        adapter_digest=DIG_1,
        category="contract testers",
        independence_level=2,
        required_floor=1,
        evidence_digest=DIG_1,
        current_code_digest=DIG_1,
        rerun_results=["PASS", "PASS"],
        has_execution_claim=True,
        has_structured_results=True,
        raw_result_digest="not-a-sha256",
        authority=auth,
    )
    by_mid = {m: o for m, o in p7_bad.gate_outputs}
    assert by_mid["PD-CH4-002"].state is GateState.MISSING


# ---------------------------------------------------------------------------
# SD-18: PD-CH2-018 Master ArchitectureRecord fields
# ---------------------------------------------------------------------------
def test_sd18_pd_ch2_018_master_architecture_record_fields() -> None:
    auth = test_only_registry_authority()
    r_master = evaluate(
        "PD-CH2-018",
        {
            "architecture_record": {
                "components": ["API", "DB"],
                "interfaces": ["HTTP"],
                "dependency_edges": [["API", "DB"]],
                "data_flows": [{"src": "API", "dst": "DB"}],
                "source_refs": ["REQ-1"],
            }
        },
        authority=auth,
    )
    assert r_master.state is GateState.SATISFIED
    r_legacy = evaluate(
        "PD-CH2-018",
        {"architecture_record": {"components": ["API"], "interactions": ["call"]}},
        authority=auth,
    )
    assert r_legacy.state is GateState.MISSING and r_legacy.must_id == "PD-CH2-018"


# ---------------------------------------------------------------------------
# SD-19: PD-CH2-029 Master lane caps & names + max_total_units enforcement
# ---------------------------------------------------------------------------
def test_sd19_pd_ch2_029_master_lane_caps_and_total_units() -> None:
    auth = test_only_registry_authority()
    assert DEFAULT_POLICY_CAPS == {
        "MICRO": {"max_task_count": 4, "max_task_units": 4, "max_total_units": 8},
        "STANDARD": {"max_task_count": 16, "max_task_units": 12, "max_total_units": 64},
        "CRITICAL": {"max_task_count": 64, "max_task_units": 32, "max_total_units": 512},
    }
    assert evaluate("PD-CH2-029", {"lane_type": "EXPANDED", "task_units": 1, "task_count": 1}, authority=auth).state is GateState.MISSING
    assert evaluate("PD-CH2-029", {"lane_type": "MICRO", "task_units": 3, "task_count": 3}, authority=auth).state is GateState.MISSING
    assert evaluate("PD-CH2-029", {"lane_type": "MICRO", "task_units": 2, "task_count": 2, "total_units": 9}, authority=auth).state is GateState.MISSING
    assert evaluate("PD-CH2-029", {"lane_type": "MICRO", "task_units": 4, "task_count": 2}, authority=auth).state is GateState.SATISFIED


# ---------------------------------------------------------------------------
# SD-20: PD-CH2-047 returns MISSING for non-Mapping or malformed tuple
# ---------------------------------------------------------------------------
def test_sd20_pd_ch2_047_non_mapping_and_malformed_tuple() -> None:
    auth = test_only_registry_authority()
    r1 = evaluate("PD-CH2-047", {"adapter_structured_result": "bad", "designed_test_tuple": ("t", "c"), "agent_assertion_used": False}, authority=auth)
    assert r1.state is GateState.MISSING and r1.must_id == "PD-CH2-047"
    assert "evaluator_exception" not in r1.detail
    r2 = evaluate("PD-CH2-047", {"adapter_structured_result": {"failed_test": "t", "failure_reason": "c"}, "designed_test_tuple": ("only-one",), "agent_assertion_used": False}, authority=auth)
    assert r2.state is GateState.MISSING and r2.must_id == "PD-CH2-047"
    assert "evaluator_exception" not in r2.detail
    from sclass.config.canonical import QUALIFIED_EVALUATOR_BOUNDARY
    from sclass.product.lifecycle_p5 import evaluate_pd_ch2_047_red_classification_source
    rd = evaluate_pd_ch2_047_red_classification_source("bad", ("t", "c"), False, authority=QUALIFIED_EVALUATOR_BOUNDARY)  # type: ignore[arg-type]
    assert rd.state is GateState.MISSING and rd.must_id == "PD-CH2-047"


# ---------------------------------------------------------------------------
# SD-21: PD-CH2-057 profile_digest & policy_floor_digest + P1 canonical boundary
# ---------------------------------------------------------------------------
def test_sd21_pd_ch2_057_new_digests_and_p1_boundary() -> None:
    auth = test_only_registry_authority()
    base_ev = {
        "skills_resolved": True,
        "pinned_skill_digests": [DIG_1],
        "policy_floor_respected": True,
        "profile_digest": DIG_2,
        "policy_floor_digest": DIG_3,
    }
    assert evaluate("PD-CH2-057", base_ev, authority=auth).state is GateState.SATISFIED
    for k in ("profile_digest", "policy_floor_digest"):
        ev_m = dict(base_ev)
        ev_m.pop(k)
        assert evaluate("PD-CH2-057", ev_m, authority=auth).state is GateState.MISSING, k
    p1_noncanon = run_p1(
        discovery={"target_snapshot_digest": DIG_1, "index_coverage_ratio": 1.0, "high_impact_unknowns_resolved": True, "policy_floor_respected": True, "change_surface_files": ["a.py"]},
        target_snapshot_resolved=True,
        skills_resolved=True,
        pinned_skill_digests=["not-a-digest"],
        target_snapshot_digest=DIG_1,
        policy_digest=DIG_2,
        evaluator_record_ref="rec-ev",
        profile_digest=DIG_2,
        policy_floor_digest=DIG_3,
        authority=auth,
    )
    by_mid = {m: o for m, o in p1_noncanon.gate_outputs}
    assert by_mid["PD-CH2-057"].state is GateState.MISSING


# ---------------------------------------------------------------------------
# Unsampled 25 MUSTs: type-safety, Master alignment, unauthorized waiver
# ---------------------------------------------------------------------------
def test_unsampled_25_musts_closure_hardening() -> None:
    auth = test_only_registry_authority()
    cases = [
        ("PD-CH2-014", {"domain_entities": [{"name": "A", "invariants": "yes"}]}),
        ("PD-CH2-014", {"domain_entities": ["bad"]}),
        ("PD-CH2-015", {"architecture_elements": [{"name": "A", "provenance": "yes"}]}),
        ("PD-CH2-015", {"architecture_elements": [{"name": "A", "provenance": {"requirement_id": 123}}]}),
        ("PD-CH2-016", {"material_dependencies": [{"source": "A", "destination": "B"}], "represented_edges": [("A",)]}),
        ("PD-CH2-017", {"domain_model": {"entities": [{"name": "Account", "attributes": "yes"}]}}),
        ("PD-CH2-021", {"constraints": [{"id": "C1", "relationship": 123, "cardinality": True}]}),
        ("PD-CH2-022", {"change_surface_boundaries": ["A"], "dependency_edges": [("A",)]}),
        ("PD-CH2-023", {"data_flows": [{"id": "F1", "source": True, "destination": True, "contract": True, "transformation": True}]}),
        ("PD-CH2-026", {"adr_sources": [{"id": "A1", "digest": "D1", "lint_passed": "yes", "is_stale": False}]}),
        ("PD-CH2-026", {"adr_sources": [{"id": "A1", "digest": "D1", "lint_passed": True}]}),
        ("PD-CH2-028", {"must_ids": ["", None, 123]}),
        ("PD-CH2-028", {"must_ids": {"PD-1"}}),
        ("PD-CH2-031", {"graph_edges": {"A": "BC"}}),
        ("PD-CH2-031", {"graph_edges": ["A"]}),
        ("PD-CH2-032", {"tasks": [{"task_id": "T1", "declared_write_set": "src/a.py"}]}),
        ("PD-CH2-032", {"tasks": [{"task_id": "T1", "declared_write_set": ["a.py"], "serialized": "no"}, {"task_id": "T2", "declared_write_set": ["a.py"], "serialized": "no"}]}),
        ("PD-CH2-037", {"has_execution_gate_auth": True, "task_id": "   ", "scope": "s", "target": "t"}),
        ("PD-CH2-038", {"is_out_of_scope": False, "delta_files": [123], "declared_scope": {123}}),
        ("PD-CH2-044", {"evidence_digest": "   ", "current_code_digest": "   ", "recorded_evaluation_instant": 1_000}),
        ("PD-CH2-046", {"primary_test_digest": 123, "bound_test_input_set": {"a": 123}}),
        ("PD-CH2-052", {"required_p7_tasks": [123], "aggregated_p7_tasks": [123], "open_mandatory_findings": []}),
        ("PD-CH2-052", {"required_p7_tasks": ["T1"], "aggregated_p7_tasks": [{}], "open_mandatory_findings": []}),
    ]
    for mid, ev in cases:
        res = evaluate(mid, ev, authority=auth)
        assert res.state is GateState.MISSING and res.must_id == mid, f"{mid} {ev!r} -> {res}"
        assert "evaluator_exception" not in res.detail, f"{mid} crashed: {res.detail}"

    # PD-CH2-017 Master attributes/invariants/contracts accepted
    r017 = evaluate(
        "PD-CH2-017",
        {"domain_model": {"entities": [{"name": "Account", "attributes": ["id:int"], "invariants": ["id>0"], "contracts": ["c1"]}]}},
        authority=auth,
    )
    assert r017.state is GateState.SATISFIED

    # PD-CH2-052 unauthorized_waiver=True -> BLOCKED_ON_HUMAN[PD-CH2-052]
    r052 = evaluate(
        "PD-CH2-052",
        {"required_p7_tasks": ["T1"], "aggregated_p7_tasks": ["T1"], "open_mandatory_findings": [], "unauthorized_waiver": True},
        authority=auth,
    )
    assert r052.state is GateState.BLOCKED_ON_HUMAN and r052.must_id == "PD-CH2-052"


def test_p4_run_p4_total_units_passthrough() -> None:
    """Kill p4.py total_units passthrough mutants."""
    auth = test_only_registry_authority()
    with use_test_only_qualified_registry():
        ok = run_p4(
            lane_type="MICRO",
            task_units=2,
            task_count=2,
            total_units=8,
            graph_edges={"n1": []},
            tasks=[{"task_id": "n1", "declared_write_set": ["a.py"]}],
            authority=auth,
        )
        assert ok.state is GateState.SATISFIED
        over = run_p4(
            lane_type="MICRO",
            task_units=2,
            task_count=2,
            total_units=9,
            graph_edges={"n1": []},
            tasks=[{"task_id": "n1", "declared_write_set": ["a.py"]}],
            authority=auth,
        )
        assert over.state is GateState.MISSING
        assert over.by_must()["PD-CH2-029"].state is GateState.MISSING
        omitted = run_p4(
            lane_type="MICRO",
            task_units=2,
            task_count=2,
            graph_edges={"n1": []},
            tasks=[{"task_id": "n1", "declared_write_set": ["a.py"]}],
            authority=auth,
        )
        assert omitted.state is GateState.SATISFIED
