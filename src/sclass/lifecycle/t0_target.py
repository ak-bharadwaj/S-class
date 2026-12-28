"""T0 target module: canonical repo-relative POSIX path normalizer (<=40 lines)."""
from __future__ import annotations


def normalize_repo_relpath(raw: str) -> str:
    """Validate and normalize a repository-relative POSIX path.

    Rejects non-str, empty/whitespace, NUL bytes, backslashes, absolute/drive paths,
    and '.' or '..' traversal segments; collapses redundant slashes.
    """
    if type(raw) is not str:
        raise TypeError("path must be exact str")
    if not raw or not raw.strip():
        raise ValueError("path must be non-empty")
    if "\x00" in raw:
        raise ValueError("path contains NUL byte")
    if "\\" in raw:
        raise ValueError("backslash path separator rejected")
    if raw.startswith("/"):
        raise ValueError("absolute path rejected")
    if len(raw) >= 2 and raw[1] == ":" and raw[0].isalpha():
        raise ValueError("drive-prefixed path rejected")
    parts = [seg for seg in raw.split("/") if seg != ""]
    if not parts:
        raise ValueError("path resolves to empty")
    for seg in parts:
        if seg in (".", ".."):
            raise ValueError(f"traversal segment rejected: {seg}")
    return "/".join(parts)
