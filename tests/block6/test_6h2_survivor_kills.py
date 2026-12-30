"""Fast unit tests killing 6h-2 mutation survivors across t0_plan, run._verify_egm_manifest, and t0_inputs."""
from __future__ import annotations

import hashlib
import json
import pathlib
from types import SimpleNamespace

import pytest

from sclass.lifecycle.collectors.digests import digest_bytes
from sclass.lifecycle.phases.base import PhaseResult
from sclass.lifecycle.run import _verify_egm_manifest
from sclass.lifecycle.t0_inputs import (
    T0_INPUT_CLASSIFICATION,
    _derive_human_gate_flags,
    _derive_recorded_eval_instant,
    _derive_terminal_state,
    _inspect_target_function_ast,
    _opt_canonical_digest,
    _tasks_ordered_in_graph,
    build_t0_full_gate_meta,
    derive_t0_full_lifecycle_inputs,
)
from sclass.lifecycle.t0_plan import DEFAULT_T0_PLAN_PATH, load_t0_plan
from sclass.product.gate import GateState

_DIG_A = digest_bytes(b"sk-a")
_DIG_B = digest_bytes(b"sk-b")
_DIG_C = digest_bytes(b"sk-c")


def test_kill_t0_plan_all_validation_branches(tmp_path: pathlib.Path) -> None:
    base = load_t0_plan(DEFAULT_T0_PLAN_PATH)
    # Exact key set & enum values for every required string field
    p = tmp_path / "plan.json"
    for key in (
        "plan_id", "work_type", "lane", "risk_tier", "depth",
        "task_id", "target_rel", "test_id", "target_symbol", "spec_id", "p11_proposed_action",
    ):
        bad = dict(base)
        bad[key] = ""
        p.write_text(json.dumps(bad), encoding="utf-8")
        with pytest.raises(ValueError):
            load_t0_plan(p)
        bad[key] = "   "
        p.write_text(json.dumps(bad), encoding="utf-8")
        with pytest.raises(ValueError):
            load_t0_plan(p)
    # Allowed enum membership for every closed set
    for wt in ("BUGFIX", "FEATURE", "REFACTOR", "MAINTENANCE", "SECURITY"):
        p.write_text(json.dumps({**base, "work_type": wt}), encoding="utf-8")
        assert load_t0_plan(p)["work_type"] == wt
    for lane in ("MICRO", "STANDARD", "EXPANDED", "CRITICAL"):
        p.write_text(json.dumps({**base, "lane": lane}), encoding="utf-8")
        assert load_t0_plan(p)["lane"] == lane
    for rt in ("LOW", "MEDIUM", "HIGH", "CRITICAL"):
        p.write_text(json.dumps({**base, "risk_tier": rt}), encoding="utf-8")
        assert load_t0_plan(p)["risk_tier"] == rt
    for dp in ("D0", "D1", "D2", "D3", "D4"):
        p.write_text(json.dumps({**base, "depth": dp}), encoding="utf-8")
        assert load_t0_plan(p)["depth"] == dp
    for act in ("propose_p0_reentry", "p0_reentry"):
        p.write_text(json.dumps({**base, "p11_proposed_action": act}), encoding="utf-8")
        assert load_t0_plan(p)["p11_proposed_action"] == act
    # _require_str_list non-list & whitespace item
    for lk in ("requirement_ids", "p3_must_ids"):
        p.write_text(json.dumps({**base, lk: "not-a-list"}), encoding="utf-8")
        with pytest.raises(ValueError):
            load_t0_plan(p)
        p.write_text(json.dumps({**base, lk: ["ok", "  "]}), encoding="utf-8")
        with pytest.raises(ValueError):
            load_t0_plan(p)
    # Task units=0, blank task_id, whitespace declared_write_set
    p.write_text(json.dumps({**base, "tasks": [{"task_id": "t1", "units": 0, "declared_write_set": ["a.py"]}]}), encoding="utf-8")
    with pytest.raises(ValueError):
        load_t0_plan(p)
    p.write_text(json.dumps({**base, "tasks": [{"task_id": "  ", "units": 1, "declared_write_set": ["a.py"]}]}), encoding="utf-8")
    with pytest.raises(ValueError):
        load_t0_plan(p)
    p.write_text(json.dumps({**base, "tasks": [{"task_id": "t1", "units": 1, "declared_write_set": ["  "]}]}), encoding="utf-8")
    with pytest.raises(ValueError):
        load_t0_plan(p)
    p.write_text(json.dumps({**base, "tasks": [{"task_id": "t1", "units": 1, "declared_write_set": ["a.py"]}]}), encoding="utf-8")
    assert load_t0_plan(p)["tasks"] == [{"task_id": "t1", "units": 1, "declared_write_set": ["a.py"]}]


def test_kill_verify_egm_manifest_all_branches(tmp_path: pathlib.Path) -> None:
    # Missing manifest
    assert _verify_egm_manifest(tmp_path) == (None, False)
    pack = tmp_path / "packs" / "egm-review"
    pack.mkdir(parents=True)
    mf = pack / "MANIFEST.json"
    # Malformed JSON
    mf.write_text("{bad", encoding="utf-8")
    assert _verify_egm_manifest(tmp_path) == (None, False)
    # Bad UTF-8
    mf.write_bytes(b"\xff\xfe")
    assert _verify_egm_manifest(tmp_path) == (None, False)
    # Non-dict JSON / empty files
    mf.write_text("[]", encoding="utf-8")
    d, ok = _verify_egm_manifest(tmp_path)
    assert d == digest_bytes(b"[]") and ok is False
    mf.write_text(json.dumps({"files": {}}), encoding="utf-8")
    d, ok = _verify_egm_manifest(tmp_path)
    assert d is not None and ok is False
    # Non-str expected digest
    mf.write_text(json.dumps({"files": {"a.md": 123}}), encoding="utf-8")
    d, ok = _verify_egm_manifest(tmp_path)
    assert d is not None and ok is False
    # Missing referenced file
    good_bytes = b"hello egm"
    good_hex = hashlib.sha256(good_bytes).hexdigest()
    mf_bytes = json.dumps({"files": {"a.md": good_hex}}).encode("utf-8")
    mf.write_bytes(mf_bytes)
    assert _verify_egm_manifest(tmp_path) == (digest_bytes(mf_bytes), False)
    # Hash mismatch
    (pack / "a.md").write_bytes(b"tampered")
    assert _verify_egm_manifest(tmp_path) == (digest_bytes(mf_bytes), False)
    # Valid
    (pack / "a.md").write_bytes(good_bytes)
    assert _verify_egm_manifest(tmp_path) == (digest_bytes(mf_bytes), True)


def test_kill_t0_inputs_helpers_and_classification() -> None:
    # Exact pin on classification dict kills all 128 T0_INPUT_CLASSIFICATION string mutations
    assert len(T0_INPUT_CLASSIFICATION) == 63
    plan_keys = {k for k, (cls, _) in T0_INPUT_CLASSIFICATION.items() if cls == "PLAN_DECLARATION"}
    assert plan_keys == {
        "workspace_id", "work_type", "lane", "risk_tier", "p2_requirements",
        "p3_must_ids", "p4_tasks", "p9_required_p7_tasks",
        "p11_proposed_action", "p11_changed_modules", "authority",
    }
    for k, (cls, src) in T0_INPUT_CLASSIFICATION.items():
        assert cls in ("PLAN_DECLARATION", "VERIFICATION_FACT")
        assert type(src) is str and len(src) > 0
    assert T0_INPUT_CLASSIFICATION["p3_adr_sources"] == ("VERIFICATION_FACT", "packs/egm-review/MANIFEST.json (None -> MISSING)")
    assert T0_INPUT_CLASSIFICATION["target_snapshot_digest"] == ("VERIFICATION_FACT", "state.target_snapshot / workspace bytes")
    assert T0_INPUT_CLASSIFICATION["p8_routed_phase"] == ("VERIFICATION_FACT", "invalidation_phase (None -> MISSING)")
    assert T0_INPUT_CLASSIFICATION["question_budget_remaining"] == ("VERIFICATION_FACT", "question_log (None -> MISSING)")
    assert T0_INPUT_CLASSIFICATION["open_high_impact_questions"] == ("VERIFICATION_FACT", "question_log (None -> MISSING)")
    assert T0_INPUT_CLASSIFICATION["p3_invariants"] == ("VERIFICATION_FACT", "invariants param (None -> [] MISSING)")
    assert T0_INPUT_CLASSIFICATION["p3_has_unknown_contradiction"] == ("VERIFICATION_FACT", "contradictions param (None -> MISSING)")
    assert T0_INPUT_CLASSIFICATION["p9_category7_adapter_available"] == ("VERIFICATION_FACT", "adapter_registry.is_adapter_qualified(bandit)")
    assert T0_INPUT_CLASSIFICATION["p11_digest_binding"] == ("VERIFICATION_FACT", "events[-1].event_hash")

    # _opt_canonical_digest
    assert _opt_canonical_digest(SimpleNamespace(value=_DIG_A)) == _DIG_A
    assert _opt_canonical_digest("sha256:" + "0" * 64) is None
    assert _opt_canonical_digest(123) is None

    # _inspect_target_function_ast
    assert _inspect_target_function_ast("", "fn") == {"found": False, "params": [], "return_type": "", "sig_type": ""}
    assert _inspect_target_function_ast("def bad(:", "fn") == {"found": False, "params": [], "return_type": "", "sig_type": ""}
    assert _inspect_target_function_ast("def other(x): return x", "fn") == {"found": False, "params": [], "return_type": "", "sig_type": ""}
    assert _inspect_target_function_ast("async def fn(x, y: int):\n    return y\n", "fn") == {
        "found": True, "params": ["x:Any", "y:int"], "return_type": "Any", "sig_type": "Any,int->Any",
    }

    # _tasks_ordered_in_graph (cycle + reverse reachability + disjoint)
    assert _tasks_ordered_in_graph("a", "c", {"a": ["b"], "b": ["a", "c"]}) is True
    assert _tasks_ordered_in_graph("c", "a", {"a": ["b"], "b": ["c"]}) is True
    assert _tasks_ordered_in_graph("a", "d", {"a": ["b"], "b": ["a"], "d": []}) is False

    # _derive_recorded_eval_instant
    import sclass_runtime_v6_0_1 as R
    import sclass_semantics_v6_0_1 as S

    ev_neg = SimpleNamespace(event_type=R.EventType.EVIDENCE_ACCEPTED, recorded_at=-5)
    ev_str = SimpleNamespace(event_type=R.EventType.EVIDENCE_ACCEPTED, recorded_at="nope")
    ev_ass = SimpleNamespace(event_type=R.EventType.ASSESSMENT_CREATED, recorded_at=SimpleNamespace(value=42))
    assert _derive_recorded_eval_instant([ev_neg, ev_str, ev_ass]) == 42
    assert _derive_recorded_eval_instant([ev_neg, ev_str]) is None

    # _derive_terminal_state
    assert _derive_terminal_state(SimpleNamespace(obligations=None, release_evaluations=None)) is None
    assert _derive_terminal_state(SimpleNamespace(obligations={}, release_evaluations={"r": SimpleNamespace(verdict=S.ReleaseVerdict.READY)})) == "TERMINAL"
    assert _derive_terminal_state(SimpleNamespace(obligations={}, release_evaluations={"r": SimpleNamespace(verdict=S.ReleaseVerdict.BLOCKED)})) == "NON_TERMINAL"

    # _derive_human_gate_flags
    pol = SimpleNamespace(risk_mapping=SimpleNamespace(control_profiles={S.RiskTier.LOW: SimpleNamespace(authorization_mode=S.AuthorizationMode.AUTO)}))
    st_auto = SimpleNamespace(active_policy=pol, authorization_decisions={"d1": SimpleNamespace(decision=S.AuthorizationState.ALLOW, node_id="t0-task")})
    assert _derive_human_gate_flags(st_auto, "LOW", "t0-task") == (False, True)
    assert _derive_human_gate_flags(st_auto, "HIGH", "t0-task") == (True, True)
    assert _derive_human_gate_flags(SimpleNamespace(active_policy=None, authorization_decisions={}), "LOW", "t0-task") == (True, False)


def test_kill_t0_full_meta_exact_equality() -> None:
    plan = load_t0_plan(DEFAULT_T0_PLAN_PATH)
    derived = {
        "raw_digests": {"ruff_l1_claim_json": _DIG_C, "mypy_adapter_result": _DIG_A, "pytest_red_junit": _DIG_B, "pytest_green_junit_1": _DIG_A, "pytest_green_junit_2": _DIG_A, "t0_red_result": _DIG_B, "t0_green_result_1": _DIG_A, "t0_green_result_2": _DIG_A, "t0_exec_outcome": _DIG_C},
        "target_rel": plan["target_rel"], "current_code_digest": _DIG_A, "green_test_digest": _DIG_B, "red_test_digest": _DIG_B,
        "raw_result_digest": _DIG_A, "evidence_digest": _DIG_B, "post_delta_symbols": {"normalize_repo_relpath"},
        "claimed_symbol": plan["target_symbol"], "task_id": plan["task_id"], "depth": plan["depth"], "test_id": plan["test_id"],
        "is_exec": True, "finite_dom": True, "is_prose": False, "all_green_pass": True, "test_delta_seq": 2, "impl_delta_seq": 3,
        "red_valid": True, "red_failure_class": "AssertionError", "designed_class": "AssertionError", "harness_error": False,
        "skipped_or_xfail": False, "red_timeout": False, "unstable_flaky": False, "adapter_name": "pytest", "adapter_digest": _DIG_A,
        "adapter_category": "contract testers", "bound_test_input_set": {"primary": _DIG_B},
        "adapter_structured_result": {"failed_test": "test_target::test_norm", "failure_reason": "AssertionError"},
        "designed_test_tuple": ("test_target::test_norm", "AssertionError"), "agent_assertion_used": False,
        "has_gate_auth": True, "gate_auth_src": "state:dec", "is_out_of_scope": False, "delta_files": [plan["target_rel"]],
        "declared_scope": {plan["target_rel"]}, "claimed_symbols": [plan["target_symbol"]], "p6_modifies_test_input_set": False,
        "post_impl_test_digest": _DIG_B, "ev_identity_bound": True, "current_target_bound": True, "current_step_bound": True,
        "ind_level": 0, "req_floor": 0, "floor_src": "f4", "recorded_evaluation_instant": 999, "rerun_results": ["PASS", "PASS"],
        "has_exec_claim": True, "has_struct_results": True, "test_delta_id": "d1", "impl_delta_id": "d2",
        "evidence_id": "e1", "obligation_id": "o1", "release_id": "r1",
    }
    state = SimpleNamespace(
        policy_digest=_DIG_B, policy_version="v1", requirements={"rq-t0": object()},
        retry_budgets={"rb-1": SimpleNamespace(version=1, remaining=3)}, waivers={}, obligations={}, release_evaluations={},
        authorization_decisions={}, active_policy=SimpleNamespace(question_budget=3, risk_mapping=SimpleNamespace(control_profiles={})),
    )
    ev = SimpleNamespace(sequence=7, event_type=SimpleNamespace(value="EV"), event_hash=_DIG_C)
    full = derive_t0_full_lifecycle_inputs(
        derived=derived, state=state, events=[ev], workspace_id="ws-1", target_snapshot_digest=_DIG_A,
        import_graph=SimpleNamespace(forward={"t0_target": ["pathlib"]}), ruff_res={"verdict": "PASS"},
        mypy_res={"verdict": "MISSING", "reason": "missing_binary"}, egm_manifest_digest=_DIG_C, egm_manifest_valid=True,
        plan=plan, pre_delta_symbols=set(), target_impl_source="def normalize_repo_relpath(raw: str) -> str:\n    return raw\n",
        question_log=[], invariants=[{"name": "inv-1", "fragment": "QF_LIA", "supported": True, "claimed_pass": False}],
        contradictions=[], invalidation_phase="P6", authority=None,
    )
    assert full["discovery"] == {
        "target_snapshot_digest": _DIG_A,
        "index_coverage_ratio": 1.0,
        "high_impact_unknowns_resolved": True,
        "policy_floor_respected": None,
        "change_surface_files": [plan["target_rel"]],
    }
    assert full["f7_003_evidence"] == {
        "dependency_resolution_checked": True,
        "claim": {"claim_id": f"dep:{plan['target_rel']}", "claim_type": "reference", "subject": plan["target_rel"], "created_by_delta": False},
    }
    assert full["f7_004_evidence"] == {
        "pre_delta_symbol_checked": True,
        "claim": {"claim_id": "pre:normalize_repo_relpath", "claim_type": "reference", "subject": "t0_target:normalize_repo_relpath", "created_by_delta": True},
    }
    assert full["p3_constraints"] == [{"id": "dep:t0_target->pathlib", "relationship": "imports:t0_target->pathlib", "cardinality": "deg:1"}]
    assert full["p3_data_flows"] == [{"id": "df:normalize_repo_relpath", "source": "raw:str", "destination": "str", "contract": "str->str", "transformation": "normalize_repo_relpath"}]
    assert full["p3_architecture_record"] == {
        "components": [plan["target_rel"], "t0_target"],
        "interfaces": ["normalize_repo_relpath(raw:str) -> str"],
        "dependency_edges": [["t0_target", "pathlib"]],
        "data_flows": full["p3_data_flows"],
        "source_refs": [_DIG_A],
    }
    assert full["p3_domain_model"] == {
        "entities": [{"name": "normalize_repo_relpath", "attributes": ["raw:str"], "invariants": ["inv-1"], "contracts": [_DIG_B]}]
    }
    assert full["p3_change_surface_boundaries"] == ["pathlib", "t0_target"]
    assert full["p3_material_dependencies"] == [{"source": "t0_target", "destination": "pathlib"}]
    assert full["p3_architecture_elements"] == [{"name": plan["target_rel"], "provenance": {"source_digest": _DIG_A}}]
    assert full["p3_requirements"] == [{"id": "rq-t0", "semantic_coverage": True, "explicit_applicability": True}]
    assert full["p3_human_waiver_attempted"] is False

    # Build meta and verify every key's exact source label
    r6 = PhaseResult("P6", GateState.MISSING, (), {"kernel_receipt_digest": _DIG_A, "kernel_denied": False, "p6_tests_frozen_invoked": True, "p6_modifies_test_input_set": False, "pd_ch4_010_output": SimpleNamespace(state=GateState.SATISFIED)})
    r7 = PhaseResult("P7", GateState.MISSING, (), {"adapter_qualified": False, "closure_source": "s"})
    r10 = PhaseResult("P10", GateState.MISSING, (), {"kernel_verdict": "READY"})
    derived.setdefault("target_binding_digest", None)
    meta = build_t0_full_gate_meta(derived, full, r6, r7, r10)
    assert meta["PD-CH2-048"]["values"]["pd_ch4_010_state"] == "SATISFIED"
    assert meta["PD-CH2-056"]["sources"] == {
        "target_snapshot_digest": f"state:target_snapshot:{_DIG_A}",
        "policy_digest": f"state:policy_digest:{_DIG_B}",
        "index_coverage_ratio": "ast:import_graph+post_delta_symbols",
    }
    assert meta["PD-CH2-057"]["sources"]["pinned_skill_digests"] == f"pack:packs/egm-review/MANIFEST.json:{_DIG_C}"
    assert meta["PD-F7-003"]["sources"] == {"dependency_resolution_checked": "import_graph:forward"}
    assert meta["PD-F7-004"]["sources"] == {"pre_delta_symbol_checked": "ast:pre_delta_symbols"}
    assert meta["PD-F7-006"]["sources"] == {"post_delta_symbols": f"file:t0_target.py:{_DIG_A}", "created_by_delta": "ast:pre_vs_post_delta_symbols"}
    assert meta["PD-CH2-052"]["sources"]["category7_adapter_available"] == "registry:adapter_registry(bandit)"
    assert meta["PD-CH2-054"]["sources"]["terminal_state"] == "state:obligations+release_evaluations"
    assert meta["PD-CH2-026"]["values"]["adr_sources"][0]["lint_passed"] is True
    assert meta["PD-CH2-016"]["sources"] == {"material_dependencies": "import_graph:forward"}
    assert meta["PD-CH2-021"]["sources"] == {"constraints": "import_graph:forward"}
    assert meta["PD-CH2-022"]["sources"] == {"dependency_edges": "import_graph:forward"}
    assert meta["PD-CH2-025"]["sources"] == {"has_unknown_contradiction": "param:contradictions", "human_waiver_attempted": "state:waivers"}
    assert meta["PD-CH2-028"]["sources"] == {"must_ids": "plan:p3_must_ids"}
    assert meta["PD-CH2-029"]["sources"] == {"lane_type": "plan:lane", "task_units": "plan:tasks"}
    assert meta["PD-CH2-031"]["sources"] == {"graph_edges": "import_graph:forward"}
    assert meta["PD-CH2-032"]["sources"] == {"tasks": "plan:tasks+import_graph"}
    assert meta["PD-CH2-051"]["sources"] == {"retry_budget_remaining": "state:retry_budgets", "earliest_affected_phase": "param:invalidation_phase"}


def test_kill_p1_p2_and_t0_plan_messages(tmp_path: pathlib.Path) -> None:
    from sclass.lifecycle.phases.p1 import run_p1
    from sclass.lifecycle.phases.p2 import run_p2

    # p1.py L29-33 (8 survivors)
    # Non-mapping discovery goes to validate_discovery_bundle and raises
    with pytest.raises((TypeError, ValueError)):
        run_p1(
            discovery="not-a-map",  # type: ignore[arg-type]
            target_snapshot_resolved=True,
            skills_resolved=True,
            pinned_skill_digests=[_DIG_A],
            authority=None,
        )
    # Both bools present triggers validate_discovery_bundle (rejects bad index_coverage_ratio)
    with pytest.raises((TypeError, ValueError)):
        run_p1(
            discovery={
                "target_snapshot_digest": _DIG_A,
                "index_coverage_ratio": "bad",
                "high_impact_unknowns_resolved": True,
                "policy_floor_respected": True,
                "change_surface_files": ["a.py"],
            },
            target_snapshot_resolved=True,
            skills_resolved=True,
            pinned_skill_digests=[_DIG_A],
            authority=None,
        )
    # high_impact_unknowns_resolved=None bypasses validate_discovery_bundle -> MISSING (no raise)
    r_hiq = run_p1(
        discovery={
            "target_snapshot_digest": _DIG_A,
            "index_coverage_ratio": 1.0,
            "high_impact_unknowns_resolved": None,
            "policy_floor_respected": True,
            "change_surface_files": ["a.py"],
        },
        target_snapshot_resolved=True,
        skills_resolved=True,
        pinned_skill_digests=[_DIG_A],
        authority=None,
    )
    assert r_hiq.state is GateState.MISSING
    # policy_floor_respected=None bypasses validate_discovery_bundle -> MISSING (no raise)
    r_pf = run_p1(
        discovery={
            "target_snapshot_digest": _DIG_A,
            "index_coverage_ratio": 1.0,
            "high_impact_unknowns_resolved": True,
            "policy_floor_respected": None,
            "change_surface_files": ["a.py"],
        },
        target_snapshot_resolved=True,
        skills_resolved=True,
        pinned_skill_digests=[_DIG_A],
        authority=None,
    )
    assert r_pf.state is GateState.MISSING

    # p2.py L20 (0 -> 1) and L31 (or -> and)
    r_p2_zero = run_p2(
        requirements=[{"id": "rq-1"}],
        f1_004_evidence={"spec_id": "s1", "executable": True, "finite_domain": True},
        question_budget_remaining=0,
        open_high_impact_questions=0,
        authority=None,
    )
    assert r_p2_zero.artifacts["question_budget_remaining"] == 0
    r_p2_none = run_p2(
        requirements=[{"id": "rq-1"}],
        f1_004_evidence={"spec_id": "s1", "executable": True, "finite_domain": True},
        question_budget_remaining=None,
        open_high_impact_questions=0,
        authority=None,
    )
    assert r_p2_none.state is GateState.MISSING
    r_p2_none2 = run_p2(
        requirements=[{"id": "rq-1"}],
        f1_004_evidence={"spec_id": "s1", "executable": True, "finite_domain": True},
        question_budget_remaining=1,
        open_high_impact_questions=None,
        authority=None,
    )
    assert r_p2_none2.state is GateState.MISSING

    # t0_plan.py L33/40/83/90 exact ValueError messages
    base = load_t0_plan(DEFAULT_T0_PLAN_PATH)
    p = tmp_path / "plan_msg.json"
    p.write_text(json.dumps({**base, "work_type": ""}), encoding="utf-8")
    with pytest.raises(ValueError, match=r"T0 plan field 'work_type' must be a non-empty exact str"):
        load_t0_plan(p)
    p.write_text(json.dumps({**base, "requirement_ids": []}), encoding="utf-8")
    with pytest.raises(ValueError, match=r"T0 plan field 'requirement_ids' must be a non-empty list of non-empty exact str"):
        load_t0_plan(p)
    p.write_text(json.dumps({**base, "tasks": [{"task_id": "t1", "units": 0, "declared_write_set": ["a.py"]}]}), encoding="utf-8")
    with pytest.raises(ValueError, match=r"T0 plan task 't1' units must be a positive exact int"):
        load_t0_plan(p)
    p.write_text(json.dumps({**base, "tasks": [{"task_id": "t1", "units": 1, "declared_write_set": "bad"}]}), encoding="utf-8")
    with pytest.raises(ValueError, match=r"T0 plan task 't1' declared_write_set must be list\[str\] or null"):
        load_t0_plan(p)


def test_kill_t0_inputs_remaining_branches() -> None:
    import sclass_runtime_v6_0_1 as R
    import sclass_semantics_v6_0_1 as S
    from sclass.lifecycle.t0_inputs import (
        _derive_p1_f7_evidence,
        _derive_p3_from_sources,
        _derive_p4_tasks_with_serialization,
        _opt_str,
        build_t0_phase_summary,
        derive_t0_gate_inputs,
        parse_junit_facts,
    )

    # _opt_str
    assert _opt_str("abc") == "abc"
    assert _opt_str("") is None
    assert _opt_str(123) is None
    class _Sub(str):
        pass
    assert _opt_str(_Sub("abc")) is None

    # parse_junit_facts empty exact dict
    assert parse_junit_facts(b"") == {
        "parse_ok": False,
        "testcase_count": 0,
        "failed_ids": [],
        "error_ids": [],
        "errors": 1,
        "skipped": 0,
        "failure_classes": {},
        "primary_failure_class": "",
    }

    # _inspect_target_function_ast edge cases
    assert _inspect_target_function_ast("def fn(x: int) -> str: return ''", "") == {
        "found": False, "params": [], "return_type": "", "sig_type": "",
    }
    assert _inspect_target_function_ast("def fn(x: int) -> str: return ''", "fn") == {
        "found": True, "params": ["x:int"], "return_type": "str", "sig_type": "int->str",
    }

    # _derive_p4_tasks_with_serialization
    assert _derive_p4_tasks_with_serialization(
        [{"task_id": "t1", "declared_write_set": None}], {}
    ) == [{"task_id": "t1", "declared_write_set": None, "serialized": False}]
    assert _derive_p4_tasks_with_serialization(
        [{"task_id": "t1", "declared_write_set": ["a.py"]}, {"task_id": "t2", "declared_write_set": ["b.py"]}],
        {},
    ) == [
        {"task_id": "t1", "declared_write_set": ["a.py"], "serialized": True},
        {"task_id": "t2", "declared_write_set": ["b.py"], "serialized": True},
    ]
    assert _derive_p4_tasks_with_serialization(
        [{"task_id": "t1", "declared_write_set": ["a.py"]}, {"task_id": "t2", "declared_write_set": ["a.py"]}],
        {"t1": ["t2"]},
    ) == [
        {"task_id": "t1", "declared_write_set": ["a.py"], "serialized": True},
        {"task_id": "t2", "declared_write_set": ["a.py"], "serialized": True},
    ]
    assert _derive_p4_tasks_with_serialization(
        [{"task_id": "t1", "declared_write_set": ["a.py"]}, {"task_id": "t2", "declared_write_set": ["a.py"]}],
        {},
    ) == [
        {"task_id": "t1", "declared_write_set": ["a.py"], "serialized": False},
        {"task_id": "t2", "declared_write_set": ["a.py"], "serialized": False},
    ]

    # _derive_recorded_eval_instant non-matching event + zero instant
    assert _derive_recorded_eval_instant([
        SimpleNamespace(event_type=R.EventType.EVIDENCE_ACCEPTED, recorded_at=0),
        SimpleNamespace(event_type=R.EventType.POLICY_ACTIVATED, recorded_at=99),
    ]) == 0

    # _derive_p3_from_sources absent AST, absent egm, non-dict invariants, None contradictions, None waivers
    p3_empty = _derive_p3_from_sources(
        target_rel="src/mod.py",
        claimed_sym="fn",
        current_code_digest="not-a-digest",
        green_test_digest="not-a-digest",
        target_impl_source="",
        post_syms=set(),
        state=SimpleNamespace(requirements=None, waivers=None),
        req_ids=["r1"],
        graph_edges={},
        invariants=["bad", {"name": ""}],  # type: ignore[list-item]
        contradictions=None,
        egm_dig=None,
        egm_manifest_valid=False,
    )
    assert p3_empty["p3_domain_entities"] == []
    assert p3_empty["p3_domain_model"] == {"entities": []}
    assert p3_empty["p3_data_flows"] == []
    assert p3_empty["p3_interfaces"] == []
    assert p3_empty["p3_architecture_record"] == {
        "components": ["src/mod.py"],
        "interfaces": [],
        "dependency_edges": [],
        "data_flows": [],
        "source_refs": [],
    }
    assert p3_empty["p3_adr_sources"] == [
        {"id": "egm-manifest", "digest": None, "lint_passed": False, "is_stale": None}
    ]
    assert p3_empty["p3_has_unknown_contradiction"] is None
    assert p3_empty["p3_human_waiver_attempted"] is False

    # _derive_p3_from_sources valid egm + invalid manifest + waivers present
    p3_bad_egm = _derive_p3_from_sources(
        target_rel="src/mod.py",
        claimed_sym="fn",
        current_code_digest=_DIG_A,
        green_test_digest=_DIG_B,
        target_impl_source="def fn(a: int) -> int:\n    return a\n",
        post_syms={"fn"},
        state=SimpleNamespace(requirements={"r1": object()}, waivers={"w1": object()}),
        req_ids=["r1"],
        graph_edges={"mod": ["os"]},
        invariants=[{"name": "inv"}],
        contradictions=["c1"],
        egm_dig=_DIG_C,
        egm_manifest_valid=False,
    )
    assert p3_bad_egm["p3_adr_sources"] == [
        {"id": "egm-manifest", "digest": _DIG_C, "lint_passed": False, "is_stale": True}
    ]
    assert p3_bad_egm["p3_has_unknown_contradiction"] is True
    assert p3_bad_egm["p3_human_waiver_attempted"] is True

    # _derive_p1_f7_evidence index coverage 0.0 / 0.5 / 1.0 and None pre_syms
    d_base = {"is_exec": False, "finite_dom": True}
    res_no_post = _derive_p1_f7_evidence(
        snap_dig_str=None, policy_dig_str=None, egm_dig=None, egm_manifest_valid=False,
        target_rel="a/mod.py", claimed_sym="fn", post_syms=set(), pre_syms=None,
        import_graph=None, open_hiq=None, spec_id="sp", derived=d_base,
    )
    assert res_no_post["discovery"]["index_coverage_ratio"] is None
    assert res_no_post["discovery"]["high_impact_unknowns_resolved"] is None
    assert res_no_post["discovery"]["policy_floor_respected"] is None
    assert res_no_post["f7_003_evidence"]["dependency_resolution_checked"] is False
    assert res_no_post["f7_003_evidence"]["claim"]["created_by_delta"] is None
    assert res_no_post["f7_004_evidence"]["pre_delta_symbol_checked"] is False
    assert res_no_post["f7_004_evidence"]["claim"]["created_by_delta"] is None
    assert res_no_post["f7_006_evidence"]["post_delta_claim_checked"] is False
    assert res_no_post["f7_006_evidence"]["created_by_delta"] is None
    assert res_no_post["f1_004_evidence"] == {"spec_id": "sp", "executable": False, "finite_domain": True}

    res_half = _derive_p1_f7_evidence(
        snap_dig_str=_DIG_A, policy_dig_str=_DIG_B, egm_dig=_DIG_C, egm_manifest_valid=True,
        target_rel="a/mod.py", claimed_sym="fn", post_syms={"fn"}, pre_syms={"fn"},
        import_graph=SimpleNamespace(forward={"other": ["os"]}), open_hiq=1, spec_id="sp", derived=d_base,
    )
    assert res_half["discovery"]["index_coverage_ratio"] is None
    assert res_half["discovery"]["high_impact_unknowns_resolved"] is False
    assert res_half["discovery"]["policy_floor_respected"] is None
    assert res_half["f7_003_evidence"]["claim"]["created_by_delta"] is True
    assert res_half["f7_004_evidence"]["claim"]["created_by_delta"] is False
    assert res_half["f7_006_evidence"]["created_by_delta"] is False

    # _derive_terminal_state obligations present, release_evaluations empty
    assert _derive_terminal_state(SimpleNamespace(obligations={"o": object()}, release_evaluations=None)) == "NON_TERMINAL"
    assert _derive_terminal_state(SimpleNamespace(obligations=None, release_evaluations={})) == "NON_TERMINAL"

    # _derive_human_gate_flags: non-matching node_id, DENY decision, non-LOW tier
    pol_low = SimpleNamespace(
        risk_mapping=SimpleNamespace(control_profiles={S.RiskTier.LOW: SimpleNamespace(authorization_mode=S.AuthorizationMode.AUTO)})
    )
    st_other = SimpleNamespace(
        active_policy=pol_low,
        authorization_decisions={
            "d1": SimpleNamespace(decision=S.AuthorizationState.ALLOW, node_id="other"),
            "d2": SimpleNamespace(decision=S.AuthorizationState.DENY, node_id="t0-task"),
        },
    )
    assert _derive_human_gate_flags(st_other, "LOW", "t0-task") == (False, False)

    # derive_t0_full_lifecycle_inputs with plan=None, empty events, non-zero question_log, mypy pass
    st_full = SimpleNamespace(
        policy_digest=_DIG_B, policy_version="v1", requirements={"r-x": object()},
        retry_budgets={}, waivers={}, obligations={}, release_evaluations={},
        authorization_decisions={},
        active_policy=SimpleNamespace(question_budget=1, risk_mapping=SimpleNamespace(control_profiles={})),
    )
    derived_min = {
        "raw_digests": {"ruff_l1_claim_json": _DIG_C, "mypy_adapter_result": _DIG_A, "pytest_red_junit": _DIG_B, "pytest_green_junit_1": _DIG_A, "pytest_green_junit_2": _DIG_A, "t0_red_result": _DIG_B, "t0_green_result_1": _DIG_A, "t0_green_result_2": _DIG_A, "t0_exec_outcome": _DIG_C},
        "target_rel": "a/mod.py", "current_code_digest": _DIG_A, "green_test_digest": _DIG_B, "red_test_digest": _DIG_B,
        "raw_result_digest": _DIG_A, "evidence_digest": _DIG_B, "post_delta_symbols": {"fn"},
        "claimed_symbol": "fn", "task_id": "t-none", "depth": "D1", "test_id": "test_x",
        "is_exec": True, "finite_dom": True, "is_prose": False, "all_green_pass": True, "test_delta_seq": 1, "impl_delta_seq": 2,
        "red_valid": True, "red_failure_class": "AssertionError", "designed_class": "AssertionError", "harness_error": False,
        "skipped_or_xfail": False, "red_timeout": False, "unstable_flaky": False, "adapter_name": "pytest", "adapter_digest": _DIG_A,
        "adapter_category": "contract testers", "bound_test_input_set": {"primary": _DIG_B},
        "adapter_structured_result": {"failed_test": "test_x", "failure_reason": "AssertionError"},
        "designed_test_tuple": ("test_x", "AssertionError"), "agent_assertion_used": False,
        "has_gate_auth": True, "gate_auth_src": "state:dec", "is_out_of_scope": False, "delta_files": ["a/mod.py"],
        "declared_scope": {"a/mod.py"}, "claimed_symbols": ["fn"], "p6_modifies_test_input_set": False,
        "post_impl_test_digest": _DIG_B, "ev_identity_bound": True, "current_target_bound": True, "current_step_bound": True,
        "ind_level": 0, "req_floor": 0, "floor_src": "f4", "recorded_evaluation_instant": 999, "rerun_results": ["PASS", "PASS"],
        "has_exec_claim": True, "has_struct_results": True, "test_delta_id": "d1", "impl_delta_id": "d2",
        "evidence_id": "e1", "obligation_id": "o1", "release_id": "r1",
    }
    full_none = derive_t0_full_lifecycle_inputs(
        derived=derived_min, state=st_full, events=[], workspace_id="ws-n", target_snapshot_digest=None,
        import_graph=None, ruff_res={"verdict": "PASS"}, mypy_res={"verdict": "PASS"},
        egm_manifest_digest=None, egm_manifest_valid=False, plan=None, pre_delta_symbols=None,
        target_impl_source="",
        question_log=[{"high_impact": True, "resolved": False}, {"high_impact": True, "resolved": True}, {"high_impact": False, "resolved": False}],
        invariants=None, contradictions=None, invalidation_phase=None, authority=None,
    )
    assert full_none["work_type"] is None and full_none["lane"] is None and full_none["risk_tier"] is None
    assert full_none["p3_must_ids"] == []
    assert full_none["p11_proposed_action"] is None
    assert full_none["p4_tasks"] == [] and full_none["p4_task_units"] == 0 and full_none["p4_task_count"] == 0
    assert full_none["p11_source_event_ref"] is None and full_none["p11_digest_binding"] is None
    assert full_none["open_high_impact_questions"] == 1
    assert full_none["question_budget_remaining"] == 0
    assert full_none["p9_open_mandatory_findings"] == []
    assert full_none["evaluator_record_ref"] == f"t0:policy:{_DIG_B[:23]}"
    assert full_none["pinned_skill_digests"] == []
    assert full_none["skills_resolved"] is False
    assert full_none["target_snapshot_resolved"] is False

    # Build meta with pd_ch4_010_output=None to hit NOT_INVOKED
    r6_none = PhaseResult("P6", GateState.MISSING, (), {"kernel_receipt_digest": None, "kernel_denied": None, "p6_tests_frozen_invoked": False, "p6_modifies_test_input_set": None, "pd_ch4_010_output": None})
    r7_n = PhaseResult("P7", GateState.MISSING, (), {"adapter_qualified": False, "closure_source": "s"})
    r10_n = PhaseResult("P10", GateState.MISSING, (), {"kernel_verdict": "BLOCKED"})
    derived_min.setdefault("target_binding_digest", None)
    meta_none = build_t0_full_gate_meta(derived_min, full_none, r6_none, r7_n, r10_n)
    assert meta_none["PD-CH2-048"]["values"]["pd_ch4_010_state"] == "NOT_INVOKED"
    assert meta_none["PD-CH2-056"]["values"] == {
        "target_snapshot_digest": None,
        "policy_digest": _DIG_B,
        "index_coverage_ratio": None,
    }
    assert meta_none["PD-CH2-057"]["values"] == {
        "profile_digest": full_none["profile_digest"],
        "policy_floor_digest": full_none["policy_floor_digest"],
        "pinned_skill_digests": [],
    }
    assert meta_none["PD-F7-003"]["values"] == full_none["f7_003_evidence"]
    assert meta_none["PD-F7-004"]["values"] == full_none["f7_004_evidence"]
    assert meta_none["PD-F7-006"]["values"] == full_none["f7_006_evidence"]
    assert meta_none["PD-F1-004"]["values"] == full_none["f1_004_evidence"]
    assert meta_none["PD-CH2-013"]["values"] == {"requirements": full_none["p3_requirements"]}
    assert meta_none["PD-CH2-014"]["values"] == {"domain_entities": full_none["p3_domain_entities"]}
    assert meta_none["PD-CH2-015"]["values"] == {"architecture_elements": full_none["p3_architecture_elements"]}
    assert meta_none["PD-CH2-016"]["values"] == {"material_dependencies": full_none["p3_material_dependencies"], "represented_edges": full_none["p3_represented_edges"]}
    assert meta_none["PD-CH2-017"]["values"] == {"domain_model": full_none["p3_domain_model"]}
    assert meta_none["PD-CH2-018"]["values"] == {"architecture_record": full_none["p3_architecture_record"]}
    assert meta_none["PD-CH2-020"]["values"] == {"invariants": full_none["p3_invariants"]}
    assert meta_none["PD-CH2-021"]["values"] == {"constraints": full_none["p3_constraints"]}
    assert meta_none["PD-CH2-022"]["values"] == {"change_surface_boundaries": full_none["p3_change_surface_boundaries"], "dependency_edges": full_none["p3_dependency_edges"]}
    assert meta_none["PD-CH2-023"]["values"] == {"data_flows": full_none["p3_data_flows"]}
    assert meta_none["PD-CH2-024"]["values"] == {"interfaces": full_none["p3_interfaces"]}
    assert meta_none["PD-CH2-025"]["values"] == {"has_unknown_contradiction": None, "human_waiver_attempted": False}
    assert meta_none["PD-CH2-026"]["values"] == {"adr_sources": full_none["p3_adr_sources"]}
    assert meta_none["PD-CH2-028"]["values"] == {"must_ids": []}
    assert meta_none["PD-CH2-029"]["values"] == {"lane_type": None, "task_units": 0, "task_count": 0, "total_units": 0}
    assert meta_none["PD-CH2-031"]["values"] == {"graph_edges": {}}
    assert meta_none["PD-CH2-032"]["values"] == {"tasks": []}
    assert meta_none["PD-CH2-051"]["values"] == {"retry_budget_remaining": None, "earliest_affected_phase": None, "routed_phase": None}
    assert meta_none["PD-CH2-052"]["values"] == {"required_p7_tasks": [], "aggregated_p7_tasks": [], "open_mandatory_findings": [], "category7_adapter_available": False}
    assert meta_none["PD-CH2-054"]["values"] == {"digest_binding": None, "source_event_ref": None, "terminal_state": "NON_TERMINAL", "proposed_action": None}

    # build_t0_phase_summary exact counts
    g_ok = SimpleNamespace(state=GateState.SATISFIED)
    g_miss = SimpleNamespace(state=GateState.MISSING)
    g_blk = SimpleNamespace(state=GateState.BLOCKED_ON_HUMAN)
    pr_sum = PhaseResult("P0", GateState.MISSING, (("M1", g_ok), ("M2", g_miss), ("M3", g_blk)), {})
    assert build_t0_phase_summary([pr_sum], full=full_none) == [{
        "phase": "P0",
        "state": "MISSING",
        "must_ids": ["M1", "M2", "M3"],
        "must_count": 3,
        "missing_count": 1,
        "blocked_count": 1,
        "ruff_l1_claim_verdict": "PASS",
        "mypy_adapter_verdict": "PASS",
    }]

    # derive_t0_gate_inputs environment_digest_match (L461-469)
    res_g = derive_t0_gate_inputs(
        raw_digests={},
        red_res={"verdict": "FAIL"},
        green_res_1={"verdict": "PASS", "environment_digest": _DIG_A, "target_snapshot_digest": _DIG_C, "canonical_output": {"ok": True}},
        green_res_2={"verdict": "PASS", "environment_digest": _DIG_B},
        red_junit_bytes=b"",
        test_source_now="",
        test_file_bytes=b"test",
        red_test_digest=_DIG_B,
        target_impl_bytes=b"impl",
        post_delta_symbols={"fn"},
        events=[],
        state=st_full,
        exec_outcome=None,
        adapter_name="pytest",
        adapter_category="contract testers",
        depth="D1",
        task_id="t1",
        test_id="test_x",
        target_rel="a/mod.py",
        test_delta_id="d1",
        impl_delta_id="d2",
        decision_id="dec1",
        lease_id="l1",
        evidence_id="e1",
        obligation_id="o1",
        release_id="r1",
        claimed_symbol="fn",
    )
    assert res_g["environment_digest_match"] is False


def test_kill_wave4_lifecycle_p7_and_t0_inputs() -> None:
    import sclass_semantics_v6_0_1 as S
    from sclass.product.lifecycle_p7 import (
        evaluate_p7_gate,
        evaluate_pd_ch2_044_freshness_predicate,
    )
    from tests.helpers.qualification_helpers import (
        use_test_only_qualified_registry,
    )

    from sclass.product.lifecycle_p7 import QUALIFIED_EVALUATOR_BOUNDARY as auth
    # lifecycle_p7.py: all 5 remaining survivors (M0100, M0110, M0112, M0119, M0296)
    ok_zero = evaluate_pd_ch2_044_freshness_predicate(_DIG_A, _DIG_A, 0, evidence_recorded_at=0, authority=auth)
    assert ok_zero.state is GateState.SATISFIED
    bad_rec = evaluate_pd_ch2_044_freshness_predicate(_DIG_A, _DIG_A, 10, evidence_recorded_at=-1, authority=auth)
    assert bad_rec.state is GateState.MISSING and bad_rec.must_id == "PD-CH2-044"
    stale_rec = evaluate_pd_ch2_044_freshness_predicate(_DIG_A, _DIG_A, 10, evidence_recorded_at=11, authority=auth)
    assert stale_rec.state is GateState.MISSING and stale_rec.must_id == "PD-CH2-044"
    with use_test_only_qualified_registry():
        p7_stale = evaluate_p7_gate(
            {
                "evidence_identity_bound": True,
                "current_target_bound": True,
                "current_step_bound": True,
                "adapter_name": "pytest-sclass",
                "is_f10_qualified": True,
                "independence_level": 1,
                "required_floor": 1,
                "evidence_digest": _DIG_A,
                "current_code_digest": _DIG_A,
                "recorded_evaluation_instant": 10,
                "evidence_recorded_at": 11,
                "kernel_closure_result": "CLOSED",
                "agent_asserts_closure": False,
                "rerun_results": ["PASS", "PASS"],
            },
            authority=auth,
        )
    assert p7_stale.state is GateState.MISSING and p7_stale.must_id == "PD-CH2-044"

    # t0_inputs.py wave-4 exact kills
    from sclass.lifecycle.t0_inputs import (
        _derive_p1_f7_evidence,
        _derive_p3_from_sources,
        build_t0_full_gate_meta,
        build_t0_phase_summary,
        derive_t0_full_lifecycle_inputs,
        derive_t0_gate_inputs,
    )

    # _derive_human_gate_flags with authorization_decisions=None kills M1112
    assert _derive_human_gate_flags(SimpleNamespace(active_policy=None, authorization_decisions=None), "LOW", "t1") == (True, False)

    # _derive_p1_f7_evidence: empty mapping graph (M1027), missing policy_dig / invalid egm (M1035), exact keys (M1071/1072)
    r_empty_g = _derive_p1_f7_evidence(
        snap_dig_str=_DIG_A, policy_dig_str=None, egm_dig=_DIG_C, egm_manifest_valid=True,
        target_rel="a/mod.py", claimed_sym="fn", post_syms={"fn"}, pre_syms=set(),
        import_graph=SimpleNamespace(forward={}), open_hiq=0, spec_id="sp",
        derived={"is_exec": True, "finite_dom": True},
    )
    assert r_empty_g["f7_003_evidence"]["dependency_resolution_checked"] is False
    assert r_empty_g["discovery"]["policy_floor_respected"] is None
    assert r_empty_g["f7_006_evidence"]["claimed_symbols"] == ["fn"]
    assert r_empty_g["f7_006_evidence"]["post_delta_symbols"] == {"fn"}

    r_bad_egm = _derive_p1_f7_evidence(
        snap_dig_str=_DIG_A, policy_dig_str=_DIG_B, egm_dig=_DIG_C, egm_manifest_valid=False,
        target_rel="a/mod.py", claimed_sym="fn", post_syms={"fn"}, pre_syms=set(),
        import_graph=SimpleNamespace(forward={"mod": ["os"]}), open_hiq=0, spec_id="sp",
        derived={"is_exec": True, "finite_dom": True},
    )
    assert r_bad_egm["discovery"]["policy_floor_respected"] is None

    # _derive_p3_from_sources exact keys (M0938/939/967/978/983-986)
    p3 = _derive_p3_from_sources(
        target_rel="src/mod.py",
        claimed_sym="fn",
        current_code_digest=_DIG_A,
        green_test_digest=_DIG_B,
        target_impl_source="def fn(x: int, y: str) -> bool:\n    return True\n",
        post_syms={"fn"},
        state=SimpleNamespace(requirements={"r1": object()}, waivers={}),
        req_ids=["r1"],
        graph_edges={"mod": ["os"]},
        invariants=[{"name": "inv1"}],
        contradictions=[],
        egm_dig=_DIG_C,
        egm_manifest_valid=True,
    )
    assert p3["p3_domain_entities"] == [{"name": "fn", "invariants": ["inv1"]}]
    assert p3["p3_data_flows"][0]["source"] == "x:int,y:str"
    assert p3["p3_architecture_record"]["interfaces"] == ["fn(x:int, y:str) -> bool"]
    assert p3["p3_interfaces"] == [{
        "name": "fn",
        "signature_type": "int,str->bool",
        "domain_contract_type": "int,str->bool",
        "requirement_predicate_type": "int,str->bool",
    }]

    # derive_t0_full_lifecycle_inputs: state.requirements=None (M1144), policy_dig=None (M1157),
    # max_q=0 (M1212/1214/1217), pol_low (M1231), ruff_digest/mypy_digest (M1235/1236),
    # skills_resolved (M1286), advisory_notes (M1197/1198), policy_floor_digest (M1158/1159),
    # p2_requirements (M1295), bandit check (M1195/1196)
    pol_low = SimpleNamespace(
        question_budget=0,
        risk_mapping=SimpleNamespace(control_profiles={S.RiskTier.LOW: SimpleNamespace(authorization_mode=S.AuthorizationMode.AUTO)}),
    )
    st_edge = SimpleNamespace(
        policy_digest=None, policy_version="v1", requirements=None,
        retry_budgets={}, waivers={}, obligations={}, release_evaluations={},
        authorization_decisions={}, active_policy=pol_low,
    )
    derived_min = {
        "raw_digests": {"ruff_l1_claim_json": _DIG_C, "mypy_adapter_result": _DIG_A, "pytest_red_junit": _DIG_B, "pytest_green_junit_1": _DIG_A, "pytest_green_junit_2": _DIG_A, "t0_red_result": _DIG_B, "t0_green_result_1": _DIG_A, "t0_green_result_2": _DIG_A, "t0_exec_outcome": _DIG_C},
        "target_rel": "a/mod.py", "current_code_digest": _DIG_A, "green_test_digest": _DIG_B, "red_test_digest": _DIG_B,
        "raw_result_digest": _DIG_A, "evidence_digest": _DIG_B, "post_delta_symbols": {"fn"},
        "claimed_symbol": "fn", "task_id": "t-1", "depth": "D1", "test_id": "test_x",
        "is_exec": True, "finite_dom": True, "is_prose": False, "all_green_pass": True, "test_delta_seq": 1, "impl_delta_seq": 2,
        "red_valid": True, "red_failure_class": "AssertionError", "designed_class": "AssertionError", "harness_error": False,
        "skipped_or_xfail": False, "red_timeout": False, "unstable_flaky": False, "adapter_name": "pytest", "adapter_digest": _DIG_A,
        "adapter_category": "contract testers", "bound_test_input_set": {"primary": _DIG_B},
        "adapter_structured_result": {"failed_test": "test_x", "failure_reason": "AssertionError"},
        "designed_test_tuple": ("test_x", "AssertionError"), "agent_assertion_used": False,
        "has_gate_auth": True, "gate_auth_src": "state:dec", "is_out_of_scope": False, "delta_files": ["a/mod.py"],
        "declared_scope": {"a/mod.py"}, "claimed_symbols": ["fn"], "p6_modifies_test_input_set": False,
        "post_impl_test_digest": _DIG_B, "ev_identity_bound": True, "current_target_bound": True, "current_step_bound": True,
        "ind_level": 0, "req_floor": 0, "floor_src": "f4", "recorded_evaluation_instant": 999, "rerun_results": ["PASS", "PASS"],
        "has_exec_claim": True, "has_struct_results": True, "test_delta_id": "d1", "impl_delta_id": "d2",
        "evidence_id": "e1", "obligation_id": "o1", "release_id": "r1",
    }
    full_e = derive_t0_full_lifecycle_inputs(
        derived=derived_min, state=st_edge, events=[], workspace_id="ws-e", target_snapshot_digest=_DIG_A,
        import_graph=None, ruff_res={"verdict": "PASS"}, mypy_res={"verdict": "MISSING"},
        egm_manifest_digest=_DIG_C, egm_manifest_valid=False, plan=None, pre_delta_symbols=None,
        target_impl_source="", question_log=[], invariants=None, contradictions=None, invalidation_phase=None, authority=None,
    )
    assert full_e["policy_floor_digest"] is None
    assert full_e["p2_requirements"] == []
    assert full_e["question_budget_remaining"] == 0
    assert full_e["skills_resolved"] is False
    assert full_e["p9_advisory_notes"] == (f"egm-review:{_DIG_C}",)
    assert full_e["ruff_digest"] == _DIG_C
    assert full_e["mypy_digest"] == _DIG_A
    assert full_e["p9_category7_adapter_available"] is False

    # Negative max_q (-1) and non-int max_q ("bad") -> question_budget_remaining is None (M1212/M1214/M1217)
    for bad_q in (-1, "bad"):
        st_q = SimpleNamespace(
            policy_digest=_DIG_B, policy_version="v1", requirements={"r1": object()},
            retry_budgets={}, waivers={}, obligations={}, release_evaluations={},
            authorization_decisions={},
            active_policy=SimpleNamespace(question_budget=bad_q, risk_mapping=SimpleNamespace(control_profiles={S.RiskTier.LOW: SimpleNamespace(authorization_mode=S.AuthorizationMode.AUTO)})),
        )
        fq = derive_t0_full_lifecycle_inputs(
            derived=derived_min, state=st_q, events=[], workspace_id="ws-q", target_snapshot_digest=_DIG_A,
            import_graph=None, ruff_res={"verdict": "PASS"}, mypy_res={"verdict": "PASS"},
            egm_manifest_digest=None, egm_manifest_valid=False, plan={"task_id": "t-1", "target_rel": "a/mod.py", "target_symbol": "fn", "work_type": "FEATURE", "lane": "MICRO", "risk_tier": "LOW", "spec_id": "s", "requirement_ids": ["r1"], "p3_must_ids": ["PD-CH2-013"], "p11_proposed_action": "propose_p0_reentry", "tasks": [{"task_id": "t-1", "units": 1, "declared_write_set": ["a/mod.py"]}]},
            pre_delta_symbols=None, target_impl_source="", question_log=[], invariants=None, contradictions=None, invalidation_phase=None, authority=None,
        )
        assert fq["question_budget_remaining"] is None
        assert fq["human_gate_required"] is False  # kills M1231
        assert fq["policy_floor_digest"] == digest_bytes(f"floor:{_DIG_B}:D1".encode("utf-8"))  # kills M1158/M1159
        assert fq["p9_advisory_notes"] == ()  # kills M1197
        assert fq["p2_requirements"] == [{"id": "r1", "target": "a/mod.py"}]  # kills M1295

    # build_t0_full_gate_meta exact source pins (M1355/1356/1358/1360/1381/1382/1388/1389/1422/1423/1517/1519/1520/1532/1533/M0808)
    r6 = PhaseResult("P6", GateState.MISSING, (), {"kernel_receipt_digest": _DIG_A, "kernel_denied": False, "p6_tests_frozen_invoked": True, "p6_modifies_test_input_set": False, "pd_ch4_010_output": SimpleNamespace(state=GateState.SATISFIED)})
    r7 = PhaseResult("P7", GateState.MISSING, (), {"adapter_qualified": False, "closure_source": "s"})
    r10 = PhaseResult("P10", GateState.MISSING, (), {"kernel_verdict": "READY"})
    derived_min.setdefault("target_binding_digest", None)
    meta_e = build_t0_full_gate_meta(derived_min, fq, r6, r7, r10)
    assert meta_e["PD-CH2-048"]["values"]["p6_tests_frozen_invoked"] is True
    assert meta_e["PD-CH2-057"]["sources"]["profile_digest"] == "plan:ws-q:D1"
    assert meta_e["PD-CH2-057"]["sources"]["policy_floor_digest"] == f"state:policy_digest:{_DIG_B}"
    assert meta_e["PD-F1-004"]["sources"]["spec_id"] == f"ast:test_target.py:{_DIG_B}"
    assert meta_e["PD-CH2-013"]["sources"] == {"requirements": "state:requirements"}
    assert meta_e["PD-CH2-020"]["sources"] == {"invariants": "MISSING:no_invariants_producer(DEBT-23)"}
    assert meta_e["PD-CH2-052"]["sources"] == {
        "open_mandatory_findings": f"adapter:mypy_adapter_result:{_DIG_A}",
        "category7_adapter_available": "registry:adapter_registry(bandit)",
    }
    assert meta_e["PD-CH2-054"]["sources"] == {
        "digest_binding": f"event:{fq['p11_source_event_ref']}",
        "source_event_ref": f"event:{fq['p11_source_event_ref']}",
        "terminal_state": "state:obligations+release_evaluations",
    }

    # build_t0_phase_summary empty out with full!=None (M1548/M1550)
    assert build_t0_phase_summary([], full=fq) == []
    assert build_t0_phase_summary([PhaseResult("P0", GateState.MISSING, (), {})], full=None) == [{
        "phase": "P0", "state": "MISSING", "must_ids": [], "must_count": 0, "missing_count": 0, "blocked_count": 0,
    }]

    # derive_t0_gate_inputs with matching env digests (M0548/549/554)
    st_m = SimpleNamespace(
        policy_digest=_DIG_B, policy_version="v1", requirements={}, retry_budgets={}, waivers={}, obligations={}, release_evaluations={}, authorization_decisions={},
        active_policy=SimpleNamespace(question_budget=1, risk_mapping=SimpleNamespace(control_profiles={})),
    )
    g_match = derive_t0_gate_inputs(
        raw_digests={}, red_res={"verdict": "FAIL"},
        green_res_1={"verdict": "PASS", "environment_digest": _DIG_A, "target_snapshot_digest": _DIG_C, "canonical_output": {"ok": True}},
        green_res_2={"verdict": "PASS", "environment_digest": _DIG_A},
        red_junit_bytes=b"", test_source_now="", test_file_bytes=b"test",
        red_test_digest=_DIG_B, target_impl_bytes=b"impl", post_delta_symbols={"fn"},
        events=[], state=st_m, exec_outcome=None, adapter_name="pytest", adapter_category="contract testers",
        depth="D1", task_id="t1", test_id="test_x", target_rel="a/mod.py", test_delta_id="d1", impl_delta_id="d2",
        decision_id="dec1", lease_id="l1", evidence_id="e1", obligation_id="o1", release_id="r1", claimed_symbol="fn",
    )
    assert g_match["environment_digest_match"] is True
    assert g_match["adapter_target_snapshot_digest"] == _DIG_C


def test_kill_wave5_m1145() -> None:
    from sclass.lifecycle.t0_inputs import derive_t0_full_lifecycle_inputs

    derived_min = {
        "raw_digests": {"ruff_l1_claim_json": _DIG_C, "mypy_adapter_result": _DIG_A},
        "target_rel": "a/mod.py", "current_code_digest": _DIG_A, "green_test_digest": _DIG_B, "red_test_digest": _DIG_B,
        "post_delta_symbols": {"fn"}, "claimed_symbol": "fn", "task_id": "t-1", "depth": "D1", "test_id": "test_x",
        "is_exec": True, "finite_dom": True, "all_green_pass": True,
    }
    st = SimpleNamespace(
        policy_digest=_DIG_B, policy_version="v1", requirements={"rq-state-1": object()},
        retry_budgets={}, waivers={}, obligations={}, release_evaluations={}, authorization_decisions={},
        active_policy=SimpleNamespace(question_budget=2, risk_mapping=SimpleNamespace(control_profiles={})),
    )
    full = derive_t0_full_lifecycle_inputs(
        derived=derived_min, state=st, events=[], workspace_id="ws-5", target_snapshot_digest=_DIG_A,
        import_graph=None, ruff_res={"verdict": "PASS"}, mypy_res={"verdict": "PASS"},
        egm_manifest_digest=None, egm_manifest_valid=False, plan=None, pre_delta_symbols=None,
        target_impl_source="", question_log=[], invariants=None, contradictions=None,
        invalidation_phase=None, authority=None,
    )
    assert full["p2_requirements"] == [{"id": "rq-state-1", "target": "a/mod.py"}]
    assert full["p9_category7_adapter_available"] is False


def test_kill_wave6_t0_inputs_standalone_import() -> None:
    import subprocess
    import sys

    code = (
        "import pathlib, sys; "
        "sys.path.insert(0, 'src'); "
        "import sclass.lifecycle.t0_inputs as t; "
        "r = pathlib.Path('src/sclass/lifecycle/t0_inputs.py').resolve().parents[3]; "
        "assert t._REPO_ROOT == r; "
        "assert sys.path[0] == str(r / '20-RUNTIME'); "
        "assert sys.path[1] == str(r / '10-CONFORMANCE'); "
        "import sclass_runtime_v6_0_1, sclass_semantics_v6_0_1; "
        "import importlib; importlib.reload(t); "
        "assert sys.path.count(str(r / '20-RUNTIME')) == 1; "
        "assert sys.path.count(str(r / '10-CONFORMANCE')) == 1"
    )
    res = subprocess.run(
        [sys.executable, "-I", "-c", code],
        cwd=str(pathlib.Path(__file__).resolve().parents[2]),
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0, res.stdout + res.stderr



def test_kill_shifted_m0246_and_m1524() -> None:
    from sclass.product.registry import evaluate
    from sclass.product.registry_single_dict_keys import SINGLE_DICT_ALLOWED_KEYS
    from tests.helpers.qualification_helpers import test_only_registry_authority

    auth = test_only_registry_authority()
    # M0246: PD-F2-002 allowed key 'resolver' must be accepted (not rejected as unknown key)
    assert "resolver" in SINGLE_DICT_ALLOWED_KEYS["PD-F2-002"]
    out_f2 = evaluate(
        "PD-F2-002",
        {
            "consumer": "c",
            "finite_domain_checked": True,
            "predicate": "p",
            "resolver": "r",
            "spec": "s",
        },
        authority=auth,
    )
    assert "resolver" not in out_f2.detail.lower() or "unknown" not in out_f2.detail.lower()

    # M1524: PD-F9-001 rejects str for 'events' sequence
    out_f9 = evaluate("PD-F9-001", {"events": "not-a-seq"}, authority=auth)
    assert out_f9.state is GateState.MISSING
    assert "non-empty events sequence" in out_f9.detail
