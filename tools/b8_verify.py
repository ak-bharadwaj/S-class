#!/usr/bin/env python3
"""CL verification script for Block 8 (copy to tools/b8_verify.py; the builder never edits this file: CL owns it).

Usage: python tools/b8_verify.py --base <BASE_SHA> --mode base|final
  --mode base : run at the pinned base before any work (expected: PASS; V4 reads V6 172/24 with block8_20_unwired=20; V8 tests_block8_present=False; V13 assurance_pkg_present=False)
  --mode final: run on the Block 8 head (expected: V1..V16 PASS, V4 wired=192 deferred=4)
Every line printed is script output; paste it raw into the report.
"""
from __future__ import annotations

import argparse
import ast
import csv
import hashlib
import json
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
FROZEN_LIST = ROOT / "tools" / "b8_frozen_hashes.txt"  # copy of B8-FROZEN-HASHES.txt
MUST20 = ROOT / "tools" / "b8_musts_grounding.csv"      # copy of B8-MUSTS-GROUNDING.csv (20 Block 8 MUSTs)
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


def v2_protected(base: str) -> None:
    ch = changed(base)
    prot = [c for c in ch if c.startswith(PROTECTED_PREFIXES)]
    print(f"V2_CHANGED total={len(ch)} protected={len(prot)}")
    for p in prot:
        print(f"V2_PROTECTED_TOUCHED {p}")
    frozen = [p for p in prot if p.startswith(("00-SPEC/", "10-CONFORMANCE/", "20-RUNTIME/"))]
    unauthorized: list[str] = []
    for p in frozen:
        unauthorized.append(p)  # Block 8: no erratum is pre-authorized; any frozen touch fails
    if unauthorized:
        fails.append(f"V2:unauthorized frozen files touched: {unauthorized}")


def v3_closure() -> None:
    out = sh(sys.executable, "tools/closure/run_all.py")
    ok = out.count("'ok': True")
    print(f"V3_CLOSURE ok_lines={ok} (expected 7)")
    if ok != 7:
        fails.append("V3:closure")


def v4_alloc(mode: str) -> None:
    name = "product/MUST-ALLOCATION-V7.csv" if mode == "final" else "product/MUST-ALLOCATION-V6.csv"
    rows = list(csv.DictReader(open(ROOT / name, encoding="utf-8")))
    wired = sum(1 for r in rows if r["wire_status"] == "PRODUCER_WIRED")
    dfr = sum(1 for r in rows if r["wire_status"].startswith("WIRE-DEFERRED"))
    ids20 = [r["must_id"] for r in csv.DictReader(open(MUST20, encoding="utf-8"))]
    byid = {r["must_id"]: r for r in rows}
    unwired = [i for i in ids20 if byid[i]["wire_status"] != "PRODUCER_WIRED"]
    print(f"V4_ALLOCATION file={name} rows={len(rows)} wired={wired} deferred={dfr} block8_20_unwired={len(unwired)}")
    if mode == "final" and (wired != 192 or dfr != 4 or unwired):
        fails.append("V4:final counts (need wired=192 deferred=4 block8_20_unwired=0; the 4 left are Block 9:2, Block 12:1, retired:1)")
    if mode == "base" and (wired != 172 or dfr != 24):
        fails.append("V4:base counts (need V6 wired=172 deferred=24)")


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


def _in_base(base: str, f: str) -> bool:
    return subprocess.run(["git", "cat-file", "-e", f"{base}:{f}"], cwd=ROOT, capture_output=True).returncode == 0


def v7_mutation_rows(base: str) -> None:
    new = [f for f in changed(base) if f.startswith("src/sclass/") and f.endswith(".py") and not f.endswith("__init__.py")
           and not _in_base(base, f)]
    res = (ROOT / "product/MUTATION-SWEEP-RESULTS.csv").read_text(encoding="utf-8")
    missing = [f for f in new if f.replace("/", "_").replace(".py", "") not in res.replace("/", "_")]
    print(f"V7_NEW_SRC_MODULES count={len(new)} without_mutation_rows={len(missing)}")
    for m in missing:
        print(f"V7_MISSING {m}")
    if missing:
        fails.append("V7:new modules lack mutation-sweep rows")


def v8_must_tests(mode: str) -> None:
    ids20 = [r["must_id"] for r in csv.DictReader(open(MUST20, encoding="utf-8"))]
    tdir = ROOT / "tests" / "block8"
    blob = "\n".join(p.read_text(encoding="utf-8") for p in tdir.rglob("*.py")) if tdir.is_dir() else ""
    miss = [i for i in ids20 if i not in blob]
    print(f"V8_MUST_TESTS tests_block8_present={tdir.is_dir()} musts_without_test_reference={len(miss)}")
    if mode == "final" and miss:
        fails.append("V8:musts without tests/block8 reference")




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
    for tb in ("block6", "block7", "block8"):
        t_dir = ROOT / "tests" / tb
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



V12_PLAN_KEYS_FILE = "product/t0_plan_declaration_keys.json"
V12_FORBIDDEN_KEY_STEMS = (
    "resolved", "checked", "passed", "stale", "contradiction", "waiver",
    "serialized", "supported", "claimed", "executable", "finite_domain",
    "available", "approved", "verdict", "digest", "coverage", "remaining",
    "open_", "earliest_", "routed_", "terminal_",
)
V12_TARGET_FUNCS = frozenset({
    "derive_t0_full_lifecycle_inputs",
    "derive_t0_gate_inputs",
    "_derive_p3_from_sources",
    "_derive_p1_f7_evidence",
})


def _v12_is_literal_value(node: ast.AST) -> bool:
    if isinstance(node, ast.Constant):
        return node.value is not None
    return isinstance(node, (ast.List, ast.Dict, ast.Set, ast.Tuple))


def _v12_collect_dict_literals(
    node: ast.AST,
    allowed_keys: set[str],
    filename: str,
    hits: list[tuple[str, int, str]],
    parent_key: str = "",
) -> None:
    if isinstance(node, ast.Dict):
        for k, v in zip(node.keys, node.values):
            if k is None or not isinstance(k, ast.Constant) or not isinstance(k.value, str):
                continue
            key_name = k.value
            if key_name in allowed_keys or parent_key in allowed_keys:
                continue
            if isinstance(v, ast.Dict):
                _v12_collect_dict_literals(v, allowed_keys, filename, hits, parent_key=key_name)
            elif isinstance(v, ast.List):
                for el in v.elts:
                    if isinstance(el, ast.Dict):
                        _v12_collect_dict_literals(el, allowed_keys, filename, hits, parent_key=key_name)
                    elif _v12_is_literal_value(el):
                        hits.append((filename, el.lineno, f"T0_INPUT_LITERAL:{key_name}[]={ast.unparse(el)[:60]}"))
            elif _v12_is_literal_value(v):
                hits.append((filename, v.lineno, f"T0_INPUT_LITERAL:{key_name}={ast.unparse(v)[:60]}"))


def _v12_scan_allowlist(data: object, filename: str) -> list[tuple[str, int, str]]:
    hits: list[tuple[str, int, str]] = []
    if not isinstance(data, dict) or not isinstance(data.get("plan_declaration_keys"), list):
        return [(filename, 1, "ALLOWLIST_MALFORMED")]
    keys = data["plan_declaration_keys"]
    for idx, k in enumerate(keys, 1):
        if type(k) is not str or not k.strip():
            hits.append((filename, idx, f"ALLOWLIST_BAD_KEY:{k!r}"))
            continue
        low = k.lower()
        for stem in V12_FORBIDDEN_KEY_STEMS:
            if stem in low:
                hits.append((filename, idx, f"ALLOWLIST_FACT_KEY:{k}:stem={stem}"))
    return hits


def _v12_scan_t0_inputs_source(source: str, filename: str, allowed_keys: set[str]) -> list[tuple[str, int, str]]:
    """Scan derive_t0_full_lifecycle_inputs and derive_t0_gate_inputs for literal fact values and digest `or` fallbacks."""
    hits: list[tuple[str, int, str]] = []
    tree = ast.parse(source, filename=filename)
    for fn in tree.body:
        if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)) or fn.name not in V12_TARGET_FUNCS:
            continue
        for node in ast.walk(fn):
            # Dict literals assigned to local vars or returned
            if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                tname = node.targets[0].id
                if isinstance(node.value, ast.Dict):
                    _v12_collect_dict_literals(node.value, allowed_keys, filename, hits, parent_key=tname)
                elif isinstance(node.value, ast.List):
                    for el in node.value.elts:
                        if isinstance(el, ast.Dict):
                            _v12_collect_dict_literals(el, allowed_keys, filename, hits, parent_key=tname)
            elif isinstance(node, ast.Return) and isinstance(node.value, ast.Dict):
                _v12_collect_dict_literals(node.value, allowed_keys, filename, hits)
            # Digest `or` fallback: e.g. egm_dig or current_code_digest (exclude boolean comparisons)
            if isinstance(node, ast.BoolOp) and isinstance(node.op, ast.Or):
                first = node.values[0]
                if isinstance(first, (ast.Name, ast.Attribute, ast.Subscript, ast.Call)):
                    first_src = ast.unparse(first).lower()
                    if "dig" in first_src:
                        hits.append((filename, node.lineno, f"DIGEST_OR_FALLBACK:{ast.unparse(node)[:80]}"))
    # Deduplicate while preserving deterministic order
    seen: set[tuple[str, int, str]] = set()
    uniq: list[tuple[str, int, str]] = []
    for h in sorted(hits, key=lambda x: (x[0], x[1], x[2])):
        if h not in seen:
            seen.add(h)
            uniq.append(h)
    return uniq


def v12_no_t0_input_literals() -> None:
    hits: list[tuple[str, int, str]] = []
    allow_path = ROOT / V12_PLAN_KEYS_FILE
    allowed_keys: set[str] = set()
    if not allow_path.is_file():
        hits.append((V12_PLAN_KEYS_FILE, 1, "ALLOWLIST_MISSING"))
    else:
        try:
            allow_data = json.loads(allow_path.read_text(encoding="utf-8"))
        except Exception as exc:
            hits.append((V12_PLAN_KEYS_FILE, 1, f"ALLOWLIST_JSON_ERR:{exc}"))
            allow_data = None
        if allow_data is not None:
            al_hits = _v12_scan_allowlist(allow_data, V12_PLAN_KEYS_FILE)
            hits.extend(al_hits)
            if not al_hits:
                allowed_keys = set(allow_data["plan_declaration_keys"])
    t0_path = ROOT / "src/sclass/lifecycle/t0_inputs.py"
    if t0_path.is_file():
        hits.extend(_v12_scan_t0_inputs_source(t0_path.read_text(encoding="utf-8"), "src/sclass/lifecycle/t0_inputs.py", allowed_keys))
    print(f"V12_NO_T0_INPUT_LITERALS count={len(hits)}")
    for h in hits:
        print(f"V12_HIT {h}")
    if hits:
        fails.append("V12:literal verification fact or digest fallback in t0_inputs.py")


# ---------------- Block 8 additions ----------------
V13_FACT_KEYS = frozenset({
    "trusted", "signature_valid", "signature_verified", "license_verified", "provenance_verified", "qualified",
    "scope_specific_qualification", "effective_revocation_present", "revoked", "quarantined", "public_url_only",
    "precedence_deterministic", "lower_tier_removes_mandatory", "is_evidence_projection", "independent_state_machine",
    "unknown_checks", "weakened_floors", "invalid_signature", "unsupported_compatibility", "content_digest_pinned",
    "compiler_digest_pinned", "in_flight", "normalized_into_sclass_owned_checks", "creates_alternate_lifecycle_or_loop",
    "qualification_recorded", "claimed_authoritative", "tool_identity", "content_digest", "publisher_key_ref", "signature",
})
V13_TRUST_FIELD_RE = re.compile(r"(trust|signature|license|provenance|digest|revoc|qualif|quarantin|pinned)", re.I)


def _v13_lit(n: ast.AST) -> bool:
    """A literal claim. None is NOT a claim: it is the honest 'could not derive' value (brief L25)."""
    if isinstance(n, ast.Constant):
        return n.value is not None
    if isinstance(n, (ast.List, ast.Tuple, ast.Set)) and not n.elts:
        return True
    if isinstance(n, ast.Dict) and not n.keys:
        return True
    return False


V13_FALLBACK_NAME_RE = re.compile(r"(default|fallback|current_code|placeholder|dummy|sentinel)", re.I)


def _v13_scan(source: str, filename: str) -> list[tuple[str, int, str]]:
    """Trust facts must be DERIVED. Hits: (1) literal (non-None) value for a trust-fact key in a dict/keyword/assign
    (an empty [] / {} / set() accumulator is allowed only if the same function mutates it); (2) `x or <fallback>` used as a
    VALUE (assignment, return, keyword, dict value, call argument) where x names a trust field and the fallback is a
    non-None constant or a default/fallback-like name. `a or b` used as a CONDITION is not a fallback."""
    out: list[tuple[str, int, str]] = []
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        return [(filename, exc.lineno or 1, "SYNTAX")]
    parent: dict[int, ast.AST] = {}
    for p in ast.walk(tree):
        for c in ast.iter_child_nodes(p):
            parent[id(c)] = p

    def enclosing_func(n: ast.AST) -> ast.AST:
        cur = n
        while id(cur) in parent:
            cur = parent[id(cur)]
            if isinstance(cur, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
                return cur
        return tree

    def mutated(fn: ast.AST, name: str) -> bool:
        for sub in ast.walk(fn):
            if isinstance(sub, ast.Call) and isinstance(sub.func, ast.Attribute) and isinstance(sub.func.value, ast.Name) \
                    and sub.func.value.id == name and sub.func.attr in ("append", "extend", "add", "update", "insert", "setdefault"):
                return True
            if isinstance(sub, ast.AugAssign) and isinstance(sub.target, ast.Name) and sub.target.id == name:
                return True
            if isinstance(sub, ast.Assign):
                for t in sub.targets:
                    if isinstance(t, ast.Subscript) and isinstance(t.value, ast.Name) and t.value.id == name:
                        return True
        return False

    def empty_container(n: ast.AST) -> bool:
        if isinstance(n, (ast.List, ast.Tuple, ast.Set)) and not n.elts:
            return True
        if isinstance(n, ast.Dict) and not n.keys:
            return True
        return isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in ("set", "list", "dict") and not n.args and not n.keywords

    def is_value_position(b: ast.AST) -> bool:
        par = parent.get(id(b))
        if isinstance(par, (ast.Assign, ast.AnnAssign, ast.Return, ast.keyword)):
            return True
        if isinstance(par, ast.Dict) and b in par.values:
            return True
        if isinstance(par, ast.Call) and b in par.args:
            return True
        return False

    for node in ast.walk(tree):
        if isinstance(node, ast.Dict):
            for k, v in zip(node.keys, node.values):
                if isinstance(k, ast.Constant) and isinstance(k.value, str) and k.value in V13_FACT_KEYS and _v13_lit(v):
                    out.append((filename, v.lineno, f"LITERAL_FACT_DICT:{k.value}"))
        elif isinstance(node, ast.keyword):
            if node.arg in V13_FACT_KEYS and _v13_lit(node.value):
                out.append((filename, node.value.lineno, f"LITERAL_FACT_KW:{node.arg}"))
        elif isinstance(node, ast.Assign):
            for t in node.targets:
                nm = t.id if isinstance(t, ast.Name) else (t.attr if isinstance(t, ast.Attribute) else None)
                if nm in V13_FACT_KEYS and not nm.isupper():
                    if _v13_lit(node.value) and not isinstance(node.value, (ast.List, ast.Tuple, ast.Set, ast.Dict)):
                        out.append((filename, node.lineno, f"LITERAL_FACT_ASSIGN:{nm}"))
                    elif empty_container(node.value) and not (isinstance(t, ast.Name) and mutated(enclosing_func(node), nm)):
                        out.append((filename, node.lineno, f"LITERAL_FACT_ASSIGN:{nm}"))
        elif isinstance(node, ast.BoolOp) and isinstance(node.op, ast.Or) and is_value_position(node):
            ctx = ast.unparse(node.values[0])
            par = parent.get(id(node))
            if isinstance(par, ast.Assign):
                ctx += " " + " ".join(ast.unparse(t) for t in par.targets)
            elif isinstance(par, ast.AnnAssign):
                ctx += " " + ast.unparse(par.target)
            elif isinstance(par, ast.keyword) and par.arg:
                ctx += " " + par.arg
            elif isinstance(par, ast.Dict):
                for k, v in zip(par.keys, par.values):
                    if v is node and isinstance(k, ast.Constant):
                        ctx += " " + str(k.value)
            if not V13_TRUST_FIELD_RE.search(ctx):
                continue
            for v in node.values[1:]:
                bad = (isinstance(v, ast.Constant) and v.value is not None) or \
                      (isinstance(v, ast.Name) and V13_FALLBACK_NAME_RE.search(v.id)) or \
                      (isinstance(v, ast.Attribute) and V13_FALLBACK_NAME_RE.search(v.attr))
                if bad:
                    out.append((filename, node.lineno, f"OR_FALLBACK:{ast.unparse(node)[:80]}"))
                    break
    return out


def v13_pack_facts_derived() -> None:
    hits: list[tuple[str, int, str]] = []
    files: set[pathlib.Path] = set()
    kdir = ROOT / "src" / "sclass" / "assurance"
    if kdir.is_dir():
        files.update(kdir.rglob("*.py"))
    kg = ROOT / "src" / "sclass" / "lifecycle" / "assurance_gates.py"
    if kg.is_file():
        files.add(kg)
    ids = [r["must_id"] for r in csv.DictReader(open(MUST20, encoding="utf-8"))] if MUST20.is_file() else []
    if ids:
        idre = re.compile("|".join(re.escape(i) for i in ids))
        for p in (ROOT / "src" / "sclass").rglob("*.py"):
            rel = p.relative_to(ROOT).as_posix()
            if rel.startswith("src/sclass/product/"):
                continue  # evaluators themselves take their documented inputs
            txt = p.read_text(encoding="utf-8")
            if "evaluate(" in txt and idre.search(txt):
                files.add(p)
    for p in sorted(files):
        hits.extend(_v13_scan(p.read_text(encoding="utf-8"), p.relative_to(ROOT).as_posix()))
    print(f"V13_PACK_FACTS_DERIVED assurance_pkg_present={kdir.is_dir()} scanned={len(files)} count={len(hits)}")
    for h in hits:
        print(f"V13_HIT {h}")
    if hits:
        fails.append("V13:literal fact or fallback in assurance plane / MUST producers")


V14_UNTOUCHED = ("product/MUST-ALLOCATION-V4.csv", "product/MUST-ALLOCATION-V5.csv", "product/MUST-ALLOCATION-V6.csv", "product/qualification/qualified_adapters.json",
                 "governance/REGISTRY-TRUSTED-KEYS.json")


def v14_untouched(base: str) -> None:
    ch = set(changed(base))
    touched = [f for f in V14_UNTOUCHED if f in ch]
    print(f"V14_UNTOUCHED_FILES touched={touched}")
    if touched:
        fails.append(f"V14:files that must stay unchanged were touched: {touched}")
    qa = (ROOT / "product/qualification/qualified_adapters.json")
    if qa.is_file() and json.loads(qa.read_text(encoding="utf-8")).get("adapters") != {}:
        fails.append("V14:qualified_adapters.json adapters must stay {}")


def _cli_new_subcommands(base: str) -> list[str]:
    added = [l[1:] for l in sh("git", "diff", "-U0", f"{base}...HEAD", "--", "src/sclass/cli/__init__.py").splitlines()
             if l.startswith("+") and not l.startswith("+++")]
    out = []
    for l in added:
        m = re.search(r"add_parser\(\s*[\"']([a-z0-9_-]+)[\"']", l)
        if m:
            out.append(m.group(1))
    return out


def v15_cli_readback(base: str) -> None:
    """Every new CLI subcommand must be driven as a subprocess at least twice in tests/block8 (a write, then a second real command that reads the effect back)."""
    subs = _cli_new_subcommands(base)
    tdir = ROOT / "tests" / "block8"
    blob = "\n".join(p.read_text(encoding="utf-8") for p in tdir.rglob("*.py")) if tdir.is_dir() else ""
    weak = []
    for s_ in subs:
        calls = len(re.findall(r"[\"']" + re.escape(s_) + r"[\"']", blob))
        if calls < 2 or "subprocess" not in blob:
            weak.append((s_, calls))
    print(f"V15_CLI_READBACK new_subcommands={subs} weak={weak}")
    if weak:
        fails.append(f"V15:new CLI subcommands without >=2 subprocess calls in tests/block8: {weak}")


def v16_mutation_ledger(base: str) -> None:
    """Every CHANGED or new src module inside the C3 sweep scope must have ledger rows == its current mutant count, no INVALID, and every SURVIVED row explained."""
    res = list(csv.DictReader(open(ROOT / "product/MUTATION-SWEEP-RESULTS.csv", encoding="utf-8")))
    eq = {r["mutant_id"] for r in csv.DictReader(open(ROOT / "product/MUTATION-EQUIVALENTS.csv", encoding="utf-8"))}
    bymod: dict[str, list[dict]] = {}
    for r in res:
        bymod.setdefault(r["module"], []).append(r)
    bad = []
    mods = [f for f in changed(base) if f.startswith("src/sclass/") and f.endswith(".py") and not f.endswith("__init__.py")]
    checked = 0
    for f in mods:
        rows = bymod.get(f)
        if rows is None:
            continue  # module outside C3 scope and never swept (new modules are caught by V7)
        checked += 1
        out = sh(sys.executable, "tools/mutation_sweep.py", "--module", f, "--estimate")
        m = re.search(r"total_mutants=(\d+)", out)
        cur = int(m.group(1)) if m else -1
        inv = [r for r in rows if r["status"] == "INVALID"]
        unexpl = [r["mutant_id"] for r in rows if r["status"] == "SURVIVED" and r["mutant_id"] not in eq]
        if cur != len(rows) or inv or unexpl:
            bad.append((f, f"rows={len(rows)} current={cur} invalid={len(inv)} unexplained={len(unexpl)}"))
    print(f"V16_MUTATION_LEDGER changed_swept_modules={checked} bad={len(bad)}")
    for b in bad:
        print(f"V16_HIT {b}")
    if bad:
        fails.append("V16:mutation ledger stale or unexplained for a changed module (re-sweep it)")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True)
    ap.add_argument("--mode", choices=("base", "final"), required=True)
    a = ap.parse_args()
    print("B8_VERIFY head", sh("git", "rev-parse", "HEAD").strip(), "base", a.base, "mode", a.mode)
    v1_frozen(); v2_protected(a.base); v3_closure(); v4_alloc(a.mode)
    v5_new_test_mocks(a.base); v6_src_patterns(a.base); v7_mutation_rows(a.base); v8_must_tests(a.mode); v9_no_kernel_fact_literals(); v10_no_fake_t0_or_replay(); v11_no_t0_literals_or_kernel_asserts(); v12_no_t0_input_literals(); v13_pack_facts_derived(); v14_untouched(a.base); v15_cli_readback(a.base); v16_mutation_ledger(a.base)
    print("B8_VERIFY_RESULT", "PASS" if not fails else "FAIL " + "; ".join(fails))
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
