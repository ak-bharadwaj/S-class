"""W4 guard: zero bypass symbols in src/ (F-01..F-06)."""
from __future__ import annotations

import ast
import pathlib
import re
from typing import Dict, List, Tuple

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
SRC_DIR = REPO_ROOT / "src"

ALLOWED_GATE_CAPABILITY_FILES = frozenset({
    "src/sclass/workers/harness.py",
})

_FORBIDDEN_CAP_ATTRS = frozenset({"_gate_capability", "_run_from_gate"})

FORBIDDEN_PATTERNS: Tuple[Tuple[str, re.Pattern[str], frozenset[str]], ...] = (
    ("_BOUNDARY_TEST_TOKEN", re.compile(r"\b_BOUNDARY_TEST_TOKEN\b"), frozenset()),
    ("_submit_internal", re.compile(r"\b_submit_internal\b"), frozenset()),
    ("Ed25519PrivateKey.generate", re.compile(r"Ed25519PrivateKey\.generate"), frozenset()),
    ("_run_from_gate", re.compile(r"\b_run_from_gate\b"), frozenset()),
    ("_gate_capability", re.compile(r"\b_gate_capability\b"), ALLOWED_GATE_CAPABILITY_FILES),
)


def scan_src_bypass_symbols(src_root: pathlib.Path = SRC_DIR, *, repo_root: pathlib.Path = REPO_ROOT) -> Dict[str, List[str]]:
    """Return map of symbol -> list of violating 'relpath:lineno: text' lines (incl. AST attribute checks)."""
    hits: Dict[str, List[str]] = {name: [] for name, _, _ in FORBIDDEN_PATTERNS}
    hits["AST_gate_attr"] = []
    for py_file in sorted(src_root.rglob("*.py")):
        rel = py_file.relative_to(repo_root).as_posix()
        src_text = py_file.read_text(encoding="utf-8")
        lines = src_text.splitlines()
        for idx, line in enumerate(lines, 1):
            for name, pat, allowed in FORBIDDEN_PATTERNS:
                if rel in allowed:
                    continue
                if pat.search(line):
                    hits[name].append(f"{rel}:{idx}: {line.strip()}")
        tree = ast.parse(src_text, filename=rel)
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute) and node.attr in _FORBIDDEN_CAP_ATTRS:
                hits["AST_gate_attr"].append(f"{rel}:{node.lineno}: .{node.attr}")
            elif (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id in ("getattr", "hasattr", "setattr")
                and len(node.args) >= 2
                and isinstance(node.args[1], ast.Constant)
                and node.args[1].value in _FORBIDDEN_CAP_ATTRS
            ):
                hits["AST_gate_attr"].append(f"{rel}:{node.lineno}: {node.func.id}(..., {node.args[1].value!r})")
    return hits


def test_w4_zero_bypass_symbols_in_src() -> None:
    hits = scan_src_bypass_symbols()
    violations = {k: v for k, v in hits.items() if v}
    assert violations == {}, f"Forbidden bypass symbols detected in src/: {violations}"


def test_w4_scanner_rejects_seeded_bypass_tokens(tmp_path: pathlib.Path) -> None:
    fake_repo = tmp_path
    fake_src = fake_repo / "src" / "sclass"
    fake_src.mkdir(parents=True)
    bad = fake_src / "bad.py"
    bad.write_text(
        "tok = _BOUNDARY_TEST_TOKEN\n"
        "cp._submit_internal(cmd)\n"
        "k = Ed25519PrivateKey.generate()\n"
        "cap = gate._gate_capability\n"
        "res = boundary._run_from_gate(cap, [])\n",
        encoding="utf-8",
    )
    hits = scan_src_bypass_symbols(fake_repo / "src", repo_root=fake_repo)
    for sym in ("_BOUNDARY_TEST_TOKEN", "_submit_internal", "Ed25519PrivateKey.generate", "_run_from_gate", "_gate_capability"):
        assert len(hits[sym]) == 1, f"Scanner failed to flag seeded {sym}: {hits}"
    assert len(hits["AST_gate_attr"]) == 2, f"AST scanner missed attribute bypasses: {hits['AST_gate_attr']}"
