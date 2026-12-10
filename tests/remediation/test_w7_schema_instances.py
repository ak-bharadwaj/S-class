"""W7 Guard: product/SCHEMA-LEDGER.csv completeness, runtime callers for ACTIVE schemas, and valid+invalid instance tests for all 49 schemas."""
from __future__ import annotations

import csv
import json
import pathlib
from typing import Any, Dict

import pytest
from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from sclass.product.artifacts import get_registry

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
LEDGER_PATH = REPO_ROOT / "product" / "SCHEMA-LEDGER.csv"

_DIG_HEX = "a" * 64
_DIG_PREFIXED = "sha256:" + "a" * 64
_TS = "2026-12-09T00:00:00Z"


def _schema_instances() -> Dict[str, Dict[str, Any]]:
    return {
        "architecture_record.json": {
            "architecture_id": "ARC-1",
            "components": ["control_plane"],
            "interfaces": ["mcp_v1"],
            "dependency_edges": ["mcp->guidance"],
            "data_flows": ["request->gate"],
            "source_refs": ["REQ-1"],
            "content_digest": _DIG_PREFIXED,
        },
        "audit_export_manifest.json": {
            "export_id": "EXP-1",
            "source_binding_digest": _DIG_PREFIXED,
            "source_event_start": 1,
            "source_event_end": 10,
            "included_record_refs": ["EV-1"],
            "redacted_fields": ["token"],
            "complete": True,
            "truncation_reason": None,
            "content_digest": _DIG_PREFIXED,
            "authority_class": "PROCESS_ARTIFACT",
        },
        "budget_observation.json": {
            "observation_id": "BO-1",
            "task_ref": "TASK-1",
            "source_tier": "AUTHORITATIVE",
            "wall_clock_elapsed_seconds": 1.2,
            "cpu_seconds": 0.5,
            "memory_mb_seconds": 12.0,
            "output_bytes": 512,
            "context_utf8_bytes": 1024,
            "adapter_seconds": 0.4,
            "retry_consumed": 0,
            "source_digest": _DIG_PREFIXED,
            "authority_class": "PROCESS_ARTIFACT",
        },
        "change_spec.json": {
            "change_id": "CHG-1",
            "objective_revision": 1,
            "requirement_refs": ["REQ-1"],
            "non_goals": ["No UI"],
            "scope_digest": _DIG_PREFIXED,
            "spec_anchor_digest": _DIG_PREFIXED,
            "content_digest": _DIG_PREFIXED,
        },
        "change_surface_analysis.json": {
            "analysis_id": "CSA-1",
            "target_snapshot_ref": "SNAP-1",
            "changed_paths": ["src/app.py"],
            "affected_boundaries": ["product"],
            "dependency_digest": _DIG_PREFIXED,
            "content_digest": _DIG_PREFIXED,
        },
        "claim_record.json": {
            "claim_id": "CLM-1",
            "type": "reference",
            "reference_kind": "symbol",
            "subject": "evaluate",
            "created_by_delta": False,
            "evidence_refs": ["EV-1"],
            "target_snapshot_ref": "SNAP-1",
            "dependency_digest": _DIG_PREFIXED,
            "content_digest": _DIG_PREFIXED,
        },
        "clarification_record.json": {
            "clarification_id": "CLR-1",
            "question_refs": ["Q-1"],
            "answer_source": "USER",
            "decision_ref": "DEC-1",
            "requirement_revision_ref": "rev-1",
            "content_digest": _DIG_PREFIXED,
        },
        "common_phase_artifact.json": {
            "artifact_id": "CPA-1",
            "artifact_type": "Plan",
            "schema_version": 1,
            "phase": "P4",
            "objective_revision": 1,
            "task_ref": "TASK-1",
            "source_refs": ["REQ-1"],
            "check_records": ["CHK-1"],
            "authority_class": "PROCESS_ARTIFACT",
            "spec_anchor": _DIG_PREFIXED,
            "content_digest": _DIG_PREFIXED,
            "payload": {
                "plan_id": "PLN-1",
                "objective_revision": 1,
                "lane": "STANDARD",
                "task_nodes": ["N-1"],
                "dependency_edges": ["N-1->N-2"],
                "obligation_coverage": ["OBL-1"],
                "verifier_assignments": ["V-1"],
                "overlap_map": ["none"],
                "scope_digest": _DIG_PREFIXED,
                "content_digest": _DIG_PREFIXED,
            },
        },
        "compatibility_record.json": {
            "component_type": "KERNEL",
            "component_id": "sclass-kernel",
            "component_version": "6.0.1",
            "schema_revision": "1.0",
            "protocol_version": "1.0",
            "min_kernel_version": "6.0.1",
            "max_kernel_version": "6.0.2",
            "adapter_version": None,
            "content_digest": _DIG_PREFIXED,
            "migration_ref": None,
            "rollback_ref": None,
            "qualification_status": "QUALIFIED",
            "authority_class": "PROCESS_ARTIFACT",
        },
        "continuous_signal_record.json": {
            "signal_id": "SIG-1",
            "source_event_refs": ["EVT-1"],
            "baseline_digest": _DIG_PREFIXED,
            "observed_digest": _DIG_PREFIXED,
            "signal_kind": "DRIFT",
            "affected_refs": ["OBL-1"],
            "content_digest": _DIG_PREFIXED,
        },
        "cursor_binding.json": {
            "cursor": "cur-001",
            "query_digest": _DIG_PREFIXED,
            "page_size": 50,
            "principal_ref": "user-1",
            "authority_class": "PROJECTION",
        },
        "delivery_record.json": {
            "delivery_id": "DEL-1",
            "target_snapshot_ref": "SNAP-1",
            "release_evaluation_ref": "REL-1",
            "review_record_ref": "REV-1",
            "acceptance_snapshot_ref": "ACC-1",
            "promotion_ref": "PROM-1",
            "rollback_ref": "RB-1",
            "content_digest": _DIG_PREFIXED,
        },
        "diagnosis_record.json": {
            "diagnosis_id": "DIAG-1",
            "task_ref": "TASK-1",
            "failed_check_refs": ["CHK-1"],
            "evidence_refs": ["EV-1"],
            "suspected_phase": "P6",
            "earliest_affected_phase": "P5",
            "confidence_basis": {"method": "static"},
            "content_digest": _DIG_PREFIXED,
        },
        "domain_model.json": {
            "model_id": "DM-1",
            "entities": ["Order"],
            "relationships": ["Order->Item"],
            "invariants": ["total>=0"],
            "contracts": ["OrderContract"],
            "source_refs": ["REQ-1"],
            "content_digest": _DIG_PREFIXED,
        },
        "evaluation_run_record.json": {
            "run_id": "RUN-1",
            "benchmark_revision_digest": _DIG_PREFIXED,
            "target_digest": _DIG_PREFIXED,
            "policy_version": "6.0.1",
            "runtime_version": "6.0.1",
            "environment_digest": _DIG_PREFIXED,
            "task_refs": ["TASK-1"],
            "stratum": {
                "work_type": "FEATURE",
                "lane": "STANDARD",
                "language": "python",
                "repo_size_band": "medium",
                "attack_class": "none",
            },
            "sample_count": 10,
            "result_digest": _DIG_PREFIXED,
            "audit_label_status": "AUDITED",
            "authority_class": "PROCESS_ARTIFACT",
        },
        "executable_spec_ref.json": {
            "spec_ref": "SPEC-1",
            "predicate_digest": _DIG_PREFIXED,
            "finite_domain_ref": "DOM-1",
            "obligation_ref": "OBL-1",
            "expected_result": "SAT",
        },
        "finding_disposition.json": {
            "finding_ref": "F-1",
            "disposition": "FIXED",
            "repair_ref": "REP-1",
            "decision_ref": "DEC-1",
            "evidence_refs": ["EV-1"],
            "content_digest": _DIG_PREFIXED,
        },
        "gate_output.json": {
            "state": "SATISFIED",
            "failures": [],
            "explain": {"reason": "ok"},
        },
        "ide_capability_record.json": {
            "ide_id": "vscode-sclass",
            "host_version": "1.95.0",
            "protocol_version": "1.0",
            "method_capabilities": [
                {"method": "next_step", "capability": "READ", "qualification_ref": "QR-1"}
            ],
            "qualification_status": "QUALIFIED",
            "enforcement_mode": "E1",
            "evidence_refs": ["EV-1"],
            "content_digest": _DIG_PREFIXED,
            "authority_class": "PROCESS_ARTIFACT",
        },
        "implementation_record.json": {
            "implementation_id": "IMP-1",
            "task_ref": "TASK-1",
            "target_snapshot_ref": "SNAP-1",
            "authorized_scope_digest": _DIG_PREFIXED,
            "delta_ref": "DELTA-1",
            "changed_paths": ["src/x.py"],
            "claim_refs": ["CLM-1"],
            "test_input_set_ref": "TIS-1",
            "content_digest": _DIG_PREFIXED,
        },
        "kernel_erratum_candidate.json": {
            "candidate_id": "EC-1",
            "frozen_objects_considered": ["sclass_semantics_v6_0_1.py"],
            "invariant_statement": "Reducer materializes decisions",
            "exact_insufficiency": "Omitted keys in object_fields",
            "adversarial_test_ref": "test_td22",
            "replay_impact": "None on genesis",
            "migration_impact": "None",
            "compatibility_break": False,
            "decision_status": "ACCEPTED",
            "authority_class": "PROCESS_ARTIFACT",
        },
        "knowledge_pack_manifest.json": {
            "pack_id": "pack-1",
            "version": "1.0.0",
            "content_digest": _DIG_PREFIXED,
            "publisher_key_ref": "key-1",
            "signature": "sig-1",
            "supported_work_types": ["FEATURE"],
            "minimum_kernel_version": "6.0.1",
            "adapter_refs": ["adp-1"],
            "check_refs": ["chk-1"],
            "provenance_refs": ["prov-1"],
            "license_id": "MIT",
            "trust_tier": "QUALIFIED",
        },
        "mcp_request_envelope.json": {
            "protocol_version": "1.0",
            "method": "status",
            "request_id": "req-1",
            "principal_ref": "dev-1",
            "task_ref": "TASK-1",
            "session_binding_ref": _DIG_PREFIXED,
            "idempotency_key": "idem-1",
            "request_digest": _DIG_PREFIXED,
            "payload": {"task_ref": "TASK-1", "cursor": None, "page_size": 50},
            "authority_class": "PROJECTION",
        },
        "mcp_response_envelope.json": {
            "protocol_version": "1.0",
            "request_id": "req-1",
            "result": "OK",
            "next_action": None,
            "resource_refs": [],
            "gate_output": {"state": "SATISFIED", "failures": [], "explain": {"blocked": []}},
            "error": None,
            "authority_class": "PROJECTION",
        },
        "metric_report.json": {
            "metric_id": "MET-1",
            "numerator": "10",
            "denominator": "10",
            "unit": "count",
            "observation_window": {"start_event_ref": "EVT-1", "end_event_ref": "EVT-2"},
            "stratum": {"work_type": "FEATURE", "lane": "STANDARD"},
            "exclusions": [],
            "uncertainty": None,
            "state": "AVAILABLE",
            "source_refs": ["SRC-1"],
            "authority_class": "PROJECTION",
        },
        "open_issue_record.json": {
            "issue_id": "OI-008",
            "impact": "Blocks engine activation",
            "statement": "Requires key custody decision",
            "owner": "AK",
            "decision_or_evidence_needed": "Ed25519 root key",
            "blocking_phase": "P10",
            "status": "OPEN",
            "authority_class": "PROCESS_ARTIFACT",
        },
        "parallel_merge_record.json": {
            "merge_id": "MRG-1",
            "task_refs": ["T-1"],
            "delta_refs": ["D-1"],
            "canonical_sequence_refs": [1],
            "write_set_digests": [_DIG_PREFIXED],
            "overlap_result": "DISJOINT",
            "merged_target_digest": _DIG_PREFIXED,
            "verification_refs": ["V-1"],
            "authority_class": "PROCESS_ARTIFACT",
        },
        "plan.json": {
            "plan_id": "PLN-1",
            "objective_revision": 1,
            "lane": "STANDARD",
            "task_nodes": ["N-1"],
            "dependency_edges": ["N-1->N-2"],
            "obligation_coverage": ["OBL-1"],
            "verifier_assignments": ["V-1"],
            "overlap_map": ["none"],
            "scope_digest": _DIG_PREFIXED,
            "content_digest": _DIG_PREFIXED,
        },
        "reality_map_entry.json": {
            "surface_id": "RM-1",
            "surface": "registry.evaluate",
            "decision": "KEEP",
            "current_fact": "Verified active",
            "evidence_refs": ["EV-1"],
            "blocking_phase": "NONE",
            "review_status": "ACCEPTED",
            "authority_class": "PROCESS_ARTIFACT",
        },
        "red_run_record.json": {
            "run_ref": "RED-1",
            "test_id": "test_fail",
            "test_content_digest": _DIG_PREFIXED,
            "test_input_manifest_digest": _DIG_PREFIXED,
            "failure_class": "AssertionError",
            "failure_signature": "sig-1",
            "assertion_class": "behavior",
            "assertion_targets": ["fn_x"],
            "environment_digest": _DIG_PREFIXED,
            "adapter_result_digest": _DIG_PREFIXED,
            "raw_output_digest": _DIG_PREFIXED,
        },
        "reentry_proposal.json": {
            "proposal_id": "REENT-1",
            "signal_ref": "SIG-1",
            "new_objective_ref": "OBJ-2",
            "earliest_phase": "P0",
            "decision_ref": "DEC-1",
            "content_digest": _DIG_PREFIXED,
        },
        "release_summary.json": {
            "release_evaluation_digest": _DIG_PREFIXED,
            "policy_version": "6.0.1",
            "evaluation_instant": _TS,
            "required_obligation_refs": ["OBL-1"],
            "blocker_refs": [],
            "content_digest": _DIG_PREFIXED,
        },
        "repair_proposal.json": {
            "repair_ref": "REP-1",
            "worknode_ref": "WN-1",
            "retry_budget_ref": "RB-1",
            "scope_digest": _DIG_PREFIXED,
            "expected_effect": {"fix": "bounds"},
            "regression_test_refs": ["test_reg"],
            "content_digest": _DIG_PREFIXED,
        },
        "repository_index_manifest.json": {
            "target_snapshot_ref": "SNAP-1",
            "index_digest": _DIG_PREFIXED,
            "indexed_path_count": 10,
            "indexed_bytes": 4096,
            "path_cap": 1000,
            "byte_cap": 1000000,
            "truncated": False,
            "resolution_status": "COMPLETE",
            "authority_class": "PROCESS_ARTIFACT",
        },
        "retention_action_record.json": {
            "artifact_refs": ["ART-1"],
            "age_days": 30,
            "retention_limit_days": 90,
            "legal_hold": False,
            "action": "RETAIN",
            "policy_version": "6.0.1",
            "authority_class": "PROCESS_ARTIFACT",
        },
        "review_record.json": {
            "review_id": "REV-1",
            "target_snapshot_ref": "SNAP-1",
            "task_result_refs": ["TR-1"],
            "finding_refs": [],
            "policy_version": "6.0.1",
            "evaluation_instant": _TS,
            "content_digest": _DIG_PREFIXED,
        },
        "scope_growth_record.json": {
            "task_ref": "TASK-1",
            "planned_scope_digest": _DIG_PREFIXED,
            "observed_scope_digest": _DIG_PREFIXED,
            "growth_reason": "Dependency split",
            "affected_boundaries": ["product"],
            "proposed_replan_ref": "PLN-2",
            "enforcement_mode": "LAUNCHED_WORKER",
            "containment_result": "BLOCKED",
        },
        "spec_anchor.json": {
            "objective_revision": 1,
            "artifact_digests": [{"artifact_ref": "SPEC-1", "digest": _DIG_PREFIXED}],
            "contract_refs": ["CTR-1"],
            "policy_version": "6.0.1",
            "content_digest": _DIG_PREFIXED,
        },
        "task_gate_result.json": {
            "task_ref": "TASK-1",
            "phase": "P6",
            "evaluation_instant": _TS,
            "gate_output": {"state": "SATISFIED"},
            "obligation_closure_refs": ["OBL-1"],
            "p9_input_ref": "P9-1",
            "p10_input_ref": "P10-1",
        },
        "test_design_record.json": {
            "design_id": "TD-1",
            "verification_plan_ref": "VP-1",
            "obligation_refs": ["OBL-1"],
            "test_input_set_ref": "TIS-1",
            "test_id": "test_fn",
            "test_kind": "unit",
            "work_type": "FEATURE",
            "red_applicability": True,
            "expected_assertion_class": "AssertionError",
            "obligation_behavior_ref": "OBL-1",
            "runner_id": "pytest",
            "environment_digest": _DIG_PREFIXED,
            "adapter_refs": ["pytest-1"],
            "red_run_ref": "RED-1",
            "content_digest": _DIG_PREFIXED,
        },
        "test_input_set.json": {
            "entries": [{"kind": "test", "path": "tests/test_x.py", "content_digest": _DIG_PREFIXED}],
            "runner_config_digest": _DIG_PREFIXED,
            "plugin_lock_digest": _DIG_PREFIXED,
            "discovery_digest": _DIG_PREFIXED,
            "environment_digest": _DIG_PREFIXED,
            "qualified_adapter_id": "pytest-1",
            "adapter_version": "1.0.0",
            "manifest_digest": _DIG_PREFIXED,
            "collected_test_ids": ["test_x"],
        },
        "test_match_result.json": {
            "test_id": "test_x",
            "test_input_set_digest": _DIG_PREFIXED,
            "entry_digests": [_DIG_PREFIXED],
            "red_run_ref": "RED-1",
            "environment_digest": _DIG_PREFIXED,
            "p7_run_ref": "P7-1",
            "p7_result": "PASS",
            "rerun_results": ["PASS"],
        },
        "threat_coverage_record.json": {
            "threat_id": "THR-1",
            "asset": "registry",
            "attacker_capability": "forge_key",
            "attack": "bypass",
            "prevention_control": "TrustRoot",
            "detection_control": "Audit",
            "containment_action": "FailClosed",
            "fixture_refs": ["FIX-1"],
            "evidence_refs": ["EV-1"],
            "authority_class": "PROCESS_ARTIFACT",
        },
        "verification_evidence_set.json": {
            "task_ref": "TASK-1",
            "target_snapshot_ref": "SNAP-1",
            "verification_step_refs": ["VS-1"],
            "evidence_refs": ["EV-1"],
            "adapter_refs": ["pytest-1"],
            "enforcement_mode": "LAUNCHED_WORKER",
            "enforcement_evidence_ref": "ENF-1",
            "independence_results": ["PASS"],
            "freshness_results": ["FRESH"],
            "obligation_results": ["SATISFIED"],
            "gate_output_ref": "GO-1",
            "content_digest": _DIG_PREFIXED,
        },
        "verification_plan_binding.json": {
            "verification_plan_ref": "VP-1",
            "step_refs": ["VS-1"],
            "obligation_refs": ["OBL-1"],
            "verifier_ids": ["pytest"],
            "freshness_policy_ref": "FP-1",
        },
        "work_graph_binding.json": {
            "workgraph_ref": "WG-1",
            "workgraph_revision": 1,
            "node_refs": ["N-1"],
            "dependency_refs": ["DEP-1"],
            "parallel_group": "G-1",
            "overlap_map_ref": "OV-1",
        },
        "workspace_binding.json": {
            "workspace_ref": "ws-1",
            "worktree_root": "/tmp/ws-1",
            "target_snapshot_ref": "SNAP-1",
            "target_digest": _DIG_PREFIXED,
            "baseline_digest": _DIG_PREFIXED,
            "authorized_scope_digest": _DIG_PREFIXED,
            "worker_mode": "LAUNCHED_WORKER",
            "authority_class": "PROCESS_ARTIFACT",
        },
        "workspace_delta_observation.json": {
            "observation_id": "OBS-1",
            "workspace_ref": "ws-1",
            "baseline_digest": _DIG_PREFIXED,
            "observed_delta_digest": _DIG_PREFIXED,
            "actor_classification": "WORKER_AUTHORIZED",
            "scope_result": "IN_SCOPE",
            "enforcement_mode": "PREVENTED",
            "containment_result": "NONE",
            "source_evidence_refs": ["EV-1"],
            "authority_class": "PROCESS_ARTIFACT",
        },
    }


VALID_INSTANCES = _schema_instances()


def test_schema_ledger_inventory_and_callers() -> None:
    assert LEDGER_PATH.is_file(), "product/SCHEMA-LEDGER.csv missing"
    with LEDGER_PATH.open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))

    on_disk = sorted(
        p.relative_to(REPO_ROOT).as_posix()
        for p in (
            list((REPO_ROOT / "src/sclass/product/schemas").glob("*.json"))
            + list((REPO_ROOT / "src/sclass/qualification/schemas").glob("*.json"))
        )
    )
    assert len(on_disk) == 49
    assert sorted(r["schema_path"] for r in rows) == on_disk

    for r in rows:
        status = r["status"]
        assert status == "ACTIVE" or status.startswith("DEFERRED:"), f"Unexpected status {status}"
        assert r["reason"].strip()
        if status == "ACTIVE":
            callers = [c.strip() for c in r["src_callers"].split(";") if c.strip()]
            assert callers, f"{r['schema_path']} is ACTIVE with empty src_callers"
            for caller in callers:
                cpath = REPO_ROOT / caller
                assert cpath.is_file(), f"Caller missing: {caller}"


@pytest.mark.parametrize("schema_name", sorted(VALID_INSTANCES.keys()))
def test_product_schema_valid_and_invalid_instances(schema_name: str) -> None:
    reg = get_registry()
    valid = VALID_INSTANCES[schema_name]
    res_ok = reg.validate(valid, schema_name)
    assert res_ok.is_valid, f"{schema_name} valid instance failed: {res_ok.errors}"

    schema = reg.get_schema(schema_name)
    assert schema is not None
    req = list(schema.get("required", []))
    assert req, f"{schema_name} has empty required"
    invalid = dict(valid)
    invalid.pop(req[0])
    res_bad = reg.validate(invalid, schema_name)
    assert not res_bad.is_valid, f"{schema_name} invalid instance unexpectedly passed"


def test_adapter_protocol_v1_valid_and_invalid_instances() -> None:
    p = REPO_ROOT / "src/sclass/qualification/schemas/adapter_protocol_v1.json"
    schema = json.loads(p.read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    reg = Registry().with_resource(schema["$id"], Resource.from_contents(schema))
    req_schema = {"$ref": f"{schema['$id']}#/$defs/request"}
    validator = Draft202012Validator(req_schema, registry=reg)

    valid_req = {
        "protocol_version": "1.0",
        "request_id": "REQ-1",
        "test_name": "capability_discovery",
        "adapter_id": "pytest-1",
        "category": "test_runner",
        "input_digest": _DIG_HEX,
        "resource_limits": {
            "latency_soft_s": 5.0,
            "cpu_s": 10.0,
            "memory_bytes": 1048576,
            "tokens": 1000,
            "max_executions": 1,
            "hard_stop_s": 10.0,
        },
        "payload": {"test": "t1"},
    }
    assert list(validator.iter_errors(valid_req)) == []

    bad_req = dict(valid_req)
    bad_req.pop("input_digest")
    assert len(list(validator.iter_errors(bad_req))) > 0


def test_gate_output_runtime_validation_and_strict_audit_rejects_frozenset(tmp_path: pathlib.Path) -> None:
    """M4: gate_evaluator invokes urn:sclass:v6.0.2:gate-output, and audit_schema_map rejects non-.validate callers."""
    from sclass.config.canonical import QUALIFIED_EVALUATOR_BOUNDARY
    from sclass.product.gate_evaluator import evaluate_f5_gate, validate_gate_output_payload
    from tools.closure.audit_schema_map import audit_schema_map

    res = evaluate_f5_gate(
        phase="P2",
        canonical_state_binding="SB-1",
        pinned_guidance="G-1",
        policy_version="P-1",
        evaluator_version="EV-1",
        evaluation_instant="2026-12-10T00:00:00Z",
        caller_authority=QUALIFIED_EVALUATOR_BOUNDARY,
    )
    assert validate_gate_output_payload(res.to_f5_dict()).is_valid
    bad = res.to_f5_dict()
    bad["state"] = "BOGUS"
    assert not validate_gate_output_payload(bad).is_valid

    # Seed a fake ACTIVE row pointing to a frozenset-only module -> audit_schema_map must reject
    fake_ledger = tmp_path / "SCHEMA-LEDGER.csv"
    rows = list(csv.DictReader(LEDGER_PATH.open(encoding="utf-8", newline="")))
    for r in rows:
        if r["schema_path"] == "src/sclass/product/schemas/metric_report.json":
            r["status"] = "ACTIVE"
            r["deferred_to_wi"] = "NONE"
            r["src_callers"] = "src/sclass/product/threat_eval_regression_gate.py"
    with fake_ledger.open("w", encoding="utf-8", newline="\n") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    res_bad = audit_schema_map(ledger_path=fake_ledger)
    assert res_bad["ok"] is False
    assert any("threat_eval_regression_gate.py" in e for e in res_bad["errors"])
