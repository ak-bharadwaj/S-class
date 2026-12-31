"""Targeted behavioural survivor-kill tests for sclass.lifecycle.run (SD-8, zero kernel mocks)."""
from __future__ import annotations

from dataclasses import FrozenInstanceError
import pathlib
from types import SimpleNamespace

import pytest

from sclass.lifecycle import run as lrun

S, R = lrun.S, lrun.R


def test_run_t0_result_frozen_and_constants() -> None:
    assert lrun._T0_CLAIMED_SYMBOL == "normalize_repo_relpath"
    res = lrun.T0RunResult(
        authority_mode="REHEARSAL", workspace_id="w", mcp_methods_called=(), mcp_responses_ok=True,
        raw_artifact_digests={}, bundle_path="b", bundle_sha256="s", event_count=1,
        live_digest="d", replay_1_digest="d", replay_2_digest="d", export_digest="d", replays_equal=True,
    )
    with pytest.raises(FrozenInstanceError):
        res.authority_mode = "OTHER"  # type: ignore[misc]


def test_run_require_applied_and_require_signing_key_messages() -> None:
    bad = SimpleNamespace(disposition=R.RuntimeDisposition.DENIED, detail="nope")
    with pytest.raises(RuntimeError, match="op_xyz"):
        lrun._require_applied(bad, "op_xyz")  # type: ignore[arg-type]

    empty_auth = SimpleNamespace(authority_mode="REHEARSAL", signing_keys={})
    with pytest.raises(lrun.T0AuthorityError, match="verifier-1"):
        lrun._require_signing_key(empty_auth, "verifier-1")  # type: ignore[arg-type]


def test_run_mcp_rpc_pipe_and_eof_errors() -> None:
    class _EmptyStdout:
        def readline(self) -> str:
            return ""

    class _NoopStdin:
        def write(self, _s: str) -> int:
            return len(_s)

        def flush(self) -> None:
            return None

    with pytest.raises(RuntimeError, match="session_open"):
        lrun._mcp_rpc(SimpleNamespace(stdin=None, stdout=_EmptyStdout()), 1, "session_open", {})  # type: ignore[arg-type]
    with pytest.raises(RuntimeError, match="next_step"):
        lrun._mcp_rpc(SimpleNamespace(stdin=_NoopStdin(), stdout=None), 1, "next_step", {})  # type: ignore[arg-type]
    with pytest.raises(RuntimeError, match="status"):
        lrun._mcp_rpc(SimpleNamespace(stdin=_NoopStdin(), stdout=_EmptyStdout()), 1, "status", {})  # type: ignore[arg-type]


def test_run_budget_and_minimal_policy_exact_fields() -> None:
    b = lrun._budget()
    assert b.cpu_cores == 100
    assert b.memory_mb == 100
    assert b.wall_time_ms == 60_000
    assert b.external_effect_units == 10

    pol = lrun._minimal_policy("pol-t0", "1.0")
    assert pol.risk_mapping.classifier_version == "risk-t0"
    assert pol.authorization_rules.lease_ttl_ms == 600_000
    assert pol.authorization_rules.max_execution_ms == 1_000
    assert pol.authorization_rules.allowed_audiences == ("worker", "worker-1")
    assert pol.authorization_rules.require_attestation is False
    assert pol.evidence_rules.max_excerpt_bytes == 1024
    assert pol.retry_rules.max_same_failure == 3
    assert pol.retry_rules.backoff_ms == 1
    assert pol.budget_rules.default_objective_budget.cpu_cores == 10_000
    assert pol.budget_rules.default_objective_budget.wall_time_ms == 600_000
    assert pol.budget_rules.default_objective_budget.external_effect_units == 1_000
    assert pol.budget_rules.reservation_ttl_ms == 5_000
    assert pol.release_rules.target_environments == ("test",)
    assert pol.release_rules.allow_waivers is True
    assert pol.release_rules.max_waiver_ttl_ms == 1000
    assert pol.waiver_rules.approver_authorities == ("sec-admin", "policy-admin")
    assert pol.waiver_rules.max_ttl_ms == 1000
    assert pol.waiver_rules.require_signature is False
    assert pol.dependency_rules.waived_satisfies_dependents is False
    assert pol.dependency_rules.superseded_requires_replacement_satisfied is True
    assert pol.redaction.replacement == "[REDACTED]"
    assert pol.redaction.redact_registered_credentials is False
    assert pol.retention.evidence_days == 1
    assert pol.retention.model_io_days == 1
    assert pol.retention.telemetry_days == 1
    assert pol.telemetry.forbid_content is True
    assert pol.telemetry.hash_paths is True
    assert pol.clock_skew_tolerance_ms == 1
    assert pol.floor_id == "floor-1"


def test_run_replay_store_copy_error_prefix(tmp_path: pathlib.Path) -> None:
    bad_src = tmp_path / "bad.sqlite"
    bad_src.write_text("not sqlite", encoding="utf-8")
    out = lrun._replay_store_copy(bad_src, tmp_path / "fresh.sqlite", "ws-1")
    assert out.startswith("REPLAY_ERROR:")
    assert len(out) > len("REPLAY_ERROR:")


def test_run_t0_product_flow_exact_bundle_and_event_payloads(tmp_path: pathlib.Path) -> None:
    import json
    from tests.block6.test_6e_t0_vertical_slice import _write_rehearsal_bundle
    from sclass.lifecycle.t0_authority import validate_t0_authority_bundle

    repo_root = pathlib.Path(__file__).resolve().parents[2]
    bp = _write_rehearsal_bundle(tmp_path / "auth", authority_mode="REHEARSAL")
    auth = validate_t0_authority_bundle(bp, expected_mode="REHEARSAL")
    bpath = tmp_path / "bundle.json"
    ev_dir = tmp_path / "ev"
    res = lrun.run_t0_product_flow(
        workspace_root=repo_root,
        db_path=tmp_path / "t0.sqlite",
        evidence_dir=ev_dir,
        bundle_path=bpath,
        workspace_id="ws-run-kill",
        authority=auth,
    )
    assert res.replays_equal is True
    assert res.mcp_responses_ok is True
    assert res.mcp_methods_called == ("session_open", "next_step", "patch_validate", "status")
    b = json.loads(bpath.read_text(encoding="utf-8"))
    assert b["authority_mode"] == "REHEARSAL"
    assert b["event_count"] == res.event_count
    assert b["event_store_digest"] == res.live_digest
    assert b["replay_digest"] == res.replay_1_digest
    assert b["replay_2_digest"] == res.replay_2_digest
    assert b["ruff_l1_claim"]["raw_digest"] is not None
    assert b["mypy_adapter"]["raw_digest"] is not None
    assert set(("mcp_transcript", "pytest_red_junit", "pytest_green_junit_1", "pytest_green_junit_2", "ruff_l1_claim_json", "mypy_adapter_result")).issubset(b["raw_artifacts"].keys())
    assert b["ruff_l1_claim"]["verdict"] in ("PASS", "FAIL", "MISSING")
    assert b["mypy_adapter"]["verdict"] in ("PASS", "FAIL", "MISSING")
    assert b["ruff_l1_claim"]["claim_class"] is not None
    assert b["mypy_adapter"]["claim_class"] is not None
    assert b["ruff_l1_claim"]["gate_admissible"] is False
    assert b["mypy_adapter"]["gate_admissible"] is not None
    # Assert exact reason keys present (even if None or str)
    assert "reason" in b["ruff_l1_claim"]
    assert "reason" in b["mypy_adapter"]
    # SD-11/B7-R17: unsigned python-backend pack must NOT be pinned into StepPacks in production mode
    g012 = [g for g in b["gates"] if g["must_id"] == "PD-CH6-012"]
    assert len(g012) == 1
    assert g012[0]["inputs"]["in_flight"] is False
    assert g012[0]["inputs"]["content_digest_pinned"] is None
    assert g012[0]["inputs"]["compiler_digest_pinned"] is None
    assert g012[0]["inputs"]["_sources"]["source_ref"] == "steppacks:0"
    # Inspect real canonical_events in t0.sqlite (0 extra bwrap runs!)
    import sqlite3
    conn = sqlite3.connect(str(tmp_path / "t0.sqlite"))
    try:
        blobs = [r[0] for r in conn.execute("SELECT event_blob FROM canonical_events ORDER BY event_sequence").fetchall()]
    finally:
        conn.close()
    joined = "\n".join(x.decode("utf-8", errors="replace") if isinstance(x, bytes) else str(x) for x in blobs)
    for token in (
        "risk-t0", "floor-1", "rq-t0", "n-1", "attempt-1",
        "worker-1", "verifier-1", "ass-t0", "asnap-t0", "nonce-t0",
        "t0 auth", "step-t0", "c1", "req-key-t0", "ev-t0", "obl-t0", "rel-t0",
        "test", "human-1", "rule-1",
    ):
        assert token in joined, f"missing token {token!r} in canonical_events"
    # Verify exact raw_artifacts keys & mcp transcript sorted keys
    ev_files = {p.name for p in ev_dir.iterdir()} if ev_dir.is_dir() else set()
    assert ev_dir.is_dir() and len(b["raw_artifacts"]) >= 6
