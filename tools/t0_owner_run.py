#!/usr/bin/env python3
"""Authoritative T0 runner for the repository owner (Ak) (D-2).

Reuses the strict cryptographic validators in `sclass.lifecycle.t0_authority` and runs
the exact same `run_t0_product_flow` product function as `sclass t0 run`.
Refuses with exit code 2 (`BLOCKED_ON_HUMAN`) on any missing, empty, malformed, unsigned,
bad-signature, agent-signed, or mode-mismatched input. Never generates keys.
"""
from __future__ import annotations

import argparse
import pathlib
import sys

_REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(_REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT / "src"))

from sclass.lifecycle.run import run_t0_product_flow  # noqa: E402
from sclass.lifecycle.t0_authority import (  # noqa: E402
    T0AuthorityError,
    validate_owner_key_and_approval_files,
    validate_t0_authority_bundle,
)


def validate_owner_inputs(keys_path: pathlib.Path, approvals_path: pathlib.Path) -> tuple[bool, str]:
    """Cryptographically validate owner trusted-keys and ApprovalRecord JSON files."""
    return validate_owner_key_and_approval_files(keys_path, approvals_path)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Authoritative S-Class T0 runner (owner keys required)")
    ap.add_argument("--keys", required=True, help="Path to owner trusted keys JSON (OWNER-DECISION I)")
    ap.add_argument("--approvals", required=True, help="Path to owner ApprovalRecord bundle JSON")
    ap.add_argument("--workspace", required=True, help="Target git worktree path")
    ap.add_argument("--db", required=True, help="SQLite authority database path")
    ap.add_argument("--bundle", default=None, help="Optional full owner authority bundle JSON to execute the T0 flow")
    ap.add_argument("--workspace-id", default="default", help="Workspace identifier")
    args = ap.parse_args(argv)

    ok, msg = validate_owner_inputs(pathlib.Path(args.keys), pathlib.Path(args.approvals))
    if not ok:
        print(msg, file=sys.stderr)
        return 2

    if args.bundle is None:
        print("OWNER_INPUTS_VALIDATED: pass --bundle <owner_authority_bundle.json> to execute authoritative T0 flow.")
        return 0

    ws_root = pathlib.Path(args.workspace).resolve()
    try:
        auth = validate_t0_authority_bundle(pathlib.Path(args.bundle), expected_mode="AUTHORITATIVE")
        res = run_t0_product_flow(
            workspace_root=ws_root,
            db_path=pathlib.Path(args.db),
            evidence_dir=ws_root / ".sclass" / "evidence",
            bundle_path=ws_root / ".sclass" / "t0_audit_bundle.json",
            workspace_id=args.workspace_id,
            authority=auth,
        )
    except T0AuthorityError as exc:
        print(str(exc), file=sys.stderr)
        return 2

    print(
        f"T0 mode={res.authority_mode} events={res.event_count} mcp_ok={res.mcp_responses_ok} "
        f"replays_equal={res.replays_equal} live={res.live_digest} "
        f"replay1={res.replay_1_digest} replay2={res.replay_2_digest} bundle={res.bundle_sha256}"
    )
    return 0 if (res.replays_equal and res.mcp_responses_ok) else 1


if __name__ == "__main__":
    raise SystemExit(main())
