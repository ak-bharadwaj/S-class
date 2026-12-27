"""PR 6a behavioural survivor-kill tests (L14) covering every killable branch/message."""
from __future__ import annotations

import hashlib
import json
import os
import pathlib
import subprocess
from dataclasses import replace

import pytest

import sclass_runtime_v6_0_1 as R
import sclass_semantics_v6_0_1 as S
from sclass.lifecycle.authority import (
    MissingAuthority,
    activate_policy,
    make_policy_approval,
    record_approval,
    validate_authority_bundle,
)
from sclass.lifecycle.collectors.authorization import (
    AuthorizationCollectorError,
    build_authorization_decision,
    submit_authorization,
)
from sclass.lifecycle.collectors.digests import (
    CanonicalDigestError,
    digest_bytes,
    digest_canonical_json,
    digest_text_lf,
    is_canonical_digest,
    require_canonical_digest,
    scan_emitted_digests,
)
from sclass.lifecycle.collectors.raw import (
    RawArtifactCorrupt,
    RawArtifactError,
    RawArtifactMissing,
    RawArtifactStore,
)
from sclass.lifecycle.collectors.snapshot import (
    SnapshotError,
    bootstrap_workspace_snapshot,
    collect_worktree_snapshot,
    record_workspace_delta_snapshot,
    verify_snapshot_freshness,
)
from tests.block6.test_6a_authorization import _setup_auth_env
from tests.block6.test_6a_snapshot import _init_git_repo
from tests.e2e import helpers as H
from tests.helpers.block6_authority import make_ephemeral_keyring


def test_digests_survivor_kills() -> None:
    # Kills int_inc 7 -> 8 on value[7:].strip("0")
    first_nonzero = "sha256:1" + "0" * 63
    assert is_canonical_digest(first_nonzero) is True
    assert require_canonical_digest(first_nonzero, field="f_tok") == first_nonzero

    # Kills ensure_ascii=True -> False
    assert digest_canonical_json({"k": "\u00e9"}) == "sha256:" + hashlib.sha256(b'{"k":"\\u00e9"}').hexdigest()

    # Kills str_empty on field labels, regex, prefix, scan key matching
    with pytest.raises(CanonicalDigestError, match="custom_f"):
        require_canonical_digest(123, field="custom_f")
    with pytest.raises(CanonicalDigestError, match="custom_f"):
        require_canonical_digest("bad", field="custom_f")
    with pytest.raises(CanonicalDigestError, match="custom_f"):
        require_canonical_digest("sha256:" + "0" * 64, field="custom_f")
    with pytest.raises(CanonicalDigestError, match="exact bytes"):
        digest_bytes("not-bytes")
    with pytest.raises(CanonicalDigestError, match="exact str"):
        digest_text_lf(b"not-str")
    assert digest_text_lf("a\r\nb") == "sha256:" + hashlib.sha256(b"a\nb").hexdigest()
    assert scan_emitted_digests({"my_hash": "bad"}) == ["my_hash='bad'"]
    assert scan_emitted_digests({"event_head_hash": "bad"}) == ["event_head_hash='bad'"]
    assert scan_emitted_digests({"x_digest": "bad"}) == ["x_digest='bad'"]
    assert scan_emitted_digests({"items": {"y_digest": "bad"}}) == ["items.y_digest='bad'"]


def test_raw_store_survivor_kills(tmp_path: pathlib.Path) -> None:
    # Nested creation (parents=True) and existing dir (exist_ok=True)
    nested = tmp_path / "a" / "b" / "evidence"
    store = RawArtifactStore(nested)
    store_again = RawArtifactStore(str(nested))
    assert store.root == store_again.root

    with pytest.raises(RawArtifactError, match="root"):
        RawArtifactStore(42)  # type: ignore[arg-type]
    with pytest.raises(RawArtifactError, match="non-empty"):
        RawArtifactStore("  ")
    with pytest.raises(RawArtifactError, match="exact bytes"):
        store.store_bytes(b"x" and bytearray(b"x"))

    data = b"payload-raw-1"
    dig = store.store_bytes(data)
    assert dig.startswith("sha256:")
    assert store.artifact_path(dig).name == dig.split(":", 1)[1]
    assert store.store_bytes(data) == dig
    with pytest.raises(RawArtifactMissing, match="missing"):
        store.load_bytes(digest_bytes(b"absent"))
    assert store.has_valid("not-a-digest") is False


def test_authority_survivor_kills(tmp_path: pathlib.Path) -> None:
    ring = make_ephemeral_keyring(extra_ids=("other-h",))
    store = R.TestSQLiteEventStore(str(tmp_path / "auth.sqlite"))
    cp = R.SClassControlPlane(store)
    ring.register_on(cp)
    pol = H.make_minimal_policy("policy-1", "pol-1")
    bundle = ring.make_bundle()
    try:
        # validate_authority_bundle field-level exact matches
        for kw, pat in [
            ({"actor_id": ""}, "actor_id"),
            ({"actor_id": "   "}, "actor_id"),
            ({"actor_id": 123}, "actor_id"),
            ({"trust_root": ""}, "trust_root"),
            ({"trusted_keys_path": ""}, "trusted_keys_path"),
            ({"pinned_keys": "not-tuple"}, "pinned_keys"),
            ({"principal_directory": None}, "principal_directory"),
            ({"principal_directory": {"human-1": ""}}, "principal_directory"),
            ({"principal_directory": {"": "human"}}, "principal_directory"),
            ({"principal_authority_ids": None}, "principal_authority_ids"),
            ({"principal_authority_ids": {"human-1": "  "}}, "principal_authority_ids"),
            ({"verifier_profiles": None}, "verifier_profiles"),
            ({"verifier_profiles": {"  ": S.IndependenceProfile(S.IndependenceLevel.NONE, S.IndependenceLevel.NONE, S.IndependenceLevel.NONE, S.IndependenceLevel.NONE, S.IndependenceLevel.NONE)}}, "verifier_profiles"),
            ({"verifier_profiles": {"v1": "bad"}}, "verifier_profiles"),
            ({"sign_command": "not-callable"}, "sign_command"),
            ({"sign_approval": None}, "sign_approval"),
            ({"now_ns": 0}, "now_ns"),
            ({"now_ns": -1}, "now_ns"),
        ]:
            with pytest.raises(MissingAuthority, match=pat):
                validate_authority_bundle(replace(bundle, **kw))

        # verifier_profiles deterministic sorting by key (kills key=lambda kv: kv[0] -> kv[1])
        ind_a = S.IndependenceProfile(S.IndependenceLevel.NONE, S.IndependenceLevel.NONE, S.IndependenceLevel.NONE, S.IndependenceLevel.NONE, S.IndependenceLevel.NONE)
        ind_b = S.IndependenceProfile(S.IndependenceLevel.WEAK, S.IndependenceLevel.NONE, S.IndependenceLevel.NONE, S.IndependenceLevel.NONE, S.IndependenceLevel.NONE)
        _, _, _, _, _, vprof, _, _, _ = validate_authority_bundle(replace(bundle, verifier_profiles={"z": ind_a, "a": ind_b}))
        assert [k for k, _ in vprof.items()] == ["a", "z"]

        # make_policy_approval exact defaults and invalid inputs
        ap = make_policy_approval(bundle, approval_id="ap-d", workspace_id="ws-1", policy=pol)
        assert ap.expires_at.epoch_ns - ap.issued_at.epoch_ns == 610_000_000_000
        assert ap.issued_at.epoch_ns == ring.now_ns - 10_000_000_000
        assert ap.principal_role == "sec-admin"
        assert ap.signature.canonicalization_version == "c1"
        assert ap.signature.algorithm == "ed25519"
        for kw, pat in [
            ({"approval_id": "  "}, "approval_id"),
            ({"workspace_id": ""}, "workspace_id"),
            ({"principal_role": ""}, "principal_role"),
            ({"ttl_ns": 0}, "ttl_ns"),
            ({"ttl_ns": True}, "ttl_ns"),
        ]:
            with pytest.raises(MissingAuthority, match=pat):
                make_policy_approval(bundle, **{**{"approval_id": "ap", "workspace_id": "ws-1", "policy": pol}, **kw})
        with pytest.raises(MissingAuthority, match="sign_approval"):
            make_policy_approval(replace(bundle, sign_approval=lambda _r: None), approval_id="ap", workspace_id="ws-1", policy=pol)  # type: ignore[arg-type]

        # activate_policy invalid args & explicit activation_approvals
        with pytest.raises(MissingAuthority, match="workspace_id"):
            activate_policy(cp, "", bundle, pol, command_id="c1")
        with pytest.raises(MissingAuthority, match="command_id"):
            activate_policy(cp, "ws-1", bundle, pol, command_id="")
        with pytest.raises(MissingAuthority, match="policy"):
            activate_policy(cp, "ws-1", bundle, "not-pol", command_id="c1")  # type: ignore[arg-type]
        res = activate_policy(cp, "ws-1", bundle, pol, command_id="c-pol-explicit", activation_approvals=(ap,))
        assert res.disposition is R.RuntimeDisposition.APPLIED

        # record_approval invalid args
        with pytest.raises(MissingAuthority, match="workspace_id"):
            record_approval(cp, "", command_id="c", actor_id="human-1", sign_command=bundle.sign_command, approval_record=ap)  # type: ignore[arg-type]
        with pytest.raises(MissingAuthority, match="command_id"):
            record_approval(cp, "ws-1", command_id="", actor_id="human-1", sign_command=bundle.sign_command, approval_record=ap)  # type: ignore[arg-type]
        with pytest.raises(MissingAuthority, match="actor_id"):
            record_approval(cp, "ws-1", command_id="c", actor_id="", sign_command=bundle.sign_command, approval_record=ap)  # type: ignore[arg-type]
        with pytest.raises(MissingAuthority, match="sign_command"):
            record_approval(cp, "ws-1", command_id="c", actor_id="human-1", sign_command="nope", approval_record=ap)  # type: ignore[arg-type]
        with pytest.raises(MissingAuthority, match="approval_record"):
            record_approval(cp, "ws-1", command_id="c", actor_id="human-1", sign_command=bundle.sign_command, approval_record="nope")  # type: ignore[arg-type]
        with pytest.raises(MissingAuthority, match="empty"):
            record_approval(cp, "ws-1", command_id="c", actor_id="human-1", sign_command=lambda _c: R.SignatureBlock("ed25519", "human-1", "root", "c1", b""), approval_record=ap)
        with pytest.raises(MissingAuthority, match="does not match"):
            record_approval(cp, "ws-1", command_id="c", actor_id="human-1", sign_command=lambda c: ring.sign_command_with(ring.extra_privs["other-h"], "other-h", c), approval_record=ap)
    finally:
        store.close()


def test_authorization_survivor_kills(tmp_path: pathlib.Path) -> None:
    ring, store, cp, ws, bundle, _, _ = _setup_auth_env(tmp_path)
    try:
        st = store._load_canonical_state(ws)
        t0 = S.UtcInstant(ring.now_ns - 1_000_000_000)
        t1 = S.UtcInstant(ring.now_ns + 60_000_000_000)
        req_d = digest_bytes(b"r")
        cap_d = digest_bytes(b"c")
        base_kw = dict(
            decision_id="d1", work_node_id="n-1", request_content_digest=req_d,
            principal="human-1", worker_identity="worker-1", capability_attestation_digest=cap_d,
            rationale="ok", issued_at=t0, expires_at=t1,
        )
        with pytest.raises(AuthorizationCollectorError, match="state"):
            build_authorization_decision("not-state", **base_kw)  # type: ignore[arg-type]
        for k, pat in [
            ("decision_id", "decision_id"),
            ("work_node_id", "work_node_id"),
            ("principal", "principal"),
            ("worker_identity", "worker_identity"),
            ("rationale", "rationale"),
        ]:
            with pytest.raises(AuthorizationCollectorError, match=pat):
                build_authorization_decision(st, **{**base_kw, k: "  "})
        with pytest.raises(AuthorizationCollectorError, match="complete canonical state"):
            build_authorization_decision(replace(st, active_policy=None), **base_kw)
        with pytest.raises(AuthorizationCollectorError, match="complete canonical state"):
            build_authorization_decision(replace(st, target_snapshot=None), **base_kw)
        with pytest.raises(AuthorizationCollectorError, match="workspace_snapshot_id"):
            build_authorization_decision(replace(st, workspace_snapshot_id=""), **base_kw)
        with pytest.raises(AuthorizationCollectorError, match="unknown work_node_id"):
            build_authorization_decision(st, **{**base_kw, "work_node_id": "missing-node"})

        dec = build_authorization_decision(st, **base_kw)
        # submit_authorization checks
        with pytest.raises(AuthorizationCollectorError, match="governing_budget_lineage"):
            submit_authorization(cp, ws, command_id="c1", actor_id="human-1", sign_command=bundle.sign_command, decision=dec, governing_budget_lineage="bad")  # type: ignore[arg-type]
        with pytest.raises(AuthorizationCollectorError, match="sign_command"):
            submit_authorization(cp, ws, command_id="c1", actor_id="human-1", sign_command=None, decision=dec)  # type: ignore[arg-type]
        with pytest.raises(AuthorizationCollectorError, match="decision"):
            submit_authorization(cp, ws, command_id="c1", actor_id="human-1", sign_command=bundle.sign_command, decision="bad")  # type: ignore[arg-type]
        # Positive submit populates causal_frontier so execution_generation=1 vs 2 changes binding digest!
        assert submit_authorization(cp, ws, command_id="c-auth-gen", actor_id="human-1", sign_command=bundle.sign_command, decision=dec).disposition is R.RuntimeDisposition.APPLIED  # type: ignore[arg-type]
        st_post = store._load_canonical_state(ws)
        d_g1 = build_authorization_decision(st_post, **{**base_kw, "decision_id": "dg1"}, execution_generation=1, governing_budget_lineage_id="lineage-1")
        d_g2 = build_authorization_decision(st_post, **{**base_kw, "decision_id": "dg2"}, execution_generation=2, governing_budget_lineage_id="lineage-1")
        assert d_g1.state_binding_digest != d_g2.state_binding_digest
        assert d_g1.state_binding_digest == S.state_binding_digest(S.canonical_current_state_binding(st_post, 1, "lineage-1"))
    finally:
        store.close()


def test_snapshot_survivor_kills(tmp_path: pathlib.Path) -> None:
    repo = tmp_path / "repo"
    _init_git_repo(repo)
    now = S.UtcInstant(1_700_000_000_000_000_000)

    # Field validation & repo checks
    with pytest.raises(SnapshotError, match="workspace_id"):
        collect_worktree_snapshot(repo, workspace_id="  ", snapshot_id="s", target_policy_version="p", created_at=now)
    with pytest.raises(SnapshotError, match="snapshot_id"):
        collect_worktree_snapshot(repo, workspace_id="w", snapshot_id="", target_policy_version="p", created_at=now)
    with pytest.raises(SnapshotError, match="target_policy_version"):
        collect_worktree_snapshot(repo, workspace_id="w", snapshot_id="s", target_policy_version="", created_at=now)
    with pytest.raises(SnapshotError, match="does not exist"):
        collect_worktree_snapshot(tmp_path / "nope", workspace_id="w", snapshot_id="s", target_policy_version="p", created_at=now)

    non_git = tmp_path / "nongit"
    non_git.mkdir()
    with pytest.raises(SnapshotError, match="git"):
        collect_worktree_snapshot(non_git, workspace_id="w", snapshot_id="s", target_policy_version="p", created_at=now)

    sub = repo / "sub"
    sub.mkdir()
    (sub / "a.txt").write_text("hi", encoding="utf-8")
    with pytest.raises(SnapshotError, match="toplevel"):
        collect_worktree_snapshot(sub, workspace_id="w", snapshot_id="s", target_policy_version="p", created_at=now)

    # Internal symlink rejected
    (repo / "in_link").symlink_to(repo / "app.py")
    with pytest.raises(SnapshotError, match="symlink entry rejected"):
        collect_worktree_snapshot(repo, workspace_id="w", snapshot_id="s", target_policy_version="p", created_at=now)
    (repo / "in_link").unlink()

    # dependency_digests, external refs, injected env/toolchain digests
    dep_dig = digest_bytes(b"dep-1")
    ext_dig = digest_bytes(b"ext-1")
    env_dig = digest_bytes(b"env-1")
    tc_dig = digest_bytes(b"tc-1")
    snap = collect_worktree_snapshot(
        repo, workspace_id="w", snapshot_id="s1", target_policy_version="p", created_at=now,
        dependency_digests={"pkg-a": dep_dig},
        environment_digest=env_dig,
        toolchain_digest=tc_dig,
        external_state_reference_digests=(ext_dig,),
    )
    assert snap.dependency_digests.get("pkg-a") == dep_dig
    assert str(snap.environment_digest) == env_dig
    assert str(snap.toolchain_digest) == tc_dig
    assert tuple(str(x) for x in snap.external_state_reference_digests) == (ext_dig,)
    with pytest.raises(SnapshotError, match="dependency_digests"):
        collect_worktree_snapshot(repo, workspace_id="w", snapshot_id="s1", target_policy_version="p", created_at=now, dependency_digests="bad")  # type: ignore[arg-type]

    # Tracked file deleted on disk fails closed
    (repo / "app.py").unlink()
    with pytest.raises(SnapshotError, match="missing from worktree"):
        collect_worktree_snapshot(repo, workspace_id="w", snapshot_id="s1", target_policy_version="p", created_at=now)
    subprocess.run(["git", "checkout", "--", "app.py"], cwd=str(repo), check=True)

    # verify_snapshot_freshness wrong type
    with pytest.raises(SnapshotError, match="TargetSnapshot"):
        verify_snapshot_freshness(repo, "not-snap")  # type: ignore[arg-type]

    # bootstrap & delta invalid arg checks
    ring = make_ephemeral_keyring()
    store = R.TestSQLiteEventStore(str(tmp_path / "snap.sqlite"))
    cp = R.SClassControlPlane(store)
    ring.register_on(cp)
    b = ring.make_bundle()
    delta = H.sample_verified_delta("d-1")
    try:
        with pytest.raises(SnapshotError, match="TargetSnapshot"):
            bootstrap_workspace_snapshot(cp, "w", "bad", actor_id="human-1", sign_command=b.sign_command, command_id="c")  # type: ignore[arg-type]
        with pytest.raises(SnapshotError, match="callable"):
            bootstrap_workspace_snapshot(cp, "w", snap, actor_id="human-1", sign_command="bad", command_id="c")  # type: ignore[arg-type]
        with pytest.raises(SnapshotError, match="TargetSnapshot"):
            record_workspace_delta_snapshot(cp, "w", delta, "d-1", "bad", actor_id="human-1", sign_command=b.sign_command, command_id="c")  # type: ignore[arg-type]
        with pytest.raises(SnapshotError, match="VerifiedWorkspaceDelta"):
            record_workspace_delta_snapshot(cp, "w", "bad", "d-1", snap, actor_id="human-1", sign_command=b.sign_command, command_id="c")  # type: ignore[arg-type]
        with pytest.raises(SnapshotError, match="callable"):
            record_workspace_delta_snapshot(cp, "w", delta, "d-1", snap, actor_id="human-1", sign_command="bad", command_id="c")  # type: ignore[arg-type]
    finally:
        store.close()

