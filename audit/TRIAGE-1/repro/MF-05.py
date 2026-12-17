#!/usr/bin/env python3
from __future__ import annotations
import sys
from pathlib import Path
REPO = Path(__file__).resolve().parents[3]
for _p in reversed((REPO / "src", REPO / "10-CONFORMANCE", REPO / "20-RUNTIME", REPO, REPO / "tools", REPO / "tests/block2")):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import json, subprocess, tempfile, shutil, threading
from concurrent.futures import ThreadPoolExecutor
from sclass.mcp.wire.handlers import MCPWireRouter, MAX_RESPONSE_BYTES
from sclass.mcp.wire.schemas import compute_payload_digest, validate_wire_response
from sclass.mcp.wire.session import detect_transport_authority_claim

ws = Path(tempfile.mkdtemp(prefix="repro_mf05_"))
try:
    # 1. stdio crash on list JSON-RPC & null params
    p1 = subprocess.run([sys.executable, "-m", "sclass.mcp", "--workspace", str(ws), "--db", str(ws / "s1.sqlite")], input="[1,2,3]\n", text=True, capture_output=True, cwd=str(REPO), timeout=20)
    p2 = subprocess.run([sys.executable, "-m", "sclass.mcp", "--workspace", str(ws), "--db", str(ws / "s2.sqlite")], input='{"jsonrpc":"2.0","id":1,"method":"tools/list","params":null}\n', text=True, capture_output=True, cwd=str(REPO), timeout=20)
    # 2. tools/call mismatch (tool_name='status' executes inner method='developer_question')
    dq_payload = {"question_batch_digest":"sha256:"+"b"*64,"question_refs":["q1"],"answer_payload":{"q1":"yes"}}
    dq_dig = compute_payload_digest("developer_question", dq_payload)
    req3 = {"jsonrpc":"2.0","id":7,"method":"tools/call","params":{"name":"status","arguments":{"protocol_version":"1.0","request_id":"r1","method":"developer_question","authority_class":"PROJECTION","principal_ref":"human:dev","task_ref":"t1","session_binding_ref":"s1","idempotency_key":"k1","request_digest":dq_dig,"payload":dq_payload}}}
    p3 = subprocess.run([sys.executable, "-m", "sclass.mcp", "--workspace", str(ws), "--db", str(ws / "s3.sqlite")], input=json.dumps(req3)+"\n", text=True, capture_output=True, cwd=str(REPO), timeout=20)
    # 3. >1MiB response envelope & concurrent SQLite thread crash
    router = MCPWireRouter(db_path=str(ws / "r.sqlite"))
    try:
        st_payload = {"task_ref":"t1","cursor":None,"page_size":10}
        st_dig = compute_payload_digest("status", st_payload)
        out_big = router.handle_request({"protocol_version":"1.0","request_id":"R"*(MAX_RESPONSE_BYTES+50),"method":"status","authority_class":"PROJECTION","principal_ref":"human:d","task_ref":"t1","session_binding_ref":"s1","idempotency_key":"k","request_digest":st_dig,"payload":st_payload})
        ok_big, _ = validate_wire_response(out_big.envelope, max_response_bytes=MAX_RESPONSE_BYTES)
        bar = threading.Barrier(4)
        def worker_call(i):
            bar.wait(timeout=5)
            return router.handle_request({"protocol_version":"1.0","request_id":f"r{i}","method":"status","authority_class":"PROJECTION","principal_ref":"human:d","task_ref":"t1","session_binding_ref":"s1","idempotency_key":f"k{i}","request_digest":st_dig,"payload":st_payload})
        with ThreadPoolExecutor(max_workers=4) as ex:
            futs = [ex.submit(worker_call, i) for i in range(4)]
            thread_errs = []
            for f in futs:
                try: f.result()
                except Exception as e: thread_errs.append(type(e).__name__)
    finally:
        router.close()
    unlisted = detect_transport_authority_claim({"authoritative": True, "is_approved": True})
    tc_inner = json.loads(json.loads(p3.stdout)["result"]["content"][0]["text"])
    tc_mismatch = (tc_inner.get("result") == "PENDING" or "QUESTION" in str(tc_inner.get("next_action", "")) or "question" in str(tc_inner))
    print(f"MF-05 stdio_list_rc={p1.returncode} stdio_null_rc={p2.returncode} tools_call_mismatch={tc_mismatch}(result={tc_inner.get('result')},next={tc_inner.get('next_action')}) resp_ok_big={ok_big} thread_errs={thread_errs} unlisted_claim={unlisted!r}")
    sys.exit(1 if (p1.returncode == 1 and p2.returncode == 1 and tc_mismatch and not ok_big and thread_errs and unlisted is None) else 0)
finally:
    shutil.rmtree(ws, ignore_errors=True)
