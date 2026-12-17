"""PR-K1 regression tests for kernel errata E-SEM-3 (B6-02) and E-RUN-1 (MF-02)."""
from __future__ import annotations

import pathlib
import sys

import pytest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
for _p in (str(REPO_ROOT / "10-CONFORMANCE"), str(REPO_ROOT / "20-RUNTIME"), str(REPO_ROOT / "src"), str(REPO_ROOT / "tools")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import sclass_runtime_v6_0_1 as R
import sclass_semantics_v6_0_1 as S
import replay_genesis_digest
from sclass.client import SClassClient
from tests.helpers.client_helpers import (
    TEST_CLIENT_KEY_ID,
    TEST_CLIENT_TRUST_ROOT,
    _TEST_ONLY_CLIENT_KEY as _PRIV,
    submit_signed_test_intent,
)


def _sign(cmd: R.Command) -> S.SignatureBlock:
    return S.SignatureBlock(
        "ed25519",
        TEST_CLIENT_KEY_ID,
        TEST_CLIENT_TRUST_ROOT,
        "c1",
        _PRIV.sign(R.command_signature_message(cmd)),
    )


def test_b602_e_sem_3_rejects_requirement_cancelled_self_transition(tmp_path: pathlib.Path) -> None:
    """B6-02 regression: second REQUIREMENT_CANCELLED on CANCELLED must fail closed."""
    client = SClassClient.connect(str(tmp_path / "b602.sqlite"))
    try:
        submit_signed_test_intent(client, "intent b602", "ws-b602")
        actor = S.ActorIdentity("test-human-developer", S.ActorKind.HUMAN, None)
        req_obj = S.Requirement(
            "req-1",
            "stmt",
            S.Authority.USER,
            S.SourceType.USER_INPUT,
            S.digest("sclass/req-src/v1", "req"),
            S.DiscoveryMethod.USER_STATED,
            9000,
            "r1",
            None,
            (),
        )
        for cid, et, payload in (
            ("c1", S.EventType.REQUIREMENT_DISCOVERED, S.FrozenMap.from_items((("requirement", req_obj),))),
            ("c2", S.EventType.REQUIREMENT_CANCELLED, S.FrozenMap.from_items((("requirement_id", "req-1"),))),
        ):
            hd = client.store.head("ws-b602").hash
            c0 = R.Command(cid, "ws-b602", actor, et, payload, hd, None, "req-1")
            res = client.submit(S.replace(c0, actor_signature=_sign(c0)))
            assert res.disposition == R.RuntimeDisposition.APPLIED

        hd = client.store.head("ws-b602").hash
        c3 = R.Command(
            "c3",
            "ws-b602",
            actor,
            S.EventType.REQUIREMENT_CANCELLED,
            S.FrozenMap.from_items((("requirement_id", "req-1"),)),
            hd,
            None,
            "req-1",
        )
        with pytest.raises(ValueError, match="illegal RequirementStatus transition CANCELLED->CANCELLED for req-1"):
            client.submit(S.replace(c3, actor_signature=_sign(c3)))
    finally:
        client.close()


def test_e_sem_3_rejects_self_transitions_across_state_machines() -> None:
    """E-SEM-3 class-wide regression: self-transitions not in state-machines JSON fail closed."""
    actor = S.ActorIdentity("dev-1", S.ActorKind.HUMAN, None)
    base = S.genesis_engineering_state("ws-self")

    # RequirementStatus CONFIRMED -> CONFIRMED rejected
    req_obj = S.Requirement(
        "req-1",
        "stmt",
        S.Authority.USER,
        S.SourceType.USER_INPUT,
        S.digest("sclass/req-src/v1", "req"),
        S.DiscoveryMethod.USER_STATED,
        10,
        "r1",
        None,
        (),
    )
    e1 = S.CanonicalEvent.create(
        "e1", "c1", "ws-self", 1, S.EventType.REQUIREMENT_DISCOVERED, 1, "req-1",
        actor, "ca", "co", S.FrozenMap.from_items((("requirement", req_obj),)),
        S.GENESIS_EVENT_HASH, "pol", "sdk", S.UtcInstant(10),
    )
    s1 = S.REFERENCE_REDUCER.reduce(base, e1)
    e2 = S.CanonicalEvent.create(
        "e2", "c2", "ws-self", 2, S.EventType.REQUIREMENT_CONFIRMED, 1, "req-1",
        actor, "ca", "co", S.FrozenMap.from_items((("requirement_id", "req-1"),)),
        e1.event_hash, "pol", "sdk", S.UtcInstant(11),
    )
    s2 = S.REFERENCE_REDUCER.reduce(s1, e2)
    e3 = S.CanonicalEvent.create(
        "e3", "c3", "ws-self", 3, S.EventType.REQUIREMENT_CONFIRMED, 1, "req-1",
        actor, "ca", "co", S.FrozenMap.from_items((("requirement_id", "req-1"),)),
        e2.event_hash, "pol", "sdk", S.UtcInstant(12),
    )
    with pytest.raises(ValueError, match="illegal RequirementStatus transition CONFIRMED->CONFIRMED for req-1"):
        S.REFERENCE_REDUCER.reduce(s2, e3)

    # WorkNodeStatus ASSIGNED -> ASSIGNED rejected
    import test_sclass_v6_0_1_conformance as conf
    s_wg = conf._minimal_state()
    w1 = S.CanonicalEvent.create(
        "w1", "cw1", "w", 1, S.EventType.WORK_ASSIGNED, 1, "n",
        actor, "ca", "co", S.FrozenMap.from_items((("worker_id", "worker-a"),)),
        S.GENESIS_EVENT_HASH, "pol", "sdk", S.UtcInstant(13),
    )
    sw1 = S.REFERENCE_REDUCER.reduce(s_wg, w1)
    w2 = S.CanonicalEvent.create(
        "w2", "cw2", "w", 2, S.EventType.WORK_ASSIGNED, 1, "n",
        actor, "ca", "co", S.FrozenMap.from_items((("worker_id", "worker-a"),)),
        w1.event_hash, "pol", "sdk", S.UtcInstant(14),
    )
    with pytest.raises(ValueError, match="illegal WorkNodeStatus transition ASSIGNED->ASSIGNED for n"):
        S.REFERENCE_REDUCER.reduce(sw1, w2)


@pytest.mark.parametrize("secret_path", ["/etc/passwd", "/etc/shadow", "/etc/hosts"])
def test_mf02_e_run_1_blocks_sensitive_host_etc_files_and_keeps_etc_ro(tmp_path: pathlib.Path, secret_path: str) -> None:
    """MF-02 regression: E-RUN-1 minimal /etc tmpfs hides host passwd/shadow/hosts and keeps /etc read-only."""
    boundary = R.LinuxExecutionBoundary(tmp_path)
    res_read = boundary._run_from_gate(
        boundary._gate_capability,
        ["/bin/sh", "-c", f"head -n 1 {secret_path}"],
    )
    assert res_read.returncode != 0
    assert b"root:" not in res_read.stdout

    res_write = boundary._run_from_gate(
        boundary._gate_capability,
        ["/bin/sh", "-c", "touch /etc/sclass_test_write"],
    )
    assert res_write.returncode != 0


def test_k1_golden_replay_digest_invariant() -> None:
    """PR-K1 invariant: golden genesis replay digest remains byte-identical after E-SEM-3."""
    report = replay_genesis_digest.run_dual_replay()
    assert report["status"] == "PASS"
    assert report["expected_golden_digest_match"] is True
    assert report["dual_replay_digest_match"] is True
    assert report["run1"]["final_state_digest"] == report["expected_final_state_digest"]
