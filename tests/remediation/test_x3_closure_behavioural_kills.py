"""Behavioural kill tests added in X3 Final Closure."""
from __future__ import annotations

from dataclasses import FrozenInstanceError
import hashlib
import os
import pathlib
from types import SimpleNamespace as N
from unittest import mock

import pytest

from sclass.config.canonical import QUALIFIED_EVALUATOR_BOUNDARY
from sclass.guidance import zero_digest_guard as zdg
from sclass.product import registry_adapters as ra
from sclass.product.gate import GateState
from sclass.product.gate_evaluator import _evaluate_f5_gate_impl
from sclass.product.predicate_evaluator import evaluate_pd_f2_003_reference_evaluator_budget
from sclass.product.traceability import (
    LinkType,
    NodeKind,
    TraceLink,
    TraceNode,
    compute_chain_coverage,
    detect_orphan_nodes,
    evaluate_f6_traceability,
)
from sclass.reference_impl.gate import ReferenceExecutionGate
from sclass_semantics_v6_0_1 import ActionType, AssessmentVerdict


def test_evaluate_f5_gate_impl_default_budget_exhausted_is_false() -> None:
    """Kill gate_evaluator-M0061 directly without relying on caller precondition."""
    res = _evaluate_f5_gate_impl(
        phase="P1",
        canonical_state_binding={"target": "t1", "policy_version": "p1"},
        pinned_guidance={"skill": "s1"},
        policy_version="p1",
        evaluator_version="ev1",
        evaluation_instant="2026-12-21T00:00:00Z",
        kernel_decision="ALLOW",
        caller_authority=QUALIFIED_EVALUATOR_BOUNDARY,
    )
    # Default budget_exhausted=False must yield SATISFIED (True yields BLOCKED_ON_HUMAN/MISSING).
    assert res.state is GateState.SATISFIED, f"Unexpected state: {res.state} ({res.product_gate})"
    assert res.combined == "SATISFIED"
    assert res.action_result == "ALLOWED"


def test_zero_digest_guard_self_skip_and_allowlist_ok(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Behaviourally kill zero_digest_guard M0070, M0094, M0101, M0103."""
    # M0070: scanning a dir containing zero_digest_guard.py itself excludes __file__.
    zdg_path = pathlib.Path(zdg.__file__).resolve()
    self_findings = zdg.scan_zero_digests(zdg_path.parent, repo_root=zdg.REPO_ROOT)
    assert [f for f in self_findings if pathlib.Path(zdg.REPO_ROOT / f.rel_path).resolve() == zdg_path] == []

    # M0094, M0101, M0103: valid allowlisted file returns status="ALLOWLISTED" and verify returns ok=True.
    sample = tmp_path / "src" / "sclass" / "allowed_sample.py"
    sample.parent.mkdir(parents=True, exist_ok=True)
    code_line = 'SENTINEL = "0" * 64\n'
    sample.write_text(code_line, encoding="utf-8")
    digest = hashlib.sha256(code_line.encode("utf-8")).hexdigest()
    monkeypatch.setattr(
        zdg,
        "ZERO_DIGEST_ALLOWLIST",
        (
            zdg.AllowlistEntry(
                rel_path="src/sclass/allowed_sample.py",
                quoted_code='SENTINEL = "0" * 64',
                classification="TEST_FIXTURE",
                justification="synthetic behavioural test entry",
                file_sha256=digest,
            ),
        ),
    )
    ok, findings = zdg.verify_zero_digest_guard(tmp_path / "src" / "sclass", repo_root=tmp_path)
    assert ok is True
    assert len(findings) == 1
    assert findings[0].status == "ALLOWLISTED"
    assert findings[0].reason == "synthetic behavioural test entry"
    # Clean directory also returns ok=True (kills M0103 on zero findings).
    empty_dir = tmp_path / "empty"
    empty_dir.mkdir()
    ok_empty, empty_findings = zdg.verify_zero_digest_guard(empty_dir, repo_root=tmp_path)
    assert ok_empty is True
    assert empty_findings == []


def test_reference_gate_evaluate_verification_verdict_behavioural_kills() -> None:
    """Kill reference_impl/gate.py M0010, M0013, M0015, M0041, M0043, M0047, M0049, M0051, M0052, M0057, M0059, M0060."""
    gate = object.__new__(ReferenceExecutionGate)
    ok_res = N(returncode=0, timed_out=False)

    # APPLY_DELTA without delta_digest must REJECT even when proposal/obligation/observation are valid (kills M0010, M0013, M0015).
    req_no_delta_with_obl = N(
        action_type=ActionType.APPLY_DELTA,
        requested_effect=N(delta_digest=None),
        proposal=N(primary_obligation_id="OBL-1"),
    )
    st_valid_for_apply = N(
        verified_deltas={},
        obligations=N(_obligations={"OBL-1": N(acceptance_contract_id="ac-1", verification_plan_id="vp-1")}),
    )
    obs_with_mut = N(mutations=["m1"], requirement_results=None, receipts=None)
    assert gate._evaluate_verification_verdict(req_no_delta_with_obl, st_valid_for_apply, ok_res, obs_with_mut) == AssessmentVerdict.REJECT

    # APPLY_DELTA with delta_digest=None must REJECT even if verified_deltas contains a matching None-digest delta (kills M0013, M0015).
    fake_delta = N(delta_digest=None, expected_post_workspace_digest="dig-1")
    st_none_delta = N(verified_deltas={"d0": fake_delta}, obligations=N(_obligations={}))
    obs_match = N(after_workspace_digest="dig-1", quiescence_proof="q1", post_expiry=False, mutations=None, requirement_results=None, receipts=None)
    assert gate._evaluate_verification_verdict(req_no_delta_with_obl, st_none_delta, ok_res, obs_match) == AssessmentVerdict.REJECT

    # Non-APPLY_DELTA with None/missing primary_obligation_id must REJECT even if None key exists in _obligations (kills M0041, M0043).
    req_none_obl = N(action_type=ActionType.TEST_RUN, requested_effect=None, proposal=N(primary_obligation_id=None))
    st_none_key = N(
        verified_deltas={},
        obligations=N(_obligations={None: N(acceptance_contract_id="ac-1", verification_plan_id="vp-1")}),
    )
    assert gate._evaluate_verification_verdict(req_none_obl, st_none_key, ok_res, obs_with_mut) == AssessmentVerdict.REJECT

    # Non-APPLY_DELTA with unknown primary_obligation_id must REJECT.
    st_empty = N(verified_deltas={}, obligations=N(_obligations={}))
    obs_empty = N(mutations=None, requirement_results=None, receipts=None)
    req_obl = N(action_type=ActionType.TEST_RUN, requested_effect=None, proposal=N(primary_obligation_id="OBL-1"))
    assert gate._evaluate_verification_verdict(req_obl, st_empty, ok_res, obs_empty) == AssessmentVerdict.REJECT

    # Obligation missing acceptance_contract_id or verification_plan_id must REJECT (kills M0051, M0052, M0057).
    st_no_contract = N(verified_deltas={}, obligations=N(_obligations={"OBL-1": N(acceptance_contract_id=None, verification_plan_id="vp-1")}))
    assert gate._evaluate_verification_verdict(req_obl, st_no_contract, ok_res, obs_with_mut) == AssessmentVerdict.REJECT

    st_no_plan = N(verified_deltas={}, obligations=N(_obligations={"OBL-1": N(acceptance_contract_id="ac-1", verification_plan_id=None)}))
    assert gate._evaluate_verification_verdict(req_obl, st_no_plan, ok_res, obs_with_mut) == AssessmentVerdict.REJECT

    # Valid obligation accepts when requirement_results or receipts are present (kills M0059, M0060).
    st_valid = N(verified_deltas={}, obligations=N(_obligations={"OBL-1": N(acceptance_contract_id="ac-1", verification_plan_id="vp-1")}))
    obs_req_res = N(mutations=None, requirement_results=["r1"], receipts=None)
    obs_receipts = N(mutations=None, requirement_results=None, receipts=["rc1"])
    assert gate._evaluate_verification_verdict(req_obl, st_valid, ok_res, obs_req_res) == AssessmentVerdict.ACCEPT
    assert gate._evaluate_verification_verdict(req_obl, st_valid, ok_res, obs_receipts) == AssessmentVerdict.ACCEPT
    assert gate._evaluate_verification_verdict(req_obl, st_valid, ok_res, obs_empty) == AssessmentVerdict.REJECT


def test_reference_gate_quiescence_and_worker_adapters_behavioural_kills(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Kill reference_impl/gate.py M0074, M0075, M0083, M0084, M0087..M0098."""
    gate = object.__new__(ReferenceExecutionGate)

    # verify_quiescence calls os.killpg when available, else os.kill (kills M0074, M0075).
    calls: list[tuple[str, int, int]] = []

    def _fake_killpg(pid: int, sig: int) -> None:
        calls.append(("killpg", pid, sig))
        raise ProcessLookupError

    def _fake_kill(pid: int, sig: int) -> None:
        calls.append(("kill", pid, sig))
        raise ProcessLookupError

    monkeypatch.setattr(os, "killpg", _fake_killpg, raising=False)
    monkeypatch.setattr(os, "kill", _fake_kill)
    assert gate.verify_quiescence(1234, 999) is True
    assert calls == [("killpg", 1234, 0)]

    # execute_worker_without_retry forwards kwargs when worker accepts **kwargs (kills M0083, M0084).
    seen_kw: list[dict[str, object]] = []

    class _KwWorker:
        def execute(self, request: object, ctx: object, handle: object, **kwargs: object) -> str:
            seen_kw.append(dict(kwargs))
            return "ok-kw"

    assert gate.execute_worker_without_retry(_KwWorker(), N(), N(), N(), extra="v1") == "ok-kw"
    assert seen_kw == [{"extra": "v1"}]

    class _NoKwWorker:
        def execute(self, request: object, ctx: object, handle: object) -> str:
            return "ok-nokw"

    assert gate.execute_worker_without_retry(_NoKwWorker(), N(), N(), N(), extra="ignored") == "ok-nokw"

    # execute_worker_with_gate forwards all fields and exact defaults (kills M0087..M0098).
    recorded: list[tuple[tuple[object, ...], dict[str, object]]] = []

    class _SpyGate(ReferenceExecutionGate):
        def execute(self, *args: object, **kwargs: object) -> str:  # type: ignore[override]
            recorded.append((args, dict(kwargs)))
            return "forwarded"

    spy = object.__new__(_SpyGate)
    req = N(id="r1")
    wrk = _NoKwWorker()
    assert spy.execute_worker_with_gate(wrk, req, None, None) == "forwarded"
    assert len(recorded) == 1
    assert recorded[0][0] == (req,)
    assert recorded[0][1] == {
        "worker": wrk,
        "argv": None,
        "allow_write": False,
        "allow_network": False,
        "env": None,
        "timeout_ms": 30_000,
        "max_output_bytes": 1_000_000,
    }

    assert spy.execute_worker_with_gate(
        wrk,
        req,
        None,
        None,
        argv=["echo", "hi"],
        allow_write=True,
        allow_network=True,
        env={"A": "1"},
        timeout_ms=1234,
        max_output_bytes=5678,
    ) == "forwarded"
    assert recorded[1][1] == {
        "worker": wrk,
        "argv": ["echo", "hi"],
        "allow_write": True,
        "allow_network": True,
        "env": {"A": "1"},
        "timeout_ms": 1234,
        "max_output_bytes": 5678,
    }

    assert spy.execute_worker_with_gate(wrk, req, None, None, write_paths=["out.txt"]) == "forwarded"
    assert recorded[2][1]["allow_write"] is True


def test_traceability_enums_frozen_and_default_modes_behavioural_kills() -> None:
    """Kill traceability.py M0006/7/8/10/11, M0066, M0084, M0085, M0151, M0188."""
    assert NodeKind.REQUIREMENT.value == "REQUIREMENT"
    assert NodeKind.ACCEPTANCE_CRITERION.value == "ACCEPTANCE_CRITERION"
    assert NodeKind.VERIFICATION_STEP.value == "VERIFICATION_STEP"
    assert NodeKind.TEST.value == "TEST"
    assert NodeKind.EVIDENCE.value == "EVIDENCE"
    assert NodeKind.OBLIGATION.value == "OBLIGATION"

    tl = TraceLink(link_type=LinkType.REQUIREMENT_TO_ACCEPTANCE, source="REQ-1", destination="AC-1")
    with pytest.raises(FrozenInstanceError):
        tl.source = "REQ-2"  # type: ignore[misc]

    tn = TraceNode(node_id="REQ-1", kind=NodeKind.REQUIREMENT)
    with pytest.raises(FrozenInstanceError):
        tn.node_id = "REQ-2"  # type: ignore[misc]

    # Default mode="realized" differs from "" on realized-only chain ending at TEST-1 (no EV/OBL).
    links = (
        TraceLink(LinkType.REQUIREMENT_TO_ACCEPTANCE, "REQ-1", "AC-1"),
        TraceLink(LinkType.ACCEPTANCE_TO_VERIFICATION, "AC-1", "VS-1"),
        TraceLink(LinkType.VERIFICATION_TO_TEST, "VS-1", "TEST-1"),
    )
    orphans_default = detect_orphan_nodes(["REQ-1", "AC-1", "VS-1", "TEST-1"], links)
    assert orphans_default == {"TEST-1"}

    ratio_default, covered_default, stale_default = compute_chain_coverage(
        ["REQ-1"], ["OBL-1"], links, lambda _: True
    )
    assert ratio_default == 0.0
    assert covered_default == set()
    assert stale_default == set()

    spec = {
        "nodes": ["REQ-1", "AC-1", "VS-1", "TEST-1"],
        "links": [
            {"link_type": "REQUIREMENT_TO_ACCEPTANCE", "source": "REQ-1", "destination": "AC-1"},
            {"link_type": "ACCEPTANCE_TO_VERIFICATION", "source": "AC-1", "destination": "VS-1"},
            {"link_type": "VERIFICATION_TO_TEST", "source": "VS-1", "destination": "TEST-1"},
        ],
    }
    out_default = evaluate_f6_traceability(spec, freshness_predicate=lambda _: True)
    assert out_default.state is GateState.MISSING
    assert out_default.must_id in ("PD-F6-001", "PD-F6-002", "PD-F6-004")


def test_predicate_evaluator_flag_type_guards_behavioural_kills() -> None:
    """Kill predicate_evaluator.py M1371, M1373, M1374, M1375."""
    for flag_name in (
        "budget_expired",
        "complete_search",
        "satisfying_assignment_found",
        "valid_satisfying_assignment",
        "complete_bounded_evaluation",
    ):
        ev = {
            "base_result": "SAT",
            flag_name: "not-a-bool",
        }
        out = evaluate_pd_f2_003_reference_evaluator_budget(ev, authority=QUALIFIED_EVALUATOR_BOUNDARY)
        assert out.state is GateState.MISSING
        assert out.must_id == "PD-F2-003"
        assert flag_name in out.detail


def test_registry_adapters_discriminator_tables_behavioural_kills() -> None:
    """Kill all 36 registry_adapters.py _F{1,4,5,6,7}_DISCRIMINATORS mutants behaviourally."""
    expected_tables = [
        (
            ra._F1_DISCRIMINATORS,
            {
                "PD-F1-002": ("independent_verifier_id",),
                "PD-F1-003": ("required_representation",),
                "PD-F1-004": ("adapter_adequacy_verified",),
                "PD-F1-005": ("confirmed_artifact", "structural_diff_procedure"),
            },
        ),
        (
            ra._F4_DISCRIMINATORS,
            {
                "PD-F4-001": ("lane_selection_mode",),
                "PD-F4-002": ("floor_enforcement_checked",),
                "PD-F4-003": ("f1_artifact_class", "f1_required_representation", "ddl_present"),
                "PD-F4-004": ("depth", "budget_exhausted"),
                "PD-F4-005": ("replayed_profile_revision", "recorded_lane"),
            },
        ),
        (
            ra._F5_DISCRIMINATORS,
            {
                "PD-F5-002": ("checks",),
                "PD-F5-003": ("timeout_ms", "elapsed_ms", "budget_exhausted"),
                "PD-F5-004": ("relevant_input_digests", "pinned_evaluator_version"),
                "PD-F5-005": ("skill_added_checks", "kernel_execution_gate", "kernel_decision"),
            },
        ),
        (
            ra._F6_DISCRIMINATORS,
            {
                "PD-F6-001": ("typed_links_checked",),
                "PD-F6-002": ("orphan_detection_checked",),
                "PD-F6-003": ("link_stability_checked",),
                "PD-F6-004": ("computed_coverage_checked",),
                "PD-F6-005": ("freshness_checked",),
                "PD-F6-006": ("coverage_mode_checked",),
            },
        ),
        (
            ra._F7_DISCRIMINATORS,
            {
                "PD-F7-001": ("claim_structure_checked",),
                "PD-F7-002": ("behavioral_evidence_checked",),
                "PD-F7-003": ("dependency_resolution_checked",),
                "PD-F7-004": ("pre_delta_symbol_checked",),
                "PD-F7-005": ("claim_type_registry_checked",),
            },
        ),
    ]
    for actual, expected in expected_tables:
        assert actual == expected
        all_mids = list(expected.keys())
        for mid in all_mids:
            # Verify each foreign discriminator key is rejected behaviourally by _reject_sibling_keys.
            own = set(expected[mid])
            for other_mid, keys in expected.items():
                if other_mid == mid:
                    continue
                for key in keys:
                    if key in own:
                        continue
                    out = ra._reject_sibling_keys(mid, {key: True}, actual)
                    assert out is not None
                    assert out.state is GateState.MISSING
                    assert out.must_id == mid
                    assert key in out.detail
