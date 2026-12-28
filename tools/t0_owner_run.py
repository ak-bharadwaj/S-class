#!/usr/bin/env python3
"""Authoritative T0 runner for the repository owner (Ak).

Reads Ak's signing key path and ApprovalRecord bundle path from CLI args.
Refuses to run when either is missing. Never generates keys.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys


def validate_owner_inputs(keys_path: pathlib.Path, approvals_path: pathlib.Path) -> tuple[bool, str]:
    if not keys_path.is_file():
        return False, f"BLOCKED_ON_HUMAN: missing owner trusted keys file: {keys_path}"
    if not approvals_path.is_file():
        return False, f"BLOCKED_ON_HUMAN: missing owner ApprovalRecord bundle: {approvals_path}"
    try:
        keys = json.loads(keys_path.read_text(encoding="utf-8"))
        approvals = json.loads(approvals_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return False, f"BLOCKED_ON_HUMAN: unreadable owner input JSON: {exc}"
    if not keys or not isinstance(keys, dict):
        return False, "BLOCKED_ON_HUMAN: owner keys file is empty or invalid"
    if not approvals or not isinstance(approvals, dict):
        return False, "BLOCKED_ON_HUMAN: owner ApprovalRecord bundle is empty or invalid"
    return True, "OK"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Authoritative S-Class T0 runner (owner keys required)")
    ap.add_argument("--keys", required=True, help="Path to owner trusted keys JSON (OWNER-DECISION I)")
    ap.add_argument("--approvals", required=True, help="Path to owner ApprovalRecord bundle JSON")
    ap.add_argument("--workspace", required=True, help="Target git worktree path")
    ap.add_argument("--db", required=True, help="SQLite authority database path")
    args = ap.parse_args(argv)
    ok, msg = validate_owner_inputs(pathlib.Path(args.keys), pathlib.Path(args.approvals))
    if not ok:
        print(msg, file=sys.stderr)
        return 2
    print("OWNER_INPUTS_VALIDATED: ready for authoritative T0 run (not auto-executed by builder).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
