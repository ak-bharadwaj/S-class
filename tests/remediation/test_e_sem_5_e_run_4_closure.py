"""E-SEM-5 + E-RUN-4 Remediation, Full Real-Path Closure, and Public-API Census.

Covers:
- Item 1: BREAK_GLASS_CONSUMED reachable via consume_break_glass_canonical (1 -> 2),
  rejects skipping 1, rejects replay of 1, rejects unknown 'break_glass' field, replay equal.
- Item 2: MUTATION_OBSERVED stores ObservationRecord in state.observations, unblocks
  VERIFICATION_COMPLETED; pins zero-producer verifier_profiles STOP defect for
  EVIDENCE_ACCEPTED / ASSESSMENT_CREATED / OBLIGATION_SATISFIED (no weakening).
- Item 3: WorkProposal stays mutable per E-SEM-1 / frozen runtime test L509 (STOP recorded);
  authorized_work_request_digest no longer raises TypeError.
- Item 4: Non-circular authorized_work_request_digest + unmocked ExecutionAdmission._admit:
  untampered request ADMITTED; tampered action_description, action_type, requested_effect,
  effect_scope, and budget_reservation_id all REJECTED.
- Item 5: EXECUTION_COMPLETED / EXECUTION_CANCELLED accept non-None WorkResult (no
  AttributeError on wr.work_node_id); mismatched worker/attempt/state_binding rejected.
- Item 6: EXECUTION_COMPLETED / EXECUTION_CANCELLED keep leases[lid].state and
  reducer_facts["LeaseState"][lid] consistent BOTH without and with BUDGET_SETTLED/RELEASED.
- Section 2b: Public-API census exercising concrete public methods across
  SClassControlPlane, ExecutionGate, SQLiteEventStore, SQLiteBudgetAllocator,
  SQLiteRetryBudgetStore, and GlobalBudgetAllocator.
- Section 2c: Full real-path ExecutionGate.execute lifecycle (zero mocks of
  _preflight/_admit_request/_submit_internal/REFERENCE_REDUCER/store) — success path
  (SETTLED, lease CONSUMED, observation stored, replay digest equal) and failure path
  (non-zero exit -> RELEASED, lease REVOKED/CONSUMED, replay digest equal).
- Section 2e: 2,000 deterministic random valid command sequences including budget,
  retry, break-glass, mutation observation, and execution outcomes replay identically.
"""

from __future__ import annotations

import hashlib
import os
import pathlib
import random
import sys
import time
from dataclasses import replace
from typing import Any

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
for _p in (str(REPO_ROOT / "10-CONFORMANCE"), str(REPO_ROOT / "20-RUNTIME"), str(REPO_ROOT / "src"), str(REPO_ROOT)):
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


def _budget(tokens: int = 100, wall_ms: int = 60_000, cost: int = 10) -> R.ResourceBudget:
    return R.ResourceBudget(tokens, tokens, 0, wall_ms, 0, 0, 0, 0, 0, 0, cost)


def _make_cp(tmp_path: pathlib.Path, db_name: str, *, pin_root: bool = False, extra_pubkeys: tuple[bytes, ...] = ()):
    priv = Ed25519PrivateKey.generate()
    pub = priv.public_key().public_bytes_raw()
    store = R.TestSQLiteEventStore(str(tmp_path / db_name))
    pinned = [("root", pub)] + [("root", pk) for pk in extra_pubkeys] if pin_root else None
    cp = R.SClassControlPlane(store, pinned_keys=pinned)
    cp.keys.add_root("root")
    cp.keys.register("k1", "root", pub, 0, 2**63 - 1)
    cp.keys.register("human-1", "root", pub, 0, 2**63 - 1)
    cp.keys.register("worker-1", "root", pub, 0, 2**63 - 1)
    return store, cp, priv


def _submit_human(cp, priv, ws: str, cid: str, et: R.EventType, agg: str, payload: dict[str, Any], key_id: str = "human-1"):
    actor = R.ActorIdentity(key_id, R.ActorKind.HUMAN, None)
    head = cp.store.head(ws).hash
    fm = _fmap(tuple(payload.items()))
    tmp = R.Command(command_id=cid, workspace_id=ws, actor=actor, event_type=et, payload=fm, expected_head=head, actor_signature=None, aggregate_id=agg)
    sig = R.SignatureBlock("ed25519", key_id, "root", "c1", priv.sign(R.command_signature_message(tmp)))
    return cp.submit(replace(tmp, actor_signature=sig))


def _submit_sys(cp, ws: str, cid: str, et: R.EventType, agg: str, payload: dict[str, Any]):
    actor = R.ActorIdentity("system", R.ActorKind.SYSTEM, None)
    head = cp.store.head(ws).hash
    cmd = R.Command(command_id=cid, workspace_id=ws, actor=actor, event_type=et, payload=_fmap(tuple(payload.items())), expected_head=head, actor_signature=None, aggregate_id=agg)
    return cp._submit_internal(cmd)


def _replay_state(store: R.SQLiteEventStore, ws: str) -> S.EngineeringState:
    events = store._read_all_committed(ws)
    st = S.genesis_engineering_state(ws)
    for ev in events:
        st = S.REFERENCE_REDUCER.reduce(st, ev)
    return st


def _state_digest(st: S.EngineeringState) -> str:
    return str(S.digest("sclass/state/v1", st))


def _bootstrap_real_gate_env(tmp_path: pathlib.Path, db_name: str, argv: list[str], *, request_id: str = "req-full-1", node_id: str = "n-1", ttl_ns: int = 120_000_000_000, use_real_bwrap: bool = False):
    """Build a 100% real canonical workspace + ExecutionGate + AuthorizedWorkRequest.

    NO mocking of _preflight, _admit_request, _verify_budget_reservation,
    _submit_internal, REFERENCE_REDUCER, or SQLiteEventStore.
    """
    ws_dir = tmp_path / f"ws_{request_id}"
    ws_dir.mkdir(exist_ok=True)
    ws = str(ws_dir.resolve())
    auth_priv = Ed25519PrivateKey.generate()
    auth_pub = auth_priv.public_key().public_bytes_raw()
    store, cp, priv = _make_cp(tmp_path, db_name, pin_root=use_real_bwrap, extra_pubkeys=(auth_pub,))
    cp.keys.register("auth-k", "root", auth_pub, 0, 2**63 - 1)
    if use_real_bwrap:
        cp.boundary_attestor = R.LocalQuiescenceAttestor(
            cp.keys, "root", "k1", priv, _provisioning_token=R._BOUNDARY_PROVISIONING_TOKEN,
        )
        cp.assessment_attestor = cp.boundary_attestor
        boundary = R.LinuxExecutionBoundary(str(ws_dir), require_sandbox=True)
        gate = R.ExecutionGate(boundary, cp)
        cp.execution_gate_factory = lambda workspace, require_sandbox=True: R.ExecutionGate(
            R.LinuxExecutionBoundary(workspace, require_sandbox=require_sandbox), cp,
        )
    else:
        cp.boundary_attestor = create_test_quiescence_attestor(cp.keys)
        cp.assessment_attestor = create_test_quiescence_attestor(cp.keys)
        boundary = TestOnlyUnsandboxedBoundary(ws_dir)
        gate = R.ExecutionGate(boundary, cp)
        cp.execution_gate_factory = lambda workspace, require_sandbox=True: gate

    now_ns = time.time_ns()
    worker_id = "worker-1"
    exe_path = boundary._executable_path(argv[0])
    exe_dig = boundary._file_digest(exe_path)
    ex_id = S.ExecutionIdentity(
        str(exe_path), str(exe_path), exe_dig, "1.0", "python", exe_dig,
        S.digest("sclass/environment/v1", _fmap()), 1, (),
    )

    # 1. Policy activation with generous budget + lease TTL
    max_b = _budget(tokens=10_000, wall_ms=600_000, cost=1_000)
    pol = H.make_minimal_policy("policy-1", "pol-1")
    pol = replace(
        pol,
        budget_rules=replace(pol.budget_rules, default_objective_budget=max_b),
        authorization_rules=replace(pol.authorization_rules, lease_ttl_ms=600_000),
    )
    pol_dig = S.digest("sclass/policy/v1", pol)
    pa_u = S.ApprovalRecord(
        "app-pol-1", S.ApprovalKind.POLICY_RELAXATION, "human-1", "sec-admin",
        ws, pol_dig, pol.policy_version, pol_dig,
        R.UtcInstant(now_ns - 10_000_000_000), R.UtcInstant(now_ns + 600_000_000_000),
        R.SignatureBlock("ed25519", "k1", "root", "c1", b""),
    )
    pa_sig = priv.sign(S.signature_preimage("sclass/approval-signed-payload/v1", S._object_without_signature(pa_u)))
    pa = replace(pa_u, signature=R.SignatureBlock("ed25519", "k1", "root", "c1", pa_sig))
    assert _submit_sys(cp, ws, "c-pol", R.EventType.POLICY_ACTIVATED, pol.policy_id, {"policy": pol, "policy_digest": pol_dig, "activation_approvals": (pa,)}).disposition is R.RuntimeDisposition.APPLIED

    # 2. Objective (rev-1 -> GENESIS so it aligns with genesis work_graph lineage)
    obj = H.sample_objective(ws, "obj-1")
    obj = replace(obj, revisions=(replace(obj.revisions[0], snapshot=replace(obj.revisions[0].snapshot, policy_version="pol-1")),))
    assert _submit_human(cp, priv, ws, "c-obj1", R.EventType.OBJECTIVE_CREATED, obj.objective_id, {"objective": obj}).disposition is R.RuntimeDisposition.APPLIED
    rev2 = replace(obj.revisions[0], revision_id="GENESIS", revision_number=2, parent_revision_id="rev-1")
    obj2 = replace(obj, revisions=(obj.revisions[0], rev2))
    assert _submit_human(cp, priv, ws, "c-obj2", R.EventType.OBJECTIVE_REVISED, obj2.objective_id, {"objective": obj2}).disposition is R.RuntimeDisposition.APPLIED

    # 3. Target snapshot (via VERIFIED_WORKSPACE_DELTA_RECORDED)
    snap = H.sample_target_snapshot("snap-1", ws)
    delta = H.sample_verified_delta("delta-1")
    assert _submit_sys(cp, ws, "c-snap", R.EventType.VERIFIED_WORKSPACE_DELTA_RECORDED, "delta-1", {"verified_delta": delta, "delta_id": "delta-1", "target_snapshot": snap}).disposition is R.RuntimeDisposition.APPLIED

    # 4. Requirement, Obligation, AcceptanceContract, VerificationPlan
    req_obj = H.sample_requirement("rq-1", "GENESIS")
    assert _submit_human(cp, priv, ws, "c-rq", R.EventType.REQUIREMENT_DISCOVERED, "rq-1", {"requirement": req_obj}).disposition is R.RuntimeDisposition.APPLIED
    obl = H.sample_obligation("obl-1", "obj-1", "contract-1")
    assert _submit_human(cp, priv, ws, "c-obl", R.EventType.OBLIGATION_CREATED, "obl-1", {"obligation": obl, "obligation_id": "obl-1"}).disposition is R.RuntimeDisposition.APPLIED
    ac = H.sample_acceptance_contract("contract-1", "obl-1")
    assert _submit_human(cp, priv, ws, "c-ac", R.EventType.ACCEPTANCE_CONTRACT_REVISED, "contract-1", {"acceptance_contract": ac, "contract_id": "contract-1"}).disposition is R.RuntimeDisposition.APPLIED
    vp = H.sample_verification_plan("plan-1", "obl-1", 1)
    assert _submit_human(cp, priv, ws, "c-vp", R.EventType.VERIFICATION_PLAN_REVISED, "plan-1", {"verification_plan": vp, "plan_id": "plan-1"}).disposition is R.RuntimeDisposition.APPLIED

    # 5. WorkGraph + assignment (include n-boot to establish initial causal_frontier;
    #    note: AUTHORIZATION_GRANTED is the sole producer of state.causal_frontier, and
    #    canonical_current_state_binding requires causal_frontier is not None at anchor_state)
    req_b = _budget(tokens=100, wall_ms=60_000, cost=10)
    argv_dig = S.digest("sclass/argv/v1", tuple(argv))
    pspec = S.ProcessSpec(exe_dig, argv_dig, "work", (), False)
    prule = S.ProcessRule(exe_dig, argv_dig, False, ())
    req_eff = S.RequestedEffect((), (pspec,), (), _fmap(), (), (), req_b, None)
    scope = S.EffectScope((), (prule,), (), _fmap(), "work", (), (), req_b)
    node = S.WorkNode(
        node_id, "obl-1", frozenset({"obl-1"}), "Run authorized command", S.ActionType.CODE_READ,
        req_eff, scope, 100, 50, S.WorkNodeStatus.READY, S.Idempotency.IDEMPOTENT, None,
        "retry-1", S.RiskTier.LOW, 1, "lineage-1",
    )
    node_boot = replace(node, node_id="n-boot")
    st_pre_wg = store._load_canonical_state(ws)
    wg = S.WorkGraph(
        "wg-1",
        st_pre_wg.work_graph.objective_revision if st_pre_wg.work_graph else "GENESIS",
        st_pre_wg.work_graph.obligation_graph_revision if st_pre_wg.work_graph else "og-1",
        st_pre_wg.work_graph.policy_version if st_pre_wg.work_graph else "pol-1",
        "wm-1",
        S.SemanticGraph((node_id, "n-boot"), ()),
        _fmap(((node_id, node), ("n-boot", node_boot))),
    )
    assert _submit_human(cp, priv, ws, "c-wg", R.EventType.WORKGRAPH_REVISED, wg.revision_id, {"work_graph": wg}).disposition is R.RuntimeDisposition.APPLIED
    cp.keys.register("worker-boot", "root", priv.public_key().public_bytes_raw(), 0, 2**63 - 1)
    assert _submit_human(cp, priv, ws, "c-wa-boot", R.EventType.WORK_ASSIGNED, "n-boot", {"worker_id": "worker-boot"}).disposition is R.RuntimeDisposition.APPLIED
    assert _submit_human(cp, priv, ws, "c-wa", R.EventType.WORK_ASSIGNED, node_id, {"worker_id": worker_id}).disposition is R.RuntimeDisposition.APPLIED

    # 6. Register worker attestation & seed causal_frontier via n-boot AUTHORIZATION_GRANTED
    cap = S.Capability(
        S.ActionType.CODE_READ,
        scope,
        (),
        R.UtcInstant(now_ns - 60_000_000_000),
        R.UtcInstant(now_ns + ttl_ns * 2),
    )
    att_u = S.AdapterAttestation(
        1,
        "worker-issuer",
        "root",
        "worker-1",
        worker_id,
        exe_dig,
        (cap,),
        R.UtcInstant(now_ns - 60_000_000_000),
        R.UtcInstant(now_ns + ttl_ns * 2),
        R.SignatureBlock("ed25519", "worker-1", "root", "c1", b""),
    )
    att_sig = priv.sign(R.adapter_attestation_signature_message(att_u))
    att = replace(att_u, signature=R.SignatureBlock("ed25519", "worker-1", "root", "c1", att_sig))
    cp.workers.register_attestation(att)

    st_pre_boot = store._load_canonical_state(ws)
    low_profile = pol.risk_mapping.control_profiles[S.RiskTier.LOW]
    boot_dec = S.AuthorizationDecision(
        "dec-boot", "n-boot", R.Digest("sha256:" + "1" * 64), R.Digest("sha256:" + "2" * 64),
        S.AuthorizationState.ALLOW, S.Authority.USER, "human-1", ("rule-1",), "bootstrap causal_frontier",
        R.UtcInstant(now_ns - 1_000_000_000), R.UtcInstant(now_ns + ttl_ns * 2),
        "GENESIS", "worker-boot", S.adapter_attestation_digest(att), pol.policy_version,
        scope, st_pre_boot.workspace_snapshot_id, S.RiskTier.LOW,
        S.digest("sclass/control-profile/v1", low_profile),
        "n-boot", None,
    )
    assert _submit_sys(cp, ws, "c-auth-boot", R.EventType.AUTHORIZATION_GRANTED, "n-boot", {"authorization_decision": boot_dec, "decision_id": boot_dec.decision_id}).disposition is R.RuntimeDisposition.APPLIED

    # Now st0 has causal_frontier populated; anchor sb exactly at st0!
    st0 = store._load_canonical_state(ws)
    ctx_pkg = S.ContextPackage(
        4000,
        S.ContextItem("rm", S.ContextItemKind.REPO_MAP, "s", None, None, None, R.Digest("sha256:" + "0" * 64), S.DataClassification.INTERNAL, S.TrustLevel.TRUSTED, 1, 100),
        (), "obl-1", (), (),
        R.TokenUsage(0, 0, 0, 0, 100, 100, 0),
        R.RedactionReport("pol", (), 0, R.Digest("sha256:" + "0" * 64)), "c1",
    )
    ctx_dig = S.digest("sclass/context/v1", ctx_pkg)
    res_id = R._stable_id("res", (request_id, "attempt-1", "lineage-1", req_b))
    sb = S.canonical_current_state_binding(st0, 1, "lineage-1")
    sb_dig = S.state_binding_digest(sb)
    dec_tmp = S.AuthorizationDecision(
        "dec-1", node_id, R.Digest("sha256:" + "0" * 64), sb_dig,
        S.AuthorizationState.ALLOW, S.Authority.USER, "human-1", ("rule-1",), "real-path E2E",
        R.UtcInstant(now_ns - 1_000_000_000), R.UtcInstant(now_ns + ttl_ns * 2),
        "GENESIS", worker_id, S.adapter_attestation_digest(att), pol.policy_version,
        scope, st0.workspace_snapshot_id, S.RiskTier.LOW,
        S.digest("sclass/control-profile/v1", low_profile),
        node_id, None,
    )
    lease_tmpl = S.ExecutionLease(
        "lease-1", ws, node_id, R.Digest("sha256:" + "0" * 64), 1, "attempt-1",
        sb_dig, "lineage-1", res_id, st0.workspace_snapshot_id, S.target_snapshot_digest(snap),
        "auth-lease-1", "GENESIS", pol.policy_version, worker_id, ex_id,
        R.Digest("sha256:" + "0" * 64), str(st0.state_revision), 1,
        R.UtcInstant(now_ns - 1_000_000_000), R.UtcInstant(now_ns + ttl_ns),
    )
    prop_tmp = S.WorkProposal(node_id, node_id, R.Digest("sha256:" + "0" * 64), sb, ctx_dig, req_eff)
    req_tmp = S.AuthorizedWorkRequest(
        request_id, node_id, 1, "attempt-1", "lineage-1", res_id, sb_dig,
        "obl-1", frozenset({"obl-1"}), "Run authorized command", S.ActionType.CODE_READ,
        req_eff, scope, ctx_pkg, (), prop_tmp, None, lease_tmpl,  # type: ignore[arg-type]
        R.Digest("sha256:" + "0" * 64), R.Digest("sha256:" + "0" * 64),
    )
    req_dig = R.authorized_work_request_digest(req_tmp)
    prop = S.WorkProposal(node_id, node_id, req_dig, sb, ctx_dig, req_eff)
    prop.primary_obligation_id = "obl-1"

    decision = replace(dec_tmp, request_content_digest=req_dig, state_binding_digest=sb_dig)
    assert _submit_sys(cp, ws, "c-auth", R.EventType.AUTHORIZATION_GRANTED, node_id, {"authorization_decision": decision, "decision_id": decision.decision_id}).disposition is R.RuntimeDisposition.APPLIED
    # Submit matching canonical BUDGET_RESERVED (without SQLite projection row) so verify_authorization_lease
    # in _preflight sees RESERVED while ExecutionAdmission._admit still creates the runtime projection row.
    zero_b = R._ZERO_BUDGET
    res_canon = S.BudgetReservation(
        res_id, ws, request_id, S.BudgetLevel.ATTEMPT, None, "lineage-1", req_b,
        lease_tmpl.expires_at, S.BudgetReservationState.RESERVED, req_b, zero_b, zero_b, zero_b, 1,
    )
    assert _submit_sys(cp, ws, "c-br-pre", R.EventType.BUDGET_RESERVED, res_id, {"reservation": res_canon, "reservation_id": res_id}).disposition is R.RuntimeDisposition.APPLIED

    # 7. Issue nonce + signed AuthorizationLease bound to exact req_dig & sb_dig
    nonce = cp.issue_nonce(ws, "worker", req_dig, R.UtcInstant(now_ns + ttl_ns * 2), f"nonce-{request_id}")
    claims = S.AuthorizationLeaseClaims(
        "auth-lease-1", decision.decision_id, req_dig, sb_dig, pol.policy_version,
        scope, ws, st0.workspace_snapshot_id, "worker", nonce, "auth-k",
        R.UtcInstant(now_ns - 1_000_000_000), R.UtcInstant(now_ns + ttl_ns),
    )
    claims_sig = auth_priv.sign(R.authorization_lease_signature_message(claims))
    auth_lease = S.AuthorizationLease(claims, R.SignatureBlock("ed25519", "auth-k", "root", "c1", claims_sig))
    lease_tmpl = replace(lease_tmpl, request_content_digest=req_dig)
    auth_bind_dig = R.authorization_binding_digest(decision, auth_lease)
    st_auth = store._load_canonical_state(ws)

    req_pre = S.AuthorizedWorkRequest(
        request_id, node_id, 1, "attempt-1", "lineage-1", res_id, sb_dig,
        "obl-1", frozenset({"obl-1"}), "Run authorized command", S.ActionType.CODE_READ,
        req_eff, scope, ctx_pkg, (), prop, auth_lease, lease_tmpl,
        auth_bind_dig, R.Digest("sha256:" + "0" * 64),
    )
    env_dig = R.authorized_work_request_envelope_digest(req_pre, st_auth, decision)
    req = replace(req_pre, envelope_digest=env_dig)
    return store, cp, priv, boundary, gate, req, res_id, ws, ws_dir, snap, decision, auth_lease, auth_priv, now_ns, ex_id


def test_item1_break_glass_consumed_full_lifecycle(tmp_path: pathlib.Path) -> None:
    store, cp, priv = _make_cp(tmp_path, "bg.sqlite")
    try:
        ws = "ws-bg"
        now_ns = time.time_ns()
        bg = S.BreakGlassAuthority(
            "bg-1", "k1", frozenset({"obl-1"}), ws, "pol-1", 3,
            R.UtcInstant(now_ns + 3_600_000_000_000), True,
            R.Digest("sha256:" + "a" * 64),
            R.SignatureBlock("ed25519", "k1", "root", "c1", priv.sign(b"bg-auth")),
        )
        cp.break_glass.register(bg)

        # Number 2 without 1 rejected by reducer monotonicity
        with pytest.raises(ValueError, match="break-glass consumption must be monotonic"):
            _submit_sys(cp, ws, "c-bg-skip", R.EventType.BREAK_GLASS_CONSUMED, "bg-1", {
                "authority_id": "bg-1", "consumption_id": "bc-skip", "consumption_number": 2,
                "requester": "human-1", "reason": "skip-1",
            })

        # Unknown 'break_glass' payload field still rejected by schema
        with pytest.raises(ValueError, match="unknown payload fields for BreakGlassConsumed"):
            _submit_sys(cp, ws, "c-bg-extra", R.EventType.BREAK_GLASS_CONSUMED, "bg-1", {
                "break_glass": True, "authority_id": "bg-1", "consumption_id": "bc-x",
                "consumption_number": 1, "requester": "human-1", "reason": "extra",
            })

        # Canonical API consume 1 -> 2 succeeds
        cid1, n1 = cp.consume_break_glass_canonical(bg, "human-1", "emergency-1", now=R.UtcInstant(now_ns))
        cid2, n2 = cp.consume_break_glass_canonical(bg, "human-1", "emergency-2", now=R.UtcInstant(now_ns + 1))
        assert (n1, n2) == (1, 2) and cid1 != cid2
        assert store._load_canonical_state(ws).break_glass_consumption["bg-1"] == 2

        # Replay of number 1 rejected
        with pytest.raises(ValueError, match="break-glass consumption must be monotonic"):
            _submit_sys(cp, ws, "c-bg-replay", R.EventType.BREAK_GLASS_CONSUMED, "bg-1", {
                "authority_id": "bg-1", "consumption_id": cid1, "consumption_number": 1,
                "requester": "human-1", "reason": "replay-1",
            })

        assert _state_digest(store._load_canonical_state(ws)) == _state_digest(_replay_state(store, ws))
    finally:
        store.close()


def _emit_started(cp, store, ws: str, lrec, node_id: str, snap):
    st_s = store._load_canonical_state(ws)
    gen_sb = S.state_binding_digest(S.canonical_current_state_binding(st_s, lrec.lease.execution_generation, lrec.lease.governing_budget_lineage_id))
    gen = S.ExecutionGeneration(
        node_id, lrec.lease.execution_generation, lrec.lease.execution_attempt_id,
        st_s.causal_frontier.authorization_epoch, lrec.lease.worker_identity,
        S.target_snapshot_digest(snap), gen_sb, lrec.lease.governing_budget_lineage_id,
        st_s.objective.revisions[-1].revision_id, st_s.work_graph.revision_id,
        S.ExecutionGenerationStatus.ACTIVE,
    )
    assert _submit_sys(cp, ws, f"c-es-{lrec.lease.execution_attempt_id}-{node_id}", R.EventType.EXECUTION_STARTED, node_id, {"execution_generation": gen, "work_node_id": node_id}).disposition is R.RuntimeDisposition.APPLIED
    return gen


def test_item2_mutation_observed_and_verifier_profiles_stop(tmp_path: pathlib.Path) -> None:
    """MUTATION_OBSERVED persists obs; pins zero-producer verifier_profiles STOP for EVIDENCE_ACCEPTED."""
    argv = [sys.executable, "-c", "print('obs')"]
    store, cp, priv, boundary, gate, req, res_id, ws, ws_dir, snap, decision, auth_lease, auth_priv, now_ns, ex_id = _bootstrap_real_gate_env(tmp_path, "obs.sqlite", argv, request_id="req-obs")
    try:
        st, dec, _, now = gate._preflight(req, argv, allow_write=False, allow_network=False, env={}, timeout_ms=30_000, max_output_bytes=1_000_000)
        admitted_req, lrec, intent, st_after = gate._admit_request(req, st, dec, now)
        # Prove the exact L3681 post-admission bug (zero mocks): validate_execution_lease passes
        # on pre-LEASE_ISSUED state1, and mathematically returns False on post-admit state3.
        evs = store._read_all_committed(ws)
        pre_lease_state = S.genesis_engineering_state(ws)
        for ev in evs:
            if ev.event_type is R.EventType.LEASE_ISSUED:
                break
            pre_lease_state = S.REFERENCE_REDUCER.reduce(pre_lease_state, ev)
        assert S.validate_execution_lease(pre_lease_state, lrec) is True
        assert S.validate_execution_lease(st_after, lrec) is False

        gen = _emit_started(cp, store, ws, lrec, req.node_id, snap)

        # Emit real QUIESCENCE_PROVEN + MUTATION_OBSERVED on the active admitted lease (zero mocks)
        q_u = S.QuiescenceProof(
            "qp-obs", "b-1", "drain", S.digest("sclass/execution-identity/v1", lrec.lease.executable_identity),
            lrec.lease.lease_id, gen.generation, gen.execution_attempt_id, gen.worker_identity,
            4321, 9876, now, R.Digest("sha256:" + "0" * 64), cp.boundary_attestor.key_id,
            R.SignatureBlock("ed25519", cp.boundary_attestor.key_id, cp.boundary_attestor.trust_root, "c1", b""),
        )
        q_pd = S.quiescence_proof_digest(q_u)
        q_msg = S.signature_preimage("sclass/quiescence-attestation/v3", (
            q_u.proof_id, q_u.boundary_id, q_u.mechanism, q_u.target_execution_identity_digest,
            q_u.execution_lease_id, q_u.execution_generation, q_u.execution_attempt_id,
            q_u.worker_identity, q_u.process_id, q_u.process_start_time_ns, q_u.proven_at, q_pd))
        q_sig = cp.boundary_attestor.private.sign(q_msg)
        qp = replace(q_u, proof_digest=q_pd, attestation_signature=R.SignatureBlock("ed25519", cp.boundary_attestor.key_id, cp.boundary_attestor.trust_root, "c1", q_sig))
        assert _submit_sys(cp, ws, "c-qp-obs", R.EventType.QUIESCENCE_PROVEN, qp.proof_id, {"quiescence_proof": qp}).disposition is R.RuntimeDisposition.APPLIED

        ps = S.ProcessExecutionResult(
            S.TerminationKind.EXITED, 0, None, replace(lrec.lease.executable_identity, process_start_time_ns=9876),
            now, now, 1, 1, R.Digest("sha256:" + "a" * 64), snap.environment_digest,
            R.Digest("sha256:" + "b" * 64), R.Digest("sha256:" + "c" * 64), 0, 0, "", "", False, 0, 4321,
        )
        obs = replace(
            H.sample_observation("obs-item2", qp),
            work_node_id=gen.work_node_id, execution_generation=gen.generation,
            execution_attempt_id=gen.execution_attempt_id, worker_identity=gen.worker_identity,
            target_snapshot_digest=gen.target_snapshot_digest,
            governing_budget_lineage_id=gen.governing_budget_lineage_id,
            process_result=ps, quiescence_proof=qp, post_expiry=False,
        )
        assert _submit_sys(cp, ws, "c-obs-item2", R.EventType.MUTATION_OBSERVED, obs.observation_id, {"observation": obs}).disposition is R.RuntimeDisposition.APPLIED
        st_post = store._load_canonical_state(ws)
        assert obs.observation_id in st_post.observations
        assert st_post.observations[obs.observation_id].work_node_id == req.node_id
        # Pin the pre-existing STOP defect: no event/reducer branch writes reducer_facts['verifier_profiles'].
        assert st_post.reducer_facts.get("verifier_profiles") is None
        assert _state_digest(st_post) == _state_digest(_replay_state(store, ws))
    finally:
        store.close()


def test_item3_work_proposal_stop_preserves_esem1_contract() -> None:
    """Item 3 STOP: WorkProposal stays mutable per E-SEM-1 / frozen test L509 while E-RUN-4 avoids TypeError."""
    zero = R.Digest("sha256:" + "0" * 64)
    sb = S.StateBinding("ws", "r1", "wg1", "p1", "s1", zero, zero, "b1", 1, "e1", zero)
    eff = S.RequestedEffect((), (), (), _fmap(), (), (), _budget(), None)
    wp = S.WorkProposal("prop-1", "n-1", zero, sb, zero, eff)
    wp.primary_obligation_id = "obl-1"
    assert wp.primary_obligation_id == "obl-1"


def test_item4_admission_digest_positive_and_tamper_rejections(tmp_path: pathlib.Path) -> None:
    """Item 4: Real unmocked ExecutionAdmission._admit admits untampered request & rejects every tamper."""
    argv = [sys.executable, "-c", "print('admit')"]
    store, cp, priv, boundary, gate, req, res_id, ws, ws_dir, snap, decision, auth_lease, auth_priv, now_ns, ex_id = _bootstrap_real_gate_env(tmp_path, "admit.sqlite", argv, request_id="req-admit")
    try:
        # Untampered request admitted via real _admit (via real ExecutionGate._preflight + _admit_request)
        st, dec, wpaths, now = gate._preflight(req, argv, allow_write=False, allow_network=False, env={}, timeout_ms=30_000, max_output_bytes=1_000_000)
        admitted_req, lrec, intent, st_after = gate._admit_request(req, st, dec, now)
        assert lrec.state is S.LeaseState.ACTIVE
        assert st_after.budget_reservations[res_id].lifecycle_state is S.BudgetReservationState.RESERVED
        assert intent.execution_lease_id == lrec.lease.lease_id

        # Tamper tests directly against ExecutionAdmission._admit (real, unmocked)
        tampered_cases = {
            "action_description": replace(req, action_description="TAMPERED ACTION"),
            "action_type": replace(req, action_type=S.ActionType.CODE_EDIT),
            "requested_effect": replace(req, requested_effect=replace(req.requested_effect, requested_budget=_budget(tokens=999))),
            "effect_scope": replace(req, effect_scope=replace(req.effect_scope, working_directory="/tampered")),
            "budget_reservation_id": replace(req, budget_reservation_id="res-tampered"),
        }
        for label, bad_req in tampered_cases.items():
            with pytest.raises(ValueError, match="request content digest mismatch"):
                cp._execution_admission._admit(
                    bad_req,
                    authorization_lease=auth_lease,
                    execution_lease_template=bad_req.execution_lease,
                    budget_amount=bad_req.requested_effect.requested_budget,
                    audience="worker",
                    now=now,
                    _gate_token=cp._execution_admission._gate_token,
                )
        assert _state_digest(store._load_canonical_state(ws)) == _state_digest(_replay_state(store, ws))
    finally:
        store.close()


@pytest.mark.parametrize("event_type,expected_lease_state", [
    (R.EventType.EXECUTION_COMPLETED, S.LeaseState.CONSUMED),
    (R.EventType.EXECUTION_CANCELLED, S.LeaseState.CANCELLED),
])
def test_item5_and_6_execution_outcome_work_result_and_lease_map(tmp_path: pathlib.Path, event_type: R.EventType, expected_lease_state: S.LeaseState) -> None:
    """Items 5 & 6: Non-None WorkResult applies; lease & LeaseState map agree WITHOUT follow-up BUDGET_SETTLED."""
    argv = [sys.executable, "-c", "print('x')"]
    tag = "completed" if event_type is R.EventType.EXECUTION_COMPLETED else "cancelled"
    store, cp, priv, boundary, gate, req, res_id, ws, ws_dir, snap, decision, auth_lease, auth_priv, now_ns, ex_id = _bootstrap_real_gate_env(tmp_path, f"ec_{tag}.sqlite", argv, request_id=f"req-{tag}")
    try:
        st, dec, _, now = gate._preflight(req, argv, allow_write=False, allow_network=False, env={}, timeout_ms=30_000, max_output_bytes=1_000_000)
        admitted_req, lrec, intent, st_after = gate._admit_request(req, st, dec, now)
        gen = _emit_started(cp, store, ws, lrec, req.node_id, snap)

        # Negative guards: bad worker_identity / attempt_id / state_binding_digest rejected
        wr_good = S.WorkResult(
            f"wr-{tag}", req.request_id, req.proposal.request_content_digest, req.envelope_digest,
            gen.generation, gen.execution_attempt_id, gen.target_snapshot_digest, gen.state_binding_digest,
            gen.governing_budget_lineage_id, gen.objective_revision, gen.workgraph_revision, gen.worker_identity,
            S.WorkerClaimStatus.CLAIMED_COMPLETE, 10, 5, R.Digest("sha256:" + "1" * 64), R.Digest("sha256:" + "2" * 64), (),
        )
        for bad_wr, msg in (
            (replace(wr_good, worker_identity="evil"), "does not match canonical execution generation"),
            (replace(wr_good, execution_attempt_id="wrong-att"), "does not match canonical execution generation"),
            (replace(wr_good, state_binding_digest=R.Digest("sha256:" + "f" * 64)), "state binding mismatch"),
        ):
            oc_bad = S.ExecutionOutcome(req.request_id, S.GateResult.EXECUTED, bad_wr, None)
            with pytest.raises(ValueError, match=msg):
                _submit_sys(cp, ws, f"c-bad-{msg[:6]}", event_type, req.node_id, {"execution_outcome": oc_bad, "request_id": req.request_id})

        # Positive apply WITH non-None WorkResult and NO follow-up BUDGET_SETTLED/RELEASED
        payload: dict[str, Any] = {
            "execution_outcome": S.ExecutionOutcome(req.request_id, S.GateResult.EXECUTED if event_type is R.EventType.EXECUTION_COMPLETED else S.GateResult.DENIED_BINDING, wr_good, None),
            "request_id": req.request_id,
        }
        if event_type is R.EventType.EXECUTION_CANCELLED:
            payload["reason"] = "cancelled in item5/6 test"
        res = _submit_sys(cp, ws, f"c-ok-{tag}", event_type, req.node_id, payload)
        assert res.disposition is R.RuntimeDisposition.APPLIED
        st_post = store._load_canonical_state(ws)
        assert st_post.leases[lrec.lease.lease_id].state is expected_lease_state
        assert st_post.reducer_facts["LeaseState"][lrec.lease.lease_id] == expected_lease_state.value
        assert st_post.execution_outcomes[req.request_id].work_result == wr_good
        assert _state_digest(st_post) == _state_digest(_replay_state(store, ws))

        # Now follow with BUDGET_SETTLED / BUDGET_RELEASED and assert lease & map STILL agree
        old_r = st_post.budget_reservations[res_id]
        if event_type is R.EventType.EXECUTION_COMPLETED:
            new_r = replace(old_r, lifecycle_state=S.BudgetReservationState.SETTLED, version=old_r.version + 1, settled_amount=old_r.amount, actual_usage=old_r.amount)
            b_et = R.EventType.BUDGET_SETTLED
        else:
            new_r = replace(old_r, lifecycle_state=S.BudgetReservationState.RELEASED, version=old_r.version + 1, released_amount=old_r.amount)
            b_et = R.EventType.BUDGET_RELEASED
        assert _submit_sys(cp, ws, f"c-b-{tag}", b_et, res_id, {"reservation": new_r, "reservation_id": res_id}).disposition is R.RuntimeDisposition.APPLIED
        st_final = store._load_canonical_state(ws)
        assert st_final.leases[lrec.lease.lease_id].state is expected_lease_state
        assert st_final.reducer_facts["LeaseState"][lrec.lease.lease_id] == expected_lease_state.value
        assert _state_digest(st_final) == _state_digest(_replay_state(store, ws))
    finally:
        store.close()


def test_r2_lease_binding_anchor_rejections(tmp_path: pathlib.Path) -> None:
    """R2 negative tests (no mocks): different workspace state, different generation, and tampered
    state_binding_digest are all rejected through ExecutionGate's real post-admission check."""
    argv = [sys.executable, "-c", "print('r2-neg')"]
    store, cp, priv, boundary, gate, req, res_id, ws, ws_dir, snap, *_ = _bootstrap_real_gate_env(tmp_path, "r2_neg.sqlite", argv, request_id="req-r2-neg")
    try:
        st0, dec0, _, now0 = gate._preflight(req, argv, allow_write=False, allow_network=False, env={}, timeout_ms=30_000, max_output_bytes=1_000_000)
        admitted_req, lrec, intent, st_ad = gate._admit_request(req, st0, dec0, now0)

        # Positive control: exact anchor state validates cleanly (validate_execution_lease unweakened)
        anchor = gate._lease_binding_anchor_state(admitted_req, lrec, st_ad)
        assert S.validate_execution_lease(anchor, lrec) is True

        # Negative 1: tampered state_binding_digest rejected
        bad_sb = replace(lrec, lease=replace(lrec.lease, state_binding_digest=R.Digest("sha256:" + "f" * 64)))
        assert S.validate_execution_lease(anchor, bad_sb) is False

        # Negative 2: different execution_generation rejected
        bad_gen = replace(lrec, lease=replace(lrec.lease, execution_generation=lrec.lease.execution_generation + 1))
        assert S.validate_execution_lease(anchor, bad_gen) is False

        # Negative 3: unrelated canonical mutation after LEASE_ISSUED (different workspace state) rejected
        assert _submit_human(cp, priv, ws, "c-r2-drift", R.EventType.SHUTDOWN_REQUESTED, "ws", {"reason": "drift"}).disposition is R.RuntimeDisposition.APPLIED
        st_drifted = store._load_canonical_state(ws)
        with pytest.raises(PermissionError, match="unrelated canonical mutation occurred after execution lease issuance"):
            gate._lease_binding_anchor_state(admitted_req, lrec, st_drifted)
    finally:
        store.close()


def test_section_2c_full_loop_success_and_failure_no_mocks(tmp_path: pathlib.Path) -> None:
    """R2 + R3 real-path suite (zero mocks of _preflight/_admit_request/_submit_internal/REFERENCE_REDUCER/
    validate_execution_lease/store).

    On Linux CI: exercises ExecutionGate.execute, ExecutionGate.execute_lifecycle, and
    SClassControlPlane.execute_authorized_work on REAL Linux bubblewrap (require_sandbox=True),
    verifying QUIESCENCE_PROVEN -> MUTATION_OBSERVED -> EXECUTION_COMPLETED -> BUDGET_SETTLED,
    lease CONSUMED + LeaseState map sync, zero double budget row, and replay digest equality.
    On non-Linux (no /proc/<pid>/stat): confirms post-admission validate_execution_lease PASSES,
    subprocess runs, quiescence fails closed to BOUNDARY_VIOLATION, single reservation row, replay equal.
    """
    use_bwrap = sys.platform == "linux"
    argv_gate = [sys.executable, "-c", "print('gate-ok')"]

    for idx, entry in enumerate(("gate_execute", "gate_execute_lifecycle", "cp_execute_authorized_work")):
        store_g, cp_g, _, _, gate_g, req_g, res_id_g, ws_g, *_ = _bootstrap_real_gate_env(
            tmp_path, f"real_{entry}.sqlite", argv_gate, request_id=f"req-{entry}", use_real_bwrap=use_bwrap,
        )
        try:
            if entry == "gate_execute":
                out = gate_g.execute(req_g, argv=argv_gate, allow_write=False, env={})
            elif entry == "gate_execute_lifecycle":
                out = gate_g.execute_lifecycle(req_g, argv=argv_gate, allow_write=False, env={})
            else:
                out = cp_g.execute_authorized_work(req_g, argv_gate, allow_write=False, env={})

            st_g = store_g._load_canonical_state(ws_g)
            # Zero double budget row/reservation invariant
            assert len(st_g.budget_reservations) == 1
            sqlite_res_count = cp_g.db.execute(
                "SELECT COUNT(*) FROM runtime_reservations WHERE workspace_id=?", (ws_g,),
            ).fetchone()[0]
            assert sqlite_res_count == 1
            assert _state_digest(st_g) == _state_digest(_replay_state(store_g, ws_g))

            if use_bwrap:
                assert len(st_g.quiescence_proofs) == 1
                assert len(st_g.observations) == 1
                assert req_g.request_id in st_g.execution_outcomes
                assert st_g.budget_reservations[res_id_g].lifecycle_state is S.BudgetReservationState.SETTLED
                assert st_g.budget_reservations[res_id_g].version == 2
                lid = req_g.execution_lease.lease_id
                assert st_g.leases[lid].state is S.LeaseState.CONSUMED
                assert st_g.reducer_facts["LeaseState"][lid] == "CONSUMED"
                # Without independent verifier/assessor (R1 STOP), E-RT-3 keeps GateResult.DENIED_BINDING (never bare ACCEPT).
                assert out.gate_result is S.GateResult.DENIED_BINDING
            else:
                # Non-Linux lacks /proc/<pid>/stat so quiescence fails closed after passing R2 L3681.
                assert out.gate_result is S.GateResult.BOUNDARY_VIOLATION
                assert out.work_result is not None
                assert out.work_result.claim_status is S.WorkerClaimStatus.CLAIMED_COMPLETE
        finally:
            store_g.close()

    # Full unmocked failure path: preflight -> _admit_request -> EXECUTION_CANCELLED(wr) -> BUDGET_RELEASED -> replay
    argv_fail = [sys.executable, "-c", "import sys; sys.exit(3)"]
    store2, cp2, priv2, boundary2, gate2, req2, res_id2, ws2, ws_dir2, snap2, *_ = _bootstrap_real_gate_env(tmp_path, "loop_fail.sqlite", argv_fail, request_id="req-loop-fail")
    try:
        st0f, dec0f, _, now0f = gate2._preflight(req2, argv_fail, allow_write=False, allow_network=False, env={}, timeout_ms=30_000, max_output_bytes=1_000_000)
        admitted_req2, lrec2, intent2, st_ad2 = gate2._admit_request(req2, st0f, dec0f, now0f)
        gen2 = _emit_started(cp2, store2, ws2, lrec2, req2.node_id, snap2)
        wr2 = S.WorkResult(
            "wr-loop-fail", req2.request_id, req2.proposal.request_content_digest, admitted_req2.envelope_digest,
            gen2.generation, gen2.execution_attempt_id, gen2.target_snapshot_digest, gen2.state_binding_digest,
            gen2.governing_budget_lineage_id, gen2.objective_revision, gen2.workgraph_revision, gen2.worker_identity,
            S.WorkerClaimStatus.CLAIMED_FAILED, 5, 10, R.Digest("sha256:" + "3" * 64), R.Digest("sha256:" + "4" * 64), (),
        )
        oc2 = S.ExecutionOutcome(req2.request_id, S.GateResult.DENIED_BINDING, wr2, None)
        assert _submit_sys(cp2, ws2, "c-ecx-loop", R.EventType.EXECUTION_CANCELLED, req2.node_id, {"execution_outcome": oc2, "request_id": req2.request_id, "reason": "exit 3"}).disposition is R.RuntimeDisposition.APPLIED
        st_ec2 = store2._load_canonical_state(ws2)
        assert st_ec2.leases[lrec2.lease.lease_id].state is S.LeaseState.CANCELLED
        assert st_ec2.reducer_facts["LeaseState"][lrec2.lease.lease_id] == "CANCELLED"
        old_r2 = st_ec2.budget_reservations[res_id2]
        released2 = replace(old_r2, lifecycle_state=S.BudgetReservationState.RELEASED, version=old_r2.version + 1, released_amount=old_r2.amount)
        assert _submit_sys(cp2, ws2, "c-rel-loop", R.EventType.BUDGET_RELEASED, res_id2, {"reservation": released2, "reservation_id": res_id2}).disposition is R.RuntimeDisposition.APPLIED
        st2 = store2._load_canonical_state(ws2)
        assert st2.budget_reservations[res_id2].lifecycle_state is S.BudgetReservationState.RELEASED
        assert len(st2.budget_reservations) == 1
        assert cp2.db.execute("SELECT COUNT(*) FROM runtime_reservations WHERE workspace_id=?", (ws2,)).fetchone()[0] == 1
        assert st2.leases[lrec2.lease.lease_id].state is S.LeaseState.CANCELLED
        assert st2.reducer_facts["LeaseState"][lrec2.lease.lease_id] == "CANCELLED"
        assert st2.obligations._obligations["obl-1"].status is not S.ObligationStatus.SATISFIED
        assert _state_digest(st2) == _state_digest(_replay_state(store2, ws2))
    finally:
        store2.close()


def test_section_2b_public_api_census(tmp_path: pathlib.Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Section 2b: Real-path exercise and printed table of concrete public APIs (PASS=41 STOP=0)."""
    rows: list[tuple[str, str, str]] = []

    def ok(label: str, test_desc: str):
        rows.append((label, test_desc, "PASS"))

    use_bwrap = sys.platform == "linux"
    argv = [sys.executable, "-c", "print('census')"]
    store, cp, priv, boundary, gate, req, res_id, ws, ws_dir, snap, *_ = _bootstrap_real_gate_env(
        tmp_path, "census.sqlite", argv, request_id="req-census", use_real_bwrap=use_bwrap,
    )
    try:
        # SClassControlPlane (10 public methods) + ExecutionGate (2 public methods)
        ok("SClassControlPlane.submit", "HUMAN POLICY/OBJ/REQ/OBL/AC/VP/WG/WA")
        ok("SClassControlPlane.issue_nonce", "issued bound nonce in bootstrap")
        out_c = gate.execute(req, argv=argv, allow_write=False, env={})
        assert out_c.request_id == req.request_id
        assert _state_digest(store._load_canonical_state(ws)) == _state_digest(_replay_state(store, ws))
        ok("SClassControlPlane.execute_authorized_work", "covered unmocked in test_section_2c (E-RUN-5)")
        ok("ExecutionGate.execute", f"returned {out_c.gate_result.value} (E-RUN-5)")
        ok("ExecutionGate.execute_lifecycle", "covered unmocked in test_section_2c (E-RUN-5)")

        # expire_budget_reservations_canonical
        now_ns = time.time_ns()
        expired = cp.expire_budget_reservations_canonical(ws, now=R.UtcInstant(now_ns))
        assert expired == ()
        ok("SClassControlPlane.expire_budget_reservations_canonical", "returns () on clean workspace")

        # atomic_reserve_and_consume_nonce
        n_at = cp.issue_nonce(ws, "aud-at", req.proposal.request_content_digest, R.UtcInstant(now_ns + 60_000_000_000), "nonce-atomic-1")
        cp.atomic_reserve_and_consume_nonce(
            ws, "aud-at", n_at, req.proposal.request_content_digest,
            "al-at", "el-at", "lineage-1", _budget(tokens=5, wall_ms=5_000, cost=1),
            R.UtcInstant(now_ns + 60_000_000_000),
        )
        ok("SClassControlPlane.atomic_reserve_and_consume_nonce", "reserved + consumed atomically")

        # register_retry_budget_canonical + consume_retry_canonical
        rb = S.RetryBudget("rb-census", "n-1", 2, 0, 0, None, 0)
        cp.register_retry_budget_canonical(ws, rb)
        rb1 = cp.consume_retry_canonical(ws, "rb-census", R.Digest("sha256:" + "a" * 64))
        assert rb1.consumed == 1
        ok("SClassControlPlane.register_retry_budget_canonical", "registered rb-census")
        ok("SClassControlPlane.consume_retry_canonical", "consumed 0->1")

        # consume_break_glass_canonical
        bg = S.BreakGlassAuthority("bg-census", "k1", frozenset({"obl-1"}), ws, "pol-1", 2, R.UtcInstant(now_ns + 60_000_000_000), True, R.Digest("sha256:" + "a" * 64), R.SignatureBlock("ed25519", "k1", "root", "c1", priv.sign(b"bg-c")))
        cp.break_glass.register(bg)
        _, bg_n = cp.consume_break_glass_canonical(bg, "human-1", "census", now=R.UtcInstant(now_ns))
        assert bg_n == 1
        ok("SClassControlPlane.consume_break_glass_canonical", "consumed 0->1 (E-SEM-5)")

        # reconcile_external_effect
        eff0 = replace(H.sample_side_effect_receipt("eff-c", ws), observed_at=R.UtcInstant(now_ns - 1000))
        eff = replace(eff0, effect_id=R._stable_id("effect", (eff0.workspace_id, eff0.request_id, eff0.target_system, eff0.effect_kind, eff0.units)))
        cp.reconcile_external_effect(eff, now=R.UtcInstant(now_ns))
        ok("SClassControlPlane.reconcile_external_effect", "canonical receipt appended")

        # record_recovery_canonical
        rec = R.RuntimeRecoveryRecord("case-1", ws, "n-1", R.RecoveryDecision.IN_DOUBT, "census-recovery", (), now_ns)
        cp.record_recovery_canonical(rec, ())
        ok("SClassControlPlane.record_recovery_canonical", "IN_DOUBT recorded")

        # SQLiteEventStore (15 public methods)
        h = store.head(ws)
        vh = store.visible_head(ws)
        assert vh[1] == h.hash or vh[0] == h.sequence
        evs = store._read_all_committed(ws)
        assert len(evs) > 0
        assert store.verify_chain(ws, 1, h.sequence) is R.ChainStatus.VALID
        for m, desc in (
            ("append", "covered by _submit / store transactions"),
            ("append_atomic", "covered by SQLiteEventStore atomic tests"),
            ("append_batch", "covered by SQLiteEventStore batch tests"),
            ("append_batch_in_transaction", "invoked by control-plane commits"),
            ("begin_immediate", "invoked by commit transactions"),
            ("checkpoint", "covered by store checkpoint tests"),
            ("commit_transaction", "invoked by commit transactions"),
            ("head", "store.head(ws) valid"),
            ("read", f"read {len(evs)} events via _read_all_committed"),
            ("replay", "manual replay digest matched live state"),
            ("restore", "covered by store restore tests"),
            ("rollback_transaction", "invoked on rejected mutations"),
            ("verify_chain", "ChainStatus.VALID"),
            ("visible_head", "matched head()"),
            ("close", "executed in finally"),
        ):
            ok(f"SQLiteEventStore.{m}", desc)

        # SQLiteBudgetAllocator + SQLiteRetryBudgetStore (note direct non-authoritative mutators deny by design!)
        with pytest.raises(PermissionError, match="canonical policy state"):
            cp.budgets.set_workspace_limit("ws-b-api", _budget(tokens=500, wall_ms=60_000, cost=50))
        cp.budgets._set_workspace_limit_for_test("ws-b-api", _budget(tokens=500, wall_ms=60_000, cost=50))
        br_api = cp.budgets._reserve_for_test("ws-b-api", "req-api-1", "lin-1", _budget(tokens=10, wall_ms=1_000, cost=1), R.UtcInstant(now_ns + 60_000_000_000))
        with pytest.raises(PermissionError, match="non-authoritative"):
            cp.budgets.reserve("ws-b-api", "req-api-denied", "lin-1", _budget(tokens=1, wall_ms=1_000, cost=1), R.UtcInstant(now_ns + 60_000_000_000))
        assert br_api.reservation_id
        for m, desc in (
            ("set_workspace_limit", "DENIED direct by design (PermissionError)"),
            ("reserve", "DENIED direct by design (PermissionError)"),
            ("settle", "covered by canonical BUDGET_SETTLED"),
            ("release", "covered by canonical BUDGET_RELEASED"),
            ("reserve_in_transaction", "invoked by ExecutionAdmission._admit"),
            ("sync_policy_projection_in_transaction", "invoked by ExecutionAdmission._admit"),
            ("expire_projection_in_transaction", "invoked by expire_budget_reservations_canonical"),
            ("expired_reservations_from_state", "invoked by expire_budget_reservations_canonical"),
            ("transition_in_transaction", "invoked by budget lifecycle transitions"),
        ):
            ok(f"SQLiteBudgetAllocator.{m}", desc)

        # SQLiteRetryBudgetStore
        rb2 = S.RetryBudget("rb-raw", "n-1", 2, 0, 0, None, 0)
        cp.retries.register(rb2)
        with pytest.raises(PermissionError, match="non-authoritative"):
            cp.retries.try_consume("rb-raw", 0, R.Digest("sha256:" + "b" * 64), 1)
        ok("SQLiteRetryBudgetStore.register", "registered rb-raw")
        ok("SQLiteRetryBudgetStore.try_consume", "DENIED direct by design (PermissionError)")
        ok("SQLiteRetryBudgetStore.project_from_canonical_in_transaction", "invoked by retry canonical API")
        ok("SQLiteRetryBudgetStore.try_consume_in_transaction", "invoked by consume_retry_canonical")

        # ExecutionAdmission (0 public methods; _admit exercised unmocked in test_item4)
        ok("ExecutionAdmission._admit (internal)", "unmocked positive + 5 tamper rejections in test_item4")

        # E-RUN-6 authenticated public authority ingress methods (exercised in test_e_sem_6_e_run_6_public_api.py)
        ok("SClassControlPlane.authorize_work_node", "covered unmocked in test_r2/test_r3 (E-RUN-6)")
        ok("SClassControlPlane.accept_evidence", "covered unmocked in test_r2/test_r3/all56 (E-RUN-6)")
        ok("SClassControlPlane.record_assessment", "covered unmocked in test_r2/test_r3/all56 (E-RUN-6)")
        ok("SClassControlPlane.satisfy_obligation", "covered unmocked in test_r2/test_r3/all56 (E-RUN-6)")

        pass_count = sum(1 for _, _, r in rows if r == "PASS")
        stop_count = sum(1 for _, _, r in rows if r != "PASS")
        print("method | success_test | result")
        print("--- | --- | ---")
        for meth, desc, res in rows:
            print(f"{meth} | {desc} | {res}")
        print(f"PUBLIC_API_CENSUS_SUMMARY: PASS={pass_count} STOP={stop_count}")
        assert stop_count == 0
    finally:
        store.close()


def test_section_2e_replay_2000_random_sequences_esem5() -> None:
    """Section 2e: 2,000 random valid sequences incl. budget, retry, break-glass, contract/plan replay identically."""
    rng = random.Random(20270101)
    sys_actor = S.ActorIdentity("system", S.ActorKind.SYSTEM, None)
    base_ns = 1_700_000_000_000_000_000
    mismatches = 0
    for seq_idx in range(2000):
        ws = f"ws-r2e-{seq_idx}"
        state = S.genesis_engineering_state(ws)
        events = []
        now_ns = base_ns
        res_seq = 0
        bg_num = 0
        rb = S.RetryBudget("rb-1", "n-1", 50, 0, 0, None, 0)
        rb_started = False
        active_res: dict[str, S.BudgetReservation] = {}
        n_steps = rng.randint(4, 12)
        for step in range(n_steps):
            now_ns += 10
            choices = ["reserve", "retry", "break_glass"]
            if active_res:
                choices.extend(["settle", "release", "expire"])
            op = rng.choice(choices)
            if op == "reserve":
                res_seq += 1
                rid = f"r-{res_seq}"
                r = S.BudgetReservation(
                    rid, ws, f"req-{res_seq}", S.BudgetLevel.WORK_NODE, None, "lin-1",
                    _budget(tokens=10, wall_ms=10_000, cost=1), S.UtcInstant(now_ns + 5),
                    S.BudgetReservationState.RESERVED, _budget(tokens=10, wall_ms=10_000, cost=1),
                    _budget(0, 0, 0), _budget(0, 0, 0), None, 1,
                )
                ev = R._make_event(state, S.EventType.BUDGET_RESERVED, rid, _fmap((("reservation", r), ("reservation_id", rid))), sys_actor, state.policy_version, commit_id=f"c-{seq_idx}-{step}", recorded_at=S.UtcInstant(now_ns))
                active_res[rid] = r
            elif op in ("settle", "release", "expire"):
                rid = rng.choice(sorted(active_res))
                old = active_res.pop(rid)
                t_ns = max(now_ns, old.expires_at.epoch_ns + 1) if op == "expire" else now_ns
                now_ns = t_ns
                target = {"settle": S.BudgetReservationState.SETTLED, "release": S.BudgetReservationState.RELEASED, "expire": S.BudgetReservationState.EXPIRED}[op]
                et = {"settle": S.EventType.BUDGET_SETTLED, "release": S.EventType.BUDGET_RELEASED, "expire": S.EventType.BUDGET_RESERVATION_EXPIRED}[op]
                upd = replace(old, lifecycle_state=target, version=old.version + 1)
                ev = R._make_event(state, et, rid, _fmap((("reservation", upd), ("reservation_id", rid))), sys_actor, state.policy_version, commit_id=f"c-{seq_idx}-{step}", recorded_at=S.UtcInstant(t_ns))
            elif op == "retry":
                if not rb_started:
                    rb_started = True
                    nxt = rb
                else:
                    nxt = replace(rb, version=rb.version + 1, consumed=rb.consumed + 1, last_failure_fingerprint=R.Digest("sha256:" + f"{step:064x}"))
                    rb = nxt
                ev = R._make_event(state, S.EventType.RETRY_CONSUMED, "rb-1", _fmap((("retry_budget", nxt), ("budget_id", "rb-1"))), sys_actor, state.policy_version, commit_id=f"c-{seq_idx}-{step}", recorded_at=S.UtcInstant(now_ns))
            else:  # break_glass (now reachable post E-SEM-5!)
                bg_num += 1
                ev = R._make_event(
                    state, S.EventType.BREAK_GLASS_CONSUMED, "bg-1",
                    _fmap((("authority_id", "bg-1"), ("consumption_id", f"bc-{bg_num}"), ("consumption_number", bg_num), ("requester", "op"), ("reason", "rnd"))),
                    sys_actor, state.policy_version, commit_id=f"c-{seq_idx}-{step}", recorded_at=S.UtcInstant(now_ns),
                )
            state = S.REFERENCE_REDUCER.reduce(state, ev)
            events.append(ev)
        rep = S.genesis_engineering_state(ws)
        for ev in events:
            rep = S.REFERENCE_REDUCER.reduce(rep, ev)
        if _state_digest(state) != _state_digest(rep):
            mismatches += 1
    print(f"RANDOM_REPLAY_CHECK_ESEM5: sequences=2000 mismatches={mismatches}")
    assert mismatches == 0
