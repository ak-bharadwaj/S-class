"""Tests for WI-121 Qualified MCP Wire Contract (PR 5b)."""
from __future__ import annotations

import io
import json
import pathlib
import random
import subprocess
import sys
from typing import Any, Dict, Mapping

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
for _p in (REPO_ROOT, REPO_ROOT / "src", REPO_ROOT / "10-CONFORMANCE", REPO_ROOT / "20-RUNTIME"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import sclass_semantics_v6_0_1 as S  # noqa: E402
from sclass_runtime_v6_0_1 import SClassControlPlane, SQLiteEventStore  # noqa: E402
from sclass.mcp import SClassMCPServer  # noqa: E402
from sclass.mcp.wire import (  # noqa: E402
    DEFAULT_PAGE_SIZE,
    MAX_PAGE_SIZE,
    MAX_REQUEST_BYTES,
    MCPWireRouter,
    WIRE_METHODS,
    WireErrorCode,
    canonical_json_bytes,
    compute_payload_digest,
    detect_transport_authority_claim,
    evaluate_wire_envelope_must,
    evaluate_wire_idempotency_must,
    evaluate_wire_session_bindings_must,
    validate_wire_request,
    validate_wire_response,
)
from sclass.mcp.wire.schemas import (  # noqa: E402
    ALLOWED_GATE_OUTPUTS,
    MAX_RESPONSE_BYTES,
    MAX_TOP_LEVEL_FIELDS,
    MCP_REQUEST_ENVELOPE_SCHEMA,
    MCP_RESPONSE_ENVELOPE_SCHEMA,
)
from sclass.guidance.producers import BLOCK5_MUST_PRODUCERS  # noqa: E402
from sclass.product.gate import GateState  # noqa: E402
from tests.block5.test_c0_provenance import _make_canonical_state  # noqa: E402
from tests.helpers.qualification_helpers import test_only_registry_authority  # noqa: E402

CONFORMANCE_JSONL = REPO_ROOT / "tests" / "block5" / "conformance" / "mcp_v1_conformance.jsonl"


def _make_envelope(
    method: str,
    payload: Dict[str, Any],
    *,
    protocol_version: str = "1.0",
    request_id: str = "req-1",
    principal_ref: str = "human-dev-1",
    task_ref: str | None = "TASK-10",
    session_binding_ref: str = "sb-session-canonical-1",
    idempotency_key: str | None = "idem-1",
    authority_class: str = "GUIDANCE",
) -> Dict[str, Any]:
    return {
        "protocol_version": protocol_version,
        "method": method,
        "request_id": request_id,
        "principal_ref": principal_ref,
        "task_ref": task_ref,
        "session_binding_ref": session_binding_ref,
        "idempotency_key": idempotency_key,
        "request_digest": compute_payload_digest(method, payload),
        "payload": payload,
        "authority_class": authority_class,
    }


def _seed_store_with_retry_budget(db_path: pathlib.Path, ws_id: str = "ws-c0") -> str:
    store = SQLiteEventStore(str(db_path))
    try:
        st = store._load_canonical_state(ws_id)
        d1 = S.digest("sclass/wire-test/v1", "retry-seed")
        rb = S.RetryBudget("rb-task-10", "TASK-10", 2, 0, 0, None, 1)
        ev = S.CanonicalEvent.create(
            "evt-rb-1",
            "commit-rb-1",
            ws_id,
            1,
            S.EventType.RETRY_CONSUMED,
            S.EVENT_SCHEMA_VERSION,
            "rb-task-10",
            S.ActorIdentity("system", S.ActorKind.SYSTEM, None),
            "test-causation",
            "test-correlation",
            S.FrozenMap.from_items((("retry_budget", rb), ("budget_id", "rb-task-10"))),
            st.event_head_hash,
            st.policy_version,
            S.REDUCER_VERSION,
            S.UtcInstant(5),
        )
        derived = S.REFERENCE_REDUCER.reduce(st, ev)
        sd = S.engineering_state_digest(derived)
        provisional = S.CommitRecord(
            "commit-rb-1",
            ws_id,
            (ev.event_id, f"state:{ws_id}"),
            (ev.event_hash, sd),
            ("event", "state"),
            st.event_head_hash,
            ev.event_hash,
            derived.state_revision,
            ev.event_sequence,
            ev.event_sequence,
            S.COMMIT_SCHEMA_VERSION,
            S.Digest("sha256:" + "0" * 64),
            S.CommitState.COMMITTED,
            5,
            5,
            sd,
        )
        commit = S.replace(provisional, commit_digest=S.commit_record_digest(provisional))
        store.append_batch_in_transaction((ev,), commit, st.event_head_hash)
    finally:
        store.close()
    return str(db_path)


def _make_deterministic_conformance_state(ws_id: str = "ws-c0") -> tuple[S.EngineeringState, S.GoverningBudgetLineage]:
    """Build host-, path-, and Python-version-independent canonical EngineeringState for conformance replay."""
    st0 = S.genesis_engineering_state(ws_id)
    d1 = S.digest("sclass/conformance-fixed/v1", "seed")
    snap_id = "snap-ws-c0-fixed-1"
    dep_map = S.FrozenMap.from_items((("python", S.Digest("sha256:" + "5" * 64)),))
    target_snap = S.TargetSnapshot(
        snapshot_id=snap_id,
        workspace_id=ws_id,
        repository_identity_digest=S.digest("sclass/conformance-fixed/v1", "repo"),
        workspace_state_digest=S.digest("sclass/conformance-fixed/v1", "ws"),
        dependency_lock_digest=None,
        generated_state_digest=None,
        untracked_manifest_digest=S.digest("sclass/conformance-fixed/v1", "untracked"),
        environment_digest=S.digest("sclass/conformance-fixed/v1", "env"),
        toolchain_digest=S.digest("sclass/conformance-fixed/v1", "toolchain"),
        external_state_reference_digests=(),
        dependency_digests=dep_map,
        target_policy_version="6.0.1",
        created_at=S.UtcInstant(1000),
    )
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
    pol = S.Policy(
        "pol-c0",
        "6.0.1",
        S.RiskMapping("rm-1", (), profiles),
        S.AuthorizationRules(60000, 60000, ("worker",), False, ()),
        S.EvidenceRules((), False, 1024),
        S.RetryRules(3, 1),
        S.BudgetRules(z_budget, 5000),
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
    es = S.EngineeringSnapshot(
        "es-fixed-1",
        1,
        target_snap.workspace_state_digest,
        S.ContentManifestState(target_snap.workspace_state_digest, 1),
        "wm-fixed-1",
        "6.0.1",
        "sclass-classifier-v1",
        "6.0.1",
        "python-fixed",
        S.digest("sclass/conformance-fixed/v1", "pf"),
    )
    si = S.StructuredIntent(1, "build fixed sample module", ("mod.py",), ("none",), ("mod.py",), ("pass",))
    obj_rev = S.ObjectiveRevision("rev-fixed-1", 1, si, (), (), (), es, None)
    obj = S.CanonicalObjective("obj-fixed-1", ws_id, (obj_rev,))
    req_eff = S.RequestedEffect((), (), (), S.FrozenMap.from_items(), (), (), z_budget, None)
    scope = S.EffectScope((), (), (), S.FrozenMap.from_items(), ".", (), (), z_budget)
    lineage_id = "lineage-c0-node-1"
    node = S.WorkNode(
        "node-1",
        "obl-1",
        frozenset({"obl-1"}),
        "implement",
        S.ActionType.CODE_EDIT,
        req_eff,
        scope,
        100,
        1000,
        S.WorkNodeStatus.READY,
        S.Idempotency.IDEMPOTENT,
        "worker-1",
        "rb-task-10",
        S.RiskTier.LOW,
        1,
        lineage_id,
    )
    wg = S.WorkGraph(
        "wg-rev-1",
        "rev-fixed-1",
        "og-rev-1",
        "6.0.1",
        "wm-fixed-1",
        S.SemanticGraph(("node-1",), ()),
        S.FrozenMap.from_items((("node-1", node),)),
    )
    lineage = S.GoverningBudgetLineage(
        lineage_id=lineage_id,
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
    dec = S.AuthorizationDecision(
        "dec-auth-1",
        "prop-1",
        S.digest("sclass/req/v1", "fixed"),
        d1,
        S.AuthorizationState.ALLOW,
        S.Authority.USER,
        "principal-human-1",
        ("RULE-C0",),
        "canonical authorized decision",
        S.UtcInstant(10),
        S.UtcInstant(10**12),
        "rev-fixed-1",
        "worker-1",
        S.digest("sclass/cap/v1", "cap"),
        "6.0.1",
        scope,
        snap_id,
        S.RiskTier.LOW,
    )
    st1 = S.replace(
        st0,
        objective=obj,
        work_graph=wg,
        target_snapshot=target_snap,
        workspace_snapshot_id=snap_id,
        active_policy=pol,
        policy_version="6.0.1",
        policy_digest=pol_dig,
        event_sequence=5,
        event_head_hash=S.digest("sclass/event-head/v1", "evt-5"),
        governing_budget_lineages=S.FrozenMap.from_items(((lineage_id, lineage),)),
    )
    frontier = S.canonical_causal_frontier(st1, dec, lineage, S.RiskTier.LOW)
    return S.replace(st1, causal_frontier=frontier), lineage


def test_wire_conformance_transcript_byte_identical_replay(tmp_path: pathlib.Path) -> None:
    """Replay every golden method & error pair from mcp_v1_conformance.jsonl through kernel SClassMCPServer stdio."""
    state, lineage = _make_deterministic_conformance_state(ws_id="ws-c0")
    lines = [ln for ln in CONFORMANCE_JSONL.read_text(encoding="utf-8").splitlines() if ln.strip()]
    assert len(lines) == 17
    assert len(lines) >= len(WIRE_METHODS) + len(WireErrorCode)

    per_dir_bytes: list[list[bytes]] = []
    for sub_name in ("replay_a", "replay_b"):
        sub_dir = tmp_path / sub_name
        sub_dir.mkdir()
        db_file = _seed_store_with_retry_budget(sub_dir / "wire_conf.sqlite", ws_id="ws-c0")
        empty_db = sub_dir / "empty_conf.sqlite"
        est = SQLiteEventStore(str(empty_db))
        est.close()

        srv = SClassMCPServer(workspace_root=sub_dir, db_path=str(db_file))
        srv.wire_router.workspace_id = "ws-c0"
        empty_srv = SClassMCPServer(workspace_root=sub_dir, db_path=str(empty_db))
        empty_srv.wire_router.workspace_id = "ws-c0"
        captured: list[bytes] = []
        try:
            seen_methods = set()
            seen_errors = set()
            for raw_line in lines:
                entry = json.loads(raw_line)
                cid = entry["case_id"]
                req = entry["request"]
                exp_resp_bytes = canonical_json_bytes(entry["response"])
                use_empty = bool(entry.get("use_empty_state"))
                active_srv = empty_srv if use_empty else srv
                if cid == "err_internal_error":
                    active_srv.wire_router.set_step_pack_compiler(
                        lambda **kw: (_ for _ in ()).throw(RuntimeError("simulated compiler fault"))
                    )
                else:
                    active_srv.wire_router.set_step_pack_compiler(None)

                # Exercise the kernel stdio JSON-RPC loop directly (TD-25)
                rpc_in = io.StringIO(
                    json.dumps({"jsonrpc": "2.0", "id": cid, "method": req["method"], "params": req}) + "\n"
                )
                rpc_out = io.StringIO()
                active_srv.run_stdio(
                    stdin=rpc_in,
                    stdout=rpc_out,
                    canonical_state=None if use_empty else state,
                    governing_budget_lineage_id=None if use_empty else lineage.lineage_id,
                )
                out_lines = [json.loads(ln) for ln in rpc_out.getvalue().splitlines() if ln.strip()]
                assert len(out_lines) == 1, f"Expected 1 JSON-RPC response on {cid}"
                rpc_resp = out_lines[0]
                assert rpc_resp["jsonrpc"] == "2.0"
                assert rpc_resp["id"] == cid
                envelope = rpc_resp["result"]
                got_bytes = canonical_json_bytes(envelope)
                assert got_bytes == exp_resp_bytes, f"Mismatch on {cid}"
                captured.append(got_bytes)

                ok_resp, msg = validate_wire_response(envelope)
                assert ok_resp, msg
                if isinstance(req, Mapping) and req.get("method") in WIRE_METHODS and envelope["error"] is None:
                    seen_methods.add(req["method"])
                if envelope["error"] is not None:
                    seen_errors.add(envelope["error"]["code"])
            assert len(captured) == 17
            assert seen_methods == set(WIRE_METHODS)
            assert seen_errors == {e.value for e in WireErrorCode}
        finally:
            srv.wire_router.close()
            empty_srv.wire_router.close()
        per_dir_bytes.append(captured)

    assert per_dir_bytes[0] == per_dir_bytes[1]

    # Also verify tools/call JSON-RPC framing across all 17 cases through SClassMCPServer.run_stdio
    tc_dir = tmp_path / "tools_call"
    tc_dir.mkdir()
    tc_db = _seed_store_with_retry_budget(tc_dir / "wire_tc.sqlite", ws_id="ws-c0")
    tc_empty_db = tc_dir / "empty_tc.sqlite"
    est_tc = SQLiteEventStore(str(tc_empty_db))
    est_tc.close()
    tc_srv = SClassMCPServer(workspace_root=tc_dir, db_path=str(tc_db))
    tc_srv.wire_router.workspace_id = "ws-c0"
    tc_empty_srv = SClassMCPServer(workspace_root=tc_dir, db_path=str(tc_empty_db))
    tc_empty_srv.wire_router.workspace_id = "ws-c0"
    try:
        for raw_line in lines:
            entry = json.loads(raw_line)
            cid = entry["case_id"]
            req = entry["request"]
            use_empty = bool(entry.get("use_empty_state"))
            active_srv = tc_empty_srv if use_empty else tc_srv
            if cid == "err_internal_error":
                active_srv.wire_router.set_step_pack_compiler(
                    lambda **kw: (_ for _ in ()).throw(RuntimeError("simulated compiler fault"))
                )
            else:
                active_srv.wire_router.set_step_pack_compiler(None)
            tc_in = io.StringIO(
                json.dumps(
                    {
                        "jsonrpc": "2.0",
                        "id": f"tc-{cid}",
                        "method": "tools/call",
                        "params": {"name": req["method"], "arguments": req},
                    }
                )
                + "\n"
            )
            tc_out = io.StringIO()
            active_srv.run_stdio(
                stdin=tc_in,
                stdout=tc_out,
                canonical_state=None if use_empty else state,
                governing_budget_lineage_id=None if use_empty else lineage.lineage_id,
            )
            parsed = json.loads(tc_out.getvalue().splitlines()[0])
            tool_env = json.loads(parsed["result"]["content"][0]["text"])
            assert canonical_json_bytes(tool_env) == canonical_json_bytes(entry["response"])
    finally:
        tc_srv.wire_router.close()
        tc_empty_srv.wire_router.close()


def test_wire_stdio_subprocess_roundtrip(tmp_path: pathlib.Path) -> None:
    """Real subprocess stdio JSON-RPC round-trip covering v1 wire tool and legacy ping."""
    db_path = tmp_path / "stdio_wire.sqlite"
    store = SQLiteEventStore(str(db_path))
    store.close()

    req_art = _make_envelope(
        "artifact_submit",
        {
            "artifact_type": "Plan",
            "artifact_digest": "sha256:" + "a" * 64,
            "task_ref": "TASK-10",
            "authority_class": "PROCESS_ARTIFACT",
        },
        request_id="stdio-req-1",
        idempotency_key="stdio-idem-1",
    )
    rpc_lines = [
        json.dumps({"jsonrpc": "2.0", "id": 1, "method": "ping"}),
        json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "artifact_submit", "arguments": req_art}}),
    ]
    proc = subprocess.run(
        [sys.executable, "-m", "sclass.mcp", "--workspace", str(tmp_path), "--db", str(db_path)],
        input="\n".join(rpc_lines) + "\n",
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert proc.returncode == 0, proc.stderr
    out_lines = [json.loads(line) for line in proc.stdout.splitlines() if line.strip()]
    assert len(out_lines) == 2
    assert out_lines[0] == {"jsonrpc": "2.0", "id": 1, "result": {}}
    tool_env = json.loads(out_lines[1]["result"]["content"][0]["text"])
    assert tool_env["result"] == "ACCEPTED"
    assert tool_env["gate_output"]["state"] == "SATISFIED"


def test_wire_idempotency_and_drop_non_authoritative_db_independence(tmp_path: pathlib.Path) -> None:
    """Same identity+digest replays identical bytes; changed payload raises DUPLICATE_REQUEST; dropping DB alters zero verdicts."""
    (tmp_path / "mod.py").write_text("def x(): return 1\n", encoding="utf-8")
    state, lineage = _make_canonical_state(tmp_path, ws_id="ws-c0")
    db_path = tmp_path / "canon.sqlite"
    store = SQLiteEventStore(str(db_path))
    store.close()
    transport_db = tmp_path / "transport_idem.sqlite"

    router = MCPWireRouter(db_path=db_path, workspace_id="ws-c0", transport_db_path=transport_db)
    try:
        req1 = _make_envelope(
            "patch_validate",
            {
                "delta_ref": "mod.py",
                "target_snapshot_ref": state.workspace_snapshot_id,
                "scope_digest": "sha256:" + "b" * 64,
                "test_input_set_digest": "sha256:" + "c" * 64,
            },
            request_id="req-p1",
            idempotency_key="idem-same",
        )
        out1 = router.handle_request(req1, canonical_state=state, governing_budget_lineage_id=lineage.lineage_id)
        assert out1.idempotent_replay is False
        assert out1.envelope["gate_output"]["state"] == "SATISFIED"

        # Retry with exact same identity & payload -> byte-identical replay
        out2 = router.handle_request(req1, canonical_state=state, governing_budget_lineage_id=lineage.lineage_id)
        assert out2.idempotent_replay is True
        assert out2.canonical_bytes == out1.canonical_bytes

        # Same identity + different payload -> VERSION_CONFLICT (DUPLICATE_REQUEST), never re-executes
        req_conflict = _make_envelope(
            "patch_validate",
            {
                "delta_ref": "other.py",
                "target_snapshot_ref": state.workspace_snapshot_id,
                "scope_digest": "sha256:" + "b" * 64,
                "test_input_set_digest": "sha256:" + "c" * 64,
            },
            request_id="req-p1",
            idempotency_key="idem-same",
        )
        out_conf = router.handle_request(req_conflict, canonical_state=state, governing_budget_lineage_id=lineage.lineage_id)
        assert out_conf.version_conflict is True
        assert out_conf.envelope["error"]["code"] == WireErrorCode.DUPLICATE_REQUEST.value
        assert "VERSION_CONFLICT" in out_conf.envelope["error"]["message"]
        assert out_conf.envelope["gate_output"]["state"] == "MISSING"
    finally:
        router.close()

    # Drop the non-authoritative transport SQLite DB completely -> gate verdict unchanged!
    assert transport_db.exists()
    transport_db.unlink()
    router2 = MCPWireRouter(db_path=db_path, workspace_id="ws-c0", transport_db_path=transport_db)
    try:
        out_after_drop = router2.handle_request(req1, canonical_state=state, governing_budget_lineage_id=lineage.lineage_id)
        assert out_after_drop.envelope["gate_output"]["state"] == out1.envelope["gate_output"]["state"]
        assert out_after_drop.envelope["result"] == out1.envelope["result"]
    finally:
        router2.close()


def test_wire_500_seeded_fuzz_zero_satisfied_on_violations(tmp_path: pathlib.Path) -> None:
    """500 mutated envelopes (drop key, wrong type, extra key, oversize, unsupported version, conflict) => 0 SATISFIED."""
    (tmp_path / "mod.py").write_text("def x(): return 1\n", encoding="utf-8")
    state, lineage = _make_canonical_state(tmp_path, ws_id="ws-c0")
    router = MCPWireRouter(db_path=tmp_path / "fuzz.sqlite", workspace_id="ws-c0")
    rng = random.Random(20261208)

    base_payload = {
        "task_ref": "TASK-10",
        "phase": "P5",
        "last_gate_digest": "sha256:" + "d" * 64,
    }
    try:
        for idx in range(500):
            base = _make_envelope("next_step", dict(base_payload), request_id=f"fuzz-{idx}", idempotency_key=f"k-{idx}")
            kind = idx % 6
            mutated: Any
            if kind == 0:
                # Drop a required top-level or payload key
                mutated = dict(base)
                drop_k = rng.choice(["protocol_version", "request_id", "principal_ref", "session_binding_ref", "payload"])
                mutated.pop(drop_k)
            elif kind == 1:
                # Wrong type
                mutated = dict(base)
                mutated["payload"] = dict(base["payload"], phase=rng.choice([123, None, ["P5"], {"phase": "P5"}]))
                mutated["request_digest"] = compute_payload_digest("next_step", mutated["payload"])
            elif kind == 2:
                # Extra unknown key on envelope or closed payload
                mutated = dict(base)
                if idx % 2 == 0:
                    mutated[f"extra_field_{idx}"] = "rogue"
                else:
                    mutated["payload"] = dict(base["payload"], extra_param="rogue")
                    mutated["request_digest"] = compute_payload_digest("next_step", mutated["payload"])
            elif kind == 3:
                # Unsupported protocol version
                mutated = dict(base)
                mutated["protocol_version"] = rng.choice(["0.1", "2.0", "99.0"])
            elif kind == 4:
                # Oversize > 1 MiB
                mutated = dict(base)
                mutated["payload"] = dict(base["payload"], task_ref="T" * (MAX_REQUEST_BYTES + 100))
                mutated["request_digest"] = compute_payload_digest("next_step", mutated["payload"])
            else:
                # Request digest mismatch
                mutated = dict(base)
                mutated["request_digest"] = "sha256:" + "e" * 64

            out = router.handle_request(mutated, canonical_state=state, governing_budget_lineage_id=lineage.lineage_id)
            assert out.envelope["gate_output"]["state"] != "SATISFIED", f"Fuzz case {idx} (kind={kind}) unexpectedly SATISFIED"
            assert out.envelope["error"] is not None
    finally:
        router.close()


def test_wi121_three_musts_producers_positive_negative_and_twins(tmp_path: pathlib.Path) -> None:
    """Producers for PD-CH7-016, PD-CH7-009, PD-CH7-012 wired to real router inputs + registry.evaluate."""
    (tmp_path / "mod.py").write_text("def x(): return 1\n", encoding="utf-8")
    state, lineage = _make_canonical_state(tmp_path, ws_id="ws-c0")
    reg_auth = test_only_registry_authority()
    router = MCPWireRouter(db_path=tmp_path / "m.sqlite", workspace_id="ws-c0")
    try:
        # --- PD-CH7-016 ---
        req_ok = _make_envelope(
            "session_open",
            {
                "task_ref": "TASK-10",
                "principal_ref": "human-dev-1",
                "target_snapshot_ref": state.workspace_snapshot_id,
                "requested_capabilities": ["guidance.read"],
            },
            request_id="must-16",
            idempotency_key="idem-16",
        )
        out_ok = router.handle_request(req_ok, canonical_state=state, governing_budget_lineage_id=lineage.lineage_id)
        v16_pos = evaluate_wire_envelope_must(raw_request=req_ok, response_envelope=out_ok.envelope, registry_authority=reg_auth)
        assert v16_pos.state == GateState.SATISFIED

        req_bad_ver = dict(req_ok, protocol_version="9.9")
        out_bad_ver = router.handle_request(req_bad_ver, canonical_state=state, governing_budget_lineage_id=lineage.lineage_id)
        assert out_bad_ver.envelope["error"]["code"] == "UNSUPPORTED_VERSION"
        v16_neg = evaluate_wire_envelope_must(raw_request=req_bad_ver, response_envelope=out_bad_ver.envelope, registry_authority=reg_auth)
        assert v16_neg.state == GateState.MISSING
        assert "Unsupported wire protocol version" in v16_neg.detail

        # Twin (omit session_binding_ref)
        req_twin = dict(req_ok)
        req_twin.pop("session_binding_ref")
        v16_twin = evaluate_wire_envelope_must(raw_request=req_twin, response_envelope=out_bad_ver.envelope, registry_authority=reg_auth)
        assert v16_twin.state == GateState.MISSING

        # --- PD-CH7-009 ---
        out_replay = router.handle_request(req_ok, canonical_state=state, governing_budget_lineage_id=lineage.lineage_id)
        req_conf = _make_envelope(
            "session_open",
            {
                "task_ref": "TASK-99",
                "principal_ref": "human-dev-1",
                "target_snapshot_ref": state.workspace_snapshot_id,
                "requested_capabilities": ["guidance.read"],
            },
            request_id="must-16",
            idempotency_key="idem-16",
        )
        out_conf = router.handle_request(req_conf, canonical_state=state, governing_budget_lineage_id=lineage.lineage_id)
        v09_pos = evaluate_wire_idempotency_must(
            idempotent_replay_bytes_equal=(out_replay.canonical_bytes == out_ok.canonical_bytes),
            conflict_detected=out_conf.version_conflict,
            version_conflict_typed_error=(out_conf.envelope["error"]["code"] == "DUPLICATE_REQUEST"),
            registry_authority=reg_auth,
        )
        assert v09_pos.state == GateState.SATISFIED

        v09_neg = evaluate_wire_idempotency_must(
            idempotent_replay_bytes_equal=False,
            conflict_detected=True,
            version_conflict_typed_error=False,
            registry_authority=reg_auth,
        )
        assert v09_neg.state == GateState.MISSING
        assert "not idempotent" in v09_neg.detail

        v09_twin = evaluate_wire_idempotency_must(
            idempotent_replay_bytes_equal=True,
            conflict_detected=True,
            version_conflict_typed_error=False,
            registry_authority=reg_auth,
        )
        assert v09_twin.state == GateState.MISSING

        # --- PD-CH7-012 ---
        assert out_ok.session_record is not None
        v12_pos = evaluate_wire_session_bindings_must(
            session_bindings=out_ok.session_record.to_bindings_dict(),
            transport_claims_canonical_authority=(detect_transport_authority_claim(req_ok) is not None),
            registry_authority=reg_auth,
        )
        assert v12_pos.state == GateState.SATISFIED

        req_usurp = dict(req_ok, payload=dict(req_ok["payload"]))
        out_usurp = router.handle_request(
            req_usurp,
            canonical_state=state,
            governing_budget_lineage_id=lineage.lineage_id,
            transport_metadata={"phase_status": "COMPLETED"},
        )
        assert out_usurp.transport_claim_rejected is True
        v12_neg = evaluate_wire_session_bindings_must(
            session_bindings=out_ok.session_record.to_bindings_dict(),
            transport_claims_canonical_authority=True,
            registry_authority=reg_auth,
        )
        assert v12_neg.state == GateState.MISSING
        assert "transport_claims_canonical_authority" in v12_neg.detail

        v12_twin = evaluate_wire_session_bindings_must(
            session_bindings={"task_id": "TASK-10"},  # missing target_snapshot/canonical_revision/pins
            transport_claims_canonical_authority=False,
            registry_authority=reg_auth,
        )
        assert v12_twin.state == GateState.MISSING
    finally:
        router.close()


def test_wire_schemas_and_session_c11_validation_branches(tmp_path: pathlib.Path) -> None:
    """Cover remaining request/response schema caps, detect_transport_authority_claim list recursion, and SessionRegistry validation."""
    # wire/session.py: list/tuple recursion & all 8 TRANSPORT_AUTHORITY_CLAIM_KEYS + frozen SessionBindingRecord + open_session or->and
    from dataclasses import FrozenInstanceError
    from sclass.guidance.provenance import StateBindingProvenance
    from sclass.mcp.wire.session import SessionRegistry, TRANSPORT_AUTHORITY_CLAIM_KEYS

    assert len(TRANSPORT_AUTHORITY_CLAIM_KEYS) == 8
    for auth_key in (
        "phase_status",
        "approved",
        "approval",
        "canonical_approval",
        "canonical_phase_status",
        "authority_override",
        "transport_claims_canonical_authority",
        "state_binding_override",
    ):
        det = detect_transport_authority_claim({auth_key.upper(): True})
        assert det is not None and "Transport metadata key" in det and auth_key.upper() in det and "cannot claim canonical authority" in det

    assert detect_transport_authority_claim([{"ok": 1}, "safe"]) is None
    assert "phase_status" in (detect_transport_authority_claim([{"ok": 1}, {"phase_status": "COMPLETE"}]) or "")
    nested_det = detect_transport_authority_claim({"safe": {"nested_ok": True}, "nested_bad": {"approved": True}})
    assert nested_det is not None and "approved" in nested_det

    state, lineage = _make_canonical_state("ws-c11-sess")
    from sclass.guidance.provenance import resolve_state_binding_provenance

    prov_ok = resolve_state_binding_provenance(state, execution_generation=1, governing_budget_lineage_id=lineage.lineage_id)
    prov_blocked = StateBindingProvenance(
        status="BLOCKED",
        workspace_id="ws-c11-sess",
        reason_code="TEST_BLOCK",
        detail="blocked",
    )
    reg = SessionRegistry()
    valid_rec = reg.open_session(
        principal_ref="human-dev-1",
        task_ref="T1",
        target_snapshot_ref="sha256:" + "1" * 64,
        requested_capabilities=("status",),
        provenance=prov_ok,
        pinned_skill_digests=("sha256:" + "2" * 64,),
        pinned_pack_digests=("sha256:" + "3" * 64,),
    )
    with pytest.raises(FrozenInstanceError):
        valid_rec.task_ref = "mutated"  # type: ignore[misc]

    with pytest.raises(ValueError, match="Cannot bind session.*TEST_BLOCK"):
        reg.open_session(
            principal_ref="human-dev-1",
            task_ref="T1",
            target_snapshot_ref="sha256:" + "1" * 64,
            requested_capabilities=("status",),
            provenance=prov_blocked,
            pinned_skill_digests=("sha256:" + "2" * 64,),
            pinned_pack_digests=("sha256:" + "3" * 64,),
        )
    for bad_prov in (
        StateBindingProvenance(status="SOURCED", workspace_id="ws-c11-sess", binding=prov_ok.binding, binding_digest=None),
        StateBindingProvenance(status="SOURCED", workspace_id="ws-c11-sess", binding=None, binding_digest="sha256:" + "1" * 64),
        StateBindingProvenance(status="BLOCKED", workspace_id="ws-c11-sess", binding=prov_ok.binding, binding_digest="sha256:" + "1" * 64),
    ):
        with pytest.raises(ValueError):
            reg.open_session(
                principal_ref="human-dev-1",
                task_ref="T1",
                target_snapshot_ref="sha256:" + "1" * 64,
                requested_capabilities=("status",),
                provenance=bad_prov,
                pinned_skill_digests=("sha256:" + "2" * 64,),
                pinned_pack_digests=("sha256:" + "3" * 64,),
            )
    with pytest.raises(ValueError, match="non-empty"):
        reg.open_session(
            principal_ref="human-dev-1",
            task_ref="T1",
            target_snapshot_ref="sha256:" + "1" * 64,
            requested_capabilities=("status",),
            provenance=prov_ok,
            pinned_skill_digests=(),
            pinned_pack_digests=("sha256:" + "3" * 64,),
        )
    with pytest.raises(ValueError, match="zero digest"):
        reg.open_session(
            principal_ref="human-dev-1",
            task_ref="T1",
            target_snapshot_ref="sha256:" + "0" * 64,
            requested_capabilities=("status",),
            provenance=prov_ok,
            pinned_skill_digests=("sha256:" + "2" * 64,),
            pinned_pack_digests=("sha256:" + "3" * 64,),
        )
    with pytest.raises(ValueError, match="canonical non-zero"):
        reg.open_session(
            principal_ref="human-dev-1",
            task_ref="T1",
            target_snapshot_ref="sha256:" + "1" * 64,
            requested_capabilities=("status",),
            provenance=prov_ok,
            pinned_skill_digests=("not-a-digest",),
            pinned_pack_digests=("sha256:" + "3" * 64,),
        )
    assert reg.get("missing-session") is None

    # wire/schemas.py: non-mapping, unserializable, too many fields, invalid response schema & size cap
    ok_map, code_map, _ = validate_wire_request("not-a-mapping")  # type: ignore[arg-type]
    assert not ok_map and code_map == WireErrorCode.INVALID_REQUEST

    ok_ser, code_ser, _ = validate_wire_request({"bad": object()})
    assert not ok_ser and code_ser == WireErrorCode.INVALID_REQUEST

    many_fields = {f"k{i}": i for i in range(60)}
    ok_many, code_many, _ = validate_wire_request(many_fields)
    assert not ok_many and code_many == WireErrorCode.INVALID_REQUEST

    ok_rser, _ = validate_wire_response({"bad": object()})
    assert not ok_rser

    ok_rcap, _ = validate_wire_response({"ok": "x" * 200}, max_response_bytes=16)
    assert not ok_rcap

    ok_rschema, rmsg = validate_wire_response({"protocol_version": "1.0"})
    assert not ok_rschema and "MCPResponseEnvelope violation" in rmsg


def test_wire_handlers_c11_validation_and_error_branches(tmp_path: pathlib.Path) -> None:
    """Cover get_resource, transport_session_uuid, blocked provenance, steppack failure, snapshot/delta/cursor/retry edges."""
    state, lineage = _make_canonical_state("ws-h-c11")
    db_path = tmp_path / "handlers_c11.sqlite"
    store = SQLiteEventStore(str(db_path))
    store.close()
    router = MCPWireRouter(db_path=db_path, workspace_id="ws-h-c11", transport_db_path=tmp_path / "t.sqlite")
    try:
        assert router.get_resource("sclass://nonexistent") is None

        # 1. Empty store provenance blocked on session_open, next_step, patch_validate
        empty_db = tmp_path / "empty_c11.sqlite"
        st_e = SQLiteEventStore(str(empty_db))
        st_e.close()
        empty_router = MCPWireRouter(db_path=empty_db, workspace_id="ws-empty", transport_db_path=tmp_path / "te.sqlite")
        try:
            so_blk = empty_router.handle_request(
                _make_envelope(
                    "session_open",
                    {"principal_ref": "human-dev-1", "task_ref": "T1", "requested_capabilities": ["status"], "target_snapshot_ref": "snap-1"},
                    request_id="req-so-blk",
                )
            )
            assert so_blk.envelope["result"] == "BLOCKED"
            ns_blk = empty_router.handle_request(
                _make_envelope(
                    "next_step",
                    {"last_gate_digest": "sha256:" + "1" * 64, "phase": "P3", "task_ref": "T1"},
                    request_id="req-ns-blk",
                )
            )
            assert ns_blk.envelope["result"] == "BLOCKED"
            pv_blk = empty_router.handle_request(
                _make_envelope(
                    "patch_validate",
                    {
                        "delta_ref": "a.py",
                        "target_snapshot_ref": "snap-1",
                        "scope_digest": "sha256:" + "1" * 64,
                        "test_input_set_digest": "sha256:" + "2" * 64,
                    },
                    request_id="req-pv-blk",
                )
            )
            assert pv_blk.envelope["result"] == "BLOCKED"

            # failure_report on empty workspace -> RETRY_BUDGET_NOT_FOUND
            fr_nf = empty_router.handle_request(
                _make_envelope(
                    "failure_report",
                    {"failure_fingerprint_inputs": ["pytest", "err-1"], "task_ref": "T1", "adapter_result_ref": "res-1"},
                    request_id="req-fr-nf",
                ),
                canonical_state=state,
                governing_budget_lineage_id=lineage.lineage_id,
            )
            assert fr_nf.envelope["result"] == "NOT_FOUND"
        finally:
            empty_router.close()

        # 2. session_open with transport_session_uuid + unqualified capability + get_resource hit
        so_ok = router.handle_request(
            _make_envelope(
                "session_open",
                {
                    "principal_ref": "human-dev-1",
                    "task_ref": "T1",
                    "requested_capabilities": ["guidance.read"],
                    "target_snapshot_ref": state.workspace_snapshot_id,
                },
                request_id="req-so-tuuid",
            ),
            canonical_state=state,
            governing_budget_lineage_id=lineage.lineage_id,
            transport_metadata={"transport_session_uuid": "tuuid-c11"},
        )
        assert so_ok.envelope["result"] == "OK"
        assert router.get_resource(so_ok.envelope["resource_refs"][0]) is not None

        # 3. next_step with failing & succeeding step_pack_compiler
        router.set_step_pack_compiler(lambda **kw: {"gate_output": "MISSING", "reason_code": "BUDGET_OVERFLOW", "detail": "over budget"})
        ns_over = router.handle_request(
            _make_envelope(
                "next_step",
                {"last_gate_digest": "sha256:" + "1" * 64, "phase": "P3", "task_ref": "T1"},
                request_id="req-ns-over",
                idempotency_key="ik-c11-ns-over",
            ),
            canonical_state=state,
            governing_budget_lineage_id=lineage.lineage_id,
        )
        assert ns_over.envelope["result"] == "BLOCKED" and ns_over.envelope["error"]["code"] == "RESOURCE_LIMIT"

        router.set_step_pack_compiler(lambda **kw: {"gate_output": "SATISFIED", "step_pack_digest": "sha256:" + "9" * 64})
        ns_ok = router.handle_request(
            _make_envelope(
                "next_step",
                {"last_gate_digest": "sha256:" + "1" * 64, "phase": "P3", "task_ref": "T1"},
                request_id="req-ns-comp",
                idempotency_key="ik-c11-ns-ok",
            ),
            canonical_state=state,
            governing_budget_lineage_id=lineage.lineage_id,
        )
        assert ns_ok.envelope["result"] == "OK" and "sha256:" in ns_ok.envelope["resource_refs"][0]
        router.set_step_pack_compiler(None)

        # 4. artifact_submit bad digest + patch_validate stale snapshot ref
        art_bad = router.handle_request(
            _make_envelope(
                "artifact_submit",
                {
                    "artifact_type": "Plan",
                    "artifact_digest": "sha256:" + "0" * 64,
                    "task_ref": "T1",
                    "authority_class": "PROCESS_ARTIFACT",
                },
                request_id="req-art-zero",
                idempotency_key="ik-c11-art-zero",
            ),
            canonical_state=state,
            governing_budget_lineage_id=lineage.lineage_id,
        )
        assert art_bad.envelope["result"] == "REJECTED"

        pv_stale = router.handle_request(
            _make_envelope(
                "patch_validate",
                {
                    "delta_ref": "mod.py",
                    "target_snapshot_ref": "wrong-snap",
                    "scope_digest": "sha256:" + "b" * 64,
                    "test_input_set_digest": "sha256:" + "c" * 64,
                },
                request_id="req-pv-stale",
                idempotency_key="ik-c11-pv-stale",
            ),
            canonical_state=state,
            governing_budget_lineage_id=lineage.lineage_id,
        )
        assert pv_stale.envelope["result"] == "BLOCKED"

        # 5. developer_question from agent principal rejected
        dq_ag = router.handle_request(
            _make_envelope(
                "developer_question",
                {
                    "question_refs": ["Q-1"],
                    "question_batch_digest": "sha256:" + "a" * 64,
                    "answer_payload": {"choice": "yes"},
                },
                request_id="req-dq-ag",
                principal_ref="agent-worker-1",
                idempotency_key="ik-c11-dq-ag",
            ),
            canonical_state=state,
            governing_budget_lineage_id=lineage.lineage_id,
        )
        assert dq_ag.envelope["result"] == "REJECTED"

        # 6. status page_size out of bounds, invalid cursor, valid status reading obligations
        st_oob = router.handle_request(
            _make_envelope("status", {"cursor": None, "task_ref": "T1", "page_size": 999}, request_id="req-st-oob", idempotency_key="ik-c11-st-oob"),
            canonical_state=state,
            governing_budget_lineage_id=lineage.lineage_id,
        )
        assert st_oob.envelope["result"] in ("REJECTED", "BLOCKED")

        st_bad_cur = router.handle_request(
            _make_envelope("status", {"task_ref": "T1", "page_size": 10, "cursor": "badcursor"}, request_id="req-st-cur", idempotency_key="ik-c11-st-cur"),
            canonical_state=state,
            governing_budget_lineage_id=lineage.lineage_id,
        )
        assert st_bad_cur.envelope["result"] == "REJECTED"

        st_ok = router.handle_request(
            _make_envelope("status", {"cursor": None, "task_ref": "T1", "page_size": 10}, request_id="req-st-ok", idempotency_key="ik-c11-st-ok"),
            canonical_state=state,
            governing_budget_lineage_id=lineage.lineage_id,
        )
        assert st_ok.envelope["result"] == "OK"

        # 7. status with valid cursor "<offset>:<query_digest>" + seeded obligation in state -> hits L1010, L1015-1016
        import hashlib as _hl
        q_dig = f"sha256:{_hl.sha256(canonical_json_bytes({'task_ref': 'T1', 'principal_ref': 'human-dev-1'})).hexdigest()}"
        obl_obj = S.Obligation("obl-c11", "obj-1", 1, "desc", S.ObligationKind.FUNCTIONAL, S.RiskTier.LOW, S.ObligationStatus.PENDING, frozenset(), "ac-1", None)
        state_with_obl = S.replace(state, obligations=state.obligations.add(obl_obj))
        st_cur_ok = router.handle_request(
            _make_envelope("status", {"cursor": f"0:{q_dig}", "task_ref": "T1", "page_size": 10}, request_id="req-st-curok", idempotency_key="ik-c11-st-curok"),
            canonical_state=state_with_obl,
            governing_budget_lineage_id=lineage.lineage_id,
        )
        assert st_cur_ok.envelope["result"] == "OK"
        assert router.get_resource(st_cur_ok.envelope["resource_refs"][0])["items"][0]["obligation_id"] == "obl-c11"

        # 8. failure_report exceeding max_retries hits RETRY_BUDGET_EXHAUSTED (L849-850)
        rb_db = tmp_path / "rb_exhaust.sqlite"
        _seed_store_with_retry_budget(rb_db, ws_id="ws-rb-c11")
        rb_router = MCPWireRouter(db_path=rb_db, workspace_id="ws-rb-c11", transport_db_path=tmp_path / "trb.sqlite")
        try:
            for r_idx in range(3):
                out_rb = rb_router.handle_request(
                    _make_envelope(
                        "failure_report",
                        {"failure_fingerprint_inputs": ["pytest", f"e-{r_idx}"], "task_ref": "TASK-10", "adapter_result_ref": "res-1"},
                        request_id=f"req-rb-{r_idx}",
                        idempotency_key=f"ik-rb-{r_idx}",
                    ),
                    canonical_state=state,
                    governing_budget_lineage_id=lineage.lineage_id,
                )
            assert out_rb.envelope["result"] == "BLOCKED"
            assert out_rb.envelope["error"]["code"] == "RESOURCE_LIMIT"
        finally:
            rb_router.close()

        # 9. idempotency_key=None bypasses store (L277->318, L350->369); oversized next_step ref hits _finalize cap (L180-193)
        st_no_idem = router.handle_request(
            _make_envelope("status", {"cursor": None, "task_ref": "T1", "page_size": 10}, request_id="req-st-ni", idempotency_key=None),
            canonical_state=state,
            governing_budget_lineage_id=lineage.lineage_id,
        )
        assert st_no_idem.envelope["result"] == "OK"

        router.set_step_pack_compiler(lambda **kw: {"gate_output": "SATISFIED", "step_pack_digest": "x" * 1_100_000, "step_pack": {"ok": True}})
        ns_big = router.handle_request(
            _make_envelope("next_step", {"last_gate_digest": "sha256:" + "1" * 64, "phase": "P3", "task_ref": "T1"}, request_id="req-ns-big", idempotency_key="ik-ns-big"),
            canonical_state=state,
            governing_budget_lineage_id=lineage.lineage_id,
        )
        assert ns_big.envelope["result"] == "REJECTED" and ns_big.envelope["error"]["code"] == "RESOURCE_LIMIT"
        router.set_step_pack_compiler(None)
    finally:
        router.close()


def test_wire_schemas_and_block5_producers_c3_c11_contract() -> None:
    """Exercise MAX_TOP_LEVEL_FIELDS boundary and assert full schema/producer structural invariants."""
    assert DEFAULT_PAGE_SIZE == 50
    assert MAX_PAGE_SIZE == 200
    assert MAX_TOP_LEVEL_FIELDS == 128
    assert MAX_REQUEST_BYTES == 1_048_576
    assert MAX_RESPONSE_BYTES == 1_048_576
    assert ALLOWED_GATE_OUTPUTS == frozenset({"SATISFIED", "MISSING", "BLOCKED_ON_HUMAN"})
    assert len(WIRE_METHODS) == 7
    assert len(WireErrorCode) == 10

    # 128 fields passes top-level count check (fails schema), 129 triggers top-level cap message
    too_many = {f"k{i}": i for i in range(MAX_TOP_LEVEL_FIELDS + 1)}
    ok_many, code_many, msg_many = validate_wire_request(too_many)
    assert not ok_many and code_many == WireErrorCode.INVALID_REQUEST and "exceeds max 128" in msg_many

    at_limit = {f"k{i}": i for i in range(MAX_TOP_LEVEL_FIELDS)}
    ok_at, code_at, msg_at = validate_wire_request(at_limit)
    assert not ok_at and code_at == WireErrorCode.INVALID_REQUEST and "exceeds max" not in msg_at

    # Verify every schema string/key/int constraint in MCP_REQUEST_ENVELOPE_SCHEMA & MCP_RESPONSE_ENVELOPE_SCHEMA is non-empty and well-formed
    def _walk_schema(node: Any) -> None:
        if isinstance(node, dict):
            assert all(isinstance(k, str) and len(k) > 0 for k in node.keys())
            for k, v in node.items():
                if k == "minLength":
                    assert v == 1
                elif k == "additionalProperties":
                    assert v is False
                elif isinstance(v, str):
                    assert len(v) > 0, f"Empty string for schema key {k}"
                else:
                    _walk_schema(v)
        elif isinstance(node, list):
            assert len(node) > 0
            for item in node:
                if isinstance(item, str):
                    assert len(item) > 0
                else:
                    _walk_schema(item)

    assert MCP_REQUEST_ENVELOPE_SCHEMA["$id"] == "urn:sclass:v6.0.2:mcprequestenvelope"
    assert MCP_REQUEST_ENVELOPE_SCHEMA["title"] == "MCPRequestEnvelope"
    assert MCP_REQUEST_ENVELOPE_SCHEMA["additionalProperties"] is False
    assert MCP_RESPONSE_ENVELOPE_SCHEMA["$id"] == "urn:sclass:v6.0.2:mcpresponseenvelope"
    assert MCP_RESPONSE_ENVELOPE_SCHEMA["title"] == "MCPResponseEnvelope"
    assert MCP_RESPONSE_ENVELOPE_SCHEMA["additionalProperties"] is False
    _walk_schema(MCP_REQUEST_ENVELOPE_SCHEMA)
    _walk_schema(MCP_RESPONSE_ENVELOPE_SCHEMA)

    # Verify exact property bounds on request payload & response error
    req_payload = MCP_REQUEST_ENVELOPE_SCHEMA["properties"]["payload"]
    assert req_payload["additionalProperties"] is False
    assert req_payload["properties"]["page_size"]["minimum"] == 1
    assert req_payload["properties"]["page_size"]["maximum"] == 200
    for arr_k in ("requested_capabilities", "failure_fingerprint_inputs", "question_refs"):
        assert req_payload["properties"][arr_k]["items"]["minLength"] == 1
    resp_err = MCP_RESPONSE_ENVELOPE_SCHEMA["properties"]["error"]
    assert resp_err["properties"]["code"]["enum"] == [c.value for c in WireErrorCode]

    # Verify BLOCK5_MUST_PRODUCERS table entries have exact keys and non-empty metadata
    assert len(BLOCK5_MUST_PRODUCERS) == 15
    for k, binding in BLOCK5_MUST_PRODUCERS.items():
        assert k == binding.must_id and k.startswith("PD-")
        assert binding.wi.startswith("WI-")
        assert binding.producer_module.startswith("sclass.")
        assert len(binding.producer_name) > 0
        assert callable(binding.producer_callable)

    from dataclasses import FrozenInstanceError
    from sclass.mcp.wire.idempotency import IdempotencyLookup

    lk = IdempotencyLookup("MISS", "id-1", "req-1")
    with pytest.raises(FrozenInstanceError):
        lk.status = "CONFLICT"  # type: ignore[misc]

    # Exact validate_wire_request / validate_wire_response boundaries and error message invariants
    too_many_fields = {f"k{i}": i for i in range(MAX_TOP_LEVEL_FIELDS + 1)}
    ok_tm, code_tm, msg_tm = validate_wire_request(too_many_fields)
    assert not ok_tm and code_tm == WireErrorCode.INVALID_REQUEST and msg_tm == "Request top-level field count 129 exceeds max 128"

    valid_req = _make_envelope("status", {"cursor": None, "task_ref": "T1", "page_size": 10}, request_id="r-b1")
    req_len = len(canonical_json_bytes(valid_req))
    assert validate_wire_request(valid_req, max_request_bytes=req_len) == (True, None, "")
    ok_b, code_b, msg_b = validate_wire_request(valid_req, max_request_bytes=req_len - 1)
    assert not ok_b and code_b == WireErrorCode.RESOURCE_LIMIT and "exceeds cap" in msg_b

    assert "JSON object" in validate_wire_request([])[2]  # type: ignore[arg-type]
    assert "Non-JSON-serializable" in validate_wire_request({"bad": object()})[2]
    assert "Missing or invalid protocol_version" in validate_wire_request({"protocol_version": ""})[2]
    assert "Unsupported protocol_version" in validate_wire_request({"protocol_version": "99.0"})[2]
    assert validate_wire_request({"protocol_version": "1.0"})[2].startswith("MCPRequestEnvelope violation at <root>:")
    bad_dig_req = dict(valid_req, request_digest="sha256:" + "0" * 64)
    mm_msg = validate_wire_request(bad_dig_req)[2]
    assert mm_msg.startswith("request_digest mismatch: expected sha256:") and mm_msg.endswith(", got sha256:" + "0" * 64)

    valid_resp = {
        "protocol_version": "1.0",
        "request_id": "r-b1",
        "result": "OK",
        "next_action": "DONE",
        "resource_refs": [],
        "gate_output": {"state": "SATISFIED", "failures": [], "explain": {"blocked": []}},
        "error": None,
        "authority_class": "PROJECTION",
    }
    resp_len = len(canonical_json_bytes(valid_resp))
    assert validate_wire_response(valid_resp, max_response_bytes=resp_len) == (True, "")
    cap_ok, cap_msg = validate_wire_response(valid_resp, max_response_bytes=resp_len - 1)
    assert not cap_ok and cap_msg == f"Response {resp_len} bytes exceeds cap of {resp_len - 1} bytes"
    assert "Response not serializable" in validate_wire_response({"bad": object()})[1]
    assert "<root>" in validate_wire_response({})[1]
    bad_resp_msg = validate_wire_response(dict(valid_resp, gate_output={"state": "BAD", "failures": [], "explain": {"blocked": []}}))[1]
    assert bad_resp_msg.startswith("MCPResponseEnvelope violation at gate_output.state:")


def test_wire_handlers_c3_envelope_pagination_and_resource_details(tmp_path: pathlib.Path) -> None:
    """Assert exact DEFAULT_QUALIFIED_CAPABILITY_TIMEOUTS_MS, error envelope fields, retry/question/status projections, and pagination."""
    from sclass.mcp.wire.handlers import DEFAULT_QUALIFIED_CAPABILITY_TIMEOUTS_MS

    assert DEFAULT_QUALIFIED_CAPABILITY_TIMEOUTS_MS == {
        "guidance.read": 5_000,
        "patch.validate": 30_000,
        "status.read": 5_000,
        "artifact.propose": 5_000,
        "failure.report": 10_000,
        "question.answer": 5_000,
    }

    state, lineage = _make_canonical_state("ws-c3-wire")
    db_path = tmp_path / "wire_c3.sqlite"
    store = SQLiteEventStore(str(db_path))
    store.close()
    router = MCPWireRouter(db_path=db_path, workspace_id="ws-c3-wire", transport_db_path=tmp_path / "wc3.sqlite")
    try:
        # 1. Invalid envelope -> req_id, protocol_version, non-empty next_action/error.retryable
        inv_out = router.handle_request([])  # type: ignore[arg-type]
        assert inv_out.envelope["request_id"] == "invalid-request"
        assert inv_out.envelope["protocol_version"] == "1.0"
        assert inv_out.idempotent_replay is False and inv_out.version_conflict is False and inv_out.transport_claim_rejected is False
        assert inv_out.envelope["error"]["retryable"] is False

        # 2. Transport authority claim -> REMOVE_TRANSPORT_AUTHORITY_CLAIM, retryable=False
        usurp = router.handle_request(
            _make_envelope("status", {"cursor": None, "task_ref": "T1", "page_size": 10}, request_id="r-usurp"),
            canonical_state=state,
            governing_budget_lineage_id=lineage.lineage_id,
            transport_metadata={"approved": True},
        )
        assert usurp.envelope["next_action"] == "REMOVE_TRANSPORT_AUTHORITY_CLAIM"
        assert usurp.envelope["error"]["retryable"] is False

        # 3. session_open exact projection keys + unqualified message + unknown capability
        so_res = router.handle_request(
            _make_envelope(
                "session_open",
                {"principal_ref": "human-dev-1", "task_ref": "T1", "requested_capabilities": ["guidance.read"], "target_snapshot_ref": state.workspace_snapshot_id},
                request_id="r-so-1",
            ),
            canonical_state=state,
            governing_budget_lineage_id=lineage.lineage_id,
        )
        so_proj = router.get_resource(so_res.envelope["resource_refs"][0])
        assert set(so_proj["qualified_capability_timeouts_ms"].keys()) == {"guidance.read"}
        assert "canonical_revision" in so_proj and "session_binding_ref" in so_proj and "state_binding_digest" in so_proj
        assert isinstance(so_proj["supported_protocol_versions"], list) and "1.0" in so_proj["supported_protocol_versions"]

        # 4. artifact_submit zero digest exact error envelope & developer_question agent reject & happy projection keys
        art_z = router.handle_request(
            _make_envelope("artifact_submit", {"artifact_type": "Plan", "artifact_digest": "sha256:" + "0" * 64, "task_ref": "T1", "authority_class": "PROCESS_ARTIFACT"}, request_id="r-az", idempotency_key="ik-az"),
            canonical_state=state,
            governing_budget_lineage_id=lineage.lineage_id,
        )
        assert art_z.envelope["next_action"] == "PROVIDE_CANONICAL_DIGEST" and art_z.envelope["error"]["retryable"] is False
        assert art_z.envelope["gate_output"]["failures"][0]["must_id"] == "PD-CH7-016"
        assert art_z.envelope["gate_output"]["failures"][0]["check_id"] == "INVALID_ARTIFACT_DIGEST"

        dq_ag = router.handle_request(
            _make_envelope("developer_question", {"question_refs": ["Q1"], "question_batch_digest": "sha256:" + "a" * 64, "answer_payload": {"c": "y"}}, request_id="r-dqa", principal_ref="agent-1", idempotency_key="ik-dqa"),
            canonical_state=state,
            governing_budget_lineage_id=lineage.lineage_id,
        )
        assert dq_ag.envelope["next_action"] == "REQUIRE_NON_AGENT_HUMAN_DECISION" and dq_ag.envelope["error"]["retryable"] is False
        assert dq_ag.envelope["gate_output"]["failures"][0]["must_id"] == "PD-CH3-018"
        assert dq_ag.envelope["gate_output"]["failures"][0]["check_id"] == "AGENT_ANSWER_REJECTED"

        dq_ok = router.handle_request(
            _make_envelope("developer_question", {"question_refs": ["Q1", "Q2"], "question_batch_digest": "sha256:" + "b" * 64, "answer_payload": {"choice": "ok"}}, request_id="r-dqok", idempotency_key="ik-dqok"),
            canonical_state=state,
            governing_budget_lineage_id=lineage.lineage_id,
        )
        dq_proj = router.get_resource(dq_ok.envelope["resource_refs"][0])
        assert dq_proj["answer_digest"].startswith("sha256:")
        assert dq_proj["canonical_decision_route"] == "ControlPlane.submit(DECISION_OUTCOME_RECORDED)"
        assert dq_proj["question_batch_digest"] == "sha256:" + "b" * 64
        assert dq_proj["question_refs"] == ["Q1", "Q2"]
        assert dq_proj["resolver_principal"] == "human-dev-1"

        # 5. status pagination boundaries (len(obls)=2, page_size=1 -> next_cursor, page_size=2 -> None) + SATISFIED -> READY verdict
        obl1 = S.Obligation("o1", "obj-1", 1, "d1", S.ObligationKind.FUNCTIONAL, S.RiskTier.LOW, S.ObligationStatus.SATISFIED, frozenset(), "ac-1", None)
        obl2 = S.Obligation("o2", "obj-1", 1, "d2", S.ObligationKind.FUNCTIONAL, S.RiskTier.LOW, S.ObligationStatus.SATISFIED, frozenset(), "ac-2", None)
        st_sat = S.replace(state, obligations=state.obligations.add(obl1).add(obl2))
        s_p1 = router.handle_request(_make_envelope("status", {"cursor": None, "task_ref": "T1", "page_size": 1}, request_id="r-sp1", idempotency_key="ik-sp1"), canonical_state=st_sat, governing_budget_lineage_id=lineage.lineage_id)
        p1_data = router.get_resource(s_p1.envelope["resource_refs"][0])
        assert p1_data["next_cursor"] is not None and p1_data["next_cursor"].startswith("1:")
        assert p1_data["release_verdict"] == "READY"
        assert p1_data["event_sequence"] == st_sat.event_sequence

        s_p2 = router.handle_request(_make_envelope("status", {"cursor": None, "task_ref": "T1", "page_size": 2}, request_id="r-sp2", idempotency_key="ik-sp2"), canonical_state=st_sat, governing_budget_lineage_id=lineage.lineage_id)
        assert router.get_resource(s_p2.envelope["resource_refs"][0])["next_cursor"] is None
    finally:
        router.close()

    # 6. Seeded retry budget exhaustion & permitted retry exact projection keys
    rb_db = tmp_path / "wc3_rb.sqlite"
    _seed_store_with_retry_budget(rb_db, ws_id="ws-c3-rb")
    rb_router = MCPWireRouter(db_path=rb_db, workspace_id="ws-c3-rb", transport_db_path=tmp_path / "wc3rb.sqlite")
    try:
        r_acc = rb_router.handle_request(
            _make_envelope("failure_report", {"failure_fingerprint_inputs": ["pytest", "e1"], "task_ref": "TASK-10", "adapter_result_ref": "res-c3"}, request_id="r-r1", idempotency_key="ik-r1"),
            canonical_state=state,
            governing_budget_lineage_id=lineage.lineage_id,
        )
        assert r_acc.envelope["result"] == "ACCEPTED" and r_acc.envelope["next_action"] == "RETRY_PERMITTED"
        rp = rb_router.get_resource(r_acc.envelope["resource_refs"][0])
        assert rp["adapter_result_ref"] == "res-c3" and rp["consumed"] == 1 and rp["max_retries"] == 2 and rp["version"] == 2 and rp["budget_id"]
        rb_router.handle_request(_make_envelope("failure_report", {"failure_fingerprint_inputs": ["pytest", "e2"], "task_ref": "TASK-10", "adapter_result_ref": "res-2"}, request_id="r-r2", idempotency_key="ik-r2"), canonical_state=state, governing_budget_lineage_id=lineage.lineage_id)
        r_exh = rb_router.handle_request(_make_envelope("failure_report", {"failure_fingerprint_inputs": ["pytest", "e3"], "task_ref": "TASK-10", "adapter_result_ref": "res-3"}, request_id="r-r3", idempotency_key="ik-r3"), canonical_state=state, governing_budget_lineage_id=lineage.lineage_id)
        assert r_exh.envelope["next_action"] == "ESCALATE_RETRY_EXHAUSTED" and r_exh.envelope["error"]["retryable"] is False
    finally:
        rb_router.close()
