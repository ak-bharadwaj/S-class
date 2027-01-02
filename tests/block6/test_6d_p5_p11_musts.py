"""Block 6 PR 6d: labelled EVALUATOR UNIT TESTS (NOT real-path evidence) for all 22 WI-220..WI-250 MUSTs.

Zero kernel mocks (L1). Real-path evidence lives in tests/block6/test_6d_real_path.py.
Uses temp test-only rehearsal registry grants (test_only_qualified_registry) and
plain state namespaces to unit-test evaluator wiring and derived-fact logic.
"""
from __future__ import annotations

import pathlib
from types import SimpleNamespace
import pytest

from sclass.lifecycle.ast_matcher import SUPPORTED_PATTERNS, match_python_source, scan_worktree
from sclass.lifecycle.import_graph import build_import_graph
from sclass.lifecycle.phases.p5 import is_valid_junit_red, run_p5
from sclass.lifecycle.phases.p6 import run_p6
from sclass.lifecycle.phases.p7 import run_p7
from sclass.lifecycle.phases.p8 import run_p8
from sclass.lifecycle.phases.p9 import run_p9
from sclass.lifecycle.phases.p10 import run_p10
from sclass.lifecycle.phases.p11 import run_p11
from sclass.product.gate import GateState
from tests.helpers.qualification_helpers import (
    test_adapter_ref_for as _adapter_ref,
    test_only_qualified_registry,
    test_only_registry_authority,
)

DIG = "sha256:" + "a" * 64
DIG_B = "sha256:" + "b" * 64
ZERO_DIG = "sha256:" + "0" * 64

ENGINE_BOUND_6D = (
    "PD-CH2-034",
    "PD-CH2-036",
    "PD-CH2-047",
    "PD-CH2-039",
    "PD-CH2-042",
    "PD-CH4-002",
)


def _engine_refs() -> dict[str, object]:
    return {mid: _adapter_ref(mid) for mid in ENGINE_BOUND_6D}


def _p5_kwargs(**overrides):
    base = dict(
        test_delta_seq=1,
        impl_delta_seq=2,
        run_failed_designed_test=True,
        failure_class="AssertionError",
        designed_class="AssertionError",
        harness_error=False,
        skipped_or_xfail=False,
        timeout=False,
        unstable_flaky=False,
        is_executable_f1_f2=True,
        finite_domain=True,
        is_prose_only=False,
        adapter_name=_adapter_ref("PD-CH2-036")["adapter_id"],
        adapter_digest=_adapter_ref("PD-CH2-036")["adapter_digest"],
        category=_adapter_ref("PD-CH2-036")["category"],
        primary_test_digest=DIG,
        bound_test_input_set={"primary": DIG},
        adapter_structured_result={"failed_test": "t1", "failure_reason": "AssertionError"},
        designed_test_tuple=("t1", "AssertionError"),
        agent_assertion_used=False,
        adapter_refs=_engine_refs(),
        authority=test_only_registry_authority(),
    )
    base.update(overrides)
    return base


def _fake_p6_state(digest: str | None = DIG):
    import dataclasses, sys, pathlib
    _root = pathlib.Path(__file__).resolve().parents[2]
    for _p in (_root / "10-CONFORMANCE", _root / "20-RUNTIME"):
        if str(_p) not in sys.path:
            sys.path.insert(0, str(_p))
    import sclass_semantics_v6_0_1 as S
    st = S.genesis_engineering_state("ws-6d")
    if digest is None:
        return st
    d = S.VerifiedWorkspaceDelta(
        delta_id="delta-1",
        source_snapshot_id="s0",
        source_workspace_digest=S.Digest(DIG),
        target_snapshot_digest=S.Digest(DIG),
        expected_post_workspace_digest=S.Digest(digest),
        mutations=(),
        verification_evidence_id="ev-1",
        verifier_identity="v1",
        verifier_attestation_digest=S.Digest(DIG),
        delta_digest=S.Digest(digest),
    )
    return dataclasses.replace(st, verified_deltas=S.FrozenMap.from_items([("delta-1", d)]))


def _make_p7_events(obl_status: str = "SATISFIED", satisfied_by: str = "ev-1", obl_id: str = "obl-1"):
    import sys, pathlib
    _root = pathlib.Path(__file__).resolve().parents[2]
    for _p in (_root / "10-CONFORMANCE", _root / "20-RUNTIME"):
        if str(_p) not in sys.path:
            sys.path.insert(0, str(_p))
    import sclass_semantics_v6_0_1 as S
    obl_obj = S.Obligation(
        obligation_id=obl_id,
        objective_id="obj-1",
        revision=1,
        description="d",
        kind=S.ObligationKind.FUNCTIONAL,
        risk_tier=S.RiskTier.LOW,
        status=S.ObligationStatus.PENDING,
        depends_on=frozenset(),
        acceptance_contract_id="ac-1",
        satisfied_by=None,
    )
    actor = S.ActorIdentity("v1", S.ActorKind.VERIFIER, None)
    e1 = S.CanonicalEvent.create(
        "e-1", "c-1", "ws-6d", 1, S.EventType.OBLIGATION_CREATED, 1, obl_id, actor,
        "", "cor-1", S.FrozenMap.from_items([("obligation", obl_obj), ("obligation_id", obl_id)]),
        S.GENESIS_EVENT_HASH, "1", "6.0.1", S.UtcInstant(1),
    )
    evs = [e1]
    if obl_status == "SATISFIED":
        evs.append(S.CanonicalEvent.create(
            "e-2", "c-2", "ws-6d", 2, S.EventType.OBLIGATION_SATISFIED, 1, obl_id, actor,
            "e-1", "cor-1", S.FrozenMap.from_items([("obligation_id", obl_id), ("evidence_id", satisfied_by), ("assessment_id", "ass-1")]),
            e1.event_hash, "1", "6.0.1", S.UtcInstant(2),
        ))
    return tuple(evs)


def _fake_p7_state(verdict: str | None = "SATISFIED", obl_status: str = "SATISFIED", satisfied_by: str = "ev-1"):
    import dataclasses, sys, pathlib
    _root = pathlib.Path(__file__).resolve().parents[2]
    for _p in (_root / "10-CONFORMANCE", _root / "20-RUNTIME"):
        if str(_p) not in sys.path:
            sys.path.insert(0, str(_p))
    import sclass_semantics_v6_0_1 as S
    st = S.genesis_engineering_state("ws-6d")
    if verdict is None:
        return st
    ev_obj = SimpleNamespace(verdict=verdict)
    return dataclasses.replace(st, evidence=S.FrozenMap.from_items([("ev-1", ev_obj)]))


def _fake_p10_state(verdict: str | None = "READY"):
    import dataclasses, sys, pathlib
    _root = pathlib.Path(__file__).resolve().parents[2]
    for _p in (_root / "10-CONFORMANCE", _root / "20-RUNTIME"):
        if str(_p) not in sys.path:
            sys.path.insert(0, str(_p))
    import sclass_semantics_v6_0_1 as S
    st = S.genesis_engineering_state("ws-6d")
    if verdict is None:
        return st
    rel_obj = SimpleNamespace(verdict=verdict)
    return dataclasses.replace(st, release_evaluations=S.FrozenMap.from_items([("rel-1", rel_obj)]))


def _p6_kwargs(**overrides):
    base = dict(
        has_execution_gate_auth=True,
        task_id="t-1",
        scope="src/a.py",
        target="src/a.py",
        is_out_of_scope=False,
        delta_files=["src/a.py"],
        declared_scope={"src/a.py"},
        claimed_symbols=["foo"],
        post_delta_symbols={"foo"},
        state=_fake_p6_state(DIG),
        delta_id="delta-1",
        p6_tests_frozen_invoked=True,
        p6_modifies_test_input_set=False,
        adapter_refs=_engine_refs(),
        authority=test_only_registry_authority(),
    )
    base.update(overrides)
    return base


def _p7_kwargs(**overrides):
    base = dict(
        evidence_identity_bound=True,
        current_target_bound=True,
        current_step_bound=True,
        adapter_name=_adapter_ref("PD-CH2-042")["adapter_id"],
        adapter_digest=_adapter_ref("PD-CH2-042")["adapter_digest"],
        category=_adapter_ref("PD-CH2-042")["category"],
        independence_level=2,
        required_floor=1,
        evidence_digest=DIG,
        current_code_digest=DIG,
        recorded_evaluation_instant=1_000,
        state=_fake_p7_state("SATISFIED"),
        events=_make_p7_events("SATISFIED", "ev-1"),
        evidence_id="ev-1",
        obligation_id="obl-1",
        rerun_results=["PASS", "PASS"],
        has_execution_claim=True,
        has_structured_results=True,
        raw_result_digest=DIG,
        red_test_input_set_digest=DIG,
        green_test_input_set_digest=DIG,
        depth="D1",
        adapter_refs=_engine_refs(),
        authority=test_only_registry_authority(),
    )
    base.update(overrides)
    return base


def test_6d_all_22_musts_happy_with_rehearsal_grants() -> None:
    with test_only_qualified_registry():
        r5 = run_p5(**_p5_kwargs())
        assert r5.all_satisfied(), [(m, o.state.value, o.detail) for m, o in r5.gate_outputs]
        assert set(r5.by_must()) == {"PD-CH2-033", "PD-CH2-034", "PD-CH2-035", "PD-CH2-036", "PD-CH2-046", "PD-CH2-047"}

        r6 = run_p6(**_p6_kwargs())
        assert r6.all_satisfied(), [(m, o.state.value, o.detail) for m, o in r6.gate_outputs]
        assert set(r6.by_must()) == {"PD-CH2-037", "PD-CH2-038", "PD-CH2-039", "PD-CH2-040", "PD-CH2-048"}

        r7 = run_p7(**_p7_kwargs())
        assert r7.all_satisfied(), [(m, o.state.value, o.detail) for m, o in r7.gate_outputs]
        assert set(r7.by_must()) == {"PD-CH2-041", "PD-CH2-042", "PD-CH2-043", "PD-CH2-044", "PD-CH2-045", "PD-CH2-050", "PD-CH4-002"}

        auth = test_only_registry_authority()
        r8 = run_p8(retry_budget_remaining=1, earliest_affected_phase="P6", routed_phase="P6", authority=auth)
        assert r8.all_satisfied() and set(r8.by_must()) == {"PD-CH2-051"}

        r9 = run_p9(required_p7_tasks=["t-1"], aggregated_p7_tasks=["t-1"], open_mandatory_findings=[], category7_adapter_available=True, advisory_notes=("egm-note",), authority=auth)
        assert r9.all_satisfied() and set(r9.by_must()) == {"PD-CH2-052"}
        assert r9.artifacts["advisory_only"] is True

        r10 = run_p10(state=_fake_p10_state("READY"), release_id="rel-1", product_checks_pass=True, provenance=(), authority=auth)
        assert r10.all_satisfied() and set(r10.by_must()) == {"PD-CH2-053"}

        r11 = run_p11(digest_binding=DIG, source_event_ref="evt-1", terminal_state="PROPOSED_P0", authority=auth)
        assert r11.all_satisfied() and set(r11.by_must()) == {"PD-CH2-054"}
        assert r11.artifacts["reentry_phase"] == "P0"


def test_6d_engine_bound_missing_without_adapter_ref_and_without_authority() -> None:
    # No adapter_ref -> MISSING for every engine-bound MUST
    r5 = run_p5(**_p5_kwargs(adapter_refs=None))
    for mid in ("PD-CH2-034", "PD-CH2-036", "PD-CH2-047"):
        assert r5.by_must()[mid].state is GateState.MISSING, mid
    r6 = run_p6(**_p6_kwargs(adapter_refs=None))
    assert r6.by_must()["PD-CH2-039"].state is GateState.MISSING
    r7 = run_p7(**_p7_kwargs(adapter_refs=None))
    for mid in ("PD-CH2-042", "PD-CH4-002"):
        assert r7.by_must()[mid].state is GateState.MISSING, mid
    # No authority -> MISSING for all phases
    assert run_p5(**_p5_kwargs(authority=None)).state is GateState.MISSING
    assert run_p6(**_p6_kwargs(authority=None)).state is GateState.MISSING
    assert run_p7(**_p7_kwargs(authority=None)).state is GateState.MISSING
    assert run_p8(retry_budget_remaining=1, earliest_affected_phase="P6", routed_phase="P6", authority=None).state is GateState.MISSING
    assert run_p9(required_p7_tasks=["t-1"], aggregated_p7_tasks=["t-1"], open_mandatory_findings=[], authority=None).state is GateState.MISSING
    assert run_p10(state=_fake_p10_state("READY"), release_id="rel-1", product_checks_pass=True, authority=None).state is GateState.MISSING
    assert run_p11(digest_binding=DIG, source_event_ref="evt-1", terminal_state="PROPOSED_P0", authority=None).state is GateState.MISSING


def test_6d_gaming_fixtures_and_r34_tokens() -> None:
    with test_only_qualified_registry():
        auth = test_only_registry_authority()
        # PD-CH2-033 impl before test
        assert run_p5(**_p5_kwargs(test_delta_seq=2, impl_delta_seq=1)).by_must()["PD-CH2-033"].state is GateState.MISSING
        # PD-CH2-034 harness error / timeout / skip
        assert run_p5(**_p5_kwargs(harness_error=True)).by_must()["PD-CH2-034"].state is GateState.MISSING
        assert run_p5(**_p5_kwargs(timeout=True)).by_must()["PD-CH2-034"].state is GateState.MISSING
        assert run_p5(**_p5_kwargs(skipped_or_xfail=True)).by_must()["PD-CH2-034"].state is GateState.MISSING
        # PD-CH2-035 prose-only / omitted bool
        assert run_p5(**_p5_kwargs(is_prose_only=True)).by_must()["PD-CH2-035"].state is GateState.MISSING
        assert run_p5(**_p5_kwargs(is_prose_only=None)).by_must()["PD-CH2-035"].state is GateState.MISSING
        # PD-CH2-036 unqualified adapter
        assert run_p5(**_p5_kwargs(adapter_name="unqual")).by_must()["PD-CH2-036"].state is GateState.MISSING
        # PD-CH2-046 primary test digest missing from set
        assert run_p5(**_p5_kwargs(primary_test_digest=DIG_B, bound_test_input_set={"primary": DIG})).by_must()["PD-CH2-046"].state is GateState.MISSING
        # PD-CH2-047 agent assertion / wrong behavior
        assert run_p5(**_p5_kwargs(agent_assertion_used=True)).by_must()["PD-CH2-047"].state is GateState.MISSING
        assert run_p5(**_p5_kwargs(adapter_structured_result={"failed_test": "wrong", "failure_reason": "AssertionError"})).by_must()["PD-CH2-047"].state is GateState.MISSING
        # PD-CH2-037 no ExecutionGate auth
        assert run_p6(**_p6_kwargs(has_execution_gate_auth=False)).by_must()["PD-CH2-037"].state is GateState.MISSING
        # PD-CH2-038 out of scope
        assert run_p6(**_p6_kwargs(delta_files=["src/outside.py"], declared_scope={"src/a.py"})).by_must()["PD-CH2-038"].state is GateState.MISSING
        # PD-CH2-039 fabricated symbol claim
        assert run_p6(**_p6_kwargs(claimed_symbols=["ghost"], post_delta_symbols={"foo"})).by_must()["PD-CH2-039"].state is GateState.MISSING
        # PD-CH2-040 missing kernel receipt / denied
        assert run_p6(**_p6_kwargs(state=_fake_p6_state(None))).by_must()["PD-CH2-040"].state is GateState.MISSING
        assert run_p6(**_p6_kwargs(execution_outcome=None, state=None, delta_id=None)).by_must()["PD-CH2-040"].state is GateState.MISSING
        # PD-CH2-048 omits P6-TESTS-FROZEN
        assert run_p6(**_p6_kwargs(p6_tests_frozen_invoked=False)).by_must()["PD-CH2-048"].state is GateState.MISSING
        # PD-CH2-041 unbound evidence
        assert run_p7(**_p7_kwargs(current_target_bound=False)).by_must()["PD-CH2-041"].state is GateState.MISSING
        # PD-CH2-042 unqualified adapter
        assert run_p7(**_p7_kwargs(adapter_name="unqual")).by_must()["PD-CH2-042"].state is GateState.MISSING
        # PD-CH2-043 below independence floor
        assert run_p7(**_p7_kwargs(independence_level=0, required_floor=2)).by_must()["PD-CH2-043"].state is GateState.MISSING
        # PD-CH2-044 stale evidence
        assert run_p7(**_p7_kwargs(evidence_digest=DIG, current_code_digest=DIG_B)).by_must()["PD-CH2-044"].state is GateState.MISSING
        # PD-CH2-045 agent asserts closure
        assert run_p7(**_p7_kwargs(state=_fake_p7_state(None))).by_must()["PD-CH2-045"].state is GateState.MISSING
        # PD-CH2-050 nondeterministic rerun (R34-09: MISSING[PD-CH2-050])
        out_050 = run_p7(**_p7_kwargs(rerun_results=["PASS", "FAIL"])).by_must()["PD-CH2-050"]
        assert out_050.state is GateState.MISSING and "PD-CH2-050" in out_050.must_id
        # PD-CH4-002 missing structured result / zero digest
        assert run_p7(**_p7_kwargs(has_structured_results=False)).by_must()["PD-CH4-002"].state is GateState.MISSING
        assert run_p7(**_p7_kwargs(raw_result_digest=ZERO_DIG)).by_must()["PD-CH4-002"].state is GateState.MISSING
        # P7 TestInputSet mismatch + D3+ nonvacuity
        r7_mis = run_p7(**_p7_kwargs(red_test_input_set_digest=DIG, green_test_input_set_digest=DIG_B))
        assert r7_mis.state is GateState.MISSING and r7_mis.artifacts["test_input_set_match"] is False
        r7_d3 = run_p7(**_p7_kwargs(depth="D3"))
        assert r7_d3.state is GateState.MISSING and r7_d3.artifacts["nonvacuity_ok"] is False
        # PD-CH2-051 exhausted retry budget -> BLOCKED_ON_HUMAN
        out_051 = run_p8(retry_budget_remaining=0, earliest_affected_phase="P6", routed_phase="P6", authority=auth).by_must()["PD-CH2-051"]
        assert out_051.state is GateState.BLOCKED_ON_HUMAN
        # PD-CH2-052 omitted P7 task or open finding + category 7 unavailable
        assert run_p9(required_p7_tasks=["t-1", "t-2"], aggregated_p7_tasks=["t-1"], open_mandatory_findings=[], authority=auth).by_must()["PD-CH2-052"].state is GateState.MISSING
        assert run_p9(required_p7_tasks=["t-1"], aggregated_p7_tasks=["t-1"], open_mandatory_findings=["f-1"], authority=auth).by_must()["PD-CH2-052"].state is GateState.MISSING
        r9_noc7 = run_p9(required_p7_tasks=["t-1"], aggregated_p7_tasks=["t-1"], open_mandatory_findings=[], category7_adapter_available=False, authority=auth)
        assert r9_noc7.state is GateState.MISSING and r9_noc7.artifacts["hardening_ok"] is False
        # PD-CH2-053 combined DENIED -> GateState.MISSING + explain (R34-05/06) + DEBT-15 provenance
        r10_den = run_p10(state=_fake_p10_state("NOT_EVALUABLE"), release_id="rel-1", product_checks_pass=True, authority=auth)
        assert r10_den.state is GateState.MISSING
        assert r10_den.artifacts["explain"]["combined"] == "DENIED"
        assert r10_den.artifacts["explain"]["action_result"] == "BLOCKED"
        assert r10_den.artifacts["kernel_verdict"] == "NOT_EVALUABLE"
        r10_prov = run_p10(state=_fake_p10_state("READY"), release_id="rel-1", product_checks_pass=True, provenance=("p1",), authority=auth)
        assert r10_prov.state is GateState.MISSING and r10_prov.artifacts["provenance_empty"] is False
        # PD-CH2-054 missing digest binding / zero digest
        assert run_p11(digest_binding=None, source_event_ref="evt-1", terminal_state="PROPOSED_P0", authority=auth).by_must()["PD-CH2-054"].state is GateState.MISSING
        assert run_p11(digest_binding=ZERO_DIG, source_event_ref="evt-1", terminal_state="PROPOSED_P0", authority=auth).by_must()["PD-CH2-054"].state is GateState.MISSING


def test_6d_junit_red_validator_and_determinism() -> None:
    assert is_valid_junit_red({"errors": 0, "timeout": False, "skipped": 0, "failed_test_ids": ["t::fail"]}, expected_test_id="t::fail") is True
    assert is_valid_junit_red({"errors": 1, "timeout": False, "skipped": 0, "failed_test_ids": ["t::fail"]}, expected_test_id="t::fail") is False
    assert is_valid_junit_red({"errors": 0, "timeout": True, "skipped": 0, "failed_test_ids": ["t::fail"]}, expected_test_id="t::fail") is False
    assert is_valid_junit_red({"errors": 0, "timeout": False, "skipped": 1, "failed_test_ids": ["t::fail"]}, expected_test_id="t::fail") is False
    assert is_valid_junit_red({"errors": 0, "timeout": False, "skipped": 0, "failed_test_ids": []}, expected_test_id="t::fail") is False
    assert is_valid_junit_red({"errors": 0, "timeout": False, "skipped": 0, "failed_test_ids": "t::fail"}, expected_test_id="t::fail") is False
    assert is_valid_junit_red({"errors": 0, "timeout": False, "skipped": 0, "failed_test_ids": ["t::fail"]}, expected_test_id="") is False
    # Determinism: same inputs twice produce identical GateState tuples
    a = [(m, o.state.value, o.detail) for m, o in run_p5(**_p5_kwargs()).gate_outputs]
    b = [(m, o.state.value, o.detail) for m, o in run_p5(**_p5_kwargs()).gate_outputs]
    assert a == b


def test_6d_ast_matcher_and_import_graph(tmp_path: pathlib.Path) -> None:
    assert "bare_except" in SUPPORTED_PATTERNS
    src = (
        "def foo():\n"
        "    try:\n"
        "        bar(1)\n"
        "        obj.baz()\n"
        "        assert True\n"
        "    except:\n"
        "        raise ValueError()\n"
    )
    assert len(match_python_source(src, rel_path="a.py", pattern="call_name", target="bar")) == 1
    assert len(match_python_source(src, rel_path="a.py", pattern="call_name", target="baz")) == 1
    assert len(match_python_source(src, rel_path="a.py", pattern="bare_except")) == 1
    assert len(match_python_source(src, rel_path="a.py", pattern="raise_node")) == 1
    assert len(match_python_source(src, rel_path="a.py", pattern="assert_node")) == 1
    assert len(match_python_source(src, rel_path="a.py", pattern="func_def", target="foo")) == 1
    with pytest.raises(ValueError):
        match_python_source(src, rel_path="a.py", pattern="bad_pat")
    with pytest.raises(ValueError):
        match_python_source(src, rel_path="a.py", pattern="call_name", target="")
    with pytest.raises(TypeError):
        match_python_source(123, rel_path="a.py", pattern="bare_except")  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        match_python_source(src, rel_path="", pattern="bare_except")

    pkg = tmp_path / "pkg"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "base.py").write_text("def bar():\n    return 1\n", encoding="utf-8")
    (pkg / "mid.py").write_text("from . import base\nimport pkg.base\n", encoding="utf-8")
    (pkg / "top.py").write_text("from pkg.mid import *\ndef main():\n    bar()\n", encoding="utf-8")
    outside = tmp_path / "outside.py"
    outside.write_text("x = 1\n", encoding="utf-8")
    link = pkg / "escape.py"
    link.symlink_to(outside)

    hits = scan_worktree(pkg, [{"rule_id": "r1", "pattern": "call_name", "target": "bar"}], rel_paths=["top.py"])
    assert len(hits["r1"]) == 1
    hits_all = scan_worktree(pkg, [{"rule_id": "r1", "pattern": "func_def", "target": "bar"}])
    assert len(hits_all["r1"]) == 1
    with pytest.raises(ValueError):
        scan_worktree(pkg, [{"rule_id": "r1", "pattern": "bare_except"}], rel_paths=["escape.py"])
    with pytest.raises(ValueError):
        scan_worktree(pkg, [{"rule_id": "r1", "pattern": "bare_except"}], rel_paths=["../outside.py"])
    with pytest.raises(ValueError):
        scan_worktree(pkg, [{"rule_id": "", "pattern": "bare_except"}])

    graph = build_import_graph(tmp_path)
    assert graph.impacted_by(["pkg.base"]) == ("pkg.base", "pkg.mid", "pkg.top")
    assert graph.impacted_by(["pkg.top"]) == ("pkg.top",)
    assert graph.impacted_by(["nonexistent"]) == ()
    with pytest.raises(ValueError):
        graph.impacted_by([""])


def test_6d_survivor_kills(tmp_path: pathlib.Path) -> None:
    from types import SimpleNamespace
    from sclass.lifecycle.ast_matcher import AstMatch
    from sclass.lifecycle.collectors.digests import digest_bytes
    from sclass.lifecycle.import_graph import _module_name_for, _resolve_relative
    from sclass.lifecycle.phases.p8 import latest_retry_budget

    auth = test_only_registry_authority()

    # Exact PhaseResult.phase and .artifacts checks across P5..P11
    with test_only_qualified_registry():
        r5 = run_p5(**_p5_kwargs())
        assert r5.phase == "P5"
        assert r5.artifacts == {
            "primary_test_digest": DIG,
            "adapter_name": _adapter_ref("PD-CH2-036")["adapter_id"],
            "adapter_qualified": True,
            "test_delta_seq": 1,
            "impl_delta_seq": 2,
        }
        r6 = run_p6(**_p6_kwargs())
        assert r6.phase == "P6"
        assert r6.artifacts == {
            "task_id": "t-1",
            "delta_files": ("src/a.py",),
            "kernel_receipt_digest": DIG,
            "kernel_denied": False,
            "receipt_source": "state.verified_deltas[delta-1]",
            "p6_tests_frozen_invoked": True,
            "p6_modifies_test_input_set": False,
        }
        # DEBT-17: duck-typed SimpleNamespace execution_outcome is ignored; falls back to typed state.verified_deltas
        r6_fake_exec = run_p6(**_p6_kwargs(execution_outcome=SimpleNamespace(gate_result=SimpleNamespace(value="EXECUTED"), observation_id="obs-x", work_result=SimpleNamespace(output_digest=DIG_B))))
        assert r6_fake_exec.all_satisfied()
        assert r6_fake_exec.artifacts["kernel_receipt_digest"] == DIG
        assert r6_fake_exec.artifacts["receipt_source"] == "state.verified_deltas[delta-1]"
        r6_fake_no_state = run_p6(**_p6_kwargs(state=None, delta_id=None, execution_outcome=SimpleNamespace(gate_result="ACCEPTED", observation_id="obs-only", work_result=None)))
        assert r6_fake_no_state.artifacts["kernel_receipt_digest"] is None
        assert r6_fake_no_state.artifacts["kernel_denied"] is True
        assert r6_fake_no_state.artifacts["receipt_source"] == "NONE"
        r6_none = run_p6(**_p6_kwargs(execution_outcome=None, state=None, delta_id=None))
        assert r6_none.by_must()["PD-CH2-040"].state is GateState.MISSING
        assert r6_none.artifacts["receipt_source"] == "NONE"

        r7 = run_p7(**_p7_kwargs())
        assert r7.phase == "P7"
        assert r7.artifacts == {
            "depth": "D1",
            "test_input_set_match": True,
            "nonvacuity_ok": True,
            "raw_result_digest": DIG,
            "adapter_qualified": True,
            "closure_source": "state.evidence[ev-1]+events[obl-1@seq2]:SATISFIED",
        }
        # Extra canonical closure branch kills
        r7_ev_only = run_p7(**_p7_kwargs(obligation_id=None))
        assert r7_ev_only.by_must()["PD-CH2-045"].state is GateState.SATISFIED
        assert r7_ev_only.artifacts["closure_source"] == "state.evidence[ev-1]"
        r7_bad_ev = run_p7(**_p7_kwargs(state=_fake_p7_state("MISSING")))
        assert r7_bad_ev.by_must()["PD-CH2-045"].state is GateState.MISSING
        assert r7_bad_ev.artifacts["closure_source"] == "state.evidence[ev-1]:MISSING"
        r7_bad_obl = run_p7(**_p7_kwargs(state=_fake_p7_state("SATISFIED"), events=_make_p7_events("PENDING")))
        assert r7_bad_obl.by_must()["PD-CH2-045"].state is GateState.MISSING
        assert r7_bad_obl.artifacts["closure_source"] == "events[obl-1]:PENDING"
        r7_mismatch_obl = run_p7(**_p7_kwargs(state=_fake_p7_state("SATISFIED"), events=_make_p7_events("SATISFIED", "ev-other")))
        assert r7_mismatch_obl.by_must()["PD-CH2-045"].state is GateState.MISSING
        assert r7_mismatch_obl.artifacts["closure_source"] == "events[obl-1]:SATISFIED"
        r7_miss_obl = run_p7(**_p7_kwargs(obligation_id="obl-missing"))
        assert r7_miss_obl.by_must()["PD-CH2-045"].state is GateState.MISSING
        assert r7_miss_obl.artifacts["closure_source"] == "events[obl-missing]:MISSING"
        r7_inv_obl = run_p7(**_p7_kwargs(obligation_id=""))
        assert r7_inv_obl.by_must()["PD-CH2-045"].state is GateState.MISSING
        assert r7_inv_obl.artifacts["closure_source"] == "events.obligations:INVALID_ID"
        r7_no_st = run_p7(**_p7_kwargs(state=None))
        assert r7_no_st.by_must()["PD-CH2-045"].state is GateState.MISSING
        assert r7_no_st.artifacts["closure_source"] == "NONE"
        # TestInputSet partial/empty mismatches + D4/D5 nonvacuity
        assert run_p7(**_p7_kwargs(red_test_input_set_digest=DIG, green_test_input_set_digest=None)).state is GateState.MISSING
        assert run_p7(**_p7_kwargs(red_test_input_set_digest=None, green_test_input_set_digest=DIG)).state is GateState.MISSING
        assert run_p7(**_p7_kwargs(red_test_input_set_digest="", green_test_input_set_digest="")).state is GateState.MISSING
        assert run_p7(**_p7_kwargs(red_test_input_set_digest=None, green_test_input_set_digest=None)).artifacts["test_input_set_match"] is True
        assert run_p7(**_p7_kwargs(depth="D4")).artifacts["nonvacuity_ok"] is False
        assert run_p7(**_p7_kwargs(depth="D5")).artifacts["nonvacuity_ok"] is False
        assert run_p7(**_p7_kwargs(depth="D2")).artifacts["nonvacuity_ok"] is True

        # Default kwargs checks (P5/P6/P7/P9/P10)
        assert run_p5(**_p5_kwargs(adapter_name="unregistered-adapter")).by_must()["PD-CH2-036"].state is GateState.MISSING
        r6_def = run_p6(**{k: v for k, v in _p6_kwargs().items() if k != "p6_modifies_test_input_set"})
        assert r6_def.all_satisfied()
        r7_def = run_p7(**{k: v for k, v in _p7_kwargs().items() if k != "depth"})
        assert r7_def.all_satisfied() and r7_def.artifacts["depth"] == "D1"

        # P8 exact artifacts + latest_retry_budget
        r8 = run_p8(retry_budget_remaining=2, earliest_affected_phase="P5", routed_phase="P5", authority=auth)
        assert r8.phase == "P8"
        assert r8.artifacts == {"retry_budget_remaining": 2, "earliest_affected_phase": "P5", "routed_phase": "P5"}
        rb0 = SimpleNamespace(version=0, consumed=0)
        rb1 = SimpleNamespace(version=1, consumed=1)
        rb2 = SimpleNamespace(version=2, consumed=2)
        rb_other = SimpleNamespace(version=99, consumed=99)
        fake_st = SimpleNamespace(retry_budgets={123: rb_other, "rb-other@v99": rb_other, "rb-a": rb0, "rb-a@v1": rb1, "rb-a@v2": rb2, "rb-a_extra": rb_other})
        assert latest_retry_budget(fake_st, "rb-a") is rb2
        assert latest_retry_budget(fake_st, "rb-missing") is None
        assert latest_retry_budget(SimpleNamespace(retry_budgets={"rb-only": rb0}), "rb-only") is rb0

        # P9 exact artifacts + default category7_adapter_available=True
        r9 = run_p9(required_p7_tasks=["t-1"], aggregated_p7_tasks=["t-1"], open_mandatory_findings=[], authority=auth)
        assert r9.phase == "P9" and r9.all_satisfied()
        assert r9.artifacts == {"hardening_ok": True, "advisory_only": True, "advisory_notes": ()}

        # P10 exact artifacts, explain, combined, DEBT-15 provenance
        r10_ok = run_p10(state=_fake_p10_state("READY"), release_id="rel-1", authority=auth)
        assert r10_ok.phase == "P10" and r10_ok.all_satisfied()
        assert r10_ok.artifacts == {"release_id": "rel-1", "kernel_verdict": "READY", "bindings": {}, "explain": {}, "provenance_empty": True}
        r10_den = run_p10(state=_fake_p10_state("BLOCKED"), release_id="rel-1", product_checks_pass=True, detail="denied-reason", authority=auth)
        assert r10_den.state is GateState.MISSING
        assert r10_den.artifacts["explain"]["combined"] == "DENIED"
        assert r10_den.artifacts["explain"]["action_result"] == "BLOCKED"
        assert r10_den.artifacts["provenance_empty"] is True
        assert r10_den.artifacts["kernel_verdict"] == "BLOCKED"
        r10_prov = run_p10(state=_fake_p10_state("READY"), release_id="rel-1", product_checks_pass=True, provenance=("p1",), authority=auth)
        assert r10_prov.state is GateState.MISSING
        assert r10_prov.artifacts["explain"]["debt_15_provenance"] == "NON_EMPTY_PROVENANCE_DENIED"
        assert r10_prov.artifacts["provenance_empty"] is False

        # P11 exact artifacts + invalid digest_binding + empty changed_modules
        r11_ok = run_p11(digest_binding=DIG, source_event_ref="evt-1", terminal_state="PROPOSED_P0", authority=auth)
        assert r11_ok.phase == "P11"
        assert r11_ok.artifacts == {"reentry_phase": "P0", "impacted_modules": (), "digest_binding_valid": True, "proposed_action": "propose_p0_reentry"}
        r11_bad = run_p11(digest_binding="not-a-digest", source_event_ref="evt-1", terminal_state="PROPOSED_P0", authority=auth)
        assert r11_bad.state is GateState.MISSING
        assert r11_bad.by_must()["PD-CH2-054"].failures == ["MISSING[PD-CH2-054]"]
        assert r11_bad.by_must()["PD-CH2-054"].detail == "P11 signal digest_binding must be a canonical non-zero sha256 digest"
        assert r11_bad.artifacts["digest_binding_valid"] is False

    # is_valid_junit_red edge cases
    assert is_valid_junit_red({"errors": 0, "timeout": False, "skipped": 0, "failed_test_ids": ("t::1",)}, expected_test_id="t::1") is True
    assert is_valid_junit_red({"errors": 0, "timeout": False, "skipped": 0, "failed_test_ids": {"t::1"}}, expected_test_id="t::1") is False
    assert is_valid_junit_red({"errors": 0, "timeout": 0, "skipped": 0, "failed_test_ids": ["t::1"]}, expected_test_id="t::1") is False
    assert is_valid_junit_red({"errors": 0, "timeout": False, "skipped": 0, "failed_test_ids": ["t::1"]}, expected_test_id="   ") is False
    assert is_valid_junit_red({"failed_test_ids": ["t::1"]}, expected_test_id="t::1") is True
    assert is_valid_junit_red({"errors": 2, "failed_test_ids": ["t::1"]}, expected_test_id="t::1") is False
    assert is_valid_junit_red({"skipped": 2, "failed_test_ids": ["t::1"]}, expected_test_id="t::1") is False
    assert is_valid_junit_red({}, expected_test_id="t::1") is False
    assert is_valid_junit_red({"failed_test_ids": ["t::1"]}, expected_test_id=123) is False  # type: ignore[arg-type]

    # ast_matcher edge cases (all branches, snippet digest, col/line, async def, validation)
    src = "async def af():\n    foo()\n    return 1\n"
    matches = match_python_source(src, rel_path="x.py", pattern="func_def", target="af")
    assert matches == (AstMatch(rel_path="x.py", line=1, col=0, pattern="func_def", target="af", snippet_digest=digest_bytes(b"async def af():")),)
    call_hits = match_python_source("x = 1\nfoo()\n", rel_path="x.py", pattern="call_name", target="foo")
    assert len(call_hits) == 1 and call_hits[0].line == 2 and call_hits[0].snippet_digest == digest_bytes(b"foo()")
    assert match_python_source("x = (lambda: 1)()\n", rel_path="x.py", pattern="call_name", target="foo") == ()
    assert match_python_source("try:\n    pass\nexcept ValueError:\n    pass\n", rel_path="x.py", pattern="bare_except") == ()
    assert match_python_source("foo()\n", rel_path="x.py", pattern="func_def", target="foo") == ()
    with pytest.raises(ValueError):
        match_python_source("pass", rel_path="x.py", pattern="bare_except", target=123)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        match_python_source("pass", rel_path="x.py", pattern="func_def", target="  ")
    with pytest.raises(ValueError):
        match_python_source("pass", rel_path="  ", pattern="bare_except")
    with pytest.raises(ValueError):
        match_python_source("pass", rel_path="x.py", pattern=123)  # type: ignore[arg-type]

    wt = tmp_path / "wt"
    (wt / ".git").mkdir(parents=True)
    (wt / ".git" / "ignored.py").write_text("foo()\n", encoding="utf-8")
    (wt / "notes.txt").write_text("foo()\n", encoding="utf-8")
    (wt / "a.py").write_text("foo()\nfoo()\n", encoding="utf-8")
    ext = tmp_path / "ext.py"
    ext.write_text("foo()\n", encoding="utf-8")
    (wt / "sym.py").symlink_to(ext)
    # Default scan ignores .git, symlinks, non-.py
    res_all = scan_worktree(wt, [{"rule_id": "r_call", "pattern": "call_name", "target": "foo"}])
    assert [(m.rel_path, m.line, m.col) for m in res_all["r_call"]] == [("a.py", 1, 0), ("a.py", 2, 0)]
    # Explicit rel_paths skips non-.py and missing files, rejects empty/non-str/escape
    assert scan_worktree(wt, [{"pattern": "call_name", "target": "foo"}], rel_paths=["notes.txt", "missing.py"]) == {"call_name": ()}
    assert len(scan_worktree(wt, [{"rule_id": "r", "pattern": "call_name", "target": "foo"}], rel_paths=["a.py"])["r"]) == 2
    with pytest.raises(ValueError):
        scan_worktree(wt, [{"rule_id": "r", "pattern": "bare_except"}], rel_paths=["   "])
    with pytest.raises(ValueError):
        scan_worktree(wt, [{"rule_id": "  ", "pattern": "bare_except"}])
    # Exact root path is allowed (not escaping)
    assert scan_worktree(wt, [{"rule_id": "r", "pattern": "bare_except"}], rel_paths=["."]) == {"r": ()}

    # import_graph helpers & edge cases
    assert _module_name_for("pkg/__init__.py") == "pkg"
    assert _module_name_for("pkg/mod.py") == "pkg.mod"
    assert _module_name_for("plain") == "plain"
    assert _resolve_relative("a.b.c", False, 1, "d") == "a.b.d"
    assert _resolve_relative("a.b.c", True, 1, "d") == "a.b.c.d"
    assert _resolve_relative("a.b.c", False, 2, "d") == "a.d"
    assert _resolve_relative("a.b.c", False, 5, "d") == "d"
    assert _resolve_relative("a.b", False, 2, None) == ""

    groot = tmp_path / "groot"
    (groot / ".git").mkdir(parents=True)
    (groot / ".git" / "g.py").write_text("x = 1\n", encoding="utf-8")
    (groot / "pkg" / "sub").mkdir(parents=True)
    (groot / "pkg" / "__init__.py").write_text("", encoding="utf-8")
    (groot / "pkg" / "sub" / "__init__.py").write_text("", encoding="utf-8")
    (groot / "pkg" / "sub" / "leaf.py").write_text("import pkg.sub.leaf\nx = 1\n", encoding="utf-8")
    (groot / "pkg" / "sub" / "user.py").write_text("from .leaf import *\nfrom .. import sub\nfrom . import leaf\n", encoding="utf-8")
    (groot / "pkg" / "sub" / "link.py").symlink_to(ext)
    (groot / "pkg" / "sub" / "readme.md").write_text("hi\n", encoding="utf-8")
    g = build_import_graph(groot)
    assert "pkg.sub.link" not in g.modules
    assert g.forward["pkg.sub.leaf"] == ()
    assert g.forward["pkg.sub.user"] == ("pkg", "pkg.sub", "pkg.sub.leaf")
    assert g.reverse["pkg.sub.leaf"] == ("pkg.sub.user",)
    assert g.impacted_by(["pkg.sub.leaf", "pkg.sub.leaf"]) == ("pkg.sub.leaf", "pkg.sub.user")
    with pytest.raises(ValueError):
        g.impacted_by(["  "])


def test_6d_final_mutant_kills(tmp_path: pathlib.Path) -> None:
    from dataclasses import FrozenInstanceError
    from sclass.lifecycle.ast_matcher import AstMatch
    from sclass.lifecycle.collectors.digests import digest_bytes
    from sclass.lifecycle.import_graph import ImportGraph, build_import_graph

    auth = test_only_registry_authority()

    # Frozen dataclasses (ast_matcher-M0006, import_graph-M0014)
    m = AstMatch("a.py", 1, 0, "bare_except", "", DIG)
    with pytest.raises(FrozenInstanceError):
        m.line = 2  # type: ignore[misc]
    ig0 = ImportGraph(modules=frozenset({"a"}), forward={"a": ()}, reverse={"a": ()})
    with pytest.raises(FrozenInstanceError):
        ig0.modules = frozenset()  # type: ignore[misc]

    # Exact error messages & guards (ast_matcher)
    with pytest.raises(TypeError, match="exact str"):
        match_python_source(b"x = 1", rel_path="a.py", pattern="bare_except")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="unsupported AST pattern"):
        match_python_source("x = 1", rel_path="a.py", pattern="nope")
    with pytest.raises(ValueError, match=r"pattern 'call_name' requires non-empty str target"):
        match_python_source("x = 1", rel_path="a.py", pattern="call_name", target="   ")
    # Last line snippet extraction
    hits = match_python_source("if True:\n    foo()", rel_path="a.py", pattern="call_name", target="foo")
    assert hits == (AstMatch("a.py", 2, 4, "call_name", "foo", digest_bytes(b"    foo()")),)

    wt = tmp_path / "wt2"
    wt.mkdir()
    (wt / "real.py").write_text("x = 1\n", encoding="utf-8")
    ext = tmp_path / "ext2.py"
    ext.write_text("x = 1\n", encoding="utf-8")
    (wt / "sym2.py").symlink_to(ext)
    with pytest.raises(ValueError, match="symlink rejected"):
        scan_worktree(wt, [{"rule_id": "r", "pattern": "bare_except"}], rel_paths=["sym2.py"])
    with pytest.raises(ValueError, match="path escapes worktree"):
        scan_worktree(wt, [{"rule_id": "r", "pattern": "bare_except"}], rel_paths=["../ext2.py"])

    # Cyclic import graph + .git exclusion + relative & absolute imports
    cy = tmp_path / "cy"
    (cy / ".git").mkdir(parents=True)
    (cy / ".git" / "gitmod.py").write_text("x = 1\n", encoding="utf-8")
    (cy / "a.py").write_text("import b\n", encoding="utf-8")
    (cy / "b.py").write_text("import a\n", encoding="utf-8")
    (cy / "pkg").mkdir()
    (cy / "pkg" / "__init__.py").write_text("", encoding="utf-8")
    (cy / "pkg" / "m1.py").write_text("from pkg import m2\n", encoding="utf-8")
    (cy / "pkg" / "m2.py").write_text("from . import m1\n", encoding="utf-8")
    (cy / "pkg" / "m3.py").write_text("from .. import a\n", encoding="utf-8")
    cg = build_import_graph(cy)
    assert "gitmod" not in cg.modules and ".git.gitmod" not in cg.modules
    assert cg.impacted_by(["a"]) == ("a", "b", "pkg.m3")
    assert cg.forward["pkg.m1"] == ("pkg", "pkg.m2")
    assert cg.forward["pkg.m2"] == ("pkg", "pkg.m1")

    # P5 empty expected_test_id actually present in failed_test_ids
    assert is_valid_junit_red({"errors": 0, "timeout": False, "skipped": 0, "failed_test_ids": [""]}, expected_test_id="") is False
    # P7 omitting recorded_evaluation_instant fails closed (MISSING[PD-CH2-044])
    with test_only_qualified_registry():
        kw = {k: v for k, v in _p7_kwargs().items() if k != "recorded_evaluation_instant"}
        assert run_p7(**kw).by_must()["PD-CH2-044"].state is GateState.MISSING
        # P10 BLOCKED fills explain.combined=DENIED and action_result=BLOCKED
        r10_blk = run_p10(state=_fake_p10_state("BLOCKED"), release_id="rel-1", product_checks_pass=True, authority=auth)
        assert r10_blk.state is GateState.MISSING
        assert r10_blk.artifacts["explain"] == {"combined": "DENIED", "action_result": "BLOCKED"}
        assert r10_blk.artifacts["kernel_verdict"] == "BLOCKED"
        r10_miss = run_p10(state=_fake_p10_state(None), release_id="rel-1", product_checks_pass=True, authority=auth)
        assert r10_miss.state is GateState.MISSING
        assert r10_miss.artifacts["kernel_verdict"] == "MISSING"
        assert r10_miss.artifacts["explain"]["reason"] == "MISSING_RELEASE_EVALUATION"
        r10_unk = run_p10(state=_fake_p10_state("BOGUS"), release_id="rel-1", product_checks_pass=True, authority=auth)
        assert r10_unk.state is GateState.MISSING
        assert r10_unk.artifacts["kernel_verdict"] == "UNKNOWN:BOGUS"
        r10_no_st = run_p10(state=None, release_id="rel-1", product_checks_pass=True, authority=auth)
        assert r10_no_st.state is GateState.MISSING
        assert r10_no_st.artifacts["kernel_verdict"] == "MISSING"
        # P11 must_id on bad digest_binding + import_graph=None with changed_modules
        r11_b = run_p11(digest_binding="bad", source_event_ref="evt-1", terminal_state="PROPOSED_P0", authority=auth)
        assert r11_b.by_must()["PD-CH2-054"].must_id == "PD-CH2-054"
        r11_ng = run_p11(digest_binding=DIG, source_event_ref="evt-1", terminal_state="PROPOSED_P0", import_graph=None, changed_modules=["a"], authority=auth)
        assert r11_ng.artifacts["impacted_modules"] == ()


def _must_eval_pairs() -> dict[str, tuple[callable, dict, dict, GateState]]:
    """Map all 22 PR 6d MUSTs to (runner_fn, happy_overrides, gaming_overrides, expected_gaming_state)."""
    def _eval_p5(kw):
        return run_p5(**kw)
    def _eval_p6(kw):
        return run_p6(**kw)
    def _eval_p7(kw):
        return run_p7(**kw)
    def _eval_p8(kw):
        return run_p8(**kw)
    def _eval_p9(kw):
        return run_p9(**kw)
    def _eval_p10(kw):
        return run_p10(**kw)
    def _eval_p11(kw):
        return run_p11(**kw)

    auth = test_only_registry_authority()
    p5_h = _p5_kwargs(authority=auth)
    p6_h = _p6_kwargs(authority=auth)
    p7_h = _p7_kwargs(authority=auth)
    p8_h = dict(retry_budget_remaining=1, earliest_affected_phase="P6", routed_phase="P6", authority=auth)
    p9_h = dict(required_p7_tasks=["t-1"], aggregated_p7_tasks=["t-1"], open_mandatory_findings=[], category7_adapter_available=True, authority=auth)
    p10_h = dict(state=_fake_p10_state("READY"), release_id="rel-1", product_checks_pass=True, provenance=(), authority=auth)
    p11_h = dict(digest_binding=DIG, source_event_ref="evt-1", terminal_state="PROPOSED_P0", authority=auth)

    return {
        "PD-CH2-033": (_eval_p5, p5_h, {**p5_h, "test_delta_seq": 2, "impl_delta_seq": 1}, GateState.MISSING),
        "PD-CH2-034": (_eval_p5, p5_h, {**p5_h, "harness_error": True}, GateState.MISSING),
        "PD-CH2-035": (_eval_p5, p5_h, {**p5_h, "is_prose_only": True}, GateState.MISSING),
        "PD-CH2-036": (_eval_p5, p5_h, {**p5_h, "adapter_name": "unqual"}, GateState.MISSING),
        "PD-CH2-046": (_eval_p5, p5_h, {**p5_h, "primary_test_digest": DIG_B}, GateState.MISSING),
        "PD-CH2-047": (_eval_p5, p5_h, {**p5_h, "agent_assertion_used": True}, GateState.MISSING),
        "PD-CH2-037": (_eval_p6, p6_h, {**p6_h, "has_execution_gate_auth": False}, GateState.MISSING),
        "PD-CH2-038": (_eval_p6, p6_h, {**p6_h, "delta_files": ["src/outside.py"]}, GateState.MISSING),
        "PD-CH2-039": (_eval_p6, p6_h, {**p6_h, "claimed_symbols": ["ghost"]}, GateState.MISSING),
        "PD-CH2-040": (_eval_p6, p6_h, {**p6_h, "state": _fake_p6_state(None)}, GateState.MISSING),
        "PD-CH2-048": (_eval_p6, p6_h, {**p6_h, "p6_tests_frozen_invoked": False}, GateState.MISSING),
        "PD-CH2-041": (_eval_p7, p7_h, {**p7_h, "current_target_bound": False}, GateState.MISSING),
        "PD-CH2-042": (_eval_p7, p7_h, {**p7_h, "adapter_name": "unqual"}, GateState.MISSING),
        "PD-CH2-043": (_eval_p7, p7_h, {**p7_h, "independence_level": 0, "required_floor": 2}, GateState.MISSING),
        "PD-CH2-044": (_eval_p7, p7_h, {**p7_h, "evidence_digest": DIG, "current_code_digest": DIG_B}, GateState.MISSING),
        "PD-CH2-045": (_eval_p7, p7_h, {**p7_h, "state": _fake_p7_state(None)}, GateState.MISSING),
        "PD-CH2-050": (_eval_p7, p7_h, {**p7_h, "rerun_results": ["PASS", "FAIL"]}, GateState.MISSING),
        "PD-CH4-002": (_eval_p7, p7_h, {**p7_h, "has_structured_results": False}, GateState.MISSING),
        "PD-CH2-051": (_eval_p8, p8_h, {**p8_h, "retry_budget_remaining": 0}, GateState.BLOCKED_ON_HUMAN),
        "PD-CH2-052": (_eval_p9, p9_h, {**p9_h, "open_mandatory_findings": ["f-1"]}, GateState.MISSING),
        "PD-CH2-053": (_eval_p10, p10_h, {**p10_h, "state": _fake_p10_state("BLOCKED")}, GateState.MISSING),
        "PD-CH2-054": (_eval_p11, p11_h, {**p11_h, "source_event_ref": None}, GateState.MISSING),
    }


ALL_22_6D = list(_must_eval_pairs().keys())
assert len(ALL_22_6D) == 22


@pytest.mark.parametrize("must_id", ALL_22_6D)
def test_6d_must_a_to_e(must_id: str) -> None:
    """Systematically verify (a) happy, (b) gaming, (c) omission, (d) type-confusion + zero-digest, (e) replay equality for all 22 MUSTs."""
    from sclass.product.registry import evaluate as registry_evaluate

    auth = test_only_registry_authority()
    runner, happy_kw, gaming_kw, expected_gaming = _must_eval_pairs()[must_id]
    with test_only_qualified_registry():
        # (a) Happy path via phase pack
        r1 = runner(happy_kw)
        out1 = r1.by_must()[must_id]
        assert out1.state is GateState.SATISFIED, f"{must_id}: {out1}"
        # (e) Replay equality
        r2 = runner(happy_kw)
        out2 = r2.by_must()[must_id]
        assert out2 == out1, f"{must_id}: replay mismatch {out1} != {out2}"
        # (b) Gaming rejected with exact expected GateState
        rg = runner(gaming_kw).by_must()[must_id]
        assert rg.state is expected_gaming, f"{must_id}: expected {expected_gaming}, got {rg}"
        # (c) Omitted evidence ({}) rejected
        ro = registry_evaluate(must_id, {}, authority=auth)
        assert ro.state in (GateState.MISSING, GateState.BLOCKED_ON_HUMAN), f"{must_id}: empty {ro}"
        # (d) Type-confusion rejected
        rt = registry_evaluate(must_id, "not-a-mapping", authority=auth)  # type: ignore[arg-type]
        assert rt.state is GateState.MISSING, f"{must_id}: type-confusion {rt}"
        # (d) Zero-digest evidence rejected at central registry guard
        rz = registry_evaluate(must_id, {"evidence_digest": ZERO_DIG}, authority=auth)
        assert rz.state is GateState.MISSING, f"{must_id}: zero-digest {rz}"


def test_schemas_b6_validate_f6_mode_jsonschema() -> None:
    """Verify F6 mode validation uses jsonschema and rejects invalid/missing/non-str modes."""
    from sclass.lifecycle.schemas_b6 import F6_MODE_SCHEMA, SchemaValidationError, validate_f6_mode

    assert F6_MODE_SCHEMA == {
        "type": "object",
        "required": ["mode"],
        "properties": {"mode": {"type": "string", "enum": ["planned", "realized"]}},
        "additionalProperties": True,
    }

    assert validate_f6_mode({"mode": "planned"}) == "planned"
    assert validate_f6_mode({"mode": "realized", "extra": 1}) == "realized"
    class SubStr(str):
        pass
    for bad in ("not-a-mapping", {"mode": 123}, {"mode": True}, {"mode": None}, {"mode": SubStr("planned")}):
        with pytest.raises(SchemaValidationError):
            validate_f6_mode(bad)
    for bad in ({}, {"mode": "invalid"}, {"mode": ""}):
        with pytest.raises(SchemaValidationError, match="invalid F6 mode schema:"):
            validate_f6_mode(bad)


def test_6d_d1_derived_helper_mutant_kills() -> None:
    """Behavioural assertions killing every mutant in D-1 derived-fact helpers (p6, p7, p10)."""
    from sclass.lifecycle.phases.p6 import _derive_kernel_receipt
    from sclass.lifecycle.phases.p7 import _derive_canonical_closure
    from sclass.lifecycle.phases.p10 import _derive_release_verdict

    # P6 _derive_kernel_receipt exact tuples (all branches + boolean guards)
    assert _derive_kernel_receipt(execution_outcome=None, state=None, delta_id=None) == (False, None, True, "NONE")
    assert _derive_kernel_receipt(execution_outcome=None, state=None, delta_id="delta-1") == (False, None, True, "NONE")
    assert _derive_kernel_receipt(execution_outcome=None, state=_fake_p6_state(None), delta_id="") == (False, None, True, "NONE")
    assert _derive_kernel_receipt(execution_outcome=None, state=_fake_p6_state(None), delta_id="delta-1") == (
        False, None, True, "state.verified_deltas[delta-1]:MISSING",
    )
    assert _derive_kernel_receipt(execution_outcome=None, state=_fake_p6_state(DIG), delta_id="delta-1") == (
        True, DIG, False, "state.verified_deltas[delta-1]",
    )

    # P7 _derive_canonical_closure when evidence key is genuinely absent
    assert _derive_canonical_closure(
        state=_fake_p7_state(None), events=(), evidence_id="ev-1", obligation_id="obl-1",
    ) == (None, "state.evidence[ev-1]:MISSING")
    assert _derive_canonical_closure(
        state=None, events=(), evidence_id="ev-1", obligation_id="obl-1",
    ) == (None, "NONE")

    # P10 _derive_release_verdict exact tuples (all branches + invalid args)
    assert _derive_release_verdict(None, "rel-1") == ("DENIED", "MISSING")
    poison = SimpleNamespace(release_evaluations={"": SimpleNamespace(verdict="READY"), 123: SimpleNamespace(verdict="READY")})
    assert _derive_release_verdict(poison, "") == ("DENIED", "MISSING")
    assert _derive_release_verdict(poison, 123) == ("DENIED", "MISSING")  # type: ignore[arg-type]
    assert _derive_release_verdict(_fake_p10_state("READY"), "") == ("DENIED", "MISSING")
    assert _derive_release_verdict(_fake_p10_state("READY"), 123) == ("DENIED", "MISSING")  # type: ignore[arg-type]
    assert _derive_release_verdict(_fake_p10_state(None), "rel-1") == ("DENIED", "MISSING")
    assert _derive_release_verdict(_fake_p10_state("READY"), "rel-1") == ("ALLOW", "READY")
    assert _derive_release_verdict(_fake_p10_state("BLOCKED"), "rel-1") == ("DENIED", "BLOCKED")
    assert _derive_release_verdict(_fake_p10_state("NOT_EVALUABLE"), "rel-1") == ("DENIED", "NOT_EVALUABLE")
    assert _derive_release_verdict(_fake_p10_state("BOGUS"), "rel-1") == ("DENIED", "UNKNOWN:BOGUS")

    # P10 setdefault explain keys when registry returns empty explain (authority=None)
    r10_no_auth = run_p10(state=_fake_p10_state("BLOCKED"), release_id="rel-1", authority=None)
    assert r10_no_auth.state is GateState.MISSING
    assert r10_no_auth.artifacts["explain"]["combined"] == "DENIED"
    assert r10_no_auth.artifacts["explain"]["action_result"] == "BLOCKED"
    assert r10_no_auth.artifacts["kernel_verdict"] == "BLOCKED"
