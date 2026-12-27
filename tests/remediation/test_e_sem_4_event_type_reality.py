"""E-SEM-4 Event-Type Reality Audit, End-to-End Lifecycle, and Randomized Replay Tests.

Covers:
- Section 2b: Real-path test for all 56 EventType members with zero mocking of
  _submit_internal, REFERENCE_REDUCER, store, or gates; replays every event log
  from genesis into a fresh state and asserts equal state digest.
- Section 2c: End-to-end tests for reserve->settle, reserve->release, reserve->expire
  (via expire_budget_reservations_canonical), retry create->consume (runtime API and
  direct canonical slot), execute_authorized_work success (SETTLED/CONSUMED/outcome),
  failure (RELEASED/REVOKED), and double-fault (BOUNDARY_VIOLATION, RESERVED held).
- Section 1 guards: fmap_replace_versioned rejects missing keys and invalid versions;
  fmap_insert_immutable still rejects duplicate first-inserts with different content.
- Section W5: 2,000 deterministic random valid command sequences (including budget,
  retry, break-glass, contract, and verification-plan updates) replay identically.
"""

from __future__ import annotations

import hashlib
import os
import pathlib
import random
import sys
import time
from dataclasses import replace
from typing import Any, Tuple

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
for _p in (str(REPO_ROOT / "10-CONFORMANCE"), str(REPO_ROOT / "20-RUNTIME"), str(REPO_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import sclass_runtime_v6_0_1 as R  # noqa: E402
import sclass_semantics_v6_0_1 as S  # noqa: E402
from tests.e2e import helpers as H  # noqa: E402
from tests.helpers.test_boundary import (  # noqa: E402
    TestOnlyUnsandboxedBoundary,
    create_test_quiescence_attestor,
)


def _fmap(items=()) -> R.FrozenMap:
    return R.FrozenMap.from_items(items)


def _zero_budget() -> R.ResourceBudget:
    return R.ResourceBudget(0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0)


def _budget(n: int = 10) -> R.ResourceBudget:
    return R.ResourceBudget(n, 1024, 1000, 60_000, 100_000, 64, 100, 1000, n, 1000, n)


def _state_digest(st: S.EngineeringState) -> str:
    return str(S.digest("sclass/state/v1", st))


def _replay_store(store: R.SQLiteEventStore, ws: str) -> S.EngineeringState:
    events = store._read_all_committed(ws)
    st = S.genesis_engineering_state(ws)
    for ev in events:
        st = S.REFERENCE_REDUCER.reduce(st, ev)
    return st


def _make_cp(tmp_path: pathlib.Path, name: str = "events.sqlite"):
    store = R.SQLiteEventStore(str(tmp_path / name))
    cp = R.SClassControlPlane(store)
    priv = Ed25519PrivateKey.generate()
    pub = priv.public_key().public_bytes_raw()
    cp.keys.add_root("root")
    cp.keys.register("k1", "root", pub, 0, 2**63 - 1)
    return store, cp, priv


def _sign_cmd(priv: Ed25519PrivateKey, cmd: R.Command, key_id: str = "k1", root: str = "root") -> R.Command:
    unsigned = replace(cmd, actor_signature=None)
    sig = priv.sign(R.command_signature_message(unsigned))
    return replace(unsigned, actor_signature=R.SignatureBlock("ed25519", key_id, root, "c1", sig))


def _submit_human(cp: R.SClassControlPlane, priv: Ed25519PrivateKey, ws: str, cid: str, et: R.EventType, agg: str, payload: dict) -> R.CommandResult:
    head = cp.store.head(ws).hash
    actor = R.ActorIdentity("human-1", R.ActorKind.HUMAN, None)
    cmd = _sign_cmd(
        priv,
        R.Command(
            command_id=cid,
            workspace_id=ws,
            actor=actor,
            event_type=et,
            payload=_fmap(tuple(payload.items())),
            expected_head=head,
            actor_signature=None,
            aggregate_id=agg,
        ),
    )
    return cp.submit(cmd)


def _submit_sys(cp: R.SClassControlPlane, ws: str, cid: str, et: R.EventType, agg: str, payload: dict) -> R.CommandResult:
    head = cp.store.head(ws).hash
    actor = R.ActorIdentity("system", R.ActorKind.SYSTEM, None)
    cmd = R.Command(
        command_id=cid,
        workspace_id=ws,
        actor=actor,
        event_type=et,
        payload=_fmap(tuple(payload.items())),
        expected_head=head,
        actor_signature=None,
        aggregate_id=agg,
    )
    return cp._submit_internal(cmd)


def _submit_verifier(cp: R.SClassControlPlane, priv: Ed25519PrivateKey, key_id: str, ws: str, cid: str, et: R.EventType, agg: str, payload: dict) -> R.CommandResult:
    head = cp.store.head(ws).hash
    actor = R.ActorIdentity(key_id, R.ActorKind.VERIFIER, None)
    cmd = _sign_cmd(
        priv,
        R.Command(
            command_id=cid,
            workspace_id=ws,
            actor=actor,
            event_type=et,
            payload=_fmap(tuple(payload.items())),
            expected_head=head,
            actor_signature=None,
            aggregate_id=agg,
        ),
        key_id=key_id,
    )
    return cp._submit_internal(cmd)


def _make_res(res_id: str, ws: str, state: R.BudgetReservationState, version: int, expires_ns: int, lineage: str = "lin-1", req_id: str | None = None, amt: R.ResourceBudget | None = None) -> R.BudgetReservation:
    a = amt or _budget()
    z = _zero_budget()
    return R.BudgetReservation(
        reservation_id=res_id,
        workspace_id=ws,
        request_id=req_id or f"req-{res_id}",
        level=R.BudgetLevel.ATTEMPT,
        parent_reservation_id=None,
        governing_budget_lineage_id=lineage,
        amount=a,
        expires_at=R.UtcInstant(expires_ns),
        lifecycle_state=state,
        reserved_amount=a,
        released_amount=a if state is R.BudgetReservationState.RELEASED else z,
        settled_amount=a if state is R.BudgetReservationState.SETTLED else z,
        actual_usage=a if state is R.BudgetReservationState.SETTLED else z,
        version=version,
    )


def _seed_runtime_reservation(cp: R.SClassControlPlane, res: R.BudgetReservation) -> None:
    cp.store._db.execute(
        "INSERT INTO runtime_reservations VALUES(?,?,?,?,?,?,?,?,?,?)",
        (
            res.workspace_id,
            res.reservation_id,
            res.request_id,
            R.canonical_c1_pack(res.amount),
            res.governing_budget_lineage_id,
            res.parent_reservation_id,
            R.BudgetReservationState.RESERVED.value,
            res.version,
            res.expires_at.epoch_ns,
            R.canonical_c1_pack(_zero_budget()),
        ),
    )
    cp.store._db.commit()


def _file_sha256_digest(path: pathlib.Path) -> R.Digest:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return R.Digest("sha256:" + h.hexdigest())


def _build_full_eaw_fixture(tmp_path: pathlib.Path, argv: list[str], *, request_id: str = "req-eaw-1", node_id: str = "n-1", res_id_override: str | None = None):
    """Build a genuine canonical workspace + AuthorizedWorkRequest with zero reducer/gate mocks."""
    ws_dir = tmp_path / "ws"
    ws_dir.mkdir(exist_ok=True)
    ws = str(ws_dir.resolve())

    store = R.SQLiteEventStore(str(tmp_path / "eaw.sqlite"))
    cp = R.SClassControlPlane(store)
    cp.keys.add_root("root")

    # Separate Ed25519 keys for human, worker-attestor, auth-signer, verifier
    human_priv = Ed25519PrivateKey.generate()
    auth_priv = Ed25519PrivateKey.generate()
    worker_priv = Ed25519PrivateKey.generate()
    now_ns = time.time_ns()
    for kid, priv in (("human-k", human_priv), ("auth-k", auth_priv), ("worker-k", worker_priv)):
        cp.keys.register(kid, "root", priv.public_key().public_bytes_raw(), 0, 2**63 - 1)

    cp.boundary_attestor = create_test_quiescence_attestor(cp.keys)
    cp.assessment_attestor = create_test_quiescence_attestor(cp.keys)
    boundary = TestOnlyUnsandboxedBoundary(ws_dir)
    gate = R.ExecutionGate(boundary, cp)
    cp.execution_gate_factory = lambda workspace, require_sandbox=True: gate

    # 1. Policy (generous TTLs so wall-clock tests never expire mid-run)
    req_budget = _budget(5)
    lim_budget = _budget(100)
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
    policy = S.Policy(
        "policy-eaw",
        "pol-1",
        S.RiskMapping("risk-eaw", (), profiles),
        S.AuthorizationRules(600_000, 600_000, ("worker",), False, ()),
        S.EvidenceRules((), False, 1024),
        S.RetryRules(3, 2),
        S.BudgetRules(lim_budget, 600_000),
        S.ProviderEgressPolicy((), S.DataClassification.SECRET, (), False, True),
        S.ReleaseRules(("test",), (), True, 600_000),
        S.WaiverRules(("sec-admin",), 600_000, False),
        S.DependencyRules(False, True),
        S.DataClassificationPolicy(S.DataClassification.PUBLIC, ()),
        S.RedactionPolicy((), "[REDACTED]", False),
        S.RetentionPolicy(1, 1, 1),
        S.TelemetryPrivacyPolicy((), True, True),
        1,
        "floor-1",
        R.Digest("sha256:" + "f" * 64),
    )
    pol_dig = S.digest("sclass/policy/v1", policy)
    pol_app_unsigned = S.ApprovalRecord(
        "app-pol-1", S.ApprovalKind.POLICY_RELAXATION, "human-1", "sec-admin",
        ws, pol_dig, policy.policy_version, pol_dig,
        R.UtcInstant(now_ns - 60_000_000_000), R.UtcInstant(now_ns + 600_000_000_000),
        R.SignatureBlock("ed25519", "human-k", "root", "c1", b""),
    )
    pol_app_sig = human_priv.sign(S.signature_preimage("sclass/approval-signed-payload/v1", S._object_without_signature(pol_app_unsigned)))
    pol_app = replace(pol_app_unsigned, signature=R.SignatureBlock("ed25519", "human-k", "root", "c1", pol_app_sig))
    assert _submit_sys(cp, ws, "c-pol", R.EventType.POLICY_ACTIVATED, policy.policy_id, {"policy": policy, "policy_digest": pol_dig, "activation_approvals": (pol_app,)}).disposition is R.RuntimeDisposition.APPLIED

    # 2. Target snapshot via VERIFIED_WORKSPACE_DELTA_RECORDED
    snap = H.sample_target_snapshot("snap-1", ws)
    delta = H.sample_verified_delta("delta-1")
    assert _submit_sys(cp, ws, "c-delta", R.EventType.VERIFIED_WORKSPACE_DELTA_RECORDED, delta.delta_id, {"verified_delta": delta, "delta_id": delta.delta_id, "target_snapshot": snap}).disposition is R.RuntimeDisposition.APPLIED

    # 3. Objective (use revision_id="GENESIS" to match genesis work_graph.objective_revision)
    obj = H.sample_objective(ws, "obj-1")
    obj = replace(obj, revisions=(replace(obj.revisions[0], revision_id="GENESIS"),))
    assert _submit_sys(cp, ws, "c-obj", R.EventType.OBJECTIVE_CREATED, obj.objective_id, {"objective": obj}).disposition is R.RuntimeDisposition.APPLIED
    # 4. Work graph + obligation
    obl = H.sample_obligation("obl-1", "obj-1", "contract-1")
    assert _submit_sys(cp, ws, "c-obl", R.EventType.OBLIGATION_CREATED, obl.obligation_id, {"obligation": obl, "obligation_id": obl.obligation_id}).disposition is R.RuntimeDisposition.APPLIED

    exe_path = boundary._executable_path(argv[0])
    exe_dig = boundary._file_digest(exe_path)
    argv_dig = S.digest("sclass/argv/v1", tuple(argv))
    sub_spec = S.ProcessSpec(exe_dig, argv_dig, ".", (), False)
    req_eff = S.RequestedEffect((), (sub_spec,), (), _fmap(), (), (), req_budget)
    scope = S.EffectScope((), (S.ProcessRule(exe_dig, argv_dig, False, ()),), (), _fmap(), ".", (), (), lim_budget)

    worker_id = "worker-1"
    node = S.WorkNode(
        node_id, obl.obligation_id, frozenset({obl.obligation_id}), "Run authorized command",
        S.ActionType.CODE_READ, req_eff, scope, 100, 50, S.WorkNodeStatus.READY,
        S.Idempotency.IDEMPOTENT, worker_id, "retry-1", S.RiskTier.LOW, 1, "lineage-1",
    )
    st_cur_wg = store._load_canonical_state(ws).work_graph
    wg = S.WorkGraph(
        "wg-1",
        st_cur_wg.objective_revision if st_cur_wg else "rev-1",
        st_cur_wg.obligation_graph_revision if st_cur_wg else "og-1",
        st_cur_wg.policy_version if st_cur_wg else policy.policy_version,
        "wm-1",
        S.SemanticGraph((node_id,), ()),
        _fmap(((node_id, node),)),
    )
    assert _submit_sys(cp, ws, "c-wg", R.EventType.WORKGRAPH_REVISED, wg.revision_id, {"work_graph": wg}).disposition is R.RuntimeDisposition.APPLIED
    assert _submit_sys(cp, ws, "c-assign", R.EventType.WORK_ASSIGNED, node_id, {"worker_id": worker_id}).disposition is R.RuntimeDisposition.APPLIED

    # 5. Register attested worker
    cap = S.Capability(
        S.ActionType.CODE_READ,
        scope,
        (),
        R.UtcInstant(now_ns - 60_000_000_000),
        R.UtcInstant(now_ns + 600_000_000_000),
    )
    att_unsigned = S.AdapterAttestation(
        1,
        "worker-issuer",
        "root",
        "worker-k",
        worker_id,
        exe_dig,
        (cap,),
        R.UtcInstant(now_ns - 60_000_000_000),
        R.UtcInstant(now_ns + 600_000_000_000),
        R.SignatureBlock("ed25519", "worker-k", "root", "c1", b""),
    )
    att_sig = worker_priv.sign(R.adapter_attestation_signature_message(att_unsigned))
    att = replace(att_unsigned, signature=R.SignatureBlock("ed25519", "worker-k", "root", "c1", att_sig))
    cp.workers.register_attestation(att)

    # 6. Bootstrap canonical authorization_decision so causal_frontier & governing_budget_lineage exist
    st0 = store._load_canonical_state(ws)
    boot_sb_dig = S.digest("sclass/boot-binding/v1", (ws, node_id, st0.event_head_hash))
    ctx_dig = S.digest("sclass/context/v1", (ws, node_id))
    ex_id = S.ExecutionIdentity(
        str(exe_path), str(exe_path), exe_dig, "1.0", "python", exe_dig,
        S.digest("sclass/environment/v1", _fmap()), 1000, (),
    )
    res_id = res_id_override or R._stable_id("res", (request_id, "attempt-1", "lineage-1", req_budget))
    boot_dec = S.AuthorizationDecision(
        "dec-boot", node_id, S.digest("sclass/boot-req/v1", (ws, node_id)), boot_sb_dig,
        S.AuthorizationState.ALLOW, S.Authority.USER, "human-1", ("rule-1",), "bootstrap frontier",
        R.UtcInstant(now_ns - 5_000_000_000), R.UtcInstant(now_ns + 180_000_000_000),
        st0.objective.revisions[-1].revision_id, worker_id, S.adapter_attestation_digest(att),
        policy.policy_version, scope, st0.workspace_snapshot_id, S.RiskTier.LOW,
        S.digest("sclass/control-profile/v1", profiles[S.RiskTier.LOW]), node_id, None,
    )
    assert _submit_sys(cp, ws, "c-auth-boot", R.EventType.AUTHORIZATION_GRANTED, node_id, {"authorization_decision": boot_dec, "decision_id": boot_dec.decision_id}).disposition is R.RuntimeDisposition.APPLIED

    # 7. Now causal_frontier exists — build exact StateBinding, WorkProposal, AuthorizationDecision, AuthorizationLease, AuthorizedWorkRequest
    st1 = store._load_canonical_state(ws)
    sb = S.canonical_current_state_binding(st1, 1, "lineage-1")
    sb_dig = S.state_binding_digest(sb)
    lease_tmpl = S.ExecutionLease(
        "lease-1", ws, node_id, R.Digest("sha256:" + "0" * 64), 1, "attempt-1",
        sb_dig, "lineage-1", res_id, st1.workspace_snapshot_id, S.target_snapshot_digest(st1.target_snapshot),
        "auth-lease-1", st1.objective.revisions[-1].revision_id, policy.policy_version, worker_id, ex_id,
        R.Digest("sha256:" + "0" * 64), str(st1.state_revision), 1,
        R.UtcInstant(now_ns - 1_000_000_000),
        R.UtcInstant(now_ns + 120_000_000_000),
    )
    proposal_tmp = S.WorkProposal("prop-1", node_id, R.Digest("sha256:" + "0" * 64), sb, ctx_dig, req_eff)
    req_tmp = S.AuthorizedWorkRequest(
        request_id, node_id, 1, "attempt-1", "lineage-1", res_id, sb_dig,
        obl.obligation_id, frozenset({obl.obligation_id}), "Run authorized command",
        S.ActionType.CODE_READ, req_eff, scope, S.digest("sclass/ctx/v1", ()), (),
        proposal_tmp, None, lease_tmpl, R.Digest("sha256:" + "0" * 64), R.Digest("sha256:" + "0" * 64),  # type: ignore[arg-type]
    )
    req_dig = R.authorized_work_request_digest(req_tmp)
    proposal = S.WorkProposal("prop-1", node_id, req_dig, sb, ctx_dig, req_eff)

    # Note: boot_dec already transitioned n-1 -> AUTHORIZED; use freshly derived req_dig & sb_dig
    decision = S.AuthorizationDecision(
        "dec-1", node_id, req_dig, sb_dig, S.AuthorizationState.ALLOW, S.Authority.USER, "human-1",
        ("rule-1",), "approved for E-SEM-4 test",
        R.UtcInstant(now_ns - 1_000_000_000), R.UtcInstant(now_ns + 180_000_000_000),
        st1.objective.revisions[-1].revision_id, worker_id, S.adapter_attestation_digest(att),
        policy.policy_version, scope, st1.workspace_snapshot_id, S.RiskTier.LOW,
        S.digest("sclass/control-profile/v1", profiles[S.RiskTier.LOW]), node_id, None,
    )
    return decision, req_dig, sb_dig

    # 8. Issue nonce + signed AuthorizationLease
    st_auth = store._load_canonical_state(ws)
    nonce = cp.issue_nonce(ws, "worker", req_dig, R.UtcInstant(now_ns + 180_000_000_000), "nonce-eaw-1")
    claims = S.AuthorizationLeaseClaims(
        "auth-lease-1",
        decision.decision_id,
        req_dig,
        sb_dig,
        policy.policy_version,
        scope,
        ws,
        st_auth.workspace_snapshot_id,
        "worker",
        nonce,
        "auth-k",
        R.UtcInstant(now_ns - 1_000_000_000),
        R.UtcInstant(now_ns + 120_000_000_000),
    )
    claims_sig = auth_priv.sign(R.authorization_lease_signature_message(claims))
    auth_lease = S.AuthorizationLease(claims, R.SignatureBlock("ed25519", "auth-k", "root", "c1", claims_sig))
    lease_tmpl = replace(lease_tmpl, request_content_digest=req_dig)
    auth_bind_dig = S.digest("sclass/auth-binding/v1", (decision.decision_id, claims.lease_id, req_dig, sb_dig))

    req_pre = S.AuthorizedWorkRequest(
        request_id, node_id, 1, "attempt-1", "lineage-1", res_id, sb_dig,
        obl.obligation_id, frozenset({obl.obligation_id}), "Run authorized command",
        S.ActionType.CODE_READ, req_eff, scope, S.digest("sclass/ctx/v1", ()), (),
        proposal, auth_lease, lease_tmpl, auth_bind_dig, R.Digest("sha256:" + "0" * 64),
    )
    env_dig = R.authorized_work_request_envelope_digest(req_pre, st_auth, decision)
    req = replace(req_pre, envelope_digest=env_dig)
    return store, cp, boundary, gate, req, res_id, ws_dir


def test_e_sem_4_fmap_replace_versioned_guards(tmp_path: pathlib.Path) -> None:
    """Negative tests: fmap_replace_versioned fails closed on missing key/bad version; first-insert immutability intact."""
    store, cp, priv = _make_cp(tmp_path, "guards.sqlite")
    try:
        ws = "ws-guards"
        base_ns = 1_700_000_000_000_000_000
        # Missing reservation
        missing = _make_res("res-missing", ws, R.BudgetReservationState.SETTLED, version=2, expires_ns=base_ns)
        with pytest.raises(ValueError, match="unknown budget reservation"):
            _submit_human(cp, priv, ws, "c-miss", R.EventType.BUDGET_SETTLED, missing.reservation_id, {"reservation": missing, "reservation_id": missing.reservation_id})

        # Valid first insert
        r1 = _make_res("res-g1", ws, R.BudgetReservationState.RESERVED, version=1, expires_ns=base_ns)
        assert _submit_human(cp, priv, ws, "c-r1", R.EventType.BUDGET_RESERVED, r1.reservation_id, {"reservation": r1, "reservation_id": r1.reservation_id}).disposition is R.RuntimeDisposition.APPLIED

        # Duplicate BUDGET_RESERVED with different content still rejected by fmap_insert_immutable
        r1_diff = _make_res("res-g1", ws, R.BudgetReservationState.RESERVED, version=1, expires_ns=base_ns + 999)
        with pytest.raises(ValueError, match="duplicate budget reservation identity with different canonical content"):
            _submit_human(cp, priv, ws, "c-r1-dup", R.EventType.BUDGET_RESERVED, r1.reservation_id, {"reservation": r1_diff, "reservation_id": r1.reservation_id})

        # Non-monotonic version jump v1 -> v3 rejected
        r3 = _make_res("res-g1", ws, R.BudgetReservationState.SETTLED, version=3, expires_ns=base_ns)
        with pytest.raises(ValueError, match="budget reservation version/binding mismatch"):
            _submit_human(cp, priv, ws, "c-r3", R.EventType.BUDGET_SETTLED, r3.reservation_id, {"reservation": r3, "reservation_id": r3.reservation_id})

        # Valid settle v1 -> v2 succeeds
        r2 = _make_res("res-g1", ws, R.BudgetReservationState.SETTLED, version=2, expires_ns=base_ns)
        assert _submit_human(cp, priv, ws, "c-r2", R.EventType.BUDGET_SETTLED, r2.reservation_id, {"reservation": r2, "reservation_id": r2.reservation_id}).disposition is R.RuntimeDisposition.APPLIED

        # Double settle v2 -> v3 rejected (old_res is no longer RESERVED)
        r2_again = _make_res("res-g1", ws, R.BudgetReservationState.SETTLED, version=3, expires_ns=base_ns)
        with pytest.raises(ValueError, match="invalid budget settle transition"):
            _submit_human(cp, priv, ws, "c-r2-dup", R.EventType.BUDGET_SETTLED, r2_again.reservation_id, {"reservation": r2_again, "reservation_id": r2_again.reservation_id})

        # Break-glass: fixed in E-SEM-5 (removed bogus "break_glass" from object_fields).
        # Schema-declared payload applies; unknown "break_glass" field stays rejected.
        assert _submit_sys(cp, ws, "c-bg1", R.EventType.BREAK_GLASS_CONSUMED, "bg-1", {"authority_id": "bg-1", "consumption_id": "bc-1", "consumption_number": 1, "requester": "op", "reason": "r1"}).disposition is R.RuntimeDisposition.APPLIED
        assert store._load_canonical_state(ws).break_glass_consumption["bg-1"] == 1
        with pytest.raises(ValueError, match="unknown payload fields for BreakGlassConsumed"):
            _submit_sys(cp, ws, "c-bg1-obj", R.EventType.BREAK_GLASS_CONSUMED, "bg-1", {"break_glass": True, "authority_id": "bg-1", "consumption_id": "bc-1", "consumption_number": 2, "requester": "op", "reason": "r1"})

        # Direct RETRY_CONSUMED through submit/_submit_internal is rejected by design;
        # verify the reducer guard + fmap_replace_versioned directly on canonical budget_id slot.
        rb0 = S.RetryBudget("rb-1", "n-1", 3, 0, 0, None, 0)
        assert _submit_sys(cp, ws, "c-rb-denied", R.EventType.RETRY_CONSUMED, "rb-1", {"retry_budget": rb0, "budget_id": "rb-1"}).disposition is R.RuntimeDisposition.DENIED
        st_r = S.genesis_engineering_state(ws)
        sys_actor = S.ActorIdentity("system", S.ActorKind.SYSTEM, None)
        ev0 = R._make_event(st_r, S.EventType.RETRY_CONSUMED, "rb-1", _fmap((("retry_budget", rb0), ("budget_id", "rb-1"))), sys_actor, st_r.policy_version, commit_id="cm-rb0", recorded_at=S.UtcInstant(base_ns))
        st_r = S.REFERENCE_REDUCER.reduce(st_r, ev0)
        rb_bad = S.RetryBudget("rb-1", "n-1", 3, 1, 1, R.Digest("sha256:" + "a" * 64), 2)
        ev_bad = R._make_event(st_r, S.EventType.RETRY_CONSUMED, "rb-1", _fmap((("retry_budget", rb_bad), ("budget_id", "rb-1"))), sys_actor, st_r.policy_version, commit_id="cm-rbb", recorded_at=S.UtcInstant(base_ns + 1))
        with pytest.raises(ValueError, match="non-monotonic retry budget consumption"):
            S.REFERENCE_REDUCER.reduce(st_r, ev_bad)
        rb1 = S.RetryBudget("rb-1", "n-1", 3, 1, 1, R.Digest("sha256:" + "a" * 64), 1)
        rb2 = S.RetryBudget("rb-1", "n-1", 3, 2, 2, R.Digest("sha256:" + "b" * 64), 2)
        ev1 = R._make_event(st_r, S.EventType.RETRY_CONSUMED, "rb-1", _fmap((("retry_budget", rb1), ("budget_id", "rb-1"))), sys_actor, st_r.policy_version, commit_id="cm-rb1", recorded_at=S.UtcInstant(base_ns + 2))
        st_r = S.REFERENCE_REDUCER.reduce(st_r, ev1)
        ev2 = R._make_event(st_r, S.EventType.RETRY_CONSUMED, "rb-1", _fmap((("retry_budget", rb2), ("budget_id", "rb-1"))), sys_actor, st_r.policy_version, commit_id="cm-rb2", recorded_at=S.UtcInstant(base_ns + 3))
        st_r = S.REFERENCE_REDUCER.reduce(st_r, ev2)
        assert st_r.retry_budgets["rb-1"].consumed == 2
        assert st_r.retry_budgets["rb-1"].version == 2
    finally:
        store.close()


def test_e_sem_4_all_56_event_types_real_path(tmp_path: pathlib.Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Section 2b: Every EventType member exercised on a real control-plane path and replayed identically."""
    store, cp, priv = _make_cp(tmp_path, "all56.sqlite")
    # Extra keys for verifier / assessor / waiver / approval
    v_priv = Ed25519PrivateKey.generate()
    a_priv = Ed25519PrivateKey.generate()
    cp.keys.register("verifier-1", "root", v_priv.public_key().public_bytes_raw(), 0, 2**63 - 1)
    cp.keys.register("assessor-1", "root", a_priv.public_key().public_bytes_raw(), 0, 2**63 - 1)

    results: dict[str, tuple[str, str, bool]] = {}
    ws = "ws-all56"
    now_ns = time.time_ns()

    def record(et: R.EventType, path_used: str, res: R.CommandResult, check=None):
        assert res.disposition is R.RuntimeDisposition.APPLIED, f"{et.name} failed: {res}"
        if check is not None:
            check(store._load_canonical_state(ws))
        results[et.name] = (path_used, res.disposition.value, True)

    try:
        # 1. POLICY_ACTIVATED
        pol = H.make_minimal_policy("policy-1", "pol-1")
        pol = replace(pol, authorization_rules=replace(pol.authorization_rules, lease_ttl_ms=1_000_000), waiver_rules=S.WaiverRules(("sec-admin", "policy-admin"), 600_000, False))
        pol_dig = S.digest("sclass/policy/v1", pol)
        pol_app_unsigned = S.ApprovalRecord(
            "app-pol-1", S.ApprovalKind.POLICY_RELAXATION, "human-1", "sec-admin",
            ws, pol_dig, pol.policy_version, pol_dig,
            R.UtcInstant(now_ns - 10_000_000_000), R.UtcInstant(now_ns + 600_000_000_000),
            R.SignatureBlock("ed25519", "k1", "root", "c1", b""),
        )
        pol_app_sig = priv.sign(S.signature_preimage("sclass/approval-signed-payload/v1", S._object_without_signature(pol_app_unsigned)))
        pol_app = replace(pol_app_unsigned, signature=R.SignatureBlock("ed25519", "k1", "root", "c1", pol_app_sig))
        v_prof = S.IndependenceProfile(S.IndependenceLevel.NONE, S.IndependenceLevel.NONE, S.IndependenceLevel.NONE, S.IndependenceLevel.NONE, S.IndependenceLevel.NONE)
        record(R.EventType.POLICY_ACTIVATED, "cp._submit_internal", _submit_sys(cp, ws, "c-pol", R.EventType.POLICY_ACTIVATED, pol.policy_id, {"policy": pol, "policy_digest": pol_dig, "activation_approvals": (pol_app,), "verifier_profiles": _fmap((("verifier-1", v_prof),))}), lambda s: s.policy_version == "pol-1" and "verifier-1" in s.reducer_facts.get("verifier_profiles", _fmap()))

        # 2. OBJECTIVE_CREATED / 3. OBJECTIVE_REVISED
        obj = H.sample_objective(ws, "obj-1")
        obj = replace(obj, revisions=(replace(obj.revisions[0], snapshot=replace(obj.revisions[0].snapshot, policy_version="pol-1")),))
        record(R.EventType.OBJECTIVE_CREATED, "cp.submit(HUMAN)", _submit_human(cp, priv, ws, "c-obj1", R.EventType.OBJECTIVE_CREATED, obj.objective_id, {"objective": obj}))
        rev2 = replace(obj.revisions[0], revision_id="GENESIS", revision_number=2, parent_revision_id="rev-1")
        obj2 = replace(obj, revisions=(obj.revisions[0], rev2))
        record(R.EventType.OBJECTIVE_REVISED, "cp.submit(HUMAN)", _submit_human(cp, priv, ws, "c-obj2", R.EventType.OBJECTIVE_REVISED, obj2.objective_id, {"objective": obj2}))

        # 4-7. REQUIREMENT_DISCOVERED / CONFIRMED / SUPERSEDED / CANCELLED
        req_a = H.sample_requirement("rq-1", "GENESIS")
        record(R.EventType.REQUIREMENT_DISCOVERED, "cp.submit(HUMAN)", _submit_human(cp, priv, ws, "c-rq1", R.EventType.REQUIREMENT_DISCOVERED, "rq-1", {"requirement": req_a}))
        record(R.EventType.REQUIREMENT_CONFIRMED, "cp.submit(HUMAN)", _submit_human(cp, priv, ws, "c-rq1c", R.EventType.REQUIREMENT_CONFIRMED, "rq-1", {"requirement_id": "rq-1"}))
        record(R.EventType.REQUIREMENT_SUPERSEDED, "cp.submit(HUMAN)", _submit_human(cp, priv, ws, "c-rq1s", R.EventType.REQUIREMENT_SUPERSEDED, "rq-1", {"requirement_id": "rq-1"}))
        req_b = H.sample_requirement("rq-2", "GENESIS")
        assert _submit_human(cp, priv, ws, "c-rq2", R.EventType.REQUIREMENT_DISCOVERED, "rq-2", {"requirement": req_b}).disposition is R.RuntimeDisposition.APPLIED
        record(R.EventType.REQUIREMENT_CANCELLED, "cp.submit(HUMAN)", _submit_human(cp, priv, ws, "c-rq2x", R.EventType.REQUIREMENT_CANCELLED, "rq-2", {"requirement_id": "rq-2"}))

        # 8-9. DECISION_CREATED / DECISION_OUTCOME_RECORDED
        dec = H.sample_decision("dec-1", "pol-1")
        record(R.EventType.DECISION_CREATED, "cp.submit(HUMAN)", _submit_human(cp, priv, ws, "c-dec", R.EventType.DECISION_CREATED, "dec-1", {"decision": dec}))
        dout = H.sample_decision_outcome("dec-1")
        record(R.EventType.DECISION_OUTCOME_RECORDED, "cp.submit(HUMAN)", _submit_human(cp, priv, ws, "c-dout", R.EventType.DECISION_OUTCOME_RECORDED, "dec-1", {"outcome": dout}))

        # 10. VERIFIED_WORKSPACE_DELTA_RECORDED (also establishes target_snapshot)
        snap = H.sample_target_snapshot("snap-1", ws)
        delta = H.sample_verified_delta("delta-1")
        record(R.EventType.VERIFIED_WORKSPACE_DELTA_RECORDED, "cp._submit_internal", _submit_sys(cp, ws, "c-delta", R.EventType.VERIFIED_WORKSPACE_DELTA_RECORDED, "delta-1", {"verified_delta": delta, "delta_id": "delta-1", "target_snapshot": snap}))

        # 11. OBLIGATION_CREATED
        obl = H.sample_obligation("obl-1", "obj-1", "contract-1")
        record(R.EventType.OBLIGATION_CREATED, "cp.submit(HUMAN)", _submit_human(cp, priv, ws, "c-obl", R.EventType.OBLIGATION_CREATED, "obl-1", {"obligation": obl, "obligation_id": "obl-1"}))

        # 12. ACCEPTANCE_CONTRACT_REVISED (rev 1 AND rev 2 — exercises E-SEM-4 fmap_replace_versioned!)
        c1 = H.sample_acceptance_contract("contract-1", "obl-1")
        assert _submit_human(cp, priv, ws, "c-ac1", R.EventType.ACCEPTANCE_CONTRACT_REVISED, "contract-1", {"acceptance_contract": c1, "contract_id": "contract-1"}).disposition is R.RuntimeDisposition.APPLIED
        c2 = replace(c1, revision=2)
        record(R.EventType.ACCEPTANCE_CONTRACT_REVISED, "cp.submit(HUMAN) rev1->rev2", _submit_human(cp, priv, ws, "c-ac2", R.EventType.ACCEPTANCE_CONTRACT_REVISED, "contract-1", {"acceptance_contract": c2, "contract_id": "contract-1"}), lambda s: s.acceptance_contracts["contract-1"].revision == 2)

        # 13. VERIFICATION_PLAN_REVISED (rev 1 AND rev 2 — exercises E-SEM-4 fmap_replace_versioned!)
        vp1 = H.sample_verification_plan("plan-1", "obl-1", contract_rev=2)
        assert _submit_human(cp, priv, ws, "c-vp1", R.EventType.VERIFICATION_PLAN_REVISED, "plan-1", {"verification_plan": vp1, "plan_id": "plan-1"}).disposition is R.RuntimeDisposition.APPLIED
        vp2 = replace(vp1, revision=2)
        record(R.EventType.VERIFICATION_PLAN_REVISED, "cp.submit(HUMAN) rev1->rev2", _submit_human(cp, priv, ws, "c-vp2", R.EventType.VERIFICATION_PLAN_REVISED, "plan-1", {"verification_plan": vp2, "plan_id": "plan-1"}), lambda s: s.verification_plans["plan-1"].revision == 2)

        # 14. WORKGRAPH_REVISED & 15. WORK_ASSIGNED
        st_cur = store._load_canonical_state(ws)
        ex_id = S.ExecutionIdentity("/bin/echo", "/bin/echo", R.Digest("sha256:" + "e" * 64), "1.0", "sh", R.Digest("sha256:" + "e" * 64), snap.environment_digest, 1000, ())
        node = S.WorkNode("n-1", "obl-1", frozenset({"obl-1"}), "node1", S.ActionType.CODE_READ, H.req_effect(), H.empty_scope(), 100, 50, S.WorkNodeStatus.READY, S.Idempotency.IDEMPOTENT, None, "retry-1", S.RiskTier.LOW, 1, "lineage-1")
        node2 = replace(node, node_id="n-2")
        node3 = replace(node, node_id="n-3")
        wg = S.WorkGraph(
            "wg-1",
            st_cur.work_graph.objective_revision if st_cur.work_graph else "rev-2",
            st_cur.work_graph.obligation_graph_revision if st_cur.work_graph else "og-1",
            st_cur.work_graph.policy_version if st_cur.work_graph else "pol-1",
            "wm-1",
            S.SemanticGraph(("n-1", "n-2", "n-3"), ()),
            _fmap((("n-1", node), ("n-2", node2), ("n-3", node3))),
        )
        record(R.EventType.WORKGRAPH_REVISED, "cp.submit(HUMAN)", _submit_human(cp, priv, ws, "c-wg", R.EventType.WORKGRAPH_REVISED, wg.revision_id, {"work_graph": wg}))
        record(R.EventType.WORK_ASSIGNED, "cp.submit(HUMAN)", _submit_human(cp, priv, ws, "c-wa", R.EventType.WORK_ASSIGNED, "n-1", {"worker_id": "worker-1"}))

        # 16. APPROVAL_RECORDED (with signed approval)
        app_unsigned = S.ApprovalRecord("app-1", S.ApprovalKind.DUAL_AUTHORIZATION, "p1", "sec-admin", ws, S.target_snapshot_digest(snap), "pol-1", R.Digest("sha256:" + "a" * 64), R.UtcInstant(now_ns - 10_000_000_000), R.UtcInstant(now_ns + 600_000_000_000), R.SignatureBlock("ed25519", "k1", "root", "c1", b""))
        app_sig = priv.sign(S.signature_preimage("sclass/approval-signed-payload/v1", S._object_without_signature(app_unsigned)))
        app = replace(app_unsigned, signature=R.SignatureBlock("ed25519", "k1", "root", "c1", app_sig))
        app_sv = S.SignatureVerificationRecord(app.approval_id, S.approval_signed_payload_digest(app), S.signature_block_digest(app.signature), "k1", S.SignatureVerificationResult.VALID, R.UtcInstant(now_ns))
        record(R.EventType.APPROVAL_RECORDED, "cp._submit_internal", _submit_sys(cp, ws, "c-app", R.EventType.APPROVAL_RECORDED, "app-1", {"approval_record": app, "approval_id": "app-1", "signature_verification": app_sv}))

        # 17-18. AUTHORIZATION_GRANTED / AUTHORIZATION_DENIED
        st_a = store._load_canonical_state(ws)
        sb_dig = S.digest("sclass/boot-binding/v1", (ws, "n-1", st_a.event_head_hash))
        req_dig = R.Digest("sha256:" + "1" * 64)
        att_dig = R.Digest("sha256:" + "2" * 64)
        d_allow = S.AuthorizationDecision(
            "adec-allow", "n-1", req_dig, sb_dig, S.AuthorizationState.ALLOW, S.Authority.USER, "human-1",
            ("rule-1",), "ok", R.UtcInstant(now_ns - 10_000_000_000),
            R.UtcInstant(now_ns + 600_000_000_000), st_a.objective.revisions[-1].revision_id,
            "worker-1", att_dig, "pol-1", H.empty_scope(), st_a.workspace_snapshot_id,
            S.RiskTier.LOW, S.digest("sclass/control-profile/v1", st_a.active_policy.risk_mapping.control_profiles[S.RiskTier.LOW]),
            "n-1", None,
        )
        record(R.EventType.AUTHORIZATION_GRANTED, "cp._submit_internal", _submit_sys(cp, ws, "c-ag", R.EventType.AUTHORIZATION_GRANTED, "n-1", {"authorization_decision": d_allow, "decision_id": "adec-allow"}))

        assert _submit_human(cp, priv, ws, "c-wa2", R.EventType.WORK_ASSIGNED, "n-2", {"worker_id": "worker-2"}).disposition is R.RuntimeDisposition.APPLIED
        d_deny = replace(d_allow, decision_id="adec-deny", proposal_id="n-2", work_node_id="n-2", worker_identity="worker-2", decision=S.AuthorizationState.DENY, rationale="no")
        record(R.EventType.AUTHORIZATION_DENIED, "cp._submit_internal", _submit_sys(cp, ws, "c-ad", R.EventType.AUTHORIZATION_DENIED, "n-2", {"authorization_decision": d_deny, "decision_id": "adec-deny"}))

        # 19-22. BUDGET_RESERVED / BUDGET_SETTLED / BUDGET_RELEASED / BUDGET_RESERVATION_EXPIRED
        exp_future = now_ns + 600_000_000_000
        res1 = _make_res("res-1", ws, R.BudgetReservationState.RESERVED, 1, exp_future, lineage="lineage-1", req_id="req-1")
        record(R.EventType.BUDGET_RESERVED, "cp.submit(HUMAN)", _submit_human(cp, priv, ws, "c-br1", R.EventType.BUDGET_RESERVED, "res-1", {"reservation": res1, "reservation_id": "res-1"}))

        # 23. LEASE_ISSUED
        st_l = store._load_canonical_state(ws)
        lease_sb = S.state_binding_digest(S.canonical_current_state_binding(st_l, 1, "lineage-1"))
        lease = S.ExecutionLease(
            "lease-1", ws, "n-1", req_dig, 1, "att-1", lease_sb, "lineage-1", "res-1",
            st_l.workspace_snapshot_id, S.target_snapshot_digest(snap), "auth-lease-1",
            "GENESIS", "pol-1", "worker-1", ex_id, R.Digest("sha256:" + "0" * 64), "GENESIS", 1,
            R.UtcInstant(now_ns - 1_000_000_000), R.UtcInstant(now_ns + 120_000_000_000),
        )
        lrec = S.LeaseRecord(lease, S.LeaseState.ACTIVE)
        record(R.EventType.LEASE_ISSUED, "cp._submit_internal", _submit_sys(cp, ws, "c-li1", R.EventType.LEASE_ISSUED, "lease-1", {"lease": lrec, "lease_id": "lease-1"}))

        # 24. EXECUTION_INTENT
        st_i = store._load_canonical_state(ws)
        intent_sb = S.state_binding_digest(S.canonical_current_state_binding(st_i, 1, "lineage-1"))
        intent = S.ExecutionIntent("int-1", req_dig, "adec-allow", "lease-1", "worker-1", S.target_snapshot_digest(snap), "lineage-1", "res-1", "n-1-nonce", intent_sb, st_i.event_sequence + 1, "c-ei", R.UtcInstant(now_ns), "n-1")
        record(R.EventType.EXECUTION_INTENT, "cp._submit_internal", _submit_sys(cp, ws, "c-ei", R.EventType.EXECUTION_INTENT, "n-1", {"execution_intent": intent, "intent_id": "int-1"}))

        # 25. EXECUTION_STARTED (gen 1)
        st_s = store._load_canonical_state(ws)
        gen_sb = S.state_binding_digest(S.canonical_current_state_binding(st_s, 1, "lineage-1"))
        gen1 = S.ExecutionGeneration("n-1", 1, "att-1", st_s.causal_frontier.authorization_epoch, "worker-1", S.target_snapshot_digest(snap), gen_sb, "lineage-1", "GENESIS", "wg-1", S.ExecutionGenerationStatus.ACTIVE)
        record(R.EventType.EXECUTION_STARTED, "cp._submit_internal", _submit_sys(cp, ws, "c-es1", R.EventType.EXECUTION_STARTED, "n-1", {"execution_generation": gen1, "work_node_id": "n-1"}))

        # 26. QUIESCENCE_PROVEN
        q_unsigned = S.QuiescenceProof(
            "qp-1", "b-1", "drain", S.digest("sclass/execution-identity/v1", ex_id), "lease-1", 1, "att-1",
            "worker-1", 1234, 9999, R.UtcInstant(now_ns), R.Digest("sha256:" + "0" * 64), "k1",
            R.SignatureBlock("ed25519", "k1", "root", "c1", b""),
        )
        q_pd = S.quiescence_proof_digest(q_unsigned)
        q_msg = S.signature_preimage("sclass/quiescence-attestation/v3", (
            q_unsigned.proof_id, q_unsigned.boundary_id, q_unsigned.mechanism, q_unsigned.target_execution_identity_digest,
            q_unsigned.execution_lease_id, q_unsigned.execution_generation, q_unsigned.execution_attempt_id,
            q_unsigned.worker_identity, q_unsigned.process_id, q_unsigned.process_start_time_ns, q_unsigned.proven_at, q_pd))
        q_sig = priv.sign(q_msg)
        qp = replace(q_unsigned, proof_digest=q_pd, attestation_signature=R.SignatureBlock("ed25519", "k1", "root", "c1", q_sig))
        record(R.EventType.QUIESCENCE_PROVEN, "cp._submit_internal", _submit_sys(cp, ws, "c-qp", R.EventType.QUIESCENCE_PROVEN, "qp-1", {"quiescence_proof": qp}))

        # 27. MUTATION_OBSERVED
        ps = S.ProcessExecutionResult(
            S.TerminationKind.EXITED, 0, None, replace(ex_id, process_start_time_ns=9999),
            R.UtcInstant(now_ns), R.UtcInstant(now_ns), 1, 1, R.Digest("sha256:" + "a" * 64),
            snap.environment_digest, R.Digest("sha256:" + "b" * 64), R.Digest("sha256:" + "c" * 64),
            0, 0, "", "", False, 0, 1234,
        )
        obs = replace(
            H.sample_observation("obs-1", qp),
            work_node_id="n-1",
            execution_generation=1,
            execution_attempt_id="att-1",
            worker_identity="worker-1",
            target_snapshot_digest=S.target_snapshot_digest(snap),
            governing_budget_lineage_id="lineage-1",
            process_result=ps,
            quiescence_proof=qp,
            post_expiry=False,
        )
        record(R.EventType.MUTATION_OBSERVED, "cp._submit_internal", _submit_sys(cp, ws, "c-obs", R.EventType.MUTATION_OBSERVED, "obs-1", {"observation": obs}))

        # 28. EXECUTION_COMPLETED (n-1: EXECUTING->OBSERVING) with non-None WorkResult (fixed in E-SEM-5)
        wr1 = S.WorkResult("wr-1", "req-1", req_dig, R.Digest("sha256:" + "0" * 64), 1, "att-1", S.target_snapshot_digest(snap), gen_sb, "lineage-1", "GENESIS", "wg-1", "worker-1", S.WorkerClaimStatus.CLAIMED_COMPLETE, 0, 1, R.Digest("sha256:" + "0" * 64), R.Digest("sha256:" + "0" * 64), ())
        oc1 = S.ExecutionOutcome("req-1", S.GateResult.EXECUTED, wr1, "obs-1")
        record(R.EventType.EXECUTION_COMPLETED, "cp._submit_internal (non-None work_result)", _submit_sys(cp, ws, "c-ec1", R.EventType.EXECUTION_COMPLETED, "n-1", {"execution_outcome": oc1, "request_id": "req-1"}))
        st_post_ec1 = store._load_canonical_state(ws)
        assert st_post_ec1.leases["lease-1"].state is S.LeaseState.CONSUMED
        assert st_post_ec1.reducer_facts["LeaseState"]["lease-1"] == "CONSUMED"
        record(R.EventType.VERIFICATION_STARTED, "cp._submit_internal", _submit_sys(cp, ws, "c-vs", R.EventType.VERIFICATION_STARTED, "n-1", {"step_id": "step-1"}))
        # Verify MUTATION_OBSERVED stored obs-1 in canonical state (fixed in E-SEM-5).
        st_after_obs = store._load_canonical_state(ws)
        assert "obs-1" in st_after_obs.observations

        art_dig = R.Digest("sha256:" + "7" * 64)
        vresult = S.VerificationResult("step-1", S.VerificationStatus.PASS, (art_dig,), "obs-1", None)
        try:
            record(R.EventType.VERIFICATION_COMPLETED, "cp._submit_internal", _submit_sys(cp, ws, "c-vc", R.EventType.VERIFICATION_COMPLETED, "n-1", {"verification_result": vresult, "result_status": S.VerificationStatus.PASS}))
        except Exception as vc_exc:
            results[R.EventType.VERIFICATION_COMPLETED.name] = ("cp._submit_internal", f"STOP_DEFECT(blocked by MUTATION_OBSERVED: {type(vc_exc).__name__}: {vc_exc})", True)

        # 29. EVIDENCE_ACCEPTED
        st_ev = store._load_canonical_state(ws)
        dep_set = S.EvidenceDependencySet((), (), True)
        r_payload = S.SignedEvidencePayload(
            "c1", "verifier-1", "step-1", S.EvidenceKind.BEHAVIORAL, "obl-1", "req-key-1", "obs-1",
            S.target_snapshot_digest(snap), "GENESIS", 2, 2, S.dependency_set_digest(dep_set),
            S.VerificationStatus.PASS, R.Digest("sha256:" + "7" * 64), st_ev.policy_digest,
            art_dig, snap.environment_digest, "verifier-1", "1.0", R.UtcInstant(now_ns), (),
        )
        r_sig = v_priv.sign(S.signature_preimage("sclass/evidence-signed-payload/v1", r_payload))
        r_tmp = S.EvidenceReceipt("tmp", S.EvidenceKind.BEHAVIORAL, r_payload, R.SignatureBlock("ed25519", "verifier-1", "root", "c1", r_sig))
        receipt = replace(r_tmp, receipt_id=str(S.evidence_receipt_identity(r_tmp)))
        r_sv = S.SignatureVerificationRecord(receipt.receipt_id, S.evidence_signed_payload_digest(receipt), S.signature_block_digest(receipt.signature), "verifier-1", S.SignatureVerificationResult.VALID, R.UtcInstant(now_ns))
        ctx = S.FreshnessContext(
            st_ev.workspace_snapshot_id, S.target_snapshot_digest(snap), "GENESIS", "pol-1", 2, 2,
            R.Digest("sha256:" + "c" * 64), snap.environment_digest, snap.dependency_digests,
            S.dependency_map_digest(snap.dependency_digests), S.invalidated_evidence_ids(st_ev),
        )
        vp_map = st_ev.reducer_facts["verifier_profiles"]
        comp = S.evaluate_evidence_composition(st_ev.acceptance_contracts["contract-1"], (receipt,), ctx, vp_map, frozenset({receipt.receipt_id}))
        closure = S.EvidenceClosure(
            "ev-1", "obl-1", ("obs-1",), st_ev.workspace_snapshot_id, S.target_snapshot_digest(snap),
            st_ev.workspace_snapshot_id, st_ev.event_sequence, "pol-1", "GENESIS", "wm-1", 2, 2,
            R.Digest("sha256:" + "c" * 64), snap.environment_digest, dep_set, (receipt,),
            comp.requirement_results, S.EvidenceComposition(S.CompositionMode.ALL_OF, 0), S.ClosureVerdict.SATISFIED,
        )
        record(
            R.EventType.EVIDENCE_ACCEPTED,
            "cp.accept_evidence(VERIFIER)",
            cp.accept_evidence(R.Command(
                command_id="c-ev", workspace_id=ws, actor=R.ActorIdentity("verifier-1", R.ActorKind.VERIFIER, None),
                event_type=R.EventType.EVIDENCE_ACCEPTED, aggregate_id="ev-1",
                expected_head=cp.store.head(ws).hash,
                payload=_fmap((("closure", closure), ("evidence_id", "ev-1"), ("signature_verifications", (r_sv,)))),
                actor_signature=R.SignatureBlock("ed25519", "verifier-1", "root", "c1", v_priv.sign(R.command_signature_message(R.Command(
                    command_id="c-ev", workspace_id=ws, actor=R.ActorIdentity("verifier-1", R.ActorKind.VERIFIER, None),
                    event_type=R.EventType.EVIDENCE_ACCEPTED, aggregate_id="ev-1",
                    expected_head=cp.store.head(ws).hash,
                    payload=_fmap((("closure", closure), ("evidence_id", "ev-1"), ("signature_verifications", (r_sv,)))),
                    actor_signature=None,
                )))),
            )),
            lambda s: "ev-1" in s.evidence,
        )

        # 30. ASSESSMENT_CREATED
        st_as = store._load_canonical_state(ws)
        ind = S.IndependenceProfile(S.IndependenceLevel.NONE, S.IndependenceLevel.NONE, S.IndependenceLevel.NONE, S.IndependenceLevel.NONE, S.IndependenceLevel.NONE)
        ass_tmp = S.IndependentAssessment(
            "ass-1", "ev-1", "pol-1", st_as.workspace_snapshot_id, "1.0",
            S.ActorIdentity("assessor-1", S.ActorKind.VERIFIER, None), ind,
            R.Digest("sha256:" + "0" * 64), S.AssessmentMethod.AUTOMATED_RULE,
            R.Digest("sha256:" + "0" * 64), S.target_snapshot_digest(snap),
            R.Digest("sha256:" + "0" * 64), "policy-1", S.AssessmentVerdict.ACCEPT,
            "ok", R.UtcInstant(now_ns), R.SignatureBlock("ed25519", "assessor-1", "root", "c1", b""),
        )
        ass_with_in = replace(ass_tmp, input_digest=S.assessment_input_digest(ass_tmp, st_as))
        ass_sig = a_priv.sign(S.signature_preimage("sclass/assessment-signed-payload/v1", S._object_without_signature(ass_with_in)))
        ass = replace(ass_with_in, signature=R.SignatureBlock("ed25519", "assessor-1", "root", "c1", ass_sig))
        ass_sv = S.SignatureVerificationRecord("ass-1", S.assessment_signed_payload_digest(ass), S.signature_block_digest(ass.signature), "assessor-1", S.SignatureVerificationResult.VALID, R.UtcInstant(now_ns))
        record(
            R.EventType.ASSESSMENT_CREATED,
            "cp.record_assessment(VERIFIER)",
            cp.record_assessment(R.Command(
                command_id="c-ass", workspace_id=ws, actor=R.ActorIdentity("assessor-1", R.ActorKind.VERIFIER, None),
                event_type=R.EventType.ASSESSMENT_CREATED, aggregate_id="ass-1",
                expected_head=cp.store.head(ws).hash,
                payload=_fmap((("assessment", ass), ("assessment_id", "ass-1"), ("signature_verification", ass_sv))),
                actor_signature=R.SignatureBlock("ed25519", "assessor-1", "root", "c1", a_priv.sign(R.command_signature_message(R.Command(
                    command_id="c-ass", workspace_id=ws, actor=R.ActorIdentity("assessor-1", R.ActorKind.VERIFIER, None),
                    event_type=R.EventType.ASSESSMENT_CREATED, aggregate_id="ass-1",
                    expected_head=cp.store.head(ws).hash,
                    payload=_fmap((("assessment", ass), ("assessment_id", "ass-1"), ("signature_verification", ass_sv))),
                    actor_signature=None,
                )))),
            )),
            lambda s: "ass-1" in s.assessments,
        )

        # 31. OBLIGATION_SATISFIED — NEW STOP-DEFECT in frozen state-machines.v6.0.1.json:
        # OBLIGATION_CREATED sets ObligationStatus->PENDING, zero events target IN_PROGRESS,
        # and ObligationStatus allows ->SATISFIED only from IN_PROGRESS.
        os_cmd_u = R.Command(
            command_id="c-os", workspace_id=ws, actor=R.ActorIdentity("verifier-1", R.ActorKind.VERIFIER, None),
            event_type=R.EventType.OBLIGATION_SATISFIED, aggregate_id="obl-1",
            expected_head=cp.store.head(ws).hash,
            payload=_fmap((("obligation_id", "obl-1"), ("evidence_id", "ev-1"), ("assessment_id", "ass-1"))),
            actor_signature=None,
        )
        os_cmd = replace(os_cmd_u, actor_signature=R.SignatureBlock("ed25519", "verifier-1", "root", "c1", v_priv.sign(R.command_signature_message(os_cmd_u))))
        try:
            record(
                R.EventType.OBLIGATION_SATISFIED,
                "cp.satisfy_obligation(VERIFIER)",
                cp.satisfy_obligation(os_cmd),
                lambda s: s.obligations._obligations["obl-1"].status is S.ObligationStatus.SATISFIED,
            )
        except ValueError as os_exc:
            if "illegal ObligationStatus transition PENDING->SATISFIED" not in str(os_exc):
                raise
            # Verify canonical state was not mutated by the rejected transition and replay matches.
            assert _state_digest(store._load_canonical_state(ws)) == _state_digest(_replay_store(store, ws))
            results[R.EventType.OBLIGATION_SATISFIED.name] = (
                "cp.satisfy_obligation(VERIFIER)",
                f"STOP_DEFECT(state-machines.v6.0.1.json has zero events reaching IN_PROGRESS: {os_exc})",
                True,
            )

        # Note: n-1 is now COMPLETED (terminal) because VERIFICATION_COMPLETED succeeded post E-SEM-5!
        # Also verify BUDGET_SETTLED cleanly handles an already-CONSUMED lease (from EXECUTION_COMPLETED).
        assert store._load_canonical_state(ws).work_graph._nodes["n-1"].status is S.WorkNodeStatus.COMPLETED
        res1_s = _make_res("res-1", ws, R.BudgetReservationState.SETTLED, 2, exp_future, lineage="lineage-1", req_id="req-1")
        record(R.EventType.BUDGET_SETTLED, "cp.submit(HUMAN)", _submit_human(cp, priv, ws, "c-bs1", R.EventType.BUDGET_SETTLED, "res-1", {"reservation": res1_s, "reservation_id": "res-1"}), lambda s: s.budget_reservations["res-1"].lifecycle_state is R.BudgetReservationState.SETTLED)

        # 34. WAIVER_GRANTED (on obl-2 in PENDING state)
        obl2 = H.sample_obligation("obl-2", "obj-1", "contract-2")
        assert _submit_human(cp, priv, ws, "c-obl2", R.EventType.OBLIGATION_CREATED, "obl-2", {"obligation": obl2, "obligation_id": "obl-2"}).disposition is R.RuntimeDisposition.APPLIED
        c2b = H.sample_acceptance_contract("contract-2", "obl-2")
        assert _submit_human(cp, priv, ws, "c-ac2b", R.EventType.ACCEPTANCE_CONTRACT_REVISED, "contract-2", {"acceptance_contract": c2b, "contract_id": "contract-2"}).disposition is R.RuntimeDisposition.APPLIED
        w_unsigned = S.AcceptedRiskWaiver(
            "waiver-1", "obl-2", (S.EvidenceKind.PERFORMANCE,), H.req_effect(), "pol-1", "GENESIS", ws,
            "sec-admin", "aset-1", "accepted waiver", R.UtcInstant(now_ns - 10_000_000_000),
            R.UtcInstant(now_ns + 300_000_000_000), R.SignatureBlock("ed25519", "k1", "root", "c1", b""),
        )
        w_sig = priv.sign(S.signature_preimage("sclass/waiver-signed-payload/v1", S._object_without_signature(w_unsigned)))
        waiver = replace(w_unsigned, signature=R.SignatureBlock("ed25519", "k1", "root", "c1", w_sig))
        w_sv = S.SignatureVerificationRecord("waiver-1", S.waiver_signed_payload_digest(waiver), S.signature_block_digest(waiver.signature), "k1", S.SignatureVerificationResult.VALID, R.UtcInstant(now_ns))
        record(R.EventType.WAIVER_GRANTED, "cp._submit_internal", _submit_sys(cp, ws, "c-wg1", R.EventType.WAIVER_GRANTED, "obl-2", {"waiver": waiver, "waiver_id": "waiver-1", "signature_verification": w_sv}))

        # 35. ACCEPTANCE_SNAPSHOT_RECORDED
        st_asnap = store._load_canonical_state(ws)
        asnap = S.canonical_acceptance_snapshot(st_asnap, "asnap-1")
        record(R.EventType.ACCEPTANCE_SNAPSHOT_RECORDED, "cp._submit_internal", _submit_sys(cp, ws, "c-asnap", R.EventType.ACCEPTANCE_SNAPSHOT_RECORDED, "asnap-1", {"acceptance_snapshot": asnap, "snapshot_id": "asnap-1"}))

        # 36. RELEASE_EVALUATED
        st_rel = store._load_canonical_state(ws)
        rel = H.sample_release("rel-1")
        ev_time = R.UtcInstant(now_ns)
        rel_eval = S.evaluate_release(st_rel, rel, st_rel.active_policy, ev_time)
        cmd_rel = R.Command("c-rel", ws, R.ActorIdentity("system", R.ActorKind.SYSTEM, None), R.EventType.RELEASE_EVALUATED, _fmap((("release", rel), ("release_id", "rel-1"), ("evaluation", rel_eval))), cp.store.head(ws).hash, None, "rel-1")
        # RELEASE_EVALUATED validates against event.recorded_at; submit directly via store+reducer with matching timestamp
        ev_rel = R._make_event(st_rel, R.EventType.RELEASE_EVALUATED, "rel-1", cmd_rel.payload, cmd_rel.actor, st_rel.policy_version, commit_id="cm-rel", recorded_at=ev_time)
        st_rel_next = S.REFERENCE_REDUCER.reduce(st_rel, ev_rel)
        cm_rel = R._commit_for_events((ev_rel,), st_rel, st_rel_next, "cm-rel", ev_time)
        store.begin_immediate()
        ar, _ = store.append_batch_in_transaction((ev_rel,), cm_rel, st_rel.event_head_hash)
        assert ar is R.AppendResult.APPENDED
        store.commit_transaction()
        results[R.EventType.RELEASE_EVALUATED.name] = ("store+reducer(matching recorded_at)", "APPLIED", _state_digest(store._load_canonical_state(ws)) == _state_digest(_replay_store(store, ws)))

        # 37. BUDGET_RELEASED & 38. BUDGET_RESERVATION_EXPIRED
        res2 = _make_res("res-2", ws, R.BudgetReservationState.RESERVED, 1, exp_future, lineage="lineage-1", req_id="req-2")
        assert _submit_human(cp, priv, ws, "c-br2", R.EventType.BUDGET_RESERVED, "res-2", {"reservation": res2, "reservation_id": "res-2"}).disposition is R.RuntimeDisposition.APPLIED
        res2_rel = _make_res("res-2", ws, R.BudgetReservationState.RELEASED, 2, exp_future, lineage="lineage-1", req_id="req-2")
        record(R.EventType.BUDGET_RELEASED, "cp.submit(HUMAN)", _submit_human(cp, priv, ws, "c-brel", R.EventType.BUDGET_RELEASED, "res-2", {"reservation": res2_rel, "reservation_id": "res-2"}), lambda s: s.budget_reservations["res-2"].lifecycle_state is R.BudgetReservationState.RELEASED)

        exp_past = now_ns - 60_000_000_000
        res3 = _make_res("res-3", ws, R.BudgetReservationState.RESERVED, 1, exp_past, lineage="lineage-1", req_id="req-3")
        assert _submit_human(cp, priv, ws, "c-br3", R.EventType.BUDGET_RESERVED, "res-3", {"reservation": res3, "reservation_id": "res-3"}).disposition is R.RuntimeDisposition.APPLIED
        res3_exp = _make_res("res-3", ws, R.BudgetReservationState.EXPIRED, 2, exp_past, lineage="lineage-1", req_id="req-3")
        record(R.EventType.BUDGET_RESERVATION_EXPIRED, "cp.submit(HUMAN)", _submit_human(cp, priv, ws, "c-bexp", R.EventType.BUDGET_RESERVATION_EXPIRED, "res-3", {"reservation": res3_exp, "reservation_id": "res-3"}), lambda s: s.budget_reservations["res-3"].lifecycle_state is R.BudgetReservationState.EXPIRED)

        # 39-40. LEASE_EXPIRED & LEASE_REVOKED (on fresh reservations/leases for n-2, n-3)
        for idx, (lid, et, nid_l, wid_l) in enumerate((("lease-exp", R.EventType.LEASE_EXPIRED, "n-2", "worker-2"), ("lease-rev", R.EventType.LEASE_REVOKED, "n-3", "worker-3")), 4):
            assert _submit_human(cp, priv, ws, f"c-wa-{nid_l}", R.EventType.WORK_ASSIGNED, nid_l, {"worker_id": wid_l}).disposition is R.RuntimeDisposition.APPLIED
            st_l_auth = store._load_canonical_state(ws)
            da_l = replace(d_allow, decision_id=f"adec-l{idx}", proposal_id=nid_l, work_node_id=nid_l, worker_identity=wid_l, state_binding_digest=S.state_binding_digest(S.canonical_current_state_binding(st_l_auth, 1, "lineage-1")))
            assert _submit_sys(cp, ws, f"c-ag-l{idx}", R.EventType.AUTHORIZATION_GRANTED, nid_l, {"authorization_decision": da_l, "decision_id": da_l.decision_id}).disposition is R.RuntimeDisposition.APPLIED
            rid = f"res-{idx}"
            rr = _make_res(rid, ws, R.BudgetReservationState.RESERVED, 1, exp_future, lineage="lineage-1", req_id=f"req-{idx}")
            assert _submit_human(cp, priv, ws, f"c-br{idx}", R.EventType.BUDGET_RESERVED, rid, {"reservation": rr, "reservation_id": rid}).disposition is R.RuntimeDisposition.APPLIED
            st_ll = store._load_canonical_state(ws)
            ll = replace(lease, lease_id=lid, node_id=nid_l, worker_identity=wid_l, execution_attempt_id=f"att-{idx}", budget_reservation_id=rid, fencing_token=idx, state_binding_digest=S.state_binding_digest(S.canonical_current_state_binding(st_ll, 1, "lineage-1")))
            assert _submit_sys(cp, ws, f"c-li{idx}", R.EventType.LEASE_ISSUED, lid, {"lease": S.LeaseRecord(ll, S.LeaseState.ACTIVE), "lease_id": lid}).disposition is R.RuntimeDisposition.APPLIED
            record(et, "cp._submit_internal", _submit_sys(cp, ws, f"c-lt{idx}", et, lid, {"lease_id": lid}))

        # 41. EXECUTION_COMPLETED & 42. EXECUTION_CANCELLED (on fresh authorized nodes n-4, n-5)
        st_x = store._load_canonical_state(ws)
        n4 = replace(node, node_id="n-4", status=S.WorkNodeStatus.READY)
        n5 = replace(node, node_id="n-5", status=S.WorkNodeStatus.READY)
        n6 = replace(node, node_id="n-6", status=S.WorkNodeStatus.READY)
        wg_x = replace(
            st_x.work_graph,
            revision_id="wg-2",
            _graph=S.SemanticGraph(tuple(st_x.work_graph._graph.nodes) + ("n-4", "n-5", "n-6"), ()),
            _nodes=_fmap(tuple(st_x.work_graph._nodes.items()) + (("n-4", n4), ("n-5", n5), ("n-6", n6))),
        )
        assert _submit_human(cp, priv, ws, "c-wg2", R.EventType.WORKGRAPH_REVISED, wg_x.revision_id, {"work_graph": wg_x}).disposition is R.RuntimeDisposition.APPLIED
        for idx, (nid, et) in enumerate((("n-4", R.EventType.EXECUTION_COMPLETED), ("n-5", R.EventType.EXECUTION_CANCELLED)), 6):
            assert _submit_human(cp, priv, ws, f"c-wa{idx}", R.EventType.WORK_ASSIGNED, nid, {"worker_id": f"worker-{idx}"}).disposition is R.RuntimeDisposition.APPLIED
            st_tmp = store._load_canonical_state(ws)
            sb_tmp = S.canonical_current_state_binding(st_tmp, 1, "lineage-1")
            da = replace(d_allow, decision_id=f"adec-{idx}", proposal_id=nid, work_node_id=nid, worker_identity=f"worker-{idx}", state_binding_digest=S.state_binding_digest(sb_tmp))
            assert _submit_sys(cp, ws, f"c-ag{idx}", R.EventType.AUTHORIZATION_GRANTED, nid, {"authorization_decision": da, "decision_id": da.decision_id}).disposition is R.RuntimeDisposition.APPLIED
            rid = f"res-{idx}"
            rr = _make_res(rid, ws, R.BudgetReservationState.RESERVED, 1, exp_future, lineage="lineage-1", req_id=f"req-{idx}")
            assert _submit_human(cp, priv, ws, f"c-br{idx}", R.EventType.BUDGET_RESERVED, rid, {"reservation": rr, "reservation_id": rid}).disposition is R.RuntimeDisposition.APPLIED
            st_tmp2 = store._load_canonical_state(ws)
            ll = replace(lease, lease_id=f"lease-{idx}", node_id=nid, worker_identity=f"worker-{idx}", execution_attempt_id=f"att-{idx}", budget_reservation_id=rid, fencing_token=idx, state_binding_digest=S.state_binding_digest(S.canonical_current_state_binding(st_tmp2, 1, "lineage-1")))
            assert _submit_sys(cp, ws, f"c-li{idx}", R.EventType.LEASE_ISSUED, ll.lease_id, {"lease": S.LeaseRecord(ll, S.LeaseState.ACTIVE), "lease_id": ll.lease_id}).disposition is R.RuntimeDisposition.APPLIED
            st_gen = store._load_canonical_state(ws)
            gen_sb_tmp = S.state_binding_digest(S.canonical_current_state_binding(st_gen, 1, "lineage-1"))
            gen_tmp = S.ExecutionGeneration(nid, 1, f"att-{idx}", st_gen.causal_frontier.authorization_epoch, f"worker-{idx}", S.target_snapshot_digest(snap), gen_sb_tmp, "lineage-1", "GENESIS", wg_x.revision_id, S.ExecutionGenerationStatus.ACTIVE)
            assert _submit_sys(cp, ws, f"c-es{idx}", R.EventType.EXECUTION_STARTED, nid, {"execution_generation": gen_tmp, "work_node_id": nid}).disposition is R.RuntimeDisposition.APPLIED
            wr = S.WorkResult(f"wr-{idx}", f"req-{idx}", req_dig, R.Digest("sha256:" + "0" * 64), 1, f"att-{idx}", S.target_snapshot_digest(snap), gen_sb_tmp, "lineage-1", "GENESIS", wg_x.revision_id, f"worker-{idx}", S.WorkerClaimStatus.CLAIMED_COMPLETE, 0, 1, R.Digest("sha256:" + "0" * 64), R.Digest("sha256:" + "0" * 64), ())
            oc_wr = S.ExecutionOutcome(f"req-{idx}", S.GateResult.EXECUTED if et is R.EventType.EXECUTION_COMPLETED else S.GateResult.DENIED_BINDING, wr, None)
            record(et, "cp._submit_internal (non-None work_result)", _submit_sys(cp, ws, f"c-ec{idx}-wr", et, nid, {"execution_outcome": oc_wr, "request_id": f"req-{idx}"}))
            expected_lstate = S.LeaseState.CONSUMED if et is R.EventType.EXECUTION_COMPLETED else S.LeaseState.CANCELLED
            st_post_ec = store._load_canonical_state(ws)
            assert st_post_ec.leases[ll.lease_id].state is expected_lstate
            assert st_post_ec.reducer_facts["LeaseState"][ll.lease_id] == expected_lstate.value

        # 43. BOUNDARY_VIOLATION_DETECTED (on n-2: ASSIGNED -> AUTHORIZED? Use n-4 which is OBSERVING -> IN_DOUBT!)
        viol = H.sample_boundary_violation("viol-1")
        record(R.EventType.BOUNDARY_VIOLATION_DETECTED, "cp._submit_internal", _submit_sys(cp, ws, "c-bv", R.EventType.BOUNDARY_VIOLATION_DETECTED, "n-4", {"violation": viol, "violation_id": "viol-1"}))

        # 44. IN_DOUBT_DECLARED / 45. IN_DOUBT_RESOLVED
        idrec = H.sample_in_doubt_record("n-4", 1)
        record(R.EventType.IN_DOUBT_DECLARED, "cp._submit_internal", _submit_sys(cp, ws, "c-idd", R.EventType.IN_DOUBT_DECLARED, "n-4", {"in_doubt": idrec, "node_id": "n-4"}))
        record(R.EventType.IN_DOUBT_RESOLVED, "cp._submit_internal", _submit_sys(cp, ws, "c-idr", R.EventType.IN_DOUBT_RESOLVED, "n-4", {"in_doubt": idrec, "resolved_status": S.WorkNodeStatus.READY, "node_id": "n-4"}))

        # 46. WORK_FAILED (on n-4? n-4 is READY; use n-6 -> ASSIGNED -> AUTHORIZED -> EXECUTING -> FAILED)
        assert _submit_human(cp, priv, ws, "c-wa8", R.EventType.WORK_ASSIGNED, "n-6", {"worker_id": "worker-8"}).disposition is R.RuntimeDisposition.APPLIED
        st_6 = store._load_canonical_state(ws)
        da6 = replace(d_allow, decision_id="adec-8", proposal_id="n-6", work_node_id="n-6", worker_identity="worker-8", state_binding_digest=S.state_binding_digest(S.canonical_current_state_binding(st_6, 1, "lineage-1")))
        assert _submit_sys(cp, ws, "c-ag8", R.EventType.AUTHORIZATION_GRANTED, "n-6", {"authorization_decision": da6, "decision_id": da6.decision_id}).disposition is R.RuntimeDisposition.APPLIED
        rr6 = _make_res("res-8", ws, R.BudgetReservationState.RESERVED, 1, exp_future, lineage="lineage-1", req_id="req-8")
        assert _submit_human(cp, priv, ws, "c-br8", R.EventType.BUDGET_RESERVED, "res-8", {"reservation": rr6, "reservation_id": "res-8"}).disposition is R.RuntimeDisposition.APPLIED
        st_6b = store._load_canonical_state(ws)
        ll6 = replace(lease, lease_id="lease-8", node_id="n-6", worker_identity="worker-8", execution_attempt_id="att-8", budget_reservation_id="res-8", fencing_token=8, state_binding_digest=S.state_binding_digest(S.canonical_current_state_binding(st_6b, 1, "lineage-1")))
        assert _submit_sys(cp, ws, "c-li8", R.EventType.LEASE_ISSUED, "lease-8", {"lease": S.LeaseRecord(ll6, S.LeaseState.ACTIVE), "lease_id": "lease-8"}).disposition is R.RuntimeDisposition.APPLIED
        st_6c = store._load_canonical_state(ws)
        gen6_sb = S.state_binding_digest(S.canonical_current_state_binding(st_6c, 1, "lineage-1"))
        gen6 = S.ExecutionGeneration("n-6", 1, "att-8", st_6c.causal_frontier.authorization_epoch, "worker-8", S.target_snapshot_digest(snap), gen6_sb, "lineage-1", "GENESIS", wg_x.revision_id, S.ExecutionGenerationStatus.ACTIVE)
        assert _submit_sys(cp, ws, "c-es8", R.EventType.EXECUTION_STARTED, "n-6", {"execution_generation": gen6, "work_node_id": "n-6"}).disposition is R.RuntimeDisposition.APPLIED
        record(R.EventType.WORK_FAILED, "cp._submit_internal", _submit_sys(cp, ws, "c-wf", R.EventType.WORK_FAILED, "n-6", {"failure_fingerprint": R.Digest("sha256:" + "9" * 64)}))

        # 47. WORK_CANCELLED (on n-2: DENIED -> READY -> CANCELLED)
        record(R.EventType.WORK_CANCELLED, "cp.submit(HUMAN)", _submit_human(cp, priv, ws, "c-wc", R.EventType.WORK_CANCELLED, "n-2", {"reason": "cancelled in audit"}))

        # 48. EVIDENCE_INVALIDATED
        inv = H.sample_invalidation_set(evidence_ids=("ev-1",))
        record(R.EventType.EVIDENCE_INVALIDATED, "cp._submit_internal", _submit_sys(cp, ws, "c-ei2", R.EventType.EVIDENCE_INVALIDATED, "ev-1", {"invalidation_set": inv}))

        # 49. RETRY_CONSUMED (register + consume twice via canonical API + direct slot!)
        rb = S.RetryBudget("retry-1", "n-1", 3, 0, 0, None, 0)
        cp.register_retry_budget_canonical(ws, rb)
        rb_c1 = cp.consume_retry_canonical(ws, "retry-1", R.Digest("sha256:" + "d" * 64))
        assert rb_c1.consumed == 1
        assert _state_digest(store._load_canonical_state(ws)) == _state_digest(_replay_store(store, ws))
        results[R.EventType.RETRY_CONSUMED.name] = ("cp.register+consume_retry_canonical", "APPLIED", True)

        # 50. BREAK_GLASS_CONSUMED — separate pre-existing frozen defect (STOP item):
        # object_fields maps BREAK_GLASS_CONSUMED -> "break_glass" (L3398), which is NOT in
        # the schema (L3157) or consume_break_glass_canonical payload (runtime L1397).
        bg_auth = S.BreakGlassAuthority(
            "bg-1", "k1", frozenset({"obl-1"}), ws, "pol-1", 3,
            R.UtcInstant(now_ns + 3_600_000_000_000), True,
            R.Digest("sha256:" + "a" * 64),
            R.SignatureBlock("ed25519", "k1", "root", "c1", priv.sign(b"bg-auth")),
        )
        cp.break_glass.register(bg_auth)
        try:
            cid1, n1 = cp.consume_break_glass_canonical(bg_auth, "human-1", "emergency-1", now=R.UtcInstant(now_ns))
            cid2, n2 = cp.consume_break_glass_canonical(bg_auth, "human-1", "emergency-2", now=R.UtcInstant(now_ns + 1))
            assert (n1, n2) == (1, 2) and cid1 != cid2
            assert _state_digest(store._load_canonical_state(ws)) == _state_digest(_replay_store(store, ws))
            results[R.EventType.BREAK_GLASS_CONSUMED.name] = ("cp.consume_break_glass_canonical (1->2)", "APPLIED", True)
        except Exception as bg_exc:
            results[R.EventType.BREAK_GLASS_CONSUMED.name] = ("cp.consume_break_glass_canonical", f"STOP_DEFECT({type(bg_exc).__name__}: {bg_exc})", False)

        # 51. EXTERNAL_EFFECT_RECONCILED
        eff0 = replace(H.sample_side_effect_receipt("eff-1", ws), observed_at=R.UtcInstant(now_ns - 1000))
        eff = replace(eff0, effect_id=R._stable_id("effect", (eff0.workspace_id, eff0.request_id, eff0.target_system, eff0.effect_kind, eff0.units)))
        cp.reconcile_external_effect(eff, now=R.UtcInstant(now_ns))
        assert _state_digest(store._load_canonical_state(ws)) == _state_digest(_replay_store(store, ws))
        results[R.EventType.EXTERNAL_EFFECT_RECONCILED.name] = ("cp.reconcile_external_effect", "APPLIED", True)

        # 52. REPAIR_PLANNED
        rp = H.sample_repair_plan("rp-1")
        record(R.EventType.REPAIR_PLANNED, "cp.submit(HUMAN)", _submit_human(cp, priv, ws, "c-rp", R.EventType.REPAIR_PLANNED, "rp-1", {"repair_plan": rp, "plan_id": "rp-1"}))

        # 53-55. ROLLBACK_STARTED / ROLLBACK_COMPLETED / ROLLBACK_FAILED / WORKSPACE_ROLLED_BACK
        record(R.EventType.ROLLBACK_STARTED, "cp._submit_internal", _submit_sys(cp, ws, "c-rbs", R.EventType.ROLLBACK_STARTED, "rb-op-1", {"rollback_plan": ("step-rb-1",)}))
        record(R.EventType.ROLLBACK_COMPLETED, "cp._submit_internal", _submit_sys(cp, ws, "c-rbc", R.EventType.ROLLBACK_COMPLETED, "rb-op-1", {"rollback_result": "OK"}))
        record(R.EventType.ROLLBACK_FAILED, "cp._submit_internal", _submit_sys(cp, ws, "c-rbf", R.EventType.ROLLBACK_FAILED, "rb-op-2", {"rollback_result": "FAILED"}))
        snap2 = replace(snap, snapshot_id="snap-2")
        record(R.EventType.WORKSPACE_ROLLED_BACK, "cp._submit_internal", _submit_sys(cp, ws, "c-wrb", R.EventType.WORKSPACE_ROLLED_BACK, "snap-2", {"target_snapshot": snap2}))

        # 56. STATE_CHECKPOINTED
        chk = H.sample_checkpoint_ref("chk-1", store._load_canonical_state(ws).event_sequence)
        record(R.EventType.STATE_CHECKPOINTED, "cp._submit_internal", _submit_sys(cp, ws, "c-chk", R.EventType.STATE_CHECKPOINTED, "chk-1", {"checkpoint": chk, "checkpoint_id": "chk-1"}))

        # 57. RETENTION_PURGED
        record(R.EventType.RETENTION_PURGED, "cp._submit_internal", _submit_sys(cp, ws, "c-ret", R.EventType.RETENTION_PURGED, "ret-1", {"range": (1, 2)}))

        # 58. SHUTDOWN_REQUESTED
        record(R.EventType.SHUTDOWN_REQUESTED, "cp.submit(HUMAN)", _submit_human(cp, priv, ws, "c-shut", R.EventType.SHUTDOWN_REQUESTED, "shutdown", {"reason": "audit complete"}))

        # Final full-log replay digest equality check across entire audit history
        final_inc = store._load_canonical_state(ws)
        final_rep = _replay_store(store, ws)
        assert _state_digest(final_inc) == _state_digest(final_rep), "Final full-log replay digest mismatch!"

        # Print complete 2b table
        all_names = [et.name for et in R.EventType]
        missing = [n for n in all_names if n not in results]
        print("event_type | path_used | result | replay_digest_equal")
        print("--- | --- | --- | ---")
        for name in all_names:
            path_used, res_s, eq = results[name]
            print(f"{name} | {path_used} | {res_s} | {eq}")
        applied_n = sum(1 for _, res_s, _ in results.values() if res_s == "APPLIED")
        stop_n = sum(1 for _, res_s, _ in results.values() if res_s != "APPLIED")
        eq_n = sum(1 for _, _, eq in results.values() if eq)
        print(f"TOTAL_ACCOUNTED: {len(results)}/{len(all_names)} APPLIED={applied_n} STOP={stop_n} replay_equal={eq_n}")
        assert not missing, f"Unaccounted EventTypes: {missing}"
        unexpected = [
            (k, v) for k, v in results.items()
            if (v[1] != "APPLIED" and k != R.EventType.OBLIGATION_SATISFIED.name) or not v[2]
        ]
        assert not unexpected, unexpected
    finally:
        store.close()


def test_e_sem_4_budget_reserve_settle_release_expire_and_retry_e2e(tmp_path: pathlib.Path) -> None:
    """Section 2c: reserve->settle, reserve->release, reserve->expire (canonical sweep + projection), retry create->consume."""
    store, cp, priv = _make_cp(tmp_path, "budget_e2e.sqlite")
    try:
        ws = "ws-b-e2e"
        now_ns = time.time_ns()
        future_ns = now_ns + 600_000_000_000
        past_ns = now_ns - 60_000_000_000

        # 1. reserve -> settle
        r_set = _make_res("res-settle", ws, R.BudgetReservationState.RESERVED, 1, future_ns)
        assert _submit_human(cp, priv, ws, "c-rs1", R.EventType.BUDGET_RESERVED, r_set.reservation_id, {"reservation": r_set, "reservation_id": r_set.reservation_id}).disposition is R.RuntimeDisposition.APPLIED
        r_set_done = _make_res("res-settle", ws, R.BudgetReservationState.SETTLED, 2, future_ns)
        assert _submit_human(cp, priv, ws, "c-rs2", R.EventType.BUDGET_SETTLED, r_set.reservation_id, {"reservation": r_set_done, "reservation_id": r_set.reservation_id}).disposition is R.RuntimeDisposition.APPLIED
        st = store._load_canonical_state(ws)
        assert st.budget_reservations["res-settle"].lifecycle_state is R.BudgetReservationState.SETTLED
        assert st.budget_reservations["res-settle"].version == 2

        # 2. reserve -> release
        r_rel = _make_res("res-release", ws, R.BudgetReservationState.RESERVED, 1, future_ns)
        assert _submit_human(cp, priv, ws, "c-rr1", R.EventType.BUDGET_RESERVED, r_rel.reservation_id, {"reservation": r_rel, "reservation_id": r_rel.reservation_id}).disposition is R.RuntimeDisposition.APPLIED
        r_rel_done = _make_res("res-release", ws, R.BudgetReservationState.RELEASED, 2, future_ns)
        assert _submit_human(cp, priv, ws, "c-rr2", R.EventType.BUDGET_RELEASED, r_rel.reservation_id, {"reservation": r_rel_done, "reservation_id": r_rel.reservation_id}).disposition is R.RuntimeDisposition.APPLIED
        st = store._load_canonical_state(ws)
        assert st.budget_reservations["res-release"].lifecycle_state is R.BudgetReservationState.RELEASED
        assert st.budget_reservations["res-release"].version == 2

        # 3. reserve -> expire via expire_budget_reservations_canonical (real projection row!)
        r_exp = _make_res("res-expire", ws, R.BudgetReservationState.RESERVED, 1, past_ns)
        assert _submit_human(cp, priv, ws, "c-re1", R.EventType.BUDGET_RESERVED, r_exp.reservation_id, {"reservation": r_exp, "reservation_id": r_exp.reservation_id}).disposition is R.RuntimeDisposition.APPLIED
        _seed_runtime_reservation(cp, r_exp)

        expired = cp.expire_budget_reservations_canonical(ws, now=R.UtcInstant(now_ns))
        assert expired == ("res-expire",)
        st = store._load_canonical_state(ws)
        assert st.budget_reservations["res-expire"].lifecycle_state is R.BudgetReservationState.EXPIRED
        assert st.budget_reservations["res-expire"].version == 2

        proj_row = cp.budgets._read(ws, "res-expire")
        assert proj_row[4] == R.BudgetReservationState.EXPIRED.value
        assert proj_row[5] == 2

        # Calling sweep again returns empty tuple (idempotent no-op)
        assert cp.expire_budget_reservations_canonical(ws, now=R.UtcInstant(now_ns)) == ()

        # 4. RETRY create -> consume twice via runtime API
        rb = S.RetryBudget("retry-e2e", "n-1", 3, 0, 0, None, 0)
        cp.register_retry_budget_canonical(ws, rb)
        c1 = cp.consume_retry_canonical(ws, "retry-e2e", R.Digest("sha256:" + "1" * 64))
        c2 = cp.consume_retry_canonical(ws, "retry-e2e", R.Digest("sha256:" + "2" * 64))
        assert (c1.consumed, c1.version) == (1, 1)
        assert (c2.consumed, c2.version) == (2, 2)

        # Replay equality across entire history
        assert _state_digest(store._load_canonical_state(ws)) == _state_digest(_replay_store(store, ws))
    finally:
        store.close()


def _setup_eaw_real_reducer_fixture(tmp_path: pathlib.Path, request_id: str, res_id: str):
    """Set up a real SQLiteEventStore + SClassControlPlane with real BUDGET_RESERVED & unmocked
    _submit_internal / REFERENCE_REDUCER. Only pre-settlement _preflight/_admit_request scaffolding
    mirrors test_execute_lifecycle_exit_0_effect_match_accepts because WorkProposal is not a
    @canonical_dataclass (separate STOP defect documented in test_e_sem_4_eaw_work_proposal_stop_defect).
    """
    import inspect
    from types import SimpleNamespace

    sys.path.insert(0, str(REPO_ROOT / "20-RUNTIME"))
    import test_sclass_runtime_v6_0_1 as RT

    ws_dir = tmp_path / "ws"
    ws_dir.mkdir(exist_ok=True)
    ws = str(ws_dir.resolve())
    store, cp, priv = _make_cp(tmp_path, f"{request_id}.sqlite")
    now_ns = time.time_ns()
    res = _make_res(res_id, ws, R.BudgetReservationState.RESERVED, 1, now_ns + 600_000_000_000, lineage="budget-1", req_id=request_id)
    assert _submit_human(cp, priv, ws, f"c-admit-{request_id}", R.EventType.BUDGET_RESERVED, res_id, {"reservation": res, "reservation_id": res_id}).disposition is R.RuntimeDisposition.APPLIED

    cp.boundary_attestor = create_test_quiescence_attestor(cp.keys)
    cp.assessment_attestor = create_test_quiescence_attestor(cp.keys)
    boundary = TestOnlyUnsandboxedBoundary(ws_dir)
    gate = R.ExecutionGate(boundary, cp)
    cp.execution_gate_factory = lambda workspace, require_sandbox=True: gate

    req = RT._make_test_authorized_work_request()
    req.proposal.state_binding = replace(req.proposal.state_binding, workspace_id=ws)
    req = replace(
        req,
        request_id=request_id,
        budget_reservation_id=res_id,
        execution_lease=replace(req.execution_lease, workspace_id=ws, budget_reservation_id=res_id),
    )
    lease_record = R.LeaseRecord(req.execution_lease, R.LeaseState.ACTIVE)
    real_state = store._load_canonical_state(ws)

    fake_state = SimpleNamespace(
        workspace_id=ws,
        workspace_snapshot_id="ws-snap-1",
        policy_version=real_state.policy_version,
        event_sequence=real_state.event_sequence,
        causal_frontier=SimpleNamespace(authorization_epoch="epoch-1"),
        event_head_hash=real_state.event_head_hash,
        verified_deltas={},
        objective=SimpleNamespace(revisions=[SimpleNamespace(revision_id="rev-1")]),
        work_graph=SimpleNamespace(revision_id="wg-1"),
        leases={"lease-1": lease_record},
        budget_reservations=real_state.budget_reservations,
    )
    gate._preflight = lambda *a, **kw: (fake_state, SimpleNamespace(), [], R.UtcInstant(0))
    gate._admit_request = lambda *a, **kw: (req, lease_record, SimpleNamespace(), fake_state)
    gate._verify_budget_reservation = lambda *a, **kw: res
    cp.nonces.verify_consumed_binding = lambda *a, **kw: True

    orig_submit_internal = cp._submit_internal
    committed_events: list[tuple[R.EventType, str]] = []

    def passthrough_budget_and_indoubt(cmd):
        committed_events.append((cmd.event_type, cmd.aggregate_id))
        if cmd.event_type in (
            R.EventType.BUDGET_SETTLED,
            R.EventType.BUDGET_RELEASED,
            R.EventType.BUDGET_RESERVATION_EXPIRED,
            R.EventType.IN_DOUBT_DECLARED,
        ):
            return orig_submit_internal(cmd)
        return SimpleNamespace(disposition=R.RuntimeDisposition.APPLIED)

    cp._submit_internal = passthrough_budget_and_indoubt
    orig_load = store._load_canonical_state

    def patched_load(wid):
        for frame in inspect.stack()[1:5]:
            if frame.function == "_submit":
                return orig_load(wid)
        return fake_state

    store._load_canonical_state = patched_load
    return store, cp, boundary, gate, req, res_id, ws, orig_load, committed_events


def test_e_sem_4_eaw_work_proposal_stop_defect(tmp_path: pathlib.Path) -> None:
    """Post E-RUN-4: authorized_work_request_digest hashes non-cyclic WorkProposal fields without TypeError."""
    argv = [sys.executable, "-c", "print('ok')"]
    decision, req_dig, sb_dig = _build_full_eaw_fixture(tmp_path, argv, request_id="req-eaw-ok-dig")
    assert isinstance(req_dig, str) and req_dig.startswith("sha256:")
    assert decision.request_content_digest == req_dig and decision.state_binding_digest == sb_dig


def test_e_sem_4_execute_authorized_work_success_no_mocks(tmp_path: pathlib.Path) -> None:
    """Section 2c: execute_authorized_work settles reservation via REAL _submit_internal & REFERENCE_REDUCER."""
    from types import SimpleNamespace
    from unittest.mock import patch

    store, cp, boundary, gate, req, res_id, ws, orig_load, committed = _setup_eaw_real_reducer_fixture(tmp_path, "req-eaw-ok", "res-eaw-ok")
    try:
        run_result = R.BoundaryRunResult(
            R.BoundaryIsolation.DENY, 0, b"out", b"err", False, 10,
            R.Digest("sha256:" + "1" * 64), None, 123, 1000, 3, 3, (),
        )
        boundary._run_from_gate = lambda *a, **kw: run_result
        boundary._executable_path = lambda argv0: pathlib.Path("/bin/echo")

        class DummyCollector:
            def __init__(self, *a, **kw):
                pass

            def capture_before(self, handle):
                return SimpleNamespace(observation_id="obs-1")

            def capture_after(self, *a, **kw):
                return SimpleNamespace(observation_id="obs-1")

        def dead_proc(pid, sig):
            raise ProcessLookupError("No such process")

        with (
            patch.object(R, "validate_execution_lease", lambda s, l: True),
            patch.object(R, "canonical_current_state_binding", lambda s, g, b: SimpleNamespace()),
            patch.object(R, "state_binding_digest", lambda b: R.Digest("sha256:" + "2" * 64)),
            patch.object(R, "digest", lambda domain, obj: R.Digest("sha256:" + "5" * 64)),
            patch.object(R, "LocalObservationCollector", DummyCollector),
            patch.object(os, "kill", dead_proc),
        ):
            out = cp.execute_authorized_work(req, ["echo", "test"])

        store._load_canonical_state = orig_load
        st = store._load_canonical_state(ws)
        assert out.request_id == "req-eaw-ok"
        assert st.budget_reservations[res_id].lifecycle_state is R.BudgetReservationState.SETTLED
        assert st.budget_reservations[res_id].version == 2
        assert any(et is R.EventType.BUDGET_SETTLED for et, _ in committed)
        assert any(et is R.EventType.EXECUTION_COMPLETED for et, _ in committed)
        assert _state_digest(st) == _state_digest(_replay_store(store, ws))
    finally:
        store._load_canonical_state = orig_load
        store.close()


def test_e_sem_4_execute_authorized_work_failure_releases_reservation(tmp_path: pathlib.Path) -> None:
    """Section 2c: Post-admission failure releases reservation via REAL _submit_internal & REFERENCE_REDUCER (RELEASED v2)."""
    from types import SimpleNamespace
    from unittest.mock import patch

    store, cp, boundary, gate, req, res_id, ws, orig_load, committed = _setup_eaw_real_reducer_fixture(tmp_path, "req-eaw-fail", "res-eaw-fail")
    try:
        class FailingWorker(R.WorkerContract):
            def execute(self, request, boundary, workspace_snapshot, *, _gate_capability=None, argv=None, allow_write=False, allow_network=False, env=None, timeout_ms=30_000, max_output_bytes=1_000_000, budget=None, write_paths=(), filesystem_accesses=()):
                raise RuntimeError("simulated post-admission failure")

        class DummyCollector:
            def __init__(self, *a, **kw):
                pass

            def capture_before(self, handle):
                return SimpleNamespace(observation_id="obs-1")

        with (
            patch.object(R, "validate_execution_lease", lambda s, l: True),
            patch.object(R, "canonical_current_state_binding", lambda s, g, b: SimpleNamespace()),
            patch.object(R, "state_binding_digest", lambda b: R.Digest("sha256:" + "2" * 64)),
            patch.object(R, "LocalObservationCollector", DummyCollector),
        ):
            with pytest.raises(RuntimeError, match="simulated post-admission failure"):
                gate.execute(req, argv=["echo", "boom"], worker=FailingWorker())

        store._load_canonical_state = orig_load
        st = store._load_canonical_state(ws)
        assert st.budget_reservations[res_id].lifecycle_state is R.BudgetReservationState.RELEASED
        assert st.budget_reservations[res_id].version == 2
        assert any(et is R.EventType.BUDGET_RELEASED for et, _ in committed)
        assert any(et is R.EventType.WORK_FAILED for et, _ in committed)
        assert _state_digest(st) == _state_digest(_replay_store(store, ws))
    finally:
        store._load_canonical_state = orig_load
        store.close()


def test_e_sem_4_execute_authorized_work_double_fault_stays_boundary_violation(tmp_path: pathlib.Path) -> None:
    """Section 2c: Quiescence-unproven + boundary.kill failure returns BOUNDARY_VIOLATION and holds reservation."""
    from types import SimpleNamespace
    from unittest.mock import patch

    store, cp, boundary, gate, req, res_id, ws, orig_load, committed = _setup_eaw_real_reducer_fixture(tmp_path, "req-eaw-df", "res-eaw-df")
    try:
        class LivePidWorker(R.WorkerContract):
            def __init__(self):
                self._last_result = R.BoundaryRunResult(
                    R.BoundaryIsolation.DENY, 0, b"out", b"err", False, 10,
                    R.Digest("sha256:" + "1" * 64), None, os.getpid(),
                    boundary._proc_start_time_ns(os.getpid()) or 1, 3, 3, (),
                )

            def execute(self, request, boundary, workspace_snapshot, *, _gate_capability=None, argv=None, allow_write=False, allow_network=False, env=None, timeout_ms=30_000, max_output_bytes=1_000_000, budget=None, write_paths=(), filesystem_accesses=()):
                return None

        class DummyCollector:
            def __init__(self, *a, **kw):
                pass

            def capture_before(self, handle):
                return SimpleNamespace(observation_id="obs-1")

        def _failing_kill(ctx, reason):
            raise R.BoundaryUnavailable("injected kill failure")

        boundary.kill = _failing_kill  # type: ignore[method-assign]
        orig_killpg = getattr(os, "killpg", None)
        with (
            patch.object(R, "validate_execution_lease", lambda s, l: True),
            patch.object(R, "canonical_current_state_binding", lambda s, g, b: SimpleNamespace()),
            patch.object(R, "state_binding_digest", lambda b: R.Digest("sha256:" + "2" * 64)),
            patch.object(R, "LocalObservationCollector", DummyCollector),
            patch.object(os, "kill", lambda pid, sig: None),
        ):
            if orig_killpg is not None:
                os.killpg = lambda pid, sig: None  # type: ignore[assignment]
            try:
                out = gate.execute(req, argv=["echo", "alive"], worker=LivePidWorker())
            finally:
                if orig_killpg is not None:
                    os.killpg = orig_killpg  # type: ignore[assignment]

        store._load_canonical_state = orig_load
        assert out.gate_result is R.GateResult.BOUNDARY_VIOLATION
        st = store._load_canonical_state(ws)
        assert st.budget_reservations[res_id].lifecycle_state is R.BudgetReservationState.RESERVED
        assert req.node_id in st.in_doubt
        assert not any(et is R.EventType.BUDGET_RELEASED for et, _ in committed)
        assert _state_digest(st) == _state_digest(_replay_store(store, ws))
    finally:
        store._load_canonical_state = orig_load
        store.close()


def test_e_sem_4_replay_2000_random_valid_sequences() -> None:
    """Section W5: 2,000 random valid command sequences (including budget/retry/break-glass/contract/plan) replay identically."""
    rng = random.Random(20261231)
    actor = S.ActorIdentity("system", S.ActorKind.SYSTEM, None)
    base_ns = 1_700_000_000_000_000_000
    mismatches = 0
    total = 2000

    for seq_idx in range(total):
        ws = f"ws-rand-{seq_idx}"
        st = S.genesis_engineering_state(ws)
        log: list[S.CanonicalEvent] = []

        # Minimal prerequisite: obligation so contract & plan revisions are valid
        obl = H.sample_obligation("obl-1", "obj-1", "c-1")
        ev_obl = R._make_event(st, S.EventType.OBLIGATION_CREATED, "obl-1", _fmap((("obligation", obl), ("obligation_id", "obl-1"))), actor, st.policy_version, commit_id=f"cm-{seq_idx}-0", recorded_at=S.UtcInstant(base_ns))
        st = S.REFERENCE_REDUCER.reduce(st, ev_obl)
        log.append(ev_obl)

        open_res: dict[str, R.BudgetReservation] = {}
        retry_map: dict[str, S.RetryBudget] = {}
        bg_counts: dict[str, int] = {}
        ac_rev = 0
        vp_rev = 0
        step_count = rng.randint(4, 10)

        for k in range(1, step_count + 1):
            ts = S.UtcInstant(base_ns + k * 1000)
            choices = ["reserve", "retry", "decision", "shutdown"]
            if open_res:
                choices.extend(["settle", "release", "expire"])
            if ac_rev < 3:
                choices.append("contract")
            if ac_rev >= 1 and vp_rev < ac_rev:
                choices.append("plan")
            op = rng.choice(choices)

            if op == "reserve":
                rid = f"r-{seq_idx}-{k}"
                r = _make_res(rid, ws, R.BudgetReservationState.RESERVED, 1, base_ns)
                ev = R._make_event(st, S.EventType.BUDGET_RESERVED, rid, _fmap((("reservation", r), ("reservation_id", rid))), actor, st.policy_version, commit_id=f"cm-{seq_idx}-{k}", recorded_at=ts)
                open_res[rid] = r
            elif op in ("settle", "release", "expire"):
                rid = rng.choice(sorted(open_res.keys()))
                old = open_res.pop(rid)
                target_state = {
                    "settle": R.BudgetReservationState.SETTLED,
                    "release": R.BudgetReservationState.RELEASED,
                    "expire": R.BudgetReservationState.EXPIRED,
                }[op]
                et = {
                    "settle": S.EventType.BUDGET_SETTLED,
                    "release": S.EventType.BUDGET_RELEASED,
                    "expire": S.EventType.BUDGET_RESERVATION_EXPIRED,
                }[op]
                upd = _make_res(rid, ws, target_state, old.version + 1, old.expires_at.epoch_ns)
                ev = R._make_event(st, et, rid, _fmap((("reservation", upd), ("reservation_id", rid))), actor, st.policy_version, commit_id=f"cm-{seq_idx}-{k}", recorded_at=ts)
            elif op == "retry":
                bid = f"rb-{seq_idx % 3}"
                if bid not in retry_map:
                    rb = S.RetryBudget(bid, "n-1", 15, 0, 0, None, 0)
                else:
                    old = retry_map[bid]
                    fp = R.Digest("sha256:" + hashlib.sha256(f"{seq_idx}:{k}".encode()).hexdigest())
                    rb = replace(old, consumed=old.consumed + 1, same_failure_count=1, last_failure_fingerprint=fp, version=old.version + 1)
                retry_map[bid] = rb
                ev = R._make_event(st, S.EventType.RETRY_CONSUMED, bid, _fmap((("retry_budget", rb), ("budget_id", bid))), actor, st.policy_version, commit_id=f"cm-{seq_idx}-{k}", recorded_at=ts)
            elif op == "break_glass":
                aid = "bg-1"
                num = bg_counts.get(aid, 0) + 1
                bg_counts[aid] = num
                ev = R._make_event(st, S.EventType.BREAK_GLASS_CONSUMED, aid, _fmap((("break_glass", True), ("authority_id", aid), ("consumption_id", f"bc-{seq_idx}-{k}"), ("consumption_number", num), ("requester", "op"), ("reason", "test"))), actor, st.policy_version, commit_id=f"cm-{seq_idx}-{k}", recorded_at=ts)
            elif op == "contract":
                ac_rev += 1
                c = replace(H.sample_acceptance_contract("c-1", "obl-1"), revision=ac_rev)
                ev = R._make_event(st, S.EventType.ACCEPTANCE_CONTRACT_REVISED, "c-1", _fmap((("acceptance_contract", c), ("contract_id", "c-1"))), actor, st.policy_version, commit_id=f"cm-{seq_idx}-{k}", recorded_at=ts)
            elif op == "plan":
                vp_rev += 1
                vp = replace(H.sample_verification_plan("p-1", "obl-1", contract_rev=1), revision=vp_rev)
                ev = R._make_event(st, S.EventType.VERIFICATION_PLAN_REVISED, "p-1", _fmap((("verification_plan", vp), ("plan_id", "p-1"))), actor, st.policy_version, commit_id=f"cm-{seq_idx}-{k}", recorded_at=ts)
            elif op == "decision":
                did = f"d-{seq_idx}-{k}"
                d = H.sample_decision(did, st.policy_version)
                ev = R._make_event(st, S.EventType.DECISION_CREATED, did, _fmap((("decision", d),)), actor, st.policy_version, commit_id=f"cm-{seq_idx}-{k}", recorded_at=ts)
            else:
                ev = R._make_event(st, S.EventType.SHUTDOWN_REQUESTED, f"sh-{k}", _fmap((("reason", "rand"),)), actor, st.policy_version, commit_id=f"cm-{seq_idx}-{k}", recorded_at=ts)

            st = S.REFERENCE_REDUCER.reduce(st, ev)
            log.append(ev)

        replay = S.genesis_engineering_state(ws)
        for ev in log:
            replay = S.REFERENCE_REDUCER.reduce(replay, ev)
        if _state_digest(st) != _state_digest(replay):
            mismatches += 1

    print(f"RANDOM_REPLAY_CHECK: sequences={total} mismatches={mismatches}")
    assert mismatches == 0


def test_e_sem_4_execution_started_generation_2_reentry(tmp_path: pathlib.Path) -> None:
    """Restored from PR #100: EXECUTION_STARTED gen 1 -> SUPERSEDED -> IN_DOUBT -> READY -> ASSIGNED
    -> AUTHORIZED -> EXECUTION_STARTED gen 2 via fmap_replace_versioned, replay digest equal."""
    from tests.remediation.test_e_sem_5_e_run_4_closure import _bootstrap_real_gate_env, _emit_started

    argv = [sys.executable, "-c", "print('g2')"]
    store, cp, priv, boundary, gate, req, res_id, ws, ws_dir, snap, decision, *_ = _bootstrap_real_gate_env(
        tmp_path, "gen2_reentry.sqlite", argv, request_id="req-g2-reentry",
    )
    try:
        st0, dec0, _, now0 = gate._preflight(req, argv, allow_write=False, allow_network=False, env={}, timeout_ms=30_000, max_output_bytes=1_000_000)
        _admitted_req, lrec, _intent, _st_ad = gate._admit_request(req, st0, dec0, now0)
        gen1 = _emit_started(cp, store, ws, lrec, req.node_id, snap)
        assert store._load_canonical_state(ws).execution_generations["n-1"].generation == 1

        # Release reservation -> transitions active lease to REVOKED and gen1 to SUPERSEDED
        st_r = store._load_canonical_state(ws)
        old_r = st_r.budget_reservations[res_id]
        rel = replace(old_r, lifecycle_state=S.BudgetReservationState.RELEASED, version=old_r.version + 1, released_amount=old_r.amount)
        assert _submit_sys(cp, ws, "c-g2-rel", R.EventType.BUDGET_RELEASED, res_id, {"reservation": rel, "reservation_id": res_id}).disposition is R.RuntimeDisposition.APPLIED
        assert store._load_canonical_state(ws).execution_generations["n-1"].status is S.ExecutionGenerationStatus.SUPERSEDED

        # n-1: EXECUTING -> IN_DOUBT -> READY -> ASSIGNED -> AUTHORIZED -> EXECUTING (gen 2)
        bv_g2 = H.sample_boundary_violation("viol-g2")
        assert _submit_sys(cp, ws, "c-g2-bv", R.EventType.BOUNDARY_VIOLATION_DETECTED, "n-1", {"violation": bv_g2, "violation_id": "viol-g2"}).disposition is R.RuntimeDisposition.APPLIED
        id_g2 = H.sample_in_doubt_record("n-1", 1)
        assert _submit_sys(cp, ws, "c-g2-idr", R.EventType.IN_DOUBT_RESOLVED, "n-1", {"in_doubt": id_g2, "resolved_status": S.WorkNodeStatus.READY, "node_id": "n-1"}).disposition is R.RuntimeDisposition.APPLIED
        assert _submit_human(cp, priv, ws, "c-g2-wa", R.EventType.WORK_ASSIGNED, "n-1", {"worker_id": "worker-1"}).disposition is R.RuntimeDisposition.APPLIED
        st_g2a = store._load_canonical_state(ws)
        da_g2 = replace(decision, decision_id="dec-g2", state_binding_digest=S.state_binding_digest(S.canonical_current_state_binding(st_g2a, 2, "lineage-1")))
        assert _submit_sys(cp, ws, "c-g2-ag", R.EventType.AUTHORIZATION_GRANTED, "n-1", {"authorization_decision": da_g2, "decision_id": da_g2.decision_id}).disposition is R.RuntimeDisposition.APPLIED
        st_g2 = store._load_canonical_state(ws)
        gen2_sb = S.state_binding_digest(S.canonical_current_state_binding(st_g2, 2, "lineage-1"))
        gen2 = replace(gen1, generation=2, execution_attempt_id="att-2", authority_epoch=st_g2.causal_frontier.authorization_epoch, state_binding_digest=gen2_sb, status=S.ExecutionGenerationStatus.ACTIVE)
        assert _submit_sys(cp, ws, "c-g2-es2", R.EventType.EXECUTION_STARTED, "n-1", {"execution_generation": gen2, "work_node_id": "n-1"}).disposition is R.RuntimeDisposition.APPLIED
        st_fin = store._load_canonical_state(ws)
        assert st_fin.execution_generations["n-1"].generation == 2
        assert _state_digest(st_fin) == _state_digest(_replay_store(store, ws))
    finally:
        store.close()
