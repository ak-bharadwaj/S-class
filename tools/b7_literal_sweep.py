#!/usr/bin/env python3
"""Repository-wide literal-fact and reader/writer key-mismatch sweep (Block 7, 7a-9, rule L34).

Scans src/sclass/**/*.py (excluding tests) for:
  (a) repeated-hex digest literals ("x" * 64, "sha256:" + "x" * 64, literal 64-char hex repeats)
  (b) literal True/False/"ALLOW"/"SATISFIED"/"PASS"/numeric values assigned into evidence/decision keys
      inside producers (product/producers/*, product/*_producers.py, guidance/producers.py,
      guidance/wire_producers.py, lifecycle/*, mcp/wire/*)
  (c) `a or b` fallbacks whose right side is a constant/default on a digest/verdict/trust fact
  (d) reader/writer key-name mismatches for shared record types (qualification, adapter registry,
      approval, pack records)

Prints structured findings and JSON summary when --json is passed.
"""
from __future__ import annotations

import argparse
import ast
import json
import pathlib
import re
import sys
from typing import Any, Dict, List, Optional, Set, Tuple

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC_ROOT = REPO_ROOT / "src" / "sclass"

PRODUCER_GLOBS = (
    "product/producers/*.py",
    "product/*_producers.py",
    "guidance/producers.py",
    "guidance/wire_producers.py",
    "lifecycle/*.py",
    "assurance/*.py",
    "assurance/*/*.py",
    "lifecycle/phases/*.py",
    "lifecycle/collectors/*.py",
    "mcp/wire/*.py",
)

VERDICT_STRINGS = {"ALLOW", "SATISFIED", "PASS", "QUALIFIED", "VERIFIED", "ACTIVE", "VALID", "OK"}
TRUST_DIGEST_NAMES = re.compile(
    r"(digest|sha256|hash|sig|signature|verdict|status|license|licence|provenance|"
    r"qualified|trust|policy_floor|floor|pinned|authority|approval|revok|quarantin|"
    r"deterministic|normalized|alternate|independent|elapsed|timeout|budget|gate|"
    r"ddl_present|checks)",
    re.IGNORECASE,
)
REPEATED_HEX_STR = re.compile(r"^(?:sha256:)?([0-9a-fA-F])\1{63}$")


def _rel(path: pathlib.Path) -> str:
    return path.resolve().relative_to(REPO_ROOT).as_posix()


def _is_producer_file(rel: str) -> bool:
    if not rel.startswith("src/sclass/"):
        return False
    sub = rel[len("src/sclass/"):]
    p = pathlib.PurePosixPath(sub)
    for pat in PRODUCER_GLOBS:
        if p.match(pat):
            return True
    return False


def _is_repeated_hex_expr(node: ast.AST) -> Optional[str]:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        if REPEATED_HEX_STR.match(node.value):
            return repr(node.value[:20] + "...")
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mult):
        left, right = node.left, node.right
        if isinstance(left, ast.Constant) and isinstance(left.value, str) and len(left.value) in (1, 2):
            if isinstance(right, ast.Constant) and isinstance(right.value, int) and right.value >= 32:
                if re.fullmatch(r"[0-9a-fA-F]+", left.value):
                    return f"{left.value!r} * {right.value}"
        if isinstance(right, ast.Constant) and isinstance(right.value, str) and len(right.value) in (1, 2):
            if isinstance(left, ast.Constant) and isinstance(left.value, int) and left.value >= 32:
                if re.fullmatch(r"[0-9a-fA-F]+", right.value):
                    return f"{left.value} * {right.value!r}"
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        if isinstance(node.left, ast.Constant) and node.left.value == "sha256:":
            inner = _is_repeated_hex_expr(node.right)
            if inner:
                return f"'sha256:' + {inner}"
        if isinstance(node.right, ast.Constant) and node.right.value == "sha256:":
            inner = _is_repeated_hex_expr(node.left)
            if inner:
                return f"{inner} + 'sha256:'"
    if isinstance(node, ast.JoinedStr):
        txt = "".join(
            v.value for v in node.values if isinstance(v, ast.Constant) and isinstance(v.value, str)
        )
        if txt == "sha256:":
            for v in node.values:
                if isinstance(v, ast.FormattedValue):
                    inner = _is_repeated_hex_expr(v.value)
                    if inner:
                        return f"f'sha256:{{{inner}}}'"
    return None


def _is_constant_literal(node: ast.AST) -> Optional[str]:
    if isinstance(node, ast.Constant):
        if node.value is None:
            return None
        if isinstance(node.value, bool):
            return repr(node.value)
        if isinstance(node.value, (int, float)):
            return repr(node.value)
        if isinstance(node.value, str):
            return repr(node.value)
    if isinstance(node, (ast.List, ast.Tuple, ast.Set, ast.Dict)):
        if len(getattr(node, "elts", getattr(node, "keys", []))) == 0:
            return ast.unparse(node)
        if isinstance(node, ast.List) and node.elts and isinstance(node.elts[0], ast.Dict):
            return ast.unparse(node)[:80]
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "Digest":
        if node.args and _is_repeated_hex_expr(node.args[0]):
            return f"Digest({_is_repeated_hex_expr(node.args[0])})"
    return None


def _extract_name(node: ast.AST) -> Optional[str]:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    if isinstance(node, ast.Subscript):
        sl = node.slice
        if isinstance(sl, ast.Constant) and isinstance(sl.value, str):
            return sl.value
    return None


def scan_file(path: pathlib.Path) -> List[Dict[str, Any]]:
    rel = _rel(path)
    src = path.read_text(encoding="utf-8", errors="replace")
    try:
        tree = ast.parse(src, filename=rel)
    except SyntaxError:
        return []
    is_prod = _is_producer_file(rel)
    hits: List[Dict[str, Any]] = []

    for node in ast.walk(tree):
        lineno = getattr(node, "lineno", 0)

        # (a) repeated-hex digest literals anywhere in src/sclass/**/*.py
        rep = _is_repeated_hex_expr(node)
        if rep is not None:
            # Skip outer Add if already caught? Keep highest-level representation only
            hits.append({
                "kind": "A_HEX_LITERAL",
                "file": rel,
                "line": lineno,
                "symbol": "",
                "detail": rep,
            })

        # (b) literal booleans/verdicts/numerics assigned to evidence/decision keys in producer files
        if is_prod:
            if isinstance(node, ast.Assign):
                for tgt in node.targets:
                    if isinstance(tgt, ast.Subscript) and isinstance(tgt.slice, ast.Constant) and isinstance(tgt.slice.value, str):
                        key = tgt.slice.value
                        if TRUST_DIGEST_NAMES.search(key) or _is_repeated_hex_expr(node.value):
                            val_s = _is_constant_literal(node.value)
                            if val_s is None and isinstance(node.value, ast.List) and node.value.elts:
                                val_s = ast.unparse(node.value)[:80]
                            if val_s is not None:
                                hits.append({
                                    "kind": "B_EVIDENCE_LITERAL",
                                    "file": rel,
                                    "line": lineno,
                                    "symbol": key,
                                    "detail": f"[{key!r}] = {val_s}",
                                })
                        elif isinstance(node.value, ast.Constant) and isinstance(node.value.value, str) and node.value.value in VERDICT_STRINGS:
                            hits.append({
                                "kind": "B_EVIDENCE_LITERAL",
                                "file": rel,
                                "line": lineno,
                                "symbol": key,
                                "detail": f"[{key!r}] = {node.value.value!r}",
                            })
            elif isinstance(node, ast.Dict):
                for k, v in zip(node.keys, node.values):
                    if isinstance(k, ast.Constant) and isinstance(k.value, str) and v is not None:
                        key = k.value
                        if isinstance(v, ast.Constant) and v.value in VERDICT_STRINGS:
                            hits.append({
                                "kind": "B_EVIDENCE_LITERAL",
                                "file": rel,
                                "line": lineno,
                                "symbol": key,
                                "detail": f"{key!r}: {v.value!r}",
                            })
                        elif TRUST_DIGEST_NAMES.search(key) and isinstance(v, ast.Constant) and isinstance(v.value, bool):
                            hits.append({
                                "kind": "B_EVIDENCE_LITERAL",
                                "file": rel,
                                "line": lineno,
                                "symbol": key,
                                "detail": f"{key!r}: {v.value!r}",
                            })

        # (c) `a or b` fallback whose right side is a constant on a digest/verdict/trust fact
        if isinstance(node, ast.BoolOp) and isinstance(node.op, ast.Or) and len(node.values) >= 2:
            # Check non-condition usage: assigned to variable/subscript/dict/return/keyword
            parent_rhs = node.values[-1]
            left_names = []
            for v in node.values[:-1]:
                nm = _extract_name(v)
                if nm:
                    left_names.append(nm)
                elif isinstance(v, ast.Call) and isinstance(v.func, ast.Attribute) and v.func.attr == "get" and v.args:
                    if isinstance(v.args[0], ast.Constant) and isinstance(v.args[0].value, str):
                        left_names.append(v.args[0].value)
            matched = [n for n in left_names if TRUST_DIGEST_NAMES.search(n)]
            rhs_const = _is_constant_literal(parent_rhs)
            if matched and rhs_const is not None:
                # Filter out bare `or ""` used purely in `if not (x or "")`? Still report for completeness
                hits.append({
                    "kind": "C_OR_FALLBACK",
                    "file": rel,
                    "line": lineno,
                    "symbol": ",".join(matched),
                    "detail": ast.unparse(node)[:100],
                })

    # Deduplicate nested A_HEX_LITERAL on same (file, line)
    seen_a: Set[Tuple[str, int]] = set()
    deduped: List[Dict[str, Any]] = []
    for h in sorted(hits, key=lambda x: (x["kind"], x["file"], x["line"], -len(x["detail"]))):
        if h["kind"] == "A_HEX_LITERAL":
            key_a = (h["file"], h["line"])
            if key_a in seen_a:
                continue
            seen_a.add(key_a)
        deduped.append(h)
    return deduped


def _dict_keys_in_file(rel: str, func_names: Optional[Set[str]] = None) -> Tuple[Set[str], Set[str]]:
    """Return (written_keys, read_keys) for string literal dict keys in a file/functions."""
    p = REPO_ROOT / rel
    if not p.is_file():
        return set(), set()
    tree = ast.parse(p.read_text(encoding="utf-8", errors="replace"), filename=rel)
    written: Set[str] = set()
    read: Set[str] = set()

    def _visit(node: ast.AST) -> None:
        for child in ast.walk(node):
            if isinstance(child, ast.Dict):
                for k in child.keys:
                    if isinstance(k, ast.Constant) and isinstance(k.value, str):
                        written.add(k.value)
            if isinstance(child, ast.Assign):
                for t in child.targets:
                    if isinstance(t, ast.Subscript) and isinstance(t.slice, ast.Constant) and isinstance(t.slice.value, str):
                        written.add(t.slice.value)
            if isinstance(child, ast.Call) and isinstance(child.func, ast.Attribute) and child.func.attr == "get":
                if child.args and isinstance(child.args[0], ast.Constant) and isinstance(child.args[0].value, str):
                    read.add(child.args[0].value)
            if isinstance(child, ast.Subscript) and isinstance(child.slice, ast.Constant) and isinstance(child.slice.value, str):
                read.add(child.slice.value)

    if func_names is None:
        _visit(tree)
    else:
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name in func_names:
                _visit(node)
    return written, read


def scan_key_mismatches() -> List[Dict[str, Any]]:
    """(d) Check known shared record writer/reader pairs for key-name mismatches."""
    pairs = [
        (
            "adapter_registry_entry",
            "src/sclass/qualification/adapter_registry.py",
            {"_canonical_entry_tuple", "load_qualified_adapters", "record_qualified_adapter", "write_qualified_adapter"},
            "src/sclass/product/producers/b3_qualification.py",
            {"produce_pd_ch3_011"},
        ),
        (
            "qualification_record",
            "src/sclass/qualification/contract_constants.py",
            None,
            "src/sclass/product/oss_qualification_playbook.py",
            {"evaluate_pd_ch6_014_oss_qualification_record"},
        ),
        (
            "approval_record",
            "src/sclass/qualification/approvals.py",
            None,
            "src/sclass/qualification/adapter_registry.py",
            {"load_qualified_adapters"},
        ),
        (
            "pack_manifest",
            "src/sclass/knowledge/manifest.py",
            None,
            "src/sclass/lifecycle/knowledge_gates.py",
            None,
        ),
    ]
    results: List[Dict[str, Any]] = []
    for name, w_file, w_fns, r_file, r_fns in pairs:
        if not (REPO_ROOT / w_file).is_file() or not (REPO_ROOT / r_file).is_file():
            results.append({
                "kind": "D_KEY_PAIR",
                "record": name,
                "writer": w_file,
                "reader": r_file,
                "only_in_reader": [],
                "status": "SKIPPED_MISSING_FILE",
            })
            continue
        w_keys, w_also_read = _dict_keys_in_file(w_file, w_fns)
        writer_vocab = w_keys | w_also_read
        # For adapter_registry_entry, also include exact quoted field tuples in required_str
        if name == "adapter_registry_entry":
            src = (REPO_ROOT / w_file).read_text(encoding="utf-8", errors="replace")
            t = ast.parse(src)
            for n in ast.walk(t):
                if isinstance(n, ast.Assign):
                    for tgt in n.targets:
                        if isinstance(tgt, ast.Name) and tgt.id == "required_str" and isinstance(n.value, ast.Tuple):
                            for e in n.value.elts:
                                if isinstance(e, ast.Constant) and isinstance(e.value, str):
                                    writer_vocab.add(e.value)
        _, r_keys = _dict_keys_in_file(r_file, r_fns)
        only_reader = sorted(r_keys - writer_vocab)
        results.append({
            "kind": "D_KEY_PAIR",
            "record": name,
            "writer": w_file,
            "reader": r_file,
            "only_in_reader": only_reader,
            "status": "MISMATCH" if only_reader else "OK",
        })
    return results



def scan_kw_hex_pins(repo_root: pathlib.Path = REPO_ROOT) -> List[Dict[str, Any]]:
    """SD-5 class (e): scan call keyword args with >=32-char hex string literals across src/sclass."""
    hex_re = re.compile(r"^(?:sha256:|ed25519:)?[0-9a-fA-F]{32,}$")
    hits: List[Dict[str, Any]] = []
    src_root = repo_root / "src/sclass"
    if not src_root.is_dir():
        return hits
    for py in sorted(src_root.rglob("*.py")):
        rel = py.relative_to(repo_root).as_posix()
        try:
            tree = ast.parse(py.read_text(encoding="utf-8"), filename=rel)
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                for kw in node.keywords:
                    if kw.arg and isinstance(kw.value, ast.Constant) and type(kw.value.value) is str:
                        val = kw.value.value
                        if hex_re.match(val):
                            hits.append({
                                "kind": "KW_HEX_PIN",
                                "file": rel,
                                "line": kw.value.lineno,
                                "symbol": kw.arg,
                                "detail": val[:16] + "...",
                            })
    return hits


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    all_hits: List[Dict[str, Any]] = []
    for p in sorted(SRC_ROOT.rglob("*.py")):
        all_hits.extend(scan_file(p))
    key_pairs = scan_key_mismatches()
    kw_hex_hits = scan_kw_hex_pins()
    all_hits.extend(kw_hex_hits)

    if args.json:
        print(json.dumps({"hits": all_hits, "key_pairs": key_pairs, "kw_hex_pins": kw_hex_hits}, indent=2, sort_keys=True))
    else:
        by_kind: Dict[str, int] = {}
        for h in all_hits:
            by_kind[h["kind"]] = by_kind.get(h["kind"], 0) + 1
            print(f"{h['kind']} | {h['file']}:{h['line']} | {h['symbol']} | {h['detail']}")
        print("--- KEY PAIRS ---")
        for kp in key_pairs:
            print(f"D_KEY_PAIR | {kp['record']} | {kp['status']} | only_in_reader={kp['only_in_reader']}")
        print(f"SUMMARY total_hits={len(all_hits)} counts={json.dumps(by_kind, sort_keys=True)} key_mismatches={sum(1 for k in key_pairs if k['status']=='MISMATCH')} kw_hex_pins={len(kw_hex_hits)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
