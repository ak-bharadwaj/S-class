"""W6 & F-13 Guards: Single Definitions & All 11 Aggregate Phase Gate Wrappers."""
from __future__ import annotations

import ast
import json
import pathlib
import sys

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
for _p in (REPO_ROOT, REPO_ROOT / "src", REPO_ROOT / "10-CONFORMANCE", REPO_ROOT / "20-RUNTIME"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from sclass.config.canonical import (  # noqa: E402
    AuthorityClass,
    QUALIFIED_EVALUATOR_BOUNDARY,
    STANDARD_LIFECYCLE_PHASES,
)
from sclass.product.gate import GateOutput, GateState  # noqa: E402
from sclass.product.registry import (  # noqa: E402
    PHASE_AGGREGATE_GATE_MAP,
    evaluate_phase_aggregate_gate,
)
from tests.helpers.qualification_helpers import test_only_registry_authority  # noqa: E402


def test_w6_single_definitions_across_src_sclass() -> None:
    src_dir = REPO_ROOT / "src" / "sclass"
    authority_class_defs = []
    phase_literal_defs = []
    qeb_assigns = []
    sha256_regex_defs = []
    canon_json_fn_defs = []

    expected_phases = tuple(f"P{i}" for i in range(12))

    for py in sorted(src_dir.rglob("*.py")):
        rel = py.relative_to(REPO_ROOT).as_posix()
        tree = ast.parse(py.read_text(encoding="utf-8"), filename=rel)
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef) and node.name == "AuthorityClass":
                authority_class_defs.append(rel)
            elif isinstance(node, (ast.Assign, ast.AnnAssign)):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                for tgt in targets:
                    if isinstance(tgt, ast.Name) and node.value is not None:
                        if tgt.id == "QUALIFIED_EVALUATOR_BOUNDARY":
                            qeb_assigns.append(rel)
                        elif isinstance(node.value, (ast.Tuple, ast.List, ast.Set)):
                            elts = [e.value for e in node.value.elts if isinstance(e, ast.Constant) and isinstance(e.value, str)]
                            if tuple(sorted(elts)) == tuple(sorted(expected_phases)) and len(elts) == 12:
                                phase_literal_defs.append(f"{rel}:{tgt.id}")
                        elif "SHA256" in tgt.id and tgt.id != "_COMMIT_SHA256_RE" and "re.compile" in ast.unparse(node.value):
                            sha256_regex_defs.append(f"{rel}:{tgt.id}")
            elif isinstance(node, ast.FunctionDef) and node.name in {
                "canonical_json",
                "canonical_json_str",
                "canonical_json_bytes",
                "compute_sha256_json",
                "sha256_hex_bytes",
            }:
                # f10_validation/audit_export thin aliases delegate to config.canonical; inspect canonical.py
                if rel == "src/sclass/config/canonical.py":
                    canon_json_fn_defs.append(node.name)

    assert authority_class_defs == ["src/sclass/config/canonical.py"], authority_class_defs
    assert qeb_assigns == ["src/sclass/config/canonical.py"], qeb_assigns
    assert QUALIFIED_EVALUATOR_BOUNDARY == "QUALIFIED_EVALUATOR"
    assert sha256_regex_defs == [
        "src/sclass/config/canonical.py:SHA256_HEX_RE",
        "src/sclass/config/canonical.py:SHA256_PREFIXED_RE",
    ], sha256_regex_defs
    assert len(canon_json_fn_defs) == 4
    # Phase tuple/set literal only in canonical.py (and oss/steppack/schemas derive from it)
    assert all(p.startswith("src/sclass/config/canonical.py:") or p.startswith("src/sclass/product/oss_qualification_playbook.py") for p in phase_literal_defs), phase_literal_defs

    # Verify AuthorityClass members match Appendix A schemas verbatim
    schema = json.loads((REPO_ROOT / "src/sclass/product/schemas/common_phase_artifact.json").read_text(encoding="utf-8"))
    schema_enum = tuple(schema["properties"]["authority_class"]["enum"])
    assert tuple(m.value for m in AuthorityClass) == schema_enum
    assert STANDARD_LIFECYCLE_PHASES == expected_phases


def test_f13_all_11_aggregate_phase_wrappers_wired_and_fail_closed() -> None:
    assert len(PHASE_AGGREGATE_GATE_MAP) == 11
    auth = test_only_registry_authority()
    for group in PHASE_AGGREGATE_GATE_MAP:
        denied = evaluate_phase_aggregate_gate(group, {}, authority=None)
        assert isinstance(denied, GateOutput) and denied.state is GateState.MISSING
        assert denied.detail == "missing_or_invalid_authority"

        res = evaluate_phase_aggregate_gate(group, {}, authority=auth)
        assert res is not None


def test_f13_runtime_and_semantics_facades_documented() -> None:
    rt = (REPO_ROOT / "src" / "sclass" / "runtime.py").read_text(encoding="utf-8")
    sm = (REPO_ROOT / "src" / "sclass" / "semantics.py").read_text(encoding="utf-8")
    assert "DOCUMENTED KEEP" in rt and "test_import_direction_guard.py" in rt
    assert "DOCUMENTED KEEP" in sm and "test_import_direction_guard.py" in sm
