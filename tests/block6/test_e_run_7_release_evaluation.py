"""Real-path tests for Erratum E-RUN-7: SClassControlPlane.record_release_evaluation.

Zero kernel mocks (L1). Exercises the real SQLiteEventStore, real Ed25519 keys,
real ReferenceReducer, and real SClassControlPlane public API.
"""
from __future__ import annotations

from dataclasses import replace
import pathlib
import sys
from typing import Any

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import pytest

_ROOT = pathlib.Path(__file__).resolve().parents[2]
for _p in (str(_ROOT / "10-CONFORMANCE"), str(_ROOT / "20-RUNTIME")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import sclass_runtime_v6_0_1 as R
import sclass_semantics_v6_0_1 as S
from tests.e2e import helpers as H

from tests.remediation.test_e_sem_6_e_run_6_public_api import (
    _public_bootstrap,
    _sign_cmd,
    _state_digest,
)


def _sample_release_for_state(
    state: S.EngineeringState,
    release_id: str,
    asnap_id: str,
    *,
    target_environment: str = "prod",
) -> S.ReleaseState:
    asnap = state.acceptance_snapshots[asnap_id]
    base = H.sample_release(release_id)
    eng_snap = replace(
        base.engineering_snapshot,
        baseline_state_hash=S.canonical_state_digest(state),
    )
    return replace(
        base,
        release_id=release_id,
        acceptance_snapshot_id=asnap_id,
        acceptance_snapshot_digest=S.acceptance_snapshot_digest(asnap),
        engineering_snapshot=eng_snap,
        release_policy_version=state.policy_version,
        target_environment=target_environment,
        blocking_obligations=tuple(sorted(S._release_scope_obligations(state))),
        provenance=(),
    )


def _setup_workspace_with_acceptance_snapshot(tmp_path: pathlib.Path, db_name: str) -> dict[str, Any]:
    env = _public_bootstrap(tmp_path, db_name, [sys.executable, "-c", "print('ok')"], request_id=f"req-{db_name}")
    cp: R.SClassControlPlane = env["cp"]
    store: R.SQLiteEventStore = env["store"]
    ws: str = env["ws"]
    human_priv: Ed25519PrivateKey = env["human_priv"]

    st0 = store._load_canonical_state(ws)
    asnap = S.canonical_acceptance_snapshot(st0, "asnap-1")
    cmd_asnap = _sign_cmd(
        human_priv,
        "human-1",
        R.ActorKind.HUMAN,
        ws,
        "cmd-asnap-1",
        R.EventType.ACCEPTANCE_SNAPSHOT_RECORDED,
        "asnap-1",
        store.head(ws).hash,
        {"acceptance_snapshot": asnap, "snapshot_id": "asnap-1"},
    )
    res_asnap = cp.submit(cmd_asnap)
    assert res_asnap.disposition is R.RuntimeDisposition.APPLIED, res_asnap.detail
    env["asnap_id"] = "asnap-1"
    return env


def test_e_run_7_happy_path_replay_and_idempotency(tmp_path: pathlib.Path) -> None:
    env = _setup_workspace_with_acceptance_snapshot(tmp_path, "er7_happy.sqlite")
    cp, store, ws, priv = env["cp"], env["store"], env["ws"], env["human_priv"]

    st_before = store._load_canonical_state(ws)
    rel = _sample_release_for_state(st_before, "rel-happy", env["asnap_id"])
    head_before = store.head(ws).hash

    cmd = _sign_cmd(
        priv,
        "human-1",
        R.ActorKind.HUMAN,
        ws,
        "cmd-rel-happy",
        R.EventType.RELEASE_EVALUATED,
        "rel-happy",
        head_before,
        {"release": rel, "release_id": "rel-happy"},
    )
    res = cp.record_release_evaluation(cmd)
    assert res.disposition is R.RuntimeDisposition.APPLIED, res.detail

    # Stored evaluation matches evaluate_release at stored event.recorded_at
    events = tuple(store.read(ws, 1, store.head(ws).sequence))
    rel_events = [e for e in events if e.event_type is R.EventType.RELEASE_EVALUATED]
    assert len(rel_events) == 1
    ev_rel = rel_events[0]
    stored_eval = ev_rel.payload["evaluation"]
    expected_eval = S.evaluate_release(st_before, rel, st_before.active_policy, ev_rel.recorded_at)
    assert stored_eval == expected_eval
    assert stored_eval.evaluated_at == ev_rel.recorded_at

    # Replay digest equals live state digest
    st_live = store._load_canonical_state(ws)
    st_replayed = store.replay(ws)
    assert _state_digest(st_live) == _state_digest(st_replayed)
    assert st_live.release_evaluations["rel-happy"] == stored_eval

    # Idempotent replay succeeds with identical command even after head advanced
    res_dup = cp.record_release_evaluation(cmd)
    assert res_dup.disposition is R.RuntimeDisposition.IDEMPOTENT_REPLAY
    assert res_dup.new_head == res.new_head

    # Reusing command_id with different content raises ValueError
    rel2 = _sample_release_for_state(st_before, "rel-other", env["asnap_id"])
    cmd_conflict = _sign_cmd(
        priv,
        "human-1",
        R.ActorKind.HUMAN,
        ws,
        "cmd-rel-happy",
        R.EventType.RELEASE_EVALUATED,
        "rel-other",
        head_before,
        {"release": rel2, "release_id": "rel-other"},
    )
    with pytest.raises(ValueError, match="command ID reused"):
        cp.record_release_evaluation(cmd_conflict)


def test_e_run_7_rejects_caller_eval_unsigned_non_human_and_stale_head(tmp_path: pathlib.Path) -> None:
    env = _setup_workspace_with_acceptance_snapshot(tmp_path, "er7_neg.sqlite")
    cp, store, ws, priv = env["cp"], env["store"], env["ws"], env["human_priv"]
    st = store._load_canonical_state(ws)
    head = store.head(ws).hash
    rel = _sample_release_for_state(st, "rel-neg", env["asnap_id"])
    fake_eval = S.evaluate_release(st, rel, st.active_policy, env["now_ns"] if isinstance(env["now_ns"], R.UtcInstant) else R.UtcInstant(env["now_ns"]))

    # 1. Caller-supplied evaluation rejected
    cmd_eval = _sign_cmd(
        priv, "human-1", R.ActorKind.HUMAN, ws, "c-eval",
        R.EventType.RELEASE_EVALUATED, "rel-neg", head,
        {"release": rel, "release_id": "rel-neg", "evaluation": fake_eval},
    )
    r_eval = cp.record_release_evaluation(cmd_eval)
    assert r_eval.disposition is R.RuntimeDisposition.DENIED
    assert "caller-supplied evaluation" in r_eval.detail

    # 2. Extra unexpected payload field rejected
    cmd_extra = _sign_cmd(
        priv, "human-1", R.ActorKind.HUMAN, ws, "c-extra",
        R.EventType.RELEASE_EVALUATED, "rel-neg", head,
        {"release": rel, "extra": "x"},
    )
    r_extra = cp.record_release_evaluation(cmd_extra)
    assert r_extra.disposition is R.RuntimeDisposition.DENIED

    # 3. Wrong event type rejected
    cmd_et = _sign_cmd(
        priv, "human-1", R.ActorKind.HUMAN, ws, "c-et",
        R.EventType.POLICY_ACTIVATED, "rel-neg", head,
        {"release": rel},
    )
    r_et = cp.record_release_evaluation(cmd_et)
    assert r_et.disposition is R.RuntimeDisposition.DENIED

    # 4. Unsigned command rejected
    cmd_unsigned = R.Command(
        "c-unsig", ws, R.ActorIdentity("human-1", R.ActorKind.HUMAN, None),
        R.EventType.RELEASE_EVALUATED,
        R.FrozenMap.from_items((("release", rel),)),
        head, None, "rel-neg",
    )
    r_unsig = cp.record_release_evaluation(cmd_unsigned)
    assert r_unsig.disposition is R.RuntimeDisposition.DENIED

    # 5. Mismatched signer key_id rejected
    cmd_base_wk = R.Command(
        "c-wkey", ws, R.ActorIdentity("human-1", R.ActorKind.HUMAN, None),
        R.EventType.RELEASE_EVALUATED, R.FrozenMap.from_items((("release", rel),)),
        head, None, "rel-neg",
    )
    wk_sig = env["v_priv"].sign(R.command_signature_message(cmd_base_wk))
    cmd_wrong_key = replace(cmd_base_wk, actor_signature=R.SignatureBlock("ed25519", "verifier-1", "root", "c1", wk_sig))
    r_wkey = cp.record_release_evaluation(cmd_wrong_key)
    assert r_wkey.disposition is R.RuntimeDisposition.DENIED
    assert "key_id" in r_wkey.detail

    # 6. Non-HUMAN actors rejected (SYSTEM, VERIFIER, AGENT)
    for kind, aid, pkey in (
        (R.ActorKind.SYSTEM, "system", priv),
        (R.ActorKind.VERIFIER, "verifier-1", env["v_priv"]),
    ):
        cmd_nh = _sign_cmd(
            pkey, aid, kind, ws, f"c-nh-{kind.value}",
            R.EventType.RELEASE_EVALUATED, "rel-neg", head,
            {"release": rel},
        )
        r_nh = cp.record_release_evaluation(cmd_nh)
        assert r_nh.disposition is R.RuntimeDisposition.DENIED, kind
    snap = st.target_snapshot
    ex_id = S.ExecutionIdentity("/bin/echo", "/bin/echo", R.Digest("sha256:" + "e" * 64), "1.0", "sh", R.Digest("sha256:" + "e" * 64), snap.environment_digest, 1000, ())
    cmd_worker = replace(
        _sign_cmd(priv, "human-1", R.ActorKind.HUMAN, ws, "c-nh-WORKER", R.EventType.RELEASE_EVALUATED, "rel-neg", head, {"release": rel}),
        actor=R.ActorIdentity("worker-1", R.ActorKind.WORKER, ex_id),
    )
    assert cp.record_release_evaluation(cmd_worker).disposition is R.RuntimeDisposition.DENIED

    # 7. Invalid signature bytes rejected
    cmd_badsig = replace(
        _sign_cmd(
            priv, "human-1", R.ActorKind.HUMAN, ws, "c-badsig",
            R.EventType.RELEASE_EVALUATED, "rel-neg", head,
            {"release": rel},
        ),
        actor_signature=R.SignatureBlock("ed25519", "human-1", "root", "c1", b"\x00" * 64),
    )
    r_badsig = cp.record_release_evaluation(cmd_badsig)
    assert r_badsig.disposition is R.RuntimeDisposition.DENIED

    # 8. Invalid release object / mismatched release_id / mismatched aggregate_id rejected
    cmd_badrel = _sign_cmd(
        priv, "human-1", R.ActorKind.HUMAN, ws, "c-badrel",
        R.EventType.RELEASE_EVALUATED, "rel-neg", head,
        {"release": "not-a-release"},
    )
    assert cp.record_release_evaluation(cmd_badrel).disposition is R.RuntimeDisposition.DENIED

    cmd_bad_rid = _sign_cmd(
        priv, "human-1", R.ActorKind.HUMAN, ws, "c-bad-rid",
        R.EventType.RELEASE_EVALUATED, "rel-neg", head,
        {"release": rel, "release_id": "other-id"},
    )
    assert cp.record_release_evaluation(cmd_bad_rid).disposition is R.RuntimeDisposition.DENIED

    cmd_bad_agg = _sign_cmd(
        priv, "human-1", R.ActorKind.HUMAN, ws, "c-bad-agg",
        R.EventType.RELEASE_EVALUATED, "other-agg", head,
        {"release": rel},
    )
    assert cp.record_release_evaluation(cmd_bad_agg).disposition is R.RuntimeDisposition.DENIED

    # 9. Stale head rejected
    cmd_stale = _sign_cmd(
        priv, "human-1", R.ActorKind.HUMAN, ws, "c-stale",
        R.EventType.RELEASE_EVALUATED, "rel-neg", R.Digest("sha256:" + "a" * 64),
        {"release": rel},
    )
    r_stale = cp.record_release_evaluation(cmd_stale)
    assert r_stale.disposition is R.RuntimeDisposition.STALE_HEAD

    # 10. Public submit() for RELEASE_EVALUATED remains unchanged (still fails on timestamp mismatch)
    cmd_pub = _sign_cmd(
        priv, "human-1", R.ActorKind.HUMAN, ws, "c-pub-unchanged",
        R.EventType.RELEASE_EVALUATED, "rel-neg", head,
        {"release": rel, "release_id": "rel-neg", "evaluation": fake_eval},
    )
    with pytest.raises(ValueError, match="not derived from canonical state"):
        cp.submit(cmd_pub)


def test_e_run_7_records_blocked_and_not_evaluable_without_override(tmp_path: pathlib.Path) -> None:
    env = _setup_workspace_with_acceptance_snapshot(tmp_path, "er7_verdicts.sqlite")
    cp, store, ws, priv = env["cp"], env["store"], env["ws"], env["human_priv"]

    # BLOCKED verdict (disallowed target_environment)
    st1 = store._load_canonical_state(ws)
    rel_blocked = _sample_release_for_state(st1, "rel-blocked", env["asnap_id"], target_environment="unapproved-env")
    cmd_blocked = _sign_cmd(
        priv, "human-1", R.ActorKind.HUMAN, ws, "c-rel-blocked",
        R.EventType.RELEASE_EVALUATED, "rel-blocked", store.head(ws).hash,
        {"release": rel_blocked},
    )
    res_b = cp.record_release_evaluation(cmd_blocked)
    assert res_b.disposition is R.RuntimeDisposition.APPLIED, res_b.detail
    st_after_b = store._load_canonical_state(ws)
    ev_b = st_after_b.release_evaluations["rel-blocked"]
    assert ev_b.verdict is S.ReleaseVerdict.BLOCKED
    assert ev_b == S.evaluate_release(st1, rel_blocked, st1.active_policy, ev_b.evaluated_at)

    # NOT_EVALUABLE verdict (missing acceptance snapshot)
    rel_ne = replace(_sample_release_for_state(st_after_b, "rel-ne", env["asnap_id"]), acceptance_snapshot_id="missing-asnap")
    cmd_ne = _sign_cmd(
        priv, "human-1", R.ActorKind.HUMAN, ws, "c-rel-ne",
        R.EventType.RELEASE_EVALUATED, "rel-ne", store.head(ws).hash,
        {"release": rel_ne},
    )
    res_ne = cp.record_release_evaluation(cmd_ne)
    assert res_ne.disposition is R.RuntimeDisposition.APPLIED, res_ne.detail
    st_after_ne = store._load_canonical_state(ws)
    ev_ne = st_after_ne.release_evaluations["rel-ne"]
    assert ev_ne.verdict is S.ReleaseVerdict.NOT_EVALUABLE
    assert ev_ne == S.evaluate_release(st_after_b, rel_ne, st_after_b.active_policy, ev_ne.evaluated_at)

    # Replay digest matches live state
    st_rep = store.replay(ws)
    assert _state_digest(st_after_ne) == _state_digest(st_rep)


def test_e_run_7_rejects_when_no_active_policy(tmp_path: pathlib.Path) -> None:
    db = tmp_path / "er7_nopol.sqlite"
    store = R.SQLiteEventStore(db)
    priv = Ed25519PrivateKey.generate()
    pub = priv.public_key().public_bytes_raw()
    cp = R.SClassControlPlane(store, pinned_keys=(R.PinnedKey("root", pub, "human-1"),))
    cp.keys.add_root("root")
    cp.keys.register("human-1", "root", pub, 0, 2**63 - 1)
    ws = "ws-nopol"
    rel = H.sample_release("rel-nopol")
    cmd = _sign_cmd(
        priv, "human-1", R.ActorKind.HUMAN, ws, "c-nopol",
        R.EventType.RELEASE_EVALUATED, "rel-nopol", store.head(ws).hash,
        {"release": rel},
    )
    res = cp.record_release_evaluation(cmd)
    assert res.disposition is R.RuntimeDisposition.DENIED
    assert "policy" in res.detail
