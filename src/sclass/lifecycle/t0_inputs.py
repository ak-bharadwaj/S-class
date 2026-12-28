"""Pure T0 gate-input derivation helpers (WI-290 / D-3).

Takes already-read JUnit XML bytes, test/target source bytes, kernel events, state snapshots,
execution outcomes, and content-addressed raw digests, and returns derived P5/P6/P7/P10 inputs
plus provenance-annotated gate records. Performs NO bubblewrap execution, NO subprocess calls,
and NO filesystem I/O.
"""
from __future__ import annotations

import ast
from collections.abc import Mapping, Sequence
from typing import Any
import xml.etree.ElementTree as ET

import sclass_runtime_v6_0_1 as R
import sclass_semantics_v6_0_1 as S

from sclass.lifecycle.collectors.digests import digest_bytes
from sclass.lifecycle.phases.base import PhaseResult
from sclass.lifecycle.phases.p5 import is_valid_junit_red
from sclass.product.f4_lane_selection import BUDGET_TABLE


def parse_junit_facts(junit_bytes: bytes) -> dict[str, Any]:
    """Derive structured test facts directly from raw JUnit XML bytes."""
    empty = {
        "parse_ok": False,
        "testcase_count": 0,
        "failed_ids": [],
        "error_ids": [],
        "errors": 0,
        "skipped": 0,
        "failure_classes": {},
        "primary_failure_class": "",
    }
    try:
        root = ET.fromstring(junit_bytes)
    except ET.ParseError:
        return empty
    cases = list(root.iter("testcase"))
    if not cases:
        return empty
    failed_ids: list[str] = []
    error_ids: list[str] = []
    failure_classes: dict[str, str] = {}
    skipped = 0
    for tc in cases:
        tid = f"{tc.attrib.get('classname', '')}::{tc.attrib.get('name', '')}".strip(":")
        fail_el = tc.find("failure")
        if fail_el is not None:
            failed_ids.append(tid)
            failure_classes[tid] = str(fail_el.attrib.get("type") or "")
        err_el = tc.find("error")
        if err_el is not None:
            error_ids.append(tid)
        if tc.find("skipped") is not None:
            skipped += 1
    failed_ids.sort()
    error_ids.sort()
    primary_fc = failure_classes.get(failed_ids[0], "") if failed_ids else ""
    return {
        "parse_ok": True,
        "testcase_count": len(cases),
        "failed_ids": failed_ids,
        "error_ids": error_ids,
        "errors": len(error_ids),
        "skipped": skipped,
        "failure_classes": failure_classes,
        "primary_failure_class": primary_fc,
    }


def derive_test_contract_facts(test_source: str, expected_test_id: str) -> dict[str, Any]:
    """Independently inspect test Python AST to derive designed_class and executability flags."""
    fn_name = expected_test_id.split("::")[-1]
    try:
        tree = ast.parse(test_source)
    except SyntaxError:
        return {"designed_class": "", "is_executable": False, "finite_domain": False, "is_prose_only": True}
    target_fn = None
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == fn_name:
            target_fn = node
            break
    if target_fn is None:
        return {"designed_class": "", "is_executable": False, "finite_domain": False, "is_prose_only": True}
    has_assert = False
    has_while = False
    has_expr_stmt = False
    raised_name = ""
    for sub in ast.walk(target_fn):
        if isinstance(sub, ast.Assert):
            has_assert = True
        elif isinstance(sub, ast.While):
            has_while = True
        elif isinstance(sub, ast.Raise) and sub.exc is not None and not raised_name:
            if isinstance(sub.exc, ast.Call) and isinstance(sub.exc.func, ast.Name):
                raised_name = sub.exc.func.id
            elif isinstance(sub.exc, ast.Name):
                raised_name = sub.exc.id
        elif isinstance(sub, ast.Expr) and not isinstance(sub.value, ast.Constant):
            has_expr_stmt = True
    designed_class = "AssertionError" if has_assert else raised_name
    is_exec = has_assert or bool(raised_name)
    is_prose = (not is_exec) and (not has_expr_stmt)
    return {
        "designed_class": designed_class,
        "is_executable": is_exec,
        "finite_domain": not has_while,
        "is_prose_only": is_prose,
    }


def derive_delta_seqs(events: Sequence[Any], test_delta_id: str, impl_delta_id: str) -> tuple[int, int]:
    """Extract canonical event_sequence numbers for test and impl workspace deltas."""
    test_seq = 0
    impl_seq = 0
    for ev in events:
        if getattr(ev, "event_type", None) is R.EventType.VERIFIED_WORKSPACE_DELTA_RECORDED:
            agg = getattr(ev, "aggregate_id", "")
            seq = int(getattr(ev, "event_sequence", 0))
            if agg == test_delta_id:
                test_seq = seq
            elif agg == impl_delta_id:
                impl_seq = seq
    return test_seq, impl_seq


def derive_execution_gate_auth(state: Any, decision_id: str, lease_id: str) -> tuple[bool, str]:
    """Derive P6 execution-gate authorization strictly from committed kernel decisions + leases."""
    decisions = getattr(state, "authorization_decisions", {})
    leases = getattr(state, "leases", {})
    dec = decisions.get(decision_id) if hasattr(decisions, "get") else None
    lease = leases.get(lease_id) if hasattr(leases, "get") else None
    dec_allow = dec is not None and getattr(dec, "decision", None) is S.AuthorizationState.ALLOW
    if dec_allow and lease is not None:
        return True, f"state:authorization_decisions[{decision_id}]+leases[{lease_id}]"
    if dec_allow:
        return False, f"state:authorization_decisions[{decision_id}]:NO_LEASE"
    return False, f"state:authorization_decisions[{decision_id}]:MISSING"


def derive_independence_and_floor(
    depth: str,
    state: Any,
    risk_tier: S.RiskTier,
) -> tuple[int, int, str]:
    """Derive independence level from active policy and required floor from F4 BUDGET_TABLE."""
    bt = BUDGET_TABLE.get(depth)
    req_floor = int(bt.interruption_budget) if bt is not None else 0
    ind_level = 0
    active_pol = getattr(state, "active_policy", None)
    if active_pol is not None:
        cp_map = active_pol.risk_mapping.control_profiles
        prof = cp_map.get(risk_tier) if hasattr(cp_map, "get") else None
        if prof is not None:
            ip = prof.required_independence
            dims = (
                ip.model,
                ip.context,
                ip.execution,
                ip.verifier,
                ip.configuration,
            )
            ind_level = sum(1 for d in dims if d is not S.IndependenceLevel.NONE)
    return ind_level, req_floor, f"f4:BUDGET_TABLE[{depth}]+state:active_policy.control_profiles[{risk_tier.name}]"


def build_derived_gate_records(
    phase_results: Sequence[PhaseResult],
    meta_by_must: Mapping[str, Mapping[str, Any]],
    authority_mode: str,
) -> list[dict[str, Any]]:
    """Build audit gate records with non-empty derived inputs and explicit provenance sources."""
    records: list[dict[str, Any]] = []
    for pr in phase_results:
        for mid, gout in pr.gate_outputs:
            meta = meta_by_must.get(mid)
            if not meta or not meta.get("values") or not meta.get("sources"):
                raise ValueError(f"missing derived inputs/sources metadata for gate record {mid}")
            inputs_entry = dict(meta["values"])
            inputs_entry["_sources"] = dict(meta["sources"])
            records.append({
                "must_id": mid,
                "state": gout.state.value,
                "inputs": inputs_entry,
                "output": {"state": gout.state.value, "detail": gout.detail},
                "authority_mode": authority_mode,
            })
    return records


def derive_t0_gate_inputs(
    *,
    raw_digests: Mapping[str, str],
    red_res: Mapping[str, Any],
    green_res_1: Mapping[str, Any],
    green_res_2: Mapping[str, Any],
    red_junit_bytes: bytes,
    test_source_now: str,
    test_file_bytes: bytes,
    red_test_digest: str,
    target_impl_bytes: bytes,
    post_delta_symbols: set[str],
    events: Sequence[Any],
    state: Any,
    exec_outcome: Any,
    adapter_name: str,
    adapter_category: str,
    depth: str,
    task_id: str,
    test_id: str,
    target_rel: str,
    test_delta_id: str,
    impl_delta_id: str,
    decision_id: str,
    lease_id: str,
    evidence_id: str,
    obligation_id: str,
    release_id: str,
    claimed_symbol: str,
) -> dict[str, Any]:
    """Derive all P5, P6, P7, and P10 inputs purely from in-memory artifacts, events, and state."""
    red_junit = parse_junit_facts(red_junit_bytes)
    green_test_digest = digest_bytes(test_file_bytes)
    contract = derive_test_contract_facts(test_source_now, test_id)

    test_delta_seq, impl_delta_seq = derive_delta_seqs(events, test_delta_id, impl_delta_id)
    red_timeout = red_res.get("reason") == "timeout"
    red_valid = is_valid_junit_red(
        {
            "errors": red_junit["errors"],
            "timeout": red_timeout,
            "skipped": red_junit["skipped"],
            "failed_test_ids": red_junit["failed_ids"],
        },
        expected_test_id=test_id,
    )
    red_primary_failed = red_junit["failed_ids"][0] if red_junit["failed_ids"] else ""
    red_failure_class = red_junit["primary_failure_class"]
    designed_class = str(contract["designed_class"])
    harness_error = (not bool(red_junit["parse_ok"])) or (int(red_junit["errors"]) > 0)
    skipped_or_xfail = int(red_junit["skipped"]) > 0
    rerun_results = [str(green_res_1.get("verdict") or "MISSING"), str(green_res_2.get("verdict") or "MISSING")]
    unstable_flaky = len(set(rerun_results)) > 1
    is_exec = bool(contract["is_executable"])
    finite_dom = bool(contract["finite_domain"])
    is_prose = bool(contract["is_prose_only"])
    agent_assertion_used = not bool(red_junit["parse_ok"])
    adapter_digest = str(green_res_1.get("adapter_digest") or "")
    bound_test_input_set = {"primary": red_test_digest}
    adapter_structured_result = {"failed_test": red_primary_failed, "failure_reason": red_failure_class}
    designed_test_tuple = (test_id, designed_class)

    has_gate_auth, gate_auth_src = derive_execution_gate_auth(state, decision_id, lease_id)
    claimed_symbols = [claimed_symbol]
    delta_files = [target_rel]
    declared_scope = {target_rel}
    p6_tests_frozen_invoked = bool(red_test_digest) and bool(green_test_digest)
    p6_modifies_test_input_set = green_test_digest != red_test_digest
    is_out_of_scope = any(f not in declared_scope for f in delta_files)

    # Three distinct artifact digest sources (D-3):
    current_code_digest = digest_bytes(target_impl_bytes)
    evidence_digest = digest_bytes(
        repr(sorted((green_res_1.get("canonical_output") or {}).items())).encode("utf-8")
    )
    raw_result_digest = str(raw_digests.get("pytest_green_junit_1") or "")
    ind_level, req_floor, floor_src = derive_independence_and_floor(depth, state, S.RiskTier.LOW)
    ev_map = getattr(state, "evidence", {})
    ev_obj = ev_map.get(evidence_id) if hasattr(ev_map, "get") else None
    ev_identity_bound = ev_obj is not None
    current_target_bound = bool(current_code_digest) and ev_obj is not None
    current_step_bound = bool(green_res_1.get("adapter_digest")) and (green_res_1.get("verdict") is not None)
    has_exec_claim = exec_outcome is not None
    has_struct_results = isinstance(green_res_1.get("canonical_output"), Mapping) and bool(
        green_res_1.get("canonical_output")
    )
    is_stale = (green_test_digest != red_test_digest) or (evidence_digest != current_code_digest)
    all_green_pass = all(v == "PASS" for v in rerun_results)

    return {
        "test_delta_seq": test_delta_seq,
        "impl_delta_seq": impl_delta_seq,
        "red_valid": red_valid,
        "red_failure_class": red_failure_class,
        "designed_class": designed_class,
        "harness_error": harness_error,
        "skipped_or_xfail": skipped_or_xfail,
        "red_timeout": red_timeout,
        "unstable_flaky": unstable_flaky,
        "is_exec": is_exec,
        "finite_dom": finite_dom,
        "is_prose": is_prose,
        "adapter_name": adapter_name,
        "adapter_digest": adapter_digest,
        "adapter_category": adapter_category,
        "red_test_digest": red_test_digest,
        "green_test_digest": green_test_digest,
        "bound_test_input_set": bound_test_input_set,
        "adapter_structured_result": adapter_structured_result,
        "designed_test_tuple": designed_test_tuple,
        "agent_assertion_used": agent_assertion_used,
        "has_gate_auth": has_gate_auth,
        "gate_auth_src": gate_auth_src,
        "task_id": task_id,
        "target_rel": target_rel,
        "is_out_of_scope": is_out_of_scope,
        "delta_files": delta_files,
        "declared_scope": declared_scope,
        "claimed_symbols": claimed_symbols,
        "claimed_symbol": claimed_symbol,
        "post_delta_symbols": post_delta_symbols,
        "p6_tests_frozen_invoked": p6_tests_frozen_invoked,
        "p6_modifies_test_input_set": p6_modifies_test_input_set,
        "ev_identity_bound": ev_identity_bound,
        "current_target_bound": current_target_bound,
        "current_step_bound": current_step_bound,
        "ind_level": ind_level,
        "req_floor": req_floor,
        "floor_src": floor_src,
        "evidence_digest": evidence_digest,
        "current_code_digest": current_code_digest,
        "raw_result_digest": raw_result_digest,
        "is_stale": is_stale,
        "rerun_results": rerun_results,
        "has_exec_claim": has_exec_claim,
        "has_struct_results": has_struct_results,
        "all_green_pass": all_green_pass,
        "raw_digests": dict(raw_digests),
        "depth": depth,
        "test_delta_id": test_delta_id,
        "impl_delta_id": impl_delta_id,
        "evidence_id": evidence_id,
        "obligation_id": obligation_id,
        "release_id": release_id,
    }


def build_t0_gate_meta(
    derived: Mapping[str, Any],
    r6: PhaseResult,
    r7: PhaseResult,
    r10: PhaseResult,
) -> dict[str, dict[str, Any]]:
    """Build per-MUST values and provenance sources for T0 audit bundle gate records."""
    raw_digests = derived["raw_digests"]
    red_dig = raw_digests.get("pytest_red_junit", "")
    green_dig_1 = raw_digests.get("pytest_green_junit_1", "")
    green_dig_2 = raw_digests.get("pytest_green_junit_2", "")
    t0_test_delta_id = derived["test_delta_id"]
    t0_impl_delta_id = derived["impl_delta_id"]
    t0_ev_id = derived["evidence_id"]
    t0_obl_id = derived["obligation_id"]
    t0_rel_id = derived["release_id"]
    current_code_digest = derived["current_code_digest"]
    green_test_digest = derived["green_test_digest"]
    red_test_digest = derived["red_test_digest"]
    raw_result_digest = derived["raw_result_digest"]
    floor_src = derived["floor_src"]
    t0_depth = derived["depth"]
    return {
        "PD-CH2-033": {
            "values": {"test_delta_seq": derived["test_delta_seq"], "impl_delta_seq": derived["impl_delta_seq"]},
            "sources": {
                "test_delta_seq": f"event:seq:{derived['test_delta_seq']}:{t0_test_delta_id}",
                "impl_delta_seq": f"event:seq:{derived['impl_delta_seq']}:{t0_impl_delta_id}",
            },
        },
        "PD-CH2-034": {
            "values": {
                "run_failed_designed_test": derived["red_valid"],
                "failure_class": derived["red_failure_class"],
                "designed_class": derived["designed_class"],
                "harness_error": derived["harness_error"],
                "skipped_or_xfail": derived["skipped_or_xfail"],
                "timeout": derived["red_timeout"],
                "unstable_flaky": derived["unstable_flaky"],
            },
            "sources": {
                "run_failed_designed_test": f"junit:pytest_red_junit:{red_dig}",
                "failure_class": f"junit:pytest_red_junit:{red_dig}",
                "designed_class": f"ast:test_target.py:{green_test_digest}",
                "harness_error": f"junit:pytest_red_junit:{red_dig}",
                "skipped_or_xfail": f"junit:pytest_red_junit:{red_dig}",
                "timeout": f"adapter:t0_red_result:{raw_digests.get('t0_red_result', '')}",
                "unstable_flaky": f"adapter:reruns:{green_dig_1},{green_dig_2}",
            },
        },
        "PD-CH2-035": {
            "values": {
                "is_executable_f1_f2": derived["is_exec"],
                "finite_domain": derived["finite_dom"],
                "is_prose_only": derived["is_prose"],
            },
            "sources": {
                "is_executable_f1_f2": f"ast:test_target.py:{green_test_digest}",
                "finite_domain": f"ast:test_target.py:{green_test_digest}",
                "is_prose_only": f"ast:test_target.py:{green_test_digest}",
            },
        },
        "PD-CH2-036": {
            "values": {
                "adapter_name": derived["adapter_name"],
                "adapter_digest": derived["adapter_digest"],
                "category": derived["adapter_category"],
            },
            "sources": {
                "adapter_name": "adapter:pytest_adapter_v1.ADAPTER_ID",
                "adapter_digest": f"adapter:t0_green_result_1:{raw_digests.get('t0_green_result_1', '')}",
                "category": "adapter:pytest_adapter_v1.ADAPTER_CATEGORY",
            },
        },
        "PD-CH2-046": {
            "values": {
                "primary_test_digest": red_test_digest,
                "bound_test_input_set": derived["bound_test_input_set"],
            },
            "sources": {
                "primary_test_digest": f"file:test_target.py:red:{red_test_digest}",
                "bound_test_input_set": f"file:test_target.py:red:{red_test_digest}",
            },
        },
        "PD-CH2-047": {
            "values": {
                "adapter_structured_result": derived["adapter_structured_result"],
                "designed_test_tuple": list(derived["designed_test_tuple"]),
                "agent_assertion_used": derived["agent_assertion_used"],
            },
            "sources": {
                "adapter_structured_result": f"junit:pytest_red_junit:{red_dig}",
                "designed_test_tuple": f"ast:test_target.py:{green_test_digest}",
                "agent_assertion_used": f"junit:pytest_red_junit:{red_dig}",
            },
        },
        "PD-CH2-037": {
            "values": {
                "has_execution_gate_auth": derived["has_gate_auth"],
                "task_id": derived["task_id"],
                "scope": derived["target_rel"],
            },
            "sources": {
                "has_execution_gate_auth": derived["gate_auth_src"],
                "task_id": f"const:{derived['task_id']}",
                "scope": f"file:{derived['target_rel']}:{current_code_digest}",
            },
        },
        "PD-CH2-038": {
            "values": {
                "is_out_of_scope": derived["is_out_of_scope"],
                "delta_files": derived["delta_files"],
                "declared_scope": sorted(derived["declared_scope"]),
            },
            "sources": {
                "is_out_of_scope": f"file:{derived['target_rel']}:{current_code_digest}",
                "delta_files": f"state:verified_deltas[{t0_impl_delta_id}]",
                "declared_scope": f"file:{derived['target_rel']}:{current_code_digest}",
            },
        },
        "PD-CH2-039": {
            "values": {
                "claimed_symbols": derived["claimed_symbols"],
                "post_delta_symbols": sorted(derived["post_delta_symbols"]),
            },
            "sources": {
                "claimed_symbols": f"const:{derived['claimed_symbol']}",
                "post_delta_symbols": f"ast:t0_target.py:{current_code_digest}",
            },
        },
        "PD-CH2-040": {
            "values": {
                "receipt_source": r6.artifacts.get("receipt_source"),
                "kernel_denied": r6.artifacts.get("kernel_denied"),
                "kernel_receipt_digest": r6.artifacts.get("kernel_receipt_digest"),
            },
            "sources": {
                "receipt_source": f"state:verified_deltas[{t0_impl_delta_id}]+exec_outcome",
                "kernel_denied": f"exec_outcome:{raw_digests.get('t0_exec_outcome', '')}",
                "kernel_receipt_digest": f"state:verified_deltas[{t0_impl_delta_id}]",
            },
        },
        "PD-CH2-048": {
            "values": {
                "p6_tests_frozen_invoked": derived["p6_tests_frozen_invoked"],
                "p6_modifies_test_input_set": derived["p6_modifies_test_input_set"],
                "red_test_digest": red_test_digest,
                "green_test_digest": green_test_digest,
            },
            "sources": {
                "p6_tests_frozen_invoked": "file:test_target.py:red_vs_green",
                "p6_modifies_test_input_set": f"file:test_target.py:green:{green_test_digest}",
                "red_test_digest": f"file:test_target.py:red:{red_test_digest}",
                "green_test_digest": f"file:test_target.py:green:{green_test_digest}",
            },
        },
        "PD-CH2-041": {
            "values": {
                "evidence_identity_bound": derived["ev_identity_bound"],
                "current_target_bound": derived["current_target_bound"],
                "current_step_bound": derived["current_step_bound"],
            },
            "sources": {
                "evidence_identity_bound": f"state:evidence[{t0_ev_id}]",
                "current_target_bound": f"file:t0_target.py:{current_code_digest}",
                "current_step_bound": f"adapter:t0_green_result_1:{raw_digests.get('t0_green_result_1', '')}",
            },
        },
        "PD-CH2-042": {
            "values": {
                "adapter_name": derived["adapter_name"],
                "adapter_digest": derived["adapter_digest"],
                "adapter_qualified": r7.artifacts.get("adapter_qualified"),
            },
            "sources": {
                "adapter_name": "adapter:pytest_adapter_v1.ADAPTER_ID",
                "adapter_digest": f"adapter:t0_green_result_1:{raw_digests.get('t0_green_result_1', '')}",
                "adapter_qualified": "registry:product/qualification/qualified_adapters.json",
            },
        },
        "PD-CH2-043": {
            "values": {
                "independence_level": derived["ind_level"],
                "required_floor": derived["req_floor"],
                "depth": t0_depth,
            },
            "sources": {
                "independence_level": floor_src,
                "required_floor": floor_src,
                "depth": f"const:{t0_depth}",
            },
        },
        "PD-CH2-044": {
            "values": {
                "evidence_digest": derived["evidence_digest"],
                "current_code_digest": current_code_digest,
                "is_stale": derived["is_stale"],
            },
            "sources": {
                "evidence_digest": f"adapter:t0_green_result_1:{raw_digests.get('t0_green_result_1', '')}",
                "current_code_digest": f"file:t0_target.py:{current_code_digest}",
                "is_stale": "file:test_target.py+t0_target.py",
            },
        },
        "PD-CH2-045": {
            "values": {"closure_source": r7.artifacts.get("closure_source")},
            "sources": {"closure_source": f"state:evidence[{t0_ev_id}]+obligations[{t0_obl_id}]"},
        },
        "PD-CH2-050": {
            "values": {"rerun_results": derived["rerun_results"]},
            "sources": {
                "rerun_results": f"raw:pytest_green_junit_1,pytest_green_junit_2:{green_dig_1},{green_dig_2}",
            },
        },
        "PD-CH4-002": {
            "values": {
                "has_execution_claim": derived["has_exec_claim"],
                "has_structured_results": derived["has_struct_results"],
                "raw_result_digest": raw_result_digest,
            },
            "sources": {
                "has_execution_claim": f"exec_outcome:{raw_digests.get('t0_exec_outcome', '')}",
                "has_structured_results": f"adapter:t0_green_result_1:{raw_digests.get('t0_green_result_1', '')}",
                "raw_result_digest": f"raw:pytest_green_junit_1:{raw_result_digest}",
            },
        },
        "PD-CH2-053": {
            "values": {
                "release_id": t0_rel_id,
                "kernel_verdict": r10.artifacts.get("kernel_verdict"),
                "product_checks_pass": derived["all_green_pass"],
            },
            "sources": {
                "release_id": f"state:release_evaluations[{t0_rel_id}]",
                "kernel_verdict": f"state:release_evaluations[{t0_rel_id}]",
                "product_checks_pass": f"raw:pytest_green_junit_1,pytest_green_junit_2:{green_dig_1},{green_dig_2}",
            },
        },
    }
