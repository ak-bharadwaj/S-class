"""PR 6b-6 real-path closure: real pytest inside bwrap + adapter + rehearsal registry rejection."""
from __future__ import annotations

import json
import pathlib
import sys

import pytest

from sclass.qualification.adapters import pytest_adapter_v1, ruff_adapter_v1
from sclass.qualification.adapters.b6_common import sha256_bytes, run_in_bwrap
from tests.helpers.b6_rehearsal_registry import (
    RehearsalRegistryError,
    create_rehearsal_registry,
    tag_rehearsal_export,
    verify_production_export,
)


def test_6b_real_path_pytest_in_bwrap_and_rehearsal_rejected(tmp_path: pathlib.Path) -> None:
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "test_sample.py").write_text("def test_ok():\n    assert 1 + 1 == 2\n", encoding="utf-8")
    junit_path = ws / "junit.xml"
    proc = run_in_bwrap(
        [sys.executable, "-m", "pytest", "-q", f"--junitxml={junit_path}", str(ws / "test_sample.py")],
        cwd=ws,
        timeout_s=30,
        require_sandbox=True,
    )
    assert proc["ok"] is True, proc
    xml_bytes = junit_path.read_bytes()
    in_dig = "sha256:" + sha256_bytes(xml_bytes)
    snap_dig = "sha256:" + sha256_bytes(b"snap-6b")
    env = json.dumps({
        "protocol_version": "1.0",
        "request_id": "req-6b-real",
        "input_digest": in_dig,
        "target_snapshot_digest": snap_dig,
        "payload": {"junit_xml": xml_bytes.decode("utf-8"), "binary_digest": in_dig},
    })
    resp = pytest_adapter_v1.handle_request_text(env)
    assert resp["verdict"] == "PASS"
    assert resp["gate_admissible"] is True

    # Ruff is L1 claim only — never gate admissible
    ruff_env = json.dumps({
        "protocol_version": "1.0",
        "request_id": "req-6b-ruff",
        "input_digest": in_dig,
        "target_snapshot_digest": snap_dig,
        "payload": {"ruff_json": "[]"},
    })
    r_resp = ruff_adapter_v1.handle_request_text(ruff_env)
    assert r_resp["claim_class"] == "L1_CLAIM"
    assert r_resp["gate_admissible"] is False

    # Rehearsal registry helper tags exports REHEARSAL; production verifier rejects them
    reg = create_rehearsal_registry(tmp_path, ["pytest", "mypy", "coverage.py"])
    assert reg["authority_mode"] == "REHEARSAL"
    assert reg["adapters"]["pytest"]["status"] == "QUALIFIED"
    reh_export = tag_rehearsal_export({"authority_mode": "REHEARSAL", "gate_records": [{"authority_mode": "REHEARSAL"}]})
    with pytest.raises(RehearsalRegistryError):
        verify_production_export(reh_export)
    with pytest.raises(RehearsalRegistryError):
        verify_production_export({"authority_mode": "PRODUCTION", "gate_records": [{"authority_mode": "REHEARSAL"}]})
    assert verify_production_export({"authority_mode": "PRODUCTION", "gate_records": []}) is True


def test_rehearsal_export_rejected_by_production_verifier(tmp_path: pathlib.Path) -> None:
    reg = create_rehearsal_registry(tmp_path, ["pytest"])
    assert reg["authority_mode"] == "REHEARSAL"
    reh = tag_rehearsal_export({"authority_mode": "REHEARSAL", "gate_records": []})
    with pytest.raises(RehearsalRegistryError):
        verify_production_export(reh)


def test_engine_table_script_zero_blanks() -> None:
    import subprocess
    repo_root = pathlib.Path(__file__).resolve().parents[2]
    p = subprocess.run([sys.executable, str(repo_root / "tools/b6_engine_table.py")], cwd=repo_root, capture_output=True, text=True, check=True)
    rows = [ln for ln in p.stdout.splitlines() if ln.startswith("|") and not ln.startswith("| ---")]
    assert len(rows) == 11  # header + 10 engines
    for r in rows[1:]:
        cells = [c.strip() for c in r.strip("|").split("|")]
        assert len(cells) == 10 and all(cells), r
        assert "records_b6/" in cells[8], r
