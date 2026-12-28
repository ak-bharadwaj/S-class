"""Block 6 PR 6e-2: owner-only runner refuses to execute without Ak's keys/approvals."""
from __future__ import annotations

import json
import pathlib

from tools.t0_owner_run import main as owner_main, validate_owner_inputs


def test_6e_owner_run_refuses_without_keys(tmp_path: pathlib.Path) -> None:
    missing_k = tmp_path / "keys.json"
    missing_a = tmp_path / "approvals.json"
    assert owner_main(["--keys", str(missing_k), "--approvals", str(missing_a), "--workspace", str(tmp_path), "--db", str(tmp_path / "x.sqlite")]) == 2

    missing_k.write_text(json.dumps({"k1": "pub"}), encoding="utf-8")
    ok, msg = validate_owner_inputs(missing_k, missing_a)
    assert ok is False and "BLOCKED_ON_HUMAN" in msg

    missing_a.write_text(json.dumps({"a1": "sig"}), encoding="utf-8")
    assert owner_main(["--keys", str(missing_k), "--approvals", str(missing_a), "--workspace", str(tmp_path), "--db", str(tmp_path / "x.sqlite")]) == 0
