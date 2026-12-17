#!/usr/bin/env python3
from __future__ import annotations
import sys
from pathlib import Path
REPO = Path(__file__).resolve().parents[3]
for _p in reversed((REPO / "src", REPO / "10-CONFORMANCE", REPO / "20-RUNTIME", REPO, REPO / "tools", REPO / "tests/block2")):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import tempfile, shutil
import sclass_semantics_v6_0_1 as S
import sclass_runtime_v6_0_1 as R
from sclass.client import SClassClient
from tests.helpers.client_helpers import _TEST_ONLY_CLIENT_KEY as priv, TEST_CLIENT_KEY_ID, TEST_CLIENT_TRUST_ROOT, submit_signed_test_intent

ws = Path(tempfile.mkdtemp(prefix="repro_b602_"))
try:
    client = SClassClient.connect(str(ws / "sclass.sqlite"))
    try:
        submit_signed_test_intent(client, "intent sm", "ws1")
        actor = S.ActorIdentity("test-human-developer", S.ActorKind.HUMAN, None)
        def sign(cmd):
            return S.SignatureBlock("ed25519", TEST_CLIENT_KEY_ID, TEST_CLIENT_TRUST_ROOT, "c1", priv.sign(R.command_signature_message(cmd)))
        req_obj = S.Requirement("req-1", "stmt", S.Authority.USER, S.SourceType.USER_INPUT, S.digest("sclass/req-src/v1", "req"), S.DiscoveryMethod.USER_STATED, 9000, "r1", None, ())
        for cid, et, payload in [
            ("c1", S.EventType.REQUIREMENT_DISCOVERED, S.FrozenMap.from_items((("requirement", req_obj),))),
            ("c2", S.EventType.REQUIREMENT_CANCELLED, S.FrozenMap.from_items((("requirement_id", "req-1"),))),
            ("c3", S.EventType.REQUIREMENT_CANCELLED, S.FrozenMap.from_items((("requirement_id", "req-1"),))),
        ]:
            hd = client.store.head("ws1").hash
            c0 = R.Command(cid, "ws1", actor, et, payload, hd, None, "req-1")
            res = client.submit(S.replace(c0, actor_signature=sign(c0)))
            last_disp = res.disposition
        print(f"B6-02 second_REQUIREMENT_CANCELLED_on_CANCELLED_disposition={last_disp.value}")
        sys.exit(1 if last_disp == R.RuntimeDisposition.APPLIED else 0)
    finally:
        client.close()
finally:
    shutil.rmtree(ws, ignore_errors=True)
