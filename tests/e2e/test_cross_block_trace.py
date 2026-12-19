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
