"""Block 6 PR 6e-1/6e-4 / D-2: single real T0 product flow shared by CLI and tests.

Zero kernel mocks (L1). Ephemeral Ed25519 keys come exclusively from tests/helpers/block6_authority.py (L11).
"""
from __future__ import annotations

import json
import pathlib
import sqlite3
import subprocess
import sys

import pytest

_ROOT = pathlib.Path(__file__).resolve().parents[2]
for _p in (str(_ROOT / "10-CONFORMANCE"), str(_ROOT / "20-RUNTIME"), str(_ROOT / "src")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from sclass.lifecycle.collectors.digests import digest_bytes
from sclass.lifecycle.collectors.raw import RawArtifactStore
from sclass.lifecycle.run import (
    replay_from_genesis_twice,
    run_t0_product_flow,
)
from sclass.lifecycle.t0_authority import (
    T0AuthorityError,
    approval_signing_preimage,
    validate_t0_authority_bundle,
)
from sclass.lifecycle.t0_target import normalize_repo_relpath
from tests.helpers.block6_authority import make_ephemeral_keyring
from tools.b6_no_fabrication_scan import scan_bundle


def _write_rehearsal_bundle(
    target_dir: pathlib.Path,
    *,
    authority_mode: str = "REHEARSAL",
    signer_actor_kind: str = "HUMAN",
    bad_sig: bool = False,
    omit_signing_keys: bool = False,
    scope: str = "t0-run",
) -> pathlib.Path:
    target_dir.mkdir(parents=True, exist_ok=True)
    kr = make_ephemeral_keyring()
    dig = digest_bytes(b"t0-approval-scope")
    pre = approval_signing_preimage(
        approval_id="apr-t0-1",
        digest=dig,
        scope=scope,
        signer_actor_kind=signer_actor_kind,
        signer_key_id=kr.human_id,
        signer_principal_id="human-1",
    )
    sig = bytearray(kr.human_priv.sign(pre))
    if bad_sig:
        sig[0] ^= 0x55
    body: dict[str, object] = {
        "schema_version": "1.0",
        "authority_mode": authority_mode,
        "trusted_keys": [
            {
                "key_id": kr.human_id,
                "trust_root": kr.trust_root,
                "principal_id": "human-1",
                "actor_kind": "HUMAN",
                "status": "ACTIVE",
                "public_key_hex": kr.human_priv.public_key().public_bytes_raw().hex(),
            },
            {
                "key_id": "auth-k",
                "trust_root": kr.trust_root,
                "principal_id": "auth-k",
                "actor_kind": "AUTHORITY",
                "status": "ACTIVE",
                "public_key_hex": kr.worker_priv.public_key().public_bytes_raw().hex(),
            },
        ],
        "approvals": [
            {
                "approval_id": "apr-t0-1",
                "signer_principal_id": "human-1",
                "signer_key_id": kr.human_id,
                "signer_actor_kind": signer_actor_kind,
                "scope": scope,
                "digest": dig,
                "signature_hex": bytes(sig).hex(),
            }
        ],
    }
    if not omit_signing_keys:
        body["signing_keys"] = {
            "human": kr.human_priv.private_bytes_raw().hex(),
            "auth": kr.worker_priv.private_bytes_raw().hex(),
            "verifier": kr.verifier_priv.private_bytes_raw().hex(),
            "assessor": kr.assessor_priv.private_bytes_raw().hex(),
        }
    bp = target_dir / "authority_bundle.json"
    bp.write_text(json.dumps(body, sort_keys=True), encoding="utf-8")
    return bp


def test_t0_target_normalize_repo_relpath_and_negatives() -> None:
    assert normalize_repo_relpath("src/sclass/lifecycle/t0_target.py") == "src/sclass/lifecycle/t0_target.py"
    assert normalize_repo_relpath("a//b///c.py") == "a/b/c.py"
    assert normalize_repo_relpath("dir/file.py/") == "dir/file.py"
    with pytest.raises(TypeError, match="exact str"):
        normalize_repo_relpath(b"a/b.py")  # type: ignore[arg-type]
    for bad in ("", "   ", "a\x00b.py", "a\\b.py", "/etc/passwd", "C:/foo.py", "C:", "///", "./a.py", "."):
        with pytest.raises(ValueError):
            normalize_repo_relpath(bad)
    with pytest.raises(ValueError, match=r"traversal segment rejected: \.\."):
        normalize_repo_relpath("a/../b.py")

    class SubStr(str):
        pass

    with pytest.raises(TypeError, match="exact str"):
        normalize_repo_relpath(SubStr("a/b.py"))
    assert normalize_repo_relpath("1:2/a.py") == "1:2/a.py"


def test_6e_d2_negative_authority_cases_exit_2_blocked_on_human(tmp_path: pathlib.Path) -> None:
    """Every invalid/missing/empty/agent/bad-sig/mode-mismatched authority bundle exits 2 with BLOCKED_ON_HUMAN."""
    ws = tmp_path / "repo"
    ws.mkdir()
    db = tmp_path / "neg.sqlite"

    cases: list[tuple[str, pathlib.Path, bool]] = []
    cases.append(("missing_file", tmp_path / "absent.json", False))

    empty_f = tmp_path / "empty.json"
    empty_f.write_text("", encoding="utf-8")
    cases.append(("empty_file", empty_f, False))

    braces_f = tmp_path / "braces.json"
    braces_f.write_text("{}", encoding="utf-8")
    cases.append(("empty_object", braces_f, False))

    bad_json_f = tmp_path / "bad_json.json"
    bad_json_f.write_text("{not-json", encoding="utf-8")
    cases.append(("malformed_json", bad_json_f, False))

    wrong_type_f = tmp_path / "wrong_type.json"
    wrong_type_f.write_text('["a", "b"]', encoding="utf-8")
    cases.append(("wrong_type_top_level", wrong_type_f, False))

    bad_sig_f = _write_rehearsal_bundle(tmp_path / "bad_sig", authority_mode="AUTHORITATIVE", bad_sig=True)
    cases.append(("bad_signature", bad_sig_f, False))

    agent_f = _write_rehearsal_bundle(tmp_path / "agent", authority_mode="AUTHORITATIVE", signer_actor_kind="AGENT")
    cases.append(("agent_signed_approval", agent_f, False))

    no_keys_f = tmp_path / "no_keys" / "bundle.json"
    no_keys_f.parent.mkdir()
    no_keys_f.write_text(json.dumps({"schema_version": "1.0", "authority_mode": "AUTHORITATIVE", "trusted_keys": [], "approvals": []}), encoding="utf-8")
    cases.append(("missing_keys", no_keys_f, False))

    rehearsal_f = _write_rehearsal_bundle(tmp_path / "reh_as_auth", authority_mode="REHEARSAL")
    cases.append(("rehearsal_without_flag", rehearsal_f, False))

    auth_as_reh_f = _write_rehearsal_bundle(tmp_path / "auth_as_reh", authority_mode="AUTHORITATIVE")
    cases.append(("auth_with_rehearsal_flag", auth_as_reh_f, True))

    no_signers_f = _write_rehearsal_bundle(tmp_path / "no_signers", authority_mode="AUTHORITATIVE", omit_signing_keys=True)
    cases.append(("missing_live_signing_keys", no_signers_f, False))

    for label, path, use_reh in cases:
        argv = [sys.executable, "-m", "sclass.cli", "--db", str(db), "--workspace", f"ws-{label}", "t0", "run", "--workspace", str(ws), "--authority", str(path)]
        if use_reh:
            argv.append("--rehearsal")
        proc = subprocess.run(argv, capture_output=True, text=True, cwd=_ROOT)
        assert proc.returncode == 2, f"{label}: expected rc=2, got {proc.returncode} stdout={proc.stdout!r} stderr={proc.stderr!r}"
        assert "BLOCKED_ON_HUMAN" in proc.stderr, f"{label}: expected BLOCKED_ON_HUMAN in stderr, got {proc.stderr!r}"
        assert "AUTHORITATIVE mcp_ok=True" not in proc.stdout, f"{label}: falsely claimed AUTHORITATIVE"


def test_6e_t0_product_flow_real_path_double_replay_and_tamper(tmp_path: pathlib.Path) -> None:
    """Calls the exact same run_t0_product_flow as the CLI twice in rehearsal + verifies tamper detection."""
    bp = _write_rehearsal_bundle(tmp_path / "auth", authority_mode="REHEARSAL")
    auth = validate_t0_authority_bundle(bp, expected_mode="REHEARSAL")

    # Run 1 (direct product flow)
    db1 = tmp_path / "run1.sqlite"
    ev1 = tmp_path / "ev1"
    out1 = tmp_path / "b1.json"
    res1 = run_t0_product_flow(
        workspace_root=_ROOT, db_path=db1, evidence_dir=ev1, bundle_path=out1,
        workspace_id="ws-t0-1", authority=auth,
    )
    assert res1.authority_mode == "REHEARSAL"
    assert res1.event_count > 10
    assert res1.mcp_responses_ok is True
    assert res1.mcp_methods_called == ("session_open", "next_step", "patch_validate", "status")
    assert res1.live_digest == res1.replay_1_digest == res1.replay_2_digest
    assert res1.replays_equal is True
    assert set(res1.raw_artifact_digests.keys()) == {
        "pytest_red_junit",
        "pytest_green_junit_1",
        "pytest_green_junit_2",
        "t0_red_result",
        "t0_green_result_1",
        "t0_green_result_2",
        "t0_exec_outcome",
        "mcp_transcript",
        "ruff_l1_claim_json",
        "mypy_adapter_result",
    }
    ok, errs = scan_bundle(out1, ev1)
    assert ok is True and errs == [], errs

    # Verify every gate record in bundle["gates"] has non-empty derived inputs + _sources matching stored raw artifacts
    b1 = json.loads(out1.read_text(encoding="utf-8"))
    gates1 = b1["gates"]
    assert len(gates1) >= 44  # all P1..P11 MUSTs
    by_mid = {g["must_id"]: g for g in gates1}
    for g in gates1:
        assert isinstance(g["inputs"], dict) and g["inputs"], f"{g['must_id']}: empty inputs"
        srcs = g["inputs"].get("_sources")
        assert isinstance(srcs, dict) and srcs, f"{g['must_id']}: missing _sources"
    # Check 3 distinct digests in P7 and raw artifact references exist in RawArtifactStore
    p7_code_dig = by_mid["PD-CH2-044"]["inputs"]["current_code_digest"]
    p7_ev_dig = by_mid["PD-CH2-044"]["inputs"]["evidence_digest"]
    p7_raw_dig = by_mid["PD-CH4-002"]["inputs"]["raw_result_digest"]
    assert len({p7_code_dig, p7_ev_dig, p7_raw_dig}) == 3
    raw1 = RawArtifactStore(ev1)
    assert raw1.load_bytes(res1.raw_artifact_digests["pytest_red_junit"]).startswith(b"<")
    assert raw1.load_bytes(res1.raw_artifact_digests["pytest_green_junit_1"]) != b""
    assert raw1.load_bytes(res1.raw_artifact_digests["pytest_green_junit_2"]) != b""
    assert b1["authority_mode"] == "REHEARSAL"
    assert b1["event_store_digest"] == res1.live_digest
    assert b1["replay_2_digest"] == res1.replay_2_digest
    exec_obj = json.loads(raw1.load_bytes(res1.raw_artifact_digests["t0_exec_outcome"]).decode("utf-8"))
    assert set(exec_obj.keys()) == {"gate_result", "observation_id"}
    assert exec_obj["observation_id"] != ""
    mcp_obj = json.loads(raw1.load_bytes(res1.raw_artifact_digests["mcp_transcript"]).decode("utf-8"))
    assert mcp_obj["called"] == ["session_open", "next_step", "patch_validate", "status"]
    assert len(mcp_obj["responses"]) == 4
    red_obj = json.loads(raw1.load_bytes(res1.raw_artifact_digests["t0_red_result"]).decode("utf-8"))
    assert red_obj["verdict"] == "FAIL"
    g1_obj = json.loads(raw1.load_bytes(res1.raw_artifact_digests["t0_green_result_1"]).decode("utf-8"))
    g2_obj = json.loads(raw1.load_bytes(res1.raw_artifact_digests["t0_green_result_2"]).decode("utf-8"))
    assert g1_obj["verdict"] == "PASS" and g2_obj["verdict"] == "PASS"
    assert by_mid["PD-CH2-050"]["inputs"]["rerun_results"] == ["PASS", "PASS"]
    assert by_mid["PD-CH2-033"]["inputs"]["test_delta_seq"] < by_mid["PD-CH2-033"]["inputs"]["impl_delta_seq"]
    # Tampering a stored raw artifact makes no-fabrication scan FAIL
    red_hex = res1.raw_artifact_digests["pytest_red_junit"].split(":", 1)[1]
    red_blob = ev1 / red_hex
    orig_red = red_blob.read_bytes()
    red_blob.write_bytes(orig_red + b"x")
    bad_ok, bad_errs = scan_bundle(out1, ev1)
    assert bad_ok is False and any("hash mismatch" in e for e in bad_errs)
    red_blob.write_bytes(orig_red)

    # Run 2 (second rehearsal run -> equal replay digests on each run)
    db2 = tmp_path / "run2.sqlite"
    ev2 = tmp_path / "ev2"
    out2 = tmp_path / "b2.json"
    res2 = run_t0_product_flow(
        workspace_root=_ROOT, db_path=db2, evidence_dir=ev2, bundle_path=out2,
        workspace_id="ws-t0-2", authority=auth,
    )
    assert res2.event_count == res1.event_count
    assert res2.live_digest == res2.replay_1_digest == res2.replay_2_digest
    assert res2.replays_equal is True

    # Tamper one stored event in SQLite -> replay digest MUST differ (replays_equal False)
    conn = sqlite3.connect(str(db1))
    try:
        row = conn.execute(
            "SELECT event_id, event_blob FROM canonical_events WHERE workspace_id=? ORDER BY event_sequence LIMIT 1",
            ("ws-t0-1",),
        ).fetchone()
        assert row is not None
        eid, blob = row
        tampered = bytearray(blob)
        tampered[len(tampered) // 2] ^= 0x01
        conn.execute("UPDATE canonical_events SET event_blob=? WHERE event_id=?", (bytes(tampered), eid))
        conn.commit()
    finally:
        conn.close()
    # FO4 A8: tampered SQLite event fails loudly instead of returning a "REPLAY_ERROR:<hash>" sentinel.
    with pytest.raises(RuntimeError, match="replay_from_genesis_failed"):
        replay_from_genesis_twice(db1, "ws-t0-1")


def test_6e_cli_t0_run_rehearsal_reports_real_events_and_digests(tmp_path: pathlib.Path) -> None:
    """CLI t0 run --rehearsal drives run_t0_product_flow and reports non-zero events + real digests."""
    bp = _write_rehearsal_bundle(tmp_path / "cli_auth", authority_mode="REHEARSAL")
    import shutil
    ws = tmp_path / "cli_ws"
    ws.mkdir()
    shutil.copytree(_ROOT / "packs" / "python-backend", ws / "packs" / "python-backend")
    db = tmp_path / "cli_t0.sqlite"
    proc = subprocess.run(
        [
            sys.executable, "-m", "sclass.cli", "--db", str(db), "--workspace", "ws-cli-t0",
            "t0", "run", "--workspace", str(ws), "--authority", str(bp), "--rehearsal",
        ],
        capture_output=True, text=True, cwd=_ROOT,
    )
    assert proc.returncode == 0, f"stdout={proc.stdout!r} stderr={proc.stderr!r}"
    assert "T0 mode=REHEARSAL events=" in proc.stdout
    assert "events=0 " not in proc.stdout
    assert "mcp_ok=True replays_equal=True" in proc.stdout
    bundle_p = ws / ".sclass" / "t0_audit_bundle.json"
    bundle = json.loads(bundle_p.read_text(encoding="utf-8"))
    assert bundle["event_count"] > 10
    assert bundle["event_store_digest"] == bundle["replay_digest"] == bundle["replay_2_digest"]
    ok, errs = scan_bundle(bundle_p, ws / ".sclass" / "evidence")
    assert ok is True and errs == [], errs


def test_6e_run_helpers_and_low_level_validation(tmp_path: pathlib.Path) -> None:
    from sclass.lifecycle.run import _is_mcp_batch_ok, drive_stdio_mcp_script

    ok_batch = [
        {"id": 1, "result": {"result": "OK", "error": None, "resource_refs": ["sclass://session/sess-42"]}},
        {"id": 2, "result": {"result": "OK", "error": None, "resource_refs": []}},
        {"id": 3, "result": {"result": "OK", "error": None, "resource_refs": []}},
        {"id": 4, "result": {"result": "OK", "error": None, "resource_refs": []}},
    ]
    assert _is_mcp_batch_ok(ok_batch) is True
    assert _is_mcp_batch_ok([{"id": 1}, {"id": 2}, {"id": 3}, {"id": 4}]) is False
    assert _is_mcp_batch_ok([{"id": i, "error": {"code": -1}} for i in range(1, 5)]) is False
    assert _is_mcp_batch_ok([{"id": i, "result": {"status": "INVALID_REQUEST"}} for i in range(1, 5)]) is False
    assert _is_mcp_batch_ok([{"id": 1}, {"id": 2}, {"id": 3}]) is False
    assert _is_mcp_batch_ok([{"id": 1}, {"id": 2}, {"id": 3}, {}]) is False
    assert _is_mcp_batch_ok([{"id": 1}, {"id": 2}, {"id": 3}, "bad"]) is False

    # Missing authority bundle fails closed in run_t0_product_flow (replaces legacy run_t0_vertical_slice check)
    with pytest.raises(T0AuthorityError, match="ValidatedT0AuthorityBundle"):
        run_t0_product_flow(
            workspace_root=_ROOT, db_path=tmp_path / "d.sqlite", evidence_dir=tmp_path / "ev",
            bundle_path=tmp_path / "b.json", workspace_id="ws-def",
            authority=None,  # type: ignore[arg-type]
        )

    # Low-level MCP echo script check
    log_path = tmp_path / "mcp_log.jsonl"
    pkg = tmp_path / "sclass" / "mcp"
    pkg.mkdir(parents=True)
    (tmp_path / "sclass" / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "__main__.py").write_text(
        "import json, sys\n"
        f"log = open({str(log_path)!r}, 'w', encoding='utf-8')\n"
        "for line in sys.stdin:\n"
        "    req = json.loads(line)\n"
        "    log.write(json.dumps(req, sort_keys=True) + '\\n')\n"
        "    res = {'session_id': 'sess-42'} if req['method'] == 'session_open' else {'ok': True}\n"
        "    sys.stdout.write(json.dumps({'jsonrpc': '2.0', 'id': req['id'], 'result': res}) + '\\n')\n"
        "    sys.stdout.flush()\n"
        "log.close()\n",
        encoding="utf-8",
    )
    wrapper = tmp_path / "py_wrap.sh"
    wrapper.write_text(f"#!/bin/sh\nPYTHONPATH={str(tmp_path)!r} exec {sys.executable} \"$@\"\n", encoding="utf-8")
    wrapper.chmod(0o755)
    called, resps = drive_stdio_mcp_script(workspace_root=tmp_path, db_path=tmp_path / "d.sqlite", workspace_id="ws-echo", python_exe=str(wrapper))
    assert called == ("session_open", "next_step", "patch_validate", "status")
    assert len(resps) == 4
    reqs = [json.loads(ln) for ln in log_path.read_text(encoding="utf-8").splitlines()]
    assert reqs[2]["method"] == "patch_validate"
    assert reqs[2]["params"]["protocol_version"] == "1.0"
    assert reqs[2]["params"]["method"] == "patch_validate"
    assert reqs[2]["params"]["session_binding_ref"] == "sess-42"
    assert reqs[2]["params"]["payload"]["delta_ref"] == "src/sclass/lifecycle/t0_target.py"
    # Invalid authority type / invalid authority_mode rejected before running flow
    with pytest.raises(T0AuthorityError, match="ValidatedT0AuthorityBundle|authority"):
        run_t0_product_flow(
            workspace_root=_ROOT, db_path=tmp_path / "bad_a.sqlite",
            evidence_dir=tmp_path / "bad_ev", bundle_path=tmp_path / "bad_b.json",
            workspace_id="ws-bad", authority={"not": "a bundle"},  # type: ignore[arg-type]
        )
    # Pass ValidatedT0AuthorityBundle check via object.__new__ with bogus mode
    from sclass.lifecycle.t0_authority import ValidatedT0AuthorityBundle
    bogus = object.__new__(ValidatedT0AuthorityBundle)
    object.__setattr__(bogus, "authority_mode", "BOGUS")
    with pytest.raises(T0AuthorityError, match="invalid authority_mode"):
        run_t0_product_flow(
            workspace_root=_ROOT, db_path=tmp_path / "bad_m.sqlite",
            evidence_dir=tmp_path / "bad_ev2", bundle_path=tmp_path / "bad_b2.json",
            workspace_id="ws-bad-m", authority=bogus,
        )
    ev_dir = tmp_path / "ev2"
    RawArtifactStore(ev_dir).store_bytes(b"ok")
