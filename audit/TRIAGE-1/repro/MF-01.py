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

ws = Path(tempfile.mkdtemp(prefix="repro_mf01_"))
try:
    client = SClassClient.connect(str(ws / "sclass.sqlite"))
    try:
        submit_signed_test_intent(client, "intent mf01", "ws1")
        actor = S.ActorIdentity("test-human-developer", S.ActorKind.HUMAN, None)
        def sign(cmd):
            return S.SignatureBlock("ed25519", TEST_CLIENT_KEY_ID, TEST_CLIENT_TRUST_ROOT, "c1", priv.sign(R.command_signature_message(cmd)))
        zdig = S.Digest("sha256:" + "0" * 64)
        req_obj = S.Requirement("req-z", "stmt", S.Authority.USER, S.SourceType.USER_INPUT, zdig, S.DiscoveryMethod.USER_STATED, 9000, "r1", None, ())
        c1 = R.Command("c1", "ws1", actor, S.EventType.REQUIREMENT_DISCOVERED, S.FrozenMap.from_items((("requirement", req_obj),)), client.store.head("ws1").hash, None, "req-z")
        r_zero = client.submit(S.replace(c1, actor_signature=sign(c1)))
        dec_opt = S.DecisionOption("o1", "opt", 1, 9000)
        dec = S.Decision("d1", "q?", (dec_opt,), "o1", "r", (), (), "1.0", "s", (), S.UtcInstant(10**18), actor)
        c2 = R.Command("c2", "ws1", actor, S.EventType.DECISION_CREATED, S.FrozenMap.from_items((("decision", dec),)), client.store.head("ws1").hash, None, "d1")
        client.submit(S.replace(c2, actor_signature=sign(c2)))
        outc = S.DecisionOutcome("d1", "SUCCESS", 1, 9000, S.UtcInstant(1))
        c3 = R.Command("c3", "ws1", actor, S.EventType.DECISION_OUTCOME_RECORDED, S.FrozenMap.from_items((("outcome", outc),)), client.store.head("ws1").hash, None, "d1")
        r_skew = client.submit(S.replace(c3, actor_signature=sign(c3)))
        print(f"MF-01 zero_req_prov={r_zero.disposition.value} backwards_clock_decision_outcome={r_skew.disposition.value}")
        sys.exit(1 if (r_zero.disposition == R.RuntimeDisposition.APPLIED and r_skew.disposition == R.RuntimeDisposition.APPLIED) else 0)
    finally:
        client.close()
finally:
    shutil.rmtree(ws, ignore_errors=True)
