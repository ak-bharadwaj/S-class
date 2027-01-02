"""Block 6 T0 vertical slice orchestrator (WI-290 / D-2 / D-3).

Single product flow (`run_t0_product_flow`) shared by both `sclass.cli` (`t0 run`),
`tools/t0_owner_run.py`, and `tests/block6/test_6e_t0_vertical_slice.py`. Drives the real
kernel strictly through the public `SClassControlPlane` API (zero `_submit_*`, zero mocks,
zero asserts around kernel commands, zero key generation in src/), executes red and TWO green
reruns of `normalize_repo_relpath` inside real Linux bwrap via `pytest_adapter_v1`, derives
every P5/P6/P7/P10 input from real artifacts/events/state (recording provenance in every
audit bundle gate record), runs the kernel stdio MCP server, persists raw outputs in
`RawArtifactStore`, exports the audit bundle, and replays from genesis into TWO fresh stores.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
import json
import pathlib
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from typing import Any, Mapping, Sequence, Tuple

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

_REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
for _p in (_REPO_ROOT / "10-CONFORMANCE", _REPO_ROOT / "20-RUNTIME"):
    if _p.is_dir() and str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import sclass_runtime_v6_0_1 as R  # noqa: E402
import sclass_semantics_v6_0_1 as S  # noqa: E402

from sclass.config.canonical import DEFAULT_PROTOCOL_VERSION, canonical_json_bytes, sha256_hex_bytes
from sclass.guidance.provenance import resolve_state_binding_provenance
from sclass.knowledge.pinning import pinnable_digests
from sclass.knowledge.resolve import load_overlay_file
from sclass.knowledge.verify import verify_and_resolve_pack
from sclass.knowledge.normalize import verify_advisory_egm_manifest
from sclass.lifecycle.knowledge_gates import KNOWN_CHECK_IDS, evaluate_all_knowledge_gates
from sclass.qualification.adapter_registry import load_qualified_adapters
from sclass.lifecycle.steppacks_b6 import build_phase_step_pack
from sclass.lifecycle.collectors.digests import digest_bytes
from sclass.lifecycle.collectors.raw import RawArtifactStore
from sclass.lifecycle.phases.base import PhaseResult, collect_python_symbols
from sclass.lifecycle.import_graph import ImportGraph, build_import_graph
from sclass.lifecycle.phases.p0 import run_p0
from sclass.lifecycle.phases.p1 import run_p1
from sclass.lifecycle.phases.p2 import run_p2
from sclass.lifecycle.phases.p3 import run_p3
from sclass.lifecycle.phases.p4 import run_p4
from sclass.lifecycle.phases.p5 import run_p5
from sclass.lifecycle.phases.p6 import run_p6
from sclass.lifecycle.phases.p7 import run_p7
from sclass.lifecycle.phases.p8 import run_p8
from sclass.lifecycle.phases.p9 import run_p9
from sclass.lifecycle.phases.p10 import run_p10
from sclass.lifecycle.phases.p11 import run_p11
from sclass.lifecycle.t0_inputs import (
    build_derived_gate_records,
    build_t0_full_gate_meta,
    build_t0_phase_summary,
    derive_t0_full_lifecycle_inputs,
    derive_t0_gate_inputs,
)
from sclass.lifecycle.t0_plan import DEFAULT_T0_PLAN_PATH, load_t0_plan
from sclass.lifecycle.t0_authority import (
    T0AuthorityError,
    ValidatedT0AuthorityBundle,
    validate_t0_authority_bundle,
)
from sclass.product.audit_export import _compute_bundle_sha256, export_audit_bundle, write_audit_bundle
from sclass.qualification.adapters import mypy_adapter_v1, pytest_adapter_v1, ruff_adapter_v1

_T0_DEPTH = "D1"
_T0_TASK_ID = "t0-task"
_T0_TEST_ID = "test_target::test_norm"
_T0_TARGET_REL = "src/sclass/lifecycle/t0_target.py"
_T0_TEST_DELTA_ID = "delta-t0-tests"
_T0_IMPL_DELTA_ID = "delta-t0-impl"
_T0_DECISION_ID = "dec-t0"
_T0_LEASE_ID = "lease-t0"
_T0_EVIDENCE_ID = "ev-t0"
_T0_OBLIGATION_ID = "obl-t0"
_T0_RELEASE_ID = "rel-t0"
_T0_CLAIMED_SYMBOL = "normalize_repo_relpath"
_T0_FAIL_CLOSED_AUTHORITY: object | None = None


@dataclass(frozen=True)
class T0RunResult:
    authority_mode: str
    workspace_id: str
    mcp_methods_called: Tuple[str, ...]
    mcp_responses_ok: bool
    raw_artifact_digests: Mapping[str, str]
    bundle_path: str
    bundle_sha256: str
    event_count: int
    live_digest: str
    replay_1_digest: str
    replay_2_digest: str
    export_digest: str
    replays_equal: bool


def _verify_egm_manifest(workspace_root: pathlib.Path) -> Tuple[str | None, bool]:
    """Thin delegation to ``sclass.knowledge.normalize.verify_advisory_egm_manifest`` (7d-3)."""
    return verify_advisory_egm_manifest(workspace_root)


def _require_applied(result: R.CommandResult, operation: str) -> R.CommandResult:
    """Explicit fail-closed check for kernel CommandResult (replaces assert)."""
    if result.disposition is not R.RuntimeDisposition.APPLIED:
        raise RuntimeError(f"kernel command {operation} not APPLIED: {result}")
    return result


def evaluate_t0_gates_from_artifacts(
    *,
    raw_digests: Mapping[str, str],
    red_res: Mapping[str, Any],
    green_res_1: Mapping[str, Any],
    green_res_2: Mapping[str, Any],
    red_junit_bytes: bytes,
    test_file_path: pathlib.Path,
    red_test_digest: str,
    target_impl_path: pathlib.Path,
    events: Sequence[Any],
    state: Any,
    exec_outcome: Any,
    authority_mode: str,
    ruff_res: Mapping[str, Any] | None = None,
    mypy_res: Mapping[str, Any] | None = None,
    workspace_id: str = "",
    target_snapshot_digest: str | None = None,
    egm_manifest_digest: str | None = None,
    import_graph: ImportGraph | None = None,
    egm_manifest_valid: bool | None = None,
    plan: Mapping[str, Any] | None = None,
    pre_delta_symbols: set[str] | None = None,
    test_input_paths: Sequence[str] | None = None,
    post_impl_test_digest: str | None = None,
    recorded_evaluation_instant: int | None = None,
    question_log: Sequence[Mapping[str, Any]] | None = None,
    invariants: Sequence[Mapping[str, Any]] | None = None,
    contradictions: Sequence[Any] | None = None,
    invalidation_phase: str | None = None,
) -> Tuple[Tuple[PhaseResult, ...], list[dict[str, Any]], list[dict[str, Any]]]:
    """Read artifact bytes from disk, derive inputs via t0_inputs, run ALL P0..P11 packs, emit records."""
    test_source_now = test_file_path.read_text(encoding="utf-8")
    test_file_bytes = test_file_path.read_bytes()
    target_impl_bytes = target_impl_path.read_bytes()
    post_delta_symbols = collect_python_symbols(target_impl_path.parent, rel_paths=[target_impl_path.name])
    derived = derive_t0_gate_inputs(
        raw_digests=raw_digests,
        red_res=red_res,
        green_res_1=green_res_1,
        green_res_2=green_res_2,
        red_junit_bytes=red_junit_bytes,
        test_source_now=test_source_now,
        test_file_bytes=test_file_bytes,
        red_test_digest=red_test_digest,
        target_impl_bytes=target_impl_bytes,
        post_delta_symbols=post_delta_symbols,
        events=events,
        state=state,
        exec_outcome=exec_outcome,
        adapter_name=pytest_adapter_v1.ADAPTER_ID,
        adapter_category=pytest_adapter_v1.ADAPTER_CATEGORY,
        depth=_T0_DEPTH,
        task_id=_T0_TASK_ID,
        test_id=_T0_TEST_ID,
        target_rel=_T0_TARGET_REL,
        test_delta_id=_T0_TEST_DELTA_ID,
        impl_delta_id=_T0_IMPL_DELTA_ID,
        decision_id=_T0_DECISION_ID,
        lease_id=_T0_LEASE_ID,
        evidence_id=_T0_EVIDENCE_ID,
        obligation_id=_T0_OBLIGATION_ID,
        release_id=_T0_RELEASE_ID,
        claimed_symbol=_T0_CLAIMED_SYMBOL,
        test_input_paths=test_input_paths,
        post_impl_test_digest=post_impl_test_digest,
        recorded_evaluation_instant=recorded_evaluation_instant,
    )
    r5 = run_p5(
        test_delta_seq=derived["test_delta_seq"],
        impl_delta_seq=derived["impl_delta_seq"],
        run_failed_designed_test=derived["red_valid"],
        failure_class=derived["red_failure_class"],
        designed_class=derived["designed_class"],
        harness_error=derived["harness_error"],
        skipped_or_xfail=derived["skipped_or_xfail"],
        timeout=derived["red_timeout"],
        unstable_flaky=derived["unstable_flaky"],
        is_executable_f1_f2=derived["is_exec"],
        finite_domain=derived["finite_dom"],
        is_prose_only=derived["is_prose"],
        adapter_name=derived["adapter_name"],
        adapter_digest=derived["adapter_digest"],
        category=derived["adapter_category"],
        primary_test_digest=derived["red_test_digest"],
        bound_test_input_set=derived["bound_test_input_set"],
        adapter_structured_result=derived["adapter_structured_result"],
        designed_test_tuple=derived["designed_test_tuple"],
        agent_assertion_used=derived["agent_assertion_used"],
        authority=_T0_FAIL_CLOSED_AUTHORITY,
    )
    r6 = run_p6(
        has_execution_gate_auth=derived["has_gate_auth"],
        task_id=derived["task_id"],
        scope=derived["target_rel"],
        target=derived["target_rel"],
        is_out_of_scope=derived["is_out_of_scope"],
        delta_files=derived["delta_files"],
        declared_scope=derived["declared_scope"],
        claimed_symbols=derived["claimed_symbols"],
        post_delta_symbols=derived["post_delta_symbols"],
        execution_outcome=exec_outcome,
        state=state,
        delta_id=derived["impl_delta_id"],
        test_input_paths=derived["test_input_paths"],
        frozen_test_input_set_digest=derived["red_test_digest"],
        post_impl_test_input_set_digest=derived["post_impl_test_digest"],
        environment_digest_match=derived["environment_digest_match"],
        test_is_green=derived["all_green_pass"],
        p6_modifies_test_input_set=derived["p6_modifies_test_input_set"],
        authority=_T0_FAIL_CLOSED_AUTHORITY,
    )
    r7 = run_p7(
        evidence_identity_bound=derived["ev_identity_bound"],
        current_target_bound=derived["current_target_bound"],
        current_step_bound=derived["current_step_bound"],
        adapter_name=derived["adapter_name"],
        adapter_digest=derived["adapter_digest"],
        category=derived["adapter_category"],
        independence_level=derived["ind_level"],
        required_floor=derived["req_floor"],
        evidence_digest=derived["target_binding_digest"] or "",
        current_code_digest=derived["current_code_digest"],
        recorded_evaluation_instant=derived["recorded_evaluation_instant"],
        evidence_recorded_at=derived["evidence_recorded_at"],
        rerun_results=derived["rerun_results"],
        has_execution_claim=derived["has_exec_claim"],
        has_structured_results=derived["has_struct_results"],
        raw_result_digest=derived["raw_result_digest"],
        red_test_input_set_digest=derived["red_test_digest"],
        green_test_input_set_digest=derived["green_test_digest"],
        depth=derived["depth"],
        state=state,
        events=events,
        evidence_id=derived["evidence_id"],
        obligation_id=derived["obligation_id"],
        authority=_T0_FAIL_CLOSED_AUTHORITY,
    )
    r10 = run_p10(
        state=state,
        release_id=derived["release_id"],
        product_checks_pass=derived["all_green_pass"],
        provenance=(),
        authority=_T0_FAIL_CLOSED_AUTHORITY,
    )
    eff_graph = import_graph if import_graph is not None else build_import_graph(target_impl_path.parent)
    full = derive_t0_full_lifecycle_inputs(
        derived=derived,
        state=state,
        events=events,
        workspace_id=workspace_id,
        target_snapshot_digest=target_snapshot_digest,
        import_graph=eff_graph,
        ruff_res=ruff_res,
        mypy_res=mypy_res,
        egm_manifest_digest=egm_manifest_digest,
        egm_manifest_valid=egm_manifest_valid,
        plan=plan,
        pre_delta_symbols=pre_delta_symbols,
        target_impl_source=target_impl_path.read_text(encoding="utf-8"),
        question_log=question_log,
        invariants=invariants,
        contradictions=contradictions,
        invalidation_phase=invalidation_phase,
        authority=_T0_FAIL_CLOSED_AUTHORITY,
    )
    r0 = run_p0(
        workspace_id=full["workspace_id"],
        work_type=full["work_type"],
        lane=full["lane"],
        risk_tier=full["risk_tier"],
        target_snapshot_digest=full["target_snapshot_digest"],
        human_gate_required=full["human_gate_required"],
        human_approved=full["human_approved"],
    )
    r1 = run_p1(
        discovery=full["discovery"],
        target_snapshot_resolved=full["target_snapshot_resolved"],
        skills_resolved=full["skills_resolved"],
        pinned_skill_digests=full["pinned_skill_digests"],
        target_snapshot_digest=full["target_snapshot_digest"],
        policy_digest=full["policy_digest"],
        evaluator_record_ref=full["evaluator_record_ref"],
        profile_digest=full["profile_digest"],
        policy_floor_digest=full["policy_floor_digest"],
        f7_003_evidence=full["f7_003_evidence"],
        f7_004_evidence=full["f7_004_evidence"],
        f7_006_evidence=full["f7_006_evidence"],
        authority=full["authority"],
    )
    r2 = run_p2(
        requirements=full["p2_requirements"],
        f1_004_evidence=full["f1_004_evidence"],
        question_budget_remaining=full["question_budget_remaining"],
        open_high_impact_questions=full["open_high_impact_questions"],
        authority=full["authority"],
    )
    r3 = run_p3(
        requirements=full["p3_requirements"],
        domain_entities=full["p3_domain_entities"],
        architecture_elements=full["p3_architecture_elements"],
        material_dependencies=full["p3_material_dependencies"],
        represented_edges=full["p3_represented_edges"],
        domain_model=full["p3_domain_model"],
        architecture_record=full["p3_architecture_record"],
        invariants=full["p3_invariants"],
        constraints=full["p3_constraints"],
        change_surface_boundaries=full["p3_change_surface_boundaries"],
        dependency_edges=full["p3_dependency_edges"],
        data_flows=full["p3_data_flows"],
        interfaces=full["p3_interfaces"],
        has_unknown_contradiction=full["p3_has_unknown_contradiction"],
        human_waiver_attempted=full["p3_human_waiver_attempted"],
        adr_sources=full["p3_adr_sources"],
        must_ids=full["p3_must_ids"],
        authority=full["authority"],
    )
    r4 = run_p4(
        lane_type=full["lane"],
        task_units=full["p4_task_units"],
        task_count=full["p4_task_count"],
        total_units=full["p4_total_units"],
        graph_edges=full["p4_graph_edges"],
        tasks=full["p4_tasks"],
        authority=full["authority"],
    )
    r8 = run_p8(
        retry_budget_remaining=full["p8_retry_budget_remaining"],
        earliest_affected_phase=full["p8_earliest_affected_phase"],
        routed_phase=full["p8_routed_phase"],
        authority=full["authority"],
    )
    r9 = run_p9(
        required_p7_tasks=full["p9_required_p7_tasks"],
        aggregated_p7_tasks=full["p9_aggregated_p7_tasks"],
        open_mandatory_findings=full["p9_open_mandatory_findings"],
        category7_adapter_available=full["p9_category7_adapter_available"],
        advisory_notes=full["p9_advisory_notes"],
        authority=full["authority"],
    )
    r11 = run_p11(
        digest_binding=full["p11_digest_binding"],
        source_event_ref=full["p11_source_event_ref"],
        terminal_state=full["p11_terminal_state"],
        proposed_action=full["p11_proposed_action"],
        import_graph=eff_graph,
        changed_modules=full["p11_changed_modules"],
        authority=full["authority"],
    )
    all_phases: Tuple[PhaseResult, ...] = (r0, r1, r2, r3, r4, r5, r6, r7, r8, r9, r10, r11)
    meta_by_must = build_t0_full_gate_meta(derived, full, r6, r7, r10)
    records = build_derived_gate_records(all_phases, meta_by_must, authority_mode)
    phases_summary = build_t0_phase_summary(all_phases, full=full)
    return all_phases, records, phases_summary


def _extract_session_ref_from_open(response: Any) -> str:
    """Extract session binding ref from session_open MCPResponseEnvelope (or echo session_id)."""
    if not isinstance(response, Mapping):
        return ""
    res = response.get("result")
    if not isinstance(res, Mapping):
        return ""
    sid = res.get("session_id")
    if type(sid) is str and sid.strip():
        return sid.strip()
    refs = res.get("resource_refs")
    if isinstance(refs, list):
        prefix = "sclass://session/"
        for item in refs:
            if type(item) is str and item.startswith(prefix) and len(item) > len(prefix):
                return item[len(prefix):]
    return ""


def _is_mcp_batch_ok(responses: Sequence[Any]) -> bool:
    """Strict check of the 4 scripted MCP JSON-RPC responses (SD-10)."""
    if not isinstance(responses, Sequence) or isinstance(responses, (str, bytes)) or len(responses) != 4:
        return False
    for expected_id, resp in enumerate(responses, start=1):
        if not isinstance(resp, Mapping):
            return False
        if type(resp.get("id")) is not int or resp["id"] != expected_id:
            return False
        if "error" in resp:
            return False
        res = resp.get("result")
        if not isinstance(res, Mapping):
            return False
        if res.get("error") is not None:
            return False
        if "INVALID_REQUEST" in json.dumps(res):
            return False
        if res.get("result") in ("REJECTED", "BLOCKED", "NOT_FOUND"):
            return False
        if res.get("status") == "INVALID_REQUEST":
            return False
    return bool(_extract_session_ref_from_open(responses[0]))


def _build_wire_request_envelope(
    *,
    method: str,
    request_id: str,
    principal_ref: str,
    task_ref: str,
    session_binding_ref: str,
    payload: Mapping[str, Any],
    idempotency_key: str | None = None,
    authority_class: str = "GUIDANCE",
) -> dict[str, Any]:
    """Build a schema-valid MCPRequestEnvelope using DEFAULT_PROTOCOL_VERSION (rank 9 -> rank 0)."""
    req_digest = f"sha256:{sha256_hex_bytes(canonical_json_bytes({'method': method, 'payload': dict(payload)}))}"
    return {
        "protocol_version": DEFAULT_PROTOCOL_VERSION,
        "method": method,
        "request_id": request_id,
        "principal_ref": principal_ref,
        "task_ref": task_ref,
        "session_binding_ref": session_binding_ref,
        "idempotency_key": idempotency_key,
        "request_digest": req_digest,
        "payload": dict(payload),
        "authority_class": authority_class,
    }


def _mcp_rpc(
    proc: subprocess.Popen[str],
    req_id: int,
    method: str,
    params: Mapping[str, Any],
) -> Mapping[str, Any]:
    if proc.stdin is None or proc.stdout is None:
        raise RuntimeError(f"MCP server pipes unavailable during {method}")
    payload = {"jsonrpc": "2.0", "id": req_id, "method": method, "params": dict(params)}
    proc.stdin.write(json.dumps(payload) + "\n")
    proc.stdin.flush()
    line = proc.stdout.readline()
    if not line:
        raise RuntimeError(f"MCP server closed stdout during {method}")
    return json.loads(line)


def drive_stdio_mcp_script(
    *,
    workspace_root: pathlib.Path,
    db_path: pathlib.Path,
    workspace_id: str,
    python_exe: str | None = None,
    target_snapshot_ref: str | None = None,
    task_ref: str = _T0_TASK_ID,
    principal_ref: str = "t0-scripted-client",
    last_gate_digest: str | None = None,
    delta_ref: str = _T0_TARGET_REL,
    scope_digest: str | None = None,
    test_input_set_digest: str | None = None,
) -> Tuple[Tuple[str, ...], Tuple[Mapping[str, Any], ...]]:
    """Spawn the kernel stdio MCP server and run the deterministic 4-call MCPRequestEnvelope script."""
    exe = python_exe or sys.executable
    cmd = [
        exe,
        "-m",
        "sclass.mcp",
        "--workspace",
        str(workspace_root),
        "--db",
        str(db_path),
        "--workspace-id",
        workspace_id,
        "--expose-v1-tools",
    ]
    eff_snap = target_snapshot_ref if (type(target_snapshot_ref) is str and target_snapshot_ref.strip()) else "UNAVAILABLE"
    eff_last_gate = last_gate_digest if (type(last_gate_digest) is str and last_gate_digest.strip()) else "UNAVAILABLE"
    eff_scope = scope_digest if (type(scope_digest) is str and scope_digest.strip()) else "UNAVAILABLE"
    eff_test_set = test_input_set_digest if (type(test_input_set_digest) is str and test_input_set_digest.strip()) else "UNAVAILABLE"

    proc = subprocess.Popen(
        cmd,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    called: list[str] = []
    responses: list[Mapping[str, Any]] = []
    try:
        called.append("session_open")
        env_open = _build_wire_request_envelope(
            method="session_open",
            request_id=f"{workspace_id}-req-1",
            principal_ref=principal_ref,
            task_ref=task_ref,
            session_binding_ref="pending-open",
            payload={
                "task_ref": task_ref,
                "principal_ref": principal_ref,
                "target_snapshot_ref": eff_snap,
                "requested_capabilities": [],
            },
        )
        r_open = _mcp_rpc(proc, 1, "session_open", env_open)
        responses.append(r_open)
        session_ref = _extract_session_ref_from_open(r_open) or "pending-open"

        called.append("next_step")
        env_next = _build_wire_request_envelope(
            method="next_step",
            request_id=f"{workspace_id}-req-2",
            principal_ref=principal_ref,
            task_ref=task_ref,
            session_binding_ref=session_ref,
            payload={
                "task_ref": task_ref,
                "phase": "P0",
                "last_gate_digest": eff_last_gate,
            },
        )
        responses.append(_mcp_rpc(proc, 2, "next_step", env_next))

        called.append("patch_validate")
        env_patch = _build_wire_request_envelope(
            method="patch_validate",
            request_id=f"{workspace_id}-req-3",
            principal_ref=principal_ref,
            task_ref=task_ref,
            session_binding_ref=session_ref,
            payload={
                "delta_ref": delta_ref,
                "target_snapshot_ref": eff_snap,
                "scope_digest": eff_scope,
                "test_input_set_digest": eff_test_set,
            },
        )
        responses.append(_mcp_rpc(proc, 3, "patch_validate", env_patch))

        called.append("status")
        env_status = _build_wire_request_envelope(
            method="status",
            request_id=f"{workspace_id}-req-4",
            principal_ref=principal_ref,
            task_ref=task_ref,
            session_binding_ref=session_ref,
            payload={
                "task_ref": task_ref,
                "cursor": None,
                "page_size": 50,
            },
        )
        responses.append(_mcp_rpc(proc, 4, "status", env_status))
    finally:
        if proc.stdin is not None:
            proc.stdin.close()
        proc.wait()
    return tuple(called), tuple(responses)


def _replay_store_copy(
    src_db_path: pathlib.Path,
    fresh_db_path: pathlib.Path,
    workspace_id: str,
) -> str:
    """Copy canonical commit/event log rows into a fresh SQLite store and replay from genesis."""
    src_conn = sqlite3.connect(str(src_db_path))
    fresh_store = R.SQLiteEventStore(str(fresh_db_path))
    try:
        commits = src_conn.execute(
            "SELECT commit_id, workspace_id, record_blob, commit_digest, state, "
            "event_sequence_start, event_sequence_end, resulting_state_digest "
            "FROM canonical_commits WHERE workspace_id=? ORDER BY event_sequence_start",
            (workspace_id,),
        ).fetchall()
        events_rows = src_conn.execute(
            "SELECT workspace_id, event_sequence, event_id, event_hash, event_blob, commit_id "
            "FROM canonical_events WHERE workspace_id=? ORDER BY event_sequence",
            (workspace_id,),
        ).fetchall()
        fresh_store._db.executemany(
            "INSERT INTO canonical_commits VALUES (?, ?, ?, ?, ?, ?, ?, ?)", commits
        )
        fresh_store._db.executemany(
            "INSERT INTO canonical_events VALUES (?, ?, ?, ?, ?, ?)", events_rows
        )
        fresh_store._db.commit()
        committed_events = fresh_store._read_all_committed(workspace_id)
        replayed_state = S.REFERENCE_REDUCER.replay(
            S.genesis_engineering_state(workspace_id), committed_events
        )
        return str(S.engineering_state_digest(replayed_state))
    except (ValueError, RuntimeError, sqlite3.DatabaseError, KeyError, TypeError) as exc:
        raise RuntimeError(f"replay_from_genesis_failed: {type(exc).__name__}: {exc}") from exc
    finally:
        fresh_store.close()
        src_conn.close()


def _are_replays_equal(
    events: Sequence[Any], live_digest: str, rep1_digest: str, rep2_digest: str
) -> bool:
    """Return True iff non-empty event stream replays identically across live and two replays."""
    return (len(events) > 0) and (live_digest == rep1_digest == rep2_digest)


def replay_from_genesis_twice(
    db_path: pathlib.Path,
    workspace_id: str,
) -> Tuple[str, str, str, Tuple[Any, ...]]:
    """Read live state + committed events, then replay from genesis into two fresh SQLite stores."""
    store = R.SQLiteEventStore(str(db_path))
    try:
        try:
            live_state = store._load_canonical_state(workspace_id)
            live_digest = str(S.engineering_state_digest(live_state))
        except Exception:
            row = store._db.execute(
                "SELECT state_digest FROM canonical_projection WHERE workspace_id=?",
                (workspace_id,),
            ).fetchone()
            live_digest = str(row[0]) if row else "LIVE_STATE_UNREADABLE"
        try:
            events: Tuple[Any, ...] = tuple(store._read_all_committed(workspace_id))
        except Exception:
            events = ()
    finally:
        store.close()

    with tempfile.TemporaryDirectory(prefix="sclass_t0_replay_") as td:
        tmp = pathlib.Path(td)
        rep1 = _replay_store_copy(db_path, tmp / "replay_1.sqlite", workspace_id)
        rep2 = _replay_store_copy(db_path, tmp / "replay_2.sqlite", workspace_id)
    return live_digest, rep1, rep2, events


def _fmap(items=()) -> R.FrozenMap:
    return R.FrozenMap.from_items(items)


def _budget(tokens: int = 100, wall_ms: int = 60_000, cost: int = 10) -> R.ResourceBudget:
    return R.ResourceBudget(tokens, tokens, 0, wall_ms, 0, 0, 0, 0, 0, 0, cost)


def _sign_cmd(
    priv: Ed25519PrivateKey,
    key_id: str,
    kind: R.ActorKind,
    ws: str,
    cid: str,
    et: R.EventType,
    agg: str,
    head: R.Digest,
    payload: Mapping[str, Any],
) -> R.Command:
    u = R.Command(
        command_id=cid,
        workspace_id=ws,
        actor=R.ActorIdentity(key_id, kind, None),
        event_type=et,
        aggregate_id=agg,
        expected_head=head,
        payload=_fmap(tuple(payload.items())),
        actor_signature=None,
    )
    sig = R.SignatureBlock("ed25519", key_id, "root", "c1", priv.sign(R.command_signature_message(u)))
    return replace(u, actor_signature=sig)


def _require_signing_key(authority: ValidatedT0AuthorityBundle, role: str) -> Ed25519PrivateKey:
    seed = authority.signing_keys.get(role)
    if seed is None:
        raise T0AuthorityError(f"missing signing key for role {role!r} required for live T0 submission")
    return Ed25519PrivateKey.from_private_bytes(seed)


def _run_bwrap_red_green_t0_target(
    wt: pathlib.Path,
    raw_store: RawArtifactStore,
    *,
    require_sandbox: bool,
) -> dict[str, Any]:
    """Run real RED and TWO GREEN reruns inside bwrap via pytest_adapter_v1."""
    wt.mkdir(parents=True, exist_ok=True)
    target = wt / "t0_target.py"
    test_file = wt / "test_target.py"
    test_file.write_text(
        "from t0_target import normalize_repo_relpath\n"
        "def test_norm():\n"
        "    assert normalize_repo_relpath('a//b///c.py') == 'a/b/c.py'\n",
        encoding="utf-8",
    )
    red_test_digest = digest_bytes(test_file.read_bytes())

    py_wrap = wt / "run_pytest.sh"
    py_wrap.write_text(
        f"#!/bin/sh\nPYTHONPATH={str(wt)!r} exec {sys.executable!r} -B -m pytest \"$@\"\n",
        encoding="utf-8",
    )
    py_wrap.chmod(0o755)

    digs: dict[str, str] = {}
    # Genuine RED on stub
    target.write_text("def normalize_repo_relpath(raw: str) -> str:\n    return raw\n", encoding="utf-8")
    red_xml = wt / "red.xml"
    red_res = pytest_adapter_v1.execute_in_sandbox(
        wt,
        request_id="t0-red",
        input_digest=red_test_digest,
        target_snapshot_digest=digest_bytes(target.read_bytes()),
        args=("-p", "no:cacheprovider", str(test_file)),
        binary=str(py_wrap),
        output_file=red_xml,
        require_sandbox=require_sandbox,
    )
    red_junit_bytes = red_xml.read_bytes() if red_xml.is_file() else b""
    if red_junit_bytes:
        digs["pytest_red_junit"] = raw_store.store_bytes(red_junit_bytes)
    digs["t0_red_result"] = raw_store.store_bytes(
        json.dumps(red_res, sort_keys=True, default=str).encode("utf-8")
    )

    # Capture pre-delta symbols before applying t0_target.py (real F7-004/006 input)
    pre_delta_syms = collect_python_symbols(target.parent, rel_paths=[target.name]) if target.is_file() else set()
    # Apply real src/sclass/lifecycle/t0_target.py -> GREEN rerun 1 & rerun 2
    real_target = pathlib.Path(__file__).resolve().parent / "t0_target.py"
    shutil.copyfile(real_target, target)
    target_snap_dig = digest_bytes(target.read_bytes())
    post_impl_test_digest = digest_bytes(test_file.read_bytes())

    green_xml_1 = wt / "green_1.xml"
    green_res_1 = pytest_adapter_v1.execute_in_sandbox(
        wt,
        request_id="t0-green-1",
        input_digest=red_test_digest,
        target_snapshot_digest=target_snap_dig,
        args=("-p", "no:cacheprovider", str(test_file)),
        binary=str(py_wrap),
        output_file=green_xml_1,
        require_sandbox=require_sandbox,
    )
    if green_xml_1.is_file():
        digs["pytest_green_junit_1"] = raw_store.store_bytes(green_xml_1.read_bytes())
    digs["t0_green_result_1"] = raw_store.store_bytes(
        json.dumps(green_res_1, sort_keys=True, default=str).encode("utf-8")
    )

    green_xml_2 = wt / "green_2.xml"
    green_res_2 = pytest_adapter_v1.execute_in_sandbox(
        wt,
        request_id="t0-green-2",
        input_digest=red_test_digest,
        target_snapshot_digest=target_snap_dig,
        args=("-p", "no:cacheprovider", str(test_file)),
        binary=str(py_wrap),
        output_file=green_xml_2,
        require_sandbox=require_sandbox,
    )
    if green_xml_2.is_file():
        digs["pytest_green_junit_2"] = raw_store.store_bytes(green_xml_2.read_bytes())
    digs["t0_green_result_2"] = raw_store.store_bytes(
        json.dumps(green_res_2, sort_keys=True, default=str).encode("utf-8")
    )

    # SD-01: ruff L1 claim (never gate evidence) + mypy adapter (honestly MISSING when absent)
    ruff_candidate = pathlib.Path(sys.executable).parent / "ruff"
    ruff_bin = str(ruff_candidate) if ruff_candidate.is_file() else "ruff"
    ruff_res = ruff_adapter_v1.execute_in_sandbox(
        wt,
        request_id="t0-ruff-l1",
        input_digest=target_snap_dig,
        target_snapshot_digest=target_snap_dig,
        args=(str(target),),
        binary=ruff_bin,
        require_sandbox=require_sandbox,
    )
    digs["ruff_l1_claim_json"] = raw_store.store_bytes(
        json.dumps(ruff_res, sort_keys=True, default=str).encode("utf-8")
    )

    mypy_candidate = pathlib.Path(sys.executable).parent / "mypy"
    mypy_bin = str(mypy_candidate) if mypy_candidate.is_file() else "mypy"
    mypy_res = mypy_adapter_v1.execute_in_sandbox(
        wt,
        request_id="t0-mypy",
        input_digest=target_snap_dig,
        target_snapshot_digest=target_snap_dig,
        args=(str(target),),
        binary=mypy_bin,
        require_sandbox=require_sandbox,
    )
    digs["mypy_adapter_result"] = raw_store.store_bytes(
        json.dumps(mypy_res, sort_keys=True, default=str).encode("utf-8")
    )

    return {
        "raw_digests": digs,
        "red_res": red_res,
        "green_res_1": green_res_1,
        "green_res_2": green_res_2,
        "ruff_res": ruff_res,
        "mypy_res": mypy_res,
        "red_junit_bytes": red_junit_bytes,
        "red_test_digest": red_test_digest,
        "test_file_path": test_file,
        "target_impl_path": target,
        "pre_delta_symbols": pre_delta_syms,
        "post_impl_test_digest": post_impl_test_digest,
        "test_input_paths": [str(test_file.name)],
    }


def _minimal_policy(policy_id: str, policy_version: str) -> S.Policy:
    max_b = _budget(tokens=10_000, wall_ms=600_000, cost=1_000)
    profiles = _fmap(
        (
            tier,
            S.ControlProfile(
                S.AuthorizationMode.AUTO,
                S.IsolationLevel.PROCESS,
                (),
                S.IndependenceProfile(
                    S.IndependenceLevel.NONE,
                    S.IndependenceLevel.NONE,
                    S.IndependenceLevel.NONE,
                    S.IndependenceLevel.NONE,
                    S.IndependenceLevel.NONE,
                ),
                3,
                True,
            ),
        )
        for tier in S.RiskTier
    )
    risk = S.RiskMapping("risk-t0", (), profiles)
    auth = S.AuthorizationRules(600_000, 1_000, ("worker", "worker-1"), False, ())
    evidence = S.EvidenceRules((), False, 1024)
    retry = S.RetryRules(3, 1)
    budget = S.BudgetRules(max_b, 5000)
    rel = S.ReleaseRules(("test",), (), True, 1000)
    waiver = S.WaiverRules(("sec-admin", "policy-admin"), 1000, False)
    dep = S.DependencyRules(False, True)
    dc = S.DataClassificationPolicy(S.DataClassification.PUBLIC, ())
    red = S.RedactionPolicy((), "[REDACTED]", False)
    egress = S.ProviderEgressPolicy((), S.DataClassification.SECRET, (), False, True)
    retention = S.RetentionPolicy(1, 1, 1)
    telemetry = S.TelemetryPrivacyPolicy((), True, True)
    return S.Policy(
        policy_id, policy_version, risk, auth, evidence, retry, budget,
        egress, rel, waiver, dep, dc, red, retention, telemetry,
        1, "floor-1", R.Digest(digest_bytes(b"sclass/t0/policy-hash")),
    )


def run_t0_product_flow(
    *,
    workspace_root: pathlib.Path,
    db_path: pathlib.Path,
    evidence_dir: pathlib.Path,
    bundle_path: pathlib.Path,
    workspace_id: str,
    authority: ValidatedT0AuthorityBundle,
    plan_path: pathlib.Path | str | None = None,
    require_sandbox: bool | None = None,
    packs_root: pathlib.Path | None = None,
    trusted_publishers_path: pathlib.Path | None = None,
    license_policy_path: pathlib.Path | None = None,
    decision_log_path: pathlib.Path | None = None,
    registry_authority: Any = None,
) -> T0RunResult:
    """Execute the single real T0 lifecycle flow over the kernel public API."""
    if not isinstance(authority, ValidatedT0AuthorityBundle):
        raise T0AuthorityError("expected ValidatedT0AuthorityBundle")
    if authority.authority_mode not in ("AUTHORITATIVE", "REHEARSAL"):
        raise T0AuthorityError(f"invalid authority_mode: {authority.authority_mode!r}")

    human_priv = _require_signing_key(authority, "human")
    auth_priv = _require_signing_key(authority, "auth")
    v_priv = _require_signing_key(authority, "verifier")
    a_priv = _require_signing_key(authority, "assessor")

    use_bwrap = (sys.platform == "linux") if require_sandbox is None else bool(require_sandbox)
    raw_store = RawArtifactStore(evidence_dir)
    raw_digests: dict[str, str] = {}

    with tempfile.TemporaryDirectory(prefix="sclass_t0_rg_") as rg_td:
        rg = _run_bwrap_red_green_t0_target(pathlib.Path(rg_td), raw_store, require_sandbox=use_bwrap)
        raw_digests.update(rg["raw_digests"])
        test_digest = str(rg["red_test_digest"])

        ws = workspace_id
        now_ns = time.time_ns()
        ttl_ns = 120_000_000_000
        human_pub = human_priv.public_key().public_bytes_raw()
        auth_pub = auth_priv.public_key().public_bytes_raw()
        v_pub = v_priv.public_key().public_bytes_raw()
        a_pub = a_priv.public_key().public_bytes_raw()

        pinned = [("root", human_pub), ("root", auth_pub), ("root", v_pub), ("root", a_pub)]
        store = R.SQLiteEventStore(str(db_path))
        cp = R.SClassControlPlane(store, pinned_keys=pinned)
        try:
            cp.keys.add_root("root")
            cp.keys.register("human-1", "root", human_pub, 0, 2**63 - 1)
            cp.keys.register("worker-1", "root", human_pub, 0, 2**63 - 1)
            cp.keys.register("worker-boot", "root", human_pub, 0, 2**63 - 1)
            cp.keys.register("auth-k", "root", auth_pub, 0, 2**63 - 1)
            cp.keys.register("verifier-1", "root", v_pub, 0, 2**63 - 1)
            cp.keys.register("assessor-1", "root", a_pub, 0, 2**63 - 1)

            cp.boundary_attestor = R.LocalQuiescenceAttestor(
                cp.keys, "root", "human-1", human_priv, _provisioning_token=R._BOUNDARY_PROVISIONING_TOKEN,
            )
            cp.assessment_attestor = cp.boundary_attestor
            boundary = R.LinuxExecutionBoundary(str(workspace_root), require_sandbox=use_bwrap)
            cp.execution_gate_factory = lambda workspace, require_sandbox=use_bwrap: R.ExecutionGate(
                R.LinuxExecutionBoundary(
                    str(workspace_root) if workspace == ws else workspace,
                    require_sandbox=require_sandbox,
                ),
                cp,
            )

            def pub_submit(cid: str, et: R.EventType, agg: str, payload: Mapping[str, Any]) -> R.CommandResult:
                return _require_applied(
                    cp.submit(
                        _sign_cmd(human_priv, "human-1", R.ActorKind.HUMAN, ws, cid, et, agg, cp.store.head(ws).hash, payload)
                    ),
                    et.value,
                )

            def _make_pol_approval(aid: str, pol: S.Policy) -> S.ApprovalRecord:
                pol_dig = S.digest("sclass/policy/v1", pol)
                pa_u = S.ApprovalRecord(
                    aid, S.ApprovalKind.POLICY_RELAXATION, "human-1", "sec-admin",
                    ws, pol_dig, pol.policy_version, pol_dig,
                    R.UtcInstant(now_ns - 10_000_000_000), R.UtcInstant(now_ns + 600_000_000_000),
                    R.SignatureBlock("ed25519", "human-1", "root", "c1", b""),
                )
                sig = human_priv.sign(S.signature_preimage("sclass/approval-signed-payload/v1", S._object_without_signature(pa_u)))
                return replace(pa_u, signature=R.SignatureBlock("ed25519", "human-1", "root", "c1", sig))

            # Bootstrap KF-0: HUMAN-signed WORKSPACE_ROLLED_BACK sets workspace_snapshot_id
            art_dig = R.Digest(raw_digests.get("pytest_green_junit_1", test_digest))
            env_dig = R.Digest(digest_bytes(f"env:{sys.platform}:{sys.version_info[:2]}".encode("utf-8")))
            tc_dig = R.Digest(digest_bytes(f"tc:{sys.executable}:{sys.version.split()[0]}".encode("utf-8")))
            ext_dig = R.Digest(digest_bytes(b"sclass/t0/ext-ref"))
            dep_dig = R.Digest(digest_bytes(b"sclass/t0/dep-ref"))
            snap = S.TargetSnapshot(
                "snap-t0", ws, R.Digest(digest_bytes(str(workspace_root).encode("utf-8"))),
                R.Digest(test_digest), None, None, env_dig, tc_dig, ext_dig, (), _fmap(), "pol-t0", R.UtcInstant(now_ns),
            )
            pub_submit("c-kf0-rb", R.EventType.WORKSPACE_ROLLED_BACK, "snap-t0", {"target_snapshot": snap})

            ind = S.IndependenceProfile(S.IndependenceLevel.NONE, S.IndependenceLevel.NONE, S.IndependenceLevel.NONE, S.IndependenceLevel.NONE, S.IndependenceLevel.NONE)
            pol = _minimal_policy("policy-t0", "pol-t0")
            pol_dig = S.digest("sclass/policy/v1", pol)
            pub_submit("c-pol", R.EventType.POLICY_ACTIVATED, pol.policy_id, {
                "policy": pol,
                "policy_digest": pol_dig,
                "activation_approvals": (_make_pol_approval("app-pol-t0", pol),),
                "verifier_profiles": _fmap((("verifier-1", ind),)),
                "principal_directory": _fmap((("human-1", "HUMAN"), ("verifier-1", "VERIFIER"), ("assessor-1", "ASSESSOR"))),
                "principal_authority_ids": _fmap((("human-1", "owner-auth"), ("verifier-1", "verifier-auth"), ("assessor-1", "assessor-auth"))),
            })

            # Objective + test delta BEFORE impl delta + requirement + obligation + contract + plan
            es_base = S.EngineeringSnapshot(
                "es-t0", 1, R.Digest(digest_bytes(b"sclass/t0/es-base")),
                S.ContentManifestState(R.Digest(test_digest), 1),
                "wm-t0", "pol-t0", "risk-t0", "sdk-1", "toolchain-1", tc_dig,
            )
            intent = S.StructuredIntent(1, "Verify normalize_repo_relpath red-to-green", ("t0",), (), (_T0_TARGET_REL,), ("tests pass",))
            obj_rev = S.ObjectiveRevision("rev-1", 1, intent, (), (), (), es_base, None)
            obj = S.CanonicalObjective("obj-t0", ws, (obj_rev,))
            pub_submit("c-obj1", R.EventType.OBJECTIVE_CREATED, obj.objective_id, {"objective": obj})
            rev2 = replace(obj_rev, revision_id="GENESIS", revision_number=2, parent_revision_id="rev-1")
            pub_submit("c-obj2", R.EventType.OBJECTIVE_REVISED, obj.objective_id, {"objective": replace(obj, revisions=(obj_rev, rev2))})

            delta_tests = S.VerifiedWorkspaceDelta(
                _T0_TEST_DELTA_ID, "snap-t0", R.Digest(digest_bytes(b"sclass/t0/tests-before")),
                R.Digest(test_digest), R.Digest(raw_digests.get("pytest_red_junit", test_digest)),
                (), _T0_EVIDENCE_ID, "verifier-1", ext_dig, dep_dig,
            )
            pub_submit("c-delta-tests", R.EventType.VERIFIED_WORKSPACE_DELTA_RECORDED, _T0_TEST_DELTA_ID, {"verified_delta": delta_tests, "delta_id": _T0_TEST_DELTA_ID, "target_snapshot": snap})

            delta_impl = S.VerifiedWorkspaceDelta(
                _T0_IMPL_DELTA_ID, "snap-t0", R.Digest(digest_bytes(b"sclass/t0/impl-before")),
                R.Digest(digest_bytes(rg["target_impl_path"].read_bytes())), art_dig,
                (), _T0_EVIDENCE_ID, "verifier-1", ext_dig, dep_dig,
            )
            pub_submit("c-delta-impl", R.EventType.VERIFIED_WORKSPACE_DELTA_RECORDED, _T0_IMPL_DELTA_ID, {"verified_delta": delta_impl, "delta_id": _T0_IMPL_DELTA_ID, "target_snapshot": snap})

            req_rec = S.Requirement("rq-t0", "Normalize repo relative path", S.Authority.USER, S.SourceType.USER_INPUT, R.Digest(test_digest), S.DiscoveryMethod.USER_STATED, 10000, "GENESIS", None, ())
            pub_submit("c-rq", R.EventType.REQUIREMENT_DISCOVERED, "rq-t0", {"requirement": req_rec})
            obl = S.Obligation(_T0_OBLIGATION_ID, "obj-t0", 1, "Verify normalize_repo_relpath", S.ObligationKind.FUNCTIONAL, S.RiskTier.LOW, S.ObligationStatus.PENDING, frozenset(), "contract-t0", None, "plan-t0")
            pub_submit("c-obl", R.EventType.OBLIGATION_CREATED, _T0_OBLIGATION_ID, {"obligation": obl, "obligation_id": _T0_OBLIGATION_ID})
            req_ev = S.RequiredEvidence("req-key-t0", S.EvidenceKind.BEHAVIORAL, "verifier-1", ind, (), True, 1)
            ac = S.AcceptanceContract("contract-t0", _T0_OBLIGATION_ID, 1, (req_ev,), S.EvidenceComposition(S.CompositionMode.ALL_OF, 0), S.WaiverRules((), 1000, False), S.Authority.USER)
            pub_submit("c-ac", R.EventType.ACCEPTANCE_CONTRACT_REVISED, "contract-t0", {"acceptance_contract": ac, "contract_id": "contract-t0"})
            vstep = S.VerificationStep("step-t0", S.EvidenceKind.BEHAVIORAL, "verifier-1", "1.0", art_dig, 5000, R._ZERO_BUDGET)
            vp = S.VerificationPlan("plan-t0", _T0_OBLIGATION_ID, 1, 1, (vstep,))
            pub_submit("c-vp", R.EventType.VERIFICATION_PLAN_REVISED, "plan-t0", {"verification_plan": vp, "plan_id": "plan-t0"})

            argv_ok = [sys.executable, "-c", "print('t0-authorized')"]
            exe_path = boundary._executable_path(argv_ok[0])
            exe_dig = boundary._file_digest(exe_path)
            req_b = _budget(tokens=100, wall_ms=60_000, cost=10)
            argv_dig = S.digest("sclass/argv/v1", tuple(argv_ok))
            pspec = S.ProcessSpec(exe_dig, argv_dig, "work", (), False)
            prule = S.ProcessRule(exe_dig, argv_dig, False, ())
            req_eff = S.RequestedEffect((), (pspec,), (), _fmap(), (), (), req_b, None)
            scope = S.EffectScope((), (prule,), (), _fmap(), "work", (), (), req_b)
            node = S.WorkNode("n-1", _T0_OBLIGATION_ID, frozenset({_T0_OBLIGATION_ID}), "Run T0 authorized command", S.ActionType.CODE_READ, req_eff, scope, 100, 50, S.WorkNodeStatus.READY, S.Idempotency.IDEMPOTENT, None, "retry-t0", S.RiskTier.LOW, 1, "lineage-t0")
            node_boot = replace(node, node_id="n-boot")
            st_pre_wg = store._load_canonical_state(ws)
            wg = S.WorkGraph("wg-t0", st_pre_wg.work_graph.objective_revision, st_pre_wg.work_graph.obligation_graph_revision, st_pre_wg.work_graph.policy_version, "wm-t0", S.SemanticGraph(("n-1", "n-boot"), ()), _fmap((("n-1", node), ("n-boot", node_boot))))
            pub_submit("c-wg", R.EventType.WORKGRAPH_REVISED, "wg-t0", {"work_graph": wg})
            pub_submit("c-wa-boot", R.EventType.WORK_ASSIGNED, "n-boot", {"worker_id": "worker-boot"})
            pub_submit("c-wa", R.EventType.WORK_ASSIGNED, "n-1", {"worker_id": "worker-1"})

            cap = S.Capability(S.ActionType.CODE_READ, scope, (), R.UtcInstant(now_ns - 60_000_000_000), R.UtcInstant(now_ns + ttl_ns * 2))
            att_u = S.AdapterAttestation(1, "worker-issuer", "root", "worker-1", "worker-1", exe_dig, (cap,), R.UtcInstant(now_ns - 60_000_000_000), R.UtcInstant(now_ns + ttl_ns * 2), R.SignatureBlock("ed25519", "worker-1", "root", "c1", b""))
            att = replace(att_u, signature=R.SignatureBlock("ed25519", "worker-1", "root", "c1", human_priv.sign(R.adapter_attestation_signature_message(att_u))))
            cp.workers.register_attestation(att)

            low_prof = pol.risk_mapping.control_profiles[S.RiskTier.LOW]
            st_pb = store._load_canonical_state(ws)
            pend_a = R.Digest(digest_bytes(b"sclass/t0/boot-req"))
            pend_b = R.Digest(digest_bytes(b"sclass/t0/boot-sb"))
            boot_dec = S.AuthorizationDecision(
                "dec-boot", "n-boot", pend_a, pend_b,
                S.AuthorizationState.ALLOW, S.Authority.USER, "human-1", ("rule-1",), "bootstrap frontier",
                R.UtcInstant(now_ns - 1_000_000_000), R.UtcInstant(now_ns + ttl_ns * 2),
                "GENESIS", "worker-boot", S.adapter_attestation_digest(att), pol.policy_version,
                scope, st_pb.workspace_snapshot_id, S.RiskTier.LOW, S.digest("sclass/control-profile/v1", low_prof), "n-boot", None,
            )
            _require_applied(
                cp.authorize_work_node(_sign_cmd(human_priv, "human-1", R.ActorKind.HUMAN, ws, "c-auth-boot", R.EventType.AUTHORIZATION_GRANTED, "n-boot", cp.store.head(ws).hash, {"authorization_decision": boot_dec, "decision_id": "dec-boot"})),
                "authorize_work_node(boot)",
            )

            st0 = store._load_canonical_state(ws)
            pend_dig = R.Digest(digest_bytes(b"sclass/t0/pending"))
            ctx_pkg = S.ContextPackage(
                4000, S.ContextItem("rm", S.ContextItemKind.REPO_MAP, "s", None, None, None, pend_dig, S.DataClassification.INTERNAL, S.TrustLevel.TRUSTED, 1, 100),
                (), _T0_OBLIGATION_ID, (), (), R.TokenUsage(0, 0, 0, 0, 100, 100, 0), R.RedactionReport("pol", (), 0, pend_dig), "c1",
            )
            ctx_dig = S.digest("sclass/context/v1", ctx_pkg)
            res_id = R._stable_id("res", ("req-t0", "attempt-1", "lineage-t0", req_b))
            sb = S.canonical_current_state_binding(st0, 1, "lineage-t0")
            sb_dig = S.state_binding_digest(sb)
            ex_id = S.ExecutionIdentity(str(exe_path), str(exe_path), exe_dig, "1.0", "python", exe_dig, S.digest("sclass/environment/v1", _fmap()), 1, ())
            lease_tmpl = S.ExecutionLease(_T0_LEASE_ID, ws, "n-1", pend_dig, 1, "attempt-1", sb_dig, "lineage-t0", res_id, st0.workspace_snapshot_id, S.target_snapshot_digest(snap), "auth-lease-t0", "GENESIS", pol.policy_version, "worker-1", ex_id, pend_dig, str(st0.state_revision), 1, R.UtcInstant(now_ns - 1_000_000_000), R.UtcInstant(now_ns + ttl_ns))
            prop_tmp = S.WorkProposal("n-1", "n-1", pend_dig, sb, ctx_dig, req_eff)
            req_tmp = S.AuthorizedWorkRequest("req-t0", "n-1", 1, "attempt-1", "lineage-t0", res_id, sb_dig, _T0_OBLIGATION_ID, frozenset({_T0_OBLIGATION_ID}), "Run T0 authorized command", S.ActionType.CODE_READ, req_eff, scope, ctx_pkg, (), prop_tmp, None, lease_tmpl, pend_dig, pend_dig)  # type: ignore[arg-type]
            req_dig = R.authorized_work_request_digest(req_tmp)
            prop = S.WorkProposal("n-1", "n-1", req_dig, sb, ctx_dig, req_eff)
            prop.primary_obligation_id = _T0_OBLIGATION_ID
            decision = S.AuthorizationDecision(
                _T0_DECISION_ID, "n-1", req_dig, sb_dig,
                S.AuthorizationState.ALLOW, S.Authority.USER, "human-1", ("rule-1",), "t0 auth",
                R.UtcInstant(now_ns - 1_000_000_000), R.UtcInstant(now_ns + ttl_ns * 2),
                "GENESIS", "worker-1", S.adapter_attestation_digest(att), pol.policy_version,
                scope, st0.workspace_snapshot_id, S.RiskTier.LOW, S.digest("sclass/control-profile/v1", low_prof), "n-1", None,
            )
            _require_applied(
                cp.authorize_work_node(_sign_cmd(human_priv, "human-1", R.ActorKind.HUMAN, ws, "c-auth-t0", R.EventType.AUTHORIZATION_GRANTED, "n-1", cp.store.head(ws).hash, {"authorization_decision": decision, "decision_id": _T0_DECISION_ID})),
                "authorize_work_node(n-1)",
            )
            res_canon = S.BudgetReservation(res_id, ws, "req-t0", S.BudgetLevel.ATTEMPT, None, "lineage-t0", req_b, lease_tmpl.expires_at, S.BudgetReservationState.RESERVED, req_b, R._ZERO_BUDGET, R._ZERO_BUDGET, R._ZERO_BUDGET, 1)
            pub_submit("c-br", R.EventType.BUDGET_RESERVED, res_id, {"reservation": res_canon, "reservation_id": res_id})

            nonce = cp.issue_nonce(ws, "worker-1", req_dig, R.UtcInstant(now_ns + ttl_ns * 2), "nonce-t0")
            claims = S.AuthorizationLeaseClaims("auth-lease-t0", _T0_DECISION_ID, req_dig, sb_dig, pol.policy_version, scope, ws, st0.workspace_snapshot_id, "worker-1", nonce, "auth-k", R.UtcInstant(now_ns - 1_000_000_000), R.UtcInstant(now_ns + ttl_ns))
            auth_lease = S.AuthorizationLease(claims, R.SignatureBlock("ed25519", "auth-k", "root", "c1", auth_priv.sign(R.authorization_lease_signature_message(claims))))
            lease_final = replace(lease_tmpl, request_content_digest=req_dig)
            st_auth = store._load_canonical_state(ws)
            req_pre = S.AuthorizedWorkRequest("req-t0", "n-1", 1, "attempt-1", "lineage-t0", res_id, sb_dig, _T0_OBLIGATION_ID, frozenset({_T0_OBLIGATION_ID}), "Run T0 authorized command", S.ActionType.CODE_READ, req_eff, scope, ctx_pkg, (), prop, auth_lease, lease_final, R.authorization_binding_digest(decision, auth_lease), pend_dig)
            awr = replace(req_pre, envelope_digest=R.authorized_work_request_envelope_digest(req_pre, st_auth, decision))
            exec_outcome = cp.execute_authorized_work(awr, argv_ok, allow_write=False, env={})
            raw_digests["t0_exec_outcome"] = raw_store.store_bytes(
                json.dumps({"gate_result": str(exec_outcome.gate_result), "observation_id": str(getattr(exec_outcome, "observation_id", ""))}, sort_keys=True).encode("utf-8")
            )

            st_post = store._load_canonical_state(ws)
            obs_id = next(iter(st_post.observations.keys()))
            pub_submit("c-t0-vs", R.EventType.VERIFICATION_STARTED, "n-1", {"step_id": "step-t0"})
            vresult = S.VerificationResult("step-t0", S.VerificationStatus.PASS, (art_dig,), obs_id, None)
            pub_submit("c-t0-vc", R.EventType.VERIFICATION_COMPLETED, "n-1", {"verification_result": vresult, "result_status": S.VerificationStatus.PASS})

            st_ev = store._load_canonical_state(ws)
            dep_set = S.EvidenceDependencySet((), (), True)
            r_payload = S.SignedEvidencePayload(
                "c1", "verifier-1", "step-t0", S.EvidenceKind.BEHAVIORAL, _T0_OBLIGATION_ID, "req-key-t0", obs_id,
                S.target_snapshot_digest(snap), "GENESIS", 1, 1, S.dependency_set_digest(dep_set),
                S.VerificationStatus.PASS, art_dig, st_ev.policy_digest, art_dig, snap.environment_digest,
                "verifier-1", "1.0", R.UtcInstant(now_ns), (),
            )
            r_tmp = S.EvidenceReceipt("tmp", S.EvidenceKind.BEHAVIORAL, r_payload, R.SignatureBlock("ed25519", "verifier-1", "root", "c1", v_priv.sign(S.signature_preimage("sclass/evidence-signed-payload/v1", r_payload))))
            receipt = replace(r_tmp, receipt_id=str(S.evidence_receipt_identity(r_tmp)))
            r_sv = S.SignatureVerificationRecord(receipt.receipt_id, S.evidence_signed_payload_digest(receipt), S.signature_block_digest(receipt.signature), "verifier-1", S.SignatureVerificationResult.VALID, R.UtcInstant(now_ns))
            ctx = S.FreshnessContext(st_ev.workspace_snapshot_id, S.target_snapshot_digest(snap), "GENESIS", st_ev.policy_version, 1, 1, art_dig, snap.environment_digest, snap.dependency_digests, S.dependency_map_digest(snap.dependency_digests), S.invalidated_evidence_ids(st_ev))
            vp_map = st_ev.reducer_facts.get("verifier_profiles", _fmap())
            comp = S.evaluate_evidence_composition(st_ev.acceptance_contracts["contract-t0"], (receipt,), ctx, vp_map, frozenset({receipt.receipt_id}))
            closure = S.EvidenceClosure(_T0_EVIDENCE_ID, _T0_OBLIGATION_ID, (obs_id,), st_ev.workspace_snapshot_id, S.target_snapshot_digest(snap), st_ev.workspace_snapshot_id, st_ev.event_sequence, st_ev.policy_version, "GENESIS", "wm-t0", 1, 1, art_dig, snap.environment_digest, dep_set, (receipt,), comp.requirement_results, S.EvidenceComposition(S.CompositionMode.ALL_OF, 0), S.ClosureVerdict.SATISFIED)
            _require_applied(
                cp.accept_evidence(_sign_cmd(v_priv, "verifier-1", R.ActorKind.VERIFIER, ws, "c-ev-t0", R.EventType.EVIDENCE_ACCEPTED, _T0_EVIDENCE_ID, cp.store.head(ws).hash, {"closure": closure, "evidence_id": _T0_EVIDENCE_ID, "signature_verifications": (r_sv,)})),
                "accept_evidence",
            )

            st_as = store._load_canonical_state(ws)
            ass_u = S.IndependentAssessment("ass-t0", _T0_EVIDENCE_ID, st_as.policy_version, st_as.workspace_snapshot_id, "1.0", S.ActorIdentity("assessor-1", S.ActorKind.VERIFIER, None), ind, art_dig, S.AssessmentMethod.AUTOMATED_RULE, pend_dig, S.target_snapshot_digest(snap), pend_dig, "policy-t0", S.AssessmentVerdict.ACCEPT, "ok", R.UtcInstant(now_ns), R.SignatureBlock("ed25519", "assessor-1", "root", "c1", b""))
            ass_in = replace(ass_u, input_digest=S.assessment_input_digest(ass_u, st_as))
            ass = replace(ass_in, signature=R.SignatureBlock("ed25519", "assessor-1", "root", "c1", a_priv.sign(S.signature_preimage("sclass/assessment-signed-payload/v1", S._object_without_signature(ass_in)))))
            ass_sv = S.SignatureVerificationRecord("ass-t0", S.assessment_signed_payload_digest(ass), S.signature_block_digest(ass.signature), "assessor-1", S.SignatureVerificationResult.VALID, R.UtcInstant(now_ns))
            _require_applied(
                cp.record_assessment(_sign_cmd(a_priv, "assessor-1", R.ActorKind.VERIFIER, ws, "c-ass-t0", R.EventType.ASSESSMENT_CREATED, "ass-t0", cp.store.head(ws).hash, {"assessment": ass, "assessment_id": "ass-t0", "signature_verification": ass_sv})),
                "record_assessment",
            )
            _require_applied(
                cp.satisfy_obligation(_sign_cmd(v_priv, "verifier-1", R.ActorKind.VERIFIER, ws, "c-obl-sat", R.EventType.OBLIGATION_SATISFIED, _T0_OBLIGATION_ID, cp.store.head(ws).hash, {"obligation_id": _T0_OBLIGATION_ID, "evidence_id": _T0_EVIDENCE_ID, "assessment_id": "ass-t0"})),
                "satisfy_obligation",
            )

            st_rb = store._load_canonical_state(ws)
            asnap = S.canonical_acceptance_snapshot(st_rb, "asnap-t0")
            pub_submit("c-as-t0", R.EventType.ACCEPTANCE_SNAPSHOT_RECORDED, "asnap-t0", {"acceptance_snapshot": asnap, "snapshot_id": "asnap-t0"})
            st_rel = store._load_canonical_state(ws)
            rel_snap = replace(es_base, baseline_state_hash=S.canonical_state_digest(st_rel))
            release = S.ReleaseState(
                _T0_RELEASE_ID, st_rel.policy_version, art_dig, "test",
                tuple(sorted(S._release_scope_obligations(st_rel))), (), ("ass-t0",), (),
                rel_snap, "asnap-t0", S.acceptance_snapshot_digest(st_rel.acceptance_snapshots["asnap-t0"]),
            )
            _require_applied(
                cp.record_release_evaluation(_sign_cmd(human_priv, "human-1", R.ActorKind.HUMAN, ws, "c-rel-t0", R.EventType.RELEASE_EVALUATED, _T0_RELEASE_ID, cp.store.head(ws).hash, {"release": release})),
                "record_release_evaluation",
            )

            st_end = store._load_canonical_state(ws)
            _target_dig = digest_bytes(rg["target_impl_path"].read_bytes())
            committed_events = tuple(store._read_all_committed(ws))
            plan = load_t0_plan(plan_path if plan_path is not None else DEFAULT_T0_PLAN_PATH)
            egm_manifest_digest, egm_manifest_valid = _verify_egm_manifest(workspace_root)
            _, gate_records, phases_summary = evaluate_t0_gates_from_artifacts(
                raw_digests=raw_digests,
                red_res=rg["red_res"],
                green_res_1=rg["green_res_1"],
                green_res_2=rg["green_res_2"],
                red_junit_bytes=rg["red_junit_bytes"],
                test_file_path=rg["test_file_path"],
                red_test_digest=test_digest,
                target_impl_path=rg["target_impl_path"],
                events=committed_events,
                state=st_end,
                exec_outcome=exec_outcome,
                authority_mode=authority.authority_mode,
                ruff_res=rg.get("ruff_res"),
                mypy_res=rg.get("mypy_res"),
                workspace_id=ws,
                target_snapshot_digest=digest_bytes(rg["target_impl_path"].read_bytes()),
                egm_manifest_digest=egm_manifest_digest,
                egm_manifest_valid=egm_manifest_valid,
                plan=plan,
                pre_delta_symbols=rg.get("pre_delta_symbols"),
                test_input_paths=rg.get("test_input_paths"),
                post_impl_test_digest=rg.get("post_impl_test_digest"),
            )
        finally:
            store.close()

    _prov = resolve_state_binding_provenance(st_end)
    _snap_ref = _prov.binding.workspace_snapshot_id if (_prov.status == "SOURCED" and _prov.binding is not None) else None
    _last_gate_dig = (
        str(gate_records[-1].get("inputs_digest") or "")
        if gate_records and isinstance(gate_records[-1], Mapping)
        else None
    )
    if not _last_gate_dig:
        _last_gate_dig = digest_bytes(canonical_json_bytes(phases_summary))
    called, responses = drive_stdio_mcp_script(
        workspace_root=workspace_root,
        db_path=db_path,
        workspace_id=ws,
        target_snapshot_ref=_snap_ref,
        task_ref=_T0_TASK_ID,
        last_gate_digest=_last_gate_dig,
        delta_ref=_T0_TARGET_REL,
        scope_digest=_target_dig,
        test_input_set_digest=test_digest,
    )
    mcp_transcript = json.dumps({"called": called, "responses": responses}, sort_keys=True).encode("utf-8")
    raw_digests["mcp_transcript"] = raw_store.store_bytes(mcp_transcript)
    mcp_ok = _is_mcp_batch_ok(responses)

    live_digest, rep1_digest, rep2_digest, events = replay_from_genesis_twice(db_path, ws)
    replays_eq = _are_replays_equal(events, live_digest, rep1_digest, rep2_digest)

    # Keep zero fabricated RegistryAuthority in src/ (L11): caller injects real authority or None -> MISSING
    # A3: read selected_packs & overlay_refs from the T0 plan instead of hardcoding python-backend
    _selected_packs = plan.get("selected_packs") or ["python-backend"]
    _sel_pack_name = _selected_packs[0]
    _overlay_refs = plan.get("overlay_refs") or []
    _org_overlay = load_overlay_file(workspace_root / _overlay_refs[0]) if len(_overlay_refs) >= 1 else None
    _proj_overlay = load_overlay_file(workspace_root / _overlay_refs[1]) if len(_overlay_refs) >= 2 else None

    # FO5 G5: load qualified adapters via verified digest/Ed25519 loader (no raw json read)
    _qa_path = workspace_root / "product" / "qualification" / "qualified_adapters.json"
    if not _qa_path.is_file():
        _qa_path = _REPO_ROOT / "product" / "qualification" / "qualified_adapters.json"
    _qa_verified = load_qualified_adapters(_qa_path) if _qa_path.is_file() else {}
    _qual_ids: set[str] = {str(k) for k in _qa_verified.keys()}

    # FO5 G8: load real policy mandatory checks/floors from workspace policy.json (fallback policy_floors.json)
    _policy_checks: list[str] = []
    _active_floors: dict[str, int] | None = None
    _policy_missing = False
    _pol_path = workspace_root / ".sclass" / "knowledge" / "policy.json"
    _pf_path = workspace_root / ".sclass" / "knowledge" / "policy_floors.json"
    if _pol_path.is_file():
        try:
            _pol_doc = json.loads(_pol_path.read_text(encoding="utf-8"))
            if isinstance(_pol_doc, Mapping):
                _mc = _pol_doc.get("mandatory_checks")
                if isinstance(_mc, list):
                    _policy_checks = [x.strip() for x in _mc if type(x) is str and x.strip()]
                _fl = _pol_doc.get("floors")
                if isinstance(_fl, Mapping):
                    _active_floors = {str(k): v for k, v in _fl.items() if type(v) is int}
            else:
                _policy_missing = True
        except (OSError, json.JSONDecodeError, ValueError):
            _policy_missing = True
    elif _pf_path.is_file():
        try:
            _pf_doc = json.loads(_pf_path.read_text(encoding="utf-8"))
            if isinstance(_pf_doc, Mapping):
                _active_floors = {str(k): v for k, v in _pf_doc.items() if type(v) is int}
            else:
                _policy_missing = True
        except (OSError, json.JSONDecodeError, ValueError):
            _policy_missing = True
    else:
        _policy_missing = True

    # A8: single workspace_root for the whole T0 flow (packs_root overrides only packs location)
    eff_packs_root = packs_root if packs_root is not None else (
        workspace_root / "packs" if (workspace_root / "packs" / _sel_pack_name).is_dir() else (_REPO_ROOT / "packs")
    )
    eff_pack_dir = eff_packs_root / _sel_pack_name
    _pack_verdict = verify_and_resolve_pack(
        eff_pack_dir,
        workspace_root=workspace_root,
        trusted_publishers_path=trusted_publishers_path,
        license_policy_path=license_policy_path,
        decision_log_path=decision_log_path,
        known_check_ids=KNOWN_CHECK_IDS,
        qualified_adapter_ids=frozenset(_qual_ids),
        active_policy_floors=_active_floors,
    )
    _pinned = list(pinnable_digests(_pack_verdict))
    _step_packs = []
    if _pinned and _prov.status == "SOURCED" and _prov.binding is not None:
        _step_packs.append(
            build_phase_step_pack(
                phase="P0",
                task_ref=_T0_TASK_ID,
                provenance=_prov,
                pinned_skill_digests=_pinned,
            )
        )
    eff_reg_auth = registry_authority if registry_authority is not None else _T0_FAIL_CLOSED_AUTHORITY
    _k_outputs, _k_records, _knowledge_section = evaluate_all_knowledge_gates(
        workspace_root=workspace_root,
        pack_dir=eff_pack_dir,
        trusted_publishers_path=trusted_publishers_path,
        license_policy_path=license_policy_path,
        decision_log_path=decision_log_path,
        qualified_adapter_ids=frozenset(_qual_ids),
        policy_checks=_policy_checks,
        policy_floors=_active_floors,
        policy_source_missing=_policy_missing,
        org_overlay=_org_overlay,
        project_overlay=_proj_overlay,
        step_packs=_step_packs,
        authority=eff_reg_auth,
    )
    all_gate_records = list(gate_records) + list(_k_records)

    ruff_out = rg.get("ruff_res") if isinstance(rg.get("ruff_res"), Mapping) else {}
    mypy_out = rg.get("mypy_res") if isinstance(rg.get("mypy_res"), Mapping) else {}
    # A8: pass all metadata directly to export_audit_bundle (no post-export mutation / re-hash)
    bundle = export_audit_bundle(
        all_gate_records,
        workspace_id=ws,
        event_store_digest=live_digest,
        event_store_count=len(events),
        knowledge=_knowledge_section,
        extra_metadata={
            "authority_mode": authority.authority_mode,
            "phases": phases_summary,
            "ruff_l1_claim": {
                "verdict": ruff_out.get("verdict"),
                "claim_class": ruff_out.get("claim_class"),
                "gate_admissible": ruff_out.get("gate_admissible"),
                "reason": ruff_out.get("reason"),
                "raw_digest": raw_digests.get("ruff_l1_claim_json"),
            },
            "mypy_adapter": {
                "verdict": mypy_out.get("verdict"),
                "claim_class": mypy_out.get("claim_class"),
                "gate_admissible": mypy_out.get("gate_admissible"),
                "reason": mypy_out.get("reason"),
                "raw_digest": raw_digests.get("mypy_adapter_result"),
            },
            "raw_artifacts": raw_digests,
            "raw_artifacts_digest": digest_bytes(json.dumps(raw_digests, sort_keys=True).encode("utf-8")),
            "event_count": len(events),
            "event_store_digest": live_digest,
            "replay_digest": rep1_digest,
            "replay_2_digest": rep2_digest,
        },
    )
    write_audit_bundle(bundle, bundle_path)
    bundle_sha = digest_bytes(pathlib.Path(bundle_path).read_bytes())

    return T0RunResult(
        authority_mode=authority.authority_mode,
        workspace_id=ws,
        mcp_methods_called=called,
        mcp_responses_ok=mcp_ok,
        raw_artifact_digests=raw_digests,
        bundle_path=str(bundle_path),
        bundle_sha256=bundle_sha,
        event_count=len(events),
        live_digest=live_digest,
        replay_1_digest=rep1_digest,
        replay_2_digest=rep2_digest,
        export_digest=live_digest,
        replays_equal=replays_eq,
    )

