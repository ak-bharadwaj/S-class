"""Single owner for canonical knowledge-pack content, evidence, and signing digests (7b-2, SD-1/B7-R15)."""
from __future__ import annotations

import os
import pathlib
import stat
from typing import Any, Mapping

from sclass.config.canonical import canonical_json_bytes, sha256_prefixed

MAX_ARTIFACT_BYTES = 2 * 1024 * 1024  # 2 MiB Master cost bound (6.1 / 7b-1)
MAX_REFERENCE_COUNT = 10_000          # 10,000 references Master cost bound
EVIDENCE_EXCLUDED_TOP_FILES = frozenset({"pack.json", "PACK-SIGNATURE-PENDING.md"})


def _check_safe_regular_file(path: pathlib.Path, root: pathlib.Path) -> bytes:
    """Read a regular non-symlink file strictly inside ``root`` within the 2 MiB bound."""
    st = os.lstat(path)
    if stat.S_ISLNK(st.st_mode):
        raise ValueError(f"symlink forbidden in pack: {path.name}")
    if not stat.S_ISREG(st.st_mode):
        raise ValueError(f"non-regular file forbidden in pack: {path.name}")
    resolved = path.resolve(strict=True)
    root_resolved = root.resolve(strict=True)
    try:
        resolved.relative_to(root_resolved)
    except ValueError as exc:
        raise ValueError(f"path escapes pack root: {path.name}") from exc
    if st.st_size > MAX_ARTIFACT_BYTES:
        raise ValueError(f"artifact exceeds 2 MiB bound ({st.st_size} bytes): {path.name}")
    return path.read_bytes()


def compute_pack_content_entries(pack_dir: pathlib.Path | str) -> list[list[str]]:
    """Return sorted ``[[rel_posix_path, sha256_prefixed(raw_bytes)], ...]`` under ``content/``.

    No newline/encoding normalization is performed: CRLF conversion intentionally changes the digest.
    """
    base = pathlib.Path(pack_dir)
    content_dir = base / "content"
    if not content_dir.is_dir():
        raise ValueError(f"pack content directory missing: {content_dir}")
    st_dir = os.lstat(content_dir)
    if stat.S_ISLNK(st_dir.st_mode):
        raise ValueError("content directory must not be a symlink")
    entries: list[list[str]] = []
    for cur_root, dirnames, filenames in os.walk(content_dir, followlinks=False):
        dirnames.sort()
        filenames.sort()
        cur_path = pathlib.Path(cur_root)
        for dname in dirnames:
            dpath = cur_path / dname
            if stat.S_ISLNK(os.lstat(dpath).st_mode):
                raise ValueError(f"symlink directory forbidden in pack: {dname}")
        for fname in filenames:
            fpath = cur_path / fname
            raw = _check_safe_regular_file(fpath, content_dir)
            rel = fpath.relative_to(content_dir).as_posix()
            entries.append([rel, sha256_prefixed(raw)])
    entries.sort(key=lambda item: item[0])
    if len(entries) > MAX_REFERENCE_COUNT:
        raise ValueError(f"pack content file count exceeds {MAX_REFERENCE_COUNT}")
    return entries


def compute_pack_content_digest(pack_dir: pathlib.Path | str) -> str:
    """Compute canonical ``sha256:`` digest over sorted ``(rel_path, raw_file_sha256)`` pairs in ``content/``."""
    entries = compute_pack_content_entries(pack_dir)
    return sha256_prefixed(canonical_json_bytes({"files": entries}))


def compute_pack_evidence_entries(pack_dir: pathlib.Path | str) -> list[list[str]]:
    """Return sorted ``[[rel_posix_path, sha256_prefixed(raw_bytes)], ...]`` for all pack files
    outside ``content/**``, ``pack.json``, and ``PACK-SIGNATURE-PENDING.md`` (SD-1 / B7-R15).
    """
    base = pathlib.Path(pack_dir)
    if not base.is_dir():
        raise ValueError(f"pack directory missing: {base}")
    st_root = os.lstat(base)
    if stat.S_ISLNK(st_root.st_mode):
        raise ValueError("pack root directory must not be a symlink")
    entries: list[list[str]] = []
    for cur_root, dirnames, filenames in os.walk(base, followlinks=False):
        cur_path = pathlib.Path(cur_root)
        if cur_path == base:
            dirnames[:] = sorted(d for d in dirnames if d != "content")
        else:
            dirnames.sort()
        filenames.sort()
        for dname in dirnames:
            dpath = cur_path / dname
            if stat.S_ISLNK(os.lstat(dpath).st_mode):
                raise ValueError(f"symlink directory forbidden in pack: {dname}")
        for fname in filenames:
            if cur_path == base and fname in EVIDENCE_EXCLUDED_TOP_FILES:
                continue
            fpath = cur_path / fname
            raw = _check_safe_regular_file(fpath, base)
            rel = fpath.relative_to(base).as_posix()
            entries.append([rel, sha256_prefixed(raw)])
    entries.sort(key=lambda item: item[0])
    if len(entries) > MAX_REFERENCE_COUNT:
        raise ValueError(f"pack evidence file count exceeds {MAX_REFERENCE_COUNT}")
    return entries


def compute_pack_evidence_digest(pack_dir: pathlib.Path | str) -> str:
    """Compute canonical ``sha256:`` digest over sorted non-content pack files (SD-1 / B7-R15)."""
    entries = compute_pack_evidence_entries(pack_dir)
    return sha256_prefixed(canonical_json_bytes({"files": entries}))


def compute_manifest_signing_bytes(manifest: Mapping[str, Any]) -> bytes:
    """Canonical JSON bytes of manifest excluding the ``signature`` field (7b-3)."""
    unsigned = {k: v for k, v in manifest.items() if k != "signature"}
    return canonical_json_bytes(unsigned)


def compute_pack_transformation_digest(pack_dir: pathlib.Path | str) -> str:
    """Compute canonical ``sha256:`` digest over sorted ``name\0digest`` lines of ``content/`` (SD-13, B6)."""
    entries = compute_pack_content_entries(pack_dir)
    name_digest_lines = [f"{rel}\0{dig}" for rel, dig in sorted(entries, key=lambda item: item[0])]
    return sha256_prefixed(canonical_json_bytes({"content_name_digest_lines": name_digest_lines}))
