"""Content-addressed raw artifact store for Block 6 evidence (6a-5 / 6e-3).

Every tool output (JUnit XML, coverage JSON, mypy JSON, bandit JSON, pip-audit JSON,
CycloneDX JSON, ripgrep JSON, ruff claim JSON, etc.) is stored under ``<root>/<hex64>``
and re-hashed on read. Tampered bytes, missing files, symlinks, and path traversal
fail closed.
"""
from __future__ import annotations

import os
import pathlib
import tempfile

from sclass.lifecycle.collectors.digests import CanonicalDigestError, digest_bytes, require_canonical_digest


class RawArtifactError(ValueError):
    """Base error for content-addressed raw artifact store failures."""


class RawArtifactMissing(RawArtifactError):
    """Raised when a requested raw artifact digest does not exist in the store."""


class RawArtifactCorrupt(RawArtifactError):
    """Raised when stored raw artifact bytes do not match their declared digest."""


class RawArtifactStore:
    """Content-addressed immutable store keyed by canonical ``sha256:<64 hex>``."""

    def __init__(self, root: pathlib.Path | str) -> None:
        if not isinstance(root, (pathlib.Path, str)):
            raise RawArtifactError(f"root must be Path or str, got {type(root).__name__}")
        root_str = str(root)
        if not root_str.strip():
            raise RawArtifactError("root path must be non-empty")
        resolved = pathlib.Path(root_str).resolve()
        resolved.mkdir(parents=True, exist_ok=True)
        self._root = resolved

    @property
    def root(self) -> pathlib.Path:
        return self._root

    def artifact_path(self, digest: str) -> pathlib.Path:
        """Return safe content-addressed path inside store root for a canonical digest."""
        canonical = require_canonical_digest(digest, field="raw_artifact_digest")
        hex64 = canonical.split(":", 1)[1]
        candidate = self._root / hex64
        if candidate.parent != self._root or candidate.name != hex64:
            raise RawArtifactError(f"path traversal rejected for digest {canonical!r}")
        if candidate.is_symlink():
            raise RawArtifactCorrupt(f"symlink rejected at raw artifact path {candidate}")
        return candidate

    def store_bytes(self, data: object) -> str:
        """Persist exact ``bytes`` content-addressed and return canonical digest."""
        if type(data) is not bytes:
            raise RawArtifactError(f"store_bytes requires exact bytes, got {type(data).__name__}")
        canonical = digest_bytes(data)
        target = self.artifact_path(canonical)
        if target.exists():
            # Verify existing content matches before reusing.
            existing = self.load_bytes(canonical)
            if existing != data:
                raise RawArtifactCorrupt(f"hash collision or tampering at {target}")
            return canonical
        fd, tmp_name = tempfile.mkstemp(prefix=".tmp-", dir=str(self._root))
        try:
            with os.fdopen(fd, "wb") as fh:
                fh.write(data)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp_name, target)
        except Exception:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
            raise
        return canonical

    def load_bytes(self, digest: str) -> bytes:
        """Read and re-hash artifact bytes; raise if missing, symlinked, or corrupted."""
        canonical = require_canonical_digest(digest, field="raw_artifact_digest")
        target = self.artifact_path(canonical)
        if not target.is_file():
            raise RawArtifactMissing(f"raw artifact missing for {canonical}")
        data = target.read_bytes()
        actual = digest_bytes(data)
        if actual != canonical:
            raise RawArtifactCorrupt(f"raw artifact tampered: expected {canonical}, got {actual}")
        return data

    def has_valid(self, digest: str) -> bool:
        """Return True iff artifact exists and matches its canonical SHA-256 digest."""
        try:
            self.load_bytes(digest)
            return True
        except (RawArtifactError, CanonicalDigestError):
            return False
