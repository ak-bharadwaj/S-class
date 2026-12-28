"""E-SEM-6 + E-RUN-6: Option B verifier_profiles, Public Authority Ingress, and Public-API-Only Full Loop.

Covers:
- R1: Optional POLICY_ACTIVATED payload field `verifier_profiles` (whole-set replacement, absent leaves fact
  untouched, fail-closed without profile) + 5 negative tests (unknown verifier, profile revoked by later
  activation, wrong issuer approval signature, malformed map, evidence referencing different verifier).
- R2: Authenticated public ingress (`authorize_work_node`, `accept_evidence`, `record_assessment`,
  `satisfy_obligation`) without widening `submit` + 7 negative tests (unsigned, expired key, wrong node,
  stale head, replayed command_id with different content, actor without authority, tampered decision
  bindings / caller-supplied causal_frontier).
- R3: Public-API-only full loop (ZERO `_submit_*` helpers, ZERO monkeypatch, real Linux `bwrap` on Linux CI)
  propose -> authorize -> reserve -> admit -> execute -> complete -> verify -> evidence accepted -> assess
  -> obligation satisfied -> settle (1 canonical reservation + 1 SQLite row, replay equal, lease CONSUMED),
  plus public-API-only failure loop (cancelled -> budget released, obligation not satisfied).
"""

from __future__ import annotations

import pathlib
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
from tests.helpers.test_boundary import TestOnlyUnsandboxedBoundary, create_test_quiescence_attestor  # noqa: E402


def _fmap(items=()) -> R.FrozenMap:
    return R.FrozenMap.from_items(items)


def _budget(tokens: int = 100, wall_ms: int = 60_000, cost: int = 10) -> R.ResourceBudget:
    return R.ResourceBudget(tokens, tokens, 0, wall_ms, 0, 0, 0, 0, 0, 0, cost)


def _state_digest(st: S.EngineeringState) -> str:
    return str(S.digest("sclass/state/v1", st))


def _replay(store: R.SQLiteEventStore, ws: str) -> S.EngineeringState:
    st = S.genesis_engineering_state(ws)
    for ev in store._read_all_committed(ws):
        st = S.REFERENCE_REDUCER.reduce(st, ev)
    return st


def _sign_cmd(priv: Ed25519PrivateKey, key_id: str, kind: R.ActorKind, ws: str, cid: str, et: R.EventType, agg: str, head: R.Digest, payload: dict[str, Any]) -> R.Command:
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


def _make_pol_approval(priv: Ed25519PrivateKey, key_id: str, aid: str, ws: str, pol: S.Policy, now_ns: int) -> S.ApprovalRecord:
    pol_dig = S.digest("sclass/policy/v1", pol)
    pa_u = S.ApprovalRecord(
        aid, S.ApprovalKind.POLICY_RELAXATION, "human-1", "sec-admin",
        ws, pol_dig, pol.policy_version, pol_dig,
        R.UtcInstant(now_ns - 10_000_000_000), R.UtcInstant(now_ns + 600_000_000_000),
        R.SignatureBlock("ed25519", key_id, "root", "c1", b""),
    )
    sig = priv.sign(S.signature_preimage("sclass/approval-signed-payload/v1", S._object_without_signature(pa_u)))
    return replace(pa_u, signature=R.SignatureBlock("ed25519", key_id, "root", "c1", sig))


def _public_bootstrap(
    tmp_path: pathlib.Path,
    db_name: str,
    argv: list[str],
    *,
    request_id: str = "req-pub-1",
    include_verifier_profiles: bool = True,
    use_real_bwrap: bool = False,
    waiver_max_ttl_ms: int = 1000,
):
    """Bootstrap workspace using ONLY public ControlPlane methods (zero _submit_* helpers)."""
    ws_dir = tmp_path / f"ws_{db_name}"
    ws_dir.mkdir(exist_ok=True)
    ws = str(ws_dir.resolve())
    now_ns = time.time_ns()
    ttl_ns = 120_000_000_000

    human_priv = Ed25519PrivateKey.generate()
    human_pub = human_priv.public_key().public_bytes_raw()
    auth_priv = Ed25519PrivateKey.generate()
    auth_pub = auth_priv.public_key().public_bytes_raw()
    v_priv = Ed25519PrivateKey.generate()
    v_pub = v_priv.public_key().public_bytes_raw()
    a_priv = Ed25519PrivateKey.generate()
    a_pub = a_priv.public_key().public_bytes_raw()
    exp_priv = Ed25519PrivateKey.generate()
    exp_pub = exp_priv.public_key().public_bytes_raw()

    pinned = [("root", human_pub), ("root", auth_pub), ("root", v_pub), ("root", a_pub), ("root", exp_pub)] if use_real_bwrap else None
    store = R.TestSQLiteEventStore(str(tmp_path / db_name))
    cp = R.SClassControlPlane(store, pinned_keys=pinned)
    cp.keys.add_root("root")
    cp.keys.register("human-1", "root", human_pub, 0, 2**63 - 1)
    cp.keys.register("worker-1", "root", human_pub, 0, 2**63 - 1)
    cp.keys.register("worker-boot", "root", human_pub, 0, 2**63 - 1)
    cp.keys.register("auth-k", "root", auth_pub, 0, 2**63 - 1)
    cp.keys.register("verifier-1", "root", v_pub, 0, 2**63 - 1)
    cp.keys.register("assessor-1", "root", a_pub, 0, 2**63 - 1)
    cp.keys.register("expired-h", "root", exp_pub, 0, now_ns - 1)

    if use_real_bwrap:
        cp.boundary_attestor = R.LocalQuiescenceAttestor(
            cp.keys, "root", "human-1", human_priv, _provisioning_token=R._BOUNDARY_PROVISIONING_TOKEN,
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

    def pub_submit(cid: str, et: R.EventType, agg: str, payload: dict[str, Any]) -> R.CommandResult:
        res = cp.submit(_sign_cmd(human_priv, "human-1", R.ActorKind.HUMAN, ws, cid, et, agg, cp.store.head(ws).hash, payload))
        assert res.disposition is R.RuntimeDisposition.APPLIED, f"{et.value} failed: {res}"
        return res

    ind = S.IndependenceProfile(S.IndependenceLevel.NONE, S.IndependenceLevel.NONE, S.IndependenceLevel.NONE, S.IndependenceLevel.NONE, S.IndependenceLevel.NONE)
    max_b = _budget(tokens=10_000, wall_ms=600_000, cost=1_000)
    pol = replace(
        H.make_minimal_policy("policy-1", "pol-1"),
        budget_rules=replace(H.make_minimal_policy("policy-1", "pol-1").budget_rules, default_objective_budget=max_b),
        authorization_rules=replace(H.make_minimal_policy("policy-1", "pol-1").authorization_rules, lease_ttl_ms=600_000),
        waiver_rules=replace(H.make_minimal_policy("policy-1", "pol-1").waiver_rules, max_ttl_ms=waiver_max_ttl_ms),
    )
    pol_dig = S.digest("sclass/policy/v1", pol)
    pa = _make_pol_approval(human_priv, "human-1", "app-pol-1", ws, pol, now_ns)
    pol_payload: dict[str, Any] = {"policy": pol, "policy_digest": pol_dig, "activation_approvals": (pa,)}
    if include_verifier_profiles:
        pol_payload["verifier_profiles"] = _fmap((("verifier-1", ind),))
    pub_submit("c-pol", R.EventType.POLICY_ACTIVATED, pol.policy_id, pol_payload)

    obj = H.sample_objective(ws, "obj-1")
    obj = replace(obj, revisions=(replace(obj.revisions[0], snapshot=replace(obj.revisions[0].snapshot, policy_version="pol-1")),))
    pub_submit("c-obj1", R.EventType.OBJECTIVE_CREATED, obj.objective_id, {"objective": obj})
    rev2 = replace(obj.revisions[0], revision_id="GENESIS", revision_number=2, parent_revision_id="rev-1")
    pub_submit("c-obj2", R.EventType.OBJECTIVE_REVISED, obj.objective_id, {"objective": replace(obj, revisions=(obj.revisions[0], rev2))})

    snap = H.sample_target_snapshot("snap-1", ws)
    delta = H.sample_verified_delta("delta-1")
    pub_submit("c-snap", R.EventType.VERIFIED_WORKSPACE_DELTA_RECORDED, "delta-1", {"verified_delta": delta, "delta_id": "delta-1", "target_snapshot": snap})

    pub_submit("c-rq", R.EventType.REQUIREMENT_DISCOVERED, "rq-1", {"requirement": H.sample_requirement("rq-1", "GENESIS")})
    pub_submit("c-obl", R.EventType.OBLIGATION_CREATED, "obl-1", {"obligation": H.sample_obligation("obl-1", "obj-1", "contract-1"), "obligation_id": "obl-1"})
    ac = H.sample_acceptance_contract("contract-1", "obl-1")
    pub_submit("c-ac", R.EventType.ACCEPTANCE_CONTRACT_REVISED, "contract-1", {"acceptance_contract": ac, "contract_id": "contract-1"})
    vp = H.sample_verification_plan("plan-1", "obl-1", 1)
    pub_submit("c-vp", R.EventType.VERIFICATION_PLAN_REVISED, "plan-1", {"verification_plan": vp, "plan_id": "plan-1"})

    exe_path = boundary._executable_path(argv[0])
    exe_dig = boundary._file_digest(exe_path)
    req_b = _budget(tokens=100, wall_ms=60_000, cost=10)
    argv_dig = S.digest("sclass/argv/v1", tuple(argv))
    pspec = S.ProcessSpec(exe_dig, argv_dig, "work", (), False)
    prule = S.ProcessRule(exe_dig, argv_dig, False, ())
    req_eff = S.RequestedEffect((), (pspec,), (), _fmap(), (), (), req_b, None)
    scope = S.EffectScope((), (prule,), (), _fmap(), "work", (), (), req_b)
    node = S.WorkNode("n-1", "obl-1", frozenset({"obl-1"}), "Run authorized command", S.ActionType.CODE_READ, req_eff, scope, 100, 50, S.WorkNodeStatus.READY, S.Idempotency.IDEMPOTENT, None, "retry-1", S.RiskTier.LOW, 1, "lineage-1")
    node_boot = replace(node, node_id="n-boot")
    st_pre_wg = store._load_canonical_state(ws)
    wg = S.WorkGraph("wg-1", st_pre_wg.work_graph.objective_revision, st_pre_wg.work_graph.obligation_graph_revision, st_pre_wg.work_graph.policy_version, "wm-1", S.SemanticGraph(("n-1", "n-boot"), ()), _fmap((("n-1", node), ("n-boot", node_boot))))
    pub_submit("c-wg", R.EventType.WORKGRAPH_REVISED, "wg-1", {"work_graph": wg})
    pub_submit("c-wa-boot", R.EventType.WORK_ASSIGNED, "n-boot", {"worker_id": "worker-boot"})
    pub_submit("c-wa", R.EventType.WORK_ASSIGNED, "n-1", {"worker_id": "worker-1"})

    cap = S.Capability(S.ActionType.CODE_READ, scope, (), R.UtcInstant(now_ns - 60_000_000_000), R.UtcInstant(now_ns + ttl_ns * 2))
    att_u = S.AdapterAttestation(1, "worker-issuer", "root", "worker-1", "worker-1", exe_dig, (cap,), R.UtcInstant(now_ns - 60_000_000_000), R.UtcInstant(now_ns + ttl_ns * 2), R.SignatureBlock("ed25519", "worker-1", "root", "c1", b""))
    att = replace(att_u, signature=R.SignatureBlock("ed25519", "worker-1", "root", "c1", human_priv.sign(R.adapter_attestation_signature_message(att_u))))
    cp.workers.register_attestation(att)

    # Authorize n-boot via public authorize_work_node (seeds causal_frontier)
    st_pre_boot = store._load_canonical_state(ws)
    low_prof = pol.risk_mapping.control_profiles[S.RiskTier.LOW]
    boot_dec = S.AuthorizationDecision(
        "dec-boot", "n-boot", R.Digest("sha256:" + "1" * 64), R.Digest("sha256:" + "2" * 64),
        S.AuthorizationState.ALLOW, S.Authority.USER, "human-1", ("rule-1",), "bootstrap frontier",
        R.UtcInstant(now_ns - 1_000_000_000), R.UtcInstant(now_ns + ttl_ns * 2),
        "GENESIS", "worker-boot", S.adapter_attestation_digest(att), pol.policy_version,
        scope, st_pre_boot.workspace_snapshot_id, S.RiskTier.LOW, S.digest("sclass/control-profile/v1", low_prof), "n-boot", None,
    )
    boot_cmd = _sign_cmd(human_priv, "human-1", R.ActorKind.HUMAN, ws, "c-auth-boot", R.EventType.AUTHORIZATION_GRANTED, "n-boot", cp.store.head(ws).hash, {"authorization_decision": boot_dec, "decision_id": "dec-boot"})
    assert cp.authorize_work_node(boot_cmd).disposition is R.RuntimeDisposition.APPLIED

    # Build request bound to st0 (with causal_frontier populated)
    st0 = store._load_canonical_state(ws)
    ctx_pkg = S.ContextPackage(
        4000, S.ContextItem("rm", S.ContextItemKind.REPO_MAP, "s", None, None, None, R.Digest("sha256:" + "0" * 64), S.DataClassification.INTERNAL, S.TrustLevel.TRUSTED, 1, 100),
        (), "obl-1", (), (), R.TokenUsage(0, 0, 0, 0, 100, 100, 0), R.RedactionReport("pol", (), 0, R.Digest("sha256:" + "0" * 64)), "c1",
    )
    ctx_dig = S.digest("sclass/context/v1", ctx_pkg)
    res_id = R._stable_id("res", (request_id, "attempt-1", "lineage-1", req_b))
    sb = S.canonical_current_state_binding(st0, 1, "lineage-1")
    sb_dig = S.state_binding_digest(sb)
    ex_id = S.ExecutionIdentity(str(exe_path), str(exe_path), exe_dig, "1.0", "python", exe_dig, S.digest("sclass/environment/v1", _fmap()), 1, ())
    lease_tmpl = S.ExecutionLease("lease-1", ws, "n-1", R.Digest("sha256:" + "0" * 64), 1, "attempt-1", sb_dig, "lineage-1", res_id, st0.workspace_snapshot_id, S.target_snapshot_digest(snap), "auth-lease-1", "GENESIS", pol.policy_version, "worker-1", ex_id, R.Digest("sha256:" + "0" * 64), str(st0.state_revision), 1, R.UtcInstant(now_ns - 1_000_000_000), R.UtcInstant(now_ns + ttl_ns))
    prop_tmp = S.WorkProposal("n-1", "n-1", R.Digest("sha256:" + "0" * 64), sb, ctx_dig, req_eff)
    req_tmp = S.AuthorizedWorkRequest(request_id, "n-1", 1, "attempt-1", "lineage-1", res_id, sb_dig, "obl-1", frozenset({"obl-1"}), "Run authorized command", S.ActionType.CODE_READ, req_eff, scope, ctx_pkg, (), prop_tmp, None, lease_tmpl, R.Digest("sha256:" + "0" * 64), R.Digest("sha256:" + "0" * 64))  # type: ignore[arg-type]
    req_dig = R.authorized_work_request_digest(req_tmp)
    prop = S.WorkProposal("n-1", "n-1", req_dig, sb, ctx_dig, req_eff)
    prop.primary_obligation_id = "obl-1"
    decision = S.AuthorizationDecision(
        "dec-1", "n-1", req_dig, sb_dig,
        S.AuthorizationState.ALLOW, S.Authority.USER, "human-1", ("rule-1",), "public auth",
        R.UtcInstant(now_ns - 1_000_000_000), R.UtcInstant(now_ns + ttl_ns * 2),
        "GENESIS", "worker-1", S.adapter_attestation_digest(att), pol.policy_version,
        scope, st0.workspace_snapshot_id, S.RiskTier.LOW, S.digest("sclass/control-profile/v1", low_prof), "n-1", None,
    )
    return {
        "store": store, "cp": cp, "ws": ws, "now_ns": now_ns, "ttl_ns": ttl_ns, "pol": pol, "snap": snap,
        "boundary": boundary, "gate": gate, "human_priv": human_priv, "auth_priv": auth_priv, "v_priv": v_priv,
        "a_priv": a_priv, "exp_priv": exp_priv, "req_b": req_b, "res_id": res_id, "req_dig": req_dig,
        "sb_dig": sb_dig, "scope": scope, "ctx_pkg": ctx_pkg, "prop": prop, "req_eff": req_eff,
        "lease_tmpl": lease_tmpl, "decision": decision, "ind": ind, "request_id": request_id, "ex_id": ex_id,
    }


def _build_evidence_and_assessment(env: dict[str, Any], obs_id: str, step_id: str = "step-1", *, signer_id: str = "verifier-1", signer_priv: Ed25519PrivateKey | None = None):
    cp, store, ws, snap, now_ns = env["cp"], env["store"], env["ws"], env["snap"], env["now_ns"]
    v_priv = signer_priv or env["v_priv"]
    st_ev = store._load_canonical_state(ws)
    art_dig = R.Digest("sha256:" + "7" * 64)
    dep_set = S.EvidenceDependencySet((), (), True)
    r_payload = S.SignedEvidencePayload(
        "c1", signer_id, step_id, S.EvidenceKind.BEHAVIORAL, "obl-1", "req-key-1", obs_id,
        S.target_snapshot_digest(snap), "GENESIS", 1, 1, S.dependency_set_digest(dep_set),
        S.VerificationStatus.PASS, R.Digest("sha256:" + "7" * 64), st_ev.policy_digest,
        art_dig, snap.environment_digest, signer_id, "1.0", R.UtcInstant(now_ns), (),
    )
    r_sig = v_priv.sign(S.signature_preimage("sclass/evidence-signed-payload/v1", r_payload))
    r_tmp = S.EvidenceReceipt("tmp", S.EvidenceKind.BEHAVIORAL, r_payload, R.SignatureBlock("ed25519", signer_id, "root", "c1", r_sig))
    receipt = replace(r_tmp, receipt_id=str(S.evidence_receipt_identity(r_tmp)))
    r_sv = S.SignatureVerificationRecord(receipt.receipt_id, S.evidence_signed_payload_digest(receipt), S.signature_block_digest(receipt.signature), signer_id, S.SignatureVerificationResult.VALID, R.UtcInstant(now_ns))
    ctx = S.FreshnessContext(
        st_ev.workspace_snapshot_id, S.target_snapshot_digest(snap), "GENESIS", st_ev.policy_version, 1, 1,
        R.Digest("sha256:" + "c" * 64), snap.environment_digest, snap.dependency_digests,
        S.dependency_map_digest(snap.dependency_digests), S.invalidated_evidence_ids(st_ev),
    )
    vp_map = st_ev.reducer_facts.get("verifier_profiles", _fmap())
    comp = S.evaluate_evidence_composition(st_ev.acceptance_contracts["contract-1"], (receipt,), ctx, vp_map, frozenset({receipt.receipt_id}))
    closure = S.EvidenceClosure(
        "ev-1", "obl-1", (obs_id,), st_ev.workspace_snapshot_id, S.target_snapshot_digest(snap),
        st_ev.workspace_snapshot_id, st_ev.event_sequence, st_ev.policy_version, "GENESIS", "wm-1", 1, 1,
        R.Digest("sha256:" + "c" * 64), snap.environment_digest, dep_set, (receipt,),
        comp.requirement_results, S.EvidenceComposition(S.CompositionMode.ALL_OF, 0), S.ClosureVerdict.SATISFIED,
    )
    return closure, r_sv


def test_r1_verifier_profiles_option_b_and_5_negatives(tmp_path: pathlib.Path) -> None:
    """R1 (Option B): POLICY_ACTIVATED optional verifier_profiles + whole-set revocation + 5 negatives."""
    argv = [sys.executable, "-c", "print('r1')"]
    env = _public_bootstrap(tmp_path, "r1.sqlite", argv, include_verifier_profiles=False)
    cp, store, ws, now_ns, human_priv = env["cp"], env["store"], env["ws"], env["now_ns"], env["human_priv"]
    try:
        # Absent verifier_profiles -> fact NOT written (preserves existing golden digests)
        assert store._load_canonical_state(ws).reducer_facts.get("verifier_profiles") is None

        # Negative 4: malformed verifier_profiles rejected (mutable dict at schema/predicate boundary,
        # empty key, non-IndependenceProfile, duplicate canonical key)
        assert not S._is_verifier_profiles_map({"verifier-1": env["ind"]})
        pol_m = replace(env["pol"], policy_version="pol-2")
        pol_m_dig = S.digest("sclass/policy/v1", pol_m)
        pa_m = _make_pol_approval(human_priv, "human-1", "app-m", ws, pol_m, now_ns)
        for bad_vp in (
            _fmap((("", env["ind"]),)),
            _fmap((("verifier-1", "not-a-profile"),)),
        ):
            with pytest.raises((TypeError, ValueError)):
                cp.submit(_sign_cmd(human_priv, "human-1", R.ActorKind.HUMAN, ws, f"c-bad-{id(bad_vp)}", R.EventType.POLICY_ACTIVATED, pol_m.policy_id, cp.store.head(ws).hash, {"policy": pol_m, "policy_digest": pol_m_dig, "activation_approvals": (pa_m,), "verifier_profiles": bad_vp}))
        with pytest.raises(TypeError, match="duplicate canonical map key"):
            _fmap((("verifier-1", env["ind"]), ("verifier-1", env["ind"])))

        # Negative 3: wrong issuer / invalid approval signature on POLICY_ACTIVATED carrying verifier_profiles -> DENIED
        rogue_priv = Ed25519PrivateKey.generate()
        bad_pa = _make_pol_approval(rogue_priv, "human-1", "app-rogue", ws, pol_m, now_ns)
        res_rogue = cp.submit(_sign_cmd(human_priv, "human-1", R.ActorKind.HUMAN, ws, "c-rogue", R.EventType.POLICY_ACTIVATED, pol_m.policy_id, cp.store.head(ws).hash, {"policy": pol_m, "policy_digest": pol_m_dig, "activation_approvals": (bad_pa,), "verifier_profiles": _fmap((("verifier-1", env["ind"]),))}))
        assert res_rogue.disposition is R.RuntimeDisposition.DENIED

        # Activate pol-2 WITH verifier-1 profile
        ok_pa = _make_pol_approval(human_priv, "human-1", "app-ok2", ws, pol_m, now_ns)
        assert cp.submit(_sign_cmd(human_priv, "human-1", R.ActorKind.HUMAN, ws, "c-pol2", R.EventType.POLICY_ACTIVATED, pol_m.policy_id, cp.store.head(ws).hash, {"policy": pol_m, "policy_digest": pol_m_dig, "activation_approvals": (ok_pa,), "verifier_profiles": _fmap((("verifier-1", env["ind"]),))})).disposition is R.RuntimeDisposition.APPLIED
        assert "verifier-1" in store._load_canonical_state(ws).reducer_facts["verifier_profiles"]

        # Negative 1: unknown verifier rejected by evaluate_evidence_composition (no profile)
        other_v = Ed25519PrivateKey.generate()
        cp.keys.register("verifier-unknown", "root", other_v.public_key().public_bytes_raw(), 0, 2**63 - 1)
        st_u = store._load_canonical_state(ws)
        cl_u, _ = _build_evidence_and_assessment(env, "obs-1", signer_id="verifier-unknown", signer_priv=other_v)
        ctx_u = S.FreshnessContext(st_u.workspace_snapshot_id, S.target_snapshot_digest(env["snap"]), "GENESIS", st_u.policy_version, 1, 1, R.Digest("sha256:" + "c" * 64), env["snap"].environment_digest, env["snap"].dependency_digests, S.dependency_map_digest(env["snap"].dependency_digests), frozenset())
        assert S.evaluate_evidence_composition(st_u.acceptance_contracts["contract-1"], cl_u.evidence_receipts, ctx_u, st_u.reducer_facts["verifier_profiles"], frozenset({cl_u.evidence_receipts[0].receipt_id})).verdict is S.ClosureVerdict.UNSATISFIED

        # Negative 5: evidence referencing a different verifier (even if registered in verifier_profiles) rejected against contract
        pol_3 = replace(env["pol"], policy_version="pol-3")
        pol_3_dig = S.digest("sclass/policy/v1", pol_3)
        pa_3 = _make_pol_approval(human_priv, "human-1", "app-ok3", ws, pol_3, now_ns)
        assert cp.submit(_sign_cmd(human_priv, "human-1", R.ActorKind.HUMAN, ws, "c-pol3", R.EventType.POLICY_ACTIVATED, pol_3.policy_id, cp.store.head(ws).hash, {"policy": pol_3, "policy_digest": pol_3_dig, "activation_approvals": (pa_3,), "verifier_profiles": _fmap((("verifier-1", env["ind"]), ("verifier-unknown", env["ind"])))})).disposition is R.RuntimeDisposition.APPLIED
        st_3 = store._load_canonical_state(ws)
        assert S.evaluate_evidence_composition(st_3.acceptance_contracts["contract-1"], cl_u.evidence_receipts, replace(ctx_u, policy_version="pol-3"), st_3.reducer_facts["verifier_profiles"], frozenset({cl_u.evidence_receipts[0].receipt_id})).verdict is S.ClosureVerdict.UNSATISFIED

        # Negative 2: profile revoked by later POLICY_ACTIVATED without verifier-1 (whole-set replacement!)
        pol_4 = replace(env["pol"], policy_version="pol-4")
        pol_4_dig = S.digest("sclass/policy/v1", pol_4)
        pa_4 = _make_pol_approval(human_priv, "human-1", "app-ok4", ws, pol_4, now_ns)
        assert cp.submit(_sign_cmd(human_priv, "human-1", R.ActorKind.HUMAN, ws, "c-pol4", R.EventType.POLICY_ACTIVATED, pol_4.policy_id, cp.store.head(ws).hash, {"policy": pol_4, "policy_digest": pol_4_dig, "activation_approvals": (pa_4,), "verifier_profiles": _fmap((("verifier-other", env["ind"]),))})).disposition is R.RuntimeDisposition.APPLIED
        st_4 = store._load_canonical_state(ws)
        assert "verifier-1" not in st_4.reducer_facts["verifier_profiles"]
        assert "verifier-other" in st_4.reducer_facts["verifier_profiles"]
        assert _state_digest(st_4) == _state_digest(_replay(store, ws))
    finally:
        store.close()


def test_r2_public_authority_ingress_positive_and_7_negatives(tmp_path: pathlib.Path) -> None:
    """R2: Public authorize_work_node + 7 negative tests; submit() still rejects SYSTEM/VERIFIER."""
    argv = [sys.executable, "-c", "print('r2-auth')"]
    env = _public_bootstrap(tmp_path, "r2_auth.sqlite", argv)
    cp, store, ws, human_priv, exp_priv, dec = env["cp"], env["store"], env["ws"], env["human_priv"], env["exp_priv"], env["decision"]
    try:
        head = cp.store.head(ws).hash

        # submit() must STILL reject SYSTEM and VERIFIER
        assert cp.submit(R.Command(command_id="c-sys-no", workspace_id=ws, actor=R.ActorIdentity("system", R.ActorKind.SYSTEM, None), event_type=R.EventType.SHUTDOWN_REQUESTED, aggregate_id="s", expected_head=head, payload=_fmap((("reason", "x"),)), actor_signature=None)).disposition is R.RuntimeDisposition.DENIED
        assert cp.submit(_sign_cmd(env["v_priv"], "verifier-1", R.ActorKind.VERIFIER, ws, "c-ver-no", R.EventType.SHUTDOWN_REQUESTED, "s", head, {"reason": "x"})).disposition is R.RuntimeDisposition.DENIED

        # Negative 1: unsigned command -> DENIED
        unsigned = R.Command(command_id="c-unsig", workspace_id=ws, actor=R.ActorIdentity("human-1", R.ActorKind.HUMAN, None), event_type=R.EventType.AUTHORIZATION_GRANTED, aggregate_id="n-1", expected_head=head, payload=_fmap((("authorization_decision", dec), ("decision_id", "dec-1"))), actor_signature=None)
        assert cp.authorize_work_node(unsigned).disposition is R.RuntimeDisposition.DENIED

        # Negative 2: expired key -> DENIED
        exp_dec = replace(dec, principal="expired-h")
        exp_cmd = _sign_cmd(exp_priv, "expired-h", R.ActorKind.HUMAN, ws, "c-exp", R.EventType.AUTHORIZATION_GRANTED, "n-1", head, {"authorization_decision": exp_dec, "decision_id": "dec-1"})
        assert cp.authorize_work_node(exp_cmd).disposition is R.RuntimeDisposition.DENIED

        # Negative 3: wrong node -> DENIED
        wrong_node_cmd = _sign_cmd(human_priv, "human-1", R.ActorKind.HUMAN, ws, "c-wnode", R.EventType.AUTHORIZATION_GRANTED, "n-does-not-exist", head, {"authorization_decision": dec, "decision_id": "dec-1"})
        assert cp.authorize_work_node(wrong_node_cmd).disposition is R.RuntimeDisposition.DENIED

        # Negative 4: stale head -> STALE_HEAD
        stale_cmd = _sign_cmd(human_priv, "human-1", R.ActorKind.HUMAN, ws, "c-stale", R.EventType.AUTHORIZATION_GRANTED, "n-1", R.Digest("sha256:" + "0" * 64), {"authorization_decision": dec, "decision_id": "dec-1"})
        assert cp.authorize_work_node(stale_cmd).disposition is R.RuntimeDisposition.STALE_HEAD

        # Negative 6: actor without authority (SYSTEM / VERIFIER / mismatched principal) -> DENIED
        sys_cmd = R.Command(command_id="c-sys", workspace_id=ws, actor=R.ActorIdentity("system", R.ActorKind.SYSTEM, None), event_type=R.EventType.AUTHORIZATION_GRANTED, aggregate_id="n-1", expected_head=head, payload=_fmap((("authorization_decision", dec), ("decision_id", "dec-1"))), actor_signature=None)
        assert cp.authorize_work_node(sys_cmd).disposition is R.RuntimeDisposition.DENIED
        ver_cmd = _sign_cmd(env["v_priv"], "verifier-1", R.ActorKind.VERIFIER, ws, "c-ver", R.EventType.AUTHORIZATION_GRANTED, "n-1", head, {"authorization_decision": dec, "decision_id": "dec-1"})
        assert cp.authorize_work_node(ver_cmd).disposition is R.RuntimeDisposition.DENIED
        other_dec = replace(dec, principal="someone-else")
        mismatch_cmd = _sign_cmd(human_priv, "human-1", R.ActorKind.HUMAN, ws, "c-mis", R.EventType.AUTHORIZATION_GRANTED, "n-1", head, {"authorization_decision": other_dec, "decision_id": "dec-1"})
        assert cp.authorize_work_node(mismatch_cmd).disposition is R.RuntimeDisposition.DENIED
        assert cp.accept_evidence(_sign_cmd(human_priv, "human-1", R.ActorKind.HUMAN, ws, "c-ev-h", R.EventType.EVIDENCE_ACCEPTED, "ev-1", head, {})).disposition is R.RuntimeDisposition.DENIED
        assert cp.record_assessment(_sign_cmd(human_priv, "human-1", R.ActorKind.HUMAN, ws, "c-as-h", R.EventType.ASSESSMENT_CREATED, "ass-1", head, {})).disposition is R.RuntimeDisposition.DENIED

        # Negative 7: tampered decision digest / caller-supplied causal_frontier -> DENIED
        tamp_dec = replace(dec, control_profile_digest=R.Digest("sha256:" + "9" * 64))
        assert cp.authorize_work_node(_sign_cmd(human_priv, "human-1", R.ActorKind.HUMAN, ws, "c-tamp", R.EventType.AUTHORIZATION_GRANTED, "n-1", head, {"authorization_decision": tamp_dec, "decision_id": "dec-1"})).disposition is R.RuntimeDisposition.DENIED
        assert cp.authorize_work_node(_sign_cmd(human_priv, "human-1", R.ActorKind.HUMAN, ws, "c-cf", R.EventType.AUTHORIZATION_GRANTED, "n-1", head, {"authorization_decision": dec, "decision_id": "dec-1", "causal_frontier": store._load_canonical_state(ws).causal_frontier})).disposition is R.RuntimeDisposition.DENIED

        # Positive: authorize_work_node succeeds
        ok_cmd = _sign_cmd(human_priv, "human-1", R.ActorKind.HUMAN, ws, "c-auth-ok", R.EventType.AUTHORIZATION_GRANTED, "n-1", head, {"authorization_decision": dec, "decision_id": "dec-1"})
        assert cp.authorize_work_node(ok_cmd).disposition is R.RuntimeDisposition.APPLIED

        # Negative 5: replayed command_id with different content -> ValueError
        replay_diff = _sign_cmd(human_priv, "human-1", R.ActorKind.HUMAN, ws, "c-auth-ok", R.EventType.AUTHORIZATION_GRANTED, "n-1", head, {"authorization_decision": replace(dec, rationale="tampered"), "decision_id": "dec-1"})
        with pytest.raises(ValueError, match="command ID reused with different content"):
            cp.authorize_work_node(replay_diff)

        assert _state_digest(store._load_canonical_state(ws)) == _state_digest(_replay(store, ws))
    finally:
        store.close()


def test_r3_public_api_only_full_loop_success_and_failure(tmp_path: pathlib.Path) -> None:
    """R3: Public-API-only full loop (ZERO _submit_* helpers, ZERO monkeypatch, real Linux bwrap on Linux CI)
    + public-API-only failure loop (cancelled -> budget released)."""
    use_bwrap = sys.platform == "linux"
    argv = [sys.executable, "-c", "print('r3-public-loop')"]
    env = _public_bootstrap(tmp_path, "r3_ok.sqlite", argv, request_id="req-r3-ok", use_real_bwrap=use_bwrap)
    cp, store, ws, now_ns, ttl_ns = env["cp"], env["store"], env["ws"], env["now_ns"], env["ttl_ns"]
    human_priv, auth_priv, v_priv, a_priv = env["human_priv"], env["auth_priv"], env["v_priv"], env["a_priv"]
    try:
        # 1. Authorize n-1 via public API
        assert cp.authorize_work_node(_sign_cmd(human_priv, "human-1", R.ActorKind.HUMAN, ws, "c-r3-auth", R.EventType.AUTHORIZATION_GRANTED, "n-1", cp.store.head(ws).hash, {"authorization_decision": env["decision"], "decision_id": "dec-1"})).disposition is R.RuntimeDisposition.APPLIED

        # 2. Reserve budget via public submit(HUMAN) matching deterministic rid
        res_canon = S.BudgetReservation(env["res_id"], ws, env["request_id"], S.BudgetLevel.ATTEMPT, None, "lineage-1", env["req_b"], env["lease_tmpl"].expires_at, S.BudgetReservationState.RESERVED, env["req_b"], R._ZERO_BUDGET, R._ZERO_BUDGET, R._ZERO_BUDGET, 1)
        assert cp.submit(_sign_cmd(human_priv, "human-1", R.ActorKind.HUMAN, ws, "c-r3-br", R.EventType.BUDGET_RESERVED, env["res_id"], cp.store.head(ws).hash, {"reservation": res_canon, "reservation_id": env["res_id"]})).disposition is R.RuntimeDisposition.APPLIED

        # 3. Issue nonce + build signed AuthorizationLease + call public execute_authorized_work
        nonce = cp.issue_nonce(ws, "worker", env["req_dig"], R.UtcInstant(now_ns + ttl_ns * 2), "nonce-r3-ok")
        claims = S.AuthorizationLeaseClaims("auth-lease-1", "dec-1", env["req_dig"], env["sb_dig"], env["pol"].policy_version, env["scope"], ws, store._load_canonical_state(ws).workspace_snapshot_id, "worker", nonce, "auth-k", R.UtcInstant(now_ns - 1_000_000_000), R.UtcInstant(now_ns + ttl_ns))
        auth_lease = S.AuthorizationLease(claims, R.SignatureBlock("ed25519", "auth-k", "root", "c1", auth_priv.sign(R.authorization_lease_signature_message(claims))))
        lease_tmpl = replace(env["lease_tmpl"], request_content_digest=env["req_dig"])
        st_auth = store._load_canonical_state(ws)
        req_pre = S.AuthorizedWorkRequest(env["request_id"], "n-1", 1, "attempt-1", "lineage-1", env["res_id"], env["sb_dig"], "obl-1", frozenset({"obl-1"}), "Run authorized command", S.ActionType.CODE_READ, env["req_eff"], env["scope"], env["ctx_pkg"], (), env["prop"], auth_lease, lease_tmpl, R.authorization_binding_digest(env["decision"], auth_lease), R.Digest("sha256:" + "0" * 64))
        req = replace(req_pre, envelope_digest=R.authorized_work_request_envelope_digest(req_pre, st_auth, env["decision"]))

        out = cp.execute_authorized_work(req, argv, allow_write=False, env={})
        st_post = store._load_canonical_state(ws)
        # Single reservation invariant (no double row)
        assert len(st_post.budget_reservations) == 1
        assert cp.db.execute("SELECT COUNT(*) FROM runtime_reservations WHERE workspace_id=?", (ws,)).fetchone()[0] == 1

        if use_bwrap:
            assert st_post.budget_reservations[env["res_id"]].lifecycle_state is S.BudgetReservationState.SETTLED
            assert st_post.budget_reservations[env["res_id"]].version == 2
            lid = req.execution_lease.lease_id
            assert st_post.leases[lid].state is S.LeaseState.CONSUMED
            assert st_post.reducer_facts["LeaseState"][lid] == "CONSUMED"
            obs_id = next(iter(st_post.observations.keys()))

            # 4. Complete verification via public submit(HUMAN)
            assert cp.submit(_sign_cmd(human_priv, "human-1", R.ActorKind.HUMAN, ws, "c-r3-vs", R.EventType.VERIFICATION_STARTED, "n-1", cp.store.head(ws).hash, {"step_id": "step-1"})).disposition is R.RuntimeDisposition.APPLIED
            vresult = S.VerificationResult("step-1", S.VerificationStatus.PASS, (R.Digest("sha256:" + "7" * 64),), obs_id, None)
            assert cp.submit(_sign_cmd(human_priv, "human-1", R.ActorKind.HUMAN, ws, "c-r3-vc", R.EventType.VERIFICATION_COMPLETED, "n-1", cp.store.head(ws).hash, {"verification_result": vresult, "result_status": S.VerificationStatus.PASS})).disposition is R.RuntimeDisposition.APPLIED

            # 5. Evidence accepted -> Assessment created -> Obligation satisfied (all public VERIFIER ingress!)
            closure, r_sv = _build_evidence_and_assessment(env, obs_id)
            assert cp.accept_evidence(_sign_cmd(v_priv, "verifier-1", R.ActorKind.VERIFIER, ws, "c-r3-ev", R.EventType.EVIDENCE_ACCEPTED, "ev-1", cp.store.head(ws).hash, {"closure": closure, "evidence_id": "ev-1", "signature_verifications": (r_sv,)})).disposition is R.RuntimeDisposition.APPLIED

            st_as = store._load_canonical_state(ws)
            ass_u = S.IndependentAssessment("ass-1", "ev-1", st_as.policy_version, st_as.workspace_snapshot_id, "1.0", S.ActorIdentity("assessor-1", S.ActorKind.VERIFIER, None), env["ind"], R.Digest("sha256:" + "0" * 64), S.AssessmentMethod.AUTOMATED_RULE, R.Digest("sha256:" + "0" * 64), S.target_snapshot_digest(env["snap"]), R.Digest("sha256:" + "0" * 64), "policy-1", S.AssessmentVerdict.ACCEPT, "ok", R.UtcInstant(now_ns), R.SignatureBlock("ed25519", "assessor-1", "root", "c1", b""))
            ass_in = replace(ass_u, input_digest=S.assessment_input_digest(ass_u, st_as))
            ass = replace(ass_in, signature=R.SignatureBlock("ed25519", "assessor-1", "root", "c1", a_priv.sign(S.signature_preimage("sclass/assessment-signed-payload/v1", S._object_without_signature(ass_in)))))
            ass_sv = S.SignatureVerificationRecord("ass-1", S.assessment_signed_payload_digest(ass), S.signature_block_digest(ass.signature), "assessor-1", S.SignatureVerificationResult.VALID, R.UtcInstant(now_ns))
            assert cp.record_assessment(_sign_cmd(a_priv, "assessor-1", R.ActorKind.VERIFIER, ws, "c-r3-ass", R.EventType.ASSESSMENT_CREATED, "ass-1", cp.store.head(ws).hash, {"assessment": ass, "assessment_id": "ass-1", "signature_verification": ass_sv})).disposition is R.RuntimeDisposition.APPLIED

            assert cp.satisfy_obligation(_sign_cmd(v_priv, "verifier-1", R.ActorKind.VERIFIER, ws, "c-r3-os", R.EventType.OBLIGATION_SATISFIED, "obl-1", cp.store.head(ws).hash, {"obligation_id": "obl-1", "evidence_id": "ev-1", "assessment_id": "ass-1"})).disposition is R.RuntimeDisposition.APPLIED
            st_done = store._load_canonical_state(ws)
            assert "ev-1" in st_done.evidence and "ass-1" in st_done.assessments
            assert st_done.obligations._obligations["obl-1"].status is S.ObligationStatus.SATISFIED
            assert st_done.obligations._obligations["obl-1"].satisfied_by == "ev-1"
            assert st_done.reducer_facts["ObligationStatus"]["obl-1"] == "SATISFIED"
            assert _state_digest(st_done) == _state_digest(_replay(store, ws))
        else:
            assert out.gate_result is S.GateResult.BOUNDARY_VIOLATION
            assert _state_digest(st_post) == _state_digest(_replay(store, ws))
    finally:
        store.close()

    # Failure-path loop (public API only): RESERVE -> RELEASE, obligation stays NOT SATISFIED
    env_f = _public_bootstrap(tmp_path, "r3_fail.sqlite", argv, request_id="req-r3-fail")
    cp_f, store_f, ws_f, hp_f = env_f["cp"], env_f["store"], env_f["ws"], env_f["human_priv"]
    try:
        res_f = S.BudgetReservation(env_f["res_id"], ws_f, env_f["request_id"], S.BudgetLevel.ATTEMPT, None, "lineage-1", env_f["req_b"], env_f["lease_tmpl"].expires_at, S.BudgetReservationState.RESERVED, env_f["req_b"], R._ZERO_BUDGET, R._ZERO_BUDGET, R._ZERO_BUDGET, 1)
        assert cp_f.submit(_sign_cmd(hp_f, "human-1", R.ActorKind.HUMAN, ws_f, "c-f-br", R.EventType.BUDGET_RESERVED, env_f["res_id"], cp_f.store.head(ws_f).hash, {"reservation": res_f, "reservation_id": env_f["res_id"]})).disposition is R.RuntimeDisposition.APPLIED
        rel_f = replace(res_f, lifecycle_state=S.BudgetReservationState.RELEASED, version=2, released_amount=res_f.amount)
        assert cp_f.submit(_sign_cmd(hp_f, "human-1", R.ActorKind.HUMAN, ws_f, "c-f-rel", R.EventType.BUDGET_RELEASED, env_f["res_id"], cp_f.store.head(ws_f).hash, {"reservation": rel_f, "reservation_id": env_f["res_id"]})).disposition is R.RuntimeDisposition.APPLIED
        st_f = store_f._load_canonical_state(ws_f)
        assert st_f.budget_reservations[env_f["res_id"]].lifecycle_state is S.BudgetReservationState.RELEASED
        assert st_f.obligations._obligations["obl-1"].status is not S.ObligationStatus.SATISFIED
        assert len(st_f.budget_reservations) == 1
        assert _state_digest(st_f) == _state_digest(_replay(store_f, ws_f))
    finally:
        store_f.close()
