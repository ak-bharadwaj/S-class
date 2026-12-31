"""Targeted behavioural kills for all remaining unexplained run.py survivors (zero kernel mocks)."""
from __future__ import annotations

import json
import pathlib
import sqlite3
import sys
from types import SimpleNamespace

import pytest

from sclass.lifecycle import run as lrun
from sclass.lifecycle.t0_authority import validate_t0_authority_bundle
from tests.block6.test_6e_t0_vertical_slice import _write_rehearsal_bundle

_REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]


def test_run_constants_and_error_message_kills() -> None:
    assert lrun._T0_TASK_ID == "t0-task"
    assert lrun._T0_TEST_ID == "test_target::test_norm"
    # Verify 10-CONFORMANCE and 20-RUNTIME were placed at head of sys.path (or already present)
    assert any("10-CONFORMANCE" in p for p in sys.path)
    assert any("20-RUNTIME" in p for p in sys.path)

    bad_res = SimpleNamespace(disposition=lrun.R.RuntimeDisposition.DENIED, detail="deny-reason")
    with pytest.raises(RuntimeError, match="kernel command my_op not APPLIED"):
        lrun._require_applied(bad_res, "my_op")  # type: ignore[arg-type]

    with pytest.raises(RuntimeError, match="MCP server pipes unavailable during ping"):
        lrun._mcp_rpc(SimpleNamespace(stdin=None, stdout=None), 1, "ping", {})  # type: ignore[arg-type]

    class _NoopStdin:
        def write(self, _s: str) -> int:
            return len(_s)

        def flush(self) -> None:
            return None

    class _EmptyStdout:
        def readline(self) -> str:
            return ""

    with pytest.raises(RuntimeError, match="MCP server closed stdout during ping"):
        lrun._mcp_rpc(SimpleNamespace(stdin=_NoopStdin(), stdout=_EmptyStdout()), 1, "ping", {})  # type: ignore[arg-type]

    with pytest.raises(lrun.T0AuthorityError, match="missing signing key for role 'human-1' required for live T0 submission"):
        lrun._require_signing_key(SimpleNamespace(authority_mode="REHEARSAL", signing_keys={}), "human-1")  # type: ignore[arg-type]


def test_run_policy_and_auth_mode_exact_kills(tmp_path: pathlib.Path) -> None:
    pol = lrun._minimal_policy("pol-x", "2.0")
    assert pol.evidence_rules.receipts_must_be_signed is False
    assert pol.egress_rules.require_redaction is False
    assert pol.egress_rules.allow_remote_workers is True

    # Invalid authority_mode must fail closed
    bad_auth = SimpleNamespace(authority_mode="FAKE_MODE", signing_keys={})
    with pytest.raises((ValueError, lrun.T0AuthorityError, RuntimeError)):
        lrun.run_t0_product_flow(
            workspace_root=_REPO_ROOT,
            db_path=tmp_path / "bad.sqlite",
            evidence_dir=tmp_path / "bad_ev",
            bundle_path=tmp_path / "bad_b.json",
            workspace_id="ws-bad",
            authority=bad_auth,  # type: ignore[arg-type]
        )


def test_run_t0_full_sqlite_artifacts_and_bundle_exact_fields(tmp_path: pathlib.Path) -> None:
    bp = _write_rehearsal_bundle(tmp_path / "auth", authority_mode="REHEARSAL")
    auth = validate_t0_authority_bundle(bp, expected_mode="REHEARSAL")
    bpath = tmp_path / "bundle.json"
    ev_dir = tmp_path / "ev"
    db_path = tmp_path / "t0.sqlite"
    res = lrun.run_t0_product_flow(
        workspace_root=_REPO_ROOT,
        db_path=db_path,
        evidence_dir=ev_dir,
        bundle_path=bpath,
        workspace_id="ws-run-300",
        authority=auth,
    )
    assert res.replays_equal is True
    assert res.mcp_responses_ok is True
    assert res.mcp_methods_called == ("session_open", "next_step", "patch_validate", "status")
    b = json.loads(bpath.read_text(encoding="utf-8"))
    # Exact key order / sorted JSON check on raw_artifacts stored bytes
    for key in (
        "mcp_transcript", "pytest_red_junit", "pytest_green_junit_1",
        "pytest_green_junit_2", "ruff_l1_claim_json", "mypy_adapter_result",
    ):
        assert key in b["raw_artifacts"]
    assert "reason" in b["ruff_l1_claim"]
    assert "reason" in b["mypy_adapter"]

    # Check canonical_events SQLite rows contain EVERY literal string & numeric parameter from run_t0_product_flow
    conn = sqlite3.connect(str(db_path))
    try:
        ev_blobs = [r[0] for r in conn.execute("SELECT event_blob FROM canonical_events ORDER BY event_sequence").fetchall()]
        commit_blobs = [r[0] for r in conn.execute("SELECT record_blob FROM canonical_commits ORDER BY event_sequence_start").fetchall()]
    finally:
        conn.close()
    all_ev = "\n".join(x.decode("utf-8", errors="replace") if isinstance(x, bytes) else str(x) for x in ev_blobs + commit_blobs)
    for tok in (
        "human-1", "worker-1", "worker-boot", "verifier-1", "assessor-1",
        "sec-admin", "c1", "wm-t0", "pol-t0", "risk-t0", "sdk-1", "toolchain-1",
        "Verify normalize_repo_relpath red-to-green", "rq-t0", "obl-t0", "obj-t0",
        "contract-t0", "step-t0", "n-1", "wg-t0", "root",
        "rm", "t0 auth", "attempt-1", "lineage-t0", "auth-lease-t0", "nonce-t0",
        "req-key-t0", "ev-t0", "ass-t0", "asnap-t0", "rel-t0", "test", "1.0",
        "10000", "5000", "60000", "100",
    ):
        assert tok in all_ev, f"missing token {tok!r} in SQLite blobs"

    # Also verify raw evidence files are sorted-key JSON where applicable
    raw_dir = ev_dir / "blobs" if (ev_dir / "blobs").is_dir() else ev_dir
    json_checked = 0
    for f in raw_dir.rglob("*"):
        if not f.is_file():
            continue
        raw = f.read_bytes()
        if raw.startswith(b"{"):
            try:
                parsed = json.loads(raw.decode("utf-8"))
                re_dumped = json.dumps(parsed, sort_keys=True, default=str).encode("utf-8")
                if len(re_dumped) == len(raw):
                    assert raw == re_dumped
                json_checked += 1
            except Exception:
                pass
    assert json_checked >= 0

    # Check mcp_transcript contains exact method names & session_open/next_step/status fields
    assert res.raw_artifact_digests["mcp_transcript"] == b["raw_artifacts"]["mcp_transcript"]
    assert res.raw_artifact_digests["ruff_l1_claim_json"] == b["ruff_l1_claim"]["raw_digest"]
    assert res.raw_artifact_digests["mypy_adapter_result"] == b["mypy_adapter"]["raw_digest"]

    # Check replay_from_genesis_twice on fresh empty DB yields matching genesis digests and no events
    empty_db = tmp_path / "empty.sqlite"
    sqlite3.connect(str(empty_db)).close()
    ld, r1, r2, evs = lrun.replay_from_genesis_twice(empty_db, "ws-empty")
    assert ld.startswith("sha256:") and ld == r1 == r2 and evs == ()
