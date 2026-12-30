"""X3 Session S4 kill-tests for src/sclass/mcp/wire/handlers.py."""
from __future__ import annotations

import hashlib
import pathlib
from dataclasses import FrozenInstanceError, replace
from typing import Any, Dict

import pytest
import sclass_semantics_v6_0_1 as S
from sclass_runtime_v6_0_1 import SQLiteEventStore, _commit_for_events

from sclass.config.canonical import canonical_json_bytes
from sclass.mcp.wire import handlers
from sclass.mcp.wire.handlers import (
    DEFAULT_QUALIFIED_CAPABILITY_TIMEOUTS_MS,
    MCPWireRouter,
    WireCallOutcome,
    _safe_request_id,
)
from sclass.mcp.wire.schemas import MAX_RESPONSE_BYTES, WireErrorCode, compute_payload_digest
from tests.block5.test_c0_provenance import _make_canonical_state


def _env(
    method: str,
    payload: Dict[str, Any],
    *,
    protocol_version: str = "1.0",
    request_id: str = "req-1",
    principal_ref: str = "human:alice",
    task_ref: str | None = "TASK-1",
    session_binding_ref: str = "sb-1",
    idempotency_key: str | None = None,
    authority_class: str = "PROJECTION",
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


def _seed_retry_budget(db_path: pathlib.Path, ws_id: str = "ws-s4", *, max_retries: int = 2) -> None:
    store = SQLiteEventStore(str(db_path))
    try:
        st = store._load_canonical_state(ws_id)
        rb = S.RetryBudget("rb-main", "TASK-1", max_retries, 0, 0, None, 1)
        ev = S.CanonicalEvent.create(
            "evt-rb-s4-1",
            "commit-rb-s4-1",
            ws_id,
            1,
            S.EventType.RETRY_CONSUMED,
            S.EVENT_SCHEMA_VERSION,
            "rb-main",
            S.ActorIdentity("system", S.ActorKind.SYSTEM, None),
            "cause",
            "corr",
            S.FrozenMap.from_items((("retry_budget", rb), ("budget_id", "rb-main"))),
            st.event_head_hash,
            st.policy_version,
            S.REDUCER_VERSION,
            S.UtcInstant(5),
        )
        derived = S.REFERENCE_REDUCER.reduce(st, ev)
        commit = _commit_for_events((ev,), st, derived, "commit-rb-s4-1", S.UtcInstant(5))
        store.append_batch_in_transaction((ev,), commit, st.event_head_hash)
    finally:
        store.close()


def test_default_timeouts_and_wire_call_outcome_defaults() -> None:
    assert dict(DEFAULT_QUALIFIED_CAPABILITY_TIMEOUTS_MS) == {
        "guidance.read": 5_000,
        "patch.validate": 30_000,
        "status.read": 5_000,
        "artifact.propose": 5_000,
        "failure.report": 10_000,
        "question.answer": 5_000,
    }
    oc = WireCallOutcome(envelope={"ok": 1}, canonical_bytes=b'{"ok":1}')
    assert oc.idempotent_replay is False
    assert oc.version_conflict is False
    assert oc.transport_claim_rejected is False
    assert oc.session_record is None
    assert oc.resource_data is None
    with pytest.raises(FrozenInstanceError):
        oc.idempotent_replay = True  # type: ignore[misc]


def test_safe_request_id_boundaries_and_utf8() -> None:
    assert _safe_request_id(None) == "invalid-request"
    assert _safe_request_id(123) == "invalid-request"
    assert _safe_request_id("") == "invalid-request"

    exact_256 = "x" * 256
    assert _safe_request_id(exact_256) == exact_256

    over_257 = "x" * 257
    expected_dig = hashlib.sha256(over_257.encode("utf-8")).hexdigest()[:16]
    assert _safe_request_id(over_257) == f"oversized-request-id-sha256:{expected_dig}"

    # Multi-byte UTF-8 boundary: 128 * 2 bytes = 256 bytes (kept); 129 * 2 = 258 bytes (hashed)
    u_256 = "\u00e9" * 128
    assert len(u_256.encode("utf-8")) == 256
    assert _safe_request_id(u_256) == u_256
    u_258 = "\u00e9" * 129
    expected_u_dig = hashlib.sha256(u_258.encode("utf-8")).hexdigest()[:16]
    assert _safe_request_id(u_258) == f"oversized-request-id-sha256:{expected_u_dig}"

    # Lone surrogate exercises errors="replace" (kills M0025: errors="")
    surr = "\ud800"
    assert _safe_request_id(surr) == surr


def test_router_defaults_and_finalize_fallback_paths(tmp_path: pathlib.Path) -> None:
    db_path = tmp_path / "canon.sqlite"
    default_router = MCPWireRouter(db_path=db_path)
    try:
        assert default_router.workspace_id == "default"
    finally:
        default_router.close()
    router = MCPWireRouter(db_path=db_path, workspace_id="ws-s4")
    try:
        assert router.transport_db_path == f"{db_path}.mcp_transport.sqlite"
        assert router._pinned_skill_digests is None  # fail-closed without resolver/pins (7e-2)
        assert router._pinned_pack_digests is None  # fail-closed without resolver/pins (7e-2)
        assert router.get_resource("sclass://nonexistent") is None
        # _load_state_and_provenance with canonical_state=None loads from SQLite store (kills M0075)
        loaded_state, loaded_prov = router._load_state_and_provenance(canonical_state=None)
        assert loaded_state is not None
        assert loaded_state.workspace_id == "ws-s4"
        assert loaded_prov.status == "BLOCKED"

        # _finalize schema violation -> INTERNAL_ERROR
        bad_schema_env = handlers._make_envelope(
            protocol_version="v1",
            request_id="req-bad",
            result="NOT_A_VALID_RESULT",
            next_action="ACT",
            resource_refs=[],
            gate_state=None,
            error_code=WireErrorCode.INVALID_REQUEST,
            error_message="",
            retryable=True,
        )
        assert bad_schema_env["gate_output"] is None
        assert bad_schema_env["error"] == {"code": "INVALID_REQUEST", "message": "INVALID_REQUEST", "retryable": True}
        no_retryable_env = handlers._make_envelope(
            protocol_version="1.0",
            request_id="req-nr",
            result="REJECTED",
            next_action="ACT",
            resource_refs=[],
            gate_state=None,
            error_code=WireErrorCode.INVALID_REQUEST,
            error_message="oops",
            retryable=None,
        )
        assert no_retryable_env["error"] == {"code": "INVALID_REQUEST", "message": "oops"}
        assert "retryable" not in no_retryable_env["error"]

        oc_schema = router._finalize(bad_schema_env)
        assert oc_schema.version_conflict is False
        assert oc_schema.transport_claim_rejected is False
        assert oc_schema.envelope["protocol_version"] == "v1"
        assert oc_schema.envelope["request_id"] == "req-bad"
        assert oc_schema.envelope["result"] == "REJECTED"
        assert oc_schema.envelope["next_action"] == "FIX_RESPONSE_ENVELOPE"
        assert oc_schema.envelope["error"]["code"] == WireErrorCode.INTERNAL_ERROR.value
        assert oc_schema.envelope["error"]["retryable"] is False
        assert oc_schema.envelope["gate_output"]["state"] == "MISSING"
        assert oc_schema.envelope["gate_output"]["failures"][0]["must_id"] == "PD-CH7-016"
        assert oc_schema.envelope["gate_output"]["failures"][0]["check_id"] == "RESPONSE_ENVELOPE_CAP_OR_SCHEMA"

        # _finalize oversize response -> RESOURCE_LIMIT
        oversized_env = handlers._make_envelope(
            protocol_version="1.0",
            request_id="req-big",
            result="OK",
            next_action="NONE",
            resource_refs=["r" * (MAX_RESPONSE_BYTES + 10)],
            gate_state="SATISFIED",
        )
        oc_big = router._finalize(oversized_env)
        assert oc_big.envelope["result"] == "REJECTED"
        assert oc_big.envelope["error"]["code"] == WireErrorCode.RESOURCE_LIMIT.value
        assert "bytes exceeds" in oc_big.envelope["error"]["message"]
        assert oc_big.envelope["error"]["retryable"] is False

        # _finalize with empty protocol_version falls back to "1.0"
        empty_proto_env = handlers._make_envelope(
            protocol_version="",
            request_id="",
            result="INVALID",
            next_action=None,
            resource_refs=[],
            gate_state="MISSING",
        )
        oc_ep = router._finalize(empty_proto_env)
        assert oc_ep.envelope["protocol_version"] == "1.0"
        assert oc_ep.envelope["request_id"] == "invalid-request"
    finally:
        router.close()


def test_handle_request_envelope_transport_idempotency_and_unknown_method(tmp_path: pathlib.Path) -> None:
    (tmp_path / "mod.py").write_text("x = 1\n", encoding="utf-8")
    state, lineage = _make_canonical_state(tmp_path, ws_id="ws-s4")
    router = MCPWireRouter(db_path=tmp_path / "hr.sqlite", workspace_id="ws-s4")
    try:
        # Non-mapping request
        oc_nm = router.handle_request("not-a-mapping")
        assert oc_nm.envelope["request_id"] == "invalid-request"
        assert oc_nm.envelope["protocol_version"] == "1.0"
        assert oc_nm.envelope["error"]["code"] == WireErrorCode.INVALID_REQUEST.value
        assert oc_nm.envelope["error"]["retryable"] is False
        assert oc_nm.envelope["authority_class"] == "PROJECTION"

        # Unsupported version coerced to "1.0" on response
        art_pl = {
            "artifact_type": "Plan",
            "artifact_digest": "sha256:" + "a" * 64,
            "task_ref": "TASK-1",
            "authority_class": "PROCESS_ARTIFACT",
        }
        oc_uv = router.handle_request(_env("artifact_submit", art_pl, protocol_version="9.9"))
        assert oc_uv.envelope["protocol_version"] == "1.0"
        assert oc_uv.envelope["error"]["code"] == WireErrorCode.UNSUPPORTED_VERSION.value

        # Invalid request with supported non-"1.0" protocol_version preserves "v1" (kills M0099/M0100)
        oc_v1_bad = router.handle_request(
            dict(_env("artifact_submit", art_pl, protocol_version="v1"), request_digest="sha256:" + "0" * 64)
        )
        assert oc_v1_bad.envelope["protocol_version"] == "v1"
        assert oc_v1_bad.envelope["error"]["code"] == WireErrorCode.INVALID_REQUEST.value

        # Blank protocol_version coerced to "1.0" on response
        oc_bp = router.handle_request(_env("artifact_submit", art_pl, protocol_version=""))
        assert oc_bp.envelope["protocol_version"] == "1.0"
        assert oc_bp.envelope["error"]["code"] == WireErrorCode.INVALID_REQUEST.value

        # Transport authority claim in raw_request (nested in answer_payload)
        dq_claim = {
            "question_batch_digest": "sha256:" + "b" * 64,
            "question_refs": ["q1"],
            "answer_payload": {"approved": True},
        }
        oc_cl = router.handle_request(_env("developer_question", dq_claim))
        assert oc_cl.transport_claim_rejected is True
        assert oc_cl.envelope["error"]["code"] == WireErrorCode.NOT_AUTHORIZED.value
        assert oc_cl.envelope["error"]["retryable"] is False
        assert oc_cl.envelope["next_action"] == "REMOVE_TRANSPORT_AUTHORITY_CLAIM"
        assert oc_cl.envelope["gate_output"]["failures"][0]["check_id"] == "TRANSPORT_AUTHORITY_USURPATION"

        # Unlisted transport_metadata key rejected fail-closed
        oc_tm = router.handle_request(
            _env("artifact_submit", art_pl),
            transport_metadata={"evil_key": "x"},
        )
        assert oc_tm.transport_claim_rejected is True
        assert oc_tm.envelope["error"]["code"] == WireErrorCode.NOT_AUTHORIZED.value

        # Whitespace-only idempotency key skips ledger even if a row exists for "   " (kills M0138)
        req_ws = _env("artifact_submit", art_pl, idempotency_key="   ")
        router.idempotency.record(
            principal_ref=req_ws["principal_ref"],
            method=req_ws["method"],
            task_ref=req_ws["task_ref"],
            session_binding_ref=req_ws["session_binding_ref"],
            idempotency_key="   ",
            request_digest=req_ws["request_digest"],
            response=b'{"result":"OK","protocol_version":"1.0","request_id":"req-1","next_action":null,"resource_refs":[],"gate_output":null,"error":null,"authority_class":"PROJECTION"}',
        )
        oc_ws1 = router.handle_request(req_ws)
        assert oc_ws1.idempotent_replay is False
        assert router.idempotency.count() == 1

        # Valid idempotency_key: MISS -> REPLAY -> CONFLICT
        req_ok = _env("artifact_submit", art_pl, idempotency_key="k-1")
        oc_1 = router.handle_request(req_ok)
        assert oc_1.idempotent_replay is False
        assert router.idempotency.count() == 2
        oc_2 = router.handle_request(req_ok)
        assert oc_2.idempotent_replay is True
        assert oc_2.canonical_bytes == oc_1.canonical_bytes

        art_pl2 = dict(art_pl, artifact_digest="sha256:" + "b" * 64)
        oc_conf = router.handle_request(_env("artifact_submit", art_pl2, idempotency_key="k-1"))
        assert oc_conf.version_conflict is True
        assert oc_conf.envelope["error"]["code"] == WireErrorCode.DUPLICATE_REQUEST.value
        assert oc_conf.envelope["next_action"] == "USE_NEW_IDEMPOTENCY_KEY"
        assert oc_conf.envelope["gate_output"]["failures"][0]["check_id"] == "VERSION_CONFLICT"

        # Unknown method branch inside _dispatch_method
        oc_unk = router._dispatch_method(
            method="no_such_method",
            protocol_version="1.0",
            request_id="req-u",
            principal_ref="human:a",
            task_ref="T1",
            session_ref="sb-1",
            payload={},
            canonical_state=state,
            governing_budget_lineage_id=lineage.lineage_id,
            transport_metadata=None,
        )
        assert oc_unk.envelope["result"] == "REJECTED"
        assert oc_unk.envelope["next_action"] == "USE_SUPPORTED_METHOD"
        assert oc_unk.envelope["error"]["code"] == WireErrorCode.INVALID_REQUEST.value
        assert oc_unk.envelope["error"]["message"] == "Unknown method: no_such_method"
        assert oc_unk.envelope["error"]["retryable"] is False
        assert oc_unk.envelope["gate_output"]["explain"]["blocked"] == ["Unknown method: no_such_method"]
        assert oc_unk.envelope["gate_output"]["failures"][0]["must_id"] == "PD-CH7-016"
        assert oc_unk.envelope["gate_output"]["failures"][0]["check_id"] == "UNKNOWN_METHOD"
        assert oc_unk.envelope["gate_output"]["failures"][0]["inputs_digest"] == (
            f"sha256:{hashlib.sha256(canonical_json_bytes({'method': 'no_such_method'})).hexdigest()}"
        )
    finally:
        router.close()


def test_session_open_and_next_step_all_branches(tmp_path: pathlib.Path) -> None:
    (tmp_path / "mod.py").write_text("x = 1\n", encoding="utf-8")
    state, lineage = _make_canonical_state(tmp_path, ws_id="ws-s4")
    router = MCPWireRouter(
        db_path=tmp_path / "sn.sqlite",
        workspace_id="ws-s4",
        pinned_skill_digests=("sha256:" + "1" * 64,),
        pinned_pack_digests=("sha256:" + "2" * 64,),
    )
    try:
        so_pl = {
            "task_ref": "TASK-1",
            "principal_ref": "human:alice",
            "target_snapshot_ref": state.workspace_snapshot_id,
            "requested_capabilities": ["guidance.read"],
        }
        # Blocked provenance (no canonical_state passed -> empty SQLite store)
        oc_bp = router.handle_request(_env("session_open", so_pl))
        assert oc_bp.envelope["result"] == "BLOCKED"
        assert oc_bp.envelope["next_action"] == "BLOCKED"
        assert oc_bp.envelope["error"]["code"] == WireErrorCode.STALE_BINDING.value
        assert oc_bp.envelope["error"]["retryable"] is False
        assert oc_bp.envelope["gate_output"]["failures"][0]["must_id"] == "PD-CH7-012"

        # Unqualified capabilities (2 caps tests ', ' separator, kills M0239)
        oc_uq = router.handle_request(
            _env("session_open", dict(so_pl, requested_capabilities=["bogus.cap", "other.cap"])),
            canonical_state=state,
            governing_budget_lineage_id=lineage.lineage_id,
        )
        assert oc_uq.envelope["result"] == "BLOCKED"
        assert oc_uq.envelope["next_action"] == "QUALIFY_CAPABILITY_OR_FALLBACK"
        assert oc_uq.envelope["error"]["code"] == WireErrorCode.ADAPTER_UNAVAILABLE.value
        assert oc_uq.envelope["error"]["message"] == "Unqualified capabilities without timeout record: bogus.cap, other.cap"

        # Stale target_snapshot_ref
        oc_stale = router.handle_request(
            _env("session_open", dict(so_pl, target_snapshot_ref="snap-wrong")),
            canonical_state=state,
            governing_budget_lineage_id=lineage.lineage_id,
        )
        assert oc_stale.envelope["result"] == "BLOCKED"
        assert oc_stale.envelope["next_action"] == "REFRESH_TARGET_SNAPSHOT"
        assert oc_stale.envelope["error"]["code"] == WireErrorCode.STALE_BINDING.value
        assert oc_stale.envelope["gate_output"]["failures"][0]["check_id"] == "STALE_BINDING"

        # Valid session_open matching target_snapshot_digest (not workspace_snapshot_id) + non-str transport_session_uuid
        _, prov = router._load_state_and_provenance(
            canonical_state=state, governing_budget_lineage_id=lineage.lineage_id
        )
        assert prov.binding is not None
        oc_dig_match = router.handle_request(
            _env("session_open", dict(so_pl, target_snapshot_ref=str(prov.binding.target_snapshot_digest))),
            canonical_state=state,
            governing_budget_lineage_id=lineage.lineage_id,
            transport_metadata={"transport_session_uuid": 12345},
        )
        assert oc_dig_match.envelope["result"] == "OK"
        assert oc_dig_match.session_record is not None
        assert oc_dig_match.session_record.transport_session_uuid is None
        assert oc_dig_match.resource_data is not None
        assert oc_dig_match.resource_data["supported_protocol_versions"] == ["1.0", "1.0.0", "v1"]
        assert oc_dig_match.resource_data["qualified_capability_timeouts_ms"] == {"guidance.read": 5_000}

        # Valid session_open with string transport_session_uuid
        oc_ok = router.handle_request(
            _env("session_open", so_pl),
            canonical_state=state,
            governing_budget_lineage_id=lineage.lineage_id,
            transport_metadata={"transport_session_uuid": "ext-uuid-7"},
        )
        assert oc_ok.envelope["result"] == "OK"
        assert oc_ok.envelope["next_action"] == "CALL_NEXT_STEP"
        assert oc_ok.envelope["authority_class"] == "GUIDANCE"
        assert oc_ok.session_record is not None
        assert oc_ok.session_record.transport_session_uuid == "ext-uuid-7"
        assert oc_ok.resource_data == {
            "canonical_revision": oc_ok.session_record.canonical_revision,
            "pack_resolution_status": "EXPLICIT_PIN",
            "pack_trusted": False,
            "pinned_pack_digests": ["sha256:" + "2" * 64],
            "pinned_skill_digests": ["sha256:" + "1" * 64],
            "qualified_capability_timeouts_ms": {"guidance.read": 5_000},
            "session_binding_ref": oc_ok.session_record.session_binding_ref,
            "state_binding_digest": oc_ok.session_record.state_binding_digest,
            "supported_protocol_versions": ["1.0", "1.0.0", "v1"],
        }
        assert router.get_resource(oc_ok.envelope["resource_refs"][0]) == oc_ok.resource_data

        # Provenance status="SOURCED" with binding=None / binding_digest=None (kills M0228, M0280, M0365)
        prov_no_b = replace(prov, status="SOURCED", binding=None)
        prov_no_d = replace(prov, status="SOURCED", binding_digest=None)
        assert router._handle_session_open(
            protocol_version="1.0", request_id="r1", principal_ref="human:a",
            payload=so_pl, state=state, prov=prov_no_b, transport_metadata=None,
        ).envelope["result"] == "BLOCKED"
        assert router._handle_next_step(
            protocol_version="1.0", request_id="r2",
            payload={"task_ref": "TASK-1", "phase": "P5", "last_gate_digest": "sha256:" + "d" * 64},
            state=state, prov=prov_no_d,
        ).envelope["result"] == "BLOCKED"
        assert router._handle_patch_validate(
            protocol_version="1.0", request_id="r3",
            payload={
                "delta_ref": "mod.py", "target_snapshot_ref": state.workspace_snapshot_id,
                "scope_digest": "sha256:" + "b" * 64, "test_input_set_digest": "sha256:" + "c" * 64,
            },
            state=state, prov=prov_no_b,
        ).envelope["result"] == "BLOCKED"

        # next_step blocked provenance
        ns_pl = {"task_ref": "TASK-1", "phase": "P5", "last_gate_digest": "sha256:" + "d" * 64}
        oc_ns_bp = router.handle_request(_env("next_step", ns_pl))
        assert oc_ns_bp.envelope["result"] == "BLOCKED"
        assert oc_ns_bp.envelope["error"]["code"] == WireErrorCode.STALE_BINDING.value
        assert oc_ns_bp.envelope["gate_output"]["failures"][0]["must_id"] == "PD-F8-001"

        # next_step with compiler returning SATISFIED
        dig_sp = "sha256:" + "f" * 64
        router.set_step_pack_compiler(
            lambda **kw: {"gate_output": "SATISFIED", "step_pack_digest": dig_sp, "phase": kw["phase"]}
        )
        oc_ns_ok = router.handle_request(
            _env("next_step", ns_pl),
            canonical_state=state,
            governing_budget_lineage_id=lineage.lineage_id,
        )
        assert oc_ns_ok.envelope["result"] == "OK"
        assert oc_ns_ok.envelope["next_action"] == "EXECUTE_P5"
        assert oc_ns_ok.envelope["resource_refs"] == [f"sclass://steppack/{dig_sp}"]
        assert oc_ns_ok.envelope["authority_class"] == "GUIDANCE"

        # next_step with compiler returning BUDGET_OVERFLOW -> RESOURCE_LIMIT
        router.set_step_pack_compiler(
            lambda **kw: {"gate_output": "MISSING", "reason_code": "STEPPACK_BUDGET_OVERFLOW", "detail": "too big"}
        )
        oc_ns_bo = router.handle_request(
            _env("next_step", ns_pl),
            canonical_state=state,
            governing_budget_lineage_id=lineage.lineage_id,
        )
        assert oc_ns_bo.envelope["result"] == "BLOCKED"
        assert oc_ns_bo.envelope["next_action"] == "RESOLVE_STEPPACK_MISSING"
        assert oc_ns_bo.envelope["error"]["code"] == WireErrorCode.RESOURCE_LIMIT.value
        assert oc_ns_bo.envelope["error"]["message"] == "too big"
        assert oc_ns_bo.envelope["error"]["retryable"] is False

        # next_step with compiler returning non-overflow missing without reason_code/detail
        router.set_step_pack_compiler(lambda **kw: {"gate_output": "MISSING"})
        oc_ns_def = router.handle_request(
            _env("next_step", ns_pl),
            canonical_state=state,
            governing_budget_lineage_id=lineage.lineage_id,
        )
        assert oc_ns_def.envelope["result"] == "BLOCKED"
        assert oc_ns_def.envelope["error"]["code"] == WireErrorCode.STALE_BINDING.value
        assert oc_ns_def.envelope["error"]["message"] == "STEPPACK_BUDGET_OR_ANCHOR_MISSING"
        assert oc_ns_def.envelope["gate_output"]["blocked"] if "blocked" in oc_ns_def.envelope["gate_output"] else oc_ns_def.envelope["gate_output"]["explain"]["blocked"] == ["STEPPACK_BUDGET_OR_ANCHOR_MISSING"]
    finally:
        router.close()


def test_artifact_submit_patch_validate_and_developer_question_all_branches(tmp_path: pathlib.Path) -> None:
    (tmp_path / "mod.py").write_text("x = 1\n", encoding="utf-8")
    state, lineage = _make_canonical_state(tmp_path, ws_id="ws-s4")
    router = MCPWireRouter(db_path=tmp_path / "apd.sqlite", workspace_id="ws-s4")
    try:
        # artifact_submit invalid zero digest
        bad_art = {
            "artifact_type": "Plan",
            "artifact_digest": "sha256:" + "0" * 64,
            "task_ref": "TASK-1",
            "authority_class": "PROCESS_ARTIFACT",
        }
        oc_ba = router.handle_request(_env("artifact_submit", bad_art))
        assert oc_ba.envelope["result"] == "REJECTED"
        assert oc_ba.envelope["next_action"] == "PROVIDE_CANONICAL_DIGEST"
        assert oc_ba.envelope["error"]["code"] == WireErrorCode.INVALID_REQUEST.value
        assert oc_ba.envelope["error"]["message"] == f"Proposal artifact_digest invalid or all-zero: {bad_art['artifact_digest']!r}"
        assert oc_ba.envelope["error"]["retryable"] is False
        assert oc_ba.envelope["gate_output"]["failures"][0]["check_id"] == "INVALID_ARTIFACT_DIGEST"

        # artifact_submit valid
        good_art = dict(bad_art, artifact_digest="sha256:" + "a" * 64)
        oc_ga = router.handle_request(_env("artifact_submit", good_art))
        assert oc_ga.envelope["result"] == "ACCEPTED"
        assert oc_ga.resource_data is not None
        assert oc_ga.resource_data["canonical_write_performed"] is False
        assert oc_ga.resource_data["proposal_receipt"] == "ACCEPTED_PROPOSAL"

        # patch_validate blocked provenance
        pv_pl = {
            "delta_ref": "mod.py",
            "target_snapshot_ref": state.workspace_snapshot_id,
            "scope_digest": "sha256:" + "b" * 64,
            "test_input_set_digest": "sha256:" + "c" * 64,
        }
        oc_pv_bp = router.handle_request(_env("patch_validate", pv_pl))
        assert oc_pv_bp.envelope["result"] == "BLOCKED"
        assert oc_pv_bp.envelope["error"]["code"] == WireErrorCode.STALE_BINDING.value

        # patch_validate absolute path & parent traversal
        for bad_delta in ("/etc/passwd", "../escape.py"):
            oc_esc = router.handle_request(
                _env("patch_validate", dict(pv_pl, delta_ref=bad_delta)),
                canonical_state=state,
                governing_budget_lineage_id=lineage.lineage_id,
            )
            assert oc_esc.envelope["result"] == "REJECTED"
            assert oc_esc.envelope["next_action"] == "RESTRICT_DELTA_TO_WORKSPACE"
            assert oc_esc.envelope["error"]["code"] == WireErrorCode.NOT_AUTHORIZED.value
            assert oc_esc.envelope["gate_output"]["failures"][0]["must_id"] == "PD-CH4-014"

        # patch_validate stale snapshot
        oc_pv_stale = router.handle_request(
            _env("patch_validate", dict(pv_pl, target_snapshot_ref="snap-nope")),
            canonical_state=state,
            governing_budget_lineage_id=lineage.lineage_id,
        )
        assert oc_pv_stale.envelope["result"] == "BLOCKED"
        assert oc_pv_stale.envelope["next_action"] == "REFRESH_TARGET_SNAPSHOT"
        assert oc_pv_stale.envelope["error"]["code"] == WireErrorCode.STALE_BINDING.value
        assert oc_pv_stale.envelope["error"]["message"] == "patch_validate target_snapshot_ref 'snap-nope' does not match canonical snapshot"
        assert oc_pv_stale.envelope["error"]["retryable"] is False

        # patch_validate matching target_snapshot_digest
        _, prov = router._load_state_and_provenance(
            canonical_state=state, governing_budget_lineage_id=lineage.lineage_id
        )
        assert prov.binding is not None
        oc_pv_dig = router.handle_request(
            _env("patch_validate", dict(pv_pl, target_snapshot_ref=str(prov.binding.target_snapshot_digest))),
            canonical_state=state,
            governing_budget_lineage_id=lineage.lineage_id,
        )
        assert oc_pv_dig.envelope["result"] == "OK"
        assert oc_pv_dig.resource_data is not None
        assert oc_pv_dig.resource_data["authorization_granted"] is False
        assert oc_pv_dig.resource_data["scope_check"] == "IN_SCOPE"

        # developer_question empty question_refs or empty answer_payload
        for bad_dq in (
            {"question_batch_digest": "sha256:" + "d" * 64, "question_refs": [], "answer_payload": {"a": 1}},
            {"question_batch_digest": "sha256:" + "d" * 64, "question_refs": ["q1"], "answer_payload": {}},
        ):
            oc_edq = router.handle_request(_env("developer_question", bad_dq))
            assert oc_edq.envelope["result"] == "BLOCKED"
            assert oc_edq.envelope["next_action"] == "AWAIT_HUMAN_DECISION"
            assert oc_edq.envelope["gate_output"]["state"] == "BLOCKED_ON_HUMAN"
            assert oc_edq.envelope["error"]["code"] == WireErrorCode.BLOCKED_ON_HUMAN.value
            assert oc_edq.envelope["error"]["retryable"] is True

        # developer_question agent principal or is_model_inference=True
        good_dq = {
            "question_batch_digest": "sha256:" + "d" * 64,
            "question_refs": ["q1"],
            "answer_payload": {"choice": "A"},
        }
        oc_ag = router.handle_request(_env("developer_question", good_dq, principal_ref="Agent-Bot"))
        assert oc_ag.envelope["result"] == "REJECTED"
        assert oc_ag.envelope["next_action"] == "REQUIRE_NON_AGENT_HUMAN_DECISION"
        assert oc_ag.envelope["error"]["code"] == WireErrorCode.NOT_AUTHORIZED.value
        assert oc_ag.envelope["error"]["retryable"] is False

        inf_dq = dict(good_dq, answer_payload={"choice": "A", "is_model_inference": True})
        oc_inf = router.handle_request(_env("developer_question", inf_dq, principal_ref="human:alice"))
        assert oc_inf.envelope["result"] == "REJECTED"
        assert oc_inf.envelope["error"]["code"] == WireErrorCode.NOT_AUTHORIZED.value

        # developer_question valid
        oc_dq_ok = router.handle_request(_env("developer_question", good_dq, principal_ref="human:alice"))
        assert oc_dq_ok.envelope["result"] == "PENDING"
        assert oc_dq_ok.envelope["next_action"] == "SUBMIT_CANONICAL_DECISION_OUTCOME"
        assert oc_dq_ok.envelope["authority_class"] == "PROCESS_ARTIFACT"
        expected_ans_dig = f"sha256:{hashlib.sha256(canonical_json_bytes(good_dq['answer_payload'])).hexdigest()}"
        assert oc_dq_ok.resource_data == {
            "answer_digest": expected_ans_dig,
            "canonical_decision_route": "ControlPlane.submit(DECISION_OUTCOME_RECORDED)",
            "question_batch_digest": good_dq["question_batch_digest"],
            "question_refs": ["q1"],
            "resolver_principal": "human:alice",
        }
    finally:
        router.close()


def test_failure_report_all_branches(tmp_path: pathlib.Path) -> None:
    db_empty = tmp_path / "fr_empty.sqlite"
    r_empty = MCPWireRouter(db_path=db_empty, workspace_id="ws-s4")
    fr_pl = {
        "task_ref": "TASK-1",
        "adapter_result_ref": "ar-1",
        "failure_fingerprint_inputs": ["fp-a"],
    }
    try:
        oc_nf = r_empty.handle_request(_env("failure_report", fr_pl))
        assert oc_nf.envelope["result"] == "NOT_FOUND"
        assert oc_nf.envelope["next_action"] == "INITIALIZE_CANONICAL_RETRY_BUDGET"
        assert oc_nf.envelope["error"]["code"] == WireErrorCode.NOT_FOUND.value
        assert oc_nf.envelope["error"]["retryable"] is False
    finally:
        r_empty.close()

    # Budget map containing only "@"-qualified key -> filtered out -> NOT_FOUND
    db_at = tmp_path / "fr_at.sqlite"
    store_at = SQLiteEventStore(str(db_at))
    try:
        st_at = store_at._load_canonical_state("ws-s4")
        rb_at = S.RetryBudget("rb-at@v1", "TASK-1", 2, 0, 0, None, 1)
        ev_at = S.CanonicalEvent.create(
            "evt-rb-at",
            "commit-rb-at",
            "ws-s4",
            1,
            S.EventType.RETRY_CONSUMED,
            S.EVENT_SCHEMA_VERSION,
            "rb-at@v1",
            S.ActorIdentity("system", S.ActorKind.SYSTEM, None),
            "cause",
            "corr",
            S.FrozenMap.from_items((("retry_budget", rb_at), ("budget_id", "rb-at@v1"))),
            st_at.event_head_hash,
            st_at.policy_version,
            S.REDUCER_VERSION,
            S.UtcInstant(5),
        )
        derived_at = S.REFERENCE_REDUCER.reduce(st_at, ev_at)
        commit_at = _commit_for_events((ev_at,), st_at, derived_at, "commit-rb-at", S.UtcInstant(5))
        store_at.append_batch_in_transaction((ev_at,), commit_at, st_at.event_head_hash)
    finally:
        store_at.close()
    r_at = MCPWireRouter(db_path=db_at, workspace_id="ws-s4")
    try:
        oc_at = r_at.handle_request(_env("failure_report", fr_pl))
        assert oc_at.envelope["result"] == "NOT_FOUND"
        assert oc_at.envelope["error"]["code"] == WireErrorCode.NOT_FOUND.value
    finally:
        r_at.close()

    # Seed budget with max_retries=2 -> 1st call RETRY_PERMITTED, 2nd FINAL_ATTEMPT, 3rd RETRY_BUDGET_EXHAUSTED
    db_rb = tmp_path / "fr_rb.sqlite"
    _seed_retry_budget(db_rb, ws_id="ws-s4", max_retries=2)
    router = MCPWireRouter(db_path=db_rb, workspace_id="ws-s4")
    try:
        oc_1 = router.handle_request(_env("failure_report", fr_pl))
        assert oc_1.envelope["result"] == "ACCEPTED"
        assert oc_1.envelope["next_action"] == "RETRY_PERMITTED"
        assert oc_1.resource_data == {
            "adapter_result_ref": "ar-1",
            "budget_id": "rb-main",
            "consumed": 1,
            "failure_fingerprint": str(S.digest("sclass/failure-fingerprint/v1", ("fp-a",))),
            "max_retries": 2,
            "version": 2,
        }

        oc_2 = router.handle_request(_env("failure_report", fr_pl))
        assert oc_2.envelope["result"] == "ACCEPTED"
        assert oc_2.envelope["next_action"] == "FINAL_ATTEMPT"
        assert oc_2.resource_data is not None and oc_2.resource_data["consumed"] == 2

        oc_3 = router.handle_request(_env("failure_report", fr_pl))
        assert oc_3.envelope["result"] == "BLOCKED"
        assert oc_3.envelope["next_action"] == "ESCALATE_RETRY_EXHAUSTED"
        assert oc_3.envelope["gate_output"]["state"] == "BLOCKED_ON_HUMAN"
        assert oc_3.envelope["error"]["code"] == WireErrorCode.RESOURCE_LIMIT.value
        assert oc_3.envelope["error"]["retryable"] is False
    finally:
        router.close()


def test_status_pagination_cursors_page_size_and_release_verdict(tmp_path: pathlib.Path) -> None:
    (tmp_path / "mod.py").write_text("x = 1\n", encoding="utf-8")
    state, lineage = _make_canonical_state(tmp_path, ws_id="ws-s4")
    # Build a state with 2 SATISFIED obligations (READY) and 1 mixed (PARTIAL)
    o1 = S.Obligation("obl-1", "obj-1", 1, "desc1", S.ObligationKind.FUNCTIONAL, S.RiskTier.LOW, S.ObligationStatus.SATISFIED, frozenset(), "ac-1", "ev-1")
    o2 = S.Obligation("obl-2", "obj-1", 1, "desc2", S.ObligationKind.FUNCTIONAL, S.RiskTier.LOW, S.ObligationStatus.SATISFIED, frozenset(), "ac-2", "ev-2")
    o3 = S.Obligation("obl-3", "obj-1", 1, "desc3", S.ObligationKind.FUNCTIONAL, S.RiskTier.LOW, S.ObligationStatus.PENDING, frozenset(), "ac-3", None)
    st_ready = replace(
        state,
        obligations=S.ObligationGraph(
            S.SemanticGraph(("obl-1", "obl-2"), ()),
            S.FrozenMap.from_items((("obl-2", o2), ("obl-1", o1))),
        ),
    )
    st_partial = replace(
        state,
        obligations=S.ObligationGraph(
            S.SemanticGraph(("obl-1", "obl-3"), ()),
            S.FrozenMap.from_items((("obl-1", o1), ("obl-3", o3))),
        ),
    )

    router = MCPWireRouter(db_path=tmp_path / "st.sqlite", workspace_id="ws-s4")
    try:
        # Direct call bypassing schema check to hit defensive page_size bounds [1, 200]
        for bad_ps in (0, 201):
            oc_ps = router._handle_status(
                protocol_version="1.0",
                request_id="req-ps",
                principal_ref="human:alice",
                payload={"task_ref": "TASK-1", "cursor": None, "page_size": bad_ps},
                state=st_ready,
                prov=router._load_state_and_provenance(
                    canonical_state=st_ready, governing_budget_lineage_id=lineage.lineage_id
                )[1],
            )
            assert oc_ps.envelope["result"] == "REJECTED"
            assert oc_ps.envelope["next_action"] == "FIX_PAGE_SIZE"
            assert oc_ps.envelope["error"]["code"] == WireErrorCode.INVALID_REQUEST.value
            assert oc_ps.envelope["error"]["message"] == f"page_size={bad_ps} out of allowed bounds [1, 200]"
            assert oc_ps.envelope["error"]["retryable"] is False
            assert oc_ps.envelope["gate_output"]["failures"][0]["check_id"] == "PAGE_SIZE_OUT_OF_BOUNDS"

        # Invalid cursors (no colon, non-digit offset, wrong query_digest)
        q_dig = f"sha256:{hashlib.sha256(canonical_json_bytes({'principal_ref': 'human:alice', 'task_ref': 'TASK-1'})).hexdigest()}"
        for bad_cur in ("nocolon", f"abc:{q_dig}", "0:sha256:" + "f" * 64):
            oc_cur = router.handle_request(
                _env("status", {"task_ref": "TASK-1", "cursor": bad_cur, "page_size": 10}),
                canonical_state=st_ready,
                governing_budget_lineage_id=lineage.lineage_id,
            )
            assert oc_cur.envelope["result"] == "REJECTED"
            assert oc_cur.envelope["next_action"] == "RESET_CURSOR"
            assert oc_cur.envelope["error"]["code"] == WireErrorCode.INVALID_REQUEST.value
            assert oc_cur.envelope["error"]["message"] == f"Cursor {bad_cur!r} not bound to query_digest {q_dig}"
            assert oc_cur.envelope["error"]["retryable"] is False
            assert oc_cur.envelope["gate_output"]["failures"][0]["check_id"] == "INVALID_CURSOR_BINDING"

        # Page 1 of 2 (page_size=1) -> READY, next_cursor == "1:<q_dig>"
        oc_p1 = router.handle_request(
            _env("status", {"task_ref": "TASK-1", "cursor": None, "page_size": 1}),
            canonical_state=st_ready,
            governing_budget_lineage_id=lineage.lineage_id,
        )
        assert oc_p1.envelope["result"] == "OK"
        assert oc_p1.resource_data is not None
        assert oc_p1.resource_data["items"] == [{"obligation_id": "obl-1", "status": "SATISFIED"}]
        assert oc_p1.resource_data["next_cursor"] == f"1:{q_dig}"
        assert oc_p1.resource_data["release_verdict"] == "READY"
        assert oc_p1.resource_data["event_sequence"] == st_ready.event_sequence

        # Page 2 of 2 (cursor="1:<q_dig>", page_size=1) -> exact boundary next_cursor is None
        oc_p2 = router.handle_request(
            _env("status", {"task_ref": "TASK-1", "cursor": f"1:{q_dig}", "page_size": 1}),
            canonical_state=st_ready,
            governing_budget_lineage_id=lineage.lineage_id,
        )
        assert oc_p2.resource_data is not None
        assert oc_p2.resource_data["items"] == [{"obligation_id": "obl-2", "status": "SATISFIED"}]
        assert oc_p2.resource_data["next_cursor"] is None

        # Mixed obligation statuses -> PARTIAL
        oc_part = router.handle_request(
            _env("status", {"task_ref": "TASK-1", "cursor": None, "page_size": 200}),
            canonical_state=st_partial,
            governing_budget_lineage_id=lineage.lineage_id,
        )
        assert oc_part.resource_data is not None
        assert oc_part.resource_data["release_verdict"] == "PARTIAL"
        assert oc_part.resource_data["next_cursor"] is None

        # State with obligations=None (exercises falsy branch of L1044)
        st_no_obl = replace(state, obligations=None)
        oc_no_obl = router._handle_status(
            protocol_version="1.0",
            request_id="req-no-obl",
            principal_ref="human:alice",
            payload={"task_ref": "TASK-1", "cursor": None, "page_size": 10},
            state=st_no_obl,
            prov=router._load_state_and_provenance(
                canonical_state=state, governing_budget_lineage_id=lineage.lineage_id
            )[1],
        )
        assert oc_no_obl.resource_data is not None
        assert oc_no_obl.resource_data["items"] == []
        assert oc_no_obl.resource_data["release_verdict"] == "PARTIAL"

        # state=None and state without event_sequence both report event_sequence=0 (kills M0572, M0573)
        prov_ok = router._load_state_and_provenance(
            canonical_state=state, governing_budget_lineage_id=lineage.lineage_id
        )[1]
        oc_state_none = router._handle_status(
            protocol_version="1.0",
            request_id="req-sn",
            principal_ref="human:alice",
            payload={"task_ref": "TASK-1", "cursor": None, "page_size": 10},
            state=None,
            prov=prov_ok,
        )
        assert oc_state_none.resource_data is not None
        assert oc_state_none.resource_data["event_sequence"] == 0
        from types import SimpleNamespace
        oc_no_seq = router._handle_status(
            protocol_version="1.0",
            request_id="req-ns",
            principal_ref="human:alice",
            payload={"task_ref": "TASK-1", "cursor": None, "page_size": 10},
            state=SimpleNamespace(obligations=None),  # type: ignore[arg-type]
            prov=prov_ok,
        )
        assert oc_no_seq.resource_data is not None
        assert oc_no_seq.resource_data["event_sequence"] == 0
    finally:
        router.close()
