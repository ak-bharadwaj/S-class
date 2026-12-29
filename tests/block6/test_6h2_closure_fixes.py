"""Tests for NEON 6h-2 closure fixes: F1 (T0 plan + derived facts), F2 (V12), F3 (048/044/032), F4 (conformance CSV)."""
from __future__ import annotations

import csv
import importlib.util
import json
import pathlib
import sys
from types import SimpleNamespace

import pytest

_ROOT = pathlib.Path(__file__).resolve().parents[2]
for _p in (_ROOT / "10-CONFORMANCE", _ROOT / "20-RUNTIME"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import sclass_semantics_v6_0_1 as S  # noqa: E402

from sclass.lifecycle.collectors.digests import digest_bytes
from sclass.lifecycle.phases.p1 import run_p1
from sclass.lifecycle.phases.p2 import run_p2
from sclass.lifecycle.phases.p3 import run_p3
from sclass.lifecycle.phases.p4 import run_p4
from sclass.lifecycle.phases.p6 import run_p6
from sclass.lifecycle.phases.p8 import run_p8
from sclass.lifecycle.t0_inputs import (
    T0_INPUT_CLASSIFICATION,
    derive_t0_full_lifecycle_inputs,
    derive_test_contract_facts,
)
from sclass.lifecycle.t0_plan import DEFAULT_T0_PLAN_PATH, load_t0_plan
from sclass.product.gate import GateState
from sclass.product.lifecycle_p1_p4 import evaluate_pd_ch2_032_write_set_overlap
from sclass.product.lifecycle_p7 import evaluate_pd_ch2_044_freshness_predicate
from sclass.product.registry import evaluate
from tests.helpers.qualification_helpers import test_only_registry_authority

_DIG_A = digest_bytes(b"6h2-a")
_DIG_B = digest_bytes(b"6h2-b")
_DIG_C = digest_bytes(b"6h2-c")


def _load_b6_verify():
    spec = importlib.util.spec_from_file_location("b6_verify_mod", _ROOT / "tools" / "b6_verify.py")
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _base_derived(**overrides):
    base = {
        "raw_digests": {"ruff_l1_claim_json": _DIG_C, "mypy_adapter_result": _DIG_A},
        "target_rel": "src/sclass/lifecycle/t0_target.py",
        "current_code_digest": _DIG_A,
        "green_test_digest": _DIG_B,
        "post_delta_symbols": {"normalize_repo_relpath"},
        "claimed_symbol": "normalize_repo_relpath",
        "task_id": "t0-task",
        "depth": "D1",
        "is_exec": True,
        "finite_dom": True,
        "all_green_pass": True,
    }
    base.update(overrides)
    return base


def _base_state(**overrides):
    base = SimpleNamespace(
        policy_digest=_DIG_B,
        policy_version="v1",
        requirements={"rq-t0": object()},
        retry_budgets={"rb-1": SimpleNamespace(version=1, remaining=3)},
        waivers={},
        obligations={},
        release_evaluations={},
        authorization_decisions={},
        active_policy=SimpleNamespace(question_budget=3, risk_mapping=SimpleNamespace(control_profiles={})),
    )
    for k, v in overrides.items():
        setattr(base, k, v)
    return base


def _base_full_kwargs(**overrides):
    kw = dict(
        derived=_base_derived(),
        state=_base_state(),
        events=[SimpleNamespace(sequence=1, event_type=SimpleNamespace(value="EV"), event_hash=_DIG_C)],
        workspace_id="ws-6h2",
        target_snapshot_digest=_DIG_A,
        import_graph=SimpleNamespace(forward={"t0_target": ["pathlib"]}),
        ruff_res={"verdict": "PASS"},
        mypy_res={"verdict": "MISSING", "reason": "missing_binary"},
        egm_manifest_digest=_DIG_C,
        egm_manifest_valid=True,
        plan=load_t0_plan(DEFAULT_T0_PLAN_PATH),
        pre_delta_symbols=set(),
        target_impl_source="def normalize_repo_relpath(raw: str) -> str:\n    return raw\n",
        question_log=[],
        invariants=[{"name": "inv-1", "fragment": "QF_LIA", "supported": True, "claimed_pass": False}],
        contradictions=[],
        invalidation_phase="P6",
        authority=None,
    )
    kw.update(overrides)
    return kw


# ---------------------------------------------------------------------------
# F1: T0 plan loading & strict validation + plan mutation drives gate inputs
# ---------------------------------------------------------------------------
def test_f1_load_t0_plan_validation_and_plan_change_drives_inputs(tmp_path: pathlib.Path) -> None:
    plan = load_t0_plan(DEFAULT_T0_PLAN_PATH)
    assert plan["plan_id"] == "t0-vertical-slice-v1"

    alt_plan = dict(
        plan,
        lane="STANDARD",
        task_id="t0-alt",
        requirement_ids=["rq-alt-1", "rq-alt-2"],
        tasks=[
            {"task_id": "t0-alt-1", "units": 2, "declared_write_set": ["a.py"]},
            {"task_id": "t0-alt-2", "units": 3, "declared_write_set": ["b.py"]},
        ],
    )
    alt_path = tmp_path / "alt_plan.json"
    alt_path.write_text(json.dumps(alt_plan), encoding="utf-8")
    loaded_alt = load_t0_plan(alt_path)
    full = derive_t0_full_lifecycle_inputs(**_base_full_kwargs(plan=loaded_alt))
    assert full["lane"] == "STANDARD"
    assert full["p4_task_count"] == 2
    assert full["p4_task_units"] == 3
    assert full["p4_total_units"] == 5
    assert [r["id"] for r in full["p2_requirements"]] == ["rq-alt-1", "rq-alt-2"]

    # Negative validation cases
    with pytest.raises(ValueError, match="not found"):
        load_t0_plan(tmp_path / "missing.json")
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    with pytest.raises(ValueError, match="malformed JSON"):
        load_t0_plan(bad)
    bad.write_text("[]", encoding="utf-8")
    with pytest.raises(ValueError, match="object"):
        load_t0_plan(bad)
    bad_enum = dict(plan, work_type="BOGUS")
    bad.write_text(json.dumps(bad_enum), encoding="utf-8")
    with pytest.raises(ValueError, match="work_type"):
        load_t0_plan(bad)
    bad_lane = dict(plan, lane="MEGA")
    bad.write_text(json.dumps(bad_lane), encoding="utf-8")
    with pytest.raises(ValueError, match="lane"):
        load_t0_plan(bad)
    bad_risk = dict(plan, risk_tier="NONE")
    bad.write_text(json.dumps(bad_risk), encoding="utf-8")
    with pytest.raises(ValueError, match="risk_tier"):
        load_t0_plan(bad)
    bad_depth = dict(plan, depth="D9")
    bad.write_text(json.dumps(bad_depth), encoding="utf-8")
    with pytest.raises(ValueError, match="depth"):
        load_t0_plan(bad)
    bad_act = dict(plan, p11_proposed_action="mutate_workspace")
    bad.write_text(json.dumps(bad_act), encoding="utf-8")
    with pytest.raises(ValueError, match="p11_proposed_action"):
        load_t0_plan(bad)
    bad_reqs = dict(plan, requirement_ids=[])
    bad.write_text(json.dumps(bad_reqs), encoding="utf-8")
    with pytest.raises(ValueError, match="requirement_ids"):
        load_t0_plan(bad)
    bad_tasks = dict(plan, tasks=[])
    bad.write_text(json.dumps(bad_tasks), encoding="utf-8")
    with pytest.raises(ValueError, match="tasks"):
        load_t0_plan(bad)
    bad_task_obj = dict(plan, tasks=["not-a-dict"])
    bad.write_text(json.dumps(bad_task_obj), encoding="utf-8")
    with pytest.raises(ValueError, match="object"):
        load_t0_plan(bad)
    bad_units = dict(plan, tasks=[{"task_id": "t1", "units": True, "declared_write_set": ["a.py"]}])
    bad.write_text(json.dumps(bad_units), encoding="utf-8")
    with pytest.raises(ValueError, match="units"):
        load_t0_plan(bad)
    bad_ws = dict(plan, tasks=[{"task_id": "t1", "units": 1, "declared_write_set": [123]}])
    bad.write_text(json.dumps(bad_ws), encoding="utf-8")
    with pytest.raises(ValueError, match="declared_write_set"):
        load_t0_plan(bad)
    null_ws = dict(plan, tasks=[{"task_id": "t1", "units": 1, "declared_write_set": None}])
    bad.write_text(json.dumps(null_ws), encoding="utf-8")
    assert load_t0_plan(bad)["tasks"][0]["declared_write_set"] is None
    bad_str = dict(plan, task_id="   ")
    bad.write_text(json.dumps(bad_str), encoding="utf-8")
    with pytest.raises(ValueError, match="task_id"):
        load_t0_plan(bad)


# ---------------------------------------------------------------------------
# F1: Per-fact fail-before / mutation flips input AND gate output
# ---------------------------------------------------------------------------
def test_f1_mutating_sources_flips_facts_and_gates() -> None:
    auth = test_only_registry_authority()
    # Classification table covers every key returned by derive_t0_full_lifecycle_inputs
    full_ok = derive_t0_full_lifecycle_inputs(**_base_full_kwargs())
    assert set(full_ok.keys()) == set(T0_INPUT_CLASSIFICATION.keys())

    # 1. Delete target symbol -> f7_006 created_by_delta=False & p3 entities/interfaces empty -> MISSING
    full_nosym = derive_t0_full_lifecycle_inputs(
        **_base_full_kwargs(derived=_base_derived(post_delta_symbols=set()), target_impl_source="x = 1\n")
    )
    assert full_nosym["f7_006_evidence"]["post_delta_claim_checked"] is False
    assert full_nosym["f7_006_evidence"]["created_by_delta"] is False
    assert full_nosym["p3_domain_entities"] == []
    assert full_nosym["p3_interfaces"] == []
    r3_nosym = run_p3(
        requirements=full_nosym["p3_requirements"],
        domain_entities=full_nosym["p3_domain_entities"],
        architecture_elements=full_nosym["p3_architecture_elements"],
        material_dependencies=full_nosym["p3_material_dependencies"],
        represented_edges=full_nosym["p3_represented_edges"],
        domain_model=full_nosym["p3_domain_model"],
        architecture_record=full_nosym["p3_architecture_record"],
        invariants=full_nosym["p3_invariants"],
        constraints=full_nosym["p3_constraints"],
        change_surface_boundaries=full_nosym["p3_change_surface_boundaries"],
        dependency_edges=full_nosym["p3_dependency_edges"],
        data_flows=full_nosym["p3_data_flows"],
        interfaces=full_nosym["p3_interfaces"],
        has_unknown_contradiction=full_nosym["p3_has_unknown_contradiction"],
        human_waiver_attempted=full_nosym["p3_human_waiver_attempted"],
        adr_sources=full_nosym["p3_adr_sources"],
        must_ids=full_nosym["p3_must_ids"],
        authority=auth,
    )
    assert r3_nosym.by_must()["PD-CH2-014"].state is GateState.MISSING
    assert r3_nosym.by_must()["PD-CH2-024"].state is GateState.MISSING

    # 2. Cross-task write-set overlap without ordering -> serialized=False -> PD-CH2-032 MISSING
    ov_plan = dict(
        load_t0_plan(DEFAULT_T0_PLAN_PATH),
        tasks=[
            {"task_id": "t1", "units": 1, "declared_write_set": ["shared.py"]},
            {"task_id": "t2", "units": 1, "declared_write_set": ["shared.py"]},
        ],
    )
    full_ov = derive_t0_full_lifecycle_inputs(**_base_full_kwargs(plan=ov_plan))
    assert all(t["serialized"] is False for t in full_ov["p4_tasks"])
    r4_ov = run_p4(
        lane_type=full_ov["lane"],
        task_units=full_ov["p4_task_units"],
        task_count=full_ov["p4_task_count"],
        total_units=full_ov["p4_total_units"],
        graph_edges=full_ov["p4_graph_edges"],
        tasks=full_ov["p4_tasks"],
        authority=auth,
    )
    assert r4_ov.by_must()["PD-CH2-032"].state is GateState.MISSING

    # Same overlapping tasks WITH ordering in import_graph -> serialized=True -> SATISFIED
    full_ord = derive_t0_full_lifecycle_inputs(
        **_base_full_kwargs(plan=ov_plan, import_graph=SimpleNamespace(forward={"t1": ["t2"]}))
    )
    assert all(t["serialized"] is True for t in full_ord["p4_tasks"])
    assert evaluate("PD-CH2-032", {"tasks": full_ord["p4_tasks"]}, authority=auth).state is GateState.SATISFIED

    # 3. Unknown contradiction -> p3_has_unknown_contradiction=True -> PD-CH2-025 MISSING
    full_contra = derive_t0_full_lifecycle_inputs(**_base_full_kwargs(contradictions=["c-1"]))
    assert full_contra["p3_has_unknown_contradiction"] is True
    assert evaluate(
        "PD-CH2-025",
        {"has_unknown_contradiction": full_contra["p3_has_unknown_contradiction"], "human_waiver_attempted": False},
        authority=auth,
    ).state is GateState.MISSING

    # 4. Missing EGM manifest digest -> NO fallback to current_code_digest -> PD-CH2-026 MISSING
    full_noegm = derive_t0_full_lifecycle_inputs(
        **_base_full_kwargs(egm_manifest_digest=None, egm_manifest_valid=False)
    )
    assert full_noegm["p3_adr_sources"][0]["digest"] is None
    assert full_noegm["p3_adr_sources"][0]["lint_passed"] is False
    assert full_noegm["p3_adr_sources"][0]["is_stale"] is None
    assert evaluate("PD-CH2-026", {"adr_sources": full_noegm["p3_adr_sources"]}, authority=auth).state is GateState.MISSING

    # 5. Prose-only / while-loop test AST flips f1_004_evidence
    c_prose = derive_test_contract_facts("def test_norm():\n    '''just prose'''\n", "test_target::test_norm")
    assert c_prose["is_executable"] is False and c_prose["is_prose_only"] is True
    c_loop = derive_test_contract_facts("def test_norm():\n    while True:\n        assert True\n", "test_target::test_norm")
    assert c_loop["finite_domain"] is False

    # 6. Open high-impact question log flips P1/P2
    full_q = derive_t0_full_lifecycle_inputs(
        **_base_full_kwargs(question_log=[{"high_impact": True, "resolved": False}])
    )
    assert full_q["open_high_impact_questions"] == 1
    assert full_q["question_budget_remaining"] == 2
    assert full_q["discovery"]["high_impact_unknowns_resolved"] is False
    assert run_p1(
        discovery=full_q["discovery"],
        target_snapshot_resolved=full_q["target_snapshot_resolved"],
        skills_resolved=full_q["skills_resolved"],
        pinned_skill_digests=full_q["pinned_skill_digests"],
        target_snapshot_digest=full_q["target_snapshot_digest"],
        policy_digest=full_q["policy_digest"],
        evaluator_record_ref=full_q["evaluator_record_ref"],
        profile_digest=full_q["profile_digest"],
        policy_floor_digest=full_q["policy_floor_digest"],
        f7_003_evidence=full_q["f7_003_evidence"],
        f7_004_evidence=full_q["f7_004_evidence"],
        f7_006_evidence=full_q["f7_006_evidence"],
        authority=auth,
    ).by_must()["PD-CH2-056"].state is GateState.MISSING

    full_noq = derive_t0_full_lifecycle_inputs(**_base_full_kwargs(question_log=None))
    assert full_noq["open_high_impact_questions"] is None
    assert full_noq["question_budget_remaining"] is None
    assert run_p2(
        requirements=full_noq["p2_requirements"],
        f1_004_evidence=full_noq["f1_004_evidence"],
        question_budget_remaining=full_noq["question_budget_remaining"],
        open_high_impact_questions=full_noq["open_high_impact_questions"],
        authority=auth,
    ).state is GateState.MISSING

    # 7. Absent invalidation_phase -> p8 routes None -> PD-CH2-051 MISSING
    full_nop8 = derive_t0_full_lifecycle_inputs(**_base_full_kwargs(invalidation_phase=None))
    assert full_nop8["p8_earliest_affected_phase"] is None
    assert full_nop8["p8_routed_phase"] is None
    assert run_p8(
        retry_budget_remaining=full_nop8["p8_retry_budget_remaining"],
        earliest_affected_phase=full_nop8["p8_earliest_affected_phase"],
        routed_phase=full_nop8["p8_routed_phase"],
        authority=auth,
    ).state is GateState.BLOCKED_ON_HUMAN


# ---------------------------------------------------------------------------
# F2: V12 gate unit tests (catches literals, digest `or` fallback, bad allowlist)
# ---------------------------------------------------------------------------
def test_f2_v12_scanner_catches_literals_fallbacks_and_bad_allowlist() -> None:
    bv = _load_b6_verify()
    allow = set(json.loads((_ROOT / "product" / "t0_plan_declaration_keys.json").read_text())["plan_declaration_keys"])
    assert bv._v12_scan_allowlist({"plan_declaration_keys": sorted(allow)}, "allow.json") == []
    assert bv._v12_scan_allowlist({"plan_declaration_keys": ["is_stale"]}, "allow.json")
    assert bv._v12_scan_allowlist({"bad": []}, "allow.json")

    bad_src = (
        "def derive_t0_full_lifecycle_inputs():\n"
        "    p1 = {'high_impact_unknowns_resolved': True}\n"
        "    return {'egm': egm_dig or current_code_digest, 'p4_task_units': 1}\n"
    )
    hits = bv._v12_scan_t0_inputs_source(bad_src, "fake.py", allow)
    msgs = " ".join(h[2] for h in hits)
    assert "high_impact_unknowns_resolved=True" in msgs
    assert "DIGEST_OR_FALLBACK:egm_dig or current_code_digest" in msgs
    assert "p4_task_units=1" in msgs

    clean_src = (_ROOT / "src" / "sclass" / "lifecycle" / "t0_inputs.py").read_text(encoding="utf-8")
    assert bv._v12_scan_t0_inputs_source(clean_src, "t0_inputs.py", allow) == []


# ---------------------------------------------------------------------------
# F3: PD-CH2-048 (invokes PD-CH4-010), PD-CH2-044 (no is_stale), PD-CH2-032
# ---------------------------------------------------------------------------
def test_f3_pd_ch2_048_044_032() -> None:
    auth = test_only_registry_authority()

    # PD-CH2-048 invokes real PD-CH4-010 via registry.evaluate
    r6_ok = run_p6(
        has_execution_gate_auth=True,
        task_id="t0-task",
        scope="src/target.py",
        target="src/target.py",
        is_out_of_scope=False,
        delta_files=["src/target.py"],
        declared_scope={"src/target.py"},
        claimed_symbols=["fn"],
        post_delta_symbols={"fn"},
        test_input_paths=["test_target.py"],
        frozen_test_input_set_digest=_DIG_A,
        post_impl_test_input_set_digest=_DIG_A,
        environment_digest_match=True,
        test_is_green=True,
        state=SimpleNamespace(verified_deltas={"d1": SimpleNamespace(delta_digest=_DIG_B)}),
        delta_id="d1",
        authority=auth,
    )
    assert r6_ok.artifacts["pd_ch4_010_output"].state is GateState.SATISFIED
    assert r6_ok.by_must()["PD-CH2-048"].state is GateState.SATISFIED

    r6_mut = run_p6(
        has_execution_gate_auth=True,
        task_id="t0-task",
        scope="src/target.py",
        target="src/target.py",
        is_out_of_scope=False,
        delta_files=["src/target.py"],
        declared_scope={"src/target.py"},
        claimed_symbols=["fn"],
        post_delta_symbols={"fn"},
        test_input_paths=["test_target.py"],
        frozen_test_input_set_digest=_DIG_A,
        post_impl_test_input_set_digest=_DIG_C,
        environment_digest_match=True,
        test_is_green=True,
        state=SimpleNamespace(verified_deltas={"d1": SimpleNamespace(delta_digest=_DIG_B)}),
        delta_id="d1",
        authority=auth,
    )
    assert r6_mut.artifacts["pd_ch4_010_output"].state is GateState.MISSING
    assert r6_mut.by_must()["PD-CH2-048"].state is GateState.MISSING

    # PD-CH2-044 rejects caller is_stale, requires recorded_evaluation_instant, checks evidence_recorded_at
    with pytest.raises(TypeError, match="is_stale"):
        evaluate_pd_ch2_044_freshness_predicate(
            _DIG_A, _DIG_A, 1_000, is_stale=False, authority="QUALIFIED_EVALUATOR"  # type: ignore[call-arg]
        )
    assert evaluate("PD-CH2-044", {"evidence_digest": _DIG_A, "current_code_digest": _DIG_A, "is_stale": False}, authority=auth).state is GateState.MISSING
    assert evaluate_pd_ch2_044_freshness_predicate(_DIG_A, _DIG_A, None, authority="QUALIFIED_EVALUATOR").state is GateState.MISSING
    assert evaluate_pd_ch2_044_freshness_predicate(_DIG_A, _DIG_A, True, authority="QUALIFIED_EVALUATOR").state is GateState.MISSING  # type: ignore[arg-type]
    assert evaluate_pd_ch2_044_freshness_predicate(_DIG_A, _DIG_A, -1, authority="QUALIFIED_EVALUATOR").state is GateState.MISSING
    assert evaluate_pd_ch2_044_freshness_predicate(
        _DIG_A, _DIG_A, 1_000, evidence_recorded_at=1_001, authority="QUALIFIED_EVALUATOR"
    ).state is GateState.MISSING
    assert evaluate_pd_ch2_044_freshness_predicate(
        _DIG_A, _DIG_A, 1_000, evidence_recorded_at=-1, authority="QUALIFIED_EVALUATOR"
    ).state is GateState.MISSING
    assert evaluate_pd_ch2_044_freshness_predicate(
        _DIG_A, _DIG_A, 1_000, evidence_recorded_at=999, authority="QUALIFIED_EVALUATOR"
    ).state is GateState.SATISFIED

    # PD-CH2-032: missing authority -> MISSING; unknown write set -> BLOCKED_ON_HUMAN
    assert evaluate_pd_ch2_032_write_set_overlap([{"task_id": "t1", "declared_write_set": ["a.py"]}], authority=None).state is GateState.MISSING
    assert evaluate_pd_ch2_032_write_set_overlap(
        [{"task_id": "t1", "declared_write_set": None}], authority="QUALIFIED_EVALUATOR"
    ).state is GateState.BLOCKED_ON_HUMAN


# ---------------------------------------------------------------------------
# F4: DEFINITION-CONFORMANCE-25.csv completeness check
# ---------------------------------------------------------------------------
def test_f4_definition_conformance_csv_complete() -> None:
    path = _ROOT / "docs" / "block6" / "DEFINITION-CONFORMANCE-25.csv"
    with path.open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 25
    assert all(r["clause_mapping"].strip() for r in rows)
    by_id = {r["must_id"]: r for r in rows}
    assert by_id["PD-CH2-014"]["status"] == "GAP_DEBT_22"
    assert "DEBT-22" in by_id["PD-CH2-014"]["clause_mapping"]
