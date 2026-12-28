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
    for bad in ("", "   ", "a\x00b.py", "a\\b.py", "/etc/passwd", "C:/foo.py", "///", "./a.py", "a/../b.py", "."):
        with pytest.raises(ValueError):
            normalize_repo_relpath(bad)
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
