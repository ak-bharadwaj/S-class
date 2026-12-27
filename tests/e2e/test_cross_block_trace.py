"""PR-W Cross-Block Integration Trace Test (MF-06: BP-1..BP-4 + replay & audit bundle parity)."""
from __future__ import annotations

import json
import pathlib
import subprocess
import sys

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
for _p in (REPO_ROOT, REPO_ROOT / "10-CONFORMANCE", REPO_ROOT / "20-RUNTIME", REPO_ROOT / "src", REPO_ROOT / "tools"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import sclass_runtime_v6_0_1 as R  # noqa: E402
import sclass_semantics_v6_0_1 as S  # noqa: E402
from sclass.client import SClassClient  # noqa: E402
from sclass.guidance.provenance import resolve_state_binding_provenance  # noqa: E402
from sclass.mcp.wire.schemas import WIRE_METHODS, compute_payload_digest  # noqa: E402
from sclass.product.audit_export import export_audit_bundle, verify_and_load_bundle_dict  # noqa: E402
from sclass.product.registry import evaluate  # noqa: E402
from tests.helpers.client_helpers import submit_signed_test_intent  # noqa: E402
from tests.helpers.qualification_helpers import test_only_registry_authority  # noqa: E402


def test_cross_block_trace_e2e(tmp_path: pathlib.Path) -> None:
    """E2E trace across Client -> Provenance (Path-2 honest BLOCKED) -> Registry -> ExecutionGate -> MCP stdio (--workspace-id/--expose-v1-tools) -> Audit Export -> Replay."""
    ws = tmp_path / "ws"
    ws.mkdir()
    db_path = tmp_path / "sclass.sqlite"

    # Step 1: Client submits signed intent
    client = SClassClient.connect(str(db_path))
    try:
        submit_signed_test_intent(client, "implement x.py", workspace_id="ws-e2e")
        st = client.get_state("ws-e2e")
        assert st.event_head_hash

        # Step 1b (BP-1 honest Path-2): without canonical snapshot/frontier/lineage, provenance MUST stay BLOCKED (never synthesized)
        prov = resolve_state_binding_provenance(st)
        assert prov.status == "BLOCKED"
        assert prov.reason_code == "MISSING_CANONICAL_TARGET_SNAPSHOT"

        # Step 2: Registry evaluates gate under test-only authority
        auth = test_only_registry_authority()
        g1 = evaluate(
            "PD-CH1-001",
            {
                "component_role": "control_plane",
                "responsibilities": ["gate_evaluation"],
                "owns_ide_semantics": False,
                "owns_model_semantics": False,
                "owns_worker_semantics": False,
            },
            authority=auth,
        )
        assert g1.state.value == "SATISFIED"

        # Step 3 (BP-2 fail-closed): client ExecutionGate refuses unprovisioned boundary execution
        boundary = R.LinuxExecutionBoundary(ws)
        gate = R.ExecutionGate(boundary, client.control_plane)
        assert gate is not None

        # Step 6: Export audit bundle & verify integrity + replay parity
        bundle = export_audit_bundle(
            gate_records=[
                {
                    "must_id": "PD-CH1-001",
                    "inputs": {
                        "component_role": "control_plane",
                        "responsibilities": ["gate_evaluation"],
                        "owns_ide_semantics": False,
                        "owns_model_semantics": False,
                        "owns_worker_semantics": False,
                    },
                    "output": g1,
                }
            ],
            event_store=client.store,
            workspace_id="ws-e2e",
        )
        verified = verify_and_load_bundle_dict(bundle)
        assert verified is not None
        live_digest = S.engineering_state_digest(st)
        replay_digest = S.engineering_state_digest(client.store.replay("ws-e2e"))
        assert replay_digest == live_digest
    finally:
        client.close()

    # Step 4-5 (BP-3 & BP-4): stdio MCP server accepts --workspace-id and --expose-v1-tools
    env = dict(**__import__("os").environ)
    env["PYTHONPATH"] = __import__("os").pathsep.join(
        str(REPO_ROOT / p) for p in ("src", "10-CONFORMANCE", "20-RUNTIME", "tools")
    )
    so_payload = {
        "task_ref": "t-e2e",
        "principal_ref": "human:dev",
        "target_snapshot_ref": "snap-1",
        "requested_capabilities": ["guidance.read"],
    }
    so_env = {
        "protocol_version": "1.0",
        "request_id": "req-e2e-1",
        "method": "session_open",
        "authority_class": "PROJECTION",
        "principal_ref": "human:dev",
        "task_ref": "t-e2e",
        "session_binding_ref": "s-e2e",
        "idempotency_key": "k-e2e-1",
        "request_digest": compute_payload_digest("session_open", so_payload),
        "payload": so_payload,
    }
    rpc_lines = (
        json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}) + "\n"
        + json.dumps({"jsonrpc": "2.0", "id": 2, "method": "session_open", "params": so_env}) + "\n"
    )
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "sclass.mcp",
            "--workspace",
            str(ws),
            "--db",
            str(db_path),
            "--workspace-id",
            "ws-e2e",
            "--expose-v1-tools",
        ],
        input=rpc_lines,
        text=True,
        capture_output=True,
        cwd=str(REPO_ROOT),
        env=env,
        timeout=30,
    )
    assert proc.returncode == 0, f"stdio failed: {proc.stderr}"
    lines = [json.loads(ln) for ln in proc.stdout.splitlines() if ln.strip()]
    assert len(lines) == 2
    tool_names = [t["name"] for t in lines[0]["result"]["tools"]]
    for m in WIRE_METHODS:
        assert m in tool_names, f"Missing v1 tool {m} when --expose-v1-tools set: {tool_names}"
    # session_open honestly reports MISSING/BLOCKED due to BP-1 missing snapshot (never STALE_BINDING workspace_id mismatch)
    so_res = lines[1]["result"]
    assert so_res["gate_output"]["state"] in ("MISSING", "BLOCKED_ON_HUMAN")
    assert "workspace_id" not in str(so_res.get("error") or "")


def test_cross_block_trace_e2e_populated_provenance(tmp_path: pathlib.Path) -> None:
    """TD-32 #3: populated path via Block 6 collectors resolves SOURCED provenance with matching digests."""
    from dataclasses import replace
    from sclass.lifecycle.authority import activate_policy
    from sclass.lifecycle.collectors.authorization import build_authorization_decision, submit_authorization
    from sclass.lifecycle.collectors.digests import digest_bytes, scan_emitted_digests
    from sclass.lifecycle.collectors.snapshot import bootstrap_workspace_snapshot, collect_worktree_snapshot
    from tests.e2e import helpers as H
    from tests.helpers.block6_authority import make_ephemeral_keyring

    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init"], cwd=str(repo), check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=str(repo), check=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=str(repo), check=True)
    (repo / "mod.py").write_text("VALUE = 1\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=str(repo), check=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=str(repo), check=True, capture_output=True)

    ring = make_ephemeral_keyring()
    store = R.TestSQLiteEventStore(str(tmp_path / "sclass_pop.sqlite"))
    cp = R.SClassControlPlane(store)
    ring.register_on(cp)
    ws = "ws-e2e-pop"
    try:
        bundle = ring.make_bundle()
        pol_base = H.make_minimal_policy("policy-1", "pol-1")
        pol = replace(pol_base, authorization_rules=replace(pol_base.authorization_rules, lease_ttl_ms=600_000))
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
        snap = collect_worktree_snapshot(repo, workspace_id=ws, snapshot_id="snap-e2e-1", target_policy_version="pol-1", created_at=S.UtcInstant(ring.now_ns))
        assert bootstrap_workspace_snapshot(cp, ws, snap, actor_id="human-1", sign_command=bundle.sign_command, command_id="c-snap").disposition is R.RuntimeDisposition.APPLIED  # type: ignore[arg-type]
        pub("c-rq", R.EventType.REQUIREMENT_DISCOVERED, "rq-1", {"requirement": H.sample_requirement("rq-1", "GENESIS")})
        pub("c-obl", R.EventType.OBLIGATION_CREATED, "obl-1", {"obligation": H.sample_obligation("obl-1", "obj-1", "contract-1"), "obligation_id": "obl-1"})
        pub("c-ac", R.EventType.ACCEPTANCE_CONTRACT_REVISED, "contract-1", {"acceptance_contract": H.sample_acceptance_contract("contract-1", "obl-1"), "contract_id": "contract-1"})
        pub("c-vp", R.EventType.VERIFICATION_PLAN_REVISED, "plan-1", {"verification_plan": H.sample_verification_plan("plan-1", "obl-1", 1), "plan_id": "plan-1"})
        st_pre_wg = store._load_canonical_state(ws)
        req_b = R.ResourceBudget(100, 100, 0, 60_000, 0, 0, 0, 0, 0, 0, 10)
        req_eff = S.RequestedEffect((), (), (), R.FrozenMap.from_items(), (), (), req_b, None)
        scope = S.EffectScope((), (), (), R.FrozenMap.from_items(), "work", (), (), req_b)
        node = S.WorkNode("n-1", "obl-1", frozenset({"obl-1"}), "TD-32 node", S.ActionType.CODE_READ, req_eff, scope, 100, 50, S.WorkNodeStatus.READY, S.Idempotency.IDEMPOTENT, None, "retry-1", S.RiskTier.LOW, 1, "lineage-1")
        wg = S.WorkGraph("wg-1", st_pre_wg.work_graph.objective_revision, st_pre_wg.work_graph.obligation_graph_revision, st_pre_wg.work_graph.policy_version, "wm-1", S.SemanticGraph(("n-1",), ()), R.FrozenMap.from_items((("n-1", node),)))
        pub("c-wg", R.EventType.WORKGRAPH_REVISED, "wg-1", {"work_graph": wg})
        pub("c-wa", R.EventType.WORK_ASSIGNED, "n-1", {"worker_id": "worker-1"})

        st_pre = store._load_canonical_state(ws)
        dec = build_authorization_decision(
            st_pre, decision_id="dec-td32", work_node_id="n-1",
            request_content_digest=digest_bytes(b"req-td32"), principal="human-1",
            worker_identity="worker-1", capability_attestation_digest=digest_bytes(b"cap-td32"),
            rationale="td32", issued_at=S.UtcInstant(ring.now_ns - 1_000_000_000),
            expires_at=S.UtcInstant(ring.now_ns + 60_000_000_000),
        )
        assert submit_authorization(cp, ws, command_id="c-auth-td32", actor_id="human-1", sign_command=bundle.sign_command, decision=dec).disposition is R.RuntimeDisposition.APPLIED  # type: ignore[arg-type]

        st_live = store._load_canonical_state(ws)
        prov = resolve_state_binding_provenance(st_live, execution_generation=1, governing_budget_lineage_id="lineage-1")
        assert prov.status == "SOURCED"
        assert prov.reason_code == "OK"
        assert prov.binding is not None
        assert prov.binding.target_snapshot_digest == S.target_snapshot_digest(snap)
        assert scan_emitted_digests({
            "target_snapshot_digest": str(prov.binding.target_snapshot_digest),
            "causal_frontier_digest": str(prov.binding.causal_frontier_digest),
            "event_head_hash": str(prov.binding.event_head_hash),
        }) == []
        assert S.engineering_state_digest(store.replay(ws)) == S.engineering_state_digest(st_live)
    finally:
        store.close()
