"""PR-W Regression Tests: MF-04 strict canonical JSON & duplicate-key ingress, MF-05 wire hardening, MF-06 CLI plumbing, DEBT ledger."""
from __future__ import annotations

import csv
import json
import os
import pathlib
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
for _p in (REPO_ROOT, REPO_ROOT / "10-CONFORMANCE", REPO_ROOT / "20-RUNTIME", REPO_ROOT / "src", REPO_ROOT / "tools"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from sclass.config.canonical import canonical_json_bytes, strict_json_loads  # noqa: E402
from sclass.integrations.acp_bridge import ACPBridge  # noqa: E402
from sclass.mcp import SClassMCPServer  # noqa: E402
from sclass.mcp.wire.handlers import MAX_RESPONSE_BYTES, MCPWireRouter  # noqa: E402
from sclass.mcp.wire.schemas import compute_payload_digest, validate_wire_response  # noqa: E402
from sclass.mcp.wire.session import detect_transport_authority_claim  # noqa: E402
from sclass.qualification.adapters import jsonschema_adapter_v1  # noqa: E402


def _stdio_env() -> dict[str, str]:
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join(
        str(REPO_ROOT / p) for p in ("src", "10-CONFORMANCE", "20-RUNTIME", "tools")
    )
    return env


def test_mf04_canonical_json_rejects_nan_infinity_and_non_str_keys() -> None:
    """MF-04: canonical_json_bytes rejects NaN, Infinity, -Infinity, and non-str dict keys (int, bool, None)."""
    for bad in ({"x": float("nan")}, {"x": float("inf")}, {"x": float("-inf")}):
        with pytest.raises(ValueError, match="JSON compliant"):
            canonical_json_bytes(bad)
    for bad_key in ({1: "a"}, {True: "b"}, {None: "c"}, {(1, 2): "d"}):
        with pytest.raises(TypeError, match="must be str"):
            canonical_json_bytes(bad_key)
    assert canonical_json_bytes({"b": 1, "a": 2}) == b'{"a":2,"b":1}'


def test_mf04_strict_json_loads_rejects_duplicate_keys_and_non_standard_constants() -> None:
    """MF-04: strict_json_loads rejects duplicate object keys and NaN/Infinity constants."""
    with pytest.raises(ValueError, match="Duplicate JSON object key"):
        strict_json_loads('{"a": 1, "a": 2}')
    with pytest.raises(ValueError, match="Duplicate JSON object key"):
        strict_json_loads('{"outer": {"x": 1, "x": 2}}')
    with pytest.raises(ValueError, match="Non-standard JSON constant"):
        strict_json_loads('{"x": NaN}')
    with pytest.raises(ValueError, match="Non-standard JSON constant"):
        strict_json_loads('{"x": Infinity}')
    assert strict_json_loads('{"a": 1, "b": {"c": 2}}') == {"a": 1, "b": {"c": 2}}


def test_mf04_ingress_points_reject_duplicate_keys(tmp_path: pathlib.Path) -> None:
    """MF-04: MCP stdio, ACPBridge, and jsonschema_adapter_v1 all reject duplicate JSON keys."""
    ws = tmp_path / "ws"
    ws.mkdir()
    p = subprocess.run(
        [sys.executable, "-m", "sclass.mcp", "--workspace", str(ws), "--db", str(ws / "d.sqlite")],
        input='{"jsonrpc":"2.0","id":1,"id":2,"method":"ping"}\n',
        text=True,
        capture_output=True,
        cwd=str(REPO_ROOT),
        env=_stdio_env(),
        timeout=20,
    )
    assert p.returncode == 0
    resp = json.loads(p.stdout.strip())
    assert "error" in resp and resp["error"]["code"] == -32700
    assert "Duplicate JSON object key" in resp["error"]["message"]

    with pytest.raises(ValueError, match="Duplicate JSON object key"):
        ACPBridge.parse_message('{"jsonrpc":"2.0","id":1,"id":2,"method":"ping"}')

    ad_resp = jsonschema_adapter_v1.handle_request_text('{"a":1,"a":2}')
    assert ad_resp["verdict"] == "FAIL"
    assert ad_resp["canonical_output"]["error"] == "MALFORMED_REQUEST_JSON"


def test_mf05_stdio_handles_malformed_list_and_null_params_without_crash(tmp_path: pathlib.Path) -> None:
    """MF-05: MCP stdio never exits rc=1 on JSON list, null params, or malformed JSON."""
    ws = tmp_path / "ws"
    ws.mkdir()
    for line, expected_code in (
        ("[1,2,3]\n", -32600),
        ('{"jsonrpc":"2.0","id":1,"method":"tools/list","params":null}\n', -32602),
        ("{not-json\n", -32700),
    ):
        p = subprocess.run(
            [sys.executable, "-m", "sclass.mcp", "--workspace", str(ws), "--db", str(ws / "s.sqlite")],
            input=line,
            text=True,
            capture_output=True,
            cwd=str(REPO_ROOT),
            env=_stdio_env(),
            timeout=20,
        )
        assert p.returncode == 0, f"stdio crashed for {line!r}: {p.stderr}"
        resp = json.loads(p.stdout.strip())
        assert "error" in resp and resp["error"]["code"] == expected_code


def test_mf05_tools_call_inner_method_mismatch_rejected(tmp_path: pathlib.Path) -> None:
    """MF-05: tools/call rejects envelope whose inner method != tool_name."""
    srv = SClassMCPServer(workspace_root=tmp_path, db_path="m.sqlite")
    dq_payload = {"question_batch_digest": "sha256:" + "b" * 64, "question_refs": ["q1"], "answer_payload": {"q1": "yes"}}
    dq_dig = compute_payload_digest("developer_question", dq_payload)
    req = {
        "jsonrpc": "2.0",
        "id": 7,
        "method": "tools/call",
        "params": {
            "name": "status",
            "arguments": {
                "protocol_version": "1.0",
                "request_id": "r1",
                "method": "developer_question",
                "authority_class": "PROJECTION",
                "principal_ref": "human:dev",
                "task_ref": "t1",
                "session_binding_ref": "s1",
                "idempotency_key": "k1",
                "request_digest": dq_dig,
                "payload": dq_payload,
            },
        },
    }
    resp = srv.handle_jsonrpc(req)
    assert resp is not None
    assert "error" in resp and resp["error"]["code"] == -32602
    assert "method mismatch" in resp["error"]["message"]


def test_mf05_oversized_request_id_bounded_and_multithreaded_sqlite_safe(tmp_path: pathlib.Path) -> None:
    """MF-05: >1MiB request_id rejected with bounded response; concurrent threads do not raise ProgrammingError."""
    router = MCPWireRouter(db_path=str(tmp_path / "r.sqlite"))
    try:
        st_payload = {"task_ref": "t1", "cursor": None, "page_size": 10}
        st_dig = compute_payload_digest("status", st_payload)
        out_big = router.handle_request(
            {
                "protocol_version": "1.0",
                "request_id": "R" * (MAX_RESPONSE_BYTES + 50),
                "method": "status",
                "authority_class": "PROJECTION",
                "principal_ref": "human:d",
                "task_ref": "t1",
                "session_binding_ref": "s1",
                "idempotency_key": "k",
                "request_digest": st_dig,
                "payload": st_payload,
            }
        )
        ok_big, err_big = validate_wire_response(out_big.envelope, max_response_bytes=MAX_RESPONSE_BYTES)
        assert ok_big is True, f"Oversized request_id broke response envelope: {err_big}"
        assert len(out_big.canonical_bytes) <= MAX_RESPONSE_BYTES
        assert out_big.envelope["request_id"].startswith("oversized-request-id-sha256:")

        bar = threading.Barrier(4)

        def _worker(i: int) -> str:
            bar.wait(timeout=5)
            out = router.handle_request(
                {
                    "protocol_version": "1.0",
                    "request_id": f"r{i}",
                    "method": "status",
                    "authority_class": "PROJECTION",
                    "principal_ref": "human:d",
                    "task_ref": "t1",
                    "session_binding_ref": "s1",
                    "idempotency_key": f"k{i}",
                    "request_digest": st_dig,
                    "payload": st_payload,
                }
            )
            return out.envelope["result"]

        with ThreadPoolExecutor(max_workers=4) as ex:
            results = [f.result() for f in [ex.submit(_worker, i) for i in range(4)]]
        assert len(results) == 4
    finally:
        router.close()


def test_mf05_unlisted_transport_authority_keys_rejected() -> None:
    """MF-05: Transport authority claim keys and unlisted transport_metadata keys are rejected."""
    assert detect_transport_authority_claim({"authoritative": True, "is_approved": True}) is not None
    assert detect_transport_authority_claim({"custom_evil_key": True}, allow_only_transport_keys=True) is not None
    assert detect_transport_authority_claim({"transport_session_uuid": "abc"}, allow_only_transport_keys=True) is None


def test_debt_ledger_complete_and_stale_doc_fixed() -> None:
    """DEBT-01..05 and MF-07/MF-03a residuals are explicitly tracked in product/DEBT-LEDGER.csv."""
    ledger = REPO_ROOT / "product" / "DEBT-LEDGER.csv"
    rows = {r["debt_id"]: r for r in csv.DictReader(ledger.open(encoding="utf-8"))}
    for did in ("DEBT-01", "DEBT-02", "DEBT-03", "DEBT-04", "DEBT-05", "MF-07-FILELOCK", "MF-03a-FROZEN"):
        assert did in rows and rows[did]["owner"] and rows[did]["reason"]
    exc_doc = (REPO_ROOT / "docs" / "EXCEPTION-TRIAGE.md").read_text(encoding="utf-8")
    assert "MCPProtocolHandler" not in exc_doc
    assert "SClassMCPServer.handle_jsonrpc" in exc_doc
