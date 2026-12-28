"""PR 6a-3 tests: canonical AuthorizationDecision collector wrapping authorize_work_node."""
from __future__ import annotations

import pathlib
from dataclasses import replace

import pytest

import sclass_runtime_v6_0_1 as R
import sclass_semantics_v6_0_1 as S
from sclass.lifecycle.authority import activate_policy, record_approval
from sclass.lifecycle.collectors.authorization import (
    AuthorizationCollectorError,
    build_authorization_decision,
    submit_authorization,
)
from sclass.lifecycle.collectors.digests import digest_bytes
from sclass.lifecycle.collectors.snapshot import bootstrap_workspace_snapshot, collect_worktree_snapshot
from tests.block6.test_6a_snapshot import _init_git_repo
from tests.e2e import helpers as H
from tests.helpers.block6_authority import make_ephemeral_keyring


def _setup_auth_env(tmp_path: pathlib.Path, *, expired: bool = False):
    repo = tmp_path / "repo"
    _init_git_repo(repo)
    ring = make_ephemeral_keyring(extra_ids=("other-h", "exp-h"))
    store = R.TestSQLiteEventStore(str(tmp_path / "sclass.sqlite"))
    cp = R.SClassControlPlane(store)
    ring.register_on(cp, expired_ids=("exp-h",) if expired else ())
    ws = "ws-auth"
    bundle = ring.make_bundle(
        principal_directory={"human-1": "human", "other-h": "human", "verifier-1": "verifier", "assessor-1": "assessor"},
        principal_authority_ids={"human-1": "auth-human", "other-h": "auth-other", "verifier-1": "auth-verifier", "assessor-1": "auth-assessor"},
    )
    pol_base = H.make_minimal_policy("policy-1", "pol-1")
    profiles = dict(pol_base.risk_mapping.control_profiles.items())
    profiles[S.RiskTier.HIGH] = replace(profiles[S.RiskTier.HIGH], authorization_mode=S.AuthorizationMode.DUAL_APPROVAL)
    rm = replace(pol_base.risk_mapping, control_profiles=R.FrozenMap.from_items(tuple(profiles.items())))
    pol = replace(pol_base, risk_mapping=rm, authorization_rules=replace(pol_base.authorization_rules, lease_ttl_ms=600_000))
    assert activate_policy(cp, ws, bundle, pol, command_id="c-pol").disposition is R.RuntimeDisposition.APPLIED

    def pub(cid: str, et: R.EventType, agg: str, payload: dict):
        u = R.Command(command_id=cid, workspace_id=ws, actor=R.ActorIdentity("human-1", R.ActorKind.HUMAN, None), event_type=et, aggregate_id=agg, payload=R.FrozenMap.from_items(tuple(payload.items())), expected_head=cp.store.head(ws).hash, actor_signature=None)
        res = cp.submit(replace(u, actor_signature=bundle.sign_command(u)))  # type: ignore[misc]
        assert res.disposition is R.RuntimeDisposition.APPLIED, res

    obj = H.sample_objective(ws, "obj-1")
    obj = replace(obj, revisions=(replace(obj.revisions[0], snapshot=replace(obj.revisions[0].snapshot, policy_version="pol-1")),))
    pub("c-obj1", R.EventType.OBJECTIVE_CREATED, obj.objective_id, {"objective": obj})
    rev2 = replace(obj.revisions[0], revision_id="GENESIS", revision_number=2, parent_revision_id="rev-1")
    pub("c-obj2", R.EventType.OBJECTIVE_REVISED, obj.objective_id, {"objective": replace(obj, revisions=(obj.revisions[0], rev2))})

    snap = collect_worktree_snapshot(repo, workspace_id=ws, snapshot_id="snap-boot-1", target_policy_version="pol-1", created_at=S.UtcInstant(ring.now_ns))
    assert bootstrap_workspace_snapshot(cp, ws, snap, actor_id="human-1", sign_command=bundle.sign_command, command_id="c-snap").disposition is R.RuntimeDisposition.APPLIED  # type: ignore[arg-type]

    pub("c-rq", R.EventType.REQUIREMENT_DISCOVERED, "rq-1", {"requirement": H.sample_requirement("rq-1", "GENESIS")})
    pub("c-obl", R.EventType.OBLIGATION_CREATED, "obl-1", {"obligation": H.sample_obligation("obl-1", "obj-1", "contract-1"), "obligation_id": "obl-1"})
    pub("c-ac", R.EventType.ACCEPTANCE_CONTRACT_REVISED, "contract-1", {"acceptance_contract": H.sample_acceptance_contract("contract-1", "obl-1"), "contract_id": "contract-1"})
    pub("c-vp", R.EventType.VERIFICATION_PLAN_REVISED, "plan-1", {"verification_plan": H.sample_verification_plan("plan-1", "obl-1", 1), "plan_id": "plan-1"})

    st_pre_wg = store._load_canonical_state(ws)
    req_b = R.ResourceBudget(100, 100, 0, 60_000, 0, 0, 0, 0, 0, 0, 10)
    req_eff = S.RequestedEffect((), (), (), R.FrozenMap.from_items(), (), (), req_b, None)
    scope = S.EffectScope((), (), (), R.FrozenMap.from_items(), "work", (), (), req_b)
    node = S.WorkNode("n-1", "obl-1", frozenset({"obl-1"}), "Auto node", S.ActionType.CODE_READ, req_eff, scope, 100, 50, S.WorkNodeStatus.READY, S.Idempotency.IDEMPOTENT, None, "retry-1", S.RiskTier.LOW, 1, "lineage-1")
    node_non_auto = replace(node, node_id="n-2", action_description="Non-auto node", effective_risk_tier=S.RiskTier.HIGH)
    wg = S.WorkGraph("wg-1", st_pre_wg.work_graph.objective_revision, st_pre_wg.work_graph.obligation_graph_revision, st_pre_wg.work_graph.policy_version, "wm-1", S.SemanticGraph(("n-1", "n-2"), ()), R.FrozenMap.from_items((("n-1", node), ("n-2", node_non_auto))))
    pub("c-wg", R.EventType.WORKGRAPH_REVISED, "wg-1", {"work_graph": wg})
    pub("c-wa1", R.EventType.WORK_ASSIGNED, "n-1", {"worker_id": "worker-1"})
    pub("c-wa2", R.EventType.WORK_ASSIGNED, "n-2", {"worker_id": "worker-2"})
    return ring, store, cp, ws, bundle, pol, snap


def _build_dec(ring, store, ws, nid="n-1", did="dec-1", principal="human-1", worker_identity="worker-1", approval_set_id=None):
    st = store._load_canonical_state(ws)
    return build_authorization_decision(
        st,
        decision_id=did,
        work_node_id=nid,
        request_content_digest=digest_bytes(b"req-content"),
        principal=principal,
        worker_identity=worker_identity,
        capability_attestation_digest=digest_bytes(b"cap-att"),
        rationale="canonical authorization",
        issued_at=S.UtcInstant(ring.now_ns - 1_000_000_000),
        expires_at=S.UtcInstant(ring.now_ns + 60_000_000_000),
        approval_set_id=approval_set_id,
    )



def test_authorize_auto_applied_real_path(tmp_path: pathlib.Path) -> None:
    ring, store, cp, ws, bundle, _, _ = _setup_auth_env(tmp_path)
    try:
        dec1 = _build_dec(ring, store, ws, nid="n-1", did="dec-auto-1")
        r1 = submit_authorization(cp, ws, command_id="c-auth-1", actor_id="human-1", sign_command=bundle.sign_command, decision=dec1)  # type: ignore[arg-type]
        assert r1.disposition is R.RuntimeDisposition.APPLIED
    finally:
        store.close()


def test_authorize_non_auto_applied_real_path(tmp_path: pathlib.Path) -> None:
    ring, store, cp, ws, bundle, pol, _ = _setup_auth_env(tmp_path)
    try:
        dec2_pre = _build_dec(ring, store, ws, nid="n-2", did="dec-nonauto-2", worker_identity="worker-2", approval_set_id="aset-2")
        target = S.authorization_target_digest(dec2_pre)
        t0 = S.UtcInstant(ring.now_ns - 1_000_000_000)
        t1 = S.UtcInstant(ring.now_ns + 60_000_000_000)
        prof_h = pol.risk_mapping.control_profiles[S.RiskTier.HIGH]
        req_n = 1 if prof_h.authorization_mode is S.AuthorizationMode.HUMAN_APPROVAL else int(pol.approval_quorums.get(S.ApprovalKind.DUAL_AUTHORIZATION, 2))
        u_a1 = S.ApprovalRecord("app-auth-2a", S.ApprovalKind.DUAL_AUTHORIZATION, "human-1", "human", ws, target, pol.policy_version, S.effect_scope_digest(dec2_pre.effect_scope), t0, t1, R.SignatureBlock("ed25519", "human-1", "root", "c1", b""))
        r_a1 = replace(u_a1, signature=ring.sign_approval_with(ring.human_priv, "human-1", u_a1))
        sv1 = S.SignatureVerificationRecord("app-auth-2a", S.approval_signed_payload_digest(r_a1), S.signature_block_digest(r_a1.signature), "human-1", S.SignatureVerificationResult.VALID, S.UtcInstant(ring.now_ns))
        u_a2 = S.ApprovalRecord("app-auth-2b", S.ApprovalKind.DUAL_AUTHORIZATION, "other-h", "human", ws, target, pol.policy_version, S.effect_scope_digest(dec2_pre.effect_scope), t0, t1, R.SignatureBlock("ed25519", "other-h", "root", "c1", b""))
        r_a2 = replace(u_a2, signature=ring.sign_approval_with(ring.extra_privs["other-h"], "other-h", u_a2))
        sv2 = S.SignatureVerificationRecord("app-auth-2b", S.approval_signed_payload_digest(r_a2), S.signature_block_digest(r_a2.signature), "other-h", S.SignatureVerificationResult.VALID, S.UtcInstant(ring.now_ns))
        recs = (r_a1,) if req_n == 1 else (r_a1, r_a2)
        aset = S.ApprovalSet("aset-2", S.ApprovalKind.DUAL_AUTHORIZATION, ws, target, pol.policy_version, S.effect_scope_digest(dec2_pre.effect_scope), req_n, recs, "requester")
        assert record_approval(cp, ws, command_id="c-rec-app-2a", actor_id="human-1", sign_command=bundle.sign_command, approval_record=r_a1, approval_set=aset, signature_verification=sv1).disposition is R.RuntimeDisposition.APPLIED  # type: ignore[arg-type]
        if req_n > 1:
            assert record_approval(cp, ws, command_id="c-rec-app-2b", actor_id="other-h", sign_command=lambda c: ring.sign_command_with(ring.extra_privs["other-h"], "other-h", c), approval_record=r_a2, signature_verification=sv2).disposition is R.RuntimeDisposition.APPLIED
        r2 = submit_authorization(cp, ws, command_id="c-auth-2", actor_id="human-1", sign_command=bundle.sign_command, decision=dec2_pre)  # type: ignore[arg-type]
        assert r2.disposition is R.RuntimeDisposition.APPLIED
    finally:
        store.close()


def test_authorize_unsigned_denied(tmp_path: pathlib.Path) -> None:
    ring, store, cp, ws, bundle, _, _ = _setup_auth_env(tmp_path)
    try:
        dec = _build_dec(ring, store, ws, nid="n-1", did="dec-unsig")
        res = submit_authorization(cp, ws, command_id="c-unsig", actor_id="human-1", sign_command=lambda _c: R.SignatureBlock("ed25519", "human-1", "root", "c1", b"x" * 64), decision=dec)
        assert res.disposition is R.RuntimeDisposition.DENIED
    finally:
        store.close()


def test_authorize_expired_key_denied(tmp_path: pathlib.Path) -> None:
    ring, store, cp, ws, bundle, _, _ = _setup_auth_env(tmp_path, expired=True)
    try:
        exp_dec = _build_dec(ring, store, ws, nid="n-1", did="dec-exp", principal="exp-h")
        res = submit_authorization(cp, ws, command_id="c-exp", actor_id="exp-h", sign_command=lambda c: ring.sign_command_with(ring.extra_privs["exp-h"], "exp-h", c), decision=exp_dec)
        assert res.disposition is R.RuntimeDisposition.DENIED
    finally:
        store.close()


def test_authorize_wrong_node_denied(tmp_path: pathlib.Path) -> None:
    ring, store, cp, ws, bundle, _, _ = _setup_auth_env(tmp_path)
    try:
        dec = _build_dec(ring, store, ws, nid="n-1", did="dec-wn")
        wrong_node = replace(dec, proposal_id="n-other")
        res = submit_authorization(cp, ws, command_id="c-wn", actor_id="human-1", sign_command=bundle.sign_command, decision=wrong_node)  # type: ignore[arg-type]
        assert res.disposition is R.RuntimeDisposition.DENIED
    finally:
        store.close()


def test_authorize_stale_head_denied(tmp_path: pathlib.Path) -> None:
    ring, store, cp, ws, bundle, _, _ = _setup_auth_env(tmp_path)
    try:
        dec = _build_dec(ring, store, ws, nid="n-1", did="dec-stale")
        stale = submit_authorization(cp, ws, command_id="c-stale", actor_id="human-1", sign_command=bundle.sign_command, decision=dec, expected_head=S.genesis_engineering_state(ws).event_head_hash)  # type: ignore[arg-type]
        assert stale.disposition is R.RuntimeDisposition.STALE_HEAD
    finally:
        store.close()


def test_authorize_replayed_command_id_different_content_denied(tmp_path: pathlib.Path) -> None:
    ring, store, cp, ws, bundle, _, _ = _setup_auth_env(tmp_path)
    try:
        dec = _build_dec(ring, store, ws, nid="n-1", did="dec-rep")
        assert submit_authorization(cp, ws, command_id="c-ok-rep", actor_id="human-1", sign_command=bundle.sign_command, decision=dec).disposition is R.RuntimeDisposition.APPLIED  # type: ignore[arg-type]
        dec_diff = replace(dec, rationale="different-rationale")
        with pytest.raises(ValueError, match="different content"):
            submit_authorization(cp, ws, command_id="c-ok-rep", actor_id="human-1", sign_command=bundle.sign_command, decision=dec_diff)  # type: ignore[arg-type]
    finally:
        store.close()


def test_authorize_actor_without_authority_denied(tmp_path: pathlib.Path) -> None:
    ring, store, cp, ws, bundle, _, _ = _setup_auth_env(tmp_path)
    try:
        dec = _build_dec(ring, store, ws, nid="n-1", did="dec-other")
        res = submit_authorization(cp, ws, command_id="c-other", actor_id="other-h", sign_command=lambda c: ring.sign_command_with(ring.extra_privs["other-h"], "other-h", c), decision=dec)
        assert res.disposition is R.RuntimeDisposition.DENIED
    finally:
        store.close()


def test_authorize_tampered_decision_digests_denied(tmp_path: pathlib.Path) -> None:
    ring, store, cp, ws, bundle, _, _ = _setup_auth_env(tmp_path)
    try:
        dec = _build_dec(ring, store, ws, nid="n-1", did="dec-tamp")
        tampered = replace(dec, control_profile_digest=S.Digest(digest_bytes(b"tampered-cp")))
        res = submit_authorization(cp, ws, command_id="c-tamp", actor_id="human-1", sign_command=bundle.sign_command, decision=tampered)  # type: ignore[arg-type]
        assert res.disposition is R.RuntimeDisposition.DENIED
    finally:
        store.close()


def test_authorize_caller_supplied_frontier_or_lineage_denied(tmp_path: pathlib.Path) -> None:
    ring, store, cp, ws, bundle, _, _ = _setup_auth_env(tmp_path)
    try:
        dec = _build_dec(ring, store, ws, nid="n-1", did="dec-cf")
        with pytest.raises(AuthorizationCollectorError):
            submit_authorization(cp, ws, command_id="c-cf", actor_id="human-1", sign_command=bundle.sign_command, decision=dec, causal_frontier="bad")  # type: ignore[arg-type]
        with pytest.raises(AuthorizationCollectorError):
            submit_authorization(cp, ws, command_id="c-lin", actor_id="human-1", sign_command=bundle.sign_command, decision=dec, governing_budget_lineage="bad")  # type: ignore[arg-type]
        with pytest.raises(TypeError):
            submit_authorization(cp, ws, command_id="c-sb", actor_id="human-1", sign_command=bundle.sign_command, decision=dec, state_binding_digest="bad")  # type: ignore[arg-type]
    finally:
        store.close()
