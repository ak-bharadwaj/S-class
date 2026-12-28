"""Round-2 PR 6a behavioural survivor-kill tests (L14)."""
from __future__ import annotations

import dataclasses
import hashlib
import json
import os
import pathlib
import platform
import subprocess
import sys

import pytest

import sclass_runtime_v6_0_1 as R
import sclass_semantics_v6_0_1 as S
from sclass.lifecycle.authority import (
    AuthorityBundle,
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
    require_canonical_digest,
    scan_emitted_digests,
)
from sclass.lifecycle.collectors.raw import RawArtifactCorrupt, RawArtifactStore
from sclass.lifecycle.collectors.snapshot import (
    SnapshotError,
    _LOCKFILE_NAMES,
    _compute_env_digest,
    _compute_toolchain_digest,
    _git_output,
    _manifest_for_paths,
    bootstrap_workspace_snapshot,
    collect_worktree_snapshot,
    record_workspace_delta_snapshot,
)
from tests.block6.test_6a_authorization import _setup_auth_env
from tests.block6.test_6a_snapshot import _init_git_repo
from tests.e2e import helpers as H
from tests.helpers.block6_authority import make_ephemeral_keyring


def test_digests_round2() -> None:
    # Default field='digest'
    with pytest.raises(CanonicalDigestError, match=r"\Adigest: expected exact str"):
        require_canonical_digest(123)
    with pytest.raises(CanonicalDigestError, match=r"\Adigest: invalid canonical digest format"):
        require_canonical_digest("bad")
    with pytest.raises(CanonicalDigestError, match=r"\Adigest: zero digest is forbidden"):
        require_canonical_digest("sha256:" + "0" * 64)
    # Compact JSON separator check (no spaces after comma/colon)
    expected = "sha256:" + hashlib.sha256(b'{"a":1,"b":2}').hexdigest()
    assert digest_canonical_json({"b": 2, "a": 1}) == expected
    # Suffix _hash check (key does not contain 'digest', is not 'event_head_hash')
    assert scan_emitted_digests({"commit_hash": "bad"}) == ["commit_hash='bad'"]
    # List index formatting in scan_emitted_digests
    assert scan_emitted_digests([{"x_digest": "bad"}]) == ["[0].x_digest='bad'"]


def test_raw_round2(tmp_path: pathlib.Path) -> None:
    store = RawArtifactStore(tmp_path / "ev")
    data = b"idempotent-artifact"
    dig = store.store_bytes(data)
    target = store.artifact_path(dig)
    ino_before = os.stat(target).st_ino
    assert store.store_bytes(data) == dig
    assert os.stat(target).st_ino == ino_before  # early return kept same inode!
    # Error message specificity
    with pytest.raises(CanonicalDigestError, match="raw_artifact_digest"):
        store.artifact_path("not-a-digest")
    with pytest.raises(CanonicalDigestError, match="raw_artifact_digest"):
        store.load_bytes("not-a-digest")
    target.write_bytes(b"corrupt")
    with pytest.raises(RawArtifactCorrupt, match="raw artifact tampered"):
        store.load_bytes(dig)
    with pytest.raises(RawArtifactCorrupt, match="raw artifact tampered"):
        store.store_bytes(data)
    assert store.artifact_path(dig).name == dig.split(":", 1)[1]


def test_authority_round2(tmp_path: pathlib.Path) -> None:
    ring = make_ephemeral_keyring(extra_ids=("other-h",))
    store = R.TestSQLiteEventStore(str(tmp_path / "a2.sqlite"))
    cp = R.SClassControlPlane(store)
    ring.register_on(cp)
    pol = H.make_minimal_policy("policy-1", "pol-1")
    bundle = ring.make_bundle()
    # Frozen dataclass check
    with pytest.raises(dataclasses.FrozenInstanceError):
        bundle.actor_id = "tampered"  # type: ignore[misc]
    try:
        with pytest.raises(MissingAuthority, match="expected AuthorityBundle"):
            validate_authority_bundle(None)
        with pytest.raises(MissingAuthority, match="expected non-empty exact str"):
            validate_authority_bundle(dataclasses.replace(bundle, actor_id=""))
        with pytest.raises(MissingAuthority, match="expected str->str mapping"):
            validate_authority_bundle(dataclasses.replace(bundle, principal_directory="bad"))  # type: ignore[arg-type]
        with pytest.raises(MissingAuthority, match="invalid key"):
            validate_authority_bundle(dataclasses.replace(bundle, principal_directory={"": "h"}))
        with pytest.raises(MissingAuthority, match="invalid value"):
            validate_authority_bundle(dataclasses.replace(bundle, principal_directory={"h": ""}))
        with pytest.raises(MissingAuthority, match="expected mapping"):
            validate_authority_bundle(dataclasses.replace(bundle, verifier_profiles="bad"))  # type: ignore[arg-type]
        with pytest.raises(MissingAuthority, match="expected IndependenceProfile"):
            validate_authority_bundle(dataclasses.replace(bundle, verifier_profiles={"v1": "bad"}))  # type: ignore[dict-item]
        with pytest.raises(MissingAuthority, match="positive exact int"):
            validate_authority_bundle(dataclasses.replace(bundle, now_ns=0))
        with pytest.raises(MissingAuthority, match="positive exact int"):
            make_policy_approval(bundle, approval_id="ap", workspace_id="ws-1", policy=pol, ttl_ns=0)
        ap = make_policy_approval(bundle, approval_id="ap-ok", workspace_id="ws-1", policy=pol)
        assert ap.signature.algorithm == "ed25519"
        assert ap.signature.canonicalization_version == "c1"
        assert ap.signature.key_id == "human-1"
        assert ap.signature.trust_root == "root"

        # activate_policy checks
        with pytest.raises(MissingAuthority, match="not in principal_directory"):
            activate_policy(cp, "ws-1", dataclasses.replace(bundle, actor_id="ghost"), pol, command_id="c-g")
        with pytest.raises(MissingAuthority, match="does not match actor_id"):
            activate_policy(
                cp, "ws-1",
                dataclasses.replace(bundle, sign_command=lambda c: ring.sign_command_with(ring.extra_privs["other-h"], "other-h", c)),
                pol, command_id="c-m",
            )
        # record_approval without signature_verification is denied by runtime
        res = record_approval(
            cp, "ws-1", command_id="c-no-sv", actor_id="human-1",
            sign_command=bundle.sign_command,  # type: ignore[arg-type]
            approval_record=ap,
        )
        assert res.disposition is R.RuntimeDisposition.DENIED
        with pytest.raises(MissingAuthority, match="does not match actor_id"):
            record_approval(
                cp, "ws-1", command_id="c-mm", actor_id="human-1",
                sign_command=lambda c: ring.sign_command_with(ring.extra_privs["other-h"], "other-h", c),
                approval_record=ap,
            )
    finally:
        store.close()


def test_authorization_round2(tmp_path: pathlib.Path) -> None:
    ring, store, cp, ws, bundle, _, _ = _setup_auth_env(tmp_path)
    try:
        st = store._load_canonical_state(ws)
        t0 = S.UtcInstant(ring.now_ns - 1_000_000_000)
        t1 = S.UtcInstant(ring.now_ns + 60_000_000_000)
        with pytest.raises(AuthorizationCollectorError, match="expected non-empty exact str"):
            build_authorization_decision(
                st, decision_id="", work_node_id="n-1",
                request_content_digest=digest_bytes(b"r"), principal="human-1",
                worker_identity="worker-1", capability_attestation_digest=digest_bytes(b"c"),
                rationale="ok", issued_at=t0, expires_at=t1,
            )
        with pytest.raises(CanonicalDigestError, match="request_content_digest"):
            build_authorization_decision(
                st, decision_id="d", work_node_id="n-1",
                request_content_digest="bad", principal="human-1",
                worker_identity="worker-1", capability_attestation_digest=digest_bytes(b"c"),
                rationale="ok", issued_at=t0, expires_at=t1,
            )
        with pytest.raises(CanonicalDigestError, match="capability_attestation_digest"):
            build_authorization_decision(
                st, decision_id="d", work_node_id="n-1",
                request_content_digest=digest_bytes(b"r"), principal="human-1",
                worker_identity="worker-1", capability_attestation_digest="bad",
                rationale="ok", issued_at=t0, expires_at=t1,
            )
        dec = build_authorization_decision(
            st, decision_id="d-def", work_node_id="n-1",
            request_content_digest=digest_bytes(b"r"), principal="human-1",
            worker_identity="worker-1", capability_attestation_digest=digest_bytes(b"c"),
            rationale="ok", issued_at=t0, expires_at=t1,
        )
        assert dec.decision_basis == ("rule-canonical",)
        # Default execution_generation=1 matches explicit 1 after frontier exists
        assert submit_authorization(cp, ws, command_id="c-a2", actor_id="human-1", sign_command=bundle.sign_command, decision=dec).disposition is R.RuntimeDisposition.APPLIED  # type: ignore[arg-type]
        st_post = store._load_canonical_state(ws)
        d_def = build_authorization_decision(
            st_post, decision_id="d-1", work_node_id="n-1",
            request_content_digest=digest_bytes(b"r"), principal="human-1",
            worker_identity="worker-1", capability_attestation_digest=digest_bytes(b"c"),
            rationale="ok", issued_at=t0, expires_at=t1,
            governing_budget_lineage_id="lineage-1",
        )
        d_exp = build_authorization_decision(
            st_post, decision_id="d-1", work_node_id="n-1",
            request_content_digest=digest_bytes(b"r"), principal="human-1",
            worker_identity="worker-1", capability_attestation_digest=digest_bytes(b"c"),
            rationale="ok", issued_at=t0, expires_at=t1,
            execution_generation=1, governing_budget_lineage_id="lineage-1",
        )
        assert d_def.state_binding_digest == d_exp.state_binding_digest

        for bad_kw, pat in [
            ({"workspace_id": ""}, "workspace_id"),
            ({"command_id": ""}, "command_id"),
            ({"actor_id": ""}, "actor_id"),
        ]:
            kw = dict(workspace_id=ws, command_id="c", actor_id="human-1", sign_command=bundle.sign_command, decision=dec)
            kw.update(bad_kw)
            with pytest.raises(AuthorizationCollectorError, match=pat):
                submit_authorization(cp, **kw)  # type: ignore[arg-type]
    finally:
        store.close()


def test_snapshot_round2(tmp_path: pathlib.Path) -> None:
    repo = tmp_path / "repo"
    _init_git_repo(repo)
    now = S.UtcInstant(1_700_000_000_000_000_000)

    # Exact lockfile names check (every entry affects dependency_lock_digest)
    assert _LOCKFILE_NAMES == (
        "requirements.txt",
        "requirements-linux.txt",
        "requirements-audit.txt",
        "uv.lock",
        "poetry.lock",
        "package-lock.json",
    )

    # Exact env/toolchain/repo_id digest formulas
    expected_env = digest_canonical_json({
        "python": sys.version,
        "executable": sys.executable,
        "platform": platform.platform(),
        "machine": platform.machine(),
    })
    assert _compute_env_digest() == expected_env
    exe_dig = digest_bytes(pathlib.Path(sys.executable).resolve().read_bytes())
    git_ver = _git_output(pathlib.Path.cwd(), "--version").decode("utf-8", errors="replace").strip()
    assert _compute_toolchain_digest() == digest_canonical_json({"python_exe_digest": exe_dig, "git_version": git_ver})

    snap = collect_worktree_snapshot(repo, workspace_id="w", snapshot_id="s1", target_policy_version="p", created_at=now)
    head_sha = _git_output(repo, "rev-parse", "HEAD").decode("utf-8").strip()
    assert str(snap.repository_identity_digest) == digest_canonical_json({"head_sha": head_sha, "tracked_manifest": str(snap.workspace_state_digest)})

    # Error message specificity
    with pytest.raises(SnapshotError, match="expected non-empty exact str"):
        collect_worktree_snapshot(repo, workspace_id="", snapshot_id="s", target_policy_version="p", created_at=now)
    with pytest.raises(SnapshotError, match="expected Path or str"):
        collect_worktree_snapshot(999, workspace_id="w", snapshot_id="s", target_policy_version="p", created_at=now)  # type: ignore[arg-type]
    with pytest.raises(SnapshotError, match="expected UtcInstant"):
        collect_worktree_snapshot(repo, workspace_id="w", snapshot_id="s", target_policy_version="p", created_at="bad")  # type: ignore[arg-type]
    with pytest.raises(SnapshotError, match="git rev-parse"):
        _git_output(tmp_path, "rev-parse", "--show-toplevel")
    sub = repo / "sub"
    sub.mkdir()
    with pytest.raises(SnapshotError, match="must be git toplevel"):
        collect_worktree_snapshot(sub, workspace_id="w", snapshot_id="s", target_policy_version="p", created_at=now)

    # Direct _manifest_for_paths checks (empty rel, internal symlink, escape symlink, FIFO)
    assert _manifest_for_paths(repo, ["", "app.py"])[0][0] == "app.py"
    outside = tmp_path / "ext.txt"
    outside.write_text("x", encoding="utf-8")
    (repo / "out_l").symlink_to(outside)
    with pytest.raises(SnapshotError, match="symlink escape rejected"):
        _manifest_for_paths(repo, ["out_l"])
    with pytest.raises(SnapshotError, match="symlink escape rejected"):
        collect_worktree_snapshot(repo, workspace_id="w", snapshot_id="s", target_policy_version="p", created_at=now)
    (repo / "out_l").unlink()
    (repo / "in_l").symlink_to(repo / "app.py")
    with pytest.raises(SnapshotError, match="symlink entry rejected"):
        _manifest_for_paths(repo, ["in_l"])
    (repo / "in_l").unlink()
    fifo = repo / "p.fifo"
    os.mkfifo(fifo)
    with pytest.raises(SnapshotError, match="non-regular file rejected"):
        _manifest_for_paths(repo, ["p.fifo"])
    with pytest.raises(SnapshotError, match="non-regular file rejected"):
        collect_worktree_snapshot(repo, workspace_id="w", snapshot_id="s", target_policy_version="p", created_at=now)
    fifo.unlink()

    # Exact digest field validation labels
    with pytest.raises(SnapshotError, match="dependency_digests key"):
        collect_worktree_snapshot(repo, workspace_id="w", snapshot_id="s", target_policy_version="p", created_at=now, dependency_digests={"": digest_bytes(b"a")})
    with pytest.raises(CanonicalDigestError, match=r"dependency_digests\[k1\]"):
        collect_worktree_snapshot(repo, workspace_id="w", snapshot_id="s", target_policy_version="p", created_at=now, dependency_digests={"k1": "bad"})
    with pytest.raises(CanonicalDigestError, match="environment_digest"):
        collect_worktree_snapshot(repo, workspace_id="w", snapshot_id="s", target_policy_version="p", created_at=now, environment_digest="bad")
    with pytest.raises(CanonicalDigestError, match="toolchain_digest"):
        collect_worktree_snapshot(repo, workspace_id="w", snapshot_id="s", target_policy_version="p", created_at=now, toolchain_digest="bad")
    with pytest.raises(CanonicalDigestError, match="external_state_reference_digests"):
        collect_worktree_snapshot(repo, workspace_id="w", snapshot_id="s", target_policy_version="p", created_at=now, external_state_reference_digests=("bad",))

    # bootstrap / delta _require_str labels
    ring = make_ephemeral_keyring()
    store = R.TestSQLiteEventStore(str(tmp_path / "sr2.sqlite"))
    cp = R.SClassControlPlane(store)
    ring.register_on(cp)
    b = ring.make_bundle()
    delta = H.sample_verified_delta("d-1")
    try:
        for kw, pat in [({"workspace_id": ""}, "workspace_id"), ({"actor_id": ""}, "actor_id"), ({"command_id": ""}, "command_id")]:
            base = dict(workspace_id="w", snapshot=snap, actor_id="human-1", sign_command=b.sign_command, command_id="c")
            base.update(kw)
            with pytest.raises(SnapshotError, match=pat):
                bootstrap_workspace_snapshot(cp, **base)  # type: ignore[arg-type]
        for kw, pat in [({"workspace_id": ""}, "workspace_id"), ({"delta_id": ""}, "delta_id"), ({"actor_id": ""}, "actor_id"), ({"command_id": ""}, "command_id")]:
            base = dict(workspace_id="w", verified_delta=delta, delta_id="d", snapshot=snap, actor_id="human-1", sign_command=b.sign_command, command_id="c")
            base.update(kw)
            with pytest.raises(SnapshotError, match=pat):
                record_workspace_delta_snapshot(cp, **base)  # type: ignore[arg-type]
    finally:
        store.close()
