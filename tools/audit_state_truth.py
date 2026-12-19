#!/usr/bin/env python3
"""PR-G AST Sweep: State-Truth & Resource-Release Audit over src/.

Finds:
1. Every except-block whose body mentions/records a terminal or OK state
   (CANCELLED, COMPLETED, EXITED, SATISFIED, PASS, OK, or `return True`).
2. Every call/reference releasing a lease, reservation, authority, process, or worktree
   (LEASE_REVOKED, BUDGET_RELEASED, revoke*, release_*, rmtree, kill, killpg).

Writes or verifies product/STATE-TRUTH-AUDIT.csv (zero unreviewed entries).
"""
from __future__ import annotations

import argparse
import ast
import csv
import pathlib
from typing import Dict, List, Tuple

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
AUDIT_CSV = REPO_ROOT / "product" / "STATE-TRUTH-AUDIT.csv"

TERMINAL_OR_OK_NAMES = frozenset({"CANCELLED", "COMPLETED", "EXITED", "SATISFIED", "PASS", "OK"})
RELEASE_TOKENS = ("LEASE_REVOKED", "BUDGET_RELEASED", "rmtree", "killpg", "kill")


def _is_release_name(name: str) -> bool:
    if name in RELEASE_TOKENS:
        return True
    if name.startswith("revoke") or name.startswith("release_"):
        return True
    return False


def _scan_file_node(
    tree: ast.AST,
    rel: str,
    seen: set[Tuple[str, int, str, str]],
    rows: List[Dict[str, str]],
) -> None:
    for node in ast.walk(tree):
        if isinstance(node, ast.ExceptHandler):
            hits: List[str] = []
            for sub in ast.walk(node):
                if isinstance(sub, ast.Attribute) and sub.attr in TERMINAL_OR_OK_NAMES:
                    hits.append(sub.attr)
                elif isinstance(sub, ast.Constant) and isinstance(sub.value, str) and sub.value in TERMINAL_OR_OK_NAMES:
                    hits.append(sub.value)
                elif isinstance(sub, ast.Return) and isinstance(sub.value, ast.Constant) and sub.value.value is True:
                    hits.append("return True")
            for sym in sorted(set(hits)):
                key = (rel, node.lineno, "except_terminal_or_ok", sym)
                if key not in seen:
                    seen.add(key)
                    rows.append({
                        "file": rel,
                        "line": str(node.lineno),
                        "kind": "except_terminal_or_ok",
                        "symbol": sym,
                    })
        elif isinstance(node, ast.Attribute) and _is_release_name(node.attr):
            key = (rel, node.lineno, "release_or_kill", node.attr)
            if key not in seen:
                seen.add(key)
                rows.append({
                    "file": rel,
                    "line": str(node.lineno),
                    "kind": "release_or_kill",
                    "symbol": node.attr,
                })
        elif isinstance(node, ast.Name) and _is_release_name(node.id):
            key = (rel, node.lineno, "release_or_kill", node.id)
            if key not in seen:
                seen.add(key)
                rows.append({
                    "file": rel,
                    "line": str(node.lineno),
                    "kind": "release_or_kill",
                    "symbol": node.id,
                })


def scan_state_truth_sites(
    src_root: pathlib.Path = SRC_DIR,
    repo_root: pathlib.Path = REPO_ROOT,
    include_kernel_worker: bool = True,
) -> List[Dict[str, str]]:
    rows: List[Dict[str, str]] = []
    seen: set[Tuple[str, int, str, str]] = set()

    for py in sorted(src_root.rglob("*.py")):
        rel = py.relative_to(repo_root).as_posix()
        tree = ast.parse(py.read_text(encoding="utf-8"), filename=rel)
        _scan_file_node(tree, rel, seen, rows)

    if include_kernel_worker:
        rt_path = repo_root / "20-RUNTIME" / "sclass_runtime_v6_0_1.py"
        if rt_path.exists():
            rel = rt_path.relative_to(repo_root).as_posix()
            rt_tree = ast.parse(rt_path.read_text(encoding="utf-8"), filename=rel)
            for node in rt_tree.body:
                if isinstance(node, ast.ClassDef) and node.name == "SubprocessWorker":
                    _scan_file_node(node, rel, seen, rows)

    rows.sort(key=lambda r: (r["file"], int(r["line"]), r["kind"], r["symbol"]))
    return rows


def load_audit_csv(path: pathlib.Path = AUDIT_CSV) -> Dict[Tuple[str, str, str, str], Dict[str, str]]:
    if not path.exists():
        return {}
    out: Dict[Tuple[str, str, str, str], Dict[str, str]] = {}
    with path.open("r", encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            key = (row["file"], row["line"], row["kind"], row["symbol"])
            out[key] = row
    return out


def verify_state_truth_audit(
    src_root: pathlib.Path = SRC_DIR,
    repo_root: pathlib.Path = REPO_ROOT,
    csv_path: pathlib.Path = AUDIT_CSV,
) -> Dict[str, object]:
    scanned = scan_state_truth_sites(src_root, repo_root)
    existing = load_audit_csv(csv_path)
    unreviewed = []
    for r in scanned:
        key = (r["file"], r["line"], r["kind"], r["symbol"])
        ent = existing.get(key)
        if ent is None or not ent.get("disposition", "").strip() or ent.get("disposition") == "UNREVIEWED":
            unreviewed.append(key)
    scanned_keys = {(r["file"], r["line"], r["kind"], r["symbol"]) for r in scanned}
    stale = sorted(k for k in existing if k not in scanned_keys)
    return {
        "ok": not unreviewed and not stale,
        "total": len(scanned),
        "reviewed": len(scanned) - len(unreviewed),
        "unreviewed": unreviewed,
        "stale": stale,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--list", action="store_true", help="Print scanned rows")
    ap.add_argument("--check", action="store_true", help="Verify product/STATE-TRUTH-AUDIT.csv has 0 unreviewed and 0 stale rows")
    args = ap.parse_args()
    if args.list:
        rows = scan_state_truth_sites()
        print(f"TOTAL_SCANNED={len(rows)}")
        for r in rows:
            print(f"{r['file']}:{r['line']} | {r['kind']} | {r['symbol']}")
        return 0
    res = verify_state_truth_audit()
    print(f"STATE_TRUTH_AUDIT ok={res['ok']} total={res['total']} reviewed={res['reviewed']} unreviewed={len(res['unreviewed'])} stale={len(res['stale'])}")
    if not res["ok"]:
        for u in res["unreviewed"][:20]:
            print("  UNREVIEWED:", u)
        for s in res["stale"][:20]:
            print("  STALE:", s)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
