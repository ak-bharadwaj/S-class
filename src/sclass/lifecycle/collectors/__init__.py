"""Canonical Block 6 collectors (digests, raw artifacts, snapshot, authorization)."""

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
    SnapshotTamperError,
    bootstrap_workspace_snapshot,
    collect_worktree_snapshot,
    record_workspace_delta_snapshot,
    verify_snapshot_freshness,
)

__all__ = [
    "AuthorizationCollectorError",
    "CanonicalDigestError",
    "RawArtifactCorrupt",
    "RawArtifactError",
    "RawArtifactMissing",
    "RawArtifactStore",
    "SnapshotError",
    "SnapshotTamperError",
    "bootstrap_workspace_snapshot",
    "build_authorization_decision",
    "collect_worktree_snapshot",
    "digest_bytes",
    "digest_canonical_json",
    "digest_text_lf",
    "is_canonical_digest",
    "record_workspace_delta_snapshot",
    "require_canonical_digest",
    "scan_emitted_digests",
    "submit_authorization",
    "verify_snapshot_freshness",
]
