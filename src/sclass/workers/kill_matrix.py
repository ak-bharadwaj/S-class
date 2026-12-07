"""WI-135 Real Linux K0..K10 SIGKILL Kill Matrix & Genesis Replay Verifier.

Spawns an isolated child process per lifecycle stage that executes real SQLite WAL
persistence, Ed25519 control-plane ingress, and real Linux bwrap+cgroup v2 execution
up to the target stage, then terminates itself with SIGKILL (os.kill(pid, 9)).
On restart, reopens the SQLite store, verifies the cryptographic hash chain, replays
from genesis through REFERENCE_REDUCER, and checks replay_digest == live_digest.
"""
from __future__ import annotations

import argparse
import os
import pathlib
import signal
import subprocess
import sys
import tempfile
import time
from typing import Any, Dict, List, Optional, Tuple

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
for _p in (REPO_ROOT / "10-CONFORMANCE", REPO_ROOT / "20-RUNTIME"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import sclass_runtime_v6_0_1 as R  # noqa: E402
import sclass_semantics_v6_0_1 as S  # noqa: E402


KILL_MATRIX_STAGES: Tuple[Tuple[str, str], ...] = (
    ("K0_request_admitted", "AUTHORIZED"),
    ("K1_lease_granted", "LEASE_ACTIVE"),
    ("K2_budget_reserved", "BUDGET_RESERVED"),
    ("K3_boundary_launched", "EXECUTION_ACTIVE"),
    ("K4_worker_running", "EXECUTION_ACTIVE"),
    ("K5_result_received", "EXECUTION_ACTIVE"),
    ("K6_quiescence_checked", "QUIESCENCE_PROVEN"),
    ("K7_events_appended", "QUIESCENCE_PROVEN"),
    ("K8_command_committed", "EXECUTION_COMPLETED"),
    ("K9_budget_released", "BUDGET_RELEASED"),
    ("K10_lease_released", "LEASE_REVOKED"),
)


def _derive_stage_from_replayed_state(
    state: S.EngineeringState,
    budgets_db: Any = None,
    workspace_id: str = "ws-km",
    reservation_id: str = "res-km-1",
    lease_id: str = "lease-km-1",
    request_id: str = "req-km-1",
) -> str:
    lrec = state.leases.get(lease_id)
    if lrec is not None and lrec.state is S.LeaseState.REVOKED:
        return "LEASE_REVOKED"
    if budgets_db is not None and request_id in state.execution_outcomes:
        try:
            row = budgets_db._read(workspace_id, reservation_id)
            if row and row[4] == S.BudgetReservationState.RELEASED.value:
                return "BUDGET_RELEASED"
        except KeyError:
            pass
    if request_id in state.execution_outcomes:
        return "EXECUTION_COMPLETED"
    if state.quiescence_proofs:
        return "QUIESCENCE_PROVEN"
    if state.execution_generations:
        return "EXECUTION_ACTIVE"
    if lrec is not None and lrec.state is S.LeaseState.ACTIVE:
        return "LEASE_ACTIVE"
    if reservation_id in state.budget_reservations:
        return "BUDGET_RESERVED"
    if state.authorization_decisions:
        return "AUTHORIZED"
    return "GENESIS"


def _make_attestor(key_dir: R.SQLiteKeyDirectory, root: str = "root-km") -> R.LocalQuiescenceAttestor:
    priv = Ed25519PrivateKey.generate()
    pub = priv.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    key_dir.add_root(root)
    key_dir.register("km-attestor", root, pub, 0, 2**62)
    return R.LocalQuiescenceAttestor(key_dir, root, "km-attestor", priv, _provisioning_token=R._BOUNDARY_TEST_TOKEN)


def _run_stage_until_sigkill(db_path: pathlib.Path, ws_dir: pathlib.Path, stage: str) -> None:
    ws = "ws-km"
    store = R.SQLiteEventStore(str(db_path))
    att = _make_attestor(R.SQLiteKeyDirectory(store._db))
    priv = Ed25519PrivateKey.generate()
    pub = priv.public_key().public_bytes_raw()
    cp = R.SClassControlPlane(store, boundary_attestor=att, pinned_keys=(("root", pub),))
    cp.keys.add_root("root")
    cp.keys.register("k1", "root", pub, 0, 2**63 - 1)
    act_sys = S.ActorIdentity("system", S.ActorKind.SYSTEM, None)
    act_hum = S.ActorIdentity("human", S.ActorKind.HUMAN, None)

    def submit(et: S.EventType, agg: str, items: tuple[tuple[str, Any], ...], *, sign: bool = False) -> S.EngineeringState:
        cur = store._load_canonical_state(ws)
        cmd = S.Command(
            f"cmd-{cur.event_sequence + 1}",
            ws,
            act_hum if sign else act_sys,
            et,
            S.FrozenMap.from_items(items),
            cur.event_head_hash,
            None,
            agg,
        )
        if sign:
            sig = priv.sign(R.command_signature_message(cmd))
            cmd = S.replace(cmd, actor_signature=S.SignatureBlock("ed25519", "k1", "root", "c1", sig))
            res = cp.submit(cmd)
        else:
            res = cp._submit_internal(cmd)
        if res.disposition is not R.RuntimeDisposition.APPLIED:
            raise RuntimeError(f"Canonical submit failed for {et.value}: {res.detail}")
        return store._load_canonical_state(ws)

    def sigkill_now() -> None:
        os.kill(os.getpid(), signal.SIGKILL)

    d1 = S.Digest("sha256:" + "1" * 64)
    amt = S.ResourceBudget(1, 128, 100, 5000, 0, 32, 0, 128, 2, 0, 1)
    zb = S.ResourceBudget(0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0)
    fmap = S.FrozenMap.from_items
    indep = S.IndependenceProfile(
        S.IndependenceLevel.NONE,
        S.IndependenceLevel.NONE,
        S.IndependenceLevel.NONE,
        S.IndependenceLevel.NONE,
        S.IndependenceLevel.NONE,
    )
    ctrl_prof = S.ControlProfile(S.AuthorizationMode.AUTO, S.IsolationLevel.PROCESS, (), indep, 3, True)
    ctrl_dig = S.digest("sclass/control-profile/v1", ctrl_prof)
    profiles = fmap((t, ctrl_prof) for t in S.RiskTier)
    pol_ver = "GENESIS"
    obj_rev = "GENESIS"
    pol = S.Policy(
        "pol-km",
        pol_ver,
        S.RiskMapping("rm-1", (), profiles),
        S.AuthorizationRules(60000, 60000, ("worker",), False, ()),
        S.EvidenceRules((), False, 1024),
        S.RetryRules(3, 1),
        S.BudgetRules(amt, 5000),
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
    now_ns = R._now().epoch_ns - 1_000_000
    exp_ns = now_ns + 50_000_000_000
    pol_dig = S.digest("sclass/policy/v1", pol)
    raw_apr = S.ApprovalRecord(
        "apr-pol-km",
        S.ApprovalKind.POLICY_RELAXATION,
        "human",
        "policy_admin",
        ws,
        pol_dig,
        pol_ver,
        pol_dig,
        S.UtcInstant(0),
        S.UtcInstant(2**62),
        S.SignatureBlock("ed25519", "k1", "root", "c1", b"\x00" * 64),
    )
    apr_msg = S.signature_preimage("sclass/approval-signed-payload/v1", S._object_without_signature(raw_apr))
    apr = S.replace(raw_apr, signature=S.SignatureBlock("ed25519", "k1", "root", "c1", priv.sign(apr_msg)))
    st = submit(
        S.EventType.POLICY_ACTIVATED,
        pol_ver,
        (("policy", pol), ("policy_digest", pol_dig), ("activation_approvals", (apr,))),
        sign=True,
    )
    tsnap = S.TargetSnapshot("snap-km-1", ws, d1, d1, None, None, d1, d1, d1, (), fmap(), pol_ver, S.UtcInstant(1))
    st = submit(S.EventType.WORKSPACE_ROLLED_BACK, "snap-km-1", (("target_snapshot", tsnap),), sign=True)
    esnap = S.EngineeringSnapshot("es-km", 1, d1, S.ContentManifestState(d1, 0), "GENESIS", pol_ver, "rm-1", "sdk-1", "tc-1", d1)
    obj = S.CanonicalObjective(
        "obj-km",
        ws,
        (S.ObjectiveRevision(obj_rev, 1, S.StructuredIntent(1, "km", ("s",), (), ("a.py",), ("t",)), (), (), (), esnap, None),),
    )
    st = submit(S.EventType.OBJECTIVE_CREATED, "obj-km", (("objective", obj),))

    sb_init = S.StateBinding(ws, obj_rev, "wg-km", pol_ver, "snap-km-1", d1, d1, "lineage-km", 1, "epoch-1", d1)
    req_eff = S.RequestedEffect((), (), (), fmap(), (), (), amt, None)
    scope = S.EffectScope((), (), (), fmap(), ".", (), (), amt)
    prop = S.WorkProposal("node-km", "node-km", d1, sb_init, d1, req_eff)
    exe_path = pathlib.Path(sys.executable)
    exe_dig = R.LinuxExecutionBoundary._file_digest(exe_path)
    ex_id = S.ExecutionIdentity(str(exe_path), str(exe_path), exe_dig, "1.0", "python", exe_dig, exe_dig, 1000, ())
    base_lease = S.ExecutionLease(
        "lease-km-1",
        ws,
        "node-km",
        d1,
        1,
        "attempt-km-1",
        d1,
        "lineage-km",
        "res-km-1",
        "snap-km-1",
        d1,
        "auth-lease-km",
        obj_rev,
        pol_ver,
        "worker-km",
        ex_id,
        d1,
        obj_rev,
        1,
        S.UtcInstant(now_ns),
        S.UtcInstant(exp_ns),
    )
    ac = S.AuthorizationLeaseClaims(
        "auth-lease-km",
        "dec-km",
        d1,
        d1,
        pol_ver,
        (),
        ws,
        "snap-km-1",
        "worker-km",
        "nonce-km",
        "issuer-1",
        S.UtcInstant(now_ns),
        S.UtcInstant(exp_ns),
    )
    al = S.AuthorizationLease(ac, S.SignatureBlock("ed25519", "k1", "root", "c1", b"sig"))
    cp_pkg = S.ContextPackage(
        4000,
        S.ContextItem("rm", S.ContextItemKind.REPO_MAP, "s", None, None, None, d1, S.DataClassification.INTERNAL, S.TrustLevel.TRUSTED, 1, 100),
        (),
        "ob-1",
        (),
        (),
        S.TokenUsage(0, 0, 0, 0, 100, 100, 0),
        S.RedactionReport("pol", (), 0, d1),
        "c1",
    )
    req = S.AuthorizedWorkRequest(
        "req-km-1",
        "node-km",
        1,
        "attempt-km-1",
        "lineage-km",
        "res-km-1",
        d1,
        "obl-km",
        frozenset({"obl-km"}),
        "action",
        S.ActionType.CODE_EDIT,
        req_eff,
        scope,
        cp_pkg,
        (),
        prop,
        al,
        base_lease,
        d1,
        d1,
    )

    node = S.WorkNode(
        req.node_id,
        "obl-km",
        frozenset({"obl-km"}),
        "km",
        S.ActionType.CODE_EDIT,
        req_eff,
        scope,
        1,
        100,
        S.WorkNodeStatus.READY,
        S.Idempotency.IDEMPOTENT,
        "worker-km",
        "rb-km",
        S.RiskTier.LOW,
        req.execution_generation,
        req.governing_budget_lineage_id,
    )
    wg = S.WorkGraph("wg-km", obj_rev, "GENESIS", pol_ver, "GENESIS", S.SemanticGraph((req.node_id,), ()), fmap(((req.node_id, node),)))
    st = submit(S.EventType.WORKGRAPH_REVISED, "wg-km", (("work_graph", wg),))
    st = submit(S.EventType.WORK_ASSIGNED, req.node_id, (("worker_id", "worker-km"),))

    tdig = S.target_snapshot_digest(st.target_snapshot)
    att_dig = S.Digest("sha256:" + "5" * 64)
    ad = S.AuthorizationDecision(
        "dec-km",
        req.proposal.proposal_id,
        req.proposal.request_content_digest,
        d1,
        S.AuthorizationState.ALLOW,
        S.Authority.USER,
        "u",
        (),
        "ok",
        S.UtcInstant(now_ns),
        S.UtcInstant(exp_ns),
        obj_rev,
        "worker-km",
        att_dig,
        pol_ver,
        scope,
        "snap-km-1",
        S.RiskTier.LOW,
        ctrl_dig,
        req.node_id,
        None,
    )
    st = submit(S.EventType.AUTHORIZATION_GRANTED, req.node_id, (("authorization_decision", ad),), sign=True)

    # K0: request admitted (authorized), before lease/budget
    if stage == "K0_request_admitted":
        sigkill_now()

    # Budget reserved atomically into canonical state + runtime projection
    store.begin_immediate()
    st_pre_res = store._load_canonical_state(ws)
    cp.budgets.sync_policy_projection_in_transaction(ws, amt)
    bres = cp.budgets.reserve_in_transaction(
        ws,
        req.request_id,
        req.governing_budget_lineage_id,
        amt,
        S.UtcInstant(exp_ns),
        reservation_id=req.budget_reservation_id,
        canonical_limit=amt,
        canonical_reservations=st_pre_res.budget_reservations,
    )
    res_cmd_id = "cmd-km-budget-res"
    ev_res = R._make_event(
        st_pre_res,
        S.EventType.BUDGET_RESERVED,
        bres.reservation_id,
        fmap((("reservation", bres), ("reservation_id", bres.reservation_id))),
        act_sys,
        pol_ver,
        event_id=R._stable_id("evt", (res_cmd_id,)),
        commit_id=res_cmd_id,
        recorded_at=R._now(),
    )
    st_after_res = S.REFERENCE_REDUCER.reduce(st_pre_res, ev_res)
    c_res = R._commit_for_events((ev_res,), st_pre_res, st_after_res, res_cmd_id, ev_res.recorded_at)
    ap_res, _ = store.append_batch_in_transaction((ev_res,), c_res, st_pre_res.event_head_hash)
    if ap_res is not R.AppendResult.APPENDED:
        raise RuntimeError("BUDGET_RESERVED append failed")
    store.commit_transaction()
    st = store._load_canonical_state(ws)

    # K2: budget reserved (before lease issued)
    if stage == "K2_budget_reserved":
        sigkill_now()

    sb2 = S.canonical_current_state_binding(st, req.execution_generation, req.governing_budget_lineage_id)
    sbd2 = S.state_binding_digest(sb2)
    ex_lease = S.replace(
        req.execution_lease,
        workspace_id=ws,
        policy_version=pol_ver,
        workspace_snapshot_id="snap-km-1",
        target_snapshot_digest=tdig,
        state_binding_digest=sbd2,
        objective_revision=obj_rev,
        authorization_lease_id="auth-lease-km",
        issued_at=S.UtcInstant(now_ns),
        expires_at=S.UtcInstant(exp_ns),
        fencing_token=1,
    )
    req2 = S.replace(req, execution_lease=ex_lease, state_binding_digest=sbd2)
    lr = S.LeaseRecord(ex_lease, S.LeaseState.ACTIVE)
    st = submit(S.EventType.LEASE_ISSUED, ex_lease.lease_id, (("lease", lr), ("lease_id", ex_lease.lease_id)))

    # K1: lease granted
    if stage == "K1_lease_granted":
        sigkill_now()

    sb3 = S.canonical_current_state_binding(st, req2.execution_generation, req2.governing_budget_lineage_id)
    sbd3 = S.state_binding_digest(sb3)
    intent = S.ExecutionIntent(
        "int-km-1",
        req2.proposal.request_content_digest,
        "dec-km",
        ex_lease.lease_id,
        ex_lease.worker_identity,
        tdig,
        req2.governing_budget_lineage_id,
        req2.budget_reservation_id,
        "nonce-km",
        sbd3,
        st.event_sequence + 1,
        S.Digest("sha256:" + "1" * 64),
        S.UtcInstant(now_ns),
        req2.node_id,
    )
    st = submit(S.EventType.EXECUTION_INTENT, req2.node_id, (("execution_intent", intent), ("intent_id", intent.intent_id)))
    sb4 = S.canonical_current_state_binding(st, req2.execution_generation, req2.governing_budget_lineage_id)
    sbd4 = S.state_binding_digest(sb4)
    gen = S.ExecutionGeneration(
        req2.node_id,
        req2.execution_generation,
        req2.execution_attempt_id,
        st.causal_frontier.authorization_epoch,
        ex_lease.worker_identity,
        tdig,
        sbd4,
        req2.governing_budget_lineage_id,
        obj_rev,
        "wg-km",
        S.ExecutionGenerationStatus.ACTIVE,
    )
    st = submit(S.EventType.EXECUTION_STARTED, req2.node_id, (("execution_generation", gen), ("work_node_id", req2.node_id)))

    b = R.LinuxExecutionBoundary(str(ws_dir))
    h = R.LocalWorkspaceSnapshotHandle(ws_dir, ws, "snap-km-1", 1)
    ctx = b.enter(req2, h)

    # K3: boundary launched (before worker execution)
    if stage == "K3_boundary_launched":
        sigkill_now()

    # K4: worker running real bwrap+cgroup process, killed mid-flight by SIGKILL (--die-with-parent cleans child)
    if stage == "K4_worker_running":
        import threading

        def _killer() -> None:
            deadline = time.monotonic() + 2.0
            while time.monotonic() < deadline:
                time.sleep(0.05)
                if b._active_pids:
                    sigkill_now()
            sigkill_now()

        t = threading.Thread(target=_killer, daemon=True)
        t.start()
        b._run_from_gate(b._gate_capability, [sys.executable, "-c", "import time; time.sleep(5)"], budget=amt, timeout_ms=5000)
        sigkill_now()

    rres = b._run_from_gate(b._gate_capability, [sys.executable, "-c", "print('km-stage-ok')"], budget=amt)
    b.exit(ctx)
    proof = att.attest(req2, rres)

    # K5: result received (before QUIESCENCE_PROVEN commit)
    if stage == "K5_result_received":
        sigkill_now()

    st = submit(S.EventType.QUIESCENCE_PROVEN, proof.proof_id, (("quiescence_proof", proof),))

    # K6: quiescence checked
    if stage == "K6_quiescence_checked":
        sigkill_now()

    comp = S.ExecutionOutcome(req2.request_id, S.GateResult.EXECUTED, None, None)

    # K7: events appended inside uncommitted SQLite transaction -> SIGKILL BEFORE COMMIT -> rollback!
    if stage == "K7_events_appended":
        store.begin_immediate()
        cur = store._load_canonical_state(ws)
        cid = "cmd-km-uncommitted-k7"
        ev_k7 = R._make_event(
            cur,
            S.EventType.EXECUTION_COMPLETED,
            req2.node_id,
            fmap((("execution_outcome", comp), ("request_id", req2.request_id))),
            act_sys,
            pol_ver,
            event_id=R._stable_id("evt", (cid,)),
            commit_id=cid,
            recorded_at=R._now(),
        )
        derived_k7 = S.REFERENCE_REDUCER.reduce(cur, ev_k7)
        c_k7 = R._commit_for_events((ev_k7,), cur, derived_k7, cid, ev_k7.recorded_at)
        store.append_batch_in_transaction((ev_k7,), c_k7, cur.event_head_hash)
        # Intentionally kill BEFORE store.commit_transaction()
        sigkill_now()

    st = submit(S.EventType.EXECUTION_COMPLETED, req2.node_id, (("execution_outcome", comp), ("request_id", req2.request_id)))

    # K8: command committed (EXECUTION_COMPLETED durable in SQLite)
    if stage == "K8_command_committed":
        sigkill_now()

    # Release runtime budget projection durably
    cp.budgets.release(ws, req2.budget_reservation_id)
    if stage == "K9_budget_released":
        sigkill_now()

    st = submit(S.EventType.LEASE_REVOKED, ex_lease.lease_id, (("lease_id", ex_lease.lease_id),))
    if stage == "K10_lease_released":
        sigkill_now()


def run_kill_matrix_stage(base_dir: pathlib.Path, stage: str, expected_state: str) -> Dict[str, Any]:
    """Run one real child process SIGKILL crash + genesis replay verification."""
    stage_dir = base_dir / stage
    ws_dir = stage_dir / "ws"
    ws_dir.mkdir(parents=True, exist_ok=True)
    db_path = stage_dir / f"{stage}.sqlite"

    env = dict(os.environ)
    existing_pp = env.get("PYTHONPATH", "")
    roots = os.pathsep.join([str(REPO_ROOT / "src"), str(REPO_ROOT / "10-CONFORMANCE"), str(REPO_ROOT / "20-RUNTIME")])
    env["PYTHONPATH"] = roots if not existing_pp else roots + os.pathsep + existing_pp

    proc = subprocess.run(
        [sys.executable, "-m", "sclass.workers.kill_matrix", "--db", str(db_path), "--ws", str(ws_dir), "--stage", stage],
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )

    store = R.SQLiteEventStore(str(db_path))
    try:
        budgets = R.SQLiteBudgetAllocator(store._db)
        head = store.head("ws-km")
        chain_ok = True
        if head.sequence > 0:
            chain_status = store.verify_chain("ws-km", 1, head.sequence)
            chain_ok = chain_status is R.ChainStatus.VALID
        live_state = store._load_canonical_state("ws-km")
        events = store.read("ws-km", 1, head.sequence) if head.sequence > 0 else ()
        replayed_state = store._derive_state_from_history("ws-km", events) if events else R.genesis_engineering_state("ws-km")
        live_digest = R.engineering_state_digest(live_state)
        replay_digest = R.engineering_state_digest(replayed_state)
        digests_equal = str(live_digest) == str(replay_digest) and chain_ok
        observed_state = _derive_stage_from_replayed_state(replayed_state, budgets_db=budgets)
    finally:
        store.close()

    matched = proc.returncode == -signal.SIGKILL and digests_equal and observed_state == expected_state
    return {
        "stage": stage,
        "child_exit_code": proc.returncode,
        "state_after_replay": observed_state,
        "replay_digest_equals_live_digest": digests_equal,
        "expected": expected_state,
        "match": matched,
        "replay_digest": str(replay_digest),
        "live_digest": str(live_digest),
        "event_sequence": head.sequence,
    }


def run_kill_matrix(base_dir: Optional[pathlib.Path] = None) -> List[Dict[str, Any]]:
    """Execute the full K0..K10 SIGKILL matrix and return structured Table K rows."""
    if base_dir is None:
        with tempfile.TemporaryDirectory() as td:
            return [run_kill_matrix_stage(pathlib.Path(td), st, exp) for st, exp in KILL_MATRIX_STAGES]
    return [run_kill_matrix_stage(pathlib.Path(base_dir), st, exp) for st, exp in KILL_MATRIX_STAGES]


def format_table_k(rows: List[Dict[str, Any]]) -> str:
    lines = ["stage | child exit code | state after replay | replay digest == live digest | expected | match"]
    for r in rows:
        lines.append(
            f"{r['stage']} | {r['child_exit_code']} | {r['state_after_replay']} | "
            f"{r['replay_digest_equals_live_digest']} | {r['expected']} | {r['match']}"
        )
    return "\n".join(lines)


def _main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True)
    ap.add_argument("--ws", required=True)
    ap.add_argument("--stage", required=True)
    args = ap.parse_args()
    _run_stage_until_sigkill(pathlib.Path(args.db), pathlib.Path(args.ws), args.stage)


if __name__ == "__main__":
    _main()
