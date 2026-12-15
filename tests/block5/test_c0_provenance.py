"""Tests for WI-120 C0 StateBinding / CausalFrontier provenance & zero-digest elimination."""
from __future__ import annotations

import pathlib
import sys

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
for _p in (REPO_ROOT, REPO_ROOT / "src", REPO_ROOT / "10-CONFORMANCE", REPO_ROOT / "20-RUNTIME", REPO_ROOT / "tools"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import sclass_semantics_v6_0_1 as S  # noqa: E402
from sclass_runtime_v6_0_1 import (  # noqa: E402
    AuthorizedWorkRequest,
    ExecutionGate,
    SQLiteEventStore,
)
from sclass.guidance.provenance import (  # noqa: E402
    is_nonzero_canonical_digest,
    load_state_binding_provenance,
    resolve_state_binding_provenance,
)
from sclass.intelligence.compiler import IntentCompiler  # noqa: E402
from sclass.intelligence.world_model import ContextCompiler, EngineeringWorldModelBuilder  # noqa: E402
from sclass.qualification.adapters import jsonschema_adapter_v1 as jsa  # noqa: E402
from sclass.verification.engine import (  # noqa: E402
    TestMultiEngineVerificationPlane,
    VerifierEngine,
    VerifierExecutionRecord,
    compute_sha256,
)
from verify_c0_provenance_map import verify_provenance_map  # noqa: E402


class _StubVerifierEngine(VerifierEngine):
    verifier_id = "pytest"
    evidence_kind = S.EvidenceKind.BEHAVIORAL

    def get_version(self) -> str:
        return "1.0"

    def run(self, workspace_root: pathlib.Path, targets=(), timeout_ms: int = 30000) -> VerifierExecutionRecord:
        return VerifierExecutionRecord(
            verifier_id="pytest",
            version="1.0",
            passed=True,
            returncode=0,
            duration_ms=1,
            stdout=b"ok",
            stderr=b"",
            stdout_digest=compute_sha256(b"ok"),
            stderr_digest=compute_sha256(b""),
            started_at=S.UtcInstant(1),
            ended_at=S.UtcInstant(2),
        )


def _make_canonical_state(ws_path: pathlib.Path, ws_id: str = "ws-c0") -> tuple[S.EngineeringState, S.GoverningBudgetLineage]:
    wm = EngineeringWorldModelBuilder.build(ws_path, workspace_id=ws_id)
    prog = IntentCompiler().compile("build sample module", wm)
    st0 = S.genesis_engineering_state(ws_id)
    indep = S.IndependenceProfile(
        S.IndependenceLevel.NONE,
        S.IndependenceLevel.NONE,
        S.IndependenceLevel.NONE,
        S.IndependenceLevel.NONE,
        S.IndependenceLevel.NONE,
    )
    ctrl_prof = S.ControlProfile(S.AuthorizationMode.AUTO, S.IsolationLevel.PROCESS, (), indep, 3, True)
    profiles = S.FrozenMap.from_items(((t, ctrl_prof) for t in S.RiskTier))
    d1 = S.digest("sclass/test-c0/v1", "seed")
    pol = S.Policy(
        "pol-c0",
        "6.0.1",
        S.RiskMapping("rm-1", (), profiles),
        S.AuthorizationRules(60000, 60000, ("worker",), False, ()),
        S.EvidenceRules((), False, 1024),
        S.RetryRules(3, 1),
        S.BudgetRules(S.ResourceBudget(10, 1024, 1000, 60000, 100000, 64, 100, 1000, 10, 1000, 10), 5000),
        S.ProviderEgressPolicy((), S.DataClassification.SECRET, (), False, True),
        S.ReleaseRules(("test",), (), True, 1000),
        S.WaiverRules(("sec",), 1000, False),
        S.DependencyRules(False, True),
        S.DataClassificationPolicy(S.DataClassification.PUBLIC, ()),
        S.RedactionPolicy((), "[R]", False),
        S.RetentionPolicy(1, 1, 1),
        S.TelemetryPrivacyPolicy((), True, True),
        1,
        "floor-1",
        S.Digest("sha256:" + "f" * 64),
    )
    pol_dig = S.digest("sclass/policy/v1", pol)
    node_id = prog.work_graph._graph.nodes[0]
    node = prog.work_graph._nodes[node_id]
    decision = S.AuthorizationDecision(
        decision_id="dec-auth-1",
        proposal_id="prop-1",
        request_content_digest=S.digest("sclass/req/v1", "build sample module"),
        state_binding_digest=d1,
        decision=S.AuthorizationState.ALLOW,
        authority=S.Authority.USER,
        principal="principal-human-1",
        decision_basis=("RULE-C0",),
        rationale="canonical authorized decision",
        decided_at=S.UtcInstant(10),
        expires_at=S.UtcInstant(10**12),
        objective_revision=prog.objective.revisions[-1].revision_id,
        worker_identity="worker-1",
        capability_attestation_digest=S.digest("sclass/cap/v1", "cap"),
        policy_version="6.0.1",
        effect_scope=node.effect_scope,
        workspace_snapshot_id=wm.target_snapshot.snapshot_id,
        risk_tier=S.RiskTier.LOW,
    )
    lineage = S.GoverningBudgetLineage(
        lineage_id=f"lineage-c0-{node_id}",
        workspace_id=ws_id,
        objective_budget_id="obj-b-1",
        consumed_digest=d1,
        reserved_digest=d1,
        retry_budget_ids=(),
        recovery_reservation_ids=(),
        verification_reservation_ids=(),
        model_spend_reservation_ids=(),
        revision=1,
    )
    st1 = S.replace(
        st0,
        objective=prog.objective,
        work_graph=prog.work_graph,
        target_snapshot=wm.target_snapshot,
        workspace_snapshot_id=wm.target_snapshot.snapshot_id,
        active_policy=pol,
        policy_version="6.0.1",
        policy_digest=pol_dig,
        event_sequence=5,
        event_head_hash=S.digest("sclass/event-head/v1", "evt-5"),
        governing_budget_lineages=S.FrozenMap.from_items(((lineage.lineage_id, lineage),)),
    )
    frontier = S.canonical_causal_frontier(st1, decision, lineage, S.RiskTier.LOW)
    st2 = S.replace(st1, causal_frontier=frontier)
    return st2, lineage


def test_provenance_sourced_and_blocked_paths(tmp_path: pathlib.Path) -> None:
    (tmp_path / "mod.py").write_text("def x(): return 42\n", encoding="utf-8")
    state, lineage = _make_canonical_state(tmp_path)

    sourced = resolve_state_binding_provenance(state, execution_generation=1, governing_budget_lineage_id=lineage.lineage_id)
    assert sourced.status == "SOURCED"
    assert sourced.reason_code == "OK"
    assert sourced.binding is not None
    assert sourced.binding_digest is not None
    assert sourced.binding_digest == S.state_binding_digest(sourced.binding)
    assert is_nonzero_canonical_digest(sourced.binding.target_snapshot_digest)
    assert is_nonzero_canonical_digest(sourced.binding.causal_frontier_digest)
    assert is_nonzero_canonical_digest(sourced.binding.event_head_hash)

    # Absent CausalFrontier MUST return BLOCKED (never fabricate zero or constant)
    no_cf = resolve_state_binding_provenance(S.replace(state, causal_frontier=None), governing_budget_lineage_id=lineage.lineage_id)
    assert no_cf.status == "BLOCKED"
    assert no_cf.binding is None
    assert no_cf.reason_code == "MISSING_CANONICAL_CAUSAL_FRONTIER"

    # Absent objective MUST return BLOCKED
    no_obj = resolve_state_binding_provenance(S.replace(state, objective=None), governing_budget_lineage_id=lineage.lineage_id)
    assert no_obj.status == "BLOCKED"
    assert no_obj.reason_code == "MISSING_CANONICAL_OBJECTIVE"

    # Absent work_graph MUST return BLOCKED (also exercises governing_budget_lineage_id=None fallback paths)
    no_wg = resolve_state_binding_provenance(S.replace(state, work_graph=None), governing_budget_lineage_id=lineage.lineage_id)
    assert no_wg.status == "BLOCKED"
    assert no_wg.reason_code == "MISSING_CANONICAL_WORKGRAPH"

    no_wg_no_lin = resolve_state_binding_provenance(
        S.replace(state, work_graph=None, governing_budget_lineages=S.FrozenMap.from_items(())),
        governing_budget_lineage_id=None,
    )
    assert no_wg_no_lin.status == "BLOCKED" and "governing_budget_lineage_id" in no_wg_no_lin.missing_fields

    no_wg_with_empty_gov = resolve_state_binding_provenance(
        S.replace(state, work_graph=None),
        governing_budget_lineage_id=None,
    )
    assert no_wg_with_empty_gov.status == "BLOCKED" and "workgraph_revision" in no_wg_with_empty_gov.missing_fields

    # Genesis SQLite store without canonical events MUST return BLOCKED
    db_file = tmp_path / "empty_c0.sqlite"
    store = SQLiteEventStore(str(db_file))
    store.close()
    from_db = load_state_binding_provenance(str(db_file), "ws-c0")
    assert from_db.status == "BLOCKED"
    assert "objective_revision" in from_db.missing_fields


def test_zero_digest_production_sites_eliminated(tmp_path: pathlib.Path) -> None:
    (tmp_path / "app.py").write_text("def run(): return 1\n", encoding="utf-8")
    wm = EngineeringWorldModelBuilder.build(tmp_path, workspace_id="ws-z")
    prog = IntentCompiler().compile("implement feature", wm)

    plat_fp = prog.objective.revisions[0].snapshot.platform_fingerprint
    assert is_nonzero_canonical_digest(plat_fp)

    st = S.genesis_engineering_state("ws-z")
    node = prog.work_graph._nodes[prog.work_graph._graph.nodes[0]]
    pkg = ContextCompiler.compile_context(node, st, wm)
    assert is_nonzero_canonical_digest(pkg.redaction.report_digest)

    priv = Ed25519PrivateKey.generate()
    plane = TestMultiEngineVerificationPlane(priv, "k1", "root")
    plane.register_engine(_StubVerifierEngine())
    vplan = prog.verification_plans[0]
    contract = prog.acceptance_contracts[0]
    receipt = plane.verify_step(tmp_path, vplan.steps[0], prog.obligations[0], wm.target_snapshot)
    assert is_nonzero_canonical_digest(receipt.payload.policy_digest)

    st_ready = S.replace(st, objective=prog.objective, target_snapshot=wm.target_snapshot)
    closure = plane.create_evidence_closure(prog.obligations[0], (receipt,), st_ready, vplan, contract)
    assert is_nonzero_canonical_digest(closure.verifier_config_digest)

    js_resp = jsa.handle_request_text('{"protocol_version":"1.0"}')
    assert len(js_resp["input_digest"]) == 64
    assert js_resp["input_digest"] != "0" * 64


def test_c0_provenance_map_script_passes() -> None:
    ok, summary = verify_provenance_map(print_rows=False)
    assert ok is True, summary["failures"]
    assert summary["total_rows"] == 30
    assert summary["counts"] == {
        "StateBinding": 11,
        "CausalFrontier": 13,
        "EventLineage": 3,
        "MCPSQLiteLineage": 3,
    }


def test_provenance_c3_survivor_killers(tmp_path: pathlib.Path) -> None:
    """Assert frozen StateBindingProvenance, lineage resolution fallbacks, missing_fields tuples, and execution_generation checks."""
    from dataclasses import FrozenInstanceError
    from sclass.guidance.provenance import StateBindingProvenance

    state, lineage = _make_canonical_state(tmp_path)
    p_blocked = resolve_state_binding_provenance(None)
    assert p_blocked.status == "BLOCKED" and p_blocked.missing_fields == ("engineering_state",)
    with pytest.raises(FrozenInstanceError):
        p_blocked.status = "SOURCED"  # type: ignore[misc]

    p_bad_gen = resolve_state_binding_provenance(state, execution_generation=0, governing_budget_lineage_id=lineage.lineage_id)
    assert p_bad_gen.status == "BLOCKED" and p_bad_gen.missing_fields == ("execution_generation",)
    assert p_bad_gen.detail == "execution_generation must be positive int, got 0"

    # Single-key governing_budget_lineages resolved unambiguously without explicit_lineage_id
    p_single_lin = resolve_state_binding_provenance(state)
    assert p_single_lin.status == "SOURCED" and p_single_lin.binding.governing_budget_lineage_id == lineage.lineage_id

    # Multi-key ambiguous governing_budget_lineages falls back cleanly to work_graph node lineage_id or None
    multi_lin = S.FrozenMap.from_items((("lin-1", lineage), ("lin-2", lineage)))
    p_multi_wg = resolve_state_binding_provenance(S.replace(state, governing_budget_lineages=multi_lin))
    assert p_multi_wg.status == "SOURCED"

    # Non-existent snapshot + event_head missing_fields exact list
    st_no_snap = S.replace(state, workspace_snapshot_id="", event_head_hash=None)  # type: ignore[arg-type]
    p_miss_fields = resolve_state_binding_provenance(st_no_snap, governing_budget_lineage_id=lineage.lineage_id)
    assert p_miss_fields.status == "BLOCKED"
    assert "workspace_snapshot_id" in p_miss_fields.missing_fields
    assert "event_head_hash" in p_miss_fields.missing_fields
    assert "missing or unverified fields:" in p_miss_fields.detail

    # DB error -> missing_fields exact tuple & STORE_UNAVAILABLE detail
    p_db_err = load_state_binding_provenance(str(tmp_path), "ws-err")
    assert p_db_err.status == "BLOCKED" and p_db_err.missing_fields == ("sqlite_store",)
    assert "Failed to open authoritative SQLiteEventStore:" in p_db_err.detail
