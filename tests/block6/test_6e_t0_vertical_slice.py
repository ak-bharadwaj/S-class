"""Block 6 PR 6e-1/6e-4: T0 vertical slice via real kernel stdio MCP server (zero mocks)."""
from __future__ import annotations

import json
import os
import pathlib
import subprocess
import sys

import pytest

_ROOT = pathlib.Path(__file__).resolve().parents[2]
for _p in (str(_ROOT / "10-CONFORMANCE"), str(_ROOT / "20-RUNTIME")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import sclass_runtime_v6_0_1 as R
import sclass_semantics_v6_0_1 as S
from tests.remediation.test_e_sem_6_e_run_6_public_api import _public_bootstrap, _state_digest

from sclass.cli import main as cli_main
from sclass.lifecycle.collectors.digests import digest_bytes
from sclass.lifecycle.run import run_t0_vertical_slice
from sclass.lifecycle.t0_target import normalize_repo_relpath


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
    # Str subclass must be rejected (L12)
    class SubStr(str):
        pass
    with pytest.raises(TypeError, match="exact str"):
        normalize_repo_relpath(SubStr("a/b.py"))
    # Non-alpha drive prefix ':' is allowed as normal path segment
    assert normalize_repo_relpath("1:2/a.py") == "1:2/a.py"


def test_6e_t0_red_on_stub_then_green_with_patch(tmp_path: pathlib.Path) -> None:
    """Demonstrate genuine failing test before the t0_target patch and passing after."""
    wt = tmp_path / "t0_wt"
    wt.mkdir()
    target = wt / "t0_target.py"
    test_file = wt / "test_target.py"
    test_file.write_text(
        "from t0_target import normalize_repo_relpath\n"
        "def test_norm():\n"
        "    assert normalize_repo_relpath('a//b///c.py') == 'a/b/c.py'\n",
        encoding="utf-8",
    )
    # Base stub returns raw unchanged -> genuine red
    target.write_text("def normalize_repo_relpath(raw: str) -> str:\n    return raw\n", encoding="utf-8")
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "PYTHONPATH": str(wt)}
    red = subprocess.run([sys.executable, "-B", "-m", "pytest", "-q", "-p", "no:cacheprovider", str(test_file)], cwd=wt, env=env, capture_output=True, text=True)
    assert red.returncode == 1 and "AssertionError" in red.stdout
    # Apply real t0_target.py -> green
    real_src = (_ROOT / "src/sclass/lifecycle/t0_target.py").read_text(encoding="utf-8")
    target.write_text(real_src, encoding="utf-8")
    green = subprocess.run([sys.executable, "-B", "-m", "pytest", "-q", "-p", "no:cacheprovider", str(test_file)], cwd=wt, env=env, capture_output=True, text=True)
    assert green.returncode == 0


def test_6e_t0_vertical_slice_mcp_and_double_replay(tmp_path: pathlib.Path) -> None:
    env = _public_bootstrap(tmp_path, "t0_slice.sqlite", [sys.executable, "-c", "print('t0')"], request_id="req-t0")
    store: R.SQLiteEventStore = env["store"]
    ws: str = env["ws"]
    db_path = tmp_path / "t0_slice.sqlite"
    ev_dir = tmp_path / "evidence"
    bundle_path = tmp_path / "t0_bundle.json"

    st_live = store._load_canonical_state(ws)
    d_live = _state_digest(st_live)
    d_rep1 = _state_digest(store.replay(ws))
    d_rep2 = _state_digest(store.replay(ws))
    assert d_live == d_rep1 == d_rep2

    events = tuple(store.read(ws, 1, store.head(ws).sequence))
    pytest_out = subprocess.run(
        [sys.executable, "-B", "-m", "pytest", "-q", "-p", "no:cacheprovider", str(_ROOT / "tests/block6/test_6e_owner_run.py")],
        cwd=_ROOT,
        capture_output=True,
        text=True,
    )
    assert pytest_out.returncode == 0
    res = run_t0_vertical_slice(
        workspace_root=_ROOT,
        db_path=db_path,
        evidence_dir=ev_dir,
        bundle_path=bundle_path,
        workspace_id=ws,
        authority_mode="REHEARSAL",
        events=events,
        live_state_digest=d_live,
        replay_1_digest=d_rep1,
        replay_2_digest=d_rep2,
        tool_outputs={"pytest_stdout": pytest_out.stdout.encode("utf-8")},
        gate_records=[{"must_id": "PD-CH2-056", "state": "SATISFIED", "inputs": {"target_snapshot_resolved": True, "index_coverage_ratio": 1.0, "high_impact_unknowns_resolved": True, "min_index_coverage": 1.0}, "output": {"state": "SATISFIED"}, "authority_mode": "REHEARSAL"}],
    )
    assert res.authority_mode == "REHEARSAL"
    assert res.mcp_methods_called == ("session_open", "next_step", "patch_validate", "status")
    assert res.mcp_responses_ok is True
    assert res.replays_equal is True
    assert res.live_digest == res.replay_1_digest == res.replay_2_digest == res.export_digest
    assert res.event_count == len(events) > 0
    assert "mcp_transcript" in res.raw_artifact_digests
    assert "pytest_stdout" in res.raw_artifact_digests
    assert digest_bytes(bundle_path.read_bytes()) == res.bundle_sha256

    from tools.b6_no_fabrication_scan import scan_bundle
    ok_scan, scan_errs = scan_bundle(bundle_path, ev_dir)
    assert ok_scan is True and scan_errs == [], scan_errs
    saved = json.loads(bundle_path.read_text(encoding="utf-8"))
    assert saved["authority_mode"] == "REHEARSAL"
    assert saved["replay_digest"] == d_live

    # Reject invalid authority_mode and AUTHORITATIVE without owner bundle
    with pytest.raises(ValueError, match="invalid authority_mode"):
        run_t0_vertical_slice(
            workspace_root=_ROOT, db_path=db_path, evidence_dir=ev_dir, bundle_path=bundle_path,
            workspace_id=ws, authority_mode="BOGUS",
            live_state_digest=d_live, replay_1_digest=d_rep1, replay_2_digest=d_rep2,
        )
    with pytest.raises(FileNotFoundError, match="AUTHORITATIVE mode requires"):
        run_t0_vertical_slice(
            workspace_root=_ROOT, db_path=db_path, evidence_dir=ev_dir, bundle_path=bundle_path,
            workspace_id=ws, authority_mode="AUTHORITATIVE", authority_bundle_path=tmp_path / "missing.json",
            live_state_digest=d_live, replay_1_digest=d_rep1, replay_2_digest=d_rep2,
        )

    # CLI `sclass t0 run --rehearsal` succeeds; missing authoritative exits 2
    wt_cli = tmp_path / "cli_ws"
    wt_cli.mkdir()
    cli_main(["--db", str(db_path), "--workspace", ws, "t0", "run", "--workspace", str(wt_cli), "--authority", str(tmp_path / "rehearsal.json"), "--rehearsal"])
    assert (wt_cli / ".sclass" / "t0_audit_bundle.json").is_file()
    with pytest.raises(SystemExit) as exc_info:
        cli_main(["--db", str(db_path), "--workspace", ws, "t0", "run", "--workspace", str(wt_cli), "--authority", str(tmp_path / "missing_owner.json")])
    assert exc_info.value.code == 2


def test_6e_run_survivor_kills(tmp_path: pathlib.Path) -> None:
    from dataclasses import FrozenInstanceError
    import io
    from types import SimpleNamespace
    from sclass.lifecycle.collectors.raw import RawArtifactStore
    from sclass.lifecycle.run import T0RunResult, _mcp_rpc, drive_stdio_mcp_script

    # Frozen T0RunResult (run-M0001)
    tr = T0RunResult("REHEARSAL", "ws", ("a",), True, {}, "b", "s", 1, "l", "r1", "r2", "e", True)
    with pytest.raises(FrozenInstanceError):
        tr.authority_mode = "X"  # type: ignore[misc]

    # _mcp_rpc exact JSON-RPC 2.0 envelope + EOF RuntimeError
    written = io.StringIO()
    fake_proc = SimpleNamespace(stdin=written, stdout=io.StringIO('{"jsonrpc":"2.0","id":7,"result":{"ok":true}}\n'))
    out = _mcp_rpc(fake_proc, 7, "ping", {"k": "v"})  # type: ignore[arg-type]
    assert out == {"jsonrpc": "2.0", "id": 7, "result": {"ok": True}}
    assert json.loads(written.getvalue()) == {"jsonrpc": "2.0", "id": 7, "method": "ping", "params": {"k": "v"}}
    eof_proc = SimpleNamespace(stdin=io.StringIO(), stdout=io.StringIO(""))
    with pytest.raises(RuntimeError, match="MCP server closed stdout during ping"):
        _mcp_rpc(eof_proc, 1, "ping", {})  # type: ignore[arg-type]

    # Scripted MCP echo server verifies exact 4 JSON-RPC requests & session_id threading
    log_path = tmp_path / "mcp_log.jsonl"
    echo_script = tmp_path / "echo_mcp.py"
    echo_script.write_text(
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
    # Run drive_stdio_mcp_script against a fake sclass.mcp package dir via PYTHONPATH
    pkg = tmp_path / "sclass" / "mcp"
    pkg.mkdir(parents=True)
    (tmp_path / "sclass" / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "__main__.py").write_text(echo_script.read_text(encoding="utf-8"), encoding="utf-8")
    wrapper = tmp_path / "py_wrap.sh"
    wrapper.write_text(f"#!/bin/sh\nPYTHONPATH={str(tmp_path)!r} exec {sys.executable} \"$@\"\n", encoding="utf-8")
    wrapper.chmod(0o755)
    called, resps = drive_stdio_mcp_script(workspace_root=tmp_path, db_path=tmp_path / "d.sqlite", workspace_id="ws-echo", python_exe=str(wrapper))
    assert called == ("session_open", "next_step", "patch_validate", "status")
    assert len(resps) == 4
    sent = [json.loads(l) for l in log_path.read_text(encoding="utf-8").splitlines()]
    assert sent == [
        {"id": 1, "jsonrpc": "2.0", "method": "session_open", "params": {"client_name": "t0-scripted-client", "workspace_id": "ws-echo"}},
        {"id": 2, "jsonrpc": "2.0", "method": "next_step", "params": {"session_id": "sess-42", "workspace_id": "ws-echo"}},
        {"id": 3, "jsonrpc": "2.0", "method": "patch_validate", "params": {"changed_files": ["src/sclass/lifecycle/t0_target.py"], "session_id": "sess-42", "workspace_id": "ws-echo"}},
        {"id": 4, "jsonrpc": "2.0", "method": "status", "params": {"session_id": "sess-42", "workspace_id": "ws-echo"}},
    ]

    # Verify default authority_mode="REHEARSAL", AUTHORITATIVE None rejected, transcript keys sorted, event_count stored
    ev_dir = tmp_path / "ev2"
    bp = tmp_path / "b2.json"
    d = digest_bytes(b"state")
    res_def = run_t0_vertical_slice(
        workspace_root=_ROOT, db_path=tmp_path / "d2.sqlite", evidence_dir=ev_dir, bundle_path=bp,
        workspace_id="ws-def", events=("e1", "e2"),
        live_state_digest=d, replay_1_digest=d, replay_2_digest=d,
    )
    assert res_def.authority_mode == "REHEARSAL"
    assert res_def.mcp_responses_ok is True
    saved = json.loads(bp.read_text(encoding="utf-8"))
    assert saved["event_count"] == 2
    transcript = RawArtifactStore(ev_dir).load_bytes(res_def.raw_artifact_digests["mcp_transcript"]).decode("utf-8")
    t_obj = json.loads(transcript)
    assert list(t_obj.keys()) == ["called", "responses"]
    assert transcript == json.dumps(t_obj, sort_keys=True)
    with pytest.raises(FileNotFoundError, match="AUTHORITATIVE mode requires"):
        run_t0_vertical_slice(
            workspace_root=_ROOT, db_path=tmp_path / "d2.sqlite", evidence_dir=ev_dir, bundle_path=bp,
            workspace_id="ws-def", authority_mode="AUTHORITATIVE", authority_bundle_path=None,
            live_state_digest=d, replay_1_digest=d, replay_2_digest=d,
        )


def test_6e_run_final_kills(tmp_path: pathlib.Path) -> None:
    from sclass.lifecycle.run import _is_mcp_batch_ok, drive_stdio_mcp_script

    # _is_mcp_batch_ok kills all bool_op_swap mutants
    assert _is_mcp_batch_ok([{"id": 1}, {"id": 2}, {"id": 3}, {"id": 4}]) is True
    assert _is_mcp_batch_ok([{"id": 1}, {"id": 2}, {"id": 3}]) is False
    assert _is_mcp_batch_ok([{"id": 1}, {"id": 2}, {"id": 3}, {}]) is False
    assert _is_mcp_batch_ok([{"id": 1}, {"id": 2}, {"id": 3}, "bad"]) is False

    # Non-mapping result from session_open falls back to empty session_id (kills M0027)
    log_path = tmp_path / "mcp_log_nm.jsonl"
    pkg = tmp_path / "sclass_nm" / "sclass" / "mcp"
    pkg.mkdir(parents=True)
    (tmp_path / "sclass_nm" / "sclass" / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "__main__.py").write_text(
        "import json, sys\n"
        f"log = open({str(log_path)!r}, 'w', encoding='utf-8')\n"
        "for line in sys.stdin:\n"
        "    req = json.loads(line)\n"
        "    log.write(json.dumps(req, sort_keys=True) + '\\n')\n"
        "    res = 'not-a-mapping' if req['method'] == 'session_open' else {'ok': True}\n"
        "    sys.stdout.write(json.dumps({'jsonrpc': '2.0', 'id': req['id'], 'result': res}) + '\\n')\n"
        "    sys.stdout.flush()\n"
        "log.close()\n",
        encoding="utf-8",
    )
    wrapper = tmp_path / "py_nm.sh"
    wrapper.write_text(f"#!/bin/sh\nPYTHONPATH={str(tmp_path / 'sclass_nm')!r} exec {sys.executable} \"$@\"\n", encoding="utf-8")
    wrapper.chmod(0o755)
    drive_stdio_mcp_script(workspace_root=tmp_path, db_path=tmp_path / "dnm.sqlite", workspace_id="ws-nm", python_exe=str(wrapper))
    sent = [json.loads(l) for l in log_path.read_text(encoding="utf-8").splitlines()]
    assert sent[1]["params"]["session_id"] == ""

    # AUTHORITATIVE mode with an existing bundle file succeeds (kills M0061)
    auth_file = tmp_path / "owner_auth.json"
    auth_file.write_text('{"owner": "ak"}', encoding="utf-8")
    d = digest_bytes(b"auth-state")
    res_auth = run_t0_vertical_slice(
        workspace_root=_ROOT, db_path=tmp_path / "da.sqlite", evidence_dir=tmp_path / "eva",
        bundle_path=tmp_path / "ba.json", workspace_id="ws-auth",
        authority_mode="AUTHORITATIVE", authority_bundle_path=auth_file,
        live_state_digest=d, replay_1_digest=d, replay_2_digest=d,
    )
    assert res_auth.authority_mode == "AUTHORITATIVE"
