"""Low-Level Workspace Git & File-Digest Primitives (Layer 3 `workspace`).

Pure filesystem/git manifest & digest helpers with zero upward imports into
`workers`, `qualification`, `product`, `guidance`, or `mcp`. Higher-layer Block 4
evidence producers live in `sclass.product.workspace_producers`.
"""
from __future__ import annotations

import pathlib
import subprocess
from typing import Dict, Mapping, Sequence

from sclass.config.canonical import sha256_hex_bytes

__all__ = [
    "capture_workspace_manifest",
    "compute_manifest_digest",
    "compute_paths_digest",
    "run_git",
]


def run_git(repo_dir: pathlib.Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-c", "core.hooksPath=/dev/null", *args],
        cwd=str(repo_dir),
        capture_output=True,
        text=True,
        check=False,
    )


_run_git = run_git
_sha256_bytes = sha256_hex_bytes


def capture_workspace_manifest(repo_dir: pathlib.Path) -> Dict[str, str]:
    """Walk all non-.git workspace files and return {posix_rel_path: sha256_hex}."""
    root = repo_dir.resolve()
    out: Dict[str, str] = {}
    for p in sorted(root.rglob("*")):
        if ".git" in p.parts or ".sclass_worktrees" in p.parts:
            continue
        if p.is_file():
            rel = p.relative_to(root).as_posix()
            out[rel] = sha256_hex_bytes(p.read_bytes())
    return out


def compute_manifest_digest(manifest: Mapping[str, str]) -> str:
    lines = "".join(f"{k}:{manifest[k]}\n" for k in sorted(manifest))
    return "sha256:" + sha256_hex_bytes(lines.encode("utf-8"))


def compute_paths_digest(repo_dir: pathlib.Path, rel_paths: Sequence[str]) -> str:
    root = repo_dir.resolve()
    parts = []
    for rp in sorted(rel_paths):
        target = root / rp
        dig = sha256_hex_bytes(target.read_bytes()) if target.is_file() else "MISSING"
        parts.append(f"{rp}:{dig}\n")
    return "sha256:" + sha256_hex_bytes("".join(parts).encode("utf-8"))
