"""Tests for WI-121 Qualified MCP Wire Contract (PR 5b)."""
from __future__ import annotations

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
from sclass.mcp import SClassMCPServer, create_mcp_app  # noqa: E402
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
        from sclass_runtime_v6_0_1 import _commit_for_events

        commit = _commit_for_events((ev,), st, derived, "commit-rb-1", S.UtcInstant(5))
        store.append_batch_in_transaction((ev,), commit, st.event_head_hash)
    finally:
        store.close()
    return str(db_path)


def test_wire_conformance_transcript_byte_identical_replay(tmp_path: pathlib.Path) -> None:
    """Replay every golden method & error pair from mcp_v1_conformance.jsonl comparing exact bytes."""
    (tmp_path / "mod.py").write_text("def a(): return 1\n", encoding="utf-8")
    state, lineage = _make_canonical_state(tmp_path, ws_id="ws-c0")
    db_file = _seed_store_with_retry_budget(tmp_path / "wire_conf.sqlite", ws_id="ws-c0")
    empty_db = tmp_path / "empty_conf.sqlite"
    est = SQLiteEventStore(str(empty_db))
    est.close()

    lines = [ln for ln in CONFORMANCE_JSONL.read_text(encoding="utf-8").splitlines() if ln.strip()]
    assert len(lines) >= len(WIRE_METHODS) + len(WireErrorCode)

    router = MCPWireRouter(db_path=db_file, workspace_id="ws-c0")
    empty_router = MCPWireRouter(db_path=empty_db, workspace_id="ws-c0")
    try:
        seen_methods = set()
        seen_errors = set()
        for raw_line in lines:
            entry = json.loads(raw_line)
            req = entry["request"]
            exp_resp_bytes = canonical_json_bytes(entry["response"])
            active_router = empty_router if entry.get("use_empty_state") else router
            if entry.get("case_id") == "err_internal_error":
                active_router.set_step_pack_compiler(lambda **kw: (_ for _ in ()).throw(RuntimeError("simulated compiler fault")))
            else:
                active_router.set_step_pack_compiler(None)
            outcome = active_router.handle_request(
                req,
                canonical_state=None if entry.get("use_empty_state") else state,
                governing_budget_lineage_id=None if entry.get("use_empty_state") else lineage.lineage_id,
            )
            assert outcome.canonical_bytes == exp_resp_bytes, f"Mismatch on {entry['case_id']}"
            ok_resp, msg = validate_wire_response(outcome.envelope)
            assert ok_resp, msg
            if isinstance(req, Mapping) and req.get("method") in WIRE_METHODS and outcome.envelope["error"] is None:
                seen_methods.add(req["method"])
            if outcome.envelope["error"] is not None:
                seen_errors.add(outcome.envelope["error"]["code"])
        assert seen_methods == set(WIRE_METHODS)
        assert seen_errors == {e.value for e in WireErrorCode}
    finally:
        router.close()
        empty_router.close()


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
