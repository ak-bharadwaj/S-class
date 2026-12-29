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


def test_t0_full_lifecycle_inputs_meta_and_phase_summary() -> None:
    """Exact deep-equality unit tests for derive_t0_full_lifecycle_inputs, build_t0_full_gate_meta, build_t0_phase_summary."""
    import enum
    from types import SimpleNamespace
    from sclass.lifecycle.collectors.digests import digest_bytes
    from sclass.lifecycle.phases.base import PhaseResult
    from sclass.lifecycle.t0_inputs import (
        build_t0_full_gate_meta,
        build_t0_phase_summary,
        derive_t0_full_lifecycle_inputs,
    )
    from sclass.product.gate import GateOutput, GateState

    class _ET(enum.Enum):
        WORK_NODE_COMPLETED = "WORK_NODE_COMPLETED"

    dig_a = "sha256:" + "a" * 64
    dig_b = "sha256:" + "b" * 64
    dig_c = "sha256:" + "c" * 64
    derived = {
        "raw_digests": {
            "pytest_red_junit": dig_a,
            "pytest_green_junit_1": dig_b,
            "pytest_green_junit_2": dig_b,
            "t0_red_result": dig_a,
            "t0_green_result_1": dig_b,
            "t0_green_result_2": dig_b,
            "t0_exec_outcome": dig_c,
            "ruff_l1_claim_json": dig_c,
            "mypy_adapter_result": dig_a,
        },
        "target_rel": "src/sclass/t0_target.py",
        "current_code_digest": dig_a,
        "green_test_digest": dig_b,
        "red_test_digest": dig_b,
        "evidence_digest": dig_b,
        "raw_result_digest": dig_c,
        "adapter_digest": dig_a,
        "adapter_name": "pytest-adapter-v1",
        "adapter_category": "cat2",
        "adapter_structured_result": {"failed_test": "t::1", "failure_reason": "AssertionError"},
        "agent_assertion_used": False,
        "all_green_pass": True,
        "bound_test_input_set": {"primary": dig_b},
        "claimed_symbol": "normalize_repo_relpath",
        "claimed_symbols": ["normalize_repo_relpath"],
        "post_delta_symbols": {"z_sym", "normalize_repo_relpath"},
        "current_step_bound": True,
        "current_target_bound": True,
        "declared_scope": ["src/sclass/t0_target.py"],
        "delta_files": ["src/sclass/t0_target.py"],
        "depth": "standard",
        "designed_class": "AssertionError",
        "designed_test_tuple": ("t::1", "AssertionError"),
        "ev_identity_bound": True,
        "evidence_id": "ev-t0-1",
        "obligation_id": "obl-t0-1",
        "release_id": "rel-t0",
        "task_id": "t0-task-1",
        "test_delta_id": "d-test-1",
        "impl_delta_id": "d-impl-1",
        "test_delta_seq": 1,
        "impl_delta_seq": 2,
        "finite_dom": True,
        "floor_src": "policy:floor",
        "gate_auth_src": "state:auth",
        "harness_error": False,
        "has_exec_claim": True,
        "has_gate_auth": True,
        "has_struct_results": True,
        "ind_level": 2,
        "req_floor": 2,
        "is_exec": True,
        "is_out_of_scope": False,
        "is_prose": False,
        "is_stale": False,
        "p6_modifies_test_input_set": False,
        "p6_tests_frozen_invoked": True,
        "red_failure_class": "AssertionError",
        "red_timeout": False,
        "red_valid": True,
        "rerun_results": ["PASS", "PASS"],
        "skipped_or_xfail": False,
        "unstable_flaky": False,
    }
    state = SimpleNamespace(
        policy_digest=SimpleNamespace(value=dig_b),
        policy_version="1",
        requirements={"rq-2": object(), "rq-1": object()},
        retry_budgets={
            "rb-0": SimpleNamespace(version=1, remaining=9),
            "rb-1": SimpleNamespace(version=2, remaining=3),
        },
    )
    events = [SimpleNamespace(sequence=7, event_type=_ET.WORK_NODE_COMPLETED, event_hash=SimpleNamespace(value=dig_c))]
    imp_graph = SimpleNamespace(forward={"b.py": ["c.py"], "a.py": ["b.py"]})
    full = derive_t0_full_lifecycle_inputs(
        derived=derived,
        state=state,
        events=events,
        workspace_id="ws-1",
        target_snapshot_digest=dig_a,
        import_graph=imp_graph,
        ruff_res={"verdict": "PASS"},
        mypy_res={"verdict": "MISSING", "reason": "missing_binary"},
        egm_manifest_digest=dig_c,
        authority="QUALIFIED_EVALUATOR",
    )
    exp_profile_dig = digest_bytes(b"ws-1:standard:src/sclass/t0_target.py")
    exp_floor_dig = digest_bytes(f"floor:{dig_b}:standard".encode("utf-8"))
    exp_must_ids = [
        "PD-CH2-013", "PD-CH2-014", "PD-CH2-015", "PD-CH2-016", "PD-CH2-017", "PD-CH2-018",
        "PD-CH2-020", "PD-CH2-021", "PD-CH2-022", "PD-CH2-023", "PD-CH2-024", "PD-CH2-025",
        "PD-CH2-026", "PD-CH2-028",
    ]
    exp_full = {
        "workspace_id": "ws-1",
        "work_type": "FEATURE",
        "lane": "MICRO",
        "risk_tier": "LOW",
        "target_snapshot_digest": dig_a,
        "human_gate_required": True,
        "human_approved": False,
        "discovery": {
            "target_snapshot_digest": dig_a,
            "index_coverage_ratio": 1.0,
            "high_impact_unknowns_resolved": True,
            "policy_floor_respected": True,
            "change_surface_files": ["src/sclass/t0_target.py"],
        },
        "target_snapshot_resolved": True,
        "skills_resolved": True,
        "pinned_skill_digests": [dig_c],
        "policy_digest": dig_b,
        "evaluator_record_ref": f"t0:policy:{dig_b[:23]}",
        "profile_digest": exp_profile_dig,
        "policy_floor_digest": exp_floor_dig,
        "f7_003_evidence": {
            "dependency_resolution_checked": True,
            "claim": {"claim_id": "cl-t0-dep", "claim_type": "reference", "subject": "src/sclass/t0_target.py", "created_by_delta": False},
        },
        "f7_004_evidence": {
            "pre_delta_symbol_checked": True,
            "claim": {"claim_id": "cl-t0-pre", "claim_type": "reference", "subject": "t0_target:normalize_repo_relpath", "created_by_delta": False},
        },
        "f7_006_evidence": {
            "post_delta_claim_checked": True,
            "created_by_delta": True,
            "claimed_symbols": ["normalize_repo_relpath"],
            "post_delta_symbols": ["normalize_repo_relpath", "z_sym"],
        },
        "p2_requirements": [
            {"id": "rq-1", "target": "src/sclass/t0_target.py"},
            {"id": "rq-2", "target": "src/sclass/t0_target.py"},
        ],
        "f1_004_evidence": {"spec_id": "spec-t0", "executable": True, "finite_domain": True},
        "question_budget_remaining": 3,
        "open_high_impact_questions": 0,
        "p3_requirements": [
            {"id": "rq-1", "semantic_coverage": True, "explicit_applicability": True},
            {"id": "rq-2", "semantic_coverage": True, "explicit_applicability": True},
        ],
        "p3_domain_entities": [{"name": "normalize_repo_relpath", "invariants": ["returns_normalized_relpath:src/sclass/t0_target.py"]}],
        "p3_architecture_elements": [{"name": "src/sclass/t0_target.py", "provenance": {"source_digest": dig_a}}],
        "p3_material_dependencies": [{"source": "test_target", "destination": "t0_target"}],
        "p3_represented_edges": [("test_target", "t0_target")],
        "p3_domain_model": {
            "entities": [
                {
                    "name": "normalize_repo_relpath",
                    "attributes": ["raw:str"],
                    "invariants": ["no_empty_segments"],
                    "contracts": [dig_b],
                }
            ]
        },
        "p3_architecture_record": {
            "components": ["src/sclass/t0_target.py", "test_target.py"],
            "interfaces": ["normalize_repo_relpath(raw: str) -> str"],
            "dependency_edges": [["test_target", "t0_target"]],
            "data_flows": [{"source": "raw:str", "destination": "relpath:str", "contract": "str", "transformation": "normalize_repo_relpath"}],
            "source_refs": [dig_a],
        },
        "p3_invariants": [{"name": "normalize_idempotent", "fragment": "QUANTIFIER_FREE_LINEAR_INT", "supported": True, "claimed_pass": False}],
        "p3_constraints": [{"id": "c-t0", "relationship": "test_verifies_target", "cardinality": "1..1"}],
        "p3_change_surface_boundaries": ["test_target", "t0_target"],
        "p3_dependency_edges": [("test_target", "t0_target")],
        "p3_data_flows": [{"id": "df-t0", "source": "raw", "destination": "normalized", "contract": "str", "transformation": "normalize_repo_relpath"}],
        "p3_interfaces": [{"name": "normalize_repo_relpath", "signature_type": "str->str", "domain_contract_type": "str->str", "requirement_predicate_type": "str->str"}],
        "p3_has_unknown_contradiction": False,
        "p3_human_waiver_attempted": False,
        "p3_adr_sources": [{"id": "egm-manifest", "digest": dig_c, "lint_passed": True, "is_stale": False}],
        "p3_must_ids": exp_must_ids,
        "p4_task_units": 1,
        "p4_task_count": 1,
        "p4_total_units": 1,
        "p4_graph_edges": {"a.py": ["b.py"], "b.py": ["c.py"]},
        "p4_tasks": [{"task_id": "t0-task-1", "declared_write_set": ["src/sclass/t0_target.py"], "serialized": True}],
        "p8_retry_budget_remaining": 3,
        "p8_earliest_affected_phase": "P6",
        "p8_routed_phase": "P6",
        "p9_required_p7_tasks": ["t0-task-1"],
        "p9_aggregated_p7_tasks": ["t0-task-1"],
        "p9_open_mandatory_findings": ["mypy:MISSING:missing_binary"],
        "p9_category7_adapter_available": False,
        "p9_advisory_notes": (f"egm-review:{dig_c}",),
        "p11_digest_binding": dig_c,
        "p11_source_event_ref": "event:7:WORK_NODE_COMPLETED",
        "p11_terminal_state": "NON_TERMINAL",
        "p11_proposed_action": "propose_p0_reentry",
        "p11_changed_modules": ["src/sclass/t0_target.py"],
        "ruff_verdict": "PASS",
        "mypy_verdict": "MISSING",
        "ruff_digest": dig_c,
        "mypy_digest": dig_a,
        "egm_manifest_digest": dig_c,
        "authority": "QUALIFIED_EVALUATOR",
    }
    assert full == exp_full
    assert list(full["p4_graph_edges"].keys()) == ["a.py", "b.py"]

    # Fallback branches: empty workspace_id, short/missing digests, empty state, no events, no symbols, all_green_pass=False
    derived_fb = dict(derived, post_delta_symbols=set(), all_green_pass=False, raw_digests={})
    state_empty = SimpleNamespace(policy_digest="sha256:short", policy_version="v9", requirements={}, retry_budgets={})
    full_fb = derive_t0_full_lifecycle_inputs(
        derived=derived_fb,
        state=state_empty,
        events=[],
        workspace_id="",
        target_snapshot_digest="sha256:short",
        import_graph=SimpleNamespace(forward={}),
        ruff_res=None,
        mypy_res=None,
        egm_manifest_digest="sha256:short",
        authority=None,
    )
    assert full_fb["workspace_id"] == "ws-t0"
    assert full_fb["policy_digest"] == digest_bytes(b"v9")
    assert full_fb["target_snapshot_digest"] == dig_a
    assert full_fb["profile_digest"] == digest_bytes(b":standard:src/sclass/t0_target.py")
    assert full_fb["egm_manifest_digest"] == ""
    assert full_fb["skills_resolved"] is False
    assert full_fb["pinned_skill_digests"] == []
    assert full_fb["p9_advisory_notes"] == ()
    assert full_fb["discovery"]["index_coverage_ratio"] == 0.0
    assert full_fb["p3_requirements"] == [{"id": "rq-t0", "semantic_coverage": False, "explicit_applicability": True}]
    assert full_fb["p2_requirements"] == [{"id": "rq-t0", "target": "src/sclass/t0_target.py"}]
    assert full_fb["p3_adr_sources"] == [{"id": "egm-manifest", "digest": dig_a, "lint_passed": False, "is_stale": False}]
    assert full_fb["p4_graph_edges"] == {"t0-task-1": []}
    assert full_fb["p8_retry_budget_remaining"] == 0
    assert full_fb["p9_aggregated_p7_tasks"] == []
    assert full_fb["p9_open_mandatory_findings"] == ["mypy:MISSING:unavailable"]
    assert full_fb["p11_source_event_ref"] == "absent"
    assert full_fb["p11_digest_binding"] == digest_bytes(f"absent:{dig_a}".encode("utf-8"))
    assert full_fb["ruff_verdict"] == "MISSING"
    assert full_fb["mypy_verdict"] == "MISSING"
    assert full_fb["ruff_digest"] == ""
    assert full_fb["mypy_digest"] == ""
    assert full_fb["authority"] is None

    # No policy_version + non-sha256 event hash + mypy PASS + raw event_type str + empty retry_budgets=None
    state_nopol = SimpleNamespace(policy_digest=None, policy_version="", requirements=None, retry_budgets=None)
    ev_str = SimpleNamespace(sequence=2, event_type="RAW_EV", event_hash="sha256:short")
    full_pass = derive_t0_full_lifecycle_inputs(
        derived=derived,
        state=state_nopol,
        events=[ev_str],
        workspace_id="ws-p",
        target_snapshot_digest=123,  # type: ignore[arg-type]
        import_graph=None,
        ruff_res={"verdict": ""},
        mypy_res={"verdict": "PASS"},
        egm_manifest_digest=123,  # type: ignore[arg-type]
        authority=None,
    )
    assert full_pass["policy_digest"] == digest_bytes(b"policy-missing")
    assert full_pass["target_snapshot_digest"] == dig_a
    assert full_pass["p9_open_mandatory_findings"] == []
    assert full_pass["p11_source_event_ref"] == "event:2:RAW_EV"
    assert full_pass["p11_digest_binding"] == digest_bytes(f"event:2:RAW_EV:{dig_a}".encode("utf-8"))
    assert full_pass["ruff_verdict"] == "MISSING"
    assert full_pass["mypy_verdict"] == "PASS"

    # build_t0_full_gate_meta exact checks (egm present + egm absent)
    r6 = PhaseResult(phase="P6", state=GateState.SATISFIED, gate_outputs=(), artifacts={"delta_digest": dig_a, "kernel_receipt_digest": dig_a, "has_kernel_receipt": True, "kernel_denied": False})
    r7 = PhaseResult(phase="P7", state=GateState.SATISFIED, gate_outputs=(), artifacts={"evidence_id": "ev-t0-1", "kernel_closure_result": "CLOSED", "obligation_status": "SATISFIED"})
    r10 = PhaseResult(phase="P10", state=GateState.SATISFIED, gate_outputs=(), artifacts={"release_id": "rel-t0", "kernel_verdict": "READY", "provenance_empty": True})
    meta = build_t0_full_gate_meta(derived=derived, full=full, r6=r6, r7=r7, r10=r10)
    src_code = f"file:t0_target.py:{dig_a}"
    src_snap = f"state:target_snapshot:{dig_a}"
    src_pol = f"state:policy_digest:{dig_b}"
    src_egm = f"pack:packs/egm-review/MANIFEST.json:{dig_c}"
    src_ev = "event:event:7:WORK_NODE_COMPLETED"
    exp_extra = {
        "PD-CH2-056": {"values": {"target_snapshot_digest": dig_a, "policy_digest": dig_b, "index_coverage_ratio": 1.0}, "sources": {"target_snapshot_digest": src_snap, "policy_digest": src_pol, "index_coverage_ratio": src_code}},
        "PD-CH2-057": {"values": {"profile_digest": exp_profile_dig, "policy_floor_digest": exp_floor_dig, "pinned_skill_digests": [dig_c]}, "sources": {"profile_digest": f"derived:profile:{exp_profile_dig}", "policy_floor_digest": f"derived:policy_floor:{exp_floor_dig}", "pinned_skill_digests": src_egm}},
        "PD-F7-003": {"values": {"claim": full["f7_003_evidence"]["claim"]}, "sources": {"claim": src_code}},
        "PD-F7-004": {"values": {"claim": full["f7_004_evidence"]["claim"]}, "sources": {"claim": src_code}},
        "PD-F7-006": {"values": {"claimed_symbols": ["normalize_repo_relpath"], "created_by_delta": True}, "sources": {"claimed_symbols": src_code, "created_by_delta": src_code}},
        "PD-F1-004": {"values": {"spec_id": "spec-t0"}, "sources": {"spec_id": f"ast:test_target.py:{dig_b}"}},
        "PD-CH2-013": {"values": {"requirements": full["p3_requirements"]}, "sources": {"requirements": src_code}},
        "PD-CH2-014": {"values": {"domain_entities": full["p3_domain_entities"]}, "sources": {"domain_entities": src_code}},
        "PD-CH2-015": {"values": {"architecture_elements": full["p3_architecture_elements"]}, "sources": {"architecture_elements": src_code}},
        "PD-CH2-016": {"values": {"material_dependencies": full["p3_material_dependencies"]}, "sources": {"material_dependencies": src_code}},
        "PD-CH2-017": {"values": {"domain_model": full["p3_domain_model"]}, "sources": {"domain_model": src_code}},
        "PD-CH2-018": {"values": {"architecture_record": full["p3_architecture_record"]}, "sources": {"architecture_record": src_code}},
        "PD-CH2-020": {"values": {"invariants": full["p3_invariants"]}, "sources": {"invariants": src_code}},
        "PD-CH2-021": {"values": {"constraints": full["p3_constraints"]}, "sources": {"constraints": src_code}},
        "PD-CH2-022": {"values": {"change_surface_boundaries": full["p3_change_surface_boundaries"]}, "sources": {"change_surface_boundaries": src_code}},
        "PD-CH2-023": {"values": {"data_flows": full["p3_data_flows"]}, "sources": {"data_flows": src_code}},
        "PD-CH2-024": {"values": {"interfaces": full["p3_interfaces"]}, "sources": {"interfaces": src_code}},
        "PD-CH2-025": {"values": {"has_unknown_contradiction": False}, "sources": {"has_unknown_contradiction": src_code}},
        "PD-CH2-026": {"values": {"adr_sources": full["p3_adr_sources"]}, "sources": {"adr_sources": src_egm}},
        "PD-CH2-028": {"values": {"must_ids_count": 14}, "sources": {"must_ids_count": "registry:p3_must_ids"}},
        "PD-CH2-029": {"values": {"lane_type": "MICRO", "task_units": 1, "task_count": 1}, "sources": {"lane_type": src_pol, "task_units": src_code, "task_count": src_code}},
        "PD-CH2-031": {"values": {"graph_nodes": 2}, "sources": {"graph_nodes": "ast:import_graph"}},
        "PD-CH2-032": {"values": {"tasks": full["p4_tasks"]}, "sources": {"tasks": src_code}},
        "PD-CH2-051": {"values": {"retry_budget_remaining": 3, "routed_phase": "P6"}, "sources": {"retry_budget_remaining": "state:retry_budgets", "routed_phase": src_ev}},
        "PD-CH2-052": {
            "values": {"required_p7_tasks": ["t0-task-1"], "open_mandatory_findings": ["mypy:MISSING:missing_binary"], "mypy_verdict": "MISSING", "ruff_l1_claim_verdict": "PASS"},
            "sources": {"required_p7_tasks": "state:evidence[ev-t0-1]", "open_mandatory_findings": f"raw:mypy_adapter_result:{dig_a}", "mypy_verdict": f"raw:mypy_adapter_result:{dig_a}", "ruff_l1_claim_verdict": f"raw:ruff_l1_claim_json:{dig_c}"},
        },
        "PD-CH2-054": {"values": {"digest_binding": dig_c, "source_event_ref": "event:7:WORK_NODE_COMPLETED", "proposed_action": "propose_p0_reentry"}, "sources": {"digest_binding": src_ev, "source_event_ref": src_ev, "proposed_action": "policy:p0_reentry_only"}},
    }
    for k, v in exp_extra.items():
        assert meta[k] == v, f"meta mismatch for {k}"
    meta_no_egm = build_t0_full_gate_meta(derived=derived_fb, full=full_fb, r6=r6, r7=r7, r10=r10)
    assert meta_no_egm["PD-CH2-057"]["sources"]["pinned_skill_digests"] == "pack:packs/egm-review/MANIFEST.json:MISSING"
    assert meta_no_egm["PD-CH2-052"]["sources"]["mypy_verdict"] == "raw:mypy_adapter_result:"
    assert meta_no_egm["PD-CH2-052"]["sources"]["ruff_l1_claim_verdict"] == "raw:ruff_l1_claim_json:"

    # build_t0_phase_summary exact checks for all 6 branches
    pr_p0 = PhaseResult(phase="P0", state=GateState.BLOCKED_ON_HUMAN, gate_outputs=(), artifacts={})
    pr_p9 = PhaseResult(phase="P9", state=GateState.MISSING, gate_outputs=(("PD-CH2-052", GateOutput(state=GateState.MISSING, must_id="PD-CH2-052", detail="d")),), artifacts={})
    pr_p3 = PhaseResult(phase="P3", state=GateState.MISSING, gate_outputs=(("PD-CH2-013", GateOutput(state=GateState.MISSING, must_id="PD-CH2-013", detail="d")), ("PD-CH2-014", GateOutput(state=GateState.BLOCKED_ON_HUMAN, must_id="PD-CH2-014", detail="d"))), artifacts={})
    pr_p4 = PhaseResult(phase="P4", state=GateState.SATISFIED, gate_outputs=(("PD-CH2-029", GateOutput(state=GateState.SATISFIED)),), artifacts={})
    pr_p1 = PhaseResult(phase="P1", state=GateState.MISSING, gate_outputs=(), artifacts={"reason": "no_snap"})
    pr_p2 = PhaseResult(phase="P2", state=GateState.MISSING, gate_outputs=(), artifacts={})
    summ = build_t0_phase_summary([pr_p0, pr_p9, pr_p3, pr_p4, pr_p1, pr_p2], full={**full, "human_gate_required": True, "human_approved": False})
    assert summ == [
        {"phase": "P0", "state": "BLOCKED_ON_HUMAN", "must_ids": [], "reason": "human_profile_approval_required"},
        {"phase": "P9", "state": "MISSING", "must_ids": ["PD-CH2-052"], "reason": "category7_hardening_adapter_unavailable;mypy=MISSING"},
        {"phase": "P3", "state": "MISSING", "must_ids": ["PD-CH2-013", "PD-CH2-014"], "reason": "PD-CH2-013:MISSING,PD-CH2-014:BLOCKED_ON_HUMAN"},
        {"phase": "P4", "state": "SATISFIED", "must_ids": ["PD-CH2-029"], "reason": ""},
        {"phase": "P1", "state": "MISSING", "must_ids": [], "reason": "no_snap"},
        {"phase": "P2", "state": "MISSING", "must_ids": [], "reason": "MISSING"},
    ]
    summ_p0_ok = build_t0_phase_summary([pr_p0], full={**full, "human_gate_required": True, "human_approved": True})
    assert summ_p0_ok == [{"phase": "P0", "state": "BLOCKED_ON_HUMAN", "must_ids": [], "reason": "BLOCKED_ON_HUMAN"}]

    # Kill remaining 18 boundary/fallback mutants in derive_t0_full_lifecycle_inputs & build_t0_phase_summary
    derived_colon = dict(derived, green_test_digest="sha256:part1:part2")
    state_edge = SimpleNamespace(
        policy_digest="x" * 71,
        policy_version="vp",
        requirements=None,
        retry_budgets={"no_ver": SimpleNamespace(), "v0": SimpleNamespace(version=0, remaining=7)},
    )
    ev_edge = SimpleNamespace(event_type=None, event_hash="x" * 71)
    full_edge = derive_t0_full_lifecycle_inputs(
        derived=derived_colon,
        state=state_edge,
        events=[ev_edge],
        workspace_id="ws-e",
        target_snapshot_digest="x" * 71,
        import_graph=object(),
        ruff_res=None,
        mypy_res=None,
        egm_manifest_digest="x" * 71,
        authority=None,
    )
    assert full_edge["policy_digest"] == digest_bytes(b"vp")
    assert full_edge["target_snapshot_digest"] == dig_a
    assert full_edge["egm_manifest_digest"] == ""
    assert full_edge["p4_graph_edges"] == {"t0-task-1": []}
    assert full_edge["p8_retry_budget_remaining"] == 0
    assert full_edge["p11_source_event_ref"] == "event:0:NONE"
    assert full_edge["p11_digest_binding"] == digest_bytes(f"event:0:NONE:{dig_a}".encode("utf-8"))
    assert full_edge["p3_domain_model"]["entities"][0]["contracts"] == ["sha256:part1:part2"]

    for bad_snap in ("sha256:" + "a" * 63, "sha256:" + "a" * 65):
        f_len = derive_t0_full_lifecycle_inputs(
            derived=derived,
            state=SimpleNamespace(policy_digest="sha256:" + "b" * 63, policy_version="vl", requirements={}, retry_budgets={"r": SimpleNamespace(version=0, remaining=5)}),
            events=[SimpleNamespace(sequence=1, event_type="E", event_hash="sha256:" + "c" * 63)],
            workspace_id="ws-l",
            target_snapshot_digest=bad_snap,
            import_graph=None,
            ruff_res=None,
            mypy_res=None,
            egm_manifest_digest="sha256:" + "d" * 63,
            authority=None,
        )
        assert f_len["target_snapshot_digest"] == dig_a
        assert f_len["policy_digest"] == digest_bytes(b"vl")
        assert f_len["egm_manifest_digest"] == ""
        assert f_len["p8_retry_budget_remaining"] == 5

    # Ensure rb without version compares correctly against rb with version=0
    f_ver = derive_t0_full_lifecycle_inputs(
        derived=derived,
        state=SimpleNamespace(policy_digest=dig_b, policy_version="v", requirements={}, retry_budgets={"a": SimpleNamespace(remaining=9), "b": SimpleNamespace(version=1, remaining=4)}),
        events=[],
        workspace_id="ws-v",
        target_snapshot_digest=dig_a,
        import_graph=None,
        ruff_res=None,
        mypy_res=None,
        egm_manifest_digest=dig_c,
        authority=None,
    )
    assert f_ver["p8_retry_budget_remaining"] == 4
    assert f_ver["policy_digest"] == dig_b
    # Kill M0699 (plain str event_hash without .value)
    f_evstr = derive_t0_full_lifecycle_inputs(
        derived=derived,
        state=SimpleNamespace(policy_digest=dig_b, policy_version="v", requirements={}, retry_budgets={}),
        events=[SimpleNamespace(sequence=3, event_type="EV", event_hash=dig_c)],
        workspace_id="ws-es",
        target_snapshot_digest=dig_a,
        import_graph=None,
        ruff_res=None,
        mypy_res=None,
        egm_manifest_digest=dig_c,
        authority=None,
    )
    assert f_evstr["p11_digest_binding"] == dig_c
    assert f_evstr["policy_digest"] == dig_b

    # M1193 (SATISFIED filtered out of failing) & M1213 (p9_category7_adapter_available=True)
    pr_p3_mix = PhaseResult(
        phase="P3",
        state=GateState.MISSING,
        gate_outputs=(
            ("PD-CH2-013", GateOutput(state=GateState.SATISFIED, must_id="PD-CH2-013")),
            ("PD-CH2-014", GateOutput(state=GateState.MISSING, must_id="PD-CH2-014", detail="d")),
        ),
        artifacts={},
    )
    s_mix = build_t0_phase_summary([pr_p3_mix, pr_p9], full={**full, "p9_category7_adapter_available": True})
    assert s_mix == [
        {"phase": "P3", "state": "MISSING", "must_ids": ["PD-CH2-013", "PD-CH2-014"], "reason": "PD-CH2-014:MISSING"},
        {"phase": "P9", "state": "MISSING", "must_ids": ["PD-CH2-052"], "reason": "PD-CH2-052:MISSING"},
    ]
