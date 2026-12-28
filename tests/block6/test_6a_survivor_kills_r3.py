"""Round-3 PR 6a behavioural survivor-kill tests (L14)."""
from __future__ import annotations

import os
import pathlib
import subprocess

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
from sclass.lifecycle.collectors.digests import scan_emitted_digests
from sclass.lifecycle.collectors.raw import RawArtifactCorrupt, RawArtifactStore
from sclass.lifecycle.collectors.snapshot import (
    SnapshotError,
    _manifest_for_paths,
    collect_worktree_snapshot,
)
from tests.block6.test_6a_snapshot import _init_git_repo
from tests.e2e import helpers as H
from tests.helpers.block6_authority import make_ephemeral_keyring


def test_authority_round3(tmp_path: pathlib.Path) -> None:
    ring = make_ephemeral_keyring(extra_ids=("other-h",))
    store = R.TestSQLiteEventStore(str(tmp_path / "a3.sqlite"))
    cp = R.SClassControlPlane(store)
    ring.register_on(cp)
    pol = H.make_minimal_policy("policy-1", "pol-1")
    bundle = ring.make_bundle()
    from dataclasses import replace

    try:
        # Kills now_ns <= 0 -> <= 1 and ttl_ns <= 0 -> <= 1
        validate_authority_bundle(replace(bundle, now_ns=1))
        ap_1 = make_policy_approval(bundle, approval_id="ap-1ns", workspace_id="ws-1", policy=pol, ttl_ns=1)
        assert ap_1.expires_at.epoch_ns - ap_1.issued_at.epoch_ns == 10_000_000_001

        # Kills unsigned SignatureBlock algorithm/version str_empty
        seen = {}
        def _capture_sign(unsigned: S.ApprovalRecord) -> S.SignatureBlock:
            seen["alg"] = unsigned.signature.algorithm
            seen["ver"] = unsigned.signature.canonicalization_version
            return ring.sign_approval_with(ring.human_priv, "human-1", unsigned)
        make_policy_approval(replace(bundle, sign_approval=_capture_sign), approval_id="ap-cap", workspace_id="ws-1", policy=pol)
        assert seen == {"alg": "ed25519", "ver": "c1"}

        # Kills error message str_empty mutations
        with pytest.raises(MissingAuthority, match=r"invalid value .+ for key"):
            validate_authority_bundle(replace(bundle, principal_directory={"human-1": " "}))
        with pytest.raises(MissingAuthority, match=r"actor_id .+ not in principal_directory"):
            activate_policy(cp, "ws-1", replace(bundle, actor_id="ghost"), pol, command_id="c-g")
        with pytest.raises(MissingAuthority, match=r"signer key_id .+ does not match actor_id"):
            activate_policy(
                cp, "ws-1",
                replace(bundle, sign_command=lambda c: ring.sign_command_with(ring.extra_privs["other-h"], "other-h", c)),
                pol, command_id="c-m",
            )
        with pytest.raises(MissingAuthority, match=r"signer key_id .+ does not match actor_id"):
            record_approval(
                cp, "ws-1", command_id="c-mm", actor_id="human-1",
                sign_command=lambda c: ring.sign_command_with(ring.extra_privs["other-h"], "other-h", c),
                approval_record=ap_1,
            )
        # Kills if signature_verification is not None -> if True (passing None raises/fails schema)
        res_no_sv = record_approval(
            cp, "ws-1", command_id="c-nosv", actor_id="human-1",
            sign_command=bundle.sign_command,  # type: ignore[arg-type]
            approval_record=ap_1,
            signature_verification=None,
        )
        assert res_no_sv.disposition is R.RuntimeDisposition.DENIED
    finally:
        store.close()


def test_digests_empty_key_round3() -> None:
    assert scan_emitted_digests({"": "bad"}) == []


def test_raw_round3(tmp_path: pathlib.Path) -> None:
    store = RawArtifactStore(tmp_path / "ev3")
    data = b"raw-r3"
    dig = store.store_bytes(data)
    target = store.artifact_path(dig)
    target.write_bytes(b"bad")
    with pytest.raises(RawArtifactCorrupt, match=r"raw artifact tampered: expected sha256:.+, got sha256:"):
        store.load_bytes(dig)
    sym_target = store.root / ("a" * 64)
    sym_target.symlink_to(target)
    with pytest.raises(RawArtifactCorrupt, match=r"symlink rejected at raw artifact path"):
        store.artifact_path("sha256:" + "a" * 64)


def test_snapshot_round3(tmp_path: pathlib.Path) -> None:
    repo = tmp_path / "repo"
    _init_git_repo(repo)
    now = S.UtcInstant(1_700_000_000_000_000_000)

    # Kill directory -> S_ISREG mutant WITHOUT blocking on FIFO
    sub = repo / "sub"
    sub.mkdir()
    with pytest.raises(SnapshotError, match=r"non-regular file rejected: sub \(mode=0o[0-7]+\)$"):
        _manifest_for_paths(repo, ["sub"])

    # Kill git error message literal mutations
    with pytest.raises(SnapshotError, match=r"git rev-parse --show-toplevel failed \(rc=\d+\): .+"):
        collect_worktree_snapshot(tmp_path, workspace_id="w", snapshot_id="s", target_policy_version="p", created_at=now)
    with pytest.raises(SnapshotError, match=r"worktree must be git toplevel \(.+\), got .+"):
        collect_worktree_snapshot(sub, workspace_id="w", snapshot_id="s", target_policy_version="p", created_at=now)

    # Kill resolve(strict=False) -> True with DANGLING symlink escaping repo
    dangling = repo / "dangling_out"
    dangling.symlink_to(tmp_path / "does_not_exist_outside")
    with pytest.raises(SnapshotError, match=r"symlink escape rejected: dangling_out -> "):
        _manifest_for_paths(repo, ["dangling_out"])
    with pytest.raises(SnapshotError, match=r"symlink escape rejected: dangling_out -> "):
        collect_worktree_snapshot(repo, workspace_id="w", snapshot_id="s", target_policy_version="p", created_at=now)
    dangling.unlink()

    # Kill followlinks=False -> True with self-referential dir symlink (would raise or loop)
    loop_dir = repo / "loop_dir"
    loop_dir.symlink_to(repo)
    with pytest.raises(SnapshotError, match=r"symlink entry rejected"):
        collect_worktree_snapshot(repo, workspace_id="w", snapshot_id="s", target_policy_version="p", created_at=now)
    loop_dir.unlink()

    # Kill .git skip mutations: put a FIFO inside .git (must be ignored) and a FIFO in sub/ (must be caught)
    git_fifo = repo / ".git" / "ignored.fifo"
    os.mkfifo(git_fifo)
    snap = collect_worktree_snapshot(repo, workspace_id="w", snapshot_id="s", target_policy_version="p", created_at=now)
    assert snap.snapshot_id == "s"
    git_fifo.unlink()

    sub_fifo = sub / "caught.fifo"
    os.mkfifo(sub_fifo)
    with pytest.raises(SnapshotError, match=r"non-regular file rejected: sub/caught\.fifo \(mode=0o[0-7]+\)$"):
        collect_worktree_snapshot(repo, workspace_id="w", snapshot_id="s", target_policy_version="p", created_at=now)
    sub_fifo.unlink()
