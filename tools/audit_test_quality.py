#!/usr/bin/env python3
"""Test-Suite AST Quality Scanner & Guard (zero-assert, truthiness-only, UUT-patch).

Scans tests/, 10-CONFORMANCE/, and 20-RUNTIME/ for:
  - ZERO_ASSERT: test_* function with no ast.Assert and no pytest.raises/fail call.
  - TRUTHINESS_ONLY: test_* function with assertions but no exact comparison
    (==, !=, <, <=, >, >=, is, is not, in, not in) and no pytest.raises/fail call.
  - PATCH_UUT: monkeypatch.setattr or unittest.mock.patch/patch.object targeting
    sclass/LinuxExecutionBoundary/ExecutionGate.

Every finding MUST be fixed or justified in tests/TEST-QUALITY-JUSTIFICATIONS.csv
with a non-empty, reviewer-checkable one-line reason (unjustified=0, stale=0).
"""
from __future__ import annotations

import argparse
import ast
import csv
import io
import pathlib
from typing import Dict, List, Tuple

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
SCAN_ROOT_NAMES = ("tests", "10-CONFORMANCE", "20-RUNTIME")
SCAN_ROOTS = tuple(REPO_ROOT / name for name in SCAN_ROOT_NAMES)
OUT_CSV = REPO_ROOT / "product" / "TEST-QUALITY-AUDIT.csv"
JUSTIFICATIONS_CSV = REPO_ROOT / "tests" / "TEST-QUALITY-JUSTIFICATIONS.csv"
FIELDNAMES = ("kind", "file", "line", "test_name", "disposition", "reason")
JUST_FIELDNAMES = ("kind", "file", "line", "test_name", "reason")

PATCH_TARGET_TOKENS = ("sclass", "LinuxExecutionBoundary", "ExecutionGate")


def _has_real_comparison(assert_node: ast.Assert) -> bool:
    test = assert_node.test
    if isinstance(test, ast.Compare):
        return True
    if isinstance(test, ast.BoolOp):
        return any(isinstance(v, ast.Compare) for v in test.values)
    return False


def _is_raises_call(node: ast.AST) -> bool:
    if isinstance(node, ast.Call):
        fn = node.func
        if isinstance(fn, ast.Attribute) and fn.attr in ("raises", "fail"):
            return True
    return False


def _is_patch_uut_call(node: ast.AST) -> bool:
    if not isinstance(node, ast.Call) or not node.args:
        return False
    fn = node.func
    is_setattr = isinstance(fn, ast.Attribute) and fn.attr == "setattr"
    is_mock_patch = (isinstance(fn, ast.Name) and fn.id == "patch") or (
        isinstance(fn, ast.Attribute)
        and fn.attr in ("patch", "object")
        and "patch" in ast.unparse(fn)
    )
    if not (is_setattr or is_mock_patch):
        return False
    target = ast.unparse(node.args[0])
    return any(tok in target for tok in PATCH_TARGET_TOKENS)


def _disposition_for(kind: str, rel: str, name: str) -> tuple[str, str]:
    if rel.startswith("tests/guards/test_kernel_enum_guard.py"):
        return "PROTECTED-GUARD", "Protected guard test delegates exact checks to helper functions that raise AssertionError"
    if rel.startswith("10-CONFORMANCE/") or rel.startswith("20-RUNTIME/") or rel == "tests/conformance_ext/test_sclass_v6_0_1_property.py":
        return "FROZEN-TEST", "Frozen conformance/runtime test file (hash-locked in gate_frozen_diff.py); not edited without owner erratum"
    if kind == "PATCH_UUT":
        if "_proc_start_time_ns" in name or "pid_reuse" in name or "starttime" in name or "heartbeat" in name:
            return "JUSTIFIED-OS-MOCK", "Injects synthetic /proc starttime race / PID-reuse condition deterministically"
        if "bwrap" in name or "unavailable" in name:
            return "JUSTIFIED-OS-MOCK", "Simulates unavailable userns/bwrap host capability deterministically"
        return "UNJUSTIFIED-PATCH-UUT", "Patch targets internal UUT symbol; replace with external boundary mock or real fixture"
    if kind == "ZERO_ASSERT":
        return "UNJUSTIFIED-ZERO-ASSERT", "Add explicit assertion on observable outcome or justify in TEST-QUALITY-JUSTIFICATIONS.csv"
    return "UNJUSTIFIED-TRUTHINESS", "Replace truthiness assertion with exact comparison or justify in TEST-QUALITY-JUSTIFICATIONS.csv"


def _row_key(row: Dict[str, str]) -> Tuple[str, str, str, str]:
    return (row["kind"], row["file"], row["line"], row["test_name"])


def scan_file(py_path: pathlib.Path, rel: str) -> List[Dict[str, str]]:
    rows: List[Dict[str, str]] = []
    try:
        tree = ast.parse(py_path.read_text(encoding="utf-8"), filename=rel)
    except SyntaxError:
        return rows
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) or not node.name.startswith("test_"):
            continue
        asserts = [n for n in ast.walk(node) if isinstance(n, ast.Assert)]
        has_raises = any(_is_raises_call(n) for n in ast.walk(node))
        if not asserts and not has_raises:
            disp, reason = _disposition_for("ZERO_ASSERT", rel, node.name)
            rows.append({
                "kind": "ZERO_ASSERT",
                "file": rel,
                "line": str(node.lineno),
                "test_name": node.name,
                "disposition": disp,
                "reason": reason,
            })
        elif asserts and not has_raises and not any(_has_real_comparison(a) for a in asserts):
            disp, reason = _disposition_for("TRUTHINESS_ONLY", rel, node.name)
            rows.append({
                "kind": "TRUTHINESS_ONLY",
                "file": rel,
                "line": str(node.lineno),
                "test_name": node.name,
                "disposition": disp,
                "reason": reason,
            })
        for sub in ast.walk(node):
            if _is_patch_uut_call(sub):
                disp, reason = _disposition_for("PATCH_UUT", rel, node.name)
                rows.append({
                    "kind": "PATCH_UUT",
                    "file": rel,
                    "line": str(sub.lineno),
                    "test_name": node.name,
                    "disposition": disp,
                    "reason": reason,
                })
    return rows


def scan_root(repo_root: pathlib.Path) -> List[Dict[str, str]]:
    rows: List[Dict[str, str]] = []
    for name in SCAN_ROOT_NAMES:
        root = repo_root / name
        if not root.exists():
            continue
        for py in sorted(root.rglob("*.py")):
            if not (py.name.startswith("test_") or py.name.endswith("_test.py")):
                continue
            rel = py.relative_to(repo_root).as_posix()
            rows.extend(scan_file(py, rel))
    rows.sort(key=lambda r: (r["kind"], r["file"], int(r["line"]), r["test_name"]))
    return rows


def scan_test_quality() -> List[Dict[str, str]]:
    return scan_root(REPO_ROOT)


def load_justifications(path: pathlib.Path = JUSTIFICATIONS_CSV) -> Dict[Tuple[str, str, str, str], str]:
    if not path.exists():
        return {}
    out: Dict[Tuple[str, str, str, str], str] = {}
    with path.open(encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            key = _row_key(row)
            reason = (row.get("reason") or "").strip()
            out[key] = reason
    return out


def check_justifications(
    rows: List[Dict[str, str]],
    justifications: Dict[Tuple[str, str, str, str], str],
) -> Tuple[List[Dict[str, str]], List[Tuple[str, str, str, str]]]:
    finding_keys = {_row_key(r) for r in rows}
    unjustified = [r for r in rows if not justifications.get(_row_key(r), "").strip()]
    stale = sorted(k for k in justifications if k not in finding_keys)
    return unjustified, stale


def render_csv(rows: List[Dict[str, str]]) -> str:
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=FIELDNAMES, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return buf.getvalue()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--check-justifications", action="store_true")
    args = ap.parse_args()
    rows = scan_test_quality()
    counts: Dict[str, int] = {}
    for r in rows:
        counts[r["kind"]] = counts.get(r["kind"], 0) + 1
    text = render_csv(rows)
    if args.check_justifications:
        just = load_justifications()
        unjustified, stale = check_justifications(rows, just)
        if unjustified or stale:
            print(f"TEST_QUALITY_JUSTIFICATION_FAIL: total={len(rows)} unjustified={len(unjustified)} stale={len(stale)}")
            for r in unjustified:
                print(f"  UNJUSTIFIED: {r['kind']} {r['file']}:{r['line']} {r['test_name']}")
            for k in stale:
                print(f"  STALE: {k[0]} {k[1]}:{k[2]} {k[3]}")
            return 1
        print(f"TEST_QUALITY_JUSTIFIED_OK: total={len(rows)} counts={counts} justified={len(just)} unjustified=0 stale=0")
        return 0
    if args.check:
        current = OUT_CSV.read_text(encoding="utf-8") if OUT_CSV.exists() else ""
        if current != text:
            print(f"TEST_QUALITY_DRIFT: run python tools/audit_test_quality.py --write (counts={counts})")
            return 1
        just = load_justifications()
        unjustified, stale = check_justifications(rows, just)
        if unjustified or stale:
            print(f"TEST_QUALITY_JUSTIFICATION_FAIL: unjustified={len(unjustified)} stale={len(stale)}")
            return 1
        print(f"TEST_QUALITY_OK: total={len(rows)} counts={counts} justified={len(just)} unjustified=0 stale=0")
        return 0
    OUT_CSV.write_text(text, encoding="utf-8", newline="\n")
    print(f"TEST_QUALITY_WRITTEN: total={len(rows)} counts={counts}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
