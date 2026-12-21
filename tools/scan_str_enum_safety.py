#!/usr/bin/env python3
"""Class-wide AST scanner for (str, Enum) safety and default-returning parse helpers.

Finds:
1. All `class Foo(str, Enum)` / `class Foo(str, enum.Enum)` definitions in src/sclass.
2. Call sites passing variables/attributes/literals into `str(...)` or `int(...)`
   where an enum class name, typed annotation, or enum-bearing parameter/local may flow.
3. String comparisons against enum values or `str(x)` / `f"{x}"` expressions where
   `x` is typed as / named after a `(str, Enum)` class.
4. Any `parse*` / `_parse*` function that catches an exception and returns a constant
   default (fail-open default return).

Python 3.11+ changed `str(MyStrEnum.MEMBER)` from `'value'` to `'MyStrEnum.MEMBER'`
(PEP 663). Unwrapping `.value` before string/int parsing prevents silent downgrades.
"""
from __future__ import annotations

import argparse
import ast
import csv
import pathlib
from dataclasses import dataclass
from typing import Dict, List, Set, Tuple

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC_ROOT = REPO_ROOT / "src" / "sclass"


@dataclass(frozen=True)
class EnumClassInfo:
    name: str
    module_path: str
    line: int
    members: Tuple[str, ...]
    values: Tuple[str, ...]


@dataclass(frozen=True)
class ScanHit:
    hit_id: str
    category: str  # ENUM_STR_CALL | ENUM_INT_CALL | ENUM_STR_CMP | ENUM_FSTRING | PARSE_DEFAULT_RETURN
    module: str
    line: int
    symbol: str
    snippet: str
    detail: str


def _is_str_enum_base(base: ast.expr) -> bool:
    if isinstance(base, ast.Name):
        return base.id == "str"
    return False


def _is_enum_base(base: ast.expr) -> bool:
    if isinstance(base, ast.Name):
        return base.id == "Enum"
    if isinstance(base, ast.Attribute):
        return base.attr == "Enum"
    return False


def collect_str_enums(src_root: pathlib.Path = SRC_ROOT, repo_root: pathlib.Path = REPO_ROOT) -> List[EnumClassInfo]:
    out: List[EnumClassInfo] = []
    for py_path in sorted(src_root.rglob("*.py")):
        tree = ast.parse(py_path.read_text(encoding="utf-8"), filename=str(py_path))
        rel = py_path.relative_to(repo_root).as_posix()
        for node in ast.walk(tree):
            if not isinstance(node, ast.ClassDef):
                continue
            has_str = any(_is_str_enum_base(b) for b in node.bases)
            has_enum = any(_is_enum_base(b) for b in node.bases)
            if not (has_str and has_enum):
                continue
            members: List[str] = []
            values: List[str] = []
            for stmt in node.body:
                if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 and isinstance(stmt.targets[0], ast.Name):
                    if isinstance(stmt.value, ast.Constant) and isinstance(stmt.value.value, str):
                        members.append(stmt.targets[0].id)
                        values.append(stmt.value.value)
            out.append(EnumClassInfo(node.name, rel, node.lineno, tuple(members), tuple(values)))
    return out


def _camel_to_snake(name: str) -> str:
    out: List[str] = []
    for i, ch in enumerate(name):
        if ch.isupper() and i > 0 and (not name[i - 1].isupper() or (i + 1 < len(name) and name[i + 1].islower())):
            out.append("_")
        out.append(ch.lower())
    return "".join(out)


def _annotation_mentions_enum(ann: ast.expr | None, enum_names: Set[str]) -> Set[str]:
    if ann is None:
        return set()
    found: Set[str] = set()
    for node in ast.walk(ann):
        if isinstance(node, ast.Name) and node.id in enum_names:
            found.add(node.id)
        elif isinstance(node, ast.Attribute) and node.attr in enum_names:
            found.add(node.attr)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            for en in enum_names:
                if en in node.value:
                    found.add(en)
    return found


def _is_constant_default(node: ast.expr | None) -> bool:
    if node is None:
        return True
    if isinstance(node, ast.Constant):
        return True
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)) and isinstance(node.operand, ast.Constant):
        return True
    if isinstance(node, (ast.List, ast.Tuple, ast.Dict, ast.Set)) and not node.elts if hasattr(node, "elts") else isinstance(node, ast.Dict) and not node.keys:
        return True
    return False


def _expr_references_vars(expr: ast.expr, names: Set[str]) -> Set[str]:
    hits: Set[str] = set()
    for node in ast.walk(expr):
        if isinstance(node, ast.Name) and node.id in names:
            hits.add(node.id)
    return hits


def scan_repo(src_root: pathlib.Path = SRC_ROOT, repo_root: pathlib.Path = REPO_ROOT) -> Tuple[List[EnumClassInfo], List[ScanHit]]:
    enums = collect_str_enums(src_root, repo_root)
    enum_names = {e.name for e in enums}
    enum_snake_tokens = {_camel_to_snake(e.name) for e in enums} | {"lane", "depth", "phase", "verdict"}
    hits: List[ScanHit] = []

    def _add(cat: str, rel: str, line: int, symbol: str, lines: List[str], detail: str) -> None:
        snip = lines[line - 1].strip() if 0 < line <= len(lines) else ""
        hid = f"{cat}:{rel}:{line}:{symbol}"
        hits.append(ScanHit(hid, cat, rel, line, symbol, snip, detail))

    def _var_matches_enum_name(vname: str) -> bool:
        vl = vname.lower()
        return any(tok in vl for tok in enum_snake_tokens)

    for py_path in sorted(src_root.rglob("*.py")):
        raw = py_path.read_text(encoding="utf-8")
        lines = raw.splitlines()
        tree = ast.parse(raw, filename=str(py_path))
        rel = py_path.relative_to(repo_root).as_posix()

        # Check functions / methods
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue

            # 1) Parse helpers returning a constant default inside except handler
            if "parse" in node.name.lower():
                for sub in ast.walk(node):
                    if isinstance(sub, ast.ExceptHandler):
                        for stmt in sub.body:
                            if isinstance(stmt, ast.Return) and _is_constant_default(stmt.value):
                                _add(
                                    "PARSE_DEFAULT_RETURN",
                                    rel,
                                    stmt.lineno,
                                    node.name,
                                    lines,
                                    f"except handler returns constant default {ast.unparse(stmt.value) if stmt.value else 'None'}",
                                )

            # 2) Track parameters/locals annotated with any (str, Enum) class
            enum_vars: Dict[str, Set[str]] = {}
            all_args = (
                list(node.args.posonlyargs)
                + list(node.args.args)
                + list(node.args.kwonlyargs)
            )
            for arg in all_args:
                ens = _annotation_mentions_enum(arg.annotation, enum_names)
                if ens:
                    enum_vars[arg.arg] = ens
            for sub in ast.walk(node):
                if isinstance(sub, ast.AnnAssign) and isinstance(sub.target, ast.Name):
                    ens = _annotation_mentions_enum(sub.annotation, enum_names)
                    if ens:
                        enum_vars.setdefault(sub.target.id, set()).update(ens)
                elif isinstance(sub, ast.Assign) and len(sub.targets) == 1 and isinstance(sub.targets[0], ast.Name):
                    val = sub.value
                    if isinstance(val, ast.Attribute) and isinstance(val.value, ast.Name) and val.value.id in enum_names:
                        enum_vars.setdefault(sub.targets[0].id, set()).add(val.value.id)
                    elif isinstance(val, ast.Call) and isinstance(val.func, ast.Name) and val.func.id in enum_names:
                        enum_vars.setdefault(sub.targets[0].id, set()).add(val.func.id)

            var_names = set(enum_vars.keys())
            for sub in ast.walk(node):
                # str(x) or int(x) where x is enum-typed, direct Enum.MEMBER, or untyped enum-named var
                if isinstance(sub, ast.Call) and isinstance(sub.func, ast.Name) and sub.func.id in ("str", "int") and sub.args:
                    arg0 = sub.args[0]
                    # Skip safe `.value` unwrap
                    if isinstance(arg0, ast.Attribute) and arg0.attr == "value":
                        continue
                    matched_vars = _expr_references_vars(arg0, var_names)
                    direct_enum = None
                    if isinstance(arg0, ast.Attribute) and isinstance(arg0.value, ast.Name) and arg0.value.id in enum_names:
                        direct_enum = f"{arg0.value.id}.{arg0.attr}"
                    if matched_vars or direct_enum:
                        cat = "ENUM_STR_CALL" if sub.func.id == "str" else "ENUM_INT_CALL"
                        sym = direct_enum or ",".join(sorted(matched_vars))
                        _add(cat, rel, sub.lineno, f"{node.name}:{sym}", lines, f"{sub.func.id}({ast.unparse(arg0)}) may receive str-Enum without .value")
                    elif isinstance(arg0, ast.Name) and _var_matches_enum_name(arg0.id):
                        cat = "UNTYPED_ENUM_NAME_STR" if sub.func.id == "str" else "UNTYPED_ENUM_NAME_INT"
                        _add(cat, rel, sub.lineno, f"{node.name}:{arg0.id}", lines, f"{sub.func.id}({arg0.id}) matches str-Enum name pattern without .value unwrap")

                # f"{x}" where x is enum-typed without .value
                elif isinstance(sub, ast.JoinedStr):
                    for part in sub.values:
                        if isinstance(part, ast.FormattedValue):
                            vexpr = part.value
                            if isinstance(vexpr, ast.Attribute) and vexpr.attr == "value":
                                continue
                            matched_vars = _expr_references_vars(vexpr, var_names)
                            if matched_vars:
                                _add("ENUM_FSTRING", rel, part.lineno, f"{node.name}:{','.join(sorted(matched_vars))}", lines, f"f-string formats {ast.unparse(vexpr)} without .value")

                # Compare enum-typed var directly against str literal
                elif isinstance(sub, ast.Compare):
                    sides = [sub.left] + list(sub.comparators)
                    has_enum_var = any(
                        isinstance(s, ast.Name) and s.id in var_names
                        for s in sides
                    )
                    has_str_lit = any(
                        isinstance(s, ast.Constant) and isinstance(s.value, str)
                        for s in sides
                    )
                    if has_enum_var and has_str_lit:
                        ev = sorted({s.id for s in sides if isinstance(s, ast.Name) and s.id in var_names})
                        _add("ENUM_STR_CMP", rel, sub.lineno, f"{node.name}:{','.join(ev)}", lines, f"direct comparison {ast.unparse(sub)} between str-Enum var and str literal")

    # Deduplicate while preserving deterministic order
    seen: Set[str] = set()
    uniq: List[ScanHit] = []
    for h in sorted(hits, key=lambda x: (x.category, x.module, x.line, x.symbol)):
        if h.hit_id not in seen:
            seen.add(h.hit_id)
            uniq.append(h)
    return enums, uniq


def main() -> int:
    parser = argparse.ArgumentParser(description="Scan src/sclass for (str, Enum) safety and parse-default risks.")
    parser.add_argument("--out-csv", default="", help="Optional CSV output path.")
    parser.add_argument("--check-dispositions", default="", help="Verify every hit has a non-empty disposition in CSV.")
    args = parser.parse_args()

    enums, hits = scan_repo()
    print(f"STR_ENUM_CLASSES={len(enums)}")
    for e in enums:
        print(f"  ENUM {e.module_path}:{e.line} class {e.name} ({len(e.members)} members)")
    print(f"SCAN_HITS={len(hits)}")
    by_cat: Dict[str, int] = {}
    for h in hits:
        by_cat[h.category] = by_cat.get(h.category, 0) + 1
        print(f"  HIT [{h.category}] {h.module}:{h.line} {h.symbol} | {h.detail} | {h.snippet}")
    print(f"BY_CATEGORY={by_cat}")

    if args.out_csv:
        out_p = pathlib.Path(args.out_csv)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        with out_p.open("w", encoding="utf-8", newline="\n") as fh:
            w = csv.DictWriter(
                fh,
                fieldnames=["hit_id", "category", "module", "line", "symbol", "detail", "snippet", "disposition", "reason"],
                lineterminator="\n",
            )
            w.writeheader()
            for h in hits:
                w.writerow({
                    "hit_id": h.hit_id,
                    "category": h.category,
                    "module": h.module,
                    "line": h.line,
                    "symbol": h.symbol,
                    "detail": h.detail,
                    "snippet": h.snippet,
                    "disposition": "",
                    "reason": "",
                })

    if args.check_dispositions:
        disp_p = pathlib.Path(args.check_dispositions)
        if not disp_p.is_file():
            print(f"FAIL: missing dispositions CSV: {disp_p}")
            return 2
        with disp_p.open("r", encoding="utf-8", newline="") as fh:
            rows = list(csv.DictReader(fh))
        disp_by_id = {r["hit_id"]: (r.get("disposition", "").strip(), r.get("reason", "").strip()) for r in rows}
        missing = [h.hit_id for h in hits if not disp_by_id.get(h.hit_id, ("", ""))[0] or not disp_by_id.get(h.hit_id, ("", ""))[1]]
        stale = sorted(set(disp_by_id.keys()) - {h.hit_id for h in hits})
        print(f"DISPOSITION_CHECK | hits={len(hits)} recorded={len(rows)} missing={len(missing)} stale={len(stale)}")
        if missing:
            for mid in missing:
                print(f"  MISSING_DISPOSITION: {mid}")
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
