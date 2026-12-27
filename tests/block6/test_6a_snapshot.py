"""PR 6a-2 tests: deterministic git worktree snapshotter and TD-32 provenance."""
from __future__ import annotations

import os
import pathlib
import subprocess
from dataclasses import replace

import pytest

import sclass_runtime_v6_0_1 as R
import sclass_semantics_v6_0_1 as S
from sclass.guidance.provenance import resolve_state_binding_provenance
from sclass.lifecycle.authority import activate_policy
from sclass.lifecycle.collectors.snapshot import (
    SnapshotError,
    SnapshotTamperError,
    bootstrap_workspace_snapshot,
    collect_worktree_snapshot,
    record_workspace_delta_snapshot,
    verify_snapshot_freshness,
)
from tests.e2e import helpers as H
from tests.helpers.block6_authority import make_ephemeral_keyring


def _init_git_repo(repo: pathlib.Path) -> None:
    repo.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init"], cwd=str(repo), check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=str(repo), check=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=str(repo), check=True)
    (repo / "app.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
    (repo / "requirements.txt").write_text("pytest==9.0.0\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=str(repo), check=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=str(repo), check=True, capture_output=True)


def test_snapshot_deterministic_real_git_worktree(tmp_path: pathlib.Path) -> None:
    repo = tmp_path / "repo"
    _init_git_repo(repo)
    now = S.UtcInstant(1_700_000_000_000_000_000)
    s1 = collect_worktree_snapshot(repo, workspace_id="ws-1", snapshot_id="snap-1", target_policy_version="pol-1", created_at=now)
    s2 = collect_worktree_snapshot(repo, workspace_id="ws-1", snapshot_id="snap-1", target_policy_version="pol-1", created_at=now)
    assert S.target_snapshot_digest(s1) == S.target_snapshot_digest(s2)
    assert s1.dependency_lock_digest is not None
    verify_snapshot_freshness(repo, s1)


def test_snapshot_tampered_byte_and_added_file_stale(tmp_path: pathlib.Path) -> None:
    repo = tmp_path / "repo"
    _init_git_repo(repo)
    now = S.UtcInstant(1_700_000_000_000_000_000)
    snap = collect_worktree_snapshot(repo, workspace_id="ws-1", snapshot_id="snap-1", target_policy_version="pol-1", created_at=now)
    # 1-byte edit in tracked file
    (repo / "app.py").write_text("def add(a, b):\n    return a - b\n", encoding="utf-8")
    with pytest.raises(SnapshotTamperError, match="STALE"):
        verify_snapshot_freshness(repo, snap)
    # Restore tracked file, then add untracked file
    (repo / "app.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
    verify_snapshot_freshness(repo, snap)
    (repo / "extra.py").write_text("x = 1\n", encoding="utf-8")
    with pytest.raises(SnapshotTamperError, match="STALE"):
        verify_snapshot_freshness(repo, snap)


def test_snapshot_symlink_escape_and_non_regular_file_rejected(tmp_path: pathlib.Path) -> None:
    repo = tmp_path / "repo"
    _init_git_repo(repo)
    outside = tmp_path / "secret.txt"
    outside.write_text("nope", encoding="utf-8")
    (repo / "escape_link").symlink_to(outside)
    now = S.UtcInstant(1_700_000_000_000_000_000)
    with pytest.raises(SnapshotError, match="symlink escape"):
        collect_worktree_snapshot(repo, workspace_id="ws-1", snapshot_id="snap-1", target_policy_version="pol-1", created_at=now)
    (repo / "escape_link").unlink()

    fifo = repo / "pipe.fifo"
    os.mkfifo(fifo)
    with pytest.raises(SnapshotError, match="non-regular"):
        collect_worktree_snapshot(repo, workspace_id="ws-1", snapshot_id="snap-1", target_policy_version="pol-1", created_at=now)
    fifo.unlink()

    # Invalid input types
    with pytest.raises(SnapshotError):
        collect_worktree_snapshot(123, workspace_id="ws-1", snapshot_id="s", target_policy_version="p", created_at=now)  # type: ignore[arg-type]
    with pytest.raises(SnapshotError):
        collect_worktree_snapshot(repo, workspace_id="ws-1", snapshot_id="s", target_policy_version="p", created_at="bad")  # type: ignore[arg-type]


def test_snapshot_absent_stays_blocked_and_bootstrap_sets_id(tmp_path: pathlib.Path) -> None:
    repo = tmp_path / "repo"
    _init_git_repo(repo)
    ring = make_ephemeral_keyring()
    store = R.TestSQLiteEventStore(str(tmp_path / "sclass.sqlite"))
    cp = R.SClassControlPlane(store)
    ring.register_on(cp)
    ws = "ws-td32"
    try:
        bundle = ring.make_bundle()
        pol = H.make_minimal_policy("policy-1", "pol-1")
        assert activate_policy(cp, ws, bundle, pol, command_id="c-pol").disposition is R.RuntimeDisposition.APPLIED
        st_absent = store._load_canonical_state(ws)
        prov_blocked = resolve_state_binding_provenance(st_absent)
        assert prov_blocked.status == "BLOCKED"
        assert "target_snapshot_digest" in prov_blocked.missing_fields

        now = S.UtcInstant(ring.now_ns)
        snap = collect_worktree_snapshot(repo, workspace_id=ws, snapshot_id="snap-boot-1", target_policy_version="pol-1", created_at=now)
        res = bootstrap_workspace_snapshot(
            cp, ws, snap, actor_id="human-1",
            sign_command=bundle.sign_command,  # type: ignore[arg-type]
            command_id="c-boot-snap",
        )
        assert res.disposition is R.RuntimeDisposition.APPLIED
        st_boot = store._load_canonical_state(ws)
        assert st_boot.workspace_snapshot_id == "snap-boot-1"
        assert S.target_snapshot_digest(st_boot.target_snapshot) == S.target_snapshot_digest(snap)

        # Delta snapshot updates target_snapshot while workspace_snapshot_id stays at bootstrap id (Ruling 2 / KF-0)
        snap2 = replace(snap, snapshot_id="snap-delta-2")
        delta = H.sample_verified_delta("delta-1")
        dres = record_workspace_delta_snapshot(
            cp, ws, delta, "delta-1", snap2, actor_id="human-1",
            sign_command=bundle.sign_command,  # type: ignore[arg-type]
            command_id="c-delta-snap",
        )
        assert dres.disposition is R.RuntimeDisposition.APPLIED
        st_delta = store._load_canonical_state(ws)
        assert st_delta.workspace_snapshot_id == "snap-boot-1"
        assert st_delta.target_snapshot.snapshot_id == "snap-delta-2"
    finally:
        store.close()
