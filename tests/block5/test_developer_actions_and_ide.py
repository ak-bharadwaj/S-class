"""Tests for WI-123 Developer Actions (ControlPlane), Notifications, IDE Fallback Matrix & T6 BLOCKED."""
from __future__ import annotations

import dataclasses
import json
import pathlib
import sys
import time

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
for _p in (REPO_ROOT, REPO_ROOT / "src", REPO_ROOT / "10-CONFORMANCE", REPO_ROOT / "20-RUNTIME"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import sclass_semantics_v6_0_1 as S  # noqa: E402
from sclass_runtime_v6_0_1 import (  # noqa: E402
    SClassControlPlane,
    SQLiteEventStore,
    command_signature_message,
)
from sclass.guidance.developer_actions import (  # noqa: E402
    DeveloperActionService,
    IDEFallbackMatrix,
    IDEHostCapabilityDeclaration,
    NotificationProjector,
    PrincipalDirectory,
    PrincipalRecord,
)
from sclass.product.gate import GateOutput, GateState  # noqa: E402
from sclass.qualification.adapter_registry import load_qualified_adapters  # noqa: E402
from tests.helpers.qualification_helpers import test_only_registry_authority  # noqa: E402


def _register_ed25519_key(cp: SClassControlPlane, *, trust_root: str, key_id: str) -> Ed25519PrivateKey:
    priv = Ed25519PrivateKey.generate()
    pub = priv.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    cp.keys.add_root(trust_root)
    cp.keys.register(key_id, trust_root, pub)
    return priv


def _sign_cmd(cmd: S.Command, priv: Ed25519PrivateKey, *, key_id: str, trust_root: str) -> S.Command:
    msg = command_signature_message(cmd)
    sig = S.SignatureBlock("ed25519", key_id, trust_root, "c1", priv.sign(msg))
    return S.replace(cmd, actor_signature=sig)


def _commit_for_event(
    ev: S.CanonicalEvent,
    previous: S.EngineeringState,
    derived: S.EngineeringState,
    commit_id: str,
    now: S.UtcInstant,
) -> S.CommitRecord:
    sd = S.engineering_state_digest(derived)
    provisional = S.CommitRecord(
        commit_id,
        previous.workspace_id,
        (ev.event_id, f"state:{previous.workspace_id}"),
        (ev.event_hash, sd),
        ("event", "state"),
        previous.event_head_hash,
        ev.event_hash,
        derived.state_revision,
        ev.event_sequence,
        ev.event_sequence,
        S.COMMIT_SCHEMA_VERSION,
        S.Digest("sha256:" + "0" * 64),
        S.CommitState.COMMITTED,
        now.epoch_ns,
        now.epoch_ns,
        sd,
    )
    return S.replace(provisional, commit_digest=S.commit_record_digest(provisional))


def _sign_artifact(obj: object, domain: str, priv: Ed25519PrivateKey, *, key_id: str, trust_root: str) -> S.SignatureBlock:
    fields_without_sig = tuple(getattr(obj, f.name) for f in dataclasses.fields(type(obj)) if f.name != "signature")
    msg = S.signature_preimage(domain, fields_without_sig)
    return S.SignatureBlock("ed25519", key_id, trust_root, "c1", priv.sign(msg))


def _append_genesis_seed(store: SQLiteEventStore, ws_id: str, *, approver_id: str) -> S.UtcInstant:
    now_ns = time.time_ns()
    ts_issue = S.UtcInstant(now_ns)
    d1 = S.digest("sclass/wi123-seed/v1", ws_id)
    target_snap = S.TargetSnapshot(
        snapshot_id="snap-dev-1",
        workspace_id=ws_id,
        repository_identity_digest=d1,
        workspace_state_digest=d1,
        dependency_lock_digest=None,
        generated_state_digest=None,
        untracked_manifest_digest=d1,
        environment_digest=d1,
        toolchain_digest=d1,
        external_state_reference_digests=(),
        dependency_digests=S.FrozenMap.from_items(),
        target_policy_version="6.0.1",
        created_at=ts_issue,
    )
    es = S.EngineeringSnapshot(
        "es-dev-1",
        1,
        d1,
        S.ContentManifestState(d1, 1),
        "wm-dev-1",
        "6.0.1",
        "sclass-classifier-v1",
        "6.0.1",
        "python-3.13",
        d1,
    )
    si = S.StructuredIntent(1, "verify developer action plane", ("a.py",), (), ("a.py",), ("pass",))
    obj_rev = S.ObjectiveRevision("rev-dev-1", 1, si, (), (), (), es, None)
    obj = S.CanonicalObjective("obj-dev-1", ws_id, (obj_rev,))

    z_budget = S.ResourceBudget(10, 1024, 1000, 60000, 100000, 64, 100, 1000, 10, 1000, 10)
    indep = S.IndependenceProfile(
        S.IndependenceLevel.NONE,
        S.IndependenceLevel.NONE,
        S.IndependenceLevel.NONE,
        S.IndependenceLevel.NONE,
        S.IndependenceLevel.NONE,
    )
    ctrl_prof = S.ControlProfile(S.AuthorizationMode.AUTO, S.IsolationLevel.PROCESS, (), indep, 3, True)
    profiles = S.FrozenMap.from_items(((t, ctrl_prof) for t in S.RiskTier))
    waiver_rules = S.WaiverRules((approver_id,), 10**9, False)
    pol = S.Policy(
        "pol-dev-1",
        "6.0.1",
        S.RiskMapping("rm-1", (), profiles),
        S.AuthorizationRules(60000, 60000, ("worker",), False, ()),
        S.EvidenceRules((), False, 1024),
        S.RetryRules(3, 1),
        S.BudgetRules(z_budget, 5000),
        S.ProviderEgressPolicy((), S.DataClassification.SECRET, (), False, True),
        S.ReleaseRules(("test",), (), True, 1000),
        waiver_rules,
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
    contract = S.AcceptanceContract(
        contract_id="ctr-1",
        obligation_id="obl-1",
        revision=1,
        required_evidence=(
            S.RequiredEvidence("perf-bench", S.EvidenceKind.PERFORMANCE, "bench-v1", indep, (), True, 1),
        ),
        composition=S.EvidenceComposition(S.CompositionMode.ALL_OF, 0),
        waiver_rules=waiver_rules,
        authored_by=S.Authority.USER,
    )
    obligation = S.Obligation(
        obligation_id="obl-1",
        objective_id="obj-dev-1",
        revision=1,
        description="Benchmark latency check",
        kind=S.ObligationKind.PERFORMANCE,
        risk_tier=S.RiskTier.MODERATE,
        status=S.ObligationStatus.PENDING,
        depends_on=frozenset(),
        acceptance_contract_id="ctr-1",
        satisfied_by=None,
    )
    sys_actor = S.ActorIdentity("system", S.ActorKind.SYSTEM, None)

    seed_items = [
        (S.EventType.OBJECTIVE_CREATED, "obj-dev-1", S.FrozenMap.from_items((("objective", obj),))),
        (S.EventType.POLICY_ACTIVATED, "pol-dev-1", S.FrozenMap.from_items((("policy", pol), ("policy_digest", pol_dig)))),
        (S.EventType.WORKSPACE_ROLLED_BACK, "snap-dev-1", S.FrozenMap.from_items((("target_snapshot", target_snap),))),
        (S.EventType.ACCEPTANCE_CONTRACT_REVISED, "ctr-1", S.FrozenMap.from_items((("acceptance_contract", contract), ("contract_id", "ctr-1")))),
        (S.EventType.OBLIGATION_CREATED, "obl-1", S.FrozenMap.from_items((("obligation", obligation), ("obligation_id", "obl-1")))),
    ]
    st = store._load_canonical_state(ws_id)
    for idx, (ev_type, agg_id, payload) in enumerate(seed_items, start=1):
        ev = S.CanonicalEvent.create(
            f"evt-seed-{idx}",
            f"commit-seed-{idx}",
            ws_id,
            idx,
            ev_type,
            S.EVENT_SCHEMA_VERSION,
            agg_id,
            sys_actor,
            "seed-causation",
            "seed-correlation",
            payload,
            st.event_head_hash,
            "6.0.1",
            S.REDUCER_VERSION,
            ts_issue,
        )
        derived = S.REFERENCE_REDUCER.reduce(st, ev)
        commit = _commit_for_event(ev, st, derived, f"commit-seed-{idx}", ts_issue)
        store.append_batch_in_transaction((ev,), commit, st.event_head_hash)
        st = derived
    return ts_issue


def test_wi123_all_four_developer_actions_via_control_plane_and_agent_rejected(tmp_path: pathlib.Path) -> None:
    """approve, waive, escalate, reject route strictly via ControlPlane + verify replay-from-genesis."""
    ws_id = "ws-dev-actions"
    db_path = tmp_path / "dev_actions.sqlite"
    store = SQLiteEventStore(str(db_path))
    cp = SClassControlPlane(store)
    reg_auth = test_only_registry_authority()

    try:
        human_priv = _register_ed25519_key(cp, trust_root="root-human", key_id="key-human-1")
        agent_priv = _register_ed25519_key(cp, trust_root="root-agent", key_id="key-agent-1")
        ts_seed = _append_genesis_seed(store, ws_id, approver_id="human-approver-1")

        pdir = PrincipalDirectory(
            (
                PrincipalRecord("human-approver-1", S.ActorKind.HUMAN, "human-approver-1", "key-human-1", is_agent=False),
            )
        )
        svc = DeveloperActionService(cp, pdir)
        human_actor = S.ActorIdentity("human-approver-1", S.ActorKind.HUMAN, None)
        agent_actor = S.ActorIdentity("agent-worker-1", S.ActorKind.WORKER, "exec-agent-1")

        # 1. approve (APPROVAL_RECORDED) - Agent rejected BEFORE ControlPlane, Human succeeds
        st_cur = store._load_canonical_state(ws_id)
        base_sig = S.SignatureBlock("ed25519", "key-human-1", "root-human", "c1", b"\x00" * 64)
        app_unsigned = S.ApprovalRecord(
            "app-1",
            S.ApprovalKind.DUAL_AUTHORIZATION,
            "human-approver-1",
            "APPROVER",
            ws_id,
            S.target_snapshot_digest(st_cur.target_snapshot),
            "6.0.1",
            S.digest("sclass/approval-scope/v1", "scope-1"),
            ts_seed,
            S.UtcInstant(ts_seed.epoch_ns + 600_000_000_000),
            base_sig,
        )
        app_sig = _sign_artifact(app_unsigned, "sclass/approval-signed-payload/v1", human_priv, key_id="key-human-1", trust_root="root-human")
        app_rec = S.replace(app_unsigned, signature=app_sig)
        app_set = S.ApprovalSet(
            "aset-1",
            S.ApprovalKind.DUAL_AUTHORIZATION,
            ws_id,
            app_rec.target_digest,
            "6.0.1",
            app_rec.scope_digest,
            1,
            (app_rec,),
            "human-requester-1",
        )
        app_ver = S.SignatureVerificationRecord(
            "app-1",
            S.approval_signed_payload_digest(app_rec),
            S.signature_block_digest(app_sig),
            "key-human-1",
            S.SignatureVerificationResult.VALID,
            ts_seed,
        )
        app_payload = S.FrozenMap.from_items((
            ("approval_id", "app-1"),
            ("approval_record", app_rec),
            ("approval_set", app_set),
            ("signature_verification", app_ver),
        ))

        cmd_agent_app = _sign_cmd(
            S.Command(
                command_id="cmd-agent-app",
                workspace_id=ws_id,
                actor=agent_actor,
                event_type=S.EventType.APPROVAL_RECORDED,
                payload=app_payload,
                expected_head=st_cur.event_head_hash,
                actor_signature=None,
                aggregate_id="app-1",
            ),
            agent_priv,
            key_id="key-agent-1",
            trust_root="root-agent",
        )
        out_agent_app = svc.approve(principal_id="agent-worker-1", command=cmd_agent_app, registry_authority=reg_auth)
        assert out_agent_app.authorized is False
        assert out_agent_app.reason_code == "NOT_AUTHORIZED"
        assert out_agent_app.event_head_sequence == st_cur.event_sequence
        assert out_agent_app.pd_ch7_013.state == GateState.MISSING

        # Forged actor signature on human principal rejected by ControlPlane (0 events appended)
        cmd_bad_sig = S.Command(
            command_id="cmd-bad-app",
            workspace_id=ws_id,
            actor=human_actor,
            event_type=S.EventType.APPROVAL_RECORDED,
            payload=app_payload,
            expected_head=st_cur.event_head_hash,
            actor_signature=S.SignatureBlock("ed25519", "key-human-1", "root-human", "c1", b"\x01" * 64),
            aggregate_id="app-1",
        )
        out_bad_sig = svc.approve(principal_id="human-approver-1", command=cmd_bad_sig, registry_authority=reg_auth)
        assert out_bad_sig.authorized is False
        assert out_bad_sig.reason_code == "CONTROL_PLANE_DENIED"
        assert store._load_canonical_state(ws_id).event_sequence == st_cur.event_sequence

        # Valid human approve -> APPLIED & replayed from genesis
        cmd_ok_app = _sign_cmd(
            S.Command(
                command_id="cmd-ok-app",
                workspace_id=ws_id,
                actor=human_actor,
                event_type=S.EventType.APPROVAL_RECORDED,
                payload=app_payload,
                expected_head=st_cur.event_head_hash,
                actor_signature=None,
                aggregate_id="app-1",
            ),
            human_priv,
            key_id="key-human-1",
            trust_root="root-human",
        )
        out_ok_app = svc.approve(principal_id="human-approver-1", command=cmd_ok_app, registry_authority=reg_auth)
        assert out_ok_app.authorized is True
        assert out_ok_app.replay_verified is True
        assert out_ok_app.event_head_sequence == st_cur.event_sequence + 1
        assert out_ok_app.pd_ch7_013.state == GateState.SATISFIED

        # 2. waive (TD-23 resolved via E-SM-1 + E-SEM-2) - agent rejected, human commits PENDING->WAIVED
        st_cur = store._load_canonical_state(ws_id)
        waiver_unsigned = S.AcceptedRiskWaiver(
            "waiver-1",
            "obl-1",
            (S.EvidenceKind.PERFORMANCE,),
            S.RequestedEffect((), (), (), S.FrozenMap.from_items(), (), (), S.ResourceBudget(0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0), None),
            "6.0.1",
            "rev-dev-1",
            ws_id,
            "human-approver-1",
            "aset-1",
            "Benchmark tolerance accepted",
            ts_seed,
            S.UtcInstant(ts_seed.epoch_ns + 500_000_000_000),
            base_sig,
        )
        waiver_sig = _sign_artifact(waiver_unsigned, "sclass/waiver-signed-payload/v1", human_priv, key_id="key-human-1", trust_root="root-human")
        waiver = S.replace(waiver_unsigned, signature=waiver_sig)
        waiver_ver = S.SignatureVerificationRecord(
            "waiver-1",
            S.waiver_signed_payload_digest(waiver),
            S.signature_block_digest(waiver_sig),
            "key-human-1",
            S.SignatureVerificationResult.VALID,
            ts_seed,
        )
        waiver_payload = S.FrozenMap.from_items((
            ("waiver_id", "waiver-1"),
            ("waiver", waiver),
            ("signature_verification", waiver_ver),
        ))
        cmd_agent_waive = _sign_cmd(
            S.Command(
                command_id="cmd-agent-waive",
                workspace_id=ws_id,
                actor=agent_actor,
                event_type=S.EventType.WAIVER_GRANTED,
                payload=waiver_payload,
                expected_head=st_cur.event_head_hash,
                actor_signature=None,
                aggregate_id="obl-1",
            ),
            agent_priv,
            key_id="key-agent-1",
            trust_root="root-agent",
        )
        out_agent_waive = svc.waive(principal_id="agent-worker-1", command=cmd_agent_waive, registry_authority=reg_auth)
        assert out_agent_waive.authorized is False
        assert out_agent_waive.reason_code == "NOT_AUTHORIZED"
        assert store._load_canonical_state(ws_id).event_sequence == st_cur.event_sequence

        cmd_ok_waive = _sign_cmd(
            S.Command(
                command_id="cmd-ok-waive",
                workspace_id=ws_id,
                actor=human_actor,
                event_type=S.EventType.WAIVER_GRANTED,
                payload=waiver_payload,
                expected_head=st_cur.event_head_hash,
                actor_signature=None,
                aggregate_id="obl-1",
            ),
            human_priv,
            key_id="key-human-1",
            trust_root="root-human",
        )
        out_waive = svc.waive(principal_id="human-approver-1", command=cmd_ok_waive, registry_authority=reg_auth)
        assert out_waive.authorized is True
        assert out_waive.replay_verified is True
        assert store._load_canonical_state(ws_id).event_sequence == st_cur.event_sequence + 1
        assert store._load_canonical_state(ws_id).obligations._obligations["obl-1"].status is S.ObligationStatus.WAIVED
        assert out_waive.pd_ch7_013.state == GateState.SATISFIED

        # 3. escalate (DECISION_CREATED)
        st_cur = store._load_canonical_state(ws_id)
        dec = S.Decision(
            "dec-esc-1",
            "Escalate architecture change to owner?",
            (S.DecisionOption("opt-hold", "Hold release", 10, 9000),),
            "opt-hold",
            "Requires owner sign-off",
            (),
            (),
            "6.0.1",
            "escalation",
            (),
            None,
            "human-approver-1",
        )
        cmd_esc = _sign_cmd(
            S.Command(
                command_id="cmd-ok-esc",
                workspace_id=ws_id,
                actor=human_actor,
                event_type=S.EventType.DECISION_CREATED,
                payload=S.FrozenMap.from_items((("decision", dec),)),
                expected_head=st_cur.event_head_hash,
                actor_signature=None,
                aggregate_id="dec-esc-1",
            ),
            human_priv,
            key_id="key-human-1",
            trust_root="root-human",
        )
        out_esc = svc.escalate(principal_id="human-approver-1", command=cmd_esc, registry_authority=reg_auth)
        assert out_esc.authorized is True
        assert out_esc.replay_verified is True
        assert out_esc.pd_ch7_013.state == GateState.SATISFIED

        # 4. reject (DECISION_OUTCOME_RECORDED with outcome_status="REJECTED")
        st_cur = store._load_canonical_state(ws_id)
        rej_out = S.DecisionOutcome("dec-esc-1", "REJECTED", 0, 0, ts_seed)
        cmd_rej = _sign_cmd(
            S.Command(
                command_id="cmd-ok-rej",
                workspace_id=ws_id,
                actor=human_actor,
                event_type=S.EventType.DECISION_OUTCOME_RECORDED,
                payload=S.FrozenMap.from_items((("outcome", rej_out),)),
                expected_head=st_cur.event_head_hash,
                actor_signature=None,
                aggregate_id="dec-esc-1",
            ),
            human_priv,
            key_id="key-human-1",
            trust_root="root-human",
        )
        out_rej = svc.reject(principal_id="human-approver-1", command=cmd_rej, registry_authority=reg_auth)
        assert out_rej.authorized is True
        assert out_rej.replay_verified is True
        assert out_rej.pd_ch7_013.state == GateState.SATISFIED
        committed = store.read(ws_id, 1, out_rej.event_head_sequence)
        assert any(
            e.event_type is S.EventType.DECISION_CREATED and e.payload["decision"].decision_id == "dec-esc-1"
            for e in committed
        )
        assert any(
            e.event_type is S.EventType.DECISION_OUTCOME_RECORDED and e.payload["outcome"].outcome_status == "REJECTED"
            for e in committed
        )
    finally:
        store.close()


def test_wi123_notifications_dedup_and_reject_model_implied_approval() -> None:
    """NotificationProjector builds deterministic deduped bytes from GateOutputs & rejects model messages."""
    reg_auth = test_only_registry_authority()
    g1 = GateOutput(state=GateState.SATISFIED, must_id="PD-CH7-016", detail="envelope ok")
    g2 = GateOutput(state=GateState.BLOCKED_ON_HUMAN, must_id="PD-CH3-003", detail="needs confirmation")
    projections = [
        ("PD-CH7-016", "ENV_OK", g1),
        ("PD-CH7-016", "ENV_OK", g1),  # duplicate tuple should deduplicate
        ("PD-CH3-003", "HUMAN_CONF", g2),
    ]
    b1, d1, v1 = NotificationProjector.project(
        projections,
        binding_digest="sha256:" + "1" * 64,
        model_text_source=False,
        implies_approval_on_model_message=False,
        registry_authority=reg_auth,
    )
    b2, d2, _v2 = NotificationProjector.project(
        list(reversed(projections)),
        binding_digest="sha256:" + "1" * 64,
        model_text_source=False,
        implies_approval_on_model_message=False,
        registry_authority=reg_auth,
    )
    assert v1.state == GateState.SATISFIED
    assert b1 == b2 and d1 == d2
    doc = json.loads(b1.decode("utf-8"))
    assert doc["dedup_count"] == 2

    # Model-authored text or implied approval fails closed
    bad_b, bad_d, bad_v = NotificationProjector.project(
        projections,
        binding_digest="sha256:" + "1" * 64,
        model_text_source=True,
        implies_approval_on_model_message=True,
        registry_authority=reg_auth,
    )
    assert bad_b is None and bad_d is None
    assert bad_v.state == GateState.MISSING


def test_wi123_ide_fallback_matrix_all_6_cells_plus_t6_blocked_record() -> None:
    """All E0/E1/E2 x qualified/unqualified cells behave fail-closed; T6 MCP SDK stays honestly BLOCKED."""
    reg_auth = test_only_registry_authority()
    expected_modes = {
        "E0": ("ADVISORY_READ_ONLY", False, False),
        "E1": ("GUARDED_PATCH_VALIDATION", False, False),
        "E2": ("QUALIFIED_HOST_ENFORCED", True, True),
    }
    for tier, (mode, intercept, claims) in expected_modes.items():
        q = IDEFallbackMatrix.resolve(
            IDEHostCapabilityDeclaration("vscode", "1.95", tier, host_qualified=True),
            registry_authority=reg_auth,
        )
        assert q.verdict.state == GateState.SATISFIED
        assert q.verification_status == "QUALIFIED_HOST"
        assert q.effective_mode == mode
        assert q.can_intercept_writes is intercept
        assert q.claims_host_prevention is claims

        u = IDEFallbackMatrix.resolve(
            IDEHostCapabilityDeclaration("unknown-ide", "0.1", tier, host_qualified=False),
            registry_authority=reg_auth,
        )
        assert u.verdict.state == GateState.MISSING
        assert u.verification_status == "UNVERIFIED"
        assert u.effective_mode == "ADVISORY_READ_ONLY"
        assert u.can_intercept_writes is False
        assert u.claims_host_prevention is False

    # T6 / N6 honest UNVERIFIED advisory qualification verification
    t6_rec = json.loads((REPO_ROOT / "product/qualification/records/mcp_sdk.json").read_text(encoding="utf-8"))
    assert t6_rec["qualification_status"] == "UNVERIFIED"
    assert t6_rec["test_ci_evidence"] == "UNVERIFIED"
    assert t6_rec["reviewer_reference"] == "UNVERIFIED"
    assert t6_rec["_header"]["reviewer_reference"] == ""
    assert t6_rec["_header"]["candidate_lock"]["referenced_in_ci_or_repo_locks"] is False
    assert load_qualified_adapters() == {}


def test_td22_reducer_does_not_materialize_decisions(tmp_path: pathlib.Path) -> None:
    """Gap guard (TD-22): DECISION_CREATED/OUTCOME commit to store & replay cleanly, but state.decisions stays empty."""
    # TD-22 frozen reducer defect (10-CONFORMANCE/sclass_semantics_v6_0_1.py:3392-3409 omits DECISION_CREATED /
    # DECISION_OUTCOME_RECORDED from object_fields): Block 6 owner-merged erratum must flip these state assertions.
    ws_id = "ws-td22"
    store = SQLiteEventStore(str(tmp_path / "td22.sqlite"))
    cp = SClassControlPlane(store)
    try:
        human_priv = _register_ed25519_key(cp, trust_root="root-td22", key_id="key-td22")
        ts = S.UtcInstant(time.time_ns())
        actor = S.ActorIdentity("human-td22", S.ActorKind.HUMAN, None)
        dec = S.Decision(
            "dec-td22-1",
            "Materialize decision in canonical state?",
            (S.DecisionOption("opt-a", "Option A", 10, 9000),),
            "opt-a",
            "Human rationale",
            (),
            (),
            "6.0.1",
            "scope",
            (),
            None,
            "human-td22",
        )
        cmd1 = _sign_cmd(
            S.Command(
                command_id="cmd-td22-dec",
                workspace_id=ws_id,
                actor=actor,
                event_type=S.EventType.DECISION_CREATED,
                payload=S.FrozenMap.from_items((("decision", dec),)),
                expected_head=S.GENESIS_EVENT_HASH,
                actor_signature=None,
                aggregate_id="dec-td22-1",
            ),
            human_priv,
            key_id="key-td22",
            trust_root="root-td22",
        )
        r1 = cp.submit(cmd1)
        assert r1.disposition.name == "APPLIED"

        out = S.DecisionOutcome("dec-td22-1", "APPROVED", 10, 9000, ts)
        cmd2 = _sign_cmd(
            S.Command(
                command_id="cmd-td22-out",
                workspace_id=ws_id,
                actor=actor,
                event_type=S.EventType.DECISION_OUTCOME_RECORDED,
                payload=S.FrozenMap.from_items((("outcome", out),)),
                expected_head=store._load_canonical_state(ws_id).event_head_hash,
                actor_signature=None,
                aggregate_id="dec-td22-1",
            ),
            human_priv,
            key_id="key-td22",
            trust_root="root-td22",
        )
        r2 = cp.submit(cmd2)
        assert r2.disposition.name == "APPLIED"

        assert store.verify_chain(ws_id, 1, 2) is S.ChainStatus.VALID
        events = store.read(ws_id, 1, 2)
        assert len(events) == 2
        assert events[0].event_type is S.EventType.DECISION_CREATED
        assert events[1].event_type is S.EventType.DECISION_OUTCOME_RECORDED

        replayed = store.replay(ws_id)
        # TD-22 resolved via E-SEM-2: reducer now materializes decisions & decision_outcomes
        assert len(replayed.decisions) == 1
        assert len(replayed.decision_outcomes) == 1
        assert replayed.decisions["dec-td22-1"] == dec
        assert replayed.decision_outcomes["dec-td22-1"] == out
    finally:
        store.close()


def test_td23_waived_transition_missing(tmp_path: pathlib.Path) -> None:
    """Gap verification (TD-23 resolved via E-SM-1/E-SEM-2): ObligationStatus permits WAIVED from the 6 allowed states."""
    obl_machine = S.STATE_MACHINE_SOURCE["machines"]["ObligationStatus"]
    allowed_sources = {"PENDING", "READY", "BLOCKED", "FAILED", "REPAIR_REQUIRED", "STALE"}
    excluded_sources = {"IN_PROGRESS", "SATISFIED", "CANCELLED", "SUPERSEDED", "WAIVED"}
    for src in allowed_sources:
        assert "WAIVED" in obl_machine[src]
    for src in excluded_sources:
        assert "WAIVED" not in obl_machine[src]

    ws_id = "ws-td23"
    store = SQLiteEventStore(str(tmp_path / "td23.sqlite"))
    cp = SClassControlPlane(store)
    try:
        human_priv = _register_ed25519_key(cp, trust_root="root-td23", key_id="key-td23")
        ts_seed = _append_genesis_seed(store, ws_id, approver_id="human-td23")
        svc = DeveloperActionService(
            cp,
            PrincipalDirectory((PrincipalRecord("human-td23", S.ActorKind.HUMAN, "human-td23", "key-td23", is_agent=False),)),
        )
        st_cur = store._load_canonical_state(ws_id)
        base_sig = S.SignatureBlock("ed25519", "key-td23", "root-td23", "c1", b"\x00" * 64)
        waiver_unsigned = S.AcceptedRiskWaiver(
            "waiver-td23",
            "obl-1",
            (S.EvidenceKind.PERFORMANCE,),
            S.RequestedEffect((), (), (), S.FrozenMap.from_items(), (), (), S.ResourceBudget(0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0), None),
            "6.0.1",
            "rev-dev-1",
            ws_id,
            "human-td23",
            "aset-1",
            "TD-23 gap guard",
            ts_seed,
            S.UtcInstant(ts_seed.epoch_ns + 500_000_000_000),
            base_sig,
        )
        waiver_sig = _sign_artifact(waiver_unsigned, "sclass/waiver-signed-payload/v1", human_priv, key_id="key-td23", trust_root="root-td23")
        waiver = S.replace(waiver_unsigned, signature=waiver_sig)
        waiver_ver = S.SignatureVerificationRecord(
            "waiver-td23",
            S.waiver_signed_payload_digest(waiver),
            S.signature_block_digest(waiver_sig),
            "key-td23",
            S.SignatureVerificationResult.VALID,
            ts_seed,
        )
        cmd = _sign_cmd(
            S.Command(
                command_id="cmd-td23-waive",
                workspace_id=ws_id,
                actor=S.ActorIdentity("human-td23", S.ActorKind.HUMAN, None),
                event_type=S.EventType.WAIVER_GRANTED,
                payload=S.FrozenMap.from_items((("waiver_id", "waiver-td23"), ("waiver", waiver), ("signature_verification", waiver_ver))),
                expected_head=st_cur.event_head_hash,
                actor_signature=None,
                aggregate_id="obl-1",
            ),
            human_priv,
            key_id="key-td23",
            trust_root="root-td23",
        )
        out = svc.waive(principal_id="human-td23", command=cmd)
        assert out.authorized is True
        assert out.replay_verified is True
        reloaded = store._load_canonical_state(ws_id)
        assert reloaded.event_sequence == st_cur.event_sequence + 1
        assert reloaded.obligations._obligations["obl-1"].status is S.ObligationStatus.WAIVED
    finally:
        store.close()


def test_developer_actions_notifications_and_ide_c11_validation_branches(tmp_path: pathlib.Path) -> None:
    """Cover PrincipalDirectory, reject/escalate validation, DENIED without authority, NotificationProjector, and IDE tiers."""
    auth = test_only_registry_authority()
    with pytest.raises(ValueError, match="non-empty"):
        PrincipalDirectory((PrincipalRecord("", S.ActorKind.HUMAN, "h", "k", is_agent=False),))

    pdir = PrincipalDirectory((
        PrincipalRecord("human-ok", S.ActorKind.HUMAN, "h", "key-expected", is_agent=False),
        PrincipalRecord("pseudo-human", S.ActorKind.HUMAN, "h", "key-ph", is_agent=True),
    ))
    h_actor = S.ActorIdentity("human-ok", S.ActorKind.HUMAN, None)
    assert pdir.is_authorized_non_agent("unknown-id", h_actor)[0] is False
    assert pdir.is_authorized_non_agent("pseudo-human", S.ActorIdentity("pseudo-human", S.ActorKind.HUMAN, None))[0] is False
    assert pdir.is_authorized_non_agent("human-ok", S.ActorIdentity("other-actor", S.ActorKind.HUMAN, None))[0] is False
    assert pdir.is_authorized_non_agent("human-ok", h_actor, signature_key_id="wrong-key")[0] is False

    ws_id = "ws-dev-c11"
    store = SQLiteEventStore(str(tmp_path / "dev_c11.sqlite"))
    cp = SClassControlPlane(store)
    try:
        human_priv = _register_ed25519_key(cp, trust_root="root-c11", key_id="key-expected")
        _append_genesis_seed(store, ws_id, approver_id="human-ok")
        svc = DeveloperActionService(cp, pdir)
        st_cur = store._load_canonical_state(ws_id)

        # Wrong event type on escalate (with and without registry_authority)
        wrong_ev_cmd = _sign_cmd(
            S.Command(
                command_id="cmd-wrong-ev",
                workspace_id=ws_id,
                actor=h_actor,
                event_type=S.EventType.APPROVAL_RECORDED,
                payload=S.FrozenMap.from_items(),
                expected_head=st_cur.event_head_hash,
                actor_signature=None,
                aggregate_id="dec-1",
            ),
            human_priv,
            key_id="key-expected",
            trust_root="root-c11",
        )
        out_wev = svc.escalate(principal_id="human-ok", command=wrong_ev_cmd, registry_authority=auth)
        assert not out_wev.authorized and out_wev.reason_code == "INVALID_ACTION_EVENT_TYPE"
        assert svc.escalate(principal_id="human-ok", command=wrong_ev_cmd, registry_authority=None).pd_ch7_013 is None

        # Missing/wrong DecisionOutcome in reject (with registry_authority)
        bad_rej_cmd = _sign_cmd(
            S.Command(
                command_id="cmd-bad-rej",
                workspace_id=ws_id,
                actor=h_actor,
                event_type=S.EventType.DECISION_OUTCOME_RECORDED,
                payload=S.FrozenMap.from_items(),
                expected_head=st_cur.event_head_hash,
                actor_signature=None,
                aggregate_id="dec-1",
            ),
            human_priv,
            key_id="key-expected",
            trust_root="root-c11",
        )
        out_brej = svc.reject(principal_id="human-ok", command=bad_rej_cmd, registry_authority=auth)
        assert not out_brej.authorized and out_brej.reason_code == "INVALID_REJECTION_OUTCOME"
        assert svc.reject(principal_id="human-ok", command=bad_rej_cmd, registry_authority=None).pd_ch7_013 is None

        # Forged signature with registry_authority=None triggers CONTROL_PLANE_DENIED with pd_ch7_013=None (L208)
        forged_cmd = S.Command(
            command_id="cmd-forged-noauth",
            workspace_id=ws_id,
            actor=h_actor,
            event_type=S.EventType.DECISION_CREATED,
            payload=S.FrozenMap.from_items(),
            expected_head=st_cur.event_head_hash,
            actor_signature=S.SignatureBlock("ed25519", "key-expected", "root-c11", "c1", b"\x03" * 64),
            aggregate_id="dec-forged",
        )
        out_forged = svc.escalate(principal_id="human-ok", command=forged_cmd, registry_authority=None)
        assert not out_forged.authorized and out_forged.reason_code == "CONTROL_PLANE_DENIED"
        assert out_forged.pd_ch7_013 is None

        # Properly signed DECISION_CREATED with incomplete payload triggers reducer/store ValueError caught cleanly
        bad_cp_cmd = _sign_cmd(
            S.Command(
                command_id="cmd-bad-payload-cp",
                workspace_id=ws_id,
                actor=h_actor,
                event_type=S.EventType.DECISION_CREATED,
                payload=S.FrozenMap.from_items(),
                expected_head=st_cur.event_head_hash,
                actor_signature=None,
                aggregate_id="dec-empty-payload",
            ),
            human_priv,
            key_id="key-expected",
            trust_root="root-c11",
        )
        out_cp_err = svc.escalate(principal_id="human-ok", command=bad_cp_cmd, registry_authority=auth)
        assert not out_cp_err.authorized and out_cp_err.reason_code in ("FROZEN_REDUCER_REJECTED", "CONTROL_PLANE_DENIED")
        assert svc.escalate(principal_id="human-ok", command=bad_cp_cmd, registry_authority=None).pd_ch7_013 is None
    finally:
        store.close()

    # NotificationProjector with non-GateOutput entry fails closed
    p_bytes, p_dig, p_verdict = NotificationProjector.project(
        [("PD-CH7-014", "c1", "not-a-gate-output")],  # type: ignore[list-item]
        binding_digest="sha256:" + "a" * 64,
        registry_authority=auth,
    )
    assert p_bytes is None and p_dig is None and p_verdict.state == GateState.MISSING

    # IDEFallbackMatrix invalid declared_tier when host_qualified=True -> INVALID_CAPABILITY_TIER fallback to E0
    ide_res = IDEFallbackMatrix.resolve(
        IDEHostCapabilityDeclaration("ide-x", "1.0", "E99", host_qualified=True),
        registry_authority=auth,
    )
    assert ide_res.verification_status == "UNVERIFIED"
    assert "INVALID_CAPABILITY_TIER" in ide_res.verdict.detail
    ide_noauth = IDEFallbackMatrix.resolve(
        IDEHostCapabilityDeclaration("ide-x", "1.0", "E1", host_qualified=True),
        registry_authority=None,  # type: ignore[arg-type]
    )
    assert ide_noauth.verification_status == "UNVERIFIED"

    # Batch 13 C3 survivor killers for developer_actions.py:
    from dataclasses import FrozenInstanceError
    from sclass.guidance.developer_actions import IDE_FALLBACK_MATRIX_SPEC

    assert IDE_FALLBACK_MATRIX_SPEC["E0"]["supported_actions"] == ("next_step", "status", "guidance.read")
    assert len(IDE_FALLBACK_MATRIX_SPEC["E1"]["supported_actions"]) == 7 and "session_open" in IDE_FALLBACK_MATRIX_SPEC["E1"]["supported_actions"]
    assert IDE_FALLBACK_MATRIX_SPEC["E2"]["supported_actions"][-1] == "host.write_gate"

    # PrincipalDirectory.is_authorized_non_agent exact messages & early returns with registered principals
    assert pdir.is_authorized_non_agent("agent-x", S.ActorIdentity("agent-x", S.ActorKind.WORKER, "e")) == (
        False,
        "Principal 'agent-x' has forbidden actor kind WORKER",
    )
    assert pdir.is_authorized_non_agent("bot-x", h_actor) == (False, "Principal 'bot-x' uses agent-reserved identity")
    assert pdir.is_authorized_non_agent("unknown-id", h_actor) == (False, "Principal 'unknown-id' is not registered in PrincipalDirectory")
    assert pdir.is_authorized_non_agent("pseudo-human", S.ActorIdentity("pseudo-human", S.ActorKind.HUMAN, None)) == (
        False,
        "Principal 'pseudo-human' is marked as agent/non-human",
    )
    assert pdir.is_authorized_non_agent("human-ok", S.ActorIdentity("other-actor", S.ActorKind.HUMAN, None)) == (
        False,
        "Actor identity mismatch for principal 'human-ok'",
    )
    assert pdir.is_authorized_non_agent("human-ok", h_actor, signature_key_id="wrong-key") == (
        False,
        "Signing key_id mismatch for principal 'human-ok'",
    )
    assert pdir.is_authorized_non_agent("human-ok", h_actor, signature_key_id="key-expected") == (True, "OK")

    # Frozen dataclasses + NotificationProjector full payload schema & empty list edge
    decl = IDEHostCapabilityDeclaration("ide-z", "2.0", "E2", host_qualified=True)
    with pytest.raises(FrozenInstanceError):
        decl.declared_tier = "E0"  # type: ignore[misc]
    pr_ex = PrincipalRecord("human-ok", S.ActorKind.HUMAN, "h", "key-expected", is_agent=False)
    with pytest.raises(FrozenInstanceError):
        pr_ex.is_agent = True  # type: ignore[misc]
    res_ex = IDEFallbackMatrix.resolve(decl, registry_authority=auth)
    with pytest.raises(FrozenInstanceError):
        res_ex.effective_mode = "X"  # type: ignore[misc]

    g_sat = GateOutput(GateState.SATISFIED, must_id="PD-CH7-016", detail="all good")
    pb_ok, pd_ok, pv_ok = NotificationProjector.project(
        [("PD-CH7-016", "CHK-1", g_sat), ("PD-CH7-016", "CHK-1", g_sat)],
        binding_digest="sha256:" + "a" * 64,
        registry_authority=auth,
    )
    assert pb_ok is not None and pd_ok is not None and pd_ok.startswith("sha256:") and pv_ok.state == GateState.SATISFIED
    pdoc = json.loads(pb_ok.decode("utf-8"))
    assert pdoc["schema"] == "sclass/notification-projection/v1"
    assert pdoc["binding_digest"] == "sha256:" + "a" * 64
    assert pdoc["notifications"] == [{"binding_digest": "sha256:" + "a" * 64, "check_id": "CHK-1", "detail": "all good", "must_id": "PD-CH7-016", "state": "SATISFIED"}]

    pb_emp, pd_emp, pv_emp = NotificationProjector.project([], binding_digest="sha256:" + "a" * 64, registry_authority=auth)
    assert pb_emp is None and pd_emp is None and pv_emp.state == GateState.MISSING and pv_emp.must_id == "PD-CH7-014"

    # IDE unqualified detail string + invalid declared tier
    ide_u = IDEFallbackMatrix.resolve(IDEHostCapabilityDeclaration("ide-z", "2.0", "E1", host_qualified=False), registry_authority=auth)
    assert "HOST_NOT_QUALIFIED: IDE host 'ide-z' is not qualified" in (ide_u.verdict.detail or "")
    ide_bad_t = IDEFallbackMatrix.resolve(IDEHostCapabilityDeclaration("ide-z", "2.0", "BAD", host_qualified=True), registry_authority=auth)
    assert ide_bad_t.verdict.detail.startswith("INVALID_CAPABILITY_TIER: declared_tier='BAD' must be E0, E1, or E2")
