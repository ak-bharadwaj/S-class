"""Deterministic read-only git worktree snapshotter (6a-2 / TD-32 / Ruling 2).

Kernel design note (CL Ruling 2 / KF-0):
- ``VERIFIED_WORKSPACE_DELTA_RECORDED`` updates ``target_snapshot`` and ``target_snapshots``,
  NOT ``workspace_snapshot_id`` (``10-CONFORMANCE/sclass_semantics_v6_0_1.py:3728-3731``).
- Only ``EventType.WORKSPACE_ROLLED_BACK`` updates ``workspace_snapshot_id`` from its
  genesis empty string (``L3854-3859``, ``L4145``).
- Therefore:
  1. ``bootstrap_workspace_snapshot`` submits a HUMAN-signed ``WORKSPACE_ROLLED_BACK``
     through the public ``cp.submit()`` path once at bootstrap.
  2. ``workspace_snapshot_id`` stays at the bootstrap snapshot id after later
     ``VERIFIED_WORKSPACE_DELTA_RECORDED`` events (bound but stale; only
     ``target_snapshot`` moves).
  3. Any later ``WORKSPACE_ROLLED_BACK`` invalidates dependent evidence (re-baseline).
  4. Every audit export begins with that bootstrap ``WORKSPACE_ROLLED_BACK`` event.
"""
from __future__ import annotations

import os
import pathlib
import platform
import stat
import subprocess
import sys
from collections.abc import Callable, Mapping
from dataclasses import replace
from typing import Optional

import sclass_runtime_v6_0_1 as R
import sclass_semantics_v6_0_1 as S

from sclass.lifecycle.collectors.digests import (
    digest_bytes,
    digest_canonical_json,
    require_canonical_digest,
)

_LOCKFILE_NAMES = (
    "requirements.txt",
    "requirements-linux.txt",
    "requirements-audit.txt",
    "uv.lock",
    "poetry.lock",
    "package-lock.json",
)


class SnapshotError(ValueError):
    """Raised when a git worktree snapshot cannot be safely collected."""


class SnapshotTamperError(SnapshotError):
    """Raised when a worktree differs from an expected snapshot (STALE)."""


def _require_str(value: object, field: str) -> str:
    if type(value) is not str or not value.strip():
        raise SnapshotError(f"{field}: expected non-empty exact str, got {value!r}")
    return value


def _git_output(worktree: pathlib.Path, *args: str) -> bytes:
    proc = subprocess.run(
        ["git", *args],
        cwd=str(worktree),
        capture_output=True,
        check=False,
    )
    if proc.returncode != 0:
        err = proc.stderr.decode("utf-8", errors="replace").strip()
        raise SnapshotError(f"git {' '.join(args)} failed (rc={proc.returncode}): {err}")
    return proc.stdout


def _manifest_for_paths(root: pathlib.Path, rel_paths: list[str]) -> list[tuple[str, str]]:
    """Hash regular files strictly inside root; reject symlink escapes and non-regular files."""
    entries: list[tuple[str, str]] = []
    for rel in sorted(set(rel_paths)):
        if not rel:
            continue
        p = root / rel
        try:
            st = os.lstat(p)
        except FileNotFoundError:
            # Tracked file deleted on disk — record explicitly so tamper detection sees it.
            raise SnapshotError(f"tracked path missing from worktree: {rel}")
        if stat.S_ISLNK(st.st_mode):
            target = p.resolve(strict=False)
            try:
                target.relative_to(root)
            except ValueError as exc:
                raise SnapshotError(f"symlink escape rejected: {rel} -> {target}") from exc
            raise SnapshotError(f"symlink entry rejected in strict snapshot: {rel}")
        if not stat.S_ISREG(st.st_mode):
            raise SnapshotError(f"non-regular file rejected: {rel} (mode={oct(st.st_mode)})")
        entries.append((rel, digest_bytes(p.read_bytes())))
    return entries


def _compute_env_digest() -> str:
    return digest_canonical_json(
        {
            "python": sys.version,
            "executable": sys.executable,
            "platform": platform.platform(),
            "machine": platform.machine(),
        }
    )


def _compute_toolchain_digest() -> str:
    exe_path = pathlib.Path(sys.executable).resolve()
    exe_dig = digest_bytes(exe_path.read_bytes()) if exe_path.is_file() else digest_bytes(sys.executable.encode("utf-8"))
    git_ver = _git_output(pathlib.Path.cwd(), "--version").decode("utf-8", errors="replace").strip()
    return digest_canonical_json({"python_exe_digest": exe_dig, "git_version": git_ver})


def collect_worktree_snapshot(
    worktree: pathlib.Path | str,
    *,
    workspace_id: str,
    snapshot_id: str,
    target_policy_version: str,
    created_at: S.UtcInstant,
    dependency_digests: Optional[Mapping[str, str]] = None,
    environment_digest: Optional[str] = None,
    toolchain_digest: Optional[str] = None,
    external_state_reference_digests: tuple[str, ...] = (),
) -> S.TargetSnapshot:
    """Collect a deterministic, read-only canonical TargetSnapshot from a real git worktree."""
    if not isinstance(worktree, (pathlib.Path, str)):
        raise SnapshotError(f"worktree: expected Path or str, got {type(worktree).__name__}")
    ws_id = _require_str(workspace_id, "workspace_id")
    snap_id = _require_str(snapshot_id, "snapshot_id")
    pol_ver = _require_str(target_policy_version, "target_policy_version")
    if not isinstance(created_at, S.UtcInstant):
        raise SnapshotError(f"created_at: expected UtcInstant, got {type(created_at).__name__}")

    root = pathlib.Path(str(worktree)).resolve()
    if not root.is_dir():
        raise SnapshotError(f"worktree directory does not exist: {root}")
    top_out = _git_output(root, "rev-parse", "--show-toplevel").decode("utf-8").strip()
    if pathlib.Path(top_out).resolve() != root:
        raise SnapshotError(f"worktree must be git toplevel ({top_out}), got {root}")

    head_sha = _git_output(root, "rev-parse", "HEAD").decode("utf-8").strip()
    tracked_raw = _git_output(root, "ls-files", "-z")
    tracked_paths = [p.decode("utf-8") for p in tracked_raw.split(b"\x00") if p]
    untracked_raw = _git_output(root, "ls-files", "--others", "--exclude-standard", "-z")
    untracked_paths = [p.decode("utf-8") for p in untracked_raw.split(b"\x00") if p]
    # git ls-files skips FIFOs/sockets/devices; check every non-.git entry via lstat.
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames[:] = [d for d in dirnames if d != ".git"]
        for name in filenames + dirnames:
            full = pathlib.Path(dirpath) / name
            st = os.lstat(full)
            rel = full.relative_to(root).as_posix()
            if stat.S_ISLNK(st.st_mode):
                target = full.resolve(strict=False)
                try:
                    target.relative_to(root)
                except ValueError as exc:
                    raise SnapshotError(f"symlink escape rejected: {rel} -> {target}") from exc
                raise SnapshotError(f"symlink entry rejected in strict snapshot: {rel}")
            if not stat.S_ISDIR(st.st_mode) and not stat.S_ISREG(st.st_mode):
                raise SnapshotError(f"non-regular file rejected: {rel} (mode={oct(st.st_mode)})")

    tracked_manifest = _manifest_for_paths(root, tracked_paths)
    untracked_manifest = _manifest_for_paths(root, untracked_paths)

    ws_state_dig = digest_canonical_json(tracked_manifest)
    untracked_dig = digest_canonical_json(untracked_manifest)
    repo_id_dig = digest_canonical_json({"head_sha": head_sha, "tracked_manifest": ws_state_dig})

    lock_entries = [
        (name, digest_bytes((root / name).read_bytes()))
        for name in _LOCKFILE_NAMES
        if (root / name).is_file() and not (root / name).is_symlink()
    ]
    dep_lock_dig: Optional[S.Digest] = (
        S.Digest(digest_canonical_json(lock_entries)) if lock_entries else None
    )

    if dependency_digests is None:
        dep_fmap = R.FrozenMap.from_items(())
    else:
        if not isinstance(dependency_digests, Mapping):
            raise SnapshotError("dependency_digests must be a mapping")
        pairs = []
        for k, v in sorted(dependency_digests.items()):
            _require_str(k, "dependency_digests key")
            pairs.append((k, S.Digest(require_canonical_digest(v, field=f"dependency_digests[{k}]"))))
        dep_fmap = R.FrozenMap.from_items(tuple(pairs))

    env_dig = (
        _compute_env_digest()
        if environment_digest is None
        else require_canonical_digest(environment_digest, field="environment_digest")
    )
    tc_dig = (
        _compute_toolchain_digest()
        if toolchain_digest is None
        else require_canonical_digest(toolchain_digest, field="toolchain_digest")
    )
    ext_refs = tuple(
        S.Digest(require_canonical_digest(d, field="external_state_reference_digests"))
        for d in external_state_reference_digests
    )

    return S.TargetSnapshot(
        snapshot_id=snap_id,
        workspace_id=ws_id,
        repository_identity_digest=S.Digest(repo_id_dig),
        workspace_state_digest=S.Digest(ws_state_dig),
        dependency_lock_digest=dep_lock_dig,
        generated_state_digest=None,
        untracked_manifest_digest=S.Digest(untracked_dig),
        environment_digest=S.Digest(env_dig),
        toolchain_digest=S.Digest(tc_dig),
        external_state_reference_digests=ext_refs,
        dependency_digests=dep_fmap,
        target_policy_version=pol_ver,
        created_at=created_at,
    )


def verify_snapshot_freshness(worktree: pathlib.Path | str, expected: S.TargetSnapshot) -> None:
    """Re-walk worktree and raise SnapshotTamperError if tracked or untracked state drifted."""
    if not isinstance(expected, S.TargetSnapshot):
        raise SnapshotError(f"expected: TargetSnapshot required, got {type(expected).__name__}")
    current = collect_worktree_snapshot(
        worktree,
        workspace_id=expected.workspace_id,
        snapshot_id=expected.snapshot_id,
        target_policy_version=expected.target_policy_version,
        created_at=expected.created_at,
        environment_digest=str(expected.environment_digest),
        toolchain_digest=str(expected.toolchain_digest),
    )
    if (
        current.workspace_state_digest != expected.workspace_state_digest
        or current.untracked_manifest_digest != expected.untracked_manifest_digest
        or current.repository_identity_digest != expected.repository_identity_digest
    ):
        raise SnapshotTamperError(
            f"STALE: worktree drifted from snapshot {expected.snapshot_id}"
        )


def bootstrap_workspace_snapshot(
    cp: R.SClassControlPlane,
    workspace_id: str,
    snapshot: S.TargetSnapshot,
    *,
    actor_id: str,
    sign_command: Callable[[R.Command], S.SignatureBlock],
    command_id: str,
    expected_head: Optional[S.Digest] = None,
) -> R.CommandResult:
    """Emit initial TargetSnapshot via HUMAN-signed WORKSPACE_ROLLED_BACK (Ruling 2 / KF-0).

    Note: sets both ``workspace_snapshot_id`` and ``target_snapshot`` on canonical state.
    Subsequent ``VERIFIED_WORKSPACE_DELTA_RECORDED`` events update ``target_snapshot`` only;
    ``workspace_snapshot_id`` remains at this bootstrap id until another rollback.
    """
    ws = _require_str(workspace_id, "workspace_id")
    aid = _require_str(actor_id, "actor_id")
    cid = _require_str(command_id, "command_id")
    if not isinstance(snapshot, S.TargetSnapshot):
        raise SnapshotError(f"snapshot: expected TargetSnapshot, got {type(snapshot).__name__}")
    if not callable(sign_command):
        raise SnapshotError("sign_command must be callable")
    head = cp.store.head(ws).hash if expected_head is None else expected_head
    unsigned = R.Command(
        command_id=cid,
        workspace_id=ws,
        actor=R.ActorIdentity(aid, R.ActorKind.HUMAN, None),
        event_type=R.EventType.WORKSPACE_ROLLED_BACK,
        aggregate_id=ws,
        expected_head=head,
        payload=R.FrozenMap.from_items((("target_snapshot", snapshot),)),
        actor_signature=None,
    )
    sig = sign_command(unsigned)
    return cp.submit(replace(unsigned, actor_signature=sig))


def record_workspace_delta_snapshot(
    cp: R.SClassControlPlane,
    workspace_id: str,
    verified_delta: S.VerifiedWorkspaceDelta,
    delta_id: str,
    snapshot: S.TargetSnapshot,
    *,
    actor_id: str,
    sign_command: Callable[[R.Command], S.SignatureBlock],
    command_id: str,
    expected_head: Optional[S.Digest] = None,
) -> R.CommandResult:
    """Emit subsequent snapshot via HUMAN-signed VERIFIED_WORKSPACE_DELTA_RECORDED."""
    ws = _require_str(workspace_id, "workspace_id")
    did = _require_str(delta_id, "delta_id")
    aid = _require_str(actor_id, "actor_id")
    cid = _require_str(command_id, "command_id")
    if not isinstance(snapshot, S.TargetSnapshot):
        raise SnapshotError(f"snapshot: expected TargetSnapshot, got {type(snapshot).__name__}")
    if not isinstance(verified_delta, S.VerifiedWorkspaceDelta):
        raise SnapshotError(f"verified_delta: expected VerifiedWorkspaceDelta, got {type(verified_delta).__name__}")
    if not callable(sign_command):
        raise SnapshotError("sign_command must be callable")
    head = cp.store.head(ws).hash if expected_head is None else expected_head
    unsigned = R.Command(
        command_id=cid,
        workspace_id=ws,
        actor=R.ActorIdentity(aid, R.ActorKind.HUMAN, None),
        event_type=R.EventType.VERIFIED_WORKSPACE_DELTA_RECORDED,
        aggregate_id=did,
        expected_head=head,
        payload=R.FrozenMap.from_items(
            (
                ("verified_delta", verified_delta),
                ("delta_id", did),
                ("target_snapshot", snapshot),
            )
        ),
        actor_signature=None,
    )
    sig = sign_command(unsigned)
    return cp.submit(replace(unsigned, actor_signature=sig))
