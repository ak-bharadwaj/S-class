"""Fast pure unit tests for src/sclass/lifecycle/t0_inputs.py (zero bwrap, zero subprocess)."""
from __future__ import annotations

import pathlib
import sys
from types import SimpleNamespace

import pytest

_ROOT = pathlib.Path(__file__).resolve().parents[2]
for _p in (_ROOT / "10-CONFORMANCE", _ROOT / "20-RUNTIME"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import sclass_runtime_v6_0_1 as R  # noqa: E402
import sclass_semantics_v6_0_1 as S  # noqa: E402

from sclass.lifecycle.collectors.digests import digest_bytes
from sclass.lifecycle.phases.base import GateOutput, GateState, PhaseResult
from sclass.lifecycle.t0_inputs import (
    build_derived_gate_records,
    build_t0_gate_meta,
    derive_delta_seqs,
    derive_execution_gate_auth,
    derive_independence_and_floor,
    derive_t0_gate_inputs,
    derive_test_contract_facts,
    parse_junit_facts,
)

_EMPTY_JUNIT = {
    "parse_ok": False,
    "testcase_count": 0,
    "failed_ids": [],
    "error_ids": [],
    "errors": 0,
    "skipped": 0,
    "failure_classes": {},
    "primary_failure_class": "",
}


def test_parse_junit_facts_all_branches() -> None:
    assert parse_junit_facts(b"") == _EMPTY_JUNIT
    assert parse_junit_facts(b"   \n  ") == _EMPTY_JUNIT
    assert parse_junit_facts(b"<broken") == _EMPTY_JUNIT
    assert parse_junit_facts(b"<testsuite/>") == _EMPTY_JUNIT

    xml = (
        b'<testsuite tests="4">'
        b'<testcase classname="mod_b" name="test_fail_b"><failure type="ValueError">b</failure></testcase>'
        b'<testcase classname="mod_a" name="test_fail_a"><failure type="AssertionError">a</failure></testcase>'
        b'<testcase classname="mod_c" name="test_err"><error type="ImportError">e</error></testcase>'
        b'<testcase classname="mod_d" name="test_skip"><skipped/></testcase>'
        b"</testsuite>"
    )
    assert parse_junit_facts(xml) == {
        "parse_ok": True,
        "testcase_count": 4,
        "failed_ids": ["mod_a::test_fail_a", "mod_b::test_fail_b"],
        "error_ids": ["mod_c::test_err"],
        "errors": 1,
        "skipped": 1,
        "failure_classes": {
            "mod_a::test_fail_a": "AssertionError",
            "mod_b::test_fail_b": "ValueError",
        },
        "primary_failure_class": "AssertionError",
    }

    green = b'<testsuite tests="1"><testcase classname="mod_a" name="test_ok"/></testsuite>'
    assert parse_junit_facts(green) == {
        "parse_ok": True,
        "testcase_count": 1,
        "failed_ids": [],
        "error_ids": [],
        "errors": 0,
        "skipped": 0,
        "failure_classes": {},
        "primary_failure_class": "",
    }


def test_parse_junit_facts_missing_failure_type_and_blank_classname() -> None:
    xml = b'<testsuite><testcase name="solo"><failure>boom</failure></testcase></testsuite>'
    assert parse_junit_facts(xml) == {
        "parse_ok": True,
        "testcase_count": 1,
        "failed_ids": ["solo"],
        "error_ids": [],
        "errors": 0,
        "skipped": 0,
        "failure_classes": {"solo": ""},
        "primary_failure_class": "",
    }


def test_derive_test_contract_facts_all_branches() -> None:
    bad = {"designed_class": "", "is_executable": False, "finite_domain": False, "is_prose_only": True}
    assert derive_test_contract_facts("def broken(:\n", "mod::test_norm") == bad
    assert derive_test_contract_facts("def other():\n    pass\n", "mod::test_norm") == bad

    assert derive_test_contract_facts("def test_norm():\n    assert 1 == 1\n", "mod::test_norm") == {
        "designed_class": "AssertionError",
        "is_executable": True,
        "finite_domain": True,
        "is_prose_only": False,
    }
    assert derive_test_contract_facts(
        "async def test_norm():\n    while False:\n        raise ValueError('x')\n",
        "mod::test_norm",
    ) == {
        "designed_class": "ValueError",
        "is_executable": True,
        "finite_domain": False,
        "is_prose_only": False,
    }
    # First raise wins; bare raise Name works
    assert derive_test_contract_facts(
        "def test_norm():\n    raise TypeError\n    raise KeyError\n",
        "mod::test_norm",
    ) == {
        "designed_class": "TypeError",
        "is_executable": True,
        "finite_domain": True,
        "is_prose_only": False,
    }
    # Non-constant expr stmt is not prose-only even without assert/raise
    assert derive_test_contract_facts("def test_norm():\n    print(1)\n", "mod::test_norm") == {
        "designed_class": "",
        "is_executable": False,
        "finite_domain": True,
        "is_prose_only": False,
    }
    # Constant docstring only is prose-only
    assert derive_test_contract_facts("def test_norm():\n    'prose only'\n", "mod::test_norm") == {
        "designed_class": "",
        "is_executable": False,
        "finite_domain": True,
        "is_prose_only": True,
    }
    # Bare raise without exc is not treated as executable
    assert derive_test_contract_facts("def test_norm():\n    raise\n", "mod::test_norm") == {
        "designed_class": "",
        "is_executable": False,
        "finite_domain": True,
        "is_prose_only": True,
    }


def test_derive_delta_seqs_auth_and_floor() -> None:
    evs = [
        SimpleNamespace(event_type=R.EventType.POLICY_ACTIVATED, aggregate_id="d-test", event_sequence=2),
        SimpleNamespace(event_type=R.EventType.VERIFIED_WORKSPACE_DELTA_RECORDED, aggregate_id="d-test", event_sequence=6),
        SimpleNamespace(event_type=R.EventType.VERIFIED_WORKSPACE_DELTA_RECORDED, aggregate_id="d-impl", event_sequence=7),
        SimpleNamespace(event_type=R.EventType.VERIFIED_WORKSPACE_DELTA_RECORDED, aggregate_id="other", event_sequence=99),
    ]
    assert derive_delta_seqs(evs, "d-test", "d-impl") == (6, 7)
    assert derive_delta_seqs([], "d-test", "d-impl") == (0, 0)

    allow_dec = SimpleNamespace(decision=S.AuthorizationState.ALLOW)
    deny_dec = SimpleNamespace(decision=S.AuthorizationState.DENY)
    assert derive_execution_gate_auth(
        SimpleNamespace(authorization_decisions={"dec-1": allow_dec}, leases={"lease-1": object()}),
        "dec-1", "lease-1",
    ) == (True, "state:authorization_decisions[dec-1]+leases[lease-1]")
    assert derive_execution_gate_auth(
        SimpleNamespace(authorization_decisions={"dec-1": allow_dec}, leases={}),
        "dec-1", "lease-1",
    ) == (False, "state:authorization_decisions[dec-1]:NO_LEASE")
    assert derive_execution_gate_auth(
        SimpleNamespace(authorization_decisions={"dec-1": deny_dec}, leases={"lease-1": object()}),
        "dec-1", "lease-1",
    ) == (False, "state:authorization_decisions[dec-1]:MISSING")
    assert derive_execution_gate_auth(SimpleNamespace(), "dec-1", "lease-1") == (
        False, "state:authorization_decisions[dec-1]:MISSING",
    )

    # Test every single one of the 5 independence dimensions individually
    for idx in range(5):
        vals = [S.IndependenceLevel.NONE] * 5
        vals[idx] = S.IndependenceLevel.WEAK
        ip = S.IndependenceProfile(*vals)
        pol = SimpleNamespace(risk_mapping=SimpleNamespace(control_profiles={S.RiskTier.LOW: SimpleNamespace(required_independence=ip)}))
        lvl, flr, src = derive_independence_and_floor("D3", SimpleNamespace(active_policy=pol), S.RiskTier.LOW)
        assert (lvl, flr, src) == (1, 2, "f4:BUDGET_TABLE[D3]+state:active_policy.control_profiles[LOW]")

    # Zero-profile, missing tier, missing policy, unknown depth
    zero_ip = S.IndependenceProfile(*([S.IndependenceLevel.NONE] * 5))
    pol_zero = SimpleNamespace(risk_mapping=SimpleNamespace(control_profiles={S.RiskTier.LOW: SimpleNamespace(required_independence=zero_ip)}))
    assert derive_independence_and_floor("D1", SimpleNamespace(active_policy=pol_zero), S.RiskTier.LOW) == (
        0, 0, "f4:BUDGET_TABLE[D1]+state:active_policy.control_profiles[LOW]",
    )
    assert derive_independence_and_floor("D3", SimpleNamespace(active_policy=pol_zero), S.RiskTier.HIGH) == (
        0, 2, "f4:BUDGET_TABLE[D3]+state:active_policy.control_profiles[HIGH]",
    )
    assert derive_independence_and_floor("D99", SimpleNamespace(active_policy=None), S.RiskTier.LOW) == (
        0, 0, "f4:BUDGET_TABLE[D99]+state:active_policy.control_profiles[LOW]",
    )


def _sample_kwargs(**overrides):
    test_src = "from t0_target import normalize_repo_relpath\ndef test_norm():\n    assert normalize_repo_relpath('a//b') == 'a/b'\n"
    test_bytes = test_src.encode("utf-8")
    target_bytes = b"def normalize_repo_relpath(raw: str) -> str:\n    return raw.replace('//', '/')\n"
    red_xml = (
        b'<testsuite tests="1" failures="1">'
        b'<testcase classname="test_target" name="test_norm">'
        b'<failure type="AssertionError">x</failure>'
        b"</testcase></testsuite>"
    )
    g1_out = {"total": 1, "failed_ids": [], "error_ids": [], "skipped": 0, "valid_red": False}
    kw = dict(
        raw_digests={
            "pytest_red_junit": digest_bytes(red_xml),
            "pytest_green_junit_1": digest_bytes(b"green-xml-1"),
            "pytest_green_junit_2": digest_bytes(b"green-xml-2"),
            "t0_red_result": digest_bytes(b"red-res"),
            "t0_green_result_1": digest_bytes(b"g1-res"),
            "t0_green_result_2": digest_bytes(b"g2-res"),
            "t0_exec_outcome": digest_bytes(b"exec"),
        },
        red_res={"verdict": "FAIL", "reason": "junit_failures"},
        green_res_1={"verdict": "PASS", "adapter_digest": digest_bytes(b"ad"), "canonical_output": g1_out},
        green_res_2={"verdict": "PASS", "adapter_digest": digest_bytes(b"ad"), "canonical_output": g1_out},
        red_junit_bytes=red_xml,
        test_source_now=test_src,
        test_file_bytes=test_bytes,
        red_test_digest=digest_bytes(test_bytes),
        target_impl_bytes=target_bytes,
        post_delta_symbols={"normalize_repo_relpath"},
        events=[
            SimpleNamespace(event_type=R.EventType.VERIFIED_WORKSPACE_DELTA_RECORDED, aggregate_id="delta-t0-tests", event_sequence=5),
            SimpleNamespace(event_type=R.EventType.VERIFIED_WORKSPACE_DELTA_RECORDED, aggregate_id="delta-t0-impl", event_sequence=6),
        ],
        state=SimpleNamespace(
            authorization_decisions={"dec-t0": SimpleNamespace(decision=S.AuthorizationState.ALLOW)},
            leases={"lease-t0": object()},
            evidence={"ev-t0": SimpleNamespace(verdict="SATISFIED")},
            active_policy=None,
        ),
        exec_outcome=SimpleNamespace(gate_result="EXECUTED", observation_id="obs-1"),
        adapter_name="pytest",
        adapter_category="contract testers",
        depth="D1",
        task_id="t0-task",
        test_id="test_target::test_norm",
        target_rel="src/sclass/lifecycle/t0_target.py",
        test_delta_id="delta-t0-tests",
        impl_delta_id="delta-t0-impl",
        decision_id="dec-t0",
        lease_id="lease-t0",
        evidence_id="ev-t0",
        obligation_id="obl-t0",
        release_id="rel-t0",
        claimed_symbol="normalize_repo_relpath",
    )
    kw.update(overrides)
    return kw


def test_derive_t0_gate_inputs_and_meta_exact_equality() -> None:
    kw = _sample_kwargs()
    d = derive_t0_gate_inputs(**kw)
    raw = kw["raw_digests"]
    red_test_dig = kw["red_test_digest"]
    code_dig = digest_bytes(kw["target_impl_bytes"])
    ev_dig = digest_bytes(repr(sorted(kw["green_res_1"]["canonical_output"].items())).encode("utf-8"))
    ad_dig = kw["green_res_1"]["adapter_digest"]

    assert d == {
        "test_delta_seq": 5,
        "impl_delta_seq": 6,
        "red_valid": True,
        "red_failure_class": "AssertionError",
        "designed_class": "AssertionError",
        "harness_error": False,
        "skipped_or_xfail": False,
        "red_timeout": False,
        "unstable_flaky": False,
        "is_exec": True,
        "finite_dom": True,
        "is_prose": False,
        "adapter_name": "pytest",
        "adapter_digest": ad_dig,
        "adapter_category": "contract testers",
        "red_test_digest": red_test_dig,
        "green_test_digest": red_test_dig,
        "bound_test_input_set": {"primary": red_test_dig},
        "adapter_structured_result": {"failed_test": "test_target::test_norm", "failure_reason": "AssertionError"},
        "designed_test_tuple": ("test_target::test_norm", "AssertionError"),
        "agent_assertion_used": False,
        "has_gate_auth": True,
        "gate_auth_src": "state:authorization_decisions[dec-t0]+leases[lease-t0]",
        "task_id": "t0-task",
        "target_rel": "src/sclass/lifecycle/t0_target.py",
        "is_out_of_scope": False,
        "delta_files": ["src/sclass/lifecycle/t0_target.py"],
        "declared_scope": {"src/sclass/lifecycle/t0_target.py"},
        "claimed_symbols": ["normalize_repo_relpath"],
        "claimed_symbol": "normalize_repo_relpath",
        "post_delta_symbols": {"normalize_repo_relpath"},
        "p6_tests_frozen_invoked": True,
        "p6_modifies_test_input_set": False,
        "ev_identity_bound": True,
        "current_target_bound": True,
        "current_step_bound": True,
        "ind_level": 0,
        "req_floor": 0,
        "floor_src": "f4:BUDGET_TABLE[D1]+state:active_policy.control_profiles[LOW]",
        "evidence_digest": ev_dig,
        "current_code_digest": code_dig,
        "raw_result_digest": raw["pytest_green_junit_1"],
        "is_stale": True,
        "rerun_results": ["PASS", "PASS"],
        "has_exec_claim": True,
        "has_struct_results": True,
        "all_green_pass": True,
        "raw_digests": dict(raw),
        "depth": "D1",
        "test_delta_id": "delta-t0-tests",
        "impl_delta_id": "delta-t0-impl",
        "evidence_id": "ev-t0",
        "obligation_id": "obl-t0",
        "release_id": "rel-t0",
    }
    assert len({d["current_code_digest"], d["evidence_digest"], d["raw_result_digest"]}) == 3

    r6 = PhaseResult("P6", GateState.MISSING, (), {"receipt_source": "kernel_receipt", "kernel_denied": False, "kernel_receipt_digest": "sha256:r"})
    r7 = PhaseResult("P7", GateState.MISSING, (), {"adapter_qualified": False, "closure_source": "state:obligations"})
    r10 = PhaseResult("P10", GateState.MISSING, (), {"kernel_verdict": "READY"})
    meta = build_t0_gate_meta(d, r6, r7, r10)
    red_dig = raw["pytest_red_junit"]
    g1_dig = raw["pytest_green_junit_1"]
    g2_dig = raw["pytest_green_junit_2"]
    assert meta == {
        "PD-CH2-033": {
            "values": {"test_delta_seq": 5, "impl_delta_seq": 6},
            "sources": {"test_delta_seq": "event:seq:5:delta-t0-tests", "impl_delta_seq": "event:seq:6:delta-t0-impl"},
        },
        "PD-CH2-034": {
            "values": {
                "run_failed_designed_test": True,
                "failure_class": "AssertionError",
                "designed_class": "AssertionError",
                "harness_error": False,
                "skipped_or_xfail": False,
                "timeout": False,
                "unstable_flaky": False,
            },
            "sources": {
                "run_failed_designed_test": f"junit:pytest_red_junit:{red_dig}",
                "failure_class": f"junit:pytest_red_junit:{red_dig}",
                "designed_class": f"ast:test_target.py:{red_test_dig}",
                "harness_error": f"junit:pytest_red_junit:{red_dig}",
                "skipped_or_xfail": f"junit:pytest_red_junit:{red_dig}",
                "timeout": f"adapter:t0_red_result:{raw['t0_red_result']}",
                "unstable_flaky": f"adapter:reruns:{g1_dig},{g2_dig}",
            },
        },
        "PD-CH2-035": {
            "values": {"is_executable_f1_f2": True, "finite_domain": True, "is_prose_only": False},
            "sources": {
                "is_executable_f1_f2": f"ast:test_target.py:{red_test_dig}",
                "finite_domain": f"ast:test_target.py:{red_test_dig}",
                "is_prose_only": f"ast:test_target.py:{red_test_dig}",
            },
        },
        "PD-CH2-036": {
            "values": {"adapter_name": "pytest", "adapter_digest": ad_dig, "category": "contract testers"},
            "sources": {
                "adapter_name": "adapter:pytest_adapter_v1.ADAPTER_ID",
                "adapter_digest": f"adapter:t0_green_result_1:{raw['t0_green_result_1']}",
                "category": "adapter:pytest_adapter_v1.ADAPTER_CATEGORY",
            },
        },
        "PD-CH2-046": {
            "values": {"primary_test_digest": red_test_dig, "bound_test_input_set": {"primary": red_test_dig}},
            "sources": {
                "primary_test_digest": f"file:test_target.py:red:{red_test_dig}",
                "bound_test_input_set": f"file:test_target.py:red:{red_test_dig}",
            },
        },
        "PD-CH2-047": {
            "values": {
                "adapter_structured_result": {"failed_test": "test_target::test_norm", "failure_reason": "AssertionError"},
                "designed_test_tuple": ["test_target::test_norm", "AssertionError"],
                "agent_assertion_used": False,
            },
            "sources": {
                "adapter_structured_result": f"junit:pytest_red_junit:{red_dig}",
                "designed_test_tuple": f"ast:test_target.py:{red_test_dig}",
                "agent_assertion_used": f"junit:pytest_red_junit:{red_dig}",
            },
        },
        "PD-CH2-037": {
            "values": {"has_execution_gate_auth": True, "task_id": "t0-task", "scope": "src/sclass/lifecycle/t0_target.py"},
            "sources": {
                "has_execution_gate_auth": "state:authorization_decisions[dec-t0]+leases[lease-t0]",
                "task_id": "const:t0-task",
                "scope": f"file:src/sclass/lifecycle/t0_target.py:{code_dig}",
            },
        },
        "PD-CH2-038": {
            "values": {
                "is_out_of_scope": False,
                "delta_files": ["src/sclass/lifecycle/t0_target.py"],
                "declared_scope": ["src/sclass/lifecycle/t0_target.py"],
            },
            "sources": {
                "is_out_of_scope": f"file:src/sclass/lifecycle/t0_target.py:{code_dig}",
                "delta_files": "state:verified_deltas[delta-t0-impl]",
                "declared_scope": f"file:src/sclass/lifecycle/t0_target.py:{code_dig}",
            },
        },
        "PD-CH2-039": {
            "values": {"claimed_symbols": ["normalize_repo_relpath"], "post_delta_symbols": ["normalize_repo_relpath"]},
            "sources": {
                "claimed_symbols": "const:normalize_repo_relpath",
                "post_delta_symbols": f"ast:t0_target.py:{code_dig}",
            },
        },
        "PD-CH2-040": {
            "values": {"receipt_source": "kernel_receipt", "kernel_denied": False, "kernel_receipt_digest": "sha256:r"},
            "sources": {
                "receipt_source": "state:verified_deltas[delta-t0-impl]+exec_outcome",
                "kernel_denied": f"exec_outcome:{raw['t0_exec_outcome']}",
                "kernel_receipt_digest": "state:verified_deltas[delta-t0-impl]",
            },
        },
        "PD-CH2-048": {
            "values": {
                "p6_tests_frozen_invoked": True,
                "p6_modifies_test_input_set": False,
                "red_test_digest": red_test_dig,
                "green_test_digest": red_test_dig,
            },
            "sources": {
                "p6_tests_frozen_invoked": "file:test_target.py:red_vs_green",
                "p6_modifies_test_input_set": f"file:test_target.py:green:{red_test_dig}",
                "red_test_digest": f"file:test_target.py:red:{red_test_dig}",
                "green_test_digest": f"file:test_target.py:green:{red_test_dig}",
            },
        },
        "PD-CH2-041": {
            "values": {"evidence_identity_bound": True, "current_target_bound": True, "current_step_bound": True},
            "sources": {
                "evidence_identity_bound": "state:evidence[ev-t0]",
                "current_target_bound": f"file:t0_target.py:{code_dig}",
                "current_step_bound": f"adapter:t0_green_result_1:{raw['t0_green_result_1']}",
            },
        },
        "PD-CH2-042": {
            "values": {"adapter_name": "pytest", "adapter_digest": ad_dig, "adapter_qualified": False},
            "sources": {
                "adapter_name": "adapter:pytest_adapter_v1.ADAPTER_ID",
                "adapter_digest": f"adapter:t0_green_result_1:{raw['t0_green_result_1']}",
                "adapter_qualified": "registry:product/qualification/qualified_adapters.json",
            },
        },
        "PD-CH2-043": {
            "values": {"independence_level": 0, "required_floor": 0, "depth": "D1"},
            "sources": {
                "independence_level": "f4:BUDGET_TABLE[D1]+state:active_policy.control_profiles[LOW]",
                "required_floor": "f4:BUDGET_TABLE[D1]+state:active_policy.control_profiles[LOW]",
                "depth": "const:D1",
            },
        },
        "PD-CH2-044": {
            "values": {"evidence_digest": ev_dig, "current_code_digest": code_dig, "is_stale": True},
            "sources": {
                "evidence_digest": f"adapter:t0_green_result_1:{raw['t0_green_result_1']}",
                "current_code_digest": f"file:t0_target.py:{code_dig}",
                "is_stale": "file:test_target.py+t0_target.py",
            },
        },
        "PD-CH2-045": {
            "values": {"closure_source": "state:obligations"},
            "sources": {"closure_source": "state:evidence[ev-t0]+obligations[obl-t0]"},
        },
        "PD-CH2-050": {
            "values": {"rerun_results": ["PASS", "PASS"]},
            "sources": {"rerun_results": f"raw:pytest_green_junit_1,pytest_green_junit_2:{g1_dig},{g2_dig}"},
        },
        "PD-CH4-002": {
            "values": {"has_execution_claim": True, "has_structured_results": True, "raw_result_digest": g1_dig},
            "sources": {
                "has_execution_claim": f"exec_outcome:{raw['t0_exec_outcome']}",
                "has_structured_results": f"adapter:t0_green_result_1:{raw['t0_green_result_1']}",
                "raw_result_digest": f"raw:pytest_green_junit_1:{g1_dig}",
            },
        },
        "PD-CH2-053": {
            "values": {"release_id": "rel-t0", "kernel_verdict": "READY", "product_checks_pass": True},
            "sources": {
                "release_id": "state:release_evaluations[rel-t0]",
                "kernel_verdict": "state:release_evaluations[rel-t0]",
                "product_checks_pass": f"raw:pytest_green_junit_1,pytest_green_junit_2:{g1_dig},{g2_dig}",
            },
        },
    }


def test_derive_t0_gate_inputs_negative_and_edge_cases() -> None:
    # Timeout + bad junit + missing green verdicts + missing state + modified green test
    d_bad = derive_t0_gate_inputs(**_sample_kwargs(
        red_res={"verdict": "FAIL", "reason": "timeout"},
        green_res_1={"verdict": "", "adapter_digest": "", "canonical_output": {}},
        green_res_2={"verdict": "FAIL", "adapter_digest": "", "canonical_output": {}},
        red_junit_bytes=b"",
        test_file_bytes=b"changed",
        target_impl_bytes=b"",
        state=SimpleNamespace(evidence={}),
        exec_outcome=None,
        raw_digests={},
    ))
    assert d_bad["red_timeout"] is True
    assert d_bad["red_valid"] is False
    assert d_bad["harness_error"] is True
    assert d_bad["agent_assertion_used"] is True
    assert d_bad["rerun_results"] == ["MISSING", "FAIL"]
    assert d_bad["unstable_flaky"] is True
    assert d_bad["all_green_pass"] is False
    assert d_bad["adapter_digest"] == ""
    assert d_bad["raw_result_digest"] == ""
    assert d_bad["adapter_structured_result"] == {"failed_test": "", "failure_reason": ""}
    assert d_bad["p6_modifies_test_input_set"] is True
    assert d_bad["ev_identity_bound"] is False
    assert d_bad["current_target_bound"] is False
    assert d_bad["current_step_bound"] is False
    assert d_bad["has_exec_claim"] is False
    assert d_bad["has_struct_results"] is False
    assert d_bad["is_stale"] is True

    # Red test digest empty -> p6_tests_frozen_invoked is False
    d_no_red = derive_t0_gate_inputs(**_sample_kwargs(red_test_digest=""))
    assert d_no_red["p6_tests_frozen_invoked"] is False

    # Green test 1 has verdict PASS but no adapter digest -> current_step_bound False
    d_no_ad = derive_t0_gate_inputs(**_sample_kwargs(
        green_res_1={"verdict": "PASS", "adapter_digest": "", "canonical_output": {"x": 1}},
    ))
    assert d_no_ad["current_step_bound"] is False
    assert d_no_ad["has_struct_results"] is True

    # Empty junit error count > 0 with valid XML -> harness_error True
    err_xml = b'<testsuite><testcase classname="a" name="b"><error type="E">boom</error></testcase></testsuite>'
    d_err = derive_t0_gate_inputs(**_sample_kwargs(red_junit_bytes=err_xml))
    assert d_err["harness_error"] is True
    assert d_err["agent_assertion_used"] is False

    # Skipped junit -> skipped_or_xfail True
    skip_xml = b'<testsuite><testcase classname="a" name="b"><skipped/></testcase></testsuite>'
    d_skip = derive_t0_gate_inputs(**_sample_kwargs(red_junit_bytes=skip_xml))
    assert d_skip["skipped_or_xfail"] is True

    # Missing raw_digests keys produce empty strings in build_t0_gate_meta
    r6 = PhaseResult("P6", GateState.MISSING, (), {})
    r7 = PhaseResult("P7", GateState.MISSING, (), {})
    r10 = PhaseResult("P10", GateState.MISSING, (), {})
    meta_empty = build_t0_gate_meta(d_bad, r6, r7, r10)
    assert meta_empty["PD-CH2-034"]["sources"]["run_failed_designed_test"] == "junit:pytest_red_junit:"
    assert meta_empty["PD-CH2-034"]["sources"]["timeout"] == "adapter:t0_red_result:"
    assert meta_empty["PD-CH2-034"]["sources"]["unstable_flaky"] == "adapter:reruns:,"
    assert meta_empty["PD-CH2-036"]["sources"]["adapter_digest"] == "adapter:t0_green_result_1:"
    assert meta_empty["PD-CH2-040"]["sources"]["kernel_denied"] == "exec_outcome:"


def test_build_derived_gate_records_positive_and_errors() -> None:
    pr = PhaseResult(
        "P6",
        GateState.SATISFIED,
        (("PD-CH2-037", GateOutput(state=GateState.SATISFIED, must_id="PD-CH2-037", detail="ok")),),
        {},
    )
    recs = build_derived_gate_records(
        (pr,),
        {"PD-CH2-037": {"values": {"a": 1}, "sources": {"a": "src:a"}}},
        "REHEARSAL",
    )
    assert recs == [{
        "must_id": "PD-CH2-037",
        "state": "SATISFIED",
        "inputs": {"a": 1, "_sources": {"a": "src:a"}},
        "output": {"state": "SATISFIED", "detail": "ok"},
        "authority_mode": "REHEARSAL",
    }]
    with pytest.raises(ValueError, match="missing derived inputs/sources"):
        build_derived_gate_records((pr,), {}, "REHEARSAL")
    with pytest.raises(ValueError, match="missing derived inputs/sources"):
        build_derived_gate_records((pr,), {"PD-CH2-037": {"values": {}, "sources": {"a": "s"}}}, "REHEARSAL")
    with pytest.raises(ValueError, match="missing derived inputs/sources"):
        build_derived_gate_records((pr,), {"PD-CH2-037": {"values": {"a": 1}, "sources": {}}}, "REHEARSAL")


def test_t0_inputs_targeted_survivor_kills() -> None:
    # Kills M0103: raise with non-Name node (Attribute / Call to Attribute) must not crash or match ast.Name
    assert derive_test_contract_facts("def test_norm():\n    raise mod.CustomError()\n", "mod::test_norm") == {
        "designed_class": "",
        "is_executable": False,
        "finite_domain": True,
        "is_prose_only": True,
    }
    assert derive_test_contract_facts("def test_norm():\n    raise mod.err\n", "mod::test_norm") == {
        "designed_class": "",
        "is_executable": False,
        "finite_domain": True,
        "is_prose_only": True,
    }

    # Kills M0122: non-delta event with higher sequence AFTER real delta must be ignored
    evs = [
        SimpleNamespace(event_type=R.EventType.VERIFIED_WORKSPACE_DELTA_RECORDED, aggregate_id="d-test", event_sequence=6),
        SimpleNamespace(event_type=R.EventType.POLICY_ACTIVATED, aggregate_id="d-test", event_sequence=99),
        SimpleNamespace(event_type=R.EventType.VERIFIED_WORKSPACE_DELTA_RECORDED, aggregate_id="d-impl", event_sequence=7),
        SimpleNamespace(event_type=R.EventType.POLICY_ACTIVATED, aggregate_id="d-impl", event_sequence=100),
    ]
    assert derive_delta_seqs(evs, "d-test", "d-impl") == (6, 7)

    # Kills M0128: missing event_sequence attribute defaults to 0 (not 1)
    evs_no_seq = [SimpleNamespace(event_type=R.EventType.VERIFIED_WORKSPACE_DELTA_RECORDED, aggregate_id="d-test")]
    assert derive_delta_seqs(evs_no_seq, "d-test", "d-impl") == (0, 0)

    # Kills M0199/M0200/M0201: errors, timeout, skipped individually invalidate red even with expected failed_test_id
    xml_err_and_fail = (
        b'<testsuite><testcase classname="test_target" name="test_norm">'
        b'<failure type="AssertionError">x</failure>'
        b'<error type="RuntimeError">e</error>'
        b"</testcase></testsuite>"
    )
    assert derive_t0_gate_inputs(**_sample_kwargs(red_junit_bytes=xml_err_and_fail))["red_valid"] is False

    xml_skip_and_fail = (
        b'<testsuite><testcase classname="test_target" name="test_norm">'
        b'<failure type="AssertionError">x</failure>'
        b"<skipped/>"
        b"</testcase></testsuite>"
    )
    assert derive_t0_gate_inputs(**_sample_kwargs(red_junit_bytes=xml_skip_and_fail))["red_valid"] is False

    assert derive_t0_gate_inputs(**_sample_kwargs(red_res={"verdict": "FAIL", "reason": "timeout"}))["red_valid"] is False

    # Kills M0225: green_res_2 missing verdict falls back to "MISSING"
    d_g2_miss = derive_t0_gate_inputs(**_sample_kwargs(
        green_res_2={"verdict": "", "adapter_digest": "sha256:a", "canonical_output": {"x": 1}},
    ))
    assert d_g2_miss["rerun_results"] == ["PASS", "MISSING"]
    assert d_g2_miss["unstable_flaky"] is True

    # Kills M0262: when evidence_digest == current_code_digest, green_test_digest equality controls is_stale
    g1_out = {"total": 1, "failed_ids": [], "error_ids": [], "skipped": 0, "valid_red": False}
    matching_target_bytes = repr(sorted(g1_out.items())).encode("utf-8")
    d_fresh = derive_t0_gate_inputs(**_sample_kwargs(target_impl_bytes=matching_target_bytes))
    assert d_fresh["evidence_digest"] == d_fresh["current_code_digest"]
    assert d_fresh["is_stale"] is False
    d_stale_test = derive_t0_gate_inputs(**_sample_kwargs(
        target_impl_bytes=matching_target_bytes,
        test_file_bytes=b"modified test file",
    ))
    assert d_stale_test["evidence_digest"] == d_stale_test["current_code_digest"]
    assert d_stale_test["is_stale"] is True
