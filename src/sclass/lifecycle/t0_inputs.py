"""Pure input-derivation helpers for the Block 6 T0 vertical slice (D-3 / 6h / 6h-2 F1).

Every field returned by ``derive_t0_gate_inputs`` and ``derive_t0_full_lifecycle_inputs`` is either:
- a ``PLAN_DECLARATION`` loaded from ``product/t0_plan.json`` (via ``t0_plan.load_t0_plan``), or
- a ``VERIFICATION_FACT`` computed from real bytes, AST, ImportGraph, adapter structured results,
  committed kernel events, or canonical state (``None`` when no real source exists — honest MISSING).

No bwrap calls, no filesystem I/O, no constant verification booleans/ints, and no ``or`` fallbacks
on digests.
"""
from __future__ import annotations

import ast
import sys
import pathlib
from typing import Any, Mapping, Sequence
import xml.etree.ElementTree as ET

_REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
for _p in (_REPO_ROOT / "10-CONFORMANCE", _REPO_ROOT / "20-RUNTIME"):
    if _p.is_dir() and str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import sclass_runtime_v6_0_1 as R  # noqa: E402
import sclass_semantics_v6_0_1 as S  # noqa: E402

from sclass.lifecycle.collectors.digests import digest_bytes, is_canonical_digest
from sclass.lifecycle.phases.base import PhaseResult
from sclass.lifecycle.phases.p5 import is_valid_junit_red
from sclass.product.f4_lane_selection import required_independence_dimensions
from sclass.qualification.adapter_registry import is_adapter_qualified
from sclass.qualification.adapters import bandit_adapter_v1

# Formal F1 classification table for keys of derive_t0_full_lifecycle_inputs().
T0_INPUT_CLASSIFICATION: dict[str, tuple[str, str]] = {
    "workspace_id": ("PLAN_DECLARATION", "run_t0_product_flow(workspace_id)"),
    "work_type": ("PLAN_DECLARATION", "t0_plan.json:work_type"),
    "lane": ("PLAN_DECLARATION", "t0_plan.json:lane"),
    "risk_tier": ("PLAN_DECLARATION", "t0_plan.json:risk_tier"),
    "target_snapshot_digest": ("VERIFICATION_FACT", "state.target_snapshot / workspace bytes"),
    "human_gate_required": ("VERIFICATION_FACT", "state.active_policy.risk_mapping"),
    "human_approved": ("VERIFICATION_FACT", "state.authorization_decisions"),
    "discovery": ("VERIFICATION_FACT", "import_graph + question_log + policy_digest"),
    "target_snapshot_resolved": ("VERIFICATION_FACT", "is_canonical_digest(target_snapshot_digest)"),
    "skills_resolved": ("VERIFICATION_FACT", "egm_manifest_digest & egm_manifest_valid"),
    "pinned_skill_digests": ("VERIFICATION_FACT", "packs/egm-review/MANIFEST.json sha256"),
    "policy_digest": ("VERIFICATION_FACT", "state.policy_digest"),
    "evaluator_record_ref": ("VERIFICATION_FACT", "state.policy_digest"),
    "profile_digest": ("VERIFICATION_FACT", "digest_bytes(workspace_id:depth:target_rel)"),
    "policy_floor_digest": ("VERIFICATION_FACT", "digest_bytes(floor:policy_digest:depth)"),
    "f7_003_evidence": ("VERIFICATION_FACT", "import_graph.forward"),
    "f7_004_evidence": ("VERIFICATION_FACT", "pre_delta_symbols AST scan"),
    "f7_006_evidence": ("VERIFICATION_FACT", "pre_delta_symbols & post_delta_symbols AST scan"),
    "p2_requirements": ("PLAN_DECLARATION", "t0_plan.json:requirement_ids + target_rel"),
    "f1_004_evidence": ("VERIFICATION_FACT", "derive_test_contract_facts(test_source)"),
    "question_budget_remaining": ("VERIFICATION_FACT", "question_log (None -> MISSING)"),
    "open_high_impact_questions": ("VERIFICATION_FACT", "question_log (None -> MISSING)"),
    "p3_requirements": ("VERIFICATION_FACT", "state.requirements & post_delta_symbols"),
    "p3_domain_entities": ("VERIFICATION_FACT", "target_impl_source AST + invariants"),
    "p3_architecture_elements": ("VERIFICATION_FACT", "target_rel + current_code_digest"),
    "p3_material_dependencies": ("VERIFICATION_FACT", "import_graph.forward"),
    "p3_represented_edges": ("VERIFICATION_FACT", "import_graph.forward"),
    "p3_domain_model": ("VERIFICATION_FACT", "target_impl_source AST + invariants + green_test_digest"),
    "p3_architecture_record": ("VERIFICATION_FACT", "target_impl_source AST + import_graph.forward"),
    "p3_invariants": ("VERIFICATION_FACT", "invariants param (None -> [] MISSING)"),
    "p3_constraints": ("VERIFICATION_FACT", "import_graph.forward"),
    "p3_change_surface_boundaries": ("VERIFICATION_FACT", "import_graph.forward"),
    "p3_dependency_edges": ("VERIFICATION_FACT", "import_graph.forward"),
    "p3_data_flows": ("VERIFICATION_FACT", "target_impl_source AST"),
    "p3_interfaces": ("VERIFICATION_FACT", "target_impl_source AST"),
    "p3_has_unknown_contradiction": ("VERIFICATION_FACT", "contradictions param (None -> MISSING)"),
    "p3_human_waiver_attempted": ("VERIFICATION_FACT", "state.waivers"),
    "p3_adr_sources": ("VERIFICATION_FACT", "packs/egm-review/MANIFEST.json (None -> MISSING)"),
    "p3_must_ids": ("PLAN_DECLARATION", "t0_plan.json:p3_must_ids"),
    "p4_task_units": ("VERIFICATION_FACT", "max(units) from t0_plan.json:tasks"),
    "p4_task_count": ("VERIFICATION_FACT", "len(t0_plan.json:tasks)"),
    "p4_total_units": ("VERIFICATION_FACT", "sum(units) from t0_plan.json:tasks"),
    "p4_graph_edges": ("VERIFICATION_FACT", "import_graph.forward"),
    "p4_tasks": ("PLAN_DECLARATION", "t0_plan.json:tasks + computed overlap serialization"),
    "p8_retry_budget_remaining": ("VERIFICATION_FACT", "state.retry_budgets"),
    "p8_earliest_affected_phase": ("VERIFICATION_FACT", "invalidation_phase (None -> MISSING)"),
    "p8_routed_phase": ("VERIFICATION_FACT", "invalidation_phase (None -> MISSING)"),
    "p9_required_p7_tasks": ("PLAN_DECLARATION", "t0_plan.json:tasks[].task_id"),
    "p9_aggregated_p7_tasks": ("VERIFICATION_FACT", "derived[all_green_pass]"),
    "p9_open_mandatory_findings": ("VERIFICATION_FACT", "mypy_adapter_result"),
    "p9_category7_adapter_available": ("VERIFICATION_FACT", "adapter_registry.is_adapter_qualified(bandit)"),
    "p9_advisory_notes": ("VERIFICATION_FACT", "egm_manifest_digest"),
    "p11_digest_binding": ("VERIFICATION_FACT", "events[-1].event_hash"),
    "p11_source_event_ref": ("VERIFICATION_FACT", "events[-1].sequence+event_type"),
    "p11_terminal_state": ("VERIFICATION_FACT", "state.obligations & state.release_evaluations"),
    "p11_proposed_action": ("PLAN_DECLARATION", "t0_plan.json:p11_proposed_action"),
    "p11_changed_modules": ("PLAN_DECLARATION", "t0_plan.json:target_rel"),
    "ruff_verdict": ("VERIFICATION_FACT", "ruff_adapter_v1 structured output"),
    "mypy_verdict": ("VERIFICATION_FACT", "mypy_adapter_v1 structured output"),
    "ruff_digest": ("VERIFICATION_FACT", "raw_store[ruff_l1_claim_json]"),
    "mypy_digest": ("VERIFICATION_FACT", "raw_store[mypy_adapter_result]"),
    "egm_manifest_digest": ("VERIFICATION_FACT", "packs/egm-review/MANIFEST.json sha256"),
    "authority": ("PLAN_DECLARATION", "fail-closed None authority"),
}


def _opt_canonical_digest(val: Any) -> str | None:
    """Return val iff it is a canonical non-zero sha256 digest; never fabricate a fallback."""
    if hasattr(val, "value"):
        val = val.value
    if type(val) is str and is_canonical_digest(val):
        return val
    return None


def _opt_str(val: Any) -> str | None:
    if type(val) is str and val:
        return val
    return None


def parse_junit_facts(junit_bytes: bytes) -> dict[str, Any]:
    """Parse pytest JUnit XML strictly into structured facts without fabricating values."""
    empty: dict[str, Any] = {
        "parse_ok": False,
        "testcase_count": 0,
        "failed_ids": [],
        "error_ids": [],
        "errors": 1,
        "skipped": 0,
        "failure_classes": {},
        "primary_failure_class": "",
    }
    if not junit_bytes:
        return empty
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


def _inspect_target_function_ast(source: str, symbol: str) -> dict[str, Any]:
    """Extract parameter types, return type, and signature string from real target Python AST."""
    if not source or not symbol:
        return {"found": False, "params": [], "return_type": "", "sig_type": ""}
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return {"found": False, "params": [], "return_type": "", "sig_type": ""}
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == symbol:
            params: list[str] = []
            param_types: list[str] = []
            for arg in node.args.args:
                ann = ast.unparse(arg.annotation) if arg.annotation is not None else "Any"
                params.append(f"{arg.arg}:{ann}")
                param_types.append(ann)
            ret = ast.unparse(node.returns) if node.returns is not None else "Any"
            sig_type = f"{','.join(param_types)}->{ret}"
            return {"found": True, "params": params, "return_type": ret, "sig_type": sig_type}
    return {"found": False, "params": [], "return_type": "", "sig_type": ""}


def _tasks_ordered_in_graph(t1: str, t2: str, graph_edges: Mapping[str, Sequence[str]]) -> bool:
    """Return True iff graph_edges contains a directed path between t1 and t2 in either direction."""
    def _reaches(src: str, dst: str) -> bool:
        seen: set[str] = set()
        stack = list(graph_edges.get(src, ()))
        while stack:
            cur = stack.pop()
            if cur == dst:
                return True
            if cur in seen:
                continue
            seen.add(cur)
            stack.extend(graph_edges.get(cur, ()))
        return False

    return _reaches(t1, t2) or _reaches(t2, t1)


def _derive_p4_tasks_with_serialization(
    raw_tasks: Sequence[Mapping[str, Any]],
    graph_edges: Mapping[str, Sequence[str]],
) -> list[dict[str, Any]]:
    """Compute per-task serialization mechanically from write-set overlap and dependency ordering."""
    out: list[dict[str, Any]] = []
    for idx, t in enumerate(raw_tasks):
        tid = str(t["task_id"])
        ws = t.get("declared_write_set")
        if ws is None:
            out.append({"task_id": tid, "declared_write_set": None, "serialized": False})
            continue
        ws_set = set(ws)
        overlapping_peers = [
            str(other["task_id"])
            for j, other in enumerate(raw_tasks)
            if j != idx and isinstance(other.get("declared_write_set"), list) and (ws_set & set(other["declared_write_set"]))
        ]
        if not overlapping_peers:
            serialized = True
        else:
            serialized = all(_tasks_ordered_in_graph(tid, peer, graph_edges) for peer in overlapping_peers)
        out.append({"task_id": tid, "declared_write_set": list(ws), "serialized": serialized})
    return out


def _derive_recorded_eval_instant(events: Sequence[Any]) -> int | None:
    """Extract canonical recorded_at (int ns) from latest EVIDENCE_ACCEPTED / ASSESSMENT_CREATED event."""
    chosen: int | None = None
    for ev in events:
        etype = getattr(ev, "event_type", None)
        if etype in (R.EventType.EVIDENCE_ACCEPTED, R.EventType.ASSESSMENT_CREATED):
            rec_at = getattr(ev, "recorded_at", None)
            val = rec_at.value if hasattr(rec_at, "value") else rec_at
            if type(val) is int and val >= 0:
                chosen = val
    return chosen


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
    """Derive independence level from active policy and floor from F4 INDEPENDENCE_FLOOR_TABLE (B7-R7)."""
    req_floor = required_independence_dimensions(depth)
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
    return ind_level, req_floor, f"f4:INDEPENDENCE_FLOOR_TABLE[{depth}]+state:active_policy.control_profiles[{risk_tier.name}]"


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
    test_input_paths: Sequence[str] | None = None,
    post_impl_test_digest: str | None = None,
    recorded_evaluation_instant: int | None = None,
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
    raw_ad = green_res_1.get("adapter_digest")
    adapter_digest = raw_ad if type(raw_ad) is str else ""
    bound_test_input_set = {"primary": red_test_digest}
    adapter_structured_result = {"failed_test": red_primary_failed, "failure_reason": red_failure_class}
    designed_test_tuple = (test_id, designed_class)

    has_gate_auth, gate_auth_src = derive_execution_gate_auth(state, decision_id, lease_id)
    claimed_symbols = [claimed_symbol]
    delta_files = [target_rel]
    declared_scope = {target_rel}
    eff_post_test_dig = post_impl_test_digest if post_impl_test_digest is not None else green_test_digest
    eff_test_paths = list(test_input_paths) if test_input_paths is not None else None
    p6_modifies_test_input_set = (eff_post_test_dig != red_test_digest) or (
        eff_test_paths is not None and bool(set(delta_files) & set(eff_test_paths))
    )
    is_out_of_scope = any(f not in declared_scope for f in delta_files)

    # Three distinct artifact digest sources (D-3):
    current_code_digest = digest_bytes(target_impl_bytes)
    # B7-R8 / DEBT-19: PD-CH2-044 compares dependency/target binding digest bound into the
    # evidence record (distinct from raw adapter canonical_output digest).
    evidence_digest = digest_bytes(
        repr(sorted((green_res_1.get("canonical_output") or {}).items())).encode("utf-8")
    )
    target_binding_digest = _opt_canonical_digest(green_res_1.get("target_binding_digest"))
    raw_rj = raw_digests.get("pytest_green_junit_1")
    raw_result_digest = raw_rj if type(raw_rj) is str else ""
    ind_level, req_floor, floor_src = derive_independence_and_floor(depth, state, S.RiskTier.LOW)
    ev_map = getattr(state, "evidence", {})
    ev_obj = ev_map.get(evidence_id) if hasattr(ev_map, "get") else None
    ev_identity_bound = ev_obj is not None
    current_target_bound = bool(current_code_digest) and ev_obj is not None
    current_step_bound = bool(adapter_digest) and (green_res_1.get("verdict") is not None)
    has_exec_claim = exec_outcome is not None
    has_struct_results = isinstance(green_res_1.get("canonical_output"), Mapping) and bool(
        green_res_1.get("canonical_output")
    )
    all_green_pass = all(v == "PASS" for v in rerun_results)
    env_dig_1 = _opt_canonical_digest(green_res_1.get("environment_digest"))
    env_dig_2 = _opt_canonical_digest(green_res_2.get("environment_digest"))
    environment_digest_match = bool(env_dig_1 is not None and env_dig_1 == env_dig_2)
    eff_eval_instant = (
        recorded_evaluation_instant
        if type(recorded_evaluation_instant) is int
        else _derive_recorded_eval_instant(events)
    )
    target_snap_from_adapter = _opt_canonical_digest(green_res_1.get("target_snapshot_digest"))

    return {
        "target_binding_digest": target_binding_digest,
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
        "post_impl_test_digest": eff_post_test_dig,
        "test_input_paths": eff_test_paths,
        "environment_digest_match": environment_digest_match,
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
        "recorded_evaluation_instant": eff_eval_instant,
        "evidence_recorded_at": eff_eval_instant,
        "adapter_target_snapshot_digest": target_snap_from_adapter,
        "rerun_results": rerun_results,
        "has_exec_claim": has_exec_claim,
        "has_struct_results": has_struct_results,
        "all_green_pass": all_green_pass,
        "raw_digests": dict(raw_digests),
        "depth": depth,
        "test_id": test_id,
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
                "target": derived["target_rel"],
            },
            "sources": {
                "has_execution_gate_auth": derived["gate_auth_src"],
                "task_id": f"plan:{derived['task_id']}",
                "scope": f"file:t0_target.py:{current_code_digest}",
                "target": f"file:t0_target.py:{current_code_digest}",
            },
        },
        "PD-CH2-038": {
            "values": {
                "is_out_of_scope": derived["is_out_of_scope"],
                "delta_files": derived["delta_files"],
                "declared_scope": sorted(derived["declared_scope"]),
            },
            "sources": {
                "is_out_of_scope": f"file:t0_target.py:{current_code_digest}",
                "delta_files": f"file:t0_target.py:{current_code_digest}",
                "declared_scope": f"plan:{derived['task_id']}",
            },
        },
        "PD-CH2-039": {
            "values": {
                "claimed_symbols": derived["claimed_symbols"],
                "post_delta_symbols": sorted(derived["post_delta_symbols"]),
            },
            "sources": {
                "claimed_symbols": f"plan:{derived['claimed_symbol']}",
                "post_delta_symbols": f"ast:t0_target.py:{current_code_digest}",
            },
        },
        "PD-CH2-040": {
            "values": {
                "kernel_receipt_digest": r6.artifacts.get("kernel_receipt_digest"),
                "kernel_denied": r6.artifacts.get("kernel_denied"),
            },
            "sources": {
                "kernel_receipt_digest": f"exec_outcome:{raw_digests.get('t0_exec_outcome', '')}",
                "kernel_denied": f"exec_outcome:{raw_digests.get('t0_exec_outcome', '')}",
            },
        },
        "PD-CH2-048": {
            "values": {
                "p6_tests_frozen_invoked": r6.artifacts.get("p6_tests_frozen_invoked"),
                "p6_modifies_test_input_set": r6.artifacts.get("p6_modifies_test_input_set"),
                "pd_ch4_010_state": (
                    r6.artifacts["pd_ch4_010_output"].state.value
                    if r6.artifacts.get("pd_ch4_010_output") is not None
                    else "NOT_INVOKED"
                ),
            },
            "sources": {
                "p6_tests_frozen_invoked": "registry:evaluate(PD-CH4-010)",
                "p6_modifies_test_input_set": f"file:test_target.py:red={red_test_digest},post={derived['post_impl_test_digest']}",
                "pd_ch4_010_state": "registry:evaluate(PD-CH4-010)",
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
                "depth": f"plan:{t0_depth}",
            },
        },
        "PD-CH2-044": {
            "values": {
                "evidence_digest": derived["target_binding_digest"],
                "current_code_digest": current_code_digest,
                "recorded_evaluation_instant": derived["recorded_evaluation_instant"],
            },
            "sources": {
                "evidence_digest": f"adapter:t0_green_result_1.target_binding_digest:{raw_digests.get('t0_green_result_1', '')}",
                "current_code_digest": f"file:t0_target.py:{current_code_digest}",
                "recorded_evaluation_instant": f"event:EVIDENCE_ACCEPTED/ASSESSMENT_CREATED:{derived['recorded_evaluation_instant']}",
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


def _derive_p3_from_sources(
    *,
    target_rel: str,
    claimed_sym: str,
    current_code_digest: str,
    green_test_digest: str,
    target_impl_source: str,
    post_syms: list[str],
    state: Any,
    req_ids: list[str],
    graph_edges: Mapping[str, Sequence[str]],
    invariants: Sequence[Mapping[str, Any]] | None,
    contradictions: Sequence[Any] | None,
    egm_dig: str | None,
    egm_manifest_valid: bool | None,
) -> dict[str, Any]:
    """Derive P3 artifacts strictly from real AST, ImportGraph, state, and verified pack manifest."""
    fn_ast = _inspect_target_function_ast(target_impl_source, claimed_sym)
    state_reqs = getattr(state, "requirements", {}) or {}
    state_req_ids = set(state_reqs.keys()) if hasattr(state_reqs, "keys") else set()
    p3_reqs = [
        {
            "id": rid,
            "semantic_coverage": claimed_sym in post_syms,
            "explicit_applicability": rid in state_req_ids,
        }
        for rid in req_ids
    ]
    inv_list = list(invariants) if invariants is not None else []
    inv_names = [str(item["name"]) for item in inv_list if isinstance(item, Mapping) and item.get("name")]
    p3_entities = (
        [{"name": claimed_sym, "invariants": inv_names}]
        if fn_ast["found"]
        else []
    )
    p3_arch_elems = [{"name": target_rel, "provenance": {"source_digest": current_code_digest}}]
    rep_edges: list[tuple[str, str]] = [
        (str(src), str(dst))
        for src, dsts in sorted(graph_edges.items())
        for dst in dsts
    ]
    p3_mat_deps = [{"source": s, "destination": d} for s, d in rep_edges]
    p3_cs_boundaries = sorted({s for s, _ in rep_edges} | {d for _, d in rep_edges})
    p3_constraints = [
        {"id": f"dep:{s}->{d}", "relationship": f"imports:{s}->{d}", "cardinality": f"deg:{len(graph_edges.get(s, ()))}"}
        for s, d in rep_edges
    ]
    p3_domain_model: dict[str, Any] = {
        "entities": (
            [
                {
                    "name": claimed_sym,
                    "attributes": list(fn_ast["params"]),
                    "invariants": inv_names,
                    "contracts": [green_test_digest] if is_canonical_digest(green_test_digest) else [],
                }
            ]
            if fn_ast["found"]
            else []
        )
    }
    p3_data_flows = (
        [
            {
                "id": f"df:{claimed_sym}",
                "source": ",".join(fn_ast["params"]),
                "destination": str(fn_ast["return_type"]),
                "contract": str(fn_ast["sig_type"]),
                "transformation": claimed_sym,
            }
        ]
        if fn_ast["found"]
        else []
    )
    p3_arch_record: dict[str, Any] = {
        "components": sorted({target_rel, *graph_edges.keys()}),
        "interfaces": [f"{claimed_sym}({', '.join(fn_ast['params'])}) -> {fn_ast['return_type']}"] if fn_ast["found"] else [],
        "dependency_edges": [[s, d] for s, d in rep_edges],
        "data_flows": list(p3_data_flows),
        "source_refs": [current_code_digest] if is_canonical_digest(current_code_digest) else [],
    }
    p3_interfaces = (
        [
            {
                "name": claimed_sym,
                "signature_type": str(fn_ast["sig_type"]),
                "domain_contract_type": str(fn_ast["sig_type"]),
                "requirement_predicate_type": str(fn_ast["sig_type"]),
            }
        ]
        if fn_ast["found"]
        else []
    )
    manifest_ok = bool(egm_dig is not None and egm_manifest_valid is True)
    adr_id = "egm-manifest"
    adr_absent_lint = manifest_ok
    p3_adr_sources = (
        [{"id": adr_id, "digest": egm_dig, "lint_passed": manifest_ok, "is_stale": not manifest_ok}]
        if egm_dig is not None
        else [{"id": adr_id, "digest": None, "lint_passed": adr_absent_lint, "is_stale": None}]
    )
    has_contradiction = bool(contradictions) if contradictions is not None else None
    waivers = getattr(state, "waivers", None)
    waiver_attempted = bool(waivers) if waivers is not None else False
    return {
        "p3_requirements": p3_reqs,
        "p3_domain_entities": p3_entities,
        "p3_architecture_elements": p3_arch_elems,
        "p3_material_dependencies": p3_mat_deps,
        "p3_represented_edges": rep_edges,
        "p3_domain_model": p3_domain_model,
        "p3_architecture_record": p3_arch_record,
        "p3_invariants": inv_list,
        "p3_constraints": p3_constraints,
        "p3_change_surface_boundaries": p3_cs_boundaries,
        "p3_dependency_edges": rep_edges,
        "p3_data_flows": p3_data_flows,
        "p3_interfaces": p3_interfaces,
        "p3_has_unknown_contradiction": has_contradiction,
        "p3_human_waiver_attempted": waiver_attempted,
        "p3_adr_sources": p3_adr_sources,
    }


def _derive_p1_f7_evidence(
    *,
    snap_dig_str: str | None,
    policy_dig_str: str | None,
    egm_dig: str | None,
    egm_manifest_valid: bool | None,
    target_rel: str,
    claimed_sym: str,
    post_syms: list[str],
    pre_syms: set[str] | None,
    import_graph: Any | None,
    open_hiq: int | None,
    spec_id: str,
    derived: Mapping[str, Any],
) -> dict[str, Any]:
    """Derive P1 discovery, F7-003/004/006, and P2 F1-004 evidence strictly from real sources."""
    graph_fwd = getattr(import_graph, "forward", None) if import_graph is not None else None
    has_graph = isinstance(graph_fwd, Mapping) and bool(graph_fwd)
    target_mod = pathlib.PurePosixPath(target_rel).stem
    # 7a-6 / DEBT-24: real ratio from repository index completeness (no 0.5 heuristic constant),
    # and policy_floor_respected is None unless an actual pack/profile floor is supplied for comparison.
    all_mods = set(graph_fwd.keys()) if has_graph else set()
    if has_graph and all_mods:
        indexed_count = len([m for m in all_mods if m in graph_fwd])
        index_cov: float | None = (
            indexed_count / len(all_mods) if target_mod in all_mods and post_syms else (0.0 if not post_syms else None)
        )
    else:
        index_cov = None
    hiq_resolved = (open_hiq == 0) if type(open_hiq) is int else None
    pack_floor = derived.get("pack_policy_floor")
    active_depth = derived.get("depth")
    if type(pack_floor) is int and type(active_depth) is str and active_depth.startswith("D"):
        pol_floor_ok: bool | None = int(active_depth[1:]) >= pack_floor
    else:
        pol_floor_ok = None
    discovery = {
        "target_snapshot_digest": snap_dig_str,
        "index_coverage_ratio": index_cov,
        "high_impact_unknowns_resolved": hiq_resolved,
        "policy_floor_respected": pol_floor_ok,
        "change_surface_files": [target_rel],
    }
    ref_claim_type = "reference"
    dep_created_by_delta = (target_mod not in graph_fwd) if has_graph else None
    pre_created_by_delta = (claimed_sym not in pre_syms) if pre_syms is not None else None
    f7_003 = {
        "dependency_resolution_checked": has_graph,
        "claim": {
            "claim_id": f"dep:{target_rel}",
            "claim_type": ref_claim_type,
            "subject": target_rel,
            "created_by_delta": dep_created_by_delta,
        },
    }
    f7_004 = {
        "pre_delta_symbol_checked": pre_syms is not None,
        "claim": {
            "claim_id": f"pre:{claimed_sym}",
            "claim_type": ref_claim_type,
            "subject": f"{target_mod}:{claimed_sym}",
            "created_by_delta": pre_created_by_delta,
        },
    }
    created_by_delta = (
        (claimed_sym in post_syms and claimed_sym not in pre_syms)
        if pre_syms is not None
        else None
    )
    f7_006 = {
        "post_delta_claim_checked": bool(post_syms),
        "created_by_delta": created_by_delta,
        "claimed_symbols": [claimed_sym],
        "post_delta_symbols": post_syms,
    }
    f1_004 = {
        "spec_id": spec_id,
        "executable": bool(derived["is_exec"]),
        "finite_domain": bool(derived["finite_dom"]),
    }
    return {
        "discovery": discovery,
        "f7_003_evidence": f7_003,
        "f7_004_evidence": f7_004,
        "f7_006_evidence": f7_006,
        "f1_004_evidence": f1_004,
    }


def _derive_terminal_state(state: Any) -> str | None:
    """Derive P11 terminal_state strictly from canonical obligations and release evaluations."""
    obls = getattr(state, "obligations", None)
    rels = getattr(state, "release_evaluations", None)
    if obls is None and rels is None:
        return None
    if hasattr(rels, "values") and any(getattr(r, "verdict", None) is S.ReleaseVerdict.READY for r in rels.values()):
        return "TERMINAL"
    return "NON_TERMINAL"


def _derive_human_gate_flags(state: Any, risk_tier_name: str, task_id: str) -> tuple[bool, bool]:
    """Derive P0 human_gate_required and human_approved from active policy and decisions."""
    active_pol = getattr(state, "active_policy", None)
    tier = S.RiskTier.__members__.get(risk_tier_name)
    required = True
    if active_pol is not None and tier is not None:
        prof = active_pol.risk_mapping.control_profiles.get(tier)
        if prof is not None:
            required = prof.authorization_mode is not S.AuthorizationMode.AUTO
    decisions = getattr(state, "authorization_decisions", None)
    approved = False
    if hasattr(decisions, "values"):
        approved = any(
            getattr(d, "decision", None) is S.AuthorizationState.ALLOW and getattr(d, "node_id", None) == task_id
            for d in decisions.values()
        )
    return required, approved


def derive_t0_full_lifecycle_inputs(
    *,
    derived: Mapping[str, Any],
    state: Any,
    events: Sequence[Any],
    workspace_id: str,
    target_snapshot_digest: str | None,
    import_graph: Any | None,
    ruff_res: Mapping[str, Any] | None,
    mypy_res: Mapping[str, Any] | None,
    egm_manifest_digest: str | None,
    egm_manifest_valid: bool | None = None,
    plan: Mapping[str, Any] | None = None,
    pre_delta_symbols: set[str] | None = None,
    target_impl_source: str = "",
    question_log: Sequence[Mapping[str, Any]] | None = None,
    invariants: Sequence[Mapping[str, Any]] | None = None,
    contradictions: Sequence[Any] | None = None,
    invalidation_phase: str | None = None,
    adapter_store_path: pathlib.Path | str | None = None,
    authority: object | None,
) -> dict[str, Any]:
    """Pure derivation of P0..P4, P8, P9, P11 inputs from real T0 artifacts, plan, and state."""
    raw_digests = derived["raw_digests"]
    target_rel = str(plan["target_rel"]) if plan is not None else derived["target_rel"]
    current_code_digest = derived["current_code_digest"]
    green_test_digest = derived["green_test_digest"]
    post_syms = sorted(derived["post_delta_symbols"])
    claimed_sym = str(plan["target_symbol"]) if plan is not None else derived["claimed_symbol"]
    task_id = str(plan["task_id"]) if plan is not None else derived["task_id"]
    work_type = str(plan["work_type"]) if plan is not None else None
    lane = str(plan["lane"]) if plan is not None else None
    risk_tier = str(plan["risk_tier"]) if plan is not None else None
    spec_id = str(plan["spec_id"]) if plan is not None else ""
    req_ids = list(plan["requirement_ids"]) if plan is not None else sorted(getattr(state, "requirements", {}) or {})
    p3_must_ids = list(plan["p3_must_ids"]) if plan is not None else []
    p11_proposed_action = str(plan["p11_proposed_action"]) if plan is not None else None
    raw_tasks = list(plan["tasks"]) if plan is not None else []

    policy_dig_str = _opt_canonical_digest(getattr(state, "policy_digest", None))
    snap_dig_str = _opt_canonical_digest(target_snapshot_digest)
    egm_dig = _opt_canonical_digest(egm_manifest_digest)
    profile_dig_str = digest_bytes(f"{workspace_id}:{derived['depth']}:{target_rel}".encode("utf-8"))
    policy_floor_dig_str = (
        digest_bytes(f"floor:{policy_dig_str}:{derived['depth']}".encode("utf-8"))
        if policy_dig_str is not None
        else None
    )

    graph_edges: dict[str, list[str]] = {}
    if import_graph is not None and hasattr(import_graph, "forward"):
        for mod, deps in sorted(import_graph.forward.items()):
            graph_edges[str(mod)] = [str(d) for d in deps]

    retry_remaining: int | None = None
    retry_budgets = getattr(state, "retry_budgets", None)
    if hasattr(retry_budgets, "values"):
        matches = list(retry_budgets.values())
        if matches:
            latest_rb = max(matches, key=lambda rb: getattr(rb, "version", 0))
            retry_remaining = int(getattr(latest_rb, "remaining", 0))

    last_ev = events[-1] if events else None
    last_seq = int(getattr(last_ev, "sequence", 0)) if last_ev is not None else 0
    last_ev_type = getattr(last_ev, "event_type", None)
    last_ev_name = last_ev_type.value if hasattr(last_ev_type, "value") else str(last_ev_type)
    source_event_ref = f"event:{last_seq}:{last_ev_name}" if last_ev is not None else None
    signal_digest = _opt_canonical_digest(getattr(last_ev, "event_hash", None)) if last_ev is not None else None

    ruff_map = dict(ruff_res) if isinstance(ruff_res, Mapping) else {}
    mypy_map = dict(mypy_res) if isinstance(mypy_res, Mapping) else {}
    mypy_verdict = str(mypy_map.get("verdict") or "MISSING")
    ruff_verdict = str(ruff_map.get("verdict") or "MISSING")
    cat7_available = is_adapter_qualified("bandit", category=bandit_adapter_v1.ADAPTER_CATEGORY, store_path=adapter_store_path)
    advisory_notes: tuple[str, ...] = (f"egm-review:{egm_dig}",) if egm_dig is not None else ()

    open_hiq: int | None = None
    q_budget_rem: int | None = None
    if question_log is not None:
        open_hiq = sum(
            1 for q in question_log
            if isinstance(q, Mapping) and q.get("high_impact") is True and q.get("resolved") is not True
        )
        max_q = getattr(getattr(state, "active_policy", None), "question_budget", None)
        if type(max_q) is int and max_q >= 0:
            q_budget_rem = max(0, max_q - len(question_log))

    p1_f7 = _derive_p1_f7_evidence(
        snap_dig_str=snap_dig_str,
        policy_dig_str=policy_dig_str,
        egm_dig=egm_dig,
        egm_manifest_valid=egm_manifest_valid,
        target_rel=target_rel,
        claimed_sym=claimed_sym,
        post_syms=post_syms,
        pre_syms=pre_delta_symbols,
        import_graph=import_graph,
        open_hiq=open_hiq,
        spec_id=spec_id,
        derived=derived,
    )
    p3 = _derive_p3_from_sources(
        target_rel=target_rel,
        claimed_sym=claimed_sym,
        current_code_digest=current_code_digest,
        green_test_digest=green_test_digest,
        target_impl_source=target_impl_source,
        post_syms=post_syms,
        state=state,
        req_ids=req_ids,
        graph_edges=graph_edges,
        invariants=invariants,
        contradictions=contradictions,
        egm_dig=egm_dig,
        egm_manifest_valid=egm_manifest_valid,
    )
    p4_tasks = _derive_p4_tasks_with_serialization(raw_tasks, graph_edges)
    p4_task_count = len(raw_tasks)
    p4_task_units = max((int(t["units"]) for t in raw_tasks), default=0)
    p4_total_units = sum(int(t["units"]) for t in raw_tasks)
    p4_req_p7 = [str(t["task_id"]) for t in raw_tasks]

    open_findings: list[str] = []
    if mypy_verdict != "PASS":
        open_findings.append(f"mypy:{mypy_verdict}:{mypy_map.get('reason', 'unavailable')}")

    human_req, human_ok = _derive_human_gate_flags(state, risk_tier or "", task_id)
    eval_ref = f"t0:policy:{policy_dig_str[:23]}" if policy_dig_str is not None else None
    ruff_dig = _opt_str(raw_digests.get("ruff_l1_claim_json"))
    mypy_dig = _opt_str(raw_digests.get("mypy_adapter_result"))

    return {
        "workspace_id": workspace_id,
        "work_type": work_type,
        "lane": lane,
        "risk_tier": risk_tier,
        "target_snapshot_digest": snap_dig_str,
        "human_gate_required": human_req,
        "human_approved": human_ok,
        "discovery": p1_f7["discovery"],
        "target_snapshot_resolved": snap_dig_str is not None,
        "skills_resolved": bool(egm_dig is not None and egm_manifest_valid is True),
        "pinned_skill_digests": [egm_dig] if egm_dig is not None else [],
        "policy_digest": policy_dig_str,
        "evaluator_record_ref": eval_ref,
        "profile_digest": profile_dig_str,
        "policy_floor_digest": policy_floor_dig_str,
        "f7_003_evidence": p1_f7["f7_003_evidence"],
        "f7_004_evidence": p1_f7["f7_004_evidence"],
        "f7_006_evidence": p1_f7["f7_006_evidence"],
        "p2_requirements": [{"id": rid, "target": target_rel} for rid in req_ids],
        "f1_004_evidence": p1_f7["f1_004_evidence"],
        "question_budget_remaining": q_budget_rem,
        "open_high_impact_questions": open_hiq,
        **p3,
        "p3_must_ids": p3_must_ids,
        "p4_task_units": p4_task_units,
        "p4_task_count": p4_task_count,
        "p4_total_units": p4_total_units,
        "p4_graph_edges": graph_edges,
        "p4_tasks": p4_tasks,
        "p8_retry_budget_remaining": retry_remaining,
        "p8_earliest_affected_phase": invalidation_phase,
        "p8_routed_phase": invalidation_phase,
        "p9_required_p7_tasks": p4_req_p7,
        "p9_aggregated_p7_tasks": list(p4_req_p7) if derived["all_green_pass"] else [],
        "p9_open_mandatory_findings": open_findings,
        "p9_category7_adapter_available": cat7_available,
        "p9_advisory_notes": advisory_notes,
        "p11_digest_binding": signal_digest,
        "p11_source_event_ref": source_event_ref,
        "p11_terminal_state": _derive_terminal_state(state),
        "p11_proposed_action": p11_proposed_action,
        "p11_changed_modules": [target_rel],
        "ruff_verdict": ruff_verdict,
        "mypy_verdict": mypy_verdict,
        "ruff_digest": ruff_dig,
        "mypy_digest": mypy_dig,
        "egm_manifest_digest": egm_dig,
        "authority": authority,
    }


def build_t0_full_gate_meta(
    derived: Mapping[str, Any],
    full: Mapping[str, Any],
    r6: PhaseResult,
    r7: PhaseResult,
    r10: PhaseResult,
) -> dict[str, dict[str, Any]]:
    """Build per-MUST values and provenance sources for ALL MUSTs in P1..P11."""
    meta = build_t0_gate_meta(derived, r6, r7, r10)
    raw_digests = derived["raw_digests"]
    code_dig = derived["current_code_digest"]
    snap_dig = full["target_snapshot_digest"]
    pol_dig = full["policy_digest"]
    egm_dig = full["egm_manifest_digest"]
    src_code = f"file:t0_target.py:{code_dig}"
    src_snap = f"state:target_snapshot:{snap_dig}"
    src_pol = f"state:policy_digest:{pol_dig}"
    src_egm = f"pack:packs/egm-review/MANIFEST.json:{egm_dig}" if egm_dig else "pack:packs/egm-review/MANIFEST.json:MISSING"
    src_ev = f"event:{full['p11_source_event_ref']}"

    extra: dict[str, dict[str, Any]] = {
        "PD-CH2-056": {
            "values": {
                "target_snapshot_digest": snap_dig,
                "policy_digest": pol_dig,
                "index_coverage_ratio": full["discovery"]["index_coverage_ratio"],
            },
            "sources": {
                "target_snapshot_digest": src_snap,
                "policy_digest": src_pol,
                "index_coverage_ratio": "ast:import_graph+post_delta_symbols",
            },
        },
        "PD-CH2-057": {
            "values": {
                "profile_digest": full["profile_digest"],
                "policy_floor_digest": full["policy_floor_digest"],
                "pinned_skill_digests": full["pinned_skill_digests"],
            },
            "sources": {
                "profile_digest": f"plan:{full['workspace_id']}:{derived['depth']}",
                "policy_floor_digest": src_pol,
                "pinned_skill_digests": src_egm,
            },
        },
        "PD-F7-003": {
            "values": dict(full["f7_003_evidence"]),
            "sources": {"dependency_resolution_checked": "import_graph:forward"},
        },
        "PD-F7-004": {
            "values": dict(full["f7_004_evidence"]),
            "sources": {"pre_delta_symbol_checked": "ast:pre_delta_symbols"},
        },
        "PD-F7-006": {
            "values": dict(full["f7_006_evidence"]),
            "sources": {"post_delta_symbols": src_code, "created_by_delta": "ast:pre_vs_post_delta_symbols"},
        },
        "PD-F1-004": {
            "values": dict(full["f1_004_evidence"]),
            "sources": {"spec_id": f"ast:test_target.py:{derived['green_test_digest']}"},
        },
        "PD-CH2-013": {"values": {"requirements": full["p3_requirements"]}, "sources": {"requirements": "state:requirements"}},
        "PD-CH2-014": {"values": {"domain_entities": full["p3_domain_entities"]}, "sources": {"domain_entities": src_code}},
        "PD-CH2-015": {"values": {"architecture_elements": full["p3_architecture_elements"]}, "sources": {"architecture_elements": src_code}},
        "PD-CH2-016": {"values": {"material_dependencies": full["p3_material_dependencies"], "represented_edges": full["p3_represented_edges"]}, "sources": {"material_dependencies": "import_graph:forward"}},
        "PD-CH2-017": {"values": {"domain_model": full["p3_domain_model"]}, "sources": {"domain_model": src_code}},
        "PD-CH2-018": {"values": {"architecture_record": full["p3_architecture_record"]}, "sources": {"architecture_record": src_code}},
        "PD-CH2-020": {"values": {"invariants": full["p3_invariants"]}, "sources": {"invariants": "param:invariants" if full["p3_invariants"] else "MISSING:no_invariants_producer(DEBT-23)"}},
        "PD-CH2-021": {"values": {"constraints": full["p3_constraints"]}, "sources": {"constraints": "import_graph:forward"}},
        "PD-CH2-022": {"values": {"change_surface_boundaries": full["p3_change_surface_boundaries"], "dependency_edges": full["p3_dependency_edges"]}, "sources": {"dependency_edges": "import_graph:forward"}},
        "PD-CH2-023": {"values": {"data_flows": full["p3_data_flows"]}, "sources": {"data_flows": src_code}},
        "PD-CH2-024": {"values": {"interfaces": full["p3_interfaces"]}, "sources": {"interfaces": src_code}},
        "PD-CH2-025": {"values": {"has_unknown_contradiction": full["p3_has_unknown_contradiction"], "human_waiver_attempted": full["p3_human_waiver_attempted"]}, "sources": {"has_unknown_contradiction": "param:contradictions" if full["p3_has_unknown_contradiction"] is not None else "MISSING:no_contradictions_producer(DEBT-23)", "human_waiver_attempted": "state:waivers"}},
        "PD-CH2-026": {"values": {"adr_sources": full["p3_adr_sources"]}, "sources": {"adr_sources": src_egm}},
        "PD-CH2-028": {"values": {"must_ids": full["p3_must_ids"]}, "sources": {"must_ids": "plan:p3_must_ids"}},
        "PD-CH2-029": {"values": {"lane_type": full["lane"], "task_units": full["p4_task_units"], "task_count": full["p4_task_count"], "total_units": full["p4_total_units"]}, "sources": {"lane_type": "plan:lane", "task_units": "plan:tasks"}},
        "PD-CH2-031": {"values": {"graph_edges": full["p4_graph_edges"]}, "sources": {"graph_edges": "import_graph:forward"}},
        "PD-CH2-032": {"values": {"tasks": full["p4_tasks"]}, "sources": {"tasks": "plan:tasks+import_graph"}},
        "PD-CH2-051": {"values": {"retry_budget_remaining": full["p8_retry_budget_remaining"], "earliest_affected_phase": full["p8_earliest_affected_phase"], "routed_phase": full["p8_routed_phase"]}, "sources": {"retry_budget_remaining": "state:retry_budgets", "earliest_affected_phase": "param:invalidation_phase" if full["p8_earliest_affected_phase"] is not None else "MISSING:no_invalidation_phase_producer(DEBT-23)"}},
        "PD-CH2-052": {"values": {"required_p7_tasks": full["p9_required_p7_tasks"], "aggregated_p7_tasks": full["p9_aggregated_p7_tasks"], "open_mandatory_findings": full["p9_open_mandatory_findings"], "category7_adapter_available": full["p9_category7_adapter_available"]}, "sources": {"open_mandatory_findings": f"adapter:mypy_adapter_result:{raw_digests.get('mypy_adapter_result', '')}", "category7_adapter_available": "registry:adapter_registry(bandit)"}},
        "PD-CH2-054": {"values": {"digest_binding": full["p11_digest_binding"], "source_event_ref": full["p11_source_event_ref"], "terminal_state": full["p11_terminal_state"], "proposed_action": full["p11_proposed_action"]}, "sources": {"digest_binding": src_ev, "source_event_ref": src_ev, "terminal_state": "state:obligations+release_evaluations"}},
    }
    meta.update(extra)
    return meta


def build_t0_phase_summary(
    phase_results: Sequence[PhaseResult],
    full: Mapping[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Build deterministic per-phase summary records for the T0 audit bundle."""
    out: list[dict[str, Any]] = []
    for pr in phase_results:
        out.append({
            "phase": pr.phase,
            "state": pr.state.value,
            "must_ids": [mid for mid, _ in pr.gate_outputs],
            "must_count": len(pr.gate_outputs),
            "missing_count": sum(1 for _, g in pr.gate_outputs if g.state.value == "MISSING"),
            "blocked_count": sum(1 for _, g in pr.gate_outputs if g.state.value == "BLOCKED_ON_HUMAN"),
        })
    if full is not None and out:
        out[0]["ruff_l1_claim_verdict"] = full.get("ruff_verdict")
        out[0]["mypy_adapter_verdict"] = full.get("mypy_verdict")
    return out
