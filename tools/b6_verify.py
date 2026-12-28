#!/usr/bin/env python3
"""CL verification script for Block 6 (copy to tools/b6_verify.py; do not edit its checks).

Usage: python tools/b6_verify.py --base <BASE_SHA> --mode base|final
  --mode base : run at the pinned base before any work (expected: V1,V2,V3 PASS; V4 115/81; V5..V8 vacuous PASS)
  --mode final: run on the Block 6 head (expected: all PASS, V4 wired=160 deferred=36)
Every line printed is script output; paste it raw into the report.
"""
from __future__ import annotations

import argparse
import ast
import csv
import hashlib
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
FROZEN_LIST = ROOT / "tools" / "b6_frozen_hashes.txt"  # copy of B6-FROZEN-HASHES.txt
MUST45 = ROOT / "tools" / "b6_musts_grounding.csv"      # copy of B6-MUSTS-GROUNDING.csv
PROTECTED_PREFIXES = (".github/", "governance/", "tools/gates/", "tests/guards/", "docs/KERNEL-CHANGES.md",
                      "tools/baseline_hashes.py", "tools/evaluate_branch_baselines.py", "requirements-audit.txt",
                      "00-SPEC/", "10-CONFORMANCE/", "20-RUNTIME/")
FORBIDDEN_PATCH_TARGETS = re.compile(
    r"_submit_internal|REFERENCE_REDUCER|validate_execution_lease|SClassControlPlane|ExecutionGate|ExecutionAdmission|"
    r"registry\.evaluate|_admit|_preflight|verify_authorization_lease|reduce\b")
FORBIDDEN_SRC = [
    (re.compile(r"_BOUNDARY_TEST_TOKEN"), "boundary test token in src"),
    (re.compile(r"fixture_role|expected_gate_output"), "fixture label read in src"),
    (re.compile(r"\bor\s+ZERO\b|\"0\"\s*\*\s*64|'0'\s*\*\s*64"), "zero-digest default/placeholder in src"),
    (re.compile(r"except\s*:\s*$|except\s+Exception\s*:\s*(pass|return\s+(True|None|\{\}|\[\]))"), "swallowed exception on a path"),
]
fails: list[str] = []


def sh(*a: str) -> str:
    return subprocess.run(a, cwd=ROOT, capture_output=True, text=True, check=False).stdout


def lf_sha(p: pathlib.Path) -> str:
    return hashlib.sha256(p.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def v1_frozen() -> None:
    bad = []
    for line in FROZEN_LIST.read_text().splitlines():
        h, f = line.split("  ", 1)
        if lf_sha(ROOT / f) != h:
            bad.append(f)
    print(f"V1_FROZEN_HASHES mismatches={len(bad)} {bad}")
    fails.extend(f"V1:{b}" for b in bad)


def changed(base: str) -> list[str]:
    return [x for x in sh("git", "diff", "--name-only", f"{base}...HEAD").splitlines() if x]


def _e_run_7_runtime_authorized() -> tuple[bool, str]:
    """Allow 20-RUNTIME/sclass_runtime_v6_0_1.py iff its LF sha256 matches tools/b6_frozen_hashes.txt
    AND docs/KERNEL-CHANGES.md contains an E-RUN-7 entry."""
    rt_rel = "20-RUNTIME/sclass_runtime_v6_0_1.py"
    rt_path = ROOT / rt_rel
    kc_path = ROOT / "docs/KERNEL-CHANGES.md"
    if not rt_path.is_file():
        return False, "runtime file missing"
    expected_map = {}
    for line in FROZEN_LIST.read_text(encoding="utf-8").splitlines():
        h, f = line.split("  ", 1)
        expected_map[f] = h
    expected_sha = expected_map.get(rt_rel)
    actual_sha = lf_sha(rt_path)
    if not expected_sha or actual_sha != expected_sha:
        return False, f"runtime LF sha256 mismatch: actual={actual_sha} expected={expected_sha}"
    kc_text = kc_path.read_text(encoding="utf-8") if kc_path.is_file() else ""
    if "E-RUN-7" not in kc_text:
        return False, "docs/KERNEL-CHANGES.md missing E-RUN-7 entry"
    return True, f"E-RUN-7 authorized ({actual_sha[:12]})"


def v2_protected(base: str) -> None:
    ch = changed(base)
    prot = [c for c in ch if c.startswith(PROTECTED_PREFIXES)]
    print(f"V2_CHANGED total={len(ch)} protected={len(prot)}")
    for p in prot:
        print(f"V2_PROTECTED_TOUCHED {p}")
    frozen = [p for p in prot if p.startswith(("00-SPEC/", "10-CONFORMANCE/", "20-RUNTIME/"))]
    unauthorized: list[str] = []
    for p in frozen:
        if p == "20-RUNTIME/sclass_runtime_v6_0_1.py":
            ok, reason = _e_run_7_runtime_authorized()
            print(f"V2_ERUN7_CHECK {p} ok={ok} reason={reason}")
            if not ok:
                unauthorized.append(f"{p} ({reason})")
        else:
            unauthorized.append(p)
    if unauthorized:
        fails.append(f"V2:unauthorized frozen files touched: {unauthorized}")


def v3_closure() -> None:
    out = sh(sys.executable, "tools/closure/run_all.py")
    ok = out.count("'ok': True")
    print(f"V3_CLOSURE ok_lines={ok} (expected 7)")
    if ok != 7:
        fails.append("V3:closure")


def v4_alloc(mode: str) -> None:
    name = "product/MUST-ALLOCATION-V5.csv" if mode == "final" else "product/MUST-ALLOCATION-V4.csv"
    rows = list(csv.DictReader(open(ROOT / name, encoding="utf-8")))
    wired = sum(1 for r in rows if r["wire_status"] == "PRODUCER_WIRED")
    dfr = sum(1 for r in rows if r["wire_status"].startswith("WIRE-DEFERRED"))
    ids45 = [r["must_id"] for r in csv.DictReader(open(MUST45, encoding="utf-8"))]
    byid = {r["must_id"]: r for r in rows}
    unwired = [i for i in ids45 if byid[i]["wire_status"] != "PRODUCER_WIRED"]
    print(f"V4_ALLOCATION file={name} rows={len(rows)} wired={wired} deferred={dfr} block6_45_unwired={len(unwired)}")
    if mode == "final" and (wired != 160 or dfr != 36 or unwired):
        fails.append("V4:final counts (need wired=160 deferred=36 unwired=0)")


def v5_new_test_mocks(base: str) -> None:
    hits = []
    for f in changed(base):
        if not (f.startswith("tests/") and f.endswith(".py")):
            continue
        p = ROOT / f
        if not p.exists():
            continue
        try:
            tree = ast.parse(p.read_text(encoding="utf-8"))
        except SyntaxError as e:
            hits.append((f, 0, f"syntax error {e}"))
            continue
        for n in ast.walk(tree):
            seg = ast.get_source_segment(p.read_text(encoding="utf-8"), n) if isinstance(n, ast.Call) else None
            if seg and re.search(r"monkeypatch\.(setattr|setitem|delattr)|mock\.patch|patch\.object|\bpatch\(", seg.split("\n")[0]):
                if FORBIDDEN_PATCH_TARGETS.search(seg):
                    hits.append((f, n.lineno, seg.split("\n")[0][:120]))
    print(f"V5_NEW_TEST_KERNEL_MOCKS count={len(hits)}")
    for h in hits:
        print(f"V5_HIT {h}")
    if hits:
        fails.append("V5:kernel mocks in changed tests")


def v6_src_patterns(base: str) -> None:
    hits = []
    for f in changed(base):
        if not (f.startswith("src/") and f.endswith(".py")):
            continue
        added = [l[1:] for l in sh("git", "diff", "-U0", f"{base}...HEAD", "--", f).splitlines()
                 if l.startswith("+") and not l.startswith("+++")]
        for i, l in enumerate(added):
            for rx, why in FORBIDDEN_SRC:
                if rx.search(l):
                    hits.append((f, why, l.strip()[:100]))
    print(f"V6_SRC_FORBIDDEN count={len(hits)}")
    for h in hits:
        print(f"V6_HIT {h}")
    if hits:
        fails.append("V6:forbidden src pattern")


def v7_mutation_rows(base: str) -> None:
    new = [f for f in changed(base) if f.startswith("src/sclass/") and f.endswith(".py") and not f.endswith("__init__.py")
           and sh("git", "cat-file", "-e", f"{base}:{f}") == "" and subprocess.run(["git", "cat-file", "-e", f"{base}:{f}"], cwd=ROOT,
                                                                                   capture_output=True).returncode != 0]
    res = (ROOT / "product/MUTATION-SWEEP-RESULTS.csv").read_text(encoding="utf-8")
    missing = [f for f in new if f.replace("/", "_").replace(".py", "").replace("src_", "src_") not in res.replace("/", "_")]
    print(f"V7_NEW_SRC_MODULES count={len(new)} without_mutation_rows={len(missing)}")
    for m in missing:
        print(f"V7_MISSING {m}")
    if missing:
        fails.append("V7:new modules lack mutation-sweep rows")


def v8_must_tests(mode: str) -> None:
    ids45 = [r["must_id"] for r in csv.DictReader(open(MUST45, encoding="utf-8"))]
    tdir = ROOT / "tests" / "block6"
    blob = "\n".join(p.read_text(encoding="utf-8") for p in tdir.rglob("*.py")) if tdir.is_dir() else ""
    miss = [i for i in ids45 if i not in blob]
    print(f"V8_MUST_TESTS tests_block6_present={tdir.is_dir()} musts_without_test_reference={len(miss)}")
    if mode == "final" and miss:
        fails.append("V8:musts without tests/block6 reference")




V9_EXACT_KWARGS = frozenset({"is_f10_qualified", "has_kernel_receipt", "agent_asserts_closure"})
V9_PACK_CALL_RE = re.compile(r"^run_p\d+$")


def _v9_is_literal_expr(node: ast.AST) -> bool:
    if isinstance(node, ast.Constant):
        return True
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Mult)):
        return _v9_is_literal_expr(node.left) and _v9_is_literal_expr(node.right)
    return False


def _v9_scan_source(source: str, filename: str) -> list[tuple[str, int, str]]:
    """Return (filename, lineno, kwarg) for any literal passed to forbidden kwargs in run_p* calls."""
    hits: list[tuple[str, int, str]] = []
    tree = ast.parse(source, filename=filename)
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        fn_name = ""
        if isinstance(node.func, ast.Name):
            fn_name = node.func.id
        elif isinstance(node.func, ast.Attribute):
            fn_name = node.func.attr
        if not V9_PACK_CALL_RE.match(fn_name):
            continue
        for kw in node.keywords:
            if kw.arg is None:
                continue
            if kw.arg.startswith("kernel_") or kw.arg in V9_EXACT_KWARGS:
                if _v9_is_literal_expr(kw.value):
                    hits.append((filename, kw.lineno, f"{fn_name}({kw.arg}={ast.unparse(kw.value)})"))
    return hits


def v9_no_kernel_fact_literals() -> None:
    hits: list[tuple[str, int, str]] = []
    targets: list[pathlib.Path] = []
    t_dir = ROOT / "tests" / "block6"
    if t_dir.is_dir():
        targets.extend(sorted(t_dir.glob("*real_path*.py")))
    lc_dir = ROOT / "src" / "sclass" / "lifecycle"
    if lc_dir.is_dir():
        targets.extend(sorted(lc_dir.rglob("*.py")))
    for fp in targets:
        rel = fp.relative_to(ROOT).as_posix()
        hits.extend(_v9_scan_source(fp.read_text(encoding="utf-8"), rel))
    print(f"V9_NO_KERNEL_FACT_LITERALS count={len(hits)}")
    for h in hits:
        print(f"V9_HIT {h}")
    if hits:
        fails.append("V9:kernel fact literals passed to run_p* pack")



V10_FORBIDDEN_NAMES = frozenset({"run_t0_vertical_slice"})


def _v10_scan_source(source: str, filename: str) -> list[tuple[str, int, str]]:
    """Detect tautological live/replay digests, AUTHORITATIVE existence-only checks, and legacy run_t0_vertical_slice."""
    hits: list[tuple[str, int, str]] = []
    tree = ast.parse(source, filename=filename)
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in V10_FORBIDDEN_NAMES:
            hits.append((filename, node.lineno, f"FORBIDDEN_LEGACY_FUNC:{node.name}"))
        elif isinstance(node, ast.Name) and node.id in V10_FORBIDDEN_NAMES:
            hits.append((filename, node.lineno, f"FORBIDDEN_LEGACY_REF:{node.id}"))
        elif isinstance(node, ast.Attribute) and node.attr in V10_FORBIDDEN_NAMES:
            hits.append((filename, node.lineno, f"FORBIDDEN_LEGACY_ATTR:{node.attr}"))
        elif isinstance(node, ast.ImportFrom):
            for alias in node.names:
                if alias.name in V10_FORBIDDEN_NAMES or alias.asname in V10_FORBIDDEN_NAMES:
                    hits.append((filename, node.lineno, f"FORBIDDEN_LEGACY_IMPORT:{alias.name}"))
        if isinstance(node, ast.Call):
            live_args: dict[str, str] = {}
            rep_args: dict[str, str] = {}
            for kw in node.keywords:
                if kw.arg is None:
                    continue
                if kw.arg.startswith("live_") and kw.arg.endswith("_digest"):
                    live_args[kw.arg] = ast.dump(kw.value)
                elif kw.arg.startswith("replay_") and kw.arg.endswith("_digest"):
                    rep_args[kw.arg] = ast.dump(kw.value)
            for lk, lv in live_args.items():
                for rk, rv in rep_args.items():
                    if lv == rv:
                        hits.append((filename, node.lineno, f"SAME_LIVE_REPLAY_EXPR:{lk}=={rk}"))
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            has_auth = False
            has_exists = False
            has_parse = False
            for sub in ast.walk(node):
                if isinstance(sub, ast.Constant) and sub.value == "AUTHORITATIVE":
                    has_auth = True
                if isinstance(sub, ast.Attribute) and sub.attr in ("is_file", "exists", "isfile"):
                    has_exists = True
                if isinstance(sub, ast.Name) and (
                    sub.id.startswith("validate_")
                    or sub.id.startswith("load_")
                    or sub.id in ("strict_json_loads", "loads")
                ):
                    has_parse = True
                if isinstance(sub, ast.Attribute) and (
                    sub.attr.startswith("validate_")
                    or sub.attr.startswith("load_")
                    or sub.attr in ("loads", "verify")
                ):
                    has_parse = True
            if has_auth and has_exists and not has_parse:
                hits.append((filename, node.lineno, f"AUTH_EXISTENCE_ONLY:{node.name}"))
    return hits


def v10_no_fake_t0_or_replay() -> None:
    hits: list[tuple[str, int, str]] = []
    targets: list[pathlib.Path] = []
    for base_name in ("src", "tools"):
        base_dir = ROOT / base_name
        if base_dir.is_dir():
            targets.extend(sorted(base_dir.rglob("*.py")))
    for fp in targets:
        rel = fp.relative_to(ROOT).as_posix()
        hits.extend(_v10_scan_source(fp.read_text(encoding="utf-8", errors="replace"), rel))
    print(f"V10_NO_FAKE_T0_OR_REPLAY count={len(hits)}")
    for h in hits:
        print(f"V10_HIT {h}")
    if hits:
        fails.append("V10:fake live/replay digest or AUTHORITATIVE existence-only check")


V11_TARGET_PACKS = frozenset({"run_p5", "run_p6", "run_p7"})
# Explicit justified constant allowlist for literals passed to run_p5 / run_p6 / run_p7 outside tests/ (D-3):
V11_ALLOWED_LITERALS: dict[str, set[object]] = {
    # Pinned WI-014 Python category-2 engine name
    "adapter_name": {"pytest"},
    # Pinned F10 adapter category for pytest
    "category": {"contract testers"},
    # WI-290 T0 vertical slice declared evaluation depth
    "depth": {"D1"},
    # Fail-closed evaluator authority (never forged in orchestrator)
    "authority": {None},
}
_V11_KERNEL_CALL_PREFIXES = ("cp.", "control_plane.")


def _v11_is_forbidden_literal(node: ast.AST) -> bool:
    return isinstance(node, (ast.Constant, ast.List, ast.Dict, ast.Set, ast.Tuple))


def _v11_scan_source(source: str, filename: str) -> list[tuple[str, int, str]]:
    """Reject literal kwargs in run_p5/run_p6/run_p7 calls (outside allowlist) and asserts on kernel calls."""
    hits: list[tuple[str, int, str]] = []
    tree = ast.parse(source, filename=filename)
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            fn_name = ""
            if isinstance(node.func, ast.Name):
                fn_name = node.func.id
            elif isinstance(node.func, ast.Attribute):
                fn_name = node.func.attr
            if fn_name in V11_TARGET_PACKS:
                for kw in node.keywords:
                    if kw.arg is None:
                        continue
                    if _v11_is_forbidden_literal(kw.value):
                        if (
                            isinstance(kw.value, ast.Constant)
                            and kw.arg in V11_ALLOWED_LITERALS
                            and kw.value.value in V11_ALLOWED_LITERALS[kw.arg]
                        ):
                            continue
                        hits.append((filename, kw.lineno, f"LITERAL_ARG:{fn_name}({kw.arg}={ast.unparse(kw.value)})"))
        elif isinstance(node, ast.Assert):
            test_src = ast.unparse(node.test)
            if any(pfx in test_src for pfx in _V11_KERNEL_CALL_PREFIXES):
                hits.append((filename, node.lineno, f"ASSERT_KERNEL_CMD:{test_src[:80]}"))
    hits.sort(key=lambda h: (h[0], h[1], h[2]))
    return hits


def v11_no_t0_literals_or_kernel_asserts() -> None:
    hits: list[tuple[str, int, str]] = []
    src_dir = ROOT / "src"
    if src_dir.is_dir():
        for fp in sorted(src_dir.rglob("*.py")):
            rel = fp.relative_to(ROOT).as_posix()
            text = fp.read_text(encoding="utf-8", errors="replace")
            if rel == "src/sclass/lifecycle/run.py" or any(p in text for p in ("run_p5(", "run_p6(", "run_p7(")):
                hits.extend(_v11_scan_source(text, rel))
    print(f"V11_NO_T0_LITERALS_OR_KERNEL_ASSERTS count={len(hits)}")
    for h in hits:
        print(f"V11_HIT {h}")
    if hits:
        fails.append("V11:literal arg to run_p5/p6/p7 or assert on kernel command")

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True)
    ap.add_argument("--mode", choices=("base", "final"), required=True)
    a = ap.parse_args()
    print("B6_VERIFY head", sh("git", "rev-parse", "HEAD").strip(), "base", a.base, "mode", a.mode)
    v1_frozen(); v2_protected(a.base); v3_closure(); v4_alloc(a.mode)
    v5_new_test_mocks(a.base); v6_src_patterns(a.base); v7_mutation_rows(a.base); v8_must_tests(a.mode); v9_no_kernel_fact_literals(); v10_no_fake_t0_or_replay(); v11_no_t0_literals_or_kernel_asserts()
    print("B6_VERIFY_RESULT", "PASS" if not fails else "FAIL " + "; ".join(fails))
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
