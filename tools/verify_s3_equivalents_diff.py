#!/usr/bin/env python3
"""Differential equivalence verifier for X3 Session S3 (B2) mutants.

Applies each mutant listed for S3 modules in product/MUTATION-EQUIVALENTS.csv
to an isolated in-memory module copy (or a temporary src/ tree for import-time
mutants), runs original vs mutant on documented boundary, malformed,
out-of-order, wrong-type, and public-caller inputs, and records per-mutant
inputs_tried and diverged counts to product/evidence/s3_equivalents_diff.csv.

Exits 0 iff every tested mutant has diverged == 0 (and inputs_tried > 0).
"""
from __future__ import annotations

import argparse
import csv
import dataclasses
import importlib.util
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import types
from collections.abc import Mapping
from typing import Any, Callable

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))
if str(REPO_ROOT / "10-CONFORMANCE") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "10-CONFORMANCE"))
if str(REPO_ROOT / "20-RUNTIME") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "20-RUNTIME"))

from tools.mutation_sweep import AstMutant, generate_mutants_for_file

EQUIV_CSV = REPO_ROOT / "product" / "MUTATION-EQUIVALENTS.csv"
DEFAULT_OUT_CSV = REPO_ROOT / "product" / "evidence" / "s3_equivalents_diff.csv"

# CL-mandated verification order (B2 modules)
S3_MODULE_ORDER = (
    "src/sclass/product/predicate_evaluator.py",
    "src/sclass/qualification/sandbox_runner.py",
    "src/sclass/qualification/adapter_registry.py",
    "src/sclass/qualification/f10_validation.py",
    "src/sclass/product/metrics.py",
    "src/sclass/product/trust_model.py",
    "src/sclass/qualification/conformance_runner.py",
    "src/sclass/qualification/facts.py",
    "src/sclass/qualification/record_generator.py",
    "src/sclass/qualification/trust_keys.py",
)

S4_MODULE_ORDER = (
    "src/sclass/mcp/wire/idempotency.py",
    "src/sclass/mcp/wire/handlers.py",
)

S5A1_MODULE_ORDER = (
    "src/sclass/product/lifecycle_p0a.py",
    "src/sclass/product/lifecycle_p0b.py",
    "src/sclass/product/lifecycle_p1_p4.py",
    "src/sclass/product/lifecycle_p3b.py",
    "src/sclass/product/lifecycle_p11.py",
)

S5A2_MODULE_ORDER = (
    "src/sclass/product/claim_ledger.py",
    "src/sclass/product/performance_claims.py",
    "src/sclass/product/knowledge_package_quarantine.py",
    "src/sclass/product/execution_flow_testinput.py",
)

S5B_MODULE_ORDER = (
    "src/sclass/product/adapter_qualification_contract.py",
    "src/sclass/product/architecture_governance.py",
    "src/sclass/product/erratum_issue_registry.py",
    "src/sclass/product/f8_step_pack.py",
    "src/sclass/product/invalidation.py",
    "src/sclass/product/artifacts.py",
    "src/sclass/product/traceability.py",
    "src/sclass/guidance/wire_producers.py",
    "src/sclass/guidance/producers.py",
    "src/sclass/guidance/provenance.py",
    "src/sclass/guidance/steppack.py",
    "src/sclass/guidance/developer_actions.py",
)

STALE65_MODULE_ORDER = (
    "src/sclass/product/predicate_evaluator.py",
    "src/sclass/product/registry_adapters.py",
)

IMPORT_TIME_MUTANTS = frozenset({
    "src_sclass_product_predicate_evaluator-M0003",
    "src_sclass_product_predicate_evaluator-M0005",
    "src_sclass_product_predicate_evaluator-M0007",
    "src_sclass_qualification_f10_validation-M0003",
    "src_sclass_qualification_f10_validation-M0005",
    "src_sclass_qualification_f10_validation-M0007",
})


def _canon(obj: Any) -> Any:
    """Convert return values to deterministic, cross-module comparable representations."""
    if obj is None or isinstance(obj, (bool, int, float, str, bytes)):
        return (type(obj).__name__, obj)
    if dataclasses.is_dataclass(obj) and not isinstance(obj, type):
        return (
            "dc",
            type(obj).__name__,
            tuple((f.name, _canon(getattr(obj, f.name))) for f in dataclasses.fields(obj)),
        )
    if hasattr(obj, "value") and hasattr(obj, "name") and type(obj).__mro__[1].__name__ == "Enum":
        return ("enum", type(obj).__name__, obj.name, _canon(obj.value))
    if isinstance(obj, pathlib.Path):
        return ("path", str(obj))
    if isinstance(obj, dict):
        return ("dict", tuple(sorted(((repr(k), _canon(k)), _canon(v)) for k, v in obj.items())))
    if hasattr(obj, "items") and callable(obj.items) and not isinstance(obj, type):
        try:
            return ("map", type(obj).__name__, tuple(sorted(((repr(k), _canon(k)), _canon(v)) for k, v in obj.items())))
        except Exception:
            pass
    if isinstance(obj, (list, tuple)):
        return (type(obj).__name__, tuple(_canon(x) for x in obj))
    if isinstance(obj, (set, frozenset)):
        return (type(obj).__name__, tuple(sorted((repr(x), _canon(x)) for x in obj)))
    if hasattr(obj, "__dict__"):
        return ("obj", type(obj).__name__, tuple(sorted((k, _canon(v)) for k, v in obj.__dict__.items())))
    return (type(obj).__name__, repr(obj))


def _call_outcome(fn: Callable[[types.ModuleType, pathlib.Path], Any], mod: types.ModuleType, tmp: pathlib.Path) -> tuple[str, Any]:
    try:
        res = fn(mod, tmp)
        return ("ok", _canon(res))
    except BaseException as exc:
        return ("exc", type(exc).__name__, str(exc))


def _load_mod_from_source(mod_name: str, src_path: pathlib.Path, source: str) -> types.ModuleType:
    mod = types.ModuleType(mod_name)
    mod.__file__ = str(src_path)
    mod.__package__ = ".".join(src_path.relative_to(REPO_ROOT / "src").with_suffix("").parts[:-1])
    code = compile(source, str(src_path), "exec")
    sys.modules[mod_name] = mod
    try:
        exec(code, mod.__dict__)
    except Exception:
        sys.modules.pop(mod_name, None)
        raise
    return mod


def _import_time_diff(rel_path: str, mutant: AstMutant) -> tuple[int, int, str]:
    """Run original vs mutated module in clean subprocesses with only temp src on PYTHONPATH."""
    src_path = REPO_ROOT / rel_path
    import_name = ".".join(pathlib.PurePosixPath(rel_path).with_suffix("").parts[1:])
    probes = [
        ("normal_import", f"import {import_name} as m; print('OK', sorted(k for k in dir(m) if not k.startswith('__')))"),
        ("import_no_conformance", f"import sys; sys.path=[p for p in sys.path if '10-CONFORMANCE' not in p]; sys.modules.pop('sclass_semantics_v6_0_1', None); import {import_name} as m; print('OK', hasattr(m, 'BaseResult') or hasattr(m, 'DEFAULT_RESOURCE_LIMITS'))"),
        ("import_with_conf_already_in_path", f"import sys; p=r'{REPO_ROOT / '10-CONFORMANCE'}'; sys.path.append(p); sys.modules.pop('sclass_semantics_v6_0_1', None); import {import_name} as m; print('OK', len(sys.path) > 0)"),
        ("import_check_first_pos", f"import sys; sys.path=[p for p in sys.path if '10-CONFORMANCE' not in p]; sys.modules.pop('sclass_semantics_v6_0_1', None); import {import_name} as m; print('OK', any('10-CONFORMANCE' in p for p in sys.path))"),
    ]
    diverged = 0
    first_div = ""
    with tempfile.TemporaryDirectory(prefix="s3_diff_imp_") as td:
        mut_src_root = pathlib.Path(td) / "src"
        shutil.copytree(REPO_ROOT / "src", mut_src_root)
        shutil.copytree(REPO_ROOT / "10-CONFORMANCE", pathlib.Path(td) / "10-CONFORMANCE")
        shutil.copytree(REPO_ROOT / "20-RUNTIME", pathlib.Path(td) / "20-RUNTIME")
        target = mut_src_root / pathlib.Path(*pathlib.PurePosixPath(rel_path).parts[1:])
        target.write_text(mutant.mutated_source, encoding="utf-8")

        for label, code in probes:
            outs = []
            for sroot in (REPO_ROOT / "src", mut_src_root):
                env = dict(os.environ)
                env["PYTHONPATH"] = str(sroot)
                proc = subprocess.run(
                    [sys.executable, "-B", "-c", code],
                    cwd=str(REPO_ROOT),
                    env=env,
                    capture_output=True,
                    text=True,
                    timeout=15,
                    check=False,
                )
                outs.append((proc.returncode, proc.stdout.strip(), proc.stderr.strip()[-200:]))
            if outs[0] != outs[1]:
                diverged += 1
                if not first_div:
                    first_div = f"{label}: orig={outs[0]} vs mut={outs[1]}"
    return len(probes), diverged, first_div


# ---------------------------------------------------------------------------
# Case builders — each returns list of (case_label, callable(mod, tmp_dir))
# ---------------------------------------------------------------------------

def _cases_predicate_evaluator() -> list[tuple[str, Callable[[types.ModuleType, pathlib.Path], Any]]]:
    cases: list[tuple[str, Callable[[types.ModuleType, pathlib.Path], Any]]] = []

    # 1. VariableType.from_dict (L249: M0126, M0128-M0135)
    for dom in (
        [],
        [1],
        [1, 2],
        [2, 1],
        [1, 2, 3],
        [3, 1, 2],
        [1, 3, 2],
        [2, 3, 1],
        [5, 2],
        [0, 1, 2, 3],
        [1, 3],
        [-2, 0, -1],
        [-3, -2, -1],
        [1, 2, 2, 3],
        [10, 11, 12],
        [1, 1],
        [1.0],
        [1.0, 2.0],
        [1.5, 2.5, 3.5],
        ["a", "b"],
        [True, False],
    ):
        cases.append((f"vartype_int_{dom}", lambda m, _, d=dom: m.VariableType.from_dict("Int", {"type": "Int", "domain": list(d)})))
    cases.append(("vartype_int_range_spec", lambda m, _: m.VariableType.from_dict("Int", {"type": "Int", "domain": [1, 3], "note": "1..3"})))

    # 2. EvaluationOutcome docstring (M0019)
    cases.append(("eval_outcome_members", lambda m, _: [(x.name, x.value) for x in m.EvaluationOutcome]))

    # 3. tokenize structured token lists (M0520, M0541, M0542)
    for label, tok_in in (
        ("tok_qstr_quoted_abc", ['QUOTED_STRING("abc")']),
        ("tok_qstr_unquoted_abc", ["QUOTED_STRING(abc)"]),
        ("tok_qstr_unquoted_a", ["QUOTED_STRING(a)"]),
        ("tok_qstr_quoted_a", ['QUOTED_STRING("a")']),
        ("tok_qstr_empty_quoted", ['QUOTED_STRING("")']),
        ("tok_qstr_empty_unquoted", ["QUOTED_STRING()"]),
        ("tok_qstr_left_quote_only", ['QUOTED_STRING("abc)']),
        ("tok_qstr_right_quote_only", ['QUOTED_STRING(abc")']),
        ("tok_qstr_tuple", ('QUOTED_STRING("xy")',)),
        ("tok_qstr_tuple_unquoted", ("QUOTED_STRING(xy)",)),
        ("tok_int_str_list", ["INTEGER(1)", "IDENT(x)"]),
    ):
        cases.append((label, lambda m, _, ti=tok_in: m.tokenize(ti)))

    # 4. tokenize raw strings (operators M0620-M0650, escapes M0726-M0733, 1_a M0760, temporal M0773)
    for label, expr in (
        ("tok_op_not_exists", "NOT_EXISTS(a)"),
        ("tok_op_ge", "a GREATER_OR_EQUAL 1"),
        ("tok_op_le", "a LESS_OR_EQUAL 1"),
        ("tok_op_gt", "a GREATER_THAN 1"),
        ("tok_op_lt", "a LESS_THAN 1"),
        ("tok_op_ne", "a NOT_EQUALS 1"),
        ("tok_op_eq", "a EQUALS 1"),
        ("tok_op_lower_not_exists", "not_exists(a)"),
        ("tok_esc_quote", r'"a\"b"'),
        ("tok_esc_backslash", r'"a\\b"'),
        ("tok_esc_n", r'"a\nb"'),
        ("tok_esc_x", r'"a\xb"'),
        ("tok_num_underscore", "1_a"),
        ("tok_num_underscore_digit", "1_2"),
        ("tok_num_trailing_underscore", "1_"),
        ("tok_temporal_always", "ALWAYS(a)"),
        ("tok_temporal_eventually", "EVENTUALLY(a)"),
        ("tok_temporal_until", "a UNTIL b"),
        ("tok_temporal_next", "NEXT(a)"),
        ("tok_temporal_prefix", "ALWAYS_ON == 1"),
        ("tok_empty", ""),
    ):
        cases.append((label, lambda m, _, e=expr: m.tokenize(e)))

    # 5. Parser.parse FORALL (M0803)
    for expr in ("FORALL x: x == 1", "a == 1 AND FORALL", "FORALL", "x == 1"):
        cases.append((f"parse_{expr}", lambda m, _, e=expr: m.Parser(m.tokenize(e)).parse()))

    # 6. PredicateEvaluator.evaluate_base (M0908, M0912, M0914, M0920, M0940, M0941, M0946, M0953, M0955)
    def _eval_base(m: types.ModuleType, pred: str, schema_spec: dict[str, Any], budget: int = 100) -> Any:
        sch = {k: m.VariableType.from_dict(k, v) for k, v in schema_spec.items()}
        ast_node = m.Parser(m.tokenize(pred)).parse()
        return m.PredicateEvaluator.evaluate_base(ast_node, sch, budget=budget)

    int_1_3 = {"x": {"type": "Int", "domain": [1, 2, 3]}, "y": {"type": "Int", "domain": [1, 2, 3]}}
    bool_sch = {"b": {"type": "Bool"}}
    cases.extend([
        ("eb_sat", lambda m, _: _eval_base(m, "x == 2", int_1_3)),
        ("eb_unsat_filtered_empty", lambda m, _: _eval_base(m, "x == 99", int_1_3)),
        ("eb_unsat_two_vars", lambda m, _: _eval_base(m, "x == 1 AND y == 99", int_1_3)),
        ("eb_cross_var_or", lambda m, _: _eval_base(m, "x == y OR x == 1", int_1_3)),
        ("eb_cross_var_not", lambda m, _: _eval_base(m, "NOT (x == y)", int_1_3)),
        ("eb_cross_var_and", lambda m, _: _eval_base(m, "x == y AND x == 2", int_1_3)),
        ("eb_cross_var_unsat", lambda m, _: _eval_base(m, "x == y AND x == 1 AND y == 2", int_1_3)),
        ("eb_or_unsat", lambda m, _: _eval_base(m, "x == 99 OR x == 100", int_1_3)),
        ("eb_not_unsat", lambda m, _: _eval_base(m, "NOT (x >= 1)", int_1_3)),
        ("eb_bool_sat", lambda m, _: _eval_base(m, "b == TRUE", bool_sch)),
        ("eb_true", lambda m, _: _eval_base(m, "TRUE", int_1_3)),
        ("eb_false", lambda m, _: _eval_base(m, "FALSE", int_1_3)),
        ("eb_single_empty_domain", lambda m, _: _eval_base(m, "x == 1", {"x": {"type": "Int", "domain": []}})),
        ("eb_two_var_one_empty", lambda m, _: _eval_base(m, "x == y", {"x": {"type": "Int", "domain": [1, 2]}, "y": {"type": "Int", "domain": []}})),
        ("eb_budget_0", lambda m, _: _eval_base(m, "x == y", int_1_3, budget=0)),
        ("eb_unknown_var", lambda m, _: _eval_base(m, "z == 1", int_1_3)),
    ])

    # 7. PredicateEvaluator.classify (M1027, M1029)
    for label, old_p, new_p, s_old, s_new in (
        ("cls_equiv", "x == 1", "x == 1", int_1_3, int_1_3),
        ("cls_tight", "x >= 1", "x == 1", int_1_3, int_1_3),
        ("cls_weak", "x == 1", "x >= 1", int_1_3, int_1_3),
        ("cls_incomp", "x == 1", "x == 2", int_1_3, int_1_3),
        ("cls_taut", None, "TRUE", int_1_3, int_1_3),
        ("cls_contra", None, "FALSE", int_1_3, int_1_3),
        ("cls_inconclusive", "x == y", "x == 1", int_1_3, int_1_3),
        ("cls_domain_widen", "TRUE", "TRUE", {"x": {"type": "Int", "domain": [1, 2]}}, {"x": {"type": "Int", "domain": [1, 2, 3]}}),
        ("cls_domain_same", "TRUE", "TRUE", {"x": {"type": "Int", "domain": [1, 2]}}, {"x": {"type": "Int", "domain": [1, 2]}}),
    ):
        def _run_cls(m: types.ModuleType, _: pathlib.Path, op: str | None = old_p, np_: str = new_p, so: dict = s_old, sn: dict = s_new, lb: str = label) -> Any:
            s1 = {k: m.VariableType.from_dict(k, v) for k, v in sn.items()}
            s2 = {k: m.VariableType.from_dict(k, v) for k, v in so.items()}
            bud = 1 if lb == "cls_inconclusive" else 100
            return m.PredicateEvaluator.classify(op, np_, s1, s2, budget=bud)
        cases.append((label, _run_cls))

    # 8. map_to_gate_output (M1074-M1076, M1108, M1133, M1145, M1150, M1168, M1173, M1182)
    for consumer in ("weakening_control", "f1_adequacy", "p3_invariant", "bogus_consumer"):
        for c_name in ("TAUTOLOGY", "CONTRADICTORY", "EQUIVALENT", "TIGHTENING", "WEAKENING", "UNCLASSIFIED"):
            for approval in (None, {"approved": True}):
                def _run_mgo_c(m: types.ModuleType, _: pathlib.Path, cons: str = consumer, cn: str = c_name, ap: Any = approval) -> Any:
                    cres = m.ClassificationEvaluation(classification=m.Classification[cn], queries=())
                    return m.map_to_gate_output(class_res=cres, consumer=cons, authoritative_approval=ap)
                cases.append((f"mgo_{consumer}_{c_name}_{approval is not None}", _run_mgo_c))
        for r_name in ("SAT", "UNSAT", "INCONCLUSIVE"):
            def _run_mgo_e(m: types.ModuleType, _: pathlib.Path, cons: str = consumer, rn: str = r_name) -> Any:
                eres = m.BaseEvaluation(base_result=m.BaseResult[rn], predicate_digest="d", domain_estimate=1)
                return m.map_to_gate_output(eval_res=eres, consumer=cons)
            cases.append((f"mgo_{consumer}_{r_name}", _run_mgo_e))
    cases.append(("mgo_both_none", lambda m, _: m.map_to_gate_output(consumer="weakening_control")))

    # 9. evaluate_predicate_input (M1212, M1214, M1243, M1344)
    cases.extend([
        ("epi_binding_no_resolver", lambda m, _: m.evaluate_predicate_input({"requirement_ref": "r1"})),
        ("epi_domain_widen", lambda m, _: m.evaluate_predicate_input({"old_domain": {"x": [1, 2]}, "new_domain": {"x": [1, 2, 3]}})),
        ("epi_domain_same", lambda m, _: m.evaluate_predicate_input({"old_domain": {"x": [1, 2]}, "new_domain": {"x": [1, 2]}})),
        ("epi_domain_narrow", lambda m, _: m.evaluate_predicate_input({"old_domain": {"x": [1, 2, 3]}, "new_domain": {"x": [1, 2]}})),
        ("epi_f1_taut_with_approval", lambda m, _: m.evaluate_predicate_input({
            "predicate": "x >= 1",
            "schema": {"x": {"type": "Int", "domain": [1, 2]}},
            "consumer": "f1_adequacy",
            "authoritative_approval": {"approved": True},
        })),
        ("epi_contra_with_approval", lambda m, _: m.evaluate_predicate_input({
            "predicate": "x == 99",
            "schema": {"x": {"type": "Int", "domain": [1, 2]}},
            "consumer": "weakening_control",
            "authoritative_approval": {"approved": True},
        })),
        ("epi_sat_with_approval", lambda m, _: m.evaluate_predicate_input({
            "predicate": "x == 1",
            "schema": {"x": {"type": "Int", "domain": [1, 2]}},
            "consumer": "f1_adequacy",
            "authoritative_approval": {"approved": True},
        })),
        ("epi_true_with_approval", lambda m, _: m.evaluate_predicate_input({
            "predicate": "TRUE",
            "schema": {"x": {"type": "Int", "domain": [1, 2]}},
            "consumer": "weakening_control",
            "authoritative_approval": {"approved": True},
        })),
        # CL-class expanded cases: invalid/odd modes & enums, wrong types, missing keys, empty & None containers
        ("epi_none", lambda m, _: m.evaluate_predicate_input(None)),
        ("epi_empty", lambda m, _: m.evaluate_predicate_input({})),
        ("epi_str", lambda m, _: m.evaluate_predicate_input("bad")),
        ("epi_list", lambda m, _: m.evaluate_predicate_input([])),
        ("epi_bad_consumer", lambda m, _: m.evaluate_predicate_input({"predicate": "x == 1", "schema": {"x": {"type": "Int", "domain": [1, 2]}}, "consumer": "BOGUS"})),
        ("epi_empty_consumer", lambda m, _: m.evaluate_predicate_input({"predicate": "x == 1", "schema": {"x": {"type": "Int", "domain": [1, 2]}}, "consumer": ""})),
        ("epi_upper_consumer", lambda m, _: m.evaluate_predicate_input({"predicate": "x == 1", "schema": {"x": {"type": "Int", "domain": [1, 2]}}, "consumer": "F1_ADEQUACY"})),
        ("epi_none_pred", lambda m, _: m.evaluate_predicate_input({"predicate": None, "schema": {}, "consumer": "f1_adequacy"})),
        ("epi_empty_pred", lambda m, _: m.evaluate_predicate_input({"predicate": "", "schema": {}, "consumer": "f1_adequacy"})),
        ("epi_ws_pred", lambda m, _: m.evaluate_predicate_input({"predicate": "   ", "schema": {}, "consumer": "f1_adequacy"})),
        ("epi_int_pred", lambda m, _: m.evaluate_predicate_input({"predicate": 123, "schema": {}, "consumer": "f1_adequacy"})),
        ("epi_none_schema", lambda m, _: m.evaluate_predicate_input({"predicate": "x == 1", "schema": None, "consumer": "f1_adequacy"})),
        ("epi_bad_schema", lambda m, _: m.evaluate_predicate_input({"predicate": "x == 1", "schema": "bad", "consumer": "f1_adequacy"})),
        ("epi_empty_domain", lambda m, _: m.evaluate_predicate_input({"predicate": "x == 1", "schema": {"x": {"type": "Int", "domain": []}}, "consumer": "f1_adequacy"})),
        ("epi_rev_domain", lambda m, _: m.evaluate_predicate_input({"predicate": "x == 1", "schema": {"x": {"type": "Int", "domain": [5, 1]}}, "consumer": "f1_adequacy"})),
        ("epi_bad_type", lambda m, _: m.evaluate_predicate_input({"predicate": "x == 1", "schema": {"x": {"type": "BOGUS", "domain": [1, 2]}}, "consumer": "f1_adequacy"})),
        ("epi_old_new_empty", lambda m, _: m.evaluate_predicate_input({"old_domain": {}, "new_domain": {}})),
        ("epi_old_new_none", lambda m, _: m.evaluate_predicate_input({"old_domain": None, "new_domain": None})),
        ("epi_req_empty", lambda m, _: m.evaluate_predicate_input({"requirement_ref": ""})),
        ("epi_req_none", lambda m, _: m.evaluate_predicate_input({"requirement_ref": None})),
        ("epi_f1_taut_no_app", lambda m, _: m.evaluate_predicate_input({"predicate": "x >= 1", "schema": {"x": {"type": "Int", "domain": [1, 2]}}, "consumer": "f1_adequacy"})),
        ("epi_p3_inv_unsat", lambda m, _: m.evaluate_predicate_input({"predicate": "x == 99", "schema": {"x": {"type": "Int", "domain": [1, 2]}}, "consumer": "p3_invariant"})),
        ("epi_p3_inv_sat", lambda m, _: m.evaluate_predicate_input({"predicate": "x == 1", "schema": {"x": {"type": "Int", "domain": [1, 2]}}, "consumer": "p3_invariant"})),
        ("epi_p3_inv_taut", lambda m, _: m.evaluate_predicate_input({"predicate": "x >= 1", "schema": {"x": {"type": "Int", "domain": [1, 2]}}, "consumer": "p3_invariant"})),
        ("epi_mgo_bad_cons", lambda m, _: m.map_to_gate_output(eval_res=m.BaseEvaluation(base_result=m.BaseResult.SAT, predicate_digest="d", domain_estimate=1), consumer="NOPE")),
        ("epi_mgo_empty_cons", lambda m, _: m.map_to_gate_output(eval_res=m.BaseEvaluation(base_result=m.BaseResult.UNSAT, predicate_digest="d", domain_estimate=1), consumer="")),
    ])
    return cases


def _cases_sandbox_runner() -> list[tuple[str, Callable[[types.ModuleType, pathlib.Path], Any]]]:
    SHA_A = "a" * 64
    cases: list[tuple[str, Callable[[types.ModuleType, pathlib.Path], Any]]] = []

    # _parse_logical_lock_lines (M0028)
    for label, txt in (
        ("plll_empty", ""),
        ("plll_ws_cont", "  \\\n  \\\n"),
        ("plll_comment_cont", "# c \\\n  \\\n"),
        ("plll_normal_cont", f"pkg==1.0 \\\n  --hash=sha256:{SHA_A} # c1 # c2\n"),
        ("plll_trailing_blank_cont", "pkg==1.0 \\\n   \n"),
        ("plll_hash_only", "# only\n"),
        ("plll_space_hash", " # inline\n"),
    ):
        cases.append((label, lambda m, _, t=txt: m._parse_logical_lock_lines(t)))

    # validate_lock_file (M0040, M0042, M0046, M0049, M0089, M0093, M0100)
    for label, txt in (
        ("vlf_empty", ""),
        ("vlf_comments", "# a\n  # b\n"),
        ("vlf_ws_cont", "  \\\n  \\\n"),
        ("vlf_space_hash", " # inline\n"),
        ("vlf_double_hash", f"pkg==1.0 --hash=sha256:{SHA_A} # c1 # c2\n"),
        ("vlf_triple_hash", f"pkg==1.0 --hash=sha256:{SHA_A} # c1 # c2 # c3\n"),
        ("vlf_valid", f"pkg==1.0 --hash=sha256:{SHA_A}\n"),
        ("vlf_unpinned", "pkg>=1.0\n"),
        ("vlf_missing_hash", "pkg==1.0\n"),
        ("vlf_bad_opt", "pkg==1.0 --trusted-host=x\n"),
        ("vlf_zero_hash", f"pkg==1.0 --hash=sha256:{'0'*64}\n"),
        ("vlf_mixed", f"pkg==1.0 --hash=sha256:{SHA_A}\nbad>=1\n"),
        ("vlf_hash_no_space", f"pkg==1.0#c --hash=sha256:{SHA_A}\n"),
    ):
        def _run_vlf(m: types.ModuleType, tmp: pathlib.Path, content: str = txt, lb: str = label) -> Any:
            p = tmp / f"{lb}.txt"
            p.write_text(content, encoding="utf-8")
            return m.validate_lock_file(p)
        cases.append((label, _run_vlf))
    cases.append(("vlf_missing_file", lambda m, tmp: m.validate_lock_file(tmp / "nope.txt")))

    # _find_site_packages & _compute_install_digest (M0125, M0128, M0148)
    def _run_fsp_empty(m: types.ModuleType, tmp: pathlib.Path) -> Any:
        d = tmp / "empty_venv"
        d.mkdir()
        return m._find_site_packages(d)

    def _run_fsp_file_at_win(m: types.ModuleType, tmp: pathlib.Path) -> Any:
        d = tmp / "file_venv"
        (d / "Lib").mkdir(parents=True)
        (d / "Lib" / "site-packages").write_text("not a dir", encoding="utf-8")
        return m._find_site_packages(d)

    def _run_fsp_file_at_posix(m: types.ModuleType, tmp: pathlib.Path) -> Any:
        d = tmp / "file_posix_venv"
        (d / "lib" / "python3.12").mkdir(parents=True)
        (d / "lib" / "python3.12" / "site-packages").write_text("not a dir", encoding="utf-8")
        return m._find_site_packages(d)

    def _run_fsp_real_and_digest(m: types.ModuleType, tmp: pathlib.Path) -> Any:
        d = tmp / "real_venv"
        sp = d / "Lib" / "site-packages"
        sp.mkdir(parents=True)
        (sp / "a.py").write_text("x=1\n", encoding="utf-8")
        (sp / "b.py").write_text("y=2\n", encoding="utf-8")
        sps = m._find_site_packages(d)
        return (len(sps), m._compute_install_digest(sps))

    def _run_digest_nonexistent_sp(m: types.ModuleType, tmp: pathlib.Path) -> Any:
        return m._compute_install_digest([tmp / "no_such_dir"])

    cases.extend([
        ("fsp_empty", _run_fsp_empty),
        ("fsp_file_at_win", _run_fsp_file_at_win),
        ("fsp_file_at_posix", _run_fsp_file_at_posix),
        ("fsp_real_and_digest", _run_fsp_real_and_digest),
        ("digest_nonexistent_sp", _run_digest_nonexistent_sp),
    ])

    # _parse_json_payload (M0318, M0323) — include bytes, str subclass, whitespace, malformed!
    class StrSub(str):
        pass

    for label, payload in (
        ("pjp_dict", {"a": 1}),
        ("pjp_list", [1, 2]),
        ("pjp_valid_str", '{"dependencies": []}'),
        ("pjp_empty_str", ""),
        ("pjp_ws_str", "   \n  "),
        ("pjp_bad_json", "{bad"),
        ("pjp_bytes_json", b'{"dependencies": []}'),
        ("pjp_bytearray_json", bytearray(b'{"dependencies": []}')),
        ("pjp_str_subclass", StrSub('{"dependencies": []}')),
        ("pjp_none", None),
        ("pjp_int", 123),
        ("pjp_bool", True),
    ):
        cases.append((label, lambda m, _, p=payload: m._parse_json_payload(p, "ERR_CODE")))

    # check_advisories_and_licenses (M0341, M0355, M0357, M0361, M0368, M0454, M0455, M0477)
    valid_audit = {"dependencies": [{"name": "demo", "vulns": []}]}
    valid_sbom = {
        "bomFormat": "CycloneDX",
        "components": [{
            "name": "demo",
            "hashes": [{"alg": "SHA-256", "content": SHA_A}],
            "licenses": [{"license": {"id": "MIT"}}],
        }],
    }
    def _sbom_with_lic(lic_val: Any) -> dict[str, Any]:
        return {
            "bomFormat": "CycloneDX",
            "components": [{
                "name": "demo",
                "hashes": [{"alg": "SHA-256", "content": SHA_A}],
                "licenses": lic_val,
            }],
        }

    for label, locks, audit, sbom in (
        ("cal_valid", {"demo==1.0.0": SHA_A}, valid_audit, valid_sbom),
        ("cal_double_eq_key", {"demo==1.0.0==extra": SHA_A}, valid_audit, valid_sbom),
        ("cal_bad_audit_str", {"demo==1.0.0": SHA_A}, "not-json", valid_sbom),
        ("cal_bad_audit_bytes", {"demo==1.0.0": SHA_A}, b'{"dependencies":[{"name":"demo","vulns":[]}]}', valid_sbom),
        ("cal_audit_int", {"demo==1.0.0": SHA_A}, "123", valid_sbom),
        ("cal_audit_bool", {"demo==1.0.0": SHA_A}, "true", valid_sbom),
        ("cal_audit_str_json", {"demo==1.0.0": SHA_A}, '"hello"', valid_sbom),
        ("cal_audit_null", {"demo==1.0.0": SHA_A}, "null", valid_sbom),
        ("cal_audit_list", {"demo==1.0.0": SHA_A}, [{"name": "demo", "vulns": []}], valid_sbom),
        ("cal_bad_sbom_str", {"demo==1.0.0": SHA_A}, valid_audit, "{bad"),
        ("cal_bad_sbom_bytes", {"demo==1.0.0": SHA_A}, valid_audit, json.dumps(valid_sbom).encode("utf-8")),
        ("cal_lic_empty_list", {"demo==1.0.0": SHA_A}, valid_audit, _sbom_with_lic([])),
        ("cal_lic_str", {"demo==1.0.0": SHA_A}, valid_audit, _sbom_with_lic("MIT")),
        ("cal_lic_int", {"demo==1.0.0": SHA_A}, valid_audit, _sbom_with_lic(123)),
        ("cal_lic_none", {"demo==1.0.0": SHA_A}, valid_audit, _sbom_with_lic(None)),
        ("cal_lic_dict", {"demo==1.0.0": SHA_A}, valid_audit, _sbom_with_lic({"license": {"id": "MIT"}})),
        ("cal_lic_empty_dict_entry", {"demo==1.0.0": SHA_A}, valid_audit, _sbom_with_lic([{}])),
        ("cal_lic_non_dict_entry", {"demo==1.0.0": SHA_A}, valid_audit, _sbom_with_lic(["MIT"])),
    ):
        cases.append((label, lambda m, _, l=locks, a=audit, s=sbom: m.check_advisories_and_licenses(l, a, s)))

    # run_sandbox_install: mocked venv.create & subprocess.run to hit M0190, M0203, M0206, M0207, M0256, M0305
    def _run_rsi_mock(m: types.ModuleType, tmp: pathlib.Path, *, bwrap_present: bool = False) -> Any:
        orig_which = m.shutil.which
        orig_create = m.venv.create
        orig_run = m.subprocess.run
        lock_p = tmp / "req.lock"
        lock_p.write_text(f"demo==1.0.0 --hash=sha256:{SHA_A}\n", encoding="utf-8")
        tr_p = tmp / ("tr_bwrap.log" if bwrap_present else "tr_nobwrap.log")

        def fake_create(venv_dir: pathlib.Path, **kwargs: Any) -> None:
            sp = venv_dir / "Lib" / "site-packages"
            sp.mkdir(parents=True)
            (sp / "subdir").mkdir()
            (sp / "pre.py").write_text("pre=1\n", encoding="utf-8")
            scripts = venv_dir / "Scripts"
            scripts.mkdir(parents=True)
            (scripts / "python.exe").write_text("", encoding="utf-8")

        def fake_run(cmd: list[str], **kwargs: Any) -> Any:
            # Find venv_dir from cmd and drop a newly installed file + subdir
            for tok in cmd:
                if "sclass_s2_venv_" in str(tok) or tok.endswith("python.exe"):
                    vp = pathlib.Path(tok)
                    if vp.name == "python.exe":
                        sp = vp.parent.parent / "Lib" / "site-packages"
                        (sp / "new_pkg.py").write_text("new=1\n", encoding="utf-8")
                        (sp / "new_dir").mkdir(exist_ok=True)
                        break
            return types.SimpleNamespace(returncode=0, stdout=b"ok\n", stderr=b"")

        m.shutil.which = lambda name: "/usr/bin/bwrap" if (bwrap_present and name == "bwrap") else None
        m.venv.create = fake_create
        m.subprocess.run = fake_run
        try:
            res = m.run_sandbox_install(lock_p, tr_p, use_bwrap=True if bwrap_present else False)
            # Note: transcript contains temp path name (prefix) if M0190 changes prefix,
            # so return both structured result and normalized header flag.
            return (
                res.verdict,
                res.install_succeeded,
                res.isolation_mode,
                res.reasons,
                res.install_digest,
                res.installed_files_count,
                res.returncode,
            )
        finally:
            m.shutil.which = orig_which
            m.venv.create = orig_create
            m.subprocess.run = orig_run

    def _run_rsi_prefix_check(m: types.ModuleType, tmp: pathlib.Path) -> Any:
        orig_which = m.shutil.which
        orig_create = m.venv.create
        orig_run = m.subprocess.run
        lock_p = tmp / "req_p.lock"
        lock_p.write_text(f"demo==1.0.0 --hash=sha256:{SHA_A}\n", encoding="utf-8")
        tr_p = tmp / "tr_p.log"
        seen_names: list[str] = []

        def fake_create(venv_dir: pathlib.Path, **kwargs: Any) -> None:
            seen_names.append(venv_dir.parent.name)
            sp = venv_dir / "Lib" / "site-packages"
            sp.mkdir(parents=True)
            scripts = venv_dir / "Scripts"
            scripts.mkdir(parents=True)
            (scripts / "python.exe").write_text("", encoding="utf-8")

        def fake_run(cmd: list[str], **kwargs: Any) -> Any:
            return types.SimpleNamespace(returncode=0, stdout=b"ok\n", stderr=b"")

        m.shutil.which = lambda name: None
        m.venv.create = fake_create
        m.subprocess.run = fake_run
        try:
            m.run_sandbox_install(lock_p, tr_p, use_bwrap=False)
            return any(n.startswith("sclass_s2_venv_") for n in seen_names)
        finally:
            m.shutil.which = orig_which
            m.venv.create = orig_create
            m.subprocess.run = orig_run

    cases.extend([
        ("rsi_mock_nobwrap", lambda m, tmp: _run_rsi_mock(m, tmp, bwrap_present=False)),
        ("rsi_mock_bwrap", lambda m, tmp: _run_rsi_mock(m, tmp, bwrap_present=True)),
        ("rsi_tmpdir_prefix", _run_rsi_prefix_check),
    ])
    return cases


def _cases_adapter_registry() -> list[tuple[str, Callable[[types.ModuleType, pathlib.Path], Any]]]:
    DIG_A = f"sha256:{'a' * 64}"
    DIG_B = f"sha256:{'b' * 64}"
    cases: list[tuple[str, Callable[[types.ModuleType, pathlib.Path], Any]]] = []

    # _extract_f10_category_for_must (M0023, M0024)
    from sclass.qualification import adapter_registry as real_ar
    raw_map = real_ar._get_must_engine_raw_map()
    all_musts = sorted(raw_map.keys())
    sample_musts = sorted({m for m in all_musts})
    cases.append(("extract_all_musts", lambda m, _: {mid: m._extract_f10_category_for_must(mid) for mid in sample_musts}))
    for mid_extra in ("PD-NOPE-999", "", "   ", "PD-CH2-042", "PD-F1-004", "PD-F10-001", "PD-F10-999"):
        cases.append((f"extract_{mid_extra!r}", lambda m, _, x=mid_extra: m._extract_f10_category_for_must(x)))
    for mid_ext in sorted(m for m in sample_musts if real_ar._is_extension_must(m))[:6]:
        cases.append((f"extract_ext_{mid_ext}", lambda m, _, x=mid_ext: m._extract_f10_category_for_must(x)))

    # write_empty_registry (M0067) — check raw bytes too (LF vs CRLF)!
    def _wer(m: types.ModuleType, tmp: pathlib.Path) -> Any:
        p = tmp / "reg.json"
        dig = m.write_empty_registry(p)
        return (dig, p.read_bytes())
    cases.append(("write_empty_registry_bytes", _wer))

    def _wer_nested(m: types.ModuleType, tmp: pathlib.Path) -> Any:
        p = tmp / "sub" / "nested" / "reg.json"
        dig = m.write_empty_registry(str(p))
        return (dig, p.read_bytes())
    cases.append(("write_empty_registry_nested_str", _wer_nested))

    # load_qualified_adapters (M0069, M0071)
    def _lqa_missing(m: types.ModuleType, tmp: pathlib.Path) -> Any:
        return m.load_qualified_adapters(tmp / "missing.json")

    def _lqa_dir(m: types.ModuleType, tmp: pathlib.Path) -> Any:
        d = tmp / "adir"
        d.mkdir()
        return m.load_qualified_adapters(d)

    def _lqa_file_content(content: str, lb: str) -> Callable[[types.ModuleType, pathlib.Path], Any]:
        def _fn(m: types.ModuleType, tmp: pathlib.Path) -> Any:
            p = tmp / f"{lb}.json"
            p.write_text(content, encoding="utf-8")
            return m.load_qualified_adapters(p)
        return _fn

    cases.extend([
        ("lqa_missing", _lqa_missing),
        ("lqa_dir", _lqa_dir),
        ("lqa_bad_json", _lqa_file_content("{bad", "bad")),
        ("lqa_empty_file", _lqa_file_content("", "empty")),
        ("lqa_json_list", _lqa_file_content("[]", "list")),
        ("lqa_json_null", _lqa_file_content("null", "null")),
        ("lqa_json_int", _lqa_file_content("42", "int")),
        ("lqa_missing_adapters_key", _lqa_file_content('{"schema_version":"1.0"}', "noadp")),
        ("lqa_adapters_not_dict", _lqa_file_content('{"schema_version":"1.0","adapters":[]}', "badadp")),
        ("lqa_empty_registry", _lqa_file_content('{"schema_version":"1.0","adapters":{}}', "emptyreg")),
    ])

    # Build one real signed entry fixture via temp keys to exercise M0202, M0282, M0285-M0363
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from sclass.qualification.conformance_runner import ConformanceSuiteResult, ConformanceVerdict
    from sclass.qualification.contract_constants import ADDITIONAL_PRODUCT_TESTS, FROZEN_ADAPTER_TESTS
    from sclass.qualification.f10_validation import build_approval_context_payload
    from sclass.qualification.facts import FactsVerdict, FactsVerificationResult
    from sclass.qualification.record_generator import ORDERED_16_FIELDS, generate_qualification_record
    from sclass.qualification.sandbox_runner import SandboxInstallResult, SandboxVerdict

    fixed_priv = Ed25519PrivateKey.from_private_bytes(b"\x11" * 32)
    fixed_pub_hex = fixed_priv.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw).hex()
    sha_c = "c" * 64
    base_facts = FactsVerificationResult("demo", FactsVerdict.VERIFIED, (), "L2", "PERMISSIVE", ("MIT",), "1" * 40, sha_c)
    base_sb = SandboxInstallResult(SandboxVerdict.VERIFIED, True, "BUBBLEWRAP", (), "tx.log", "b" * 64, "a" * 64, 1, 0)
    base_cf = ConformanceSuiteResult(
        adapter_id="demo", adapter_version="1.0.0", adapter_digest="a" * 64, category="schema validators",
        verdict=ConformanceVerdict.QUALIFIED,
        frozen_results={k: {"result": "PASS"} for k in FROZEN_ADAPTER_TESTS},
        additional_results={k: {"result": "PASS"} for k in ADDITIONAL_PRODUCT_TESTS},
        provenance_bindings=(), latency_breaches=(), failure_reasons=(), report_digest=sha_c,
    )
    base_vals = {f: f"v-{f}" for f in ORDERED_16_FIELDS if f not in ("qualification_status", "record_digest")}
    base_refs = {f: {"file_path": f"{f}.json", "sha256": sha_c} for f in ORDERED_16_FIELDS if f not in ("qualification_status", "record_digest")}
    base_qrec = generate_qualification_record(
        tool_id="demo", category="schema validators", as_of="2026-12-23",
        facts_result=base_facts, sandbox_result=base_sb, conformance_result=base_cf,
        field_values=base_vals, field_evidence_refs=base_refs,
    )
    base_ap = build_approval_context_payload(requester_principal_id="bob", approver_principal_id="alice", adapter_digest=DIG_A)

    def _make_reg_fixture(tmp: pathlib.Path) -> tuple[pathlib.Path, pathlib.Path, dict[str, Any]]:
        kf = tmp / "keys.json"
        kf.write_text(json.dumps({
            "schema_version": "1.0",
            "trusted_keys": [{"key_id": "k1", "trust_root": "r1", "principal_id": "alice", "public_key_hex": fixed_pub_hex, "status": "ACTIVE"}],
        }), encoding="utf-8")
        reg_p = tmp / "reg_populated.json"
        kwargs = dict(
            adapter_id="adp1", adapter_version="1.0.0", adapter_digest=DIG_A,
            category="schema validators", qualification_record=dict(base_qrec),
            qualification_record_ref="q.json", approval_set=dict(base_ap["approval_set"]),
            approval_context=dict(base_ap["approval_context"]),
            signing_private_key=fixed_priv, signer_key_id="k1",
            signer_trust_root="r1", signer_principal_id="alice",
            store_path=reg_p, trusted_keys_path=kf,
        )
        return reg_p, kf, kwargs

    def _rqa_and_bytes(m: types.ModuleType, tmp: pathlib.Path) -> Any:
        reg_p, kf, kw = _make_reg_fixture(tmp)
        res = m.register_qualified_adapter(**kw)
        return (res, reg_p.read_bytes() if reg_p.is_file() else b"")

    def _rqa_empty_approvals(m: types.ModuleType, tmp: pathlib.Path) -> Any:
        reg_p, kf, kw = _make_reg_fixture(tmp)
        kw["approval_set"] = dict(kw["approval_set"], approvals=[])
        return m.register_qualified_adapter(**kw)

    def _rqa_non_mapping_approval(m: types.ModuleType, tmp: pathlib.Path) -> Any:
        reg_p, kf, kw = _make_reg_fixture(tmp)
        kw["approval_set"] = dict(kw["approval_set"], approvals=["not-a-dict"])
        return m.register_qualified_adapter(**kw)

    def _rqa_bad_approvals_type(m: types.ModuleType, tmp: pathlib.Path) -> Any:
        reg_p, kf, kw = _make_reg_fixture(tmp)
        kw["approval_set"] = dict(kw["approval_set"], approvals="bad")
        return m.register_qualified_adapter(**kw)

    def _rqa_wrong_category(m: types.ModuleType, tmp: pathlib.Path) -> Any:
        reg_p, kf, kw = _make_reg_fixture(tmp)
        kw["category"] = "unknown-category"
        return m.register_qualified_adapter(**kw)

    def _rqa_ext_category(m: types.ModuleType, tmp: pathlib.Path) -> Any:
        reg_p, kf, kw = _make_reg_fixture(tmp)
        kw["category"] = next(iter(real_ar.EXTENSION_CATEGORIES))
        return m.register_qualified_adapter(**kw)

    def _rqa_bad_digest(m: types.ModuleType, tmp: pathlib.Path) -> Any:
        reg_p, kf, kw = _make_reg_fixture(tmp)
        kw["adapter_digest"] = "not-a-digest"
        return m.register_qualified_adapter(**kw)

    cases.extend([
        ("rqa_and_bytes", _rqa_and_bytes),
        ("rqa_empty_approvals", _rqa_empty_approvals),
        ("rqa_non_mapping_approval", _rqa_non_mapping_approval),
        ("rqa_bad_approvals_type", _rqa_bad_approvals_type),
        ("rqa_wrong_category", _rqa_wrong_category),
        ("rqa_ext_category", _rqa_ext_category),
        ("rqa_bad_digest", _rqa_bad_digest),
    ])

    # Unpack is_adapter_qualified into individual cases
    for aid in ("adp1", "missing", "", "   ", None, 123, [], {"a": 1}, "ADP1"):
        def _iaq_one(m: types.ModuleType, tmp: pathlib.Path, a: Any = aid) -> Any:
            reg_p, _, kw = _make_reg_fixture(tmp)
            m.register_qualified_adapter(**kw)
            return m.is_adapter_qualified(a, store_path=reg_p)
        cases.append((f"iaq_{aid!r}", _iaq_one))

    # Unpack has_qualified_adapter_for_must into individual cases (>= 30 cases here)
    ext_musts = sorted(mid for mid in sample_musts if real_ar._is_extension_must(mid))[:2]
    decl_must = next((mid for mid in sample_musts if real_ar._extract_f10_category_for_must(mid) == "schema validators"), "PD-F10-001")
    other_must = next((mid for mid in sample_musts if real_ar._extract_f10_category_for_must(mid) not in (None, "schema validators", "ANY_DECLARED")), decl_must)
    refs = [
        ("none", None),
        ("str", "bad"),
        ("valid", {"adapter_id": "adp1", "adapter_digest": DIG_A, "category": "schema validators"}),
        ("wrong_dig", {"adapter_id": "adp1", "adapter_digest": DIG_B, "category": "schema validators"}),
        ("empty_aid", {"adapter_id": "", "adapter_digest": DIG_A, "category": "schema validators"}),
        ("list_aid", {"adapter_id": [], "adapter_digest": DIG_A, "category": "schema validators"}),
        ("none_aid", {"adapter_id": None, "adapter_digest": DIG_A, "category": "schema validators"}),
        ("bad_dig", {"adapter_id": "adp1", "adapter_digest": "bad", "category": "schema validators"}),
        ("empty_cat", {"adapter_id": "adp1", "adapter_digest": DIG_A, "category": ""}),
        ("unk_cat", {"adapter_id": "adp1", "adapter_digest": DIG_A, "category": "unknown-cat"}),
        ("ext_cat", {"adapter_id": "adp1", "adapter_digest": DIG_A, "category": next(iter(real_ar.EXTENSION_CATEGORIES))}),
        ("zero_dig", {"adapter_id": "adp1", "adapter_digest": f"sha256:{'0'*64}", "category": "schema validators"}),
        ("missing_id", {"adapter_id": "nope", "adapter_digest": DIG_A, "category": "schema validators"}),
    ]
    for mid_lb, mid in [("decl", decl_must), ("other", other_must), ("any", "PD-CH2-042"), ("nope", "PD-NOPE-999")] + [(f"ext_{i}", em) for i, em in enumerate(ext_musts)]:
        for r_lb, ref in refs[:6] if mid_lb in ("other", "nope") else refs[:4] if mid_lb.startswith("ext_") else refs:
            def _hq_one(m: types.ModuleType, tmp: pathlib.Path, m_id: str = mid, r_val: Any = ref, use_empty: bool = False) -> Any:
                reg_p, kf, kw = _make_reg_fixture(tmp)
                if not use_empty:
                    m.register_qualified_adapter(**kw)
                return m.has_qualified_adapter_for_must(m_id, adapter_ref=r_val, store_path=reg_p, trusted_keys_path=kf)
            cases.append((f"hq_{mid_lb}_{r_lb}", _hq_one))
    for mid_lb, mid in [("decl", decl_must), ("any", "PD-CH2-042"), ("nope", "PD-NOPE-999")]:
        def _hq_empty(m: types.ModuleType, tmp: pathlib.Path, m_id: str = mid) -> Any:
            _, kf, _ = _make_reg_fixture(tmp)
            return m.has_qualified_adapter_for_must(m_id, adapter_ref={"adapter_id": "adp1", "adapter_digest": DIG_A, "category": "schema validators"}, store_path=tmp / "empty_reg.json", trusted_keys_path=kf)
        cases.append((f"hq_empty_{mid_lb}", _hq_empty))
    return cases


def _cases_f10_validation() -> list[tuple[str, Callable[[types.ModuleType, pathlib.Path], Any]]]:
    cases: list[tuple[str, Callable[[types.ModuleType, pathlib.Path], Any]]] = []
    base_lim = {
        "latency_soft_s": 60.0,
        "cpu_s": 60.0,
        "memory_bytes": 1073741824,
        "tokens": 200000,
        "max_executions": 4,
        "hard_stop_s": 120.0,
    }
    # validate_resource_limits (M0044)
    for k in base_lim:
        for val in (True, False, 1.5, -1, 0, "60"):
            lim = dict(base_lim)
            lim[k] = val
            cases.append((f"vrl_{k}_{val!r}", lambda m, _, l=lim: m.validate_resource_limits(l)))

    # verify_non_agent_approval_set (M0170-M0176, M0187)
    def _base_payload(m: types.ModuleType) -> tuple[dict[str, Any], dict[str, Any]]:
        p = m.build_approval_context_payload(requester_principal_id="bob", approver_principal_id="alice", adapter_digest="a" * 64)
        return p["approval_set"], p["approval_context"]

    def _mutate_sig(m: types.ModuleType, fn: Callable[[dict[str, Any], dict[str, Any]], None]) -> Any:
        aset, ctx = _base_payload(m)
        fn(aset, ctx)
        return m.verify_non_agent_approval_set(aset, ctx)

    cases.extend([
        ("vnaas_valid", lambda m, _: _mutate_sig(m, lambda a, c: None)),
        ("vnaas_bad_sig_hex", lambda m, _: _mutate_sig(m, lambda a, c: a["approvals"][0]["signature"].__setitem__("signature_hex", "not-hex"))),
        ("vnaas_odd_sig_hex", lambda m, _: _mutate_sig(m, lambda a, c: a["approvals"][0]["signature"].__setitem__("signature_hex", "abc"))),
        ("vnaas_empty_sig_hex", lambda m, _: _mutate_sig(m, lambda a, c: a["approvals"][0]["signature"].__setitem__("signature_hex", ""))),
        ("vnaas_missing_sig_hex", lambda m, _: _mutate_sig(m, lambda a, c: a["approvals"][0]["signature"].pop("signature_hex"))),
        ("vnaas_missing_algorithm", lambda m, _: _mutate_sig(m, lambda a, c: a["approvals"][0]["signature"].pop("algorithm", None))),
        ("vnaas_missing_key_id", lambda m, _: _mutate_sig(m, lambda a, c: a["approvals"][0]["signature"].pop("key_id", None))),
        ("vnaas_missing_trust_root", lambda m, _: _mutate_sig(m, lambda a, c: a["approvals"][0]["signature"].pop("trust_root", None))),
        ("vnaas_missing_c1_ver", lambda m, _: _mutate_sig(m, lambda a, c: a["approvals"][0]["signature"].pop("canonicalization_version", None))),
        ("vnaas_missing_set_id", lambda m, _: _mutate_sig(m, lambda a, c: a.pop("set_id", None))),
        ("vnaas_non_str_fields", lambda m, _: _mutate_sig(m, lambda a, c: (
            a.__setitem__("set_id", 123),
            a["approvals"][0]["signature"].update({"algorithm": 1, "key_id": 2, "trust_root": 3, "canonicalization_version": 4, "signature_hex": 5}),
        ))),
        ("vnaas_empty_key_dict", lambda m, _: _mutate_sig(m, lambda a, c: (
            a.__setitem__("", "weird-set"),
            a["approvals"][0]["signature"].__setitem__("", "zz-not-hex"),
        ))),
        ("vnaas_empty_key_valid_hex", lambda m, _: _mutate_sig(m, lambda a, c: (
            a["approvals"][0]["signature"].__setitem__("", "ab" * 4),
        ))),
    ])
    return cases


def _cases_metrics() -> list[tuple[str, Callable[[types.ModuleType, pathlib.Path], Any]]]:
    cases: list[tuple[str, Callable[[types.ModuleType, pathlib.Path], Any]]] = []
    # _normalize_for_c1 (M0093)
    for val in (float("nan"), float("inf"), float("-inf"), 0.0, -0.0, 1.23456789, 1e12, {"a": float("nan")}):
        cases.append((f"norm_c1_{val!r}", lambda m, _, v=val: m._normalize_for_c1(v)))

    # evaluate_f9_metric (M0355)
    for d in (
        {"numerator": 0, "denominator": 0},
        {"numerator": 5, "denominator": 10},
        {"numerator": None, "denominator": None},
        {"numerator": 1, "denominator": "0"},
    ):
        cases.append((f"ef9_{d!r}", lambda m, _, dd=d: m.evaluate_f9_metric(dd, caller_authority=m.QUALIFIED_EVALUATOR_BOUNDARY)))

    # _evaluate_envelope (M0410, M0416, M0418, M0419) — real dataclass AND SimpleNamespace (direct caller bypass)
    def _env_valid(m: types.ModuleType, _: pathlib.Path) -> Any:
        e = m.ProductMetricEnvelope(envelope_version="1.0", event_basis="ev", report={"denominator": 10, "numerator": 1})
        return m._evaluate_envelope(e)

    def _env_zero(m: types.ModuleType, _: pathlib.Path) -> Any:
        e = m.ProductMetricEnvelope(envelope_version="1.0", event_basis="ev", report={"denominator": 0})
        return m._evaluate_envelope(e)

    def _env_ns_empty_basis(m: types.ModuleType, _: pathlib.Path) -> Any:
        return m._evaluate_envelope(types.SimpleNamespace(event_basis="", report={"denominator": 1}, pair_id=None, compute_digest=lambda: "d"))

    def _env_ns_ws_basis(m: types.ModuleType, _: pathlib.Path) -> Any:
        return m._evaluate_envelope(types.SimpleNamespace(event_basis="   ", report={"denominator": 1}, pair_id=None, compute_digest=lambda: "d"))

    def _env_ns_non_dict_report(m: types.ModuleType, _: pathlib.Path) -> Any:
        return m._evaluate_envelope(types.SimpleNamespace(event_basis="ev", report="not-a-dict", pair_id=None, compute_digest=lambda: "d"))

    cases.extend([
        ("env_valid", _env_valid),
        ("env_zero", _env_zero),
        ("env_ns_empty_basis", _env_ns_empty_basis),
        ("env_ns_ws_basis", _env_ns_ws_basis),
        ("env_ns_non_dict_report", _env_ns_non_dict_report),
    ])

    # _evaluate_paired_container (M0461, M0462, M0465, M0466)
    def _paired_ns(fc: Any, fb: Any) -> Callable[[types.ModuleType, pathlib.Path], Any]:
        return lambda m, _: m._evaluate_paired_container(types.SimpleNamespace(
            false_completion=fc, metric_a=None, false_block=fb, metric_b=None, pair_id="p1", goodhart_warning=False
        ))

    def _paired_valid(m: types.ModuleType, _: pathlib.Path) -> Any:
        ow = m.ObservationWindow(start_event_ref="ev1", end_event_ref="ev2")
        st = m.Stratum(work_type="build", lane="fast")
        ma = m.Metric(metric_id="fc", numerator="1", denominator="2", unit="r", observation_window=ow, stratum=st, state=m.MetricState.AVAILABLE)
        mb = m.Metric(metric_id="fb", numerator="0", denominator="2", unit="r", observation_window=ow, stratum=st, state=m.MetricState.AVAILABLE)
        pm = m.PairedMetric(pair_id="p1", false_completion=ma, false_block=mb)
        return m._evaluate_paired_container(pm)

    cases.extend([
        ("paired_valid", _paired_valid),
        ("paired_ns_fc_none", _paired_ns(None, object())),
        ("paired_ns_fb_none", _paired_ns(object(), None)),
        ("paired_ns_both_none", _paired_ns(None, None)),
    ])

    # _evaluate_f9_replay (M0480, M0482, M0483)
    cases.extend([
        ("replay_ok", lambda m, _: m._evaluate_f9_replay({"events": [{"event_type": "E1", "task_id": "t1", "verdict": "PASS"}]})),
        ("replay_empty", lambda m, _: m._evaluate_f9_replay({"events": []})),
    ])

    # _evaluate_ch5_012 (M0633, M0635, M0636, M0676, M0677)
    class WeirdEmptyMapping(Mapping):
        def __getitem__(self, key: Any) -> Any:
            raise KeyError(key)
        def __iter__(self) -> Any:
            return iter(())
        def __len__(self) -> int:
            return 0
        def __eq__(self, other: object) -> bool:
            return False

    for label, data in (
        ("ch5_valid_unavail", {"numerator": 1, "event_refs": ["e1"], "denominator": 10, "observation_window": "24h", "unknown_telemetry_disclosure": "UNAVAILABLE"}),
        ("ch5_empty_dict_ow", {"numerator": 1, "event_refs": ["e1"], "denominator": 10, "observation_window": {}, "unknown_telemetry_disclosure": "UNAVAILABLE"}),
        ("ch5_weird_empty_map_ow", {"numerator": 1, "event_refs": ["e1"], "denominator": 10, "observation_window": WeirdEmptyMapping(), "unknown_telemetry_disclosure": "UNAVAILABLE"}),
        ("ch5_empty_str_utd", {"numerator": 1, "event_refs": ["e1"], "denominator": 10, "observation_window": "24h", "unknown_telemetry_disclosure": ""}),
        ("ch5_empty_key_unavail", {"numerator": 1, "event_refs": ["e1"], "denominator": 10, "observation_window": "24h", "": "UNAVAILABLE"}),
        ("ch5_missing_utd", {"numerator": 1, "event_refs": ["e1"], "denominator": 10, "observation_window": "24h"}),
        ("ch5_utd_none_ts_unavail", {"numerator": 1, "event_refs": ["e1"], "denominator": 10, "observation_window": "24h", "unknown_telemetry_disclosure": None, "telemetry_status": "UNAVAILABLE"}),
        ("ch5_utd_empty_ts_other", {"numerator": 1, "event_refs": ["e1"], "denominator": 10, "observation_window": "24h", "unknown_telemetry_disclosure": "", "telemetry_status": "OK"}),
        ("ch5_utd_estimate", {"numerator": 1, "event_refs": ["e1"], "denominator": 10, "observation_window": "24h", "unknown_telemetry_disclosure": "ESTIMATE"}),
    ):
        cases.append((label, lambda m, _, dd=data: m._evaluate_ch5_012(dd, caller_authority=m.QUALIFIED_EVALUATOR_BOUNDARY)))
    return cases


def _cases_trust_model() -> list[tuple[str, Callable[[types.ModuleType, pathlib.Path], Any]]]:
    cases: list[tuple[str, Callable[[types.ModuleType, pathlib.Path], Any]]] = []
    # InMemoryCheckRecordSource (M0023) — boundary, malformed, out-of-order, wrong-type
    for label, rec_in in (
        ("imcrs_none", None),
        ("imcrs_empty_list", []),
        ("imcrs_empty_tuple", ()),
        ("imcrs_empty_dict", {}),
        ("imcrs_list_match", [{"object_digest": "a", "target_digest": "b"}]),
        ("imcrs_list_miss", [{"object_digest": "x", "target_digest": "y"}]),
        ("imcrs_list_multi", [{"object_digest": "a", "target_digest": "b", "check_id": "c1"}, {"object_digest": "a", "target_digest": "b", "check_id": "c2"}]),
        ("imcrs_list_non_dict", ["bad", 123, None]),
        ("imcrs_tuple_match", ({"object_digest": "a", "target_digest": "b"},)),
        ("imcrs_map_hit", {("a", "b"): [{"ok": 1}]}),
        ("imcrs_map_miss", {("x", "y"): [{"ok": 1}]}),
        ("imcrs_map_empty_val", {("a", "b"): []}),
        ("imcrs_str_bad", "not-a-record"),
        ("imcrs_int_bad", 42),
    ):
        cases.append((label, lambda m, _, r=rec_in: m.InMemoryCheckRecordSource(r).get_check_records("a", "b")))
    cases.append(("imcrs_empty_keys_query", lambda m, _: m.InMemoryCheckRecordSource([{"object_digest": "", "target_digest": ""}]).get_check_records("", "")))

    # evaluate_claim (M0248, M0250, M0258-M0262) — all combinations of status, digests, extra keys
    DIG_A = "a" * 64
    DIG_B = "b" * 64
    for st in ("VERIFIED", "UNVERIFIED", "REJECTED", "UNKNOWN", "", None, 123):
        cases.append((f"ec_st_{st!r}_both", lambda m, _, s=st: m.evaluate_claim({"status": s}, expected_object_digest=DIG_A, expected_target_digest=DIG_B)))
    for lb, obj_d, tgt_d in (
        ("empty_obj", "", DIG_B),
        ("empty_tgt", DIG_A, ""),
        ("both_empty", "", ""),
        ("none_obj", None, DIG_B),
        ("none_tgt", DIG_A, None),
        ("both_none", None, None),
        ("ws_obj", "   ", DIG_B),
        ("ws_tgt", DIG_A, "   "),
        ("short_obj", "abc", DIG_B),
        ("short_tgt", DIG_A, "def"),
        ("int_obj", 123, DIG_B),
        ("int_tgt", DIG_A, 456),
        ("zero_obj", "0" * 64, DIG_B),
        ("zero_tgt", DIG_A, "0" * 64),
        ("upper_obj", "A" * 64, DIG_B),
        ("prefixed_both", f"sha256:{DIG_A}", f"sha256:{DIG_B}"),
    ):
        cases.append((f"ec_{lb}", lambda m, _, od=obj_d, td=tgt_d: m.evaluate_claim({"status": "VERIFIED"}, expected_object_digest=od, expected_target_digest=td)))
    for lb, claim in (
        ("claim_none", None),
        ("claim_empty_dict", {}),
        ("claim_list", ["VERIFIED"]),
        ("claim_str", "VERIFIED"),
        ("claim_with_digs_match", {"status": "VERIFIED", "object_digest": DIG_A, "target_digest": DIG_B}),
        ("claim_with_digs_swap", {"status": "VERIFIED", "object_digest": DIG_B, "target_digest": DIG_A}),
        ("claim_extra_key", {"status": "VERIFIED", "": "weird"}),
    ):
        cases.append((f"ec_{lb}", lambda m, _, c=claim: m.evaluate_claim(c, expected_object_digest=DIG_A, expected_target_digest=DIG_B)))

    # evaluate_f3_trust prose (M0927) — structured conflicts, matches, prose variations, malformed
    for lb, spec in (
        ("ef3_prose_diff", {"structured_a": {"x": 1}, "structured_b": {"x": 2}, "prose": "same"}),
        ("ef3_prose_same", {"structured_a": {"x": 1}, "structured_b": {"x": 1}, "prose": "different"}),
        ("ef3_prose_empty", {"structured_a": {"x": 1}, "structured_b": {"x": 2}, "prose": ""}),
        ("ef3_prose_none", {"structured_a": {"x": 1}, "structured_b": {"x": 1}, "prose": None}),
        ("ef3_prose_int", {"structured_a": {"x": 1}, "structured_b": {"x": 1}, "prose": 99}),
        ("ef3_empty_key", {"structured_a": {"x": 1}, "structured_b": {"x": 1}, "": "weird"}),
        ("ef3_empty_key_diff", {"structured_a": {"x": 1}, "structured_b": {"x": 2}, "": "override"}),
        ("ef3_nested_conflict", {"structured_a": {"k": {"a": 1}}, "structured_b": {"k": {"a": 2}}, "prose": "ok"}),
        ("ef3_out_of_order_keys", {"structured_a": {"b": 2, "a": 1}, "structured_b": {"a": 1, "b": 2}, "prose": "match"}),
        ("ef3_missing_b", {"structured_a": {"x": 1}, "prose": "only_a"}),
        ("ef3_missing_a", {"structured_b": {"x": 1}, "prose": "only_b"}),
        ("ef3_empty_spec", {}),
        ("ef3_both_empty_dicts", {"structured_a": {}, "structured_b": {}, "prose": "both empty"}),
        ("ef3_non_dict_a", {"structured_a": "bad", "structured_b": {"x": 1}, "prose": "bad"}),
        ("ef3_list_spec", []),
    ):
        cases.append((lb, lambda m, _, sp=spec: m.evaluate_f3_trust(sp)))
    return cases


def _cases_conformance_runner() -> list[tuple[str, Callable[[types.ModuleType, pathlib.Path], Any]]]:
    cases: list[tuple[str, Callable[[types.ModuleType, pathlib.Path], Any]]] = []

    def _base_req(m: types.ModuleType) -> dict[str, Any]:
        return {
            "protocol_version": m.PROTOCOL_VERSION,
            "request_id": "r1",
            "test_name": "capability_discovery",
            "adapter_id": "a1",
            "category": "schema validators",
            "input_digest": "a" * 64,
            "resource_limits": dict(m.DEFAULT_RESOURCE_LIMITS),
            "payload": {},
        }

    def _base_resp(m: types.ModuleType) -> dict[str, Any]:
        return {
            "protocol_version": m.PROTOCOL_VERSION,
            "request_id": "r1",
            "adapter_id": "a1",
            "adapter_version": "1.0.0",
            "adapter_digest": "a" * 64,
            "verdict": "PASS",
            "outputs": {},
            "bindings": {},
        }

    # _build_validators (M0033, M0039) — >= 50 request & response validation cases
    req_mutations: list[tuple[str, Callable[[dict[str, Any]], Any]]] = [
        ("valid", lambda d: d),
        ("empty_dict", lambda d: {}),
        ("list_root", lambda d: []),
        ("str_root", lambda d: "bad"),
        ("null_root", lambda d: None),
        ("missing_proto", lambda d: {k: v for k, v in d.items() if k != "protocol_version"}),
        ("missing_req_id", lambda d: {k: v for k, v in d.items() if k != "request_id"}),
        ("missing_test_name", lambda d: {k: v for k, v in d.items() if k != "test_name"}),
        ("missing_adapter_id", lambda d: {k: v for k, v in d.items() if k != "adapter_id"}),
        ("missing_category", lambda d: {k: v for k, v in d.items() if k != "category"}),
        ("missing_input_digest", lambda d: {k: v for k, v in d.items() if k != "input_digest"}),
        ("missing_limits", lambda d: {k: v for k, v in d.items() if k != "resource_limits"}),
        ("missing_payload", lambda d: {k: v for k, v in d.items() if k != "payload"}),
        ("extra_key", lambda d: {**d, "extra": 1}),
        ("empty_key", lambda d: {**d, "": "x"}),
        ("bad_proto", lambda d: {**d, "protocol_version": "9.9"}),
        ("int_proto", lambda d: {**d, "protocol_version": 1}),
        ("empty_req_id", lambda d: {**d, "request_id": ""}),
        ("empty_adapter_id", lambda d: {**d, "adapter_id": ""}),
        ("bad_digest_short", lambda d: {**d, "input_digest": "abc"}),
        ("bad_digest_upper", lambda d: {**d, "input_digest": "A" * 64}),
        ("bad_limits_type", lambda d: {**d, "resource_limits": "bad"}),
        ("bad_payload_type", lambda d: {**d, "payload": []}),
        ("out_of_order_keys", lambda d: dict(reversed(list(d.items())))),
        ("nonempty_payload", lambda d: {**d, "payload": {"k": [1, 2, {"z": True}]}}),
        ("schema_key_in_req", lambda d: {**d, "$schema": "https://example.invalid/bad"}),
    ]
    for lb, mut_fn in req_mutations:
        cases.append((f"bv_req_{lb}", lambda m, _, fn=mut_fn: m._build_validators()[0].is_valid(fn(_base_req(m)))))

    resp_mutations: list[tuple[str, Callable[[dict[str, Any]], Any]]] = [
        ("valid_pass", lambda d: d),
        ("valid_fail", lambda d: {**d, "verdict": "FAIL"}),
        ("valid_error", lambda d: {**d, "verdict": "FAIL", "error": "boom"}),
        ("empty_dict", lambda d: {}),
        ("list_root", lambda d: []),
        ("str_root", lambda d: "bad"),
        ("null_root", lambda d: None),
        ("missing_proto", lambda d: {k: v for k, v in d.items() if k != "protocol_version"}),
        ("missing_req_id", lambda d: {k: v for k, v in d.items() if k != "request_id"}),
        ("missing_adapter_id", lambda d: {k: v for k, v in d.items() if k != "adapter_id"}),
        ("missing_version", lambda d: {k: v for k, v in d.items() if k != "adapter_version"}),
        ("missing_digest", lambda d: {k: v for k, v in d.items() if k != "adapter_digest"}),
        ("missing_verdict", lambda d: {k: v for k, v in d.items() if k != "verdict"}),
        ("missing_outputs", lambda d: {k: v for k, v in d.items() if k != "outputs"}),
        ("missing_bindings", lambda d: {k: v for k, v in d.items() if k != "bindings"}),
        ("bad_verdict", lambda d: {**d, "verdict": "MAYBE"}),
        ("extra_key", lambda d: {**d, "extra": 1}),
        ("empty_key", lambda d: {**d, "": "x"}),
        ("bad_digest", lambda d: {**d, "adapter_digest": "zzz"}),
        ("bad_outputs_type", lambda d: {**d, "outputs": []}),
        ("bad_bindings_type", lambda d: {**d, "bindings": "bad"}),
        ("bad_version_int", lambda d: {**d, "adapter_version": 1}),
        ("out_of_order_keys", lambda d: dict(reversed(list(d.items())))),
        ("schema_key_in_resp", lambda d: {**d, "$schema": "https://example.invalid/bad"}),
    ]
    for lb, mut_fn in resp_mutations:
        cases.append((f"bv_resp_{lb}", lambda m, _, fn=mut_fn: m._build_validators()[1].is_valid(fn(_base_resp(m)))))

    # run_conformance_suite (M0497, M0537, M0661, M0662, M0719, M0729) using tiny fake adapter scripts
    def _rcs(m: types.ModuleType, tmp: pathlib.Path, *, mode: str = "pass") -> Any:
        script = tmp / f"adp_{mode}.py"
        if mode == "pass":
            body = (
                "import json, sys\n"
                "raw = sys.stdin.read()\n"
                "try:\n req = json.loads(raw)\nexcept Exception:\n"
                " print(json.dumps({'protocol_version':'1.0','request_id':'bad','adapter_id':'adp','adapter_version':'1.0.0','adapter_digest':'a'*64,'verdict':'FAIL','outputs':{},'bindings':{},'error':'bad'})); sys.exit(0)\n"
                "tn = req.get('test_name','')\n"
                "v = 'FAIL' if tn in ('malformed_request','unavailable_dependency','unexpected_protocol_message','security_boundary_failure') else 'PASS'\n"
                "print(json.dumps({'protocol_version':'1.0','request_id':req['request_id'],'adapter_id':req['adapter_id'],'adapter_version':'1.0.0','adapter_digest':'a'*64,'verdict':v,'outputs':{'ok':True},'bindings':{'b':1}}))\n"
            )
        elif mode == "rep_fail":
            body = (
                "import json, sys\n"
                "req = json.loads(sys.stdin.read())\n"
                "print(json.dumps({'protocol_version':'1.0','request_id':req['request_id'],'adapter_id':req['adapter_id'],'adapter_version':'1.0.0','adapter_digest':'a'*64,'verdict':'FAIL','outputs':{},'bindings':{}}))\n"
            )
        else:  # identity mismatch
            body = (
                "import json, sys\n"
                "req = json.loads(sys.stdin.read())\n"
                "ver = '2.0.0' if req.get('test_name') == 'recovery' else '1.0.0'\n"
                "print(json.dumps({'protocol_version':'1.0','request_id':req['request_id'],'adapter_id':req['adapter_id'],'adapter_version':ver,'adapter_digest':'a'*64,'verdict':'PASS','outputs':{},'bindings':{}}))\n"
            )
        script.write_text(body, encoding="utf-8")
        res = m.run_conformance_suite(
            adapter_id="adp",
            adapter_version="1.0.0",
            adapter_digest="a" * 64,
            category="schema validators",
            command=[sys.executable, "-B", str(script)],
            reference_fixtures=[m.ReferenceFixture(fixture_id="rf1", payload={"value": 15}, expected_verdict="PASS", expected_canonical_output={"ok": True})],
            replacement_command=[sys.executable, "-B", str(script)] if mode == "rep_fail" else None,
            replacement_adapter_id="adp2" if mode == "rep_fail" else None,
            replacement_adapter_version="1.0.0" if mode == "rep_fail" else None,
            replacement_adapter_digest="b" * 64 if mode == "rep_fail" else None,
        )
        return (res.verdict, res.failure_reasons, res.frozen_results.get("replacement"), res.frozen_results.get("identity_version_mismatch"))

    cases.extend([
        ("rcs_pass", lambda m, tmp: _rcs(m, tmp, mode="pass")),
        ("rcs_rep_fail", lambda m, tmp: _rcs(m, tmp, mode="rep_fail")),
        ("rcs_id_mismatch", lambda m, tmp: _rcs(m, tmp, mode="id_mismatch")),
    ])
    return cases


def _cases_facts() -> list[tuple[str, Callable[[types.ModuleType, pathlib.Path], Any]]]:
    SHA_A = "a" * 64
    cases: list[tuple[str, Callable[[types.ModuleType, pathlib.Path], Any]]] = []
    # parse_spdx_expression (M0097, M0099)
    for expr in ("", "   ", "()", "(( ))", "MIT", "MIT AND Apache-2.0", "MIT OR GPL-3.0-only", "AND MIT"):
        cases.append((f"spdx_{expr!r}", lambda m, _, e=expr: m.parse_spdx_expression(e)))
    # verify_facts_row (M0185, M0379)
    for label, row, reqs in (
        ("vfr_no_tool", {"license": "MIT", "tag_or_commit": "1" * 40}, None),
        ("vfr_blank_tool", {"tool_id": "   ", "license": "MIT", "tag_or_commit": "1" * 40}, None),
        ("vfr_locks_valid", {"tool_id": "t", "lock_hashes": {"a": SHA_A}}, ["a"]),
        ("vfr_locks_missing_req", {"tool_id": "t", "lock_hashes": {"a": SHA_A}}, ["a", "b"]),
        ("vfr_locks_bad_digest", {"tool_id": "t", "lock_hashes": {"a": "bad"}}, ["a"]),
        ("vfr_locks_missing_and_bad", {"tool_id": "t", "lock_hashes": {"a": "bad"}}, ["b"]),
    ):
        cases.append((label, lambda m, _, r=row, rq=reqs: m.verify_facts_row(r, requirements=rq)))
    return cases


def _cases_record_generator() -> list[tuple[str, Callable[[types.ModuleType, pathlib.Path], Any]]]:
    from sclass.qualification.conformance_runner import ConformanceSuiteResult, ConformanceVerdict
    from sclass.qualification.contract_constants import ADDITIONAL_PRODUCT_TESTS, FROZEN_ADAPTER_TESTS
    from sclass.qualification.facts import FactsVerdict, FactsVerificationResult
    from sclass.qualification.record_generator import ORDERED_16_FIELDS as REAL_16_FIELDS
    from sclass.qualification.sandbox_runner import SandboxInstallResult, SandboxVerdict
    SHA_C = "c" * 64
    base_facts = FactsVerificationResult("demo", FactsVerdict.VERIFIED, (), "L2", "PERMISSIVE", ("MIT",), "1" * 40, SHA_C)
    base_sb = SandboxInstallResult(SandboxVerdict.VERIFIED, True, "BUBBLEWRAP", (), "tx.log", "b" * 64, "a" * 64, 1, 0)

    def _build_rec(
        m: types.ModuleType,
        *,
        qualified: bool = True,
        digest_override: str | None = None,
        unverified_field: str | None = None,
        recompute_digest: bool = False,
        status_override: str | None = None,
        drop_field: str | None = None,
        extra_key: tuple[str, Any] | None = None,
        reverse_order: bool = False,
        override_kv: tuple[str, Any] | None = None,
    ) -> dict[str, Any]:
        cf = ConformanceSuiteResult(
            adapter_id="demo", adapter_version="1.0.0", adapter_digest="a" * 64, category="schema validators",
            verdict=ConformanceVerdict.QUALIFIED if qualified else ConformanceVerdict.UNQUALIFIED,
            frozen_results={k: {"result": "PASS"} for k in FROZEN_ADAPTER_TESTS},
            additional_results={k: {"result": "PASS"} for k in ADDITIONAL_PRODUCT_TESTS},
            provenance_bindings=(), latency_breaches=(), failure_reasons=(), report_digest=SHA_C,
        )
        vals = {}
        refs = {}
        for f in m.ORDERED_16_FIELDS:
            if f in ("qualification_status", "record_digest") or f == unverified_field:
                continue
            vals[f] = f"v-{f}"
            refs[f] = {"file_path": f"{f}.json", "sha256": SHA_C}
        rec = m.generate_qualification_record(
            tool_id="demo", category="schema validators", as_of="2026-12-23",
            facts_result=base_facts, sandbox_result=base_sb, conformance_result=cf,
            field_values=vals, field_evidence_refs=refs,
        )
        if status_override is not None:
            rec["qualification_status"] = status_override
        if drop_field is not None:
            rec.pop(drop_field, None)
        if override_kv is not None:
            rec[override_kv[0]] = override_kv[1]
        if extra_key is not None:
            rec[extra_key[0]] = extra_key[1]
        if recompute_digest:
            rec["record_digest"] = m.compute_sha256_json({k: v for k, v in rec.items() if k != "record_digest"})
        if digest_override is not None:
            rec["record_digest"] = digest_override
        if reverse_order:
            rec = dict(reversed(list(rec.items())))
        return rec

    cases: list[tuple[str, Callable[[types.ModuleType, pathlib.Path], Any]]] = [
        ("vqr_qualified", lambda m, _: m.verify_qualification_record(_build_rec(m, qualified=True))),
        ("vqr_unqualified", lambda m, _: m.verify_qualification_record(_build_rec(m, qualified=False))),
        ("vqr_reversed_keys", lambda m, _: m.verify_qualification_record(_build_rec(m, qualified=True, reverse_order=True))),
        ("vqr_dig_unverified", lambda m, _: m.verify_qualification_record(_build_rec(m, digest_override="UNVERIFIED"))),
        ("vqr_dig_empty", lambda m, _: m.verify_qualification_record(_build_rec(m, digest_override=""))),
        ("vqr_dig_upper", lambda m, _: m.verify_qualification_record(_build_rec(m, digest_override="A" * 64))),
        ("vqr_dig_short", lambda m, _: m.verify_qualification_record(_build_rec(m, digest_override="a" * 63))),
        ("vqr_dig_none", lambda m, _: m.verify_qualification_record(_build_rec(m, digest_override=None, override_kv=("record_digest", None)))),
        ("vqr_dig_int", lambda m, _: m.verify_qualification_record(_build_rec(m, override_kv=("record_digest", 123)))),
        ("vqr_dig_wrong_hex", lambda m, _: m.verify_qualification_record(_build_rec(m, digest_override="0" * 64))),
        ("vqr_status_unver_recomp", lambda m, _: m.verify_qualification_record(_build_rec(m, status_override="UNVERIFIED", recompute_digest=True))),
        ("vqr_status_empty_recomp", lambda m, _: m.verify_qualification_record(_build_rec(m, status_override="", recompute_digest=True))),
        ("vqr_status_none_recomp", lambda m, _: m.verify_qualification_record(_build_rec(m, override_kv=("qualification_status", None), recompute_digest=True))),
        ("vqr_extra_empty_key_unver", lambda m, _: m.verify_qualification_record(_build_rec(m, extra_key=("", "UNVERIFIED"), recompute_digest=True))),
        ("vqr_extra_empty_key_val", lambda m, _: m.verify_qualification_record(_build_rec(m, extra_key=("", "ok"), recompute_digest=True))),
        ("vqr_empty_dict", lambda m, _: m.verify_qualification_record({})),
        ("vqr_none_input", lambda m, _: m.verify_qualification_record(None)),
        ("vqr_list_input", lambda m, _: m.verify_qualification_record([])),
        ("vqr_str_input", lambda m, _: m.verify_qualification_record("bad")),
        ("vqr_int_input", lambda m, _: m.verify_qualification_record(99)),
    ]
    # Per-field unverified + recomputed digest, and per-field dropped (32+ cases)
    for f in REAL_16_FIELDS:
        if f in ("qualification_status", "record_digest"):
            cases.append((f"vqr_drop_{f}", lambda m, _, fn=f: m.verify_qualification_record(_build_rec(m, drop_field=fn))))
            cases.append((f"vqr_unver_raw_{f}", lambda m, _, fn=f: m.verify_qualification_record(_build_rec(m, override_kv=(fn, "UNVERIFIED"), recompute_digest=(fn == "qualification_status")))))
        else:
            cases.append((f"vqr_unver_{f}", lambda m, _, fn=f: m.verify_qualification_record(_build_rec(m, unverified_field=fn, status_override="QUALIFIED", recompute_digest=True))))
            cases.append((f"vqr_drop_{f}", lambda m, _, fn=f: m.verify_qualification_record(_build_rec(m, drop_field=fn, recompute_digest=True))))
    return cases


def _cases_s4_idempotency() -> list[tuple[str, Callable[[types.ModuleType, pathlib.Path], Any]]]:
    """55 documented boundary, malformed, out-of-order, and public-caller cases for idempotency.py."""
    cases: list[tuple[str, Callable[[types.ModuleType, pathlib.Path], Any]]] = []

    def _run_counts(m: types.ModuleType, tmp: pathlib.Path, n_rows: int, *, task_ref: Any = "T1", payload_kind: str = "dict") -> Any:
        st = m.TransportIdempotencyStore(tmp / f"idem_{n_rows}_{payload_kind}.sqlite")
        try:
            c0 = st.count()
            for i in range(n_rows):
                resp: Any = b'{"ok":true}' if payload_kind == "bytes" else {"idx": i, "b": 2, "a": 1}
                st.record(
                    principal_ref=f"p{i}",
                    method="status",
                    task_ref=task_ref,
                    session_binding_ref=f"sb-{i}",
                    idempotency_key=f"k-{i}",
                    request_digest="sha256:" + "a" * 64,
                    response=resp,
                )
            c_after = st.count()
            lk = st.lookup(
                principal_ref="p0",
                method="status",
                task_ref=task_ref,
                session_binding_ref="sb-0",
                idempotency_key="k-0",
                request_digest="sha256:" + "a" * 64,
            )
            return (c0, c_after, lk.status, lk.stored_response_bytes is not None)
        finally:
            st.close()

    for n in (0, 1, 2, 3, 5, 10):
        cases.append((f"count_bytes_{n}", lambda m, tmp, k=n: _run_counts(m, tmp, k, payload_kind="bytes")))
        cases.append((f"count_dict_{n}", lambda m, tmp, k=n: _run_counts(m, tmp, k, payload_kind="dict")))
    for tr in (None, "", "   ", "TASK-1", "task/with/slash", "x" * 128):
        cases.append((f"task_ref_{tr!r}", lambda m, tmp, t=tr: _run_counts(m, tmp, 1, task_ref=t)))

    # MISS / REPLAY / CONFLICT / out-of-order lookups / malformed digests / identity variations
    for lb, p_ref, meth, t_ref, sb_ref, ikey, rdig, do_rec in (
        ("lk_miss_empty", "alice", "status", "T1", "sb", "k1", "sha256:" + "a" * 64, False),
        ("lk_miss_after_other", "bob", "status", "T1", "sb", "k1", "sha256:" + "a" * 64, True),
        ("lk_miss_diff_method", "alice", "next_step", "T1", "sb", "k1", "sha256:" + "a" * 64, True),
        ("lk_miss_diff_task", "alice", "status", "T2", "sb", "k1", "sha256:" + "a" * 64, True),
        ("lk_miss_diff_sb", "alice", "status", "T1", "sb2", "k1", "sha256:" + "a" * 64, True),
        ("lk_miss_diff_key", "alice", "status", "T1", "sb", "k2", "sha256:" + "a" * 64, True),
        ("lk_replay_exact", "alice", "status", "T1", "sb", "k1", "sha256:" + "a" * 64, True),
        ("lk_conflict_dig", "alice", "status", "T1", "sb", "k1", "sha256:" + "b" * 64, True),
        ("lk_conflict_empty_dig", "alice", "status", "T1", "sb", "k1", "", True),
        ("lk_conflict_malformed_dig", "alice", "status", "T1", "sb", "k1", "not-a-sha", True),
        ("lk_empty_principal", "", "status", "T1", "sb", "k1", "sha256:" + "a" * 64, False),
        ("lk_empty_method", "alice", "", "T1", "sb", "k1", "sha256:" + "a" * 64, False),
        ("lk_empty_sb", "alice", "status", "T1", "", "k1", "sha256:" + "a" * 64, False),
        ("lk_empty_key", "alice", "status", "T1", "sb", "", "sha256:" + "a" * 64, False),
        ("lk_none_task_empty_dig", "alice", "status", None, "sb", "k1", "", False),
    ):
        def _lk(m: types.ModuleType, tmp: pathlib.Path, pr: str = p_ref, me: str = meth, tr: Any = t_ref, sb: str = sb_ref, ik: str = ikey, rd: str = rdig, rec: bool = do_rec) -> Any:
            st = m.TransportIdempotencyStore(tmp / "lk.sqlite")
            try:
                if rec:
                    st.record(principal_ref="alice", method="status", task_ref="T1", session_binding_ref="sb", idempotency_key="k1", request_digest="sha256:" + "a" * 64, response={"ok": True})
                return (st.count(), st.lookup(principal_ref=pr, method=me, task_ref=tr, session_binding_ref=sb, idempotency_key=ik, request_digest=rd))
            finally:
                st.close()
        cases.append((lb, _lk))

    # Empty/reopened DB count + close + reopen persistence + duplicate insert error + compute_identity_digest variations
    def _reopen(m: types.ModuleType, tmp: pathlib.Path, n: int) -> Any:
        db = tmp / "reopen.sqlite"
        st1 = m.TransportIdempotencyStore(db)
        try:
            for i in range(n):
                st1.record(principal_ref="a", method="m", task_ref=None, session_binding_ref="s", idempotency_key=f"k{i}", request_digest="sha256:" + "a" * 64, response=b"x")
            c1 = st1.count()
        finally:
            st1.close()
        st2 = m.TransportIdempotencyStore(db)
        try:
            return (c1, st2.count())
        finally:
            st2.close()

    for n in (0, 1, 2, 4, 7):
        cases.append((f"reopen_count_{n}", lambda m, tmp, k=n: _reopen(m, tmp, k)))

    def _dup_insert(m: types.ModuleType, tmp: pathlib.Path) -> Any:
        st = m.TransportIdempotencyStore(tmp / "dup.sqlite")
        try:
            st.record(principal_ref="a", method="m", task_ref=None, session_binding_ref="s", idempotency_key="k", request_digest="d", response=b"1")
            c_before = st.count()
            try:
                st.record(principal_ref="a", method="m", task_ref="", session_binding_ref="s", idempotency_key="k", request_digest="d", response=b"2")
            except Exception as e:
                return (c_before, st.count(), type(e).__name__)
            return (c_before, st.count(), "NO_EXC")
        finally:
            st.close()

    cases.append(("dup_insert_count", _dup_insert))

    def _non_empty_empty_drop(m: types.ModuleType, tmp: pathlib.Path) -> Any:
        st = m.TransportIdempotencyStore(tmp / "drop.sqlite")
        try:
            st.record(principal_ref="a", method="m", task_ref="t", session_binding_ref="s", idempotency_key="k", request_digest="d", response=b"1")
            c1 = st.count()
            st._conn.execute("DELETE FROM mcp_transport_idempotency")
            st._conn.commit()
            return (c1, st.count())
        finally:
            st.close()

    cases.append(("delete_all_count_zero", _non_empty_empty_drop))

    # compute_identity_digest boundary/malformed/unicode inputs (15 cases)
    for lb, kw in (
        ("cid_basic", dict(principal_ref="a", method="status", task_ref="T1", session_binding_ref="s", idempotency_key="k")),
        ("cid_none_task", dict(principal_ref="a", method="status", task_ref=None, session_binding_ref="s", idempotency_key="k")),
        ("cid_empty_task", dict(principal_ref="a", method="status", task_ref="", session_binding_ref="s", idempotency_key="k")),
        ("cid_unicode", dict(principal_ref="\u00e9", method="status", task_ref="\u4e2d", session_binding_ref="s", idempotency_key="k")),
        ("cid_all_empty", dict(principal_ref="", method="", task_ref="", session_binding_ref="", idempotency_key="")),
        ("cid_ws", dict(principal_ref=" ", method=" ", task_ref=" ", session_binding_ref=" ", idempotency_key=" ")),
        ("cid_special_chars", dict(principal_ref="a:b", method="c/d", task_ref="e@f", session_binding_ref="g#h", idempotency_key="i$j")),
        ("cid_long", dict(principal_ref="p" * 200, method="status", task_ref="t" * 200, session_binding_ref="s" * 200, idempotency_key="k" * 200)),
        ("cid_newlines", dict(principal_ref="a\nb", method="status", task_ref="t\r\n1", session_binding_ref="s", idempotency_key="k")),
        ("cid_quotes", dict(principal_ref='a"b', method="status", task_ref="t'1", session_binding_ref="s", idempotency_key="k")),
        ("cid_braces", dict(principal_ref="{a}", method="status", task_ref="[1]", session_binding_ref="s", idempotency_key="k")),
        ("cid_null_char", dict(principal_ref="a\x00b", method="status", task_ref="t", session_binding_ref="s", idempotency_key="k")),
        ("cid_digits", dict(principal_ref="123", method="456", task_ref="789", session_binding_ref="0", idempotency_key="9")),
        ("cid_swap_1", dict(principal_ref="status", method="a", task_ref="T1", session_binding_ref="s", idempotency_key="k")),
        ("cid_swap_2", dict(principal_ref="a", method="status", task_ref="s", session_binding_ref="T1", idempotency_key="k")),
    ):
        cases.append((lb, lambda m, _, k=kw: m.TransportIdempotencyStore.compute_identity_digest(**k)))
    return cases


def _cases_s4_handlers() -> list[tuple[str, Callable[[types.ModuleType, pathlib.Path], Any]]]:
    """56 documented boundary, malformed, out-of-order, and public-caller cases for handlers.py."""
    import sclass_semantics_v6_0_1 as S
    from sclass_runtime_v6_0_1 import SQLiteEventStore, _commit_for_events
    from sclass.mcp.wire.schemas import compute_payload_digest

    def _mk_env(
        method: str,
        payload: dict[str, Any],
        *,
        protocol_version: Any = "1.0",
        request_id: Any = "req-1",
        principal_ref: str = "human:alice",
        task_ref: str | None = "TASK-1",
        session_binding_ref: str = "sb-1",
        idempotency_key: Any = None,
        authority_class: str = "PROJECTION",
        digest_override: str | None = None,
    ) -> dict[str, Any]:
        return {
            "protocol_version": protocol_version,
            "method": method,
            "request_id": request_id,
            "principal_ref": principal_ref,
            "task_ref": task_ref,
            "session_binding_ref": session_binding_ref,
            "idempotency_key": idempotency_key,
            "request_digest": digest_override if digest_override is not None else compute_payload_digest(method, payload),
            "payload": payload,
            "authority_class": authority_class,
        }

    art_pl = {"artifact_type": "Plan", "artifact_digest": "sha256:" + "a" * 64, "task_ref": "TASK-1", "authority_class": "PROCESS_ARTIFACT"}
    fr_pl = {"task_ref": "TASK-1", "adapter_result_ref": "ar-1", "failure_fingerprint_inputs": ["fp-1"]}
    st_pl = {"task_ref": "TASK-1", "cursor": None, "page_size": 10}
    dq_pl = {"question_batch_digest": "sha256:" + "b" * 64, "question_refs": ["q1"], "answer_payload": {"choice": "A"}}

    def _run_req(req: Any, *, seed_rb: bool = False, seed_at_only: bool = False, transport_meta: Any = None, replay_twice: bool = False, conflict_second: bool = False) -> Callable[[types.ModuleType, pathlib.Path], Any]:
        def _fn(m: types.ModuleType, tmp: pathlib.Path) -> Any:
            db = tmp / "h.sqlite"
            if seed_rb or seed_at_only:
                store = SQLiteEventStore(str(db))
                try:
                    st = store._load_canonical_state("ws-d")
                    bid = "rb-at@v1" if seed_at_only else "rb-1"
                    rb = S.RetryBudget(bid, "TASK-1", 2, 0, 0, None, 1)
                    ev = S.CanonicalEvent.create(
                        "evt-1", "cmt-1", "ws-d", 1, S.EventType.RETRY_CONSUMED, S.EVENT_SCHEMA_VERSION,
                        bid, S.ActorIdentity("system", S.ActorKind.SYSTEM, None), "c", "c",
                        S.FrozenMap.from_items((("retry_budget", rb), ("budget_id", bid))),
                        st.event_head_hash, st.policy_version, S.REDUCER_VERSION, S.UtcInstant(5),
                    )
                    derived = S.REFERENCE_REDUCER.reduce(st, ev)
                    store.append_batch_in_transaction((ev,), _commit_for_events((ev,), st, derived, "cmt-1", S.UtcInstant(5)), st.event_head_hash)
                finally:
                    store.close()
            r = m.MCPWireRouter(db_path=db, workspace_id="ws-d")
            try:
                o1 = r.handle_request(req, transport_metadata=transport_meta)
                res1 = (o1.envelope, o1.idempotent_replay, o1.version_conflict, o1.transport_claim_rejected)
                if replay_twice:
                    o2 = r.handle_request(req, transport_metadata=transport_meta)
                    return (res1, (o2.envelope, o2.idempotent_replay, o2.version_conflict))
                if conflict_second:
                    req2 = dict(req, payload=dict(req["payload"], artifact_digest="sha256:" + "c" * 64))
                    req2["request_digest"] = compute_payload_digest(req["method"], req2["payload"])
                    o2 = r.handle_request(req2, transport_metadata=transport_meta)
                    return (res1, (o2.envelope, o2.idempotent_replay, o2.version_conflict))
                return res1
            finally:
                r.close()
        return _fn

    cases: list[tuple[str, Callable[[types.ModuleType, pathlib.Path], Any]]] = []
    # Non-mapping / malformed envelopes (12 cases)
    for lb, raw in (
        ("raw_none", None),
        ("raw_str", "bad"),
        ("raw_int", 42),
        ("raw_float", 3.14),
        ("raw_bool", True),
        ("raw_list", [1, 2]),
        ("raw_empty_dict", {}),
        ("raw_empty_list", []),
        ("raw_tuple", ("a",)),
        ("raw_bytes", b"{}"),
        ("raw_dict_no_proto", {"method": "status", "request_id": "r"}),
        ("raw_dict_bad_proto_obj", {"protocol_version": object(), "request_id": "r"}),
    ):
        cases.append((lb, _run_req(raw)))

    # protocol_version boundary / malformed / unsupported / supported values (16 cases)
    for pv in ("1.0", "1.0.0", "v1", "9.9", "2.0", "0.9", "", "   ", None, 1, 1.0, True, False, [], {}, "V1"):
        cases.append((f"proto_bad_{pv!r}", _run_req(_mk_env("artifact_submit", art_pl, protocol_version=pv, digest_override="sha256:" + "0" * 64))))
    for pv in ("1.0", "1.0.0", "v1"):
        cases.append((f"proto_ok_{pv}", _run_req(_mk_env("artifact_submit", art_pl, protocol_version=pv))))

    # Idempotency MISS / REPLAY / CONFLICT / blank / None / non-str / whitespace (10 cases)
    cases.extend([
        ("idem_replay_k1", _run_req(_mk_env("artifact_submit", art_pl, idempotency_key="k1"), replay_twice=True)),
        ("idem_replay_k2_unicode", _run_req(_mk_env("artifact_submit", art_pl, idempotency_key="k-\u00e9"), replay_twice=True)),
        ("idem_conflict_k1", _run_req(_mk_env("artifact_submit", art_pl, idempotency_key="k1"), conflict_second=True)),
        ("idem_none", _run_req(_mk_env("artifact_submit", art_pl, idempotency_key=None), replay_twice=True)),
        ("idem_empty", _run_req(_mk_env("artifact_submit", art_pl, idempotency_key=""), replay_twice=True)),
        ("idem_spaces", _run_req(_mk_env("artifact_submit", art_pl, idempotency_key="   "), replay_twice=True)),
        ("idem_tabs_newlines", _run_req(_mk_env("artifact_submit", art_pl, idempotency_key="\t\n"), replay_twice=True)),
        ("idem_int_invalid", _run_req(_mk_env("artifact_submit", art_pl, idempotency_key=123))),
        ("idem_replay_v1_proto", _run_req(_mk_env("artifact_submit", art_pl, protocol_version="v1", idempotency_key="kv1"), replay_twice=True)),
        ("idem_replay_status", _run_req(_mk_env("status", st_pl, idempotency_key="kst"), replay_twice=True)),
    ])

    # failure_report with empty store, @-only retry_budgets, real budget, repeated exhaustion (6 cases)
    cases.extend([
        ("fr_empty_store", _run_req(_mk_env("failure_report", fr_pl))),
        ("fr_empty_store_idem", _run_req(_mk_env("failure_report", fr_pl, idempotency_key="kfr"), replay_twice=True)),
        ("fr_at_only_budget", _run_req(_mk_env("failure_report", fr_pl), seed_at_only=True)),
        ("fr_real_budget_1", _run_req(_mk_env("failure_report", fr_pl), seed_rb=True)),
        ("fr_real_budget_idem_replay", _run_req(_mk_env("failure_report", fr_pl, idempotency_key="kfr2"), seed_rb=True, replay_twice=True)),
        ("fr_real_budget_diff_fp", _run_req(_mk_env("failure_report", dict(fr_pl, failure_fingerprint_inputs=["fp-a", "fp-b"])), seed_rb=True)),
    ])

    # Transport metadata / authority claim / developer_question / status / out-of-order keys (9 cases)
    cases.extend([
        ("tm_allowed", _run_req(_mk_env("artifact_submit", art_pl), transport_meta={"client_name": "ide"})),
        ("tm_unlisted", _run_req(_mk_env("artifact_submit", art_pl), transport_meta={"custom_x": 1})),
        ("tm_authority", _run_req(_mk_env("artifact_submit", art_pl), transport_meta={"approved": True})),
        ("dq_valid", _run_req(_mk_env("developer_question", dq_pl))),
        ("dq_agent", _run_req(_mk_env("developer_question", dq_pl, principal_ref="agent:x"))),
        ("dq_empty_ans", _run_req(_mk_env("developer_question", dict(dq_pl, answer_payload={})))),
        ("st_empty_store", _run_req(_mk_env("status", st_pl))),
        ("st_bad_cursor", _run_req(_mk_env("status", dict(st_pl, cursor="bad")))),
        ("out_of_order_keys", _run_req(dict(reversed(list(_mk_env("artifact_submit", art_pl).items()))))),
    ])
    return cases


def _cases_trust_keys() -> list[tuple[str, Callable[[types.ModuleType, pathlib.Path], Any]]]:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    p1 = Ed25519PrivateKey.from_private_bytes(b"\x21" * 32)
    p2 = Ed25519PrivateKey.from_private_bytes(b"\x22" * 32)
    p3 = Ed25519PrivateKey.from_private_bytes(b"\x23" * 32)
    pub1 = p1.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw).hex()
    pub2 = p2.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw).hex()
    pub3 = p3.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw).hex()
    msg = b"hello-s4-diff"

    def _write_kf(tmp: pathlib.Path, content: str, name: str = "keys.json") -> pathlib.Path:
        kf = tmp / name
        kf.write_text(content, encoding="utf-8")
        return kf

    def _active_entry(kid: str, root: str, prin: str, pub: str, status: str = "ACTIVE") -> dict[str, Any]:
        return {"key_id": kid, "trust_root": root, "principal_id": prin, "public_key_hex": pub, "status": status}

    def _ltk_json(payload: Any) -> Callable[[types.ModuleType, pathlib.Path], Any]:
        def _fn(m: types.ModuleType, tmp: pathlib.Path) -> Any:
            kf = _write_kf(tmp, json.dumps(payload))
            return m.load_trusted_registry_keys(kf)
        return _fn

    def _ltk_raw(content: str) -> Callable[[types.ModuleType, pathlib.Path], Any]:
        def _fn(m: types.ModuleType, tmp: pathlib.Path) -> Any:
            kf = _write_kf(tmp, content)
            return m.load_trusted_registry_keys(kf)
        return _fn

    def _ltk_dir(m: types.ModuleType, tmp: pathlib.Path) -> Any:
        d = tmp / "kdir"
        d.mkdir()
        return m.load_trusted_registry_keys(d)

    def _ltk_symlink(m: types.ModuleType, tmp: pathlib.Path) -> Any:
        tgt = _write_kf(tmp, json.dumps({"schema_version": "1.0", "trusted_keys": [_active_entry("k1", "r1", "a", pub1)]}), "real.json")
        sym = tmp / "sym.json"
        try:
            sym.symlink_to(tgt)
        except OSError:
            return "SYMLINK_UNSUPPORTED"
        return m.load_trusted_registry_keys(sym)

    cases: list[tuple[str, Callable[[types.ModuleType, pathlib.Path], Any]]] = [
        ("ltk_missing", lambda m, tmp: m.load_trusted_registry_keys(tmp / "missing.json")),
        ("ltk_dir", _ltk_dir),
        ("ltk_symlink", _ltk_symlink),
        ("ltk_bad_json", _ltk_raw("{bad")),
        ("ltk_empty_str", _ltk_raw("")),
        ("ltk_ws", _ltk_raw("   \n")),
        ("ltk_json_null", _ltk_raw("null")),
        ("ltk_json_list", _ltk_raw("[]")),
        ("ltk_json_int", _ltk_raw("42")),
        ("ltk_json_str", _ltk_raw('"hi"')),
        ("ltk_no_keys_field", _ltk_json({"schema_version": "1.0"})),
        ("ltk_keys_not_list", _ltk_json({"schema_version": "1.0", "trusted_keys": {}})),
        ("ltk_keys_empty", _ltk_json({"schema_version": "1.0", "trusted_keys": []})),
        ("ltk_entry_not_dict", _ltk_json({"schema_version": "1.0", "trusted_keys": ["bad"]})),
        ("ltk_entry_empty", _ltk_json({"schema_version": "1.0", "trusted_keys": [{}]})),
        ("ltk_bad_pub_hex", _ltk_json({"schema_version": "1.0", "trusted_keys": [_active_entry("k1", "r1", "a", "zzzz")]})),
        ("ltk_odd_pub_hex", _ltk_json({"schema_version": "1.0", "trusted_keys": [_active_entry("k1", "r1", "a", "abc")]})),
        ("ltk_short_pub_hex", _ltk_json({"schema_version": "1.0", "trusted_keys": [_active_entry("k1", "r1", "a", "aa" * 16)]})),
        ("ltk_empty_pub_hex", _ltk_json({"schema_version": "1.0", "trusted_keys": [_active_entry("k1", "r1", "a", "")]} )),
        ("ltk_empty_key_id", _ltk_json({"schema_version": "1.0", "trusted_keys": [_active_entry("", "r1", "a", pub1)]})),
        ("ltk_empty_root", _ltk_json({"schema_version": "1.0", "trusted_keys": [_active_entry("k1", "", "a", pub1)]})),
        ("ltk_empty_principal", _ltk_json({"schema_version": "1.0", "trusted_keys": [_active_entry("k1", "r1", "", pub1)]})),
        ("ltk_revoked", _ltk_json({"schema_version": "1.0", "trusted_keys": [_active_entry("k1", "r1", "a", pub1, "REVOKED")]})),
        ("ltk_expired", _ltk_json({"schema_version": "1.0", "trusted_keys": [_active_entry("k1", "r1", "a", pub1, "EXPIRED")]})),
        ("ltk_one_valid", _ltk_json({"schema_version": "1.0", "trusted_keys": [_active_entry("k1", "r1", "a", pub1)]})),
        ("ltk_two_same_root", _ltk_json({"schema_version": "1.0", "trusted_keys": [_active_entry("k1", "r1", "a", pub1), _active_entry("k2", "r1", "b", pub2)]})),
        ("ltk_three_two_roots", _ltk_json({"schema_version": "1.0", "trusted_keys": [_active_entry("k1", "r1", "a", pub1), _active_entry("k2", "r1", "b", pub2), _active_entry("k3", "r2", "c", pub3)]})),
        ("ltk_dup_key_id", _ltk_json({"schema_version": "1.0", "trusted_keys": [_active_entry("k1", "r1", "a", pub1), _active_entry("k1", "r1", "a", pub2)]})),
        ("ltk_out_of_order_fields", _ltk_json({"trusted_keys": [dict(reversed(list(_active_entry("k1", "r1", "a", pub1).items())))], "schema_version": "1.0"})),
    ]

    def _verify_case(
        *,
        keys: list[dict[str, Any]],
        signer: Ed25519PrivateKey,
        kid: str,
        root: str,
        prin: str,
        alg: str = "ed25519",
        c1: str = "c1",
        payload: bytes = msg,
        sig_override: bytes | None = None,
        use_missing_file: bool = False,
        use_dir: bool = False,
    ) -> Callable[[types.ModuleType, pathlib.Path], Any]:
        def _fn(m: types.ModuleType, tmp: pathlib.Path) -> Any:
            if use_missing_file:
                kf = tmp / "nope.json"
            elif use_dir:
                kf = tmp / "kdir"
                kf.mkdir()
            else:
                kf = _write_kf(tmp, json.dumps({"schema_version": "1.0", "trusted_keys": keys}))
            sig = signer.sign(msg) if sig_override is None else sig_override
            blk = m.SignatureBlock(algorithm=alg, key_id=kid, trust_root=root, canonicalization_version=c1, signature=sig)
            return m.verify_ed25519_with_runtime(blk, payload, principal_id=prin, trusted_keys_path=kf)
        return _fn

    two_same = [_active_entry("k1", "r1", "a", pub1), _active_entry("k2", "r1", "b", pub2)]
    three_multi = two_same + [_active_entry("k3", "r2", "c", pub3)]
    revoked_mix = [_active_entry("k1", "r1", "a", pub1, "REVOKED"), _active_entry("k2", "r1", "b", pub2)]

    cases.extend([
        ("v_same_root_k1", _verify_case(keys=two_same, signer=p1, kid="k1", root="r1", prin="a")),
        ("v_same_root_k2", _verify_case(keys=two_same, signer=p2, kid="k2", root="r1", prin="b")),
        ("v_three_multi_k3", _verify_case(keys=three_multi, signer=p3, kid="k3", root="r2", prin="c")),
        ("v_three_multi_k2", _verify_case(keys=three_multi, signer=p2, kid="k2", root="r1", prin="b")),
        ("v_wrong_signer", _verify_case(keys=two_same, signer=p1, kid="k2", root="r1", prin="b")),
        ("v_wrong_kid", _verify_case(keys=two_same, signer=p1, kid="k9", root="r1", prin="a")),
        ("v_wrong_root", _verify_case(keys=two_same, signer=p1, kid="k1", root="r9", prin="a")),
        ("v_wrong_principal", _verify_case(keys=two_same, signer=p1, kid="k1", root="r1", prin="z")),
        ("v_empty_principal", _verify_case(keys=two_same, signer=p1, kid="k1", root="r1", prin="")),
        ("v_empty_kid", _verify_case(keys=two_same, signer=p1, kid="", root="r1", prin="a")),
        ("v_empty_root", _verify_case(keys=two_same, signer=p1, kid="k1", root="", prin="a")),
        ("v_bad_alg", _verify_case(keys=two_same, signer=p1, kid="k1", root="r1", prin="a", alg="rsa")),
        ("v_empty_alg", _verify_case(keys=two_same, signer=p1, kid="k1", root="r1", prin="a", alg="")),
        ("v_bad_c1", _verify_case(keys=two_same, signer=p1, kid="k1", root="r1", prin="a", c1="c99")),
        ("v_tampered_msg", _verify_case(keys=two_same, signer=p1, kid="k1", root="r1", prin="a", payload=b"tampered")),
        ("v_empty_msg", _verify_case(keys=two_same, signer=p1, kid="k1", root="r1", prin="a", payload=b"")),
        ("v_bad_sig_len", _verify_case(keys=two_same, signer=p1, kid="k1", root="r1", prin="a", sig_override=b"short")),
        ("v_empty_sig", _verify_case(keys=two_same, signer=p1, kid="k1", root="r1", prin="a", sig_override=b"")),
        ("v_revoked_k1", _verify_case(keys=revoked_mix, signer=p1, kid="k1", root="r1", prin="a")),
        ("v_active_k2_with_revoked_k1", _verify_case(keys=revoked_mix, signer=p2, kid="k2", root="r1", prin="b")),
        ("v_empty_keys", _verify_case(keys=[], signer=p1, kid="k1", root="r1", prin="a")),
        ("v_missing_file", _verify_case(keys=two_same, signer=p1, kid="k1", root="r1", prin="a", use_missing_file=True)),
        ("v_dir_file", _verify_case(keys=two_same, signer=p1, kid="k1", root="r1", prin="a", use_dir=True)),
    ])
    return cases


def _cases_s5a1_lifecycle_p0a() -> list[tuple[str, Callable[[types.ModuleType, pathlib.Path], Any]]]:
    """56 diverse boundary/malformed/out-of-order/wrong-type/public-caller cases for lifecycle_p0a.py."""
    from sclass.config.canonical import QUALIFIED_EVALUATOR_BOUNDARY as AUTH
    dims = (
        "Purpose", "Entry Criteria", "Inputs", "Exit Criteria", "Outputs",
        "Authority", "Verification Gate", "Human Gate", "Backward Edges",
        "Failure Routes", "Applicability",
    )
    cases: list[tuple[str, Callable[[types.ModuleType, pathlib.Path], Any]]] = []
    # 1. None/empty/wrong-type/missing-key payloads (20 cases)
    for idx, pl in enumerate((
        None, "", "bad", 0, 1, 3.14, True, False, [], (), set(),
        {}, {"other": 1}, {"phase": "P0"}, {"phase": "PX"}, {"phase": None},
        {"defined_dimensions": None}, {"defined_dimensions": []}, {"defined_dimensions": ()},
        {"defined_dimensions": {}},
    )):
        cases.append((f"p0a_002_raw_{idx}", lambda m, _, p=pl: m.evaluate_pd_ch2_002_eleven_dimensions(p, caller_authority=AUTH)))
    # 2. defined_dimensions variations + missing_dimension variations (24 cases)
    for idx, dd in enumerate((
        None, False, True, 0, 1, "", "Purpose", [], (), set(), {},
        ["Purpose"], list(dims[:-1]), list(dims), tuple(dims), set(dims),
        list(reversed(dims)), list(dims) + ["Extra"], list(dims) + list(dims),
        ["Purpose", "Purpose"], [1, 2, 3], [None], {"Purpose": 1}, frozenset(dims),
    )):
        cases.append((f"p0a_002_dd_{idx}", lambda m, _, d=dd: m.evaluate_pd_ch2_002_eleven_dimensions(
            {"phase": "P0", "missing_dimension": False, "defined_dimensions": d}, caller_authority=AUTH)))
    for idx, mf in enumerate((None, True, False, 0, 1, "", "false", [])):
        cases.append((f"p0a_002_mf_{idx}", lambda m, _, f=mf: m.evaluate_pd_ch2_002_eleven_dimensions(
            {"phase": "P0", "missing_dimension": f, "defined_dimensions": list(dims)}, caller_authority=AUTH)))
    # 3. Unauthorized + composite gate public callers (4 cases)
    cases.extend([
        ("p0a_002_noauth", lambda m, _: m.evaluate_pd_ch2_002_eleven_dimensions({"phase": "P0", "missing_dimension": False, "defined_dimensions": list(dims)}, caller_authority=None)),
        ("p0a_gate_002_empty", lambda m, _: m.evaluate_p0a_gate({"PD-CH2-002": {}}, authority=AUTH)),
        ("p0a_gate_002_none_dd", lambda m, _: m.evaluate_p0a_gate({"PD-CH2-002": {"phase": "P0", "missing_dimension": False, "defined_dimensions": None}}, authority=AUTH)),
        ("p0a_gate_002_ok", lambda m, _: m.evaluate_p0a_gate({"PD-CH2-002": {"phase": "P0", "missing_dimension": False, "defined_dimensions": list(dims)}}, authority=AUTH)),
    ])
    return cases


def _cases_s5a1_lifecycle_p0b() -> list[tuple[str, Callable[[types.ModuleType, pathlib.Path], Any]]]:
    """58 diverse boundary/malformed/out-of-order/wrong-type/public-caller cases for lifecycle_p0b.py."""
    from sclass.config.canonical import QUALIFIED_EVALUATOR_BOUNDARY as AUTH, STANDARD_LIFECYCLE_PHASES as PH
    cases: list[tuple[str, Callable[[types.ModuleType, pathlib.Path], Any]]] = []
    # Matrix of retry_budget_allocated, consumed, alt, is_p8_repair (45+ cases)
    for alloc in (-1, 0, 1, 3, 10, True, False, None, "3"):
        for cons in (0, 1, 3, 4):
            cases.append((
                f"p0b_007_a{alloc!r}_c{cons}",
                lambda m, _, a=alloc, c=cons: m.evaluate_pd_ch2_007_p8_retry_budget(a, c, False, True, authority=AUTH),
            ))
    for flag in (None, False, True, 0, 1, "", "true", [], {}):
        cases.append((f"p0b_007_p8_{flag!r}", lambda m, _, f=flag: m.evaluate_pd_ch2_007_p8_retry_budget(3, 1, False, f, authority=AUTH)))
        cases.append((f"p0b_007_alt_{flag!r}", lambda m, _, f=flag: m.evaluate_pd_ch2_007_p8_retry_budget(3, 1, f, True, authority=AUTH)))
    # Composite gate public callers + unauthorized (6 cases)
    base = {
        "retry_budget_allocated": 3, "retry_budget_consumed": 1, "alternate_retry_path_active": False, "is_p8_repair": True,
        "trigger_type": "new_work", "target_phase": "P0",
        "model_done_claimed": True, "admissible_evidence_present": True, "kernel_evaluated_closure": True,
        "external_run_green": True, "bound_to_obligation_inputs": True,
        "stack_pack_topology": list(PH), "waiver_requested": True, "has_authorized_waiver_path": True,
    }
    cases.extend([
        ("p0b_007_noauth", lambda m, _: m.evaluate_pd_ch2_007_p8_retry_budget(3, 1, False, True, authority=None)),
        ("p0b_gate_ok", lambda m, _: m.evaluate_p0b_gate(dict(base), authority=AUTH)),
        ("p0b_gate_no_p8", lambda m, _: m.evaluate_p0b_gate({k: v for k, v in base.items() if k != "is_p8_repair"}, authority=AUTH)),
        ("p0b_gate_p8_false", lambda m, _: m.evaluate_p0b_gate(dict(base, is_p8_repair=False), authority=AUTH)),
        ("p0b_gate_p8_str", lambda m, _: m.evaluate_p0b_gate(dict(base, is_p8_repair="True"), authority=AUTH)),
        ("p0b_gate_exceed", lambda m, _: m.evaluate_p0b_gate(dict(base, retry_budget_consumed=5), authority=AUTH)),
    ])
    return cases


def _cases_s5a1_lifecycle_p1_p4() -> list[tuple[str, Callable[[types.ModuleType, pathlib.Path], Any]]]:
    """64 diverse boundary/malformed/out-of-order/wrong-type/public-caller cases for lifecycle_p1_p4.py."""
    from sclass.config.canonical import QUALIFIED_EVALUATOR_BOUNDARY as AUTH
    cases: list[tuple[str, Callable[[types.ModuleType, pathlib.Path], Any]]] = []
    # Task caps across lanes, casing, boundary values, bad types, custom_caps (32 cases)
    for lane in ("MICRO", "micro", "STANDARD", "standard", "EXPANDED", "expanded", "UNKNOWN", "", 123, None):
        cases.append((f"p14_029_lane_{lane!r}", lambda m, _, ln=lane: m.evaluate_pd_ch2_029_task_caps(ln, 4, 8, authority=AUTH)))
    for lane, u, c in (
        ("MICRO", 0, 1), ("MICRO", 1, 0), ("MICRO", -1, 1), ("MICRO", 4, 8), ("MICRO", 5, 8), ("MICRO", 4, 9),
        ("STANDARD", 16, 32), ("STANDARD", 17, 32), ("STANDARD", 16, 33),
        ("EXPANDED", 32, 64), ("EXPANDED", 33, 64), ("EXPANDED", 32, 65),
        ("MICRO", True, 1), ("MICRO", 1, False), ("MICRO", 1.5, 1), ("MICRO", 1, "1"),
    ):
        cases.append((f"p14_029_{lane}_{u!r}_{c!r}", lambda m, _, ln=lane, uu=u, cc=c: m.evaluate_pd_ch2_029_task_caps(ln, uu, cc, authority=AUTH)))
    cases.extend([
        ("p14_029_custom_caps", lambda m, _: m.evaluate_pd_ch2_029_task_caps("MICRO", 1, 1, custom_caps={"MICRO": {"max_task_units": 99, "max_task_count": 99}}, authority=AUTH)),
        ("p14_029_noauth", lambda m, _: m.evaluate_pd_ch2_029_task_caps("MICRO", 1, 1, authority=None)),
        ("p14_029_default_count", lambda m, _: m.evaluate_pd_ch2_029_task_caps("EXPANDED", 20, authority=AUTH)),
    ])
    # Work graph acyclicity across empty/single/chain/DAG/diamond/disconnected/cyclic/malformed (29 cases)
    graphs = [
        ("empty", {}),
        ("single", {"A": []}),
        ("self_loop", {"A": ["A"]}),
        ("two_acyc", {"A": ["B"], "B": []}),
        ("two_cyc", {"A": ["B"], "B": ["A"]}),
        ("three_chain", {"A": ["B"], "B": ["C"], "C": []}),
        ("three_cyc", {"A": ["B"], "B": ["C"], "C": ["A"]}),
        ("diamond", {"A": ["B", "C"], "B": ["D"], "C": ["D"], "D": []}),
        ("multi_diamond", {"A": ["B", "C"], "B": ["D", "E"], "C": ["D", "E"], "D": ["F"], "E": ["F"], "F": []}),
        ("disconn_acyc", {"A": ["B"], "B": [], "C": ["D"], "D": []}),
        ("disconn_cyc", {"A": ["B"], "B": [], "C": ["D"], "D": ["C"]}),
        ("tail_to_cyc", {"A": ["B"], "B": ["C"], "C": ["B"]}),
        ("implicit_leaf", {"A": ["Z"], "B": ["Z"]}),
        ("dup_edge", {"A": ["B", "B"], "B": ["C", "C"], "C": []}),
        ("rev_order", {"D": [], "C": ["D"], "B": ["C"], "A": ["B"]}),
        ("long_chain_15", {f"N{i}": ([f"N{i+1}"] if i < 14 else []) for i in range(15)}),
        ("long_cyc_15", {f"N{i}": [f"N{(i+1)%15}"] for i in range(15)}),
        ("star_out", {"H": ["L1", "L2", "L3", "L4"]}),
        ("star_in", {"L1": ["H"], "L2": ["H"], "L3": ["H"], "L4": ["H"]}),
        ("bipartite_acyc", {"A1": ["B1", "B2"], "A2": ["B1", "B2"], "B1": ["C1"], "B2": ["C1"]}),
        ("two_cycles", {"A": ["B"], "B": ["A"], "C": ["D"], "D": ["C"]}),
        ("non_dict_none", None),
        ("non_dict_list", []),
        ("non_dict_str", "bad"),
        ("bad_targets_int", {"A": 123}),
        ("unicode_nodes", {"\u03b1": ["\u03b2"], "\u03b2": []}),
        ("empty_str_node", {"": ["A"], "A": []}),
        ("tuple_targets", {"A": ("B", "C"), "B": ("C",), "C": ()}),
        ("noauth_graph", {"A": ["B"]}),
    ]
    for lb, g in graphs:
        if lb == "noauth_graph":
            cases.append((f"p14_031_{lb}", lambda m, _, gg=g: m.evaluate_pd_ch2_031_work_graph_acyclic(gg, authority=None)))
        else:
            cases.append((f"p14_031_{lb}", lambda m, _, gg=g: m.evaluate_pd_ch2_031_work_graph_acyclic(gg, authority=AUTH)))
    # Composite gate public callers
    base = {
        "target_snapshot_resolved": True, "index_coverage_ratio": 1.0, "high_impact_unknowns_resolved": True,
        "skills_resolved": True, "pinned_skill_digests": ["d"], "policy_floor_respected": True,
        "lane_type": "STANDARD", "task_units": 10, "task_count": 20,
        "graph_edges": {"A": ["B"], "B": []},
        "tasks": [{"task_id": "t1", "declared_write_set": ["a.py"]}],
    }
    cases.extend([
        ("p14_gate_ok", lambda m, _: m.evaluate_p1_p4_gate(dict(base), authority=AUTH)),
        ("p14_gate_cyc", lambda m, _: m.evaluate_p1_p4_gate(dict(base, graph_edges={"A": ["A"]}), authority=AUTH)),
        ("p14_gate_cap", lambda m, _: m.evaluate_p1_p4_gate(dict(base, task_units=99), authority=AUTH)),
    ])
    return cases


def _cases_s5a1_lifecycle_p3b() -> list[tuple[str, Callable[[types.ModuleType, pathlib.Path], Any]]]:
    """56 diverse boundary/malformed/out-of-order/wrong-type/public-caller cases for lifecycle_p3b.py."""
    from sclass.config.canonical import QUALIFIED_EVALUATOR_BOUNDARY as AUTH
    cases: list[tuple[str, Callable[[types.ModuleType, pathlib.Path], Any]]] = []
    # PD-CH2-020 invariant fragments (20 cases)
    for idx, inv in enumerate((
        {}, {"claimed_pass": True}, {"claimed_pass": False}, {"supported": True}, {"supported": False},
        {"supported": True, "claimed_pass": True}, {"supported": False, "claimed_pass": True},
        {"supported": False, "claimed_pass": False}, {"fragment": "UNKNOWN", "claimed_pass": True},
        {"fragment": "", "claimed_pass": True}, {"fragment": None, "claimed_pass": True},
        {"fragment": "FIRST_ORDER_MONADIC", "supported": True, "claimed_pass": True},
        {"fragment": "EQUATIONAL_EQUALITY", "supported": True, "claimed_pass": True},
        {"fragment": "BOUNDED_ARITHMETIC", "supported": True, "claimed_pass": True},
        {"fragment": "STRUCTURAL_TYPING", "supported": True, "claimed_pass": True},
        {"fragment": "SUBTYPING_FINITE", "supported": True, "claimed_pass": True},
        {"fragment": "CARDINALITY_BOUNDS", "supported": True, "claimed_pass": True},
        {"fragment": "HIGHER_ORDER", "supported": True, "claimed_pass": True},
        {"fragment": "HIGHER_ORDER", "supported": True, "claimed_pass": False},
        {"name": "n1", "fragment": 123, "supported": True, "claimed_pass": True},
    )):
        cases.append((f"p3b_020_{idx}", lambda m, _, i=inv: m.evaluate_pd_ch2_020_decidable_invariants([i], authority=AUTH)))
    # PD-CH2-025 all bool/wrong-type/omitted combinations (30 cases)
    for u in (True, False, None, 0, 1, "", "true", [], {}):
        cases.append((f"p3b_025_omit_{u!r}", lambda m, _, uu=u: m.evaluate_pd_ch2_025_unknown_contradiction_handling(uu, authority=AUTH)))
    for u in (True, False, "bad"):
        for w in (True, False, None, 0, 1, "bad", []):
            cases.append((f"p3b_025_{u!r}_{w!r}", lambda m, _, uu=u, ww=w: m.evaluate_pd_ch2_025_unknown_contradiction_handling(uu, ww, authority=AUTH)))
    # Composite gate public callers (6 cases)
    base = {
        "invariants": [{"name": "I1", "fragment": "FIRST_ORDER_MONADIC", "supported": True, "claimed_pass": False}],
        "constraints": [{"id": "C1", "relationship": "owns", "cardinality": "1:N"}],
        "change_surface_boundaries": ["B1"], "dependency_edges": [("B1", "B2")],
        "data_flows": [{"id": "F1", "source": "A", "destination": "B", "contract": "C", "transformation": "T"}],
        "interfaces": [{"name": "IF1", "signature_type": "int", "domain_contract_type": "int"}],
        "has_unknown_contradiction": False,
    }
    cases.extend([
        ("p3b_gate_omit_w", lambda m, _: m.evaluate_p3b_gate(dict(base), authority=AUTH)),
        ("p3b_gate_w_true", lambda m, _: m.evaluate_p3b_gate(dict(base, human_waiver_attempted=True), authority=AUTH)),
        ("p3b_gate_w_false", lambda m, _: m.evaluate_p3b_gate(dict(base, human_waiver_attempted=False), authority=AUTH)),
        ("p3b_gate_w_bad", lambda m, _: m.evaluate_p3b_gate(dict(base, human_waiver_attempted="bad"), authority=AUTH)),
        ("p3b_gate_contra", lambda m, _: m.evaluate_p3b_gate(dict(base, has_unknown_contradiction=True), authority=AUTH)),
        ("p3b_gate_inv_missing_frag", lambda m, _: m.evaluate_p3b_gate(dict(base, invariants=[{"claimed_pass": True}]), authority=AUTH)),
    ])
    return cases


def _cases_s5a1_lifecycle_p11() -> list[tuple[str, Callable[[types.ModuleType, pathlib.Path], Any]]]:
    """58 diverse boundary/malformed/out-of-order/wrong-type/public-caller cases for lifecycle_p11.py."""
    from sclass.config.canonical import QUALIFIED_EVALUATOR_BOUNDARY as AUTH
    cases: list[tuple[str, Callable[[types.ModuleType, pathlib.Path], Any]]] = []
    # Matrix of treated_as_complete values (omitted + 16 wrong/valid types)
    bad_tacs = (None, 0, 1, -1, 1.5, "", "true", "false", [], (), {}, set(), b"x", object())
    for idx, t in enumerate(bad_tacs):
        cases.append((f"p11_063_tac_bad_{idx}", lambda m, _, tv=t: m.evaluate_pd_ch2_063_question_budget(
            {"questions_asked": 0, "question_budget": 1, "treated_as_complete": tv}, caller_authority=AUTH)))
        cases.append((f"p11_063_tac_over_{idx}", lambda m, _, tv=t: m.evaluate_pd_ch2_063_question_budget(
            {"questions_asked": 2, "question_budget": 1, "open_blockers_digest": "b1", "treated_as_complete": tv}, caller_authority=AUTH)))
    # Boundary & blocker & omission combinations
    for qa in (-1, 0, 1, 2, 5):
        for qb in (0, 1, 2):
            for ob, tac in (("", False), ("", True), ("b1", False), ("b1", True), ("cleared_by_agent", False)):
                if len(cases) >= 54:
                    break
                cases.append((f"p11_063_{qa}_{qb}_{ob}_{tac}", lambda m, _, a=qa, b=qb, o=ob, t=tac: m.evaluate_pd_ch2_063_question_budget(
                    {"questions_asked": a, "question_budget": b, "open_blockers_digest": o, "treated_as_complete": t}, caller_authority=AUTH)))
    cases.extend([
        ("p11_063_omit_tac", lambda m, _: m.evaluate_pd_ch2_063_question_budget({"questions_asked": 2, "question_budget": 1, "open_blockers_digest": "b1"}, caller_authority=AUTH)),
        ("p11_063_noauth", lambda m, _: m.evaluate_pd_ch2_063_question_budget({}, caller_authority=None)),
        ("p11_gate_bad_tac", lambda m, _: m.evaluate_p11_gate({"must_id": "PD-CH2-063", "questions_asked": 0, "question_budget": 1, "treated_as_complete": "nope"}, authority=AUTH)),
        ("p11_gate_over_true", lambda m, _: m.evaluate_p11_gate({"must_id": "PD-CH2-063", "questions_asked": 3, "question_budget": 1, "open_blockers_digest": "b", "treated_as_complete": True}, authority=AUTH)),
    ])
    return cases


def _cases_s5a2_claim_ledger() -> list[tuple[str, Callable[[types.ModuleType, pathlib.Path], Any]]]:
    cases: list[tuple[str, Callable[[types.ModuleType, pathlib.Path], Any]]] = []

    def _add(label: str, fn: Callable[[types.ModuleType, pathlib.Path], Any]) -> None:
        cases.append((label, fn))

    # 1. ClaimRecord construction with tuple, list, generator (fresh per call), set, empty, all optional fields (verifies M0041)
    ev_factories = [
        lambda: (),
        lambda: ("e1",),
        lambda: ("e1", "e2"),
        lambda: [],
        lambda: ["e1"],
        lambda: ["b", "a"],
        lambda: (str(i) for i in range(3)),
        lambda: set(),
        lambda: frozenset({"x"}),
    ]
    for idx, ev_fn in enumerate(ev_factories):
        _add(f"rec_ev_{idx}", lambda m, _d, ef=ev_fn, i=idx: m.ClaimRecord(claim_id=f"C{i}", type="reference", subject="s", evidence_refs=ef()).to_dict())
    for rk in (None, "symbol", "import", "package", "api", "bad_kind", 123):
        for delta in (False, True, 0, "true"):
            if rk in (None, "symbol", "api") or delta in (False, 0):
                _add(
                    f"rec_rk_{rk}_{delta}",
                    lambda m, _d, r=rk, dl=delta: m.ClaimRecord(claim_id="C1", type="reference", subject="s", reference_kind=r, created_by_delta=dl).to_dict(),
                )
    # 2. from_dict malformed, out-of-order, extra keys
    for idx, payload in enumerate([
        None,
        "prose",
        [],
        {},
        {"claim_id": "", "type": "reference", "subject": "s"},
        {"claim_id": "C1", "type": "reference", "subject": "s", "created_by_delta": 1},
        {"claim_id": "C1", "type": "reference", "subject": "s", "reference_kind": "bad"},
        {"claim_id": "C1", "type": "reference", "subject": "s", "target_snapshot": "snap-a"},
        {"claim_id": "C1", "type": "reference", "subject": "s", "canonical_dependency_set_digest": "sha256:x"},
    ]):
        _add(f"from_dict_{idx}", lambda m, _d, p=payload: m.ClaimRecord.from_dict(p).to_dict())

    # 3. evaluate_f7_claim across canonical_dependency_set_digest, reference/behavioral/completion, malformed
    for idx, spec in enumerate([
        "prose only",
        None,
        123,
        {},
        {"claim_id": "", "type": "reference", "subject": "s"},
        {"claim_id": "C1", "type": "", "subject": "s"},
        {"claim_id": "C1", "type": "reference", "subject": ""},
        {"claim_id": "C1", "type": "bogus", "subject": "s"},
        {"claim_id": "C1", "type": "reference", "subject": "s", "reference_kind": "bad"},
        {"claim_id": "C1", "type": "reference", "subject": "pkg", "reference_kind": "package", "canonical_dependency_set_digest": "sha256:aaa"},
        {"claim_id": "C1", "type": "reference", "subject": "pkg", "reference_kind": "package", "canonical_dependency_set_digest": ""},
        {"claim_id": "C1", "type": "reference", "subject": "pkg", "reference_kind": "package", "canonical_dependency_set_digest": None},
        {"claim_id": "C1", "type": "reference", "subject": "pkg", "reference_kind": "package", "dependency_digest": "sha256:aaa", "canonical_dependency_set_digest": "sha256:zzz"},
        {"claim_id": "C1", "type": "reference", "subject": "pre", "created_by_delta": False, "evidence_refs": ["ignored"]},
        {"claim_id": "C1", "type": "reference", "subject": "post", "created_by_delta": True, "evidence_refs": []},
        {"claim_id": "C1", "type": "behavioral", "subject": "s", "evidence_refs": ["ev-1"]},
        {"claim_id": "C1", "type": "behavioral", "subject": "s", "evidence_refs": "not-list"},
        {"claim_id": "C1", "type": "completion", "subject": "OBL-1", "evidence_refs": ["ev-1"]},
        {"claim_id": "C1", "type": "completion", "subject": "OBL-1", "evidence_refs": []},
        {"claim_id": "C1", "type": "reference", "subject": "s", "created_by_delta": "yes"},
    ]):
        _add(
            f"eval_{idx}",
            lambda m, _d, s=spec: str(
                m.evaluate_f7_claim(
                    s,
                    repo_index=m.InMemoryRepositoryIntelligenceIndex(["pre"], ["post"]),
                    dependency_resolver=m.InMemoryCanonicalDependencyResolver({"pkg": "sha256:aaa"}),
                    evidence_resolver=m.InMemoryKernelEvidenceResolver(["ev-1"]),
                    obligation_resolver=m.InMemoryObligationClosureResolver(["OBL-1"]),
                )
            ),
        )

    # 4. evaluate_f7_claim_ledger Case B variations (verifies M0373, M0391, M0409)
    for idx, t6 in enumerate([
        {"pre_delta_index": [], "post_delta_overlay": []},
        {"pre_delta_index": ["pre"], "post_delta_overlay": ["post"], "claim_subject": "post"},
        {"pre_delta_index": ["pre"], "post_delta_overlay": ["post"], "absent_case_subject": "missing"},
        {"pre_delta_index": ["pre"], "post_delta_overlay": ["post"], "pre_existing_absent_subject": "missing"},
        {"pre_delta_index": ["pre"], "post_delta_overlay": ["post"], "claim_subject": "post", "absent_case_subject": "x", "pre_existing_absent_subject": "y"},
        {"pre_delta_index": ["pre"], "post_delta_overlay": ["post"], "claim_subject": "pre", "created_by_delta": False, "reference_kind": "api"},
        {"pre_delta_index": ["pre"], "post_delta_overlay": ["post"], "absent_case_subject": "pre", "absent_case_created_by_delta": False},
        {"pre_delta_index": ["pre"], "post_delta_overlay": ["post"], "pre_existing_absent_subject": "post", "pre_existing_created_by_delta": True},
        {"pre_delta_index": ["pre"], "post_delta_overlay": ["post"], "claim_subject": "pkg", "reference_kind": "package"},
        {"pre_delta_index": ["pre"], "post_delta_overlay": ["post"], "absent_case_subject": "pkg", "reference_kind": "package"},
        {"pre_delta_index": ["pre"], "post_delta_overlay": ["post"], "pre_existing_absent_subject": "pkg", "reference_kind": "package"},
        {"pre_delta_index": ["pre"], "post_delta_overlay": ["post"], "claim_subject": "", "absent_case_subject": "", "pre_existing_absent_subject": ""},
        {"pre_delta_index": ["pre"], "post_delta_overlay": ["post"], "claim_subject": None, "absent_case_subject": 123, "pre_existing_absent_subject": []},
    ]):
        _add(
            f"ledger_b_{idx}",
            lambda m, _d, p=t6: {
                k: (v.state.value, v.must_id, v.detail)
                for k, v in m.evaluate_f7_claim_ledger(
                    p,
                    repo_index=m.InMemoryRepositoryIntelligenceIndex(["pre"], ["post"]),
                    dependency_resolver=m.InMemoryCanonicalDependencyResolver({"pkg": "sha256:aaa"}),
                    evidence_resolver=m.InMemoryKernelEvidenceResolver(["ev-1"]),
                    obligation_resolver=m.InMemoryObligationClosureResolver(["OBL-1"]),
                ).items()
            },
        )
    # 5. InMemoryRepositoryIntelligenceIndex direct calls & Protocol check (verifies M0116)
    for k in ("symbol", "import", "package", "api", "unknown", 42):
        _add(f"idx_pre_{k}", lambda m, _d, kind=k: m.InMemoryRepositoryIntelligenceIndex(["s"], ["t"]).resolve_reference(kind, "s"))
    return cases


def _cases_s5a2_performance_claims() -> list[tuple[str, Callable[[types.ModuleType, pathlib.Path], Any]]]:
    from sclass.config.canonical import QUALIFIED_EVALUATOR_BOUNDARY as AUTH
    cases: list[tuple[str, Callable[[types.ModuleType, pathlib.Path], Any]]] = []

    def _add(label: str, fn: Callable[[types.ModuleType, pathlib.Path], Any]) -> None:
        cases.append((label, fn))

    # 30 PerformanceClaim instances varying every field (verifies M0052..M0060)
    field_variants = [
        {},
        {"claim_id": "c1"},
        {"claim_id": ""},
        {"claim_text": "fast"},
        {"claim_text": "   "},
        {"claim_text": ""},
        {"claim_text": None},
        {"corpus_digest": "sha256:abc"},
        {"corpus_digest": ""},
        {"corpus_digest": "absent"},
        {"sample_count": 0},
        {"sample_count": 100},
        {"sample_count": 100_001},
        {"unit": "ms"},
        {"unit": ""},
        {"unit": "null"},
        {"percentile": 99},
        {"percentile": "p95"},
        {"percentile": "bad"},
        {"percentile": -1},
        {"threshold": 0},
        {"threshold": 12.5},
        {"threshold": -3.2},
        {"measurement_window": "1h"},
        {"measurement_window": "absent"},
        {"objective_status": "OPEN"},
        {"objective_status": "CLOSED"},
        {"objective_status": ""},
        {"claim_id": "x", "claim_text": "p99<10", "corpus_digest": "d", "sample_count": 500, "unit": "ms", "percentile": "p99", "threshold": 10, "measurement_window": "7d", "objective_status": "CLOSED"},
        {"claim_id": "y", "claim_text": "p50<1", "corpus_digest": "d2", "sample_count": 10, "unit": "s", "percentile": 50, "threshold": 1, "measurement_window": "1d", "objective_status": "OPEN"},
    ]
    for idx, kw in enumerate(field_variants):
        _add(
            f"pc_{idx}",
            lambda m, _d, k=kw: (
                lambda out: (out.state.value, out.must_id, out.detail)
            )(m.evaluate_performance_claim(m.PerformanceClaim(**k), caller_authority=AUTH)),
        )
    # 23 dict, malformed, unauthorized, and boundary inputs (verifies M0001)
    dict_variants = [
        ({}, AUTH),
        ({}, None),
        ({}, "AGENT"),
        ("str", AUTH),
        (123, AUTH),
        (None, AUTH),
        ([], AUTH),
        ({"claim": "fast"}, AUTH),
        ({"claim": "   "}, AUTH),
        ({"claim": "fast", "benchmark_corpus": "c", "measurement_window": "w"}, AUTH),
        ({"claim": "fast", "benchmark_corpus": "absent", "measurement_window": "w"}, AUTH),
        ({"corpus_digest": "d", "unit": "ms", "percentile": 99, "sample_count": 100, "measured_result": 1}, AUTH),
        ({"corpus_digest": "d", "unit": "ms", "percentile": 99, "sample_count": 99, "measured_result": 1}, AUTH),
        ({"corpus_digest": "d", "unit": "ms", "percentile": 95, "sample_count": 20, "measured_result": 1}, AUTH),
        ({"corpus_digest": "d", "unit": "ms", "percentile": 95, "sample_count": 19, "measured_result": 1}, AUTH),
        ({"corpus_digest": "d", "unit": "ms", "percentile": 50, "sample_count": 10, "measured_result": 1}, AUTH),
        ({"corpus_digest": "d", "unit": "ms", "percentile": 99, "sample_count": 100_000, "measured_result": 1}, AUTH),
        ({"corpus_digest": "d", "unit": "ms", "percentile": 99, "sample_count": 100_001, "measured_result": 1}, AUTH),
        ({"corpus_digest": "d", "unit": "ms", "percentile": "p99", "sample_count": 100, "measured_value": 5.5}, AUTH),
        ({"corpus_digest": "d", "unit": "ms", "percentile": 99, "sample_count": 100, "measured_result": 0}, AUTH),
        ({"corpus_digest": "d", "unit": "ms", "percentile": 99, "sample_count": 100, "measured_result": float("nan")}, AUTH),
        ({"corpus_digest": "d", "unit": "ms", "percentile": 99, "sample_count": 100, "measured_result": 1, "objective_status": "OPEN"}, AUTH),
        ({"corpus_digest": "d", "unit": "ms", "percentile": 99, "sample_count": 100, "measured_result": 1, "objective_status": "OPEN", "measured_evidence_ref": "ev-1"}, AUTH),
    ]
    for idx, (payload, auth) in enumerate(dict_variants):
        _add(
            f"dict_{idx}",
            lambda m, _d, p=payload, a=auth: (
                lambda out: (out.state.value, out.must_id, out.detail, out.explain)
            )(m.evaluate_performance_claim(p, caller_authority=a)),
        )
    _add("doc", lambda m, _d: m.__doc__)
    _add("gate_ok", lambda m, _d: m.evaluate_performance_gate({"corpus_digest": "d", "unit": "ms", "percentile": 99, "sample_count": 100, "measured_result": 1}, caller_authority=AUTH).state.value)
    _add("ded_bad", lambda m, _d: m.evaluate_pd_ch5_011_performance_measurement("x", caller_authority=AUTH).must_id)
    return cases


def _cases_s5a2_knowledge_package_quarantine() -> list[tuple[str, Callable[[types.ModuleType, pathlib.Path], Any]]]:
    from sclass.config.canonical import QUALIFIED_EVALUATOR_BOUNDARY as AUTH
    cases: list[tuple[str, Callable[[types.ModuleType, pathlib.Path], Any]]] = []

    def _add(label: str, fn: Callable[[types.ModuleType, pathlib.Path], Any]) -> None:
        cases.append((label, fn))

    # Combinations for PD-CH6-010 (verifies M0110)
    vals = (None, False, True, 0, 1, "false", [])
    idx = 0
    for q in vals:
        _add(f"q10_q_{idx}", lambda m, _d, qv=q: (lambda o: (o.state.value, o.must_id, o.detail))(m.evaluate_pd_ch6_010_quarantine_conditions(False, False, False, False, quarantined=qv, authority=AUTH)))
        idx += 1
    for q in (None, False, True, 0, 1):
        for u in (False, True, None, 0):
            _add(f"q10_uq_{idx}", lambda m, _d, uv=u, qv=q: (lambda o: (o.state.value, o.must_id, o.detail))(m.evaluate_pd_ch6_010_quarantine_conditions(uv, False, False, False, quarantined=qv, authority=AUTH)))
            idx += 1
    _add("q10_unauth", lambda m, _d: m.evaluate_pd_ch6_010_quarantine_conditions(False, False, False, False, authority=None).detail)

    # Combinations for PD-CH6-012 (verifies M0172)
    for inf in (None, False, True, 0, 1, "false", "true", [], {}):
        for cdp in (None, False, True, 0):
            if inf in (False, True, 0, None) or cdp is False:
                _add(f"q12_{inf}_{cdp}", lambda m, _d, i=inf, c=cdp: (lambda o: (o.state.value, o.must_id, o.detail))(m.evaluate_pd_ch6_012_steppack_digest_pinning(i, c, True, authority=AUTH)))
    _add("q12_unauth", lambda m, _d: m.evaluate_pd_ch6_012_steppack_digest_pinning(False, None, None, authority=None).detail)
    _add("agg_empty", lambda m, _d: {k: (v.state.value, v.must_id, v.detail) for k, v in m.evaluate_b6_a_gate({}, authority=AUTH).items()})
    _add("agg_nonmap", lambda m, _d: {k: (v.state.value, v.must_id, v.detail) for k, v in m.evaluate_b6_a_gate("bad", authority=AUTH).items()})
    return cases


def _cases_s5a2_execution_flow_testinput() -> list[tuple[str, Callable[[types.ModuleType, pathlib.Path], Any]]]:
    from sclass.config.canonical import QUALIFIED_EVALUATOR_BOUNDARY as AUTH
    cases: list[tuple[str, Callable[[types.ModuleType, pathlib.Path], Any]]] = []

    def _add(label: str, fn: Callable[[types.ModuleType, pathlib.Path], Any]) -> None:
        cases.append((label, fn))

    # 53+ cases through evaluate_b4_d_gate (verifies M0248)
    for idx, ex in enumerate([False, True, None, 0, 1, "", "true", [], {}, object()]):
        for adv in (False, True):
            for ti in (False, True):
                p = {"exercises_real_gate_outputs": ex, "has_adversarial_claim_failure": adv, "has_test_integrity_failure": ti}
                _add(f"agg14_{idx}_{adv}_{ti}", lambda m, _d, pay=p: (lambda o: (o.state.value, o.must_id, o.detail))(m.evaluate_b4_d_gate(pay, authority=AUTH)["PD-CH3-014"]))
    for idx, pay in enumerate([
        {},
        "bad",
        None,
        123,
        {"has_adversarial_claim_failure": True, "has_test_integrity_failure": True},
        {"flow_type": "UPGRADE", "baseline_digest": "d", "rollback_inputs_bound": True, "verification_inputs_bound": True},
        {"flow_type": "STANDARD", "rollback_inputs_bound": False, "verification_inputs_bound": False},
        {"adapter_identity": "a", "is_qualified": False, "marked_supported": True},
        {"human_decision_required": True, "decision_suppressed_by_cap": True},
        {"human_decision_required": False, "interruption_budget_exceeded": True},
        {"path_reference": "p", "symbol_reference": "s", "target_snapshot_pinned": True},
        {"test_input_set": {}, "is_before_red": True},
    ]):
        _add(f"agg_misc_{idx}", lambda m, _d, p=pay: {k: (v.state.value, v.must_id, v.detail) for k, v in m.evaluate_b4_d_gate(p, authority=AUTH).items()})
    _add("unauth", lambda m, _d: m.evaluate_b4_d_gate({"exercises_real_gate_outputs": True}, authority=None)["PD-CH3-014"].detail)
    return cases


def _s5b_canonical_state(ws_path: pathlib.Path, ws_id: str = "ws-s5b-diff") -> tuple[Any, Any]:
    import sclass_semantics_v6_0_1 as S
    from sclass.intelligence.compiler import IntentCompiler
    from sclass.intelligence.world_model import EngineeringWorldModelBuilder

    mod_py = ws_path / "mod.py"
    if not mod_py.exists():
        mod_py.write_text("def f() -> int:\n    return 1\n", encoding="utf-8")
    wm = EngineeringWorldModelBuilder.build(ws_path, workspace_id=ws_id)
    prog = IntentCompiler().compile("build diff sample", wm)
    st0 = S.genesis_engineering_state(ws_id)
    indep = S.IndependenceProfile(
        S.IndependenceLevel.NONE, S.IndependenceLevel.NONE, S.IndependenceLevel.NONE,
        S.IndependenceLevel.NONE, S.IndependenceLevel.NONE,
    )
    ctrl_prof = S.ControlProfile(S.AuthorizationMode.AUTO, S.IsolationLevel.PROCESS, (), indep, 3, True)
    profiles = S.FrozenMap.from_items(((t, ctrl_prof) for t in S.RiskTier))
    d1 = S.digest("sclass/test-s5b-diff/v1", "seed")
    pol = S.Policy(
        "pol-d", "6.0.1", S.RiskMapping("rm-1", (), profiles),
        S.AuthorizationRules(60000, 60000, ("worker",), False, ()),
        S.EvidenceRules((), False, 1024), S.RetryRules(3, 1),
        S.BudgetRules(S.ResourceBudget(10, 1024, 1000, 60000, 100000, 64, 100, 1000, 10, 1000, 10), 5000),
        S.ProviderEgressPolicy((), S.DataClassification.SECRET, (), False, True),
        S.ReleaseRules(("test",), (), True, 1000), S.WaiverRules(("sec",), 1000, False),
        S.DependencyRules(False, True), S.DataClassificationPolicy(S.DataClassification.PUBLIC, ()),
        S.RedactionPolicy((), "[R]", False), S.RetentionPolicy(1, 1, 1),
        S.TelemetryPrivacyPolicy((), True, True), 1, "floor-1", S.Digest("sha256:" + "f" * 64),
    )
    pol_dig = S.digest("sclass/policy/v1", pol)
    node_id = prog.work_graph._graph.nodes[0]
    node = prog.work_graph._nodes[node_id]
    dec = S.AuthorizationDecision(
        decision_id="dec-1", proposal_id="prop-1",
        request_content_digest=S.digest("sclass/req/v1", "build diff sample"),
        state_binding_digest=d1, decision=S.AuthorizationState.ALLOW,
        authority=S.Authority.USER, principal="human-1",
        decision_basis=("RULE-1",), rationale="ok",
        decided_at=S.UtcInstant(10), expires_at=S.UtcInstant(10**12),
        objective_revision=prog.objective.revisions[-1].revision_id,
        worker_identity="worker-1",
        capability_attestation_digest=S.digest("sclass/cap/v1", "cap"),
        policy_version="6.0.1", effect_scope=node.effect_scope,
        workspace_snapshot_id=wm.target_snapshot.snapshot_id, risk_tier=S.RiskTier.LOW,
    )
    lin = S.GoverningBudgetLineage(
        lineage_id=f"lin-{node_id}", workspace_id=ws_id, objective_budget_id="obj-b",
        consumed_digest=d1, reserved_digest=d1, retry_budget_ids=(),
        recovery_reservation_ids=(), verification_reservation_ids=(),
        model_spend_reservation_ids=(), revision=1,
    )
    st1 = S.replace(
        st0, objective=prog.objective, work_graph=prog.work_graph,
        target_snapshot=wm.target_snapshot, workspace_snapshot_id=wm.target_snapshot.snapshot_id,
        active_policy=pol, policy_version="6.0.1", policy_digest=pol_dig,
        event_sequence=5, event_head_hash=S.digest("sclass/event-head/v1", "evt-5"),
        governing_budget_lineages=S.FrozenMap.from_items(((lin.lineage_id, lin),)),
    )
    return S.replace(st1, causal_frontier=S.canonical_causal_frontier(st1, dec, lin, S.RiskTier.LOW)), lin


def _cases_s5b_arch_gov() -> list[tuple[str, Callable[[types.ModuleType, pathlib.Path], Any]]]:
    auth = "QUALIFIED_EVALUATOR"
    cases: list[tuple[str, Callable[[types.ModuleType, pathlib.Path], Any]]] = []
    base = {
        "component_role": "control_plane", "responsibilities": ["engineering_gates"],
        "owns_ide_semantics": False, "owns_model_semantics": False, "owns_worker_semantics": False,
    }
    for role in (None, "", "  ", "none", "NONE", "control_plane", "CONTROL_PLANE", " control_plane ", "ide", "IDE", "MODEL", "agent_loop", "AGENT_LOOP", "bogus", 0, 1, True, False, 123, ["ide"], {}, set()):
        ev = dict(base)
        if role is None:
            ev.pop("component_role", None)
        else:
            ev["component_role"] = role
        cases.append((f"p1_role_{role!r}", lambda m, _d, e=ev: m.evaluate_pd_ch1_001_control_plane_thesis(e, authority=auth)))
    for resp in (None, "", [], (), set(), frozenset(), {}, 0, 123, True, "ide", ["ide"], ["IDE"], [" ide "], ["control_plane"], ["workflow_engine"], ["engineering_gates"], ["worker_loop", "agent_loop"], {"worker_loop", "agent_loop"}, frozenset({"agent_loop"}), ["bogus"], ["engineering_gates", "ide"], [123]):
        cases.append((f"p1_resp_{resp!r}", lambda m, _d, r=resp: m.evaluate_pd_ch1_001_control_plane_thesis(dict(base, responsibilities=r), authority=auth)))
    for k in ("owns_ide_semantics", "owns_model_semantics", "owns_worker_semantics"):
        for v in (True, False, None, 0, 1, "", "false", "TRUE", [], {}):
            cases.append((f"p1_{k}_{v!r}", lambda m, _d, k=k, v=v: m.evaluate_pd_ch1_001_control_plane_thesis(dict(base, **{k: v}), authority=auth)))
    for bad_iso in (None, True, False, 0, 1, "", "yes", "FALSE", [], {}, set()):
        cases.append((f"p6_iso_{bad_iso!r}", lambda m, _d, v=bad_iso: m.evaluate_pd_ch1_006_namespace_authority_isolation(
            {"defines_cross_namespace_authority": False, "isolation_enforced": v}, authority=auth)))
    for bad_def in (None, True, False, 0, 1, "false", ""):
        cases.append((f"p6_def_{bad_def!r}", lambda m, _d, v=bad_def: m.evaluate_pd_ch1_006_namespace_authority_isolation(
            {"defines_cross_namespace_authority": v, "isolation_enforced": True}, authority=auth)))
    cases.append(("p1_noauth", lambda m, _d: m.evaluate_pd_ch1_001_control_plane_thesis(base)))
    cases.append(("p1_none", lambda m, _d: m.evaluate_pd_ch1_001_control_plane_thesis(None, authority=auth)))
    cases.append(("p1_empty", lambda m, _d: m.evaluate_pd_ch1_001_control_plane_thesis({}, authority=auth)))
    cases.append(("p1_str", lambda m, _d: m.evaluate_pd_ch1_001_control_plane_thesis("bogus", authority=auth)))
    cases.append(("p1_gate_empty", lambda m, _d: m.evaluate_architecture_governance_gate([], authority=auth)))
    cases.append(("p1_alt_role", lambda m, _d: m.evaluate_pd_ch1_001_control_plane_thesis({"role": "ide", "responsibilities": ["control_plane"], "owns_ide_semantics": False, "owns_model_semantics": False, "owns_worker_semantics": False}, authority=auth)))
    cases.append(("p1_alt_role_none", lambda m, _d: m.evaluate_pd_ch1_001_control_plane_thesis({"role": None, "responsibilities": ["control_plane"], "owns_ide_semantics": False, "owns_model_semantics": False, "owns_worker_semantics": False}, authority=auth)))
    cases.append(("p1_alt_role_blank", lambda m, _d: m.evaluate_pd_ch1_001_control_plane_thesis({"role": "  ", "responsibilities": ["engineering_gates"], "owns_ide_semantics": False, "owns_model_semantics": False, "owns_worker_semantics": False}, authority=auth)))
    for wt in ("FEATURE", "feature", " FEATURE ", "BUG_FIX", "REFACTOR", "BOGUS", None, "", "   ", 123):
        cases.append((f"p7_wt_{wt!r}", lambda m, _d, w=wt: m.evaluate_pd_ch1_007_v1_authority_floor_preservation(
            {"removes_mandatory_control": False, "work_type": w, "domain": "Backend", "mandatory_controls_preserved": True}, authority=auth)))
    return cases


def _cases_s5b_erratum() -> list[tuple[str, Callable[[types.ModuleType, pathlib.Path], Any]]]:
    auth = "QUALIFIED_EVALUATOR"
    cases: list[tuple[str, Callable[[types.ModuleType, pathlib.Path], Any]]] = []
    base = {"id": "OI-008", "impact": "h", "owner": "a", "evidence_or_decision_needed": "e", "blocking_phase": "P10", "status": "CLOSED"}
    for st in ("OPEN", "CLOSED", "open", "closed", " CLOSED ", "pending", "BOGUS", "", "   ", None, 123):
        for iid in ("OI-008", "oi-008", " OI-008 ", "OI-001", "BOGUS", ""):
            for cnt in (None, 0, 1, 2, 3, -1, True, "2"):
                iss = dict(base, id=iid, status=st)
                if cnt is None:
                    cases.append((f"e_def_{iid!r}_{st!r}", lambda m, _d, i=iss: m.evaluate_pd_ch10_013_open_issue_schema(i, authority=auth)))
                    cases.append((f"eg_def_{iid!r}_{st!r}", lambda m, _d, i=iss: m.evaluate_b9_c_gate({"issue": i}, authority=auth)))
                elif st in ("OPEN", "CLOSED", "closed", "pending", "") and iid in ("OI-008", "oi-008", "OI-001"):
                    cases.append((f"e_{iid!r}_{st!r}_{cnt!r}", lambda m, _d, i=iss, c=cnt: m.evaluate_pd_ch10_013_open_issue_schema(i, oi_008_owner_reviews_count=c, authority=auth)))
    for bad_iss in (None, {}, [], "bad", 123):
        cases.append((f"e_bad_{bad_iss!r}", lambda m, _d, i=bad_iss: m.evaluate_pd_ch10_013_open_issue_schema(i, authority=auth)))
    for missing_k in tuple(base.keys()):
        d = {k: v for k, v in base.items() if k != missing_k}
        cases.append((f"e_miss_{missing_k}", lambda m, _d, i=d: m.evaluate_pd_ch10_013_open_issue_schema(i, authority=auth)))
    cases.append(("e_noauth", lambda m, _d: m.evaluate_pd_ch10_013_open_issue_schema(base)))
    return cases


def _cases_s5b_f8() -> list[tuple[str, Callable[[types.ModuleType, pathlib.Path], Any]]]:
    auth = "QUALIFIED_EVALUATOR"
    cases: list[tuple[str, Callable[[types.ModuleType, pathlib.Path], Any]]] = []
    for items, ib, prec, bud in [
        ([], {}, [], 0), (["a"], {"a": 0}, ["a"], 0), (["a", "b"], {"a": 2, "b": 3}, ["b", "a"], 5),
        (["a", "b"], {"a": 2, "b": 3}, ["a", "b"], 4), (["a", "missing"], {"a": 1}, ["a", "missing"], 10),
        (["x", "y", "z"], {"x": 5, "y": 5, "z": 1}, ["z", "y", "x"], 6), (["x", "y"], {"x": -1, "y": 2}, ["x", "y"], 0),
        (["a", "b", "c"], {"a": 1, "b": 2, "c": 3}, ["c", "b", "a"], 3), (["a", "a"], {"a": 2}, ["a"], 2),
        (["a", "b"], {"a": 10, "b": 10}, [], 5), (["a", "b"], {}, ["a", "b"], -1),
        (["a", "b"], {"a": 1, "b": 1}, ["a", "b", "extra"], 2),
    ]:
        cases.append((f"trunc_{items}_{bud}", lambda m, _d, i=items, b=ib, p=prec, bd=bud: m.truncate_context_items(i, b, p, bd)))
    for ph, tr, sb, sk, bud in [
        ("P5", "TASK-10", "SB-10", ["SK-2", "SK-1"], 4096), ("P5", "TASK-10", "SB-10", ["SK-1"], 4096),
        ("P5", "TASK-10", "SB-10", ["SK-1"], 100), ("P0", "T-1", "SB-1", [], 0),
        ("P11", "T-2", "SB-2", ["z", "a", "m"], 1024), ("P3", "T-3", "", ["k"], 500),
        ("p5", "TASK-10", "SB-10", [], 4096), ("BOGUS", "T-4", "SB-4", ["k"], -1),
        ("", "", "", [], 1), ("P5", "TASK-10", "SB-10", ["SK-1", "SK-1"], 10000),
    ]:
        cases.append((f"comp_{ph}_{tr}_{sb}_{bud}", lambda m, _d, ph=ph, tr=tr, sb=sb, sk=sk, bd=bud: m.compile_step_pack(ph, tr, sb, sk, bd)))
    for tp in (True, False, None, 0, 1, "yes", "false", [], {}):
        for sb in ("SB-10", "SB-99", "", "   "):
            for anc in (["REQ-1"], ["A", "B"], []):
                cases.append((f"res_{tp!r}_{sb!r}_{anc}", lambda m, _d, tp=tp, sb=sb, a=anc: m.resume_step_pack(sb, a, transcript_present=tp)))
    for sb in ("SB-10", "SB-99", ""):
        cases.append((f"res_def_{sb}", lambda m, _d, sb=sb: m.resume_step_pack(sb, ["REQ-1", "OBL-1", "VS-1"])))
        cases.append((f"res_sk_{sb}", lambda m, _d, sb=sb: m.resume_step_pack(sb, ["A"], pinned_skills=("SK-1",), context_budget_bytes=200, compiler_version="C2")))
    for kw in [
        {}, {"repeat_1_digest": "a", "repeat_2_digest": "a"}, {"repeat_1_digest": "a", "repeat_2_digest": "b"},
        {"repeat_1_digest": "", "repeat_2_digest": ""}, {"repeat_1_digest": "a", "repeat_2_digest": "A"},
        {"selected_items": ["a"], "repeat_selected_items": ["b"]}, {"selected_items": ["a"], "repeat_selected_items": ["a"]},
        {"selected_items": [], "repeat_selected_items": []}, {"anchors": ["a"], "recomputed_anchors": ["b"]},
        {"anchors": ["a"], "recomputed_anchors": ["a"]}, {"anchors": [], "recomputed_anchors": []},
        {"golden_digest": "g", "computed_digest": "g", "bytes_equal": True}, {"golden_digest": "g", "computed_digest": "g", "bytes_equal": False},
        {"golden_digest": "g", "computed_digest": "h", "bytes_equal": True}, {"golden_digest": "g", "computed_digest": "g", "bytes_equal": None},
        {"golden_digest": "g", "computed_digest": "g", "bytes_equal": 1},
    ]:
        cases.append((f"ev_{sorted(kw.keys())}_{len(str(kw))}_{repr(kw)[:16]}", lambda m, _d, k=kw: m.evaluate_f8_step_pack(k, caller_authority=auth)))
    cases.append(("ev_noauth", lambda m, _d: m.evaluate_f8_step_pack({"repeat_1_digest": "a", "repeat_2_digest": "a"})))
    cases.append(("ev_bad_payload", lambda m, _d: m.evaluate_f8_step_pack("bad", caller_authority=auth)))
    return cases


def _cases_s5b_wire_producers() -> list[tuple[str, Callable[[types.ModuleType, pathlib.Path], Any]]]:
    from sclass.product.gate import GateOutput, GateState
    from tests.helpers.qualification_helpers import test_only_registry_authority
    reg_auth = test_only_registry_authority()
    nz, nz2, zd = "sha256:" + "a" * 64, "sha256:" + "b" * 64, "sha256:" + "0" * 64
    good = {"task_id": "T1", "target_snapshot": nz, "canonical_revision": "r1", "pinned_skill_digests": [nz], "pinned_pack_digests": [nz2]}
    muts: list[tuple[str, Any]] = [("ok", good), ("none", None), ("empty_dict", {}), ("str", "not-a-map"), ("list", ["a"]), ("int", 42)]
    for f in ("task_id", "target_snapshot", "canonical_revision", "pinned_skill_digests", "pinned_pack_digests"):
        muts.append((f"miss_{f}", {k: v for k, v in good.items() if k != f}))
        for badv in (
            None, "", "   ", 0, 123, True, False, [], (), set(), frozenset(), {},
            [zd], ["sha256:ZZZZ"], ["A" * 64], ["sha256:" + "A" * 64], ["SHA256:" + "a" * 64],
            [nz, "bad"], [nz, zd], [zd, nz], ["zzz-bad", nz], {"zzz-bad", "aaa-bad"},
            (nz,), frozenset({nz}), "sha256:0000", "0" * 64, "sha256:" + "A" * 64, "SHA256:" + "a" * 64,
            "snap-1", "  snap-1  ", f"  {nz}  ", "sha256:short",
        ):
            muts.append((f"{f}_{repr(badv)[:18]}", dict(good, **{f: badv})))
    cases: list[tuple[str, Callable[[types.ModuleType, pathlib.Path], Any]]] = []
    for lbl, b in muts:
        for tc in (False, True):
            if tc and lbl not in ("ok", "none", "empty_dict"):
                continue
            cases.append((f"wp_{lbl}_{tc}", lambda m, _d, b=b, tc=tc: m.evaluate_wire_session_bindings_must(
                session_bindings=b, transport_claims_canonical_authority=tc, registry_authority=reg_auth)))
    # Also run with stubbed evaluate() returning SATISFIED so second-layer guards are directly exercised!
    def _with_stub(m: types.ModuleType, b: Any, tc: bool = False) -> Any:
        orig_eval = m.evaluate
        m.evaluate = lambda *a, **kw: GateOutput(state=GateState.SATISFIED, must_id="PD-CH7-012", detail="stub")
        try:
            return m.evaluate_wire_session_bindings_must(
                session_bindings=b, transport_claims_canonical_authority=tc, registry_authority=reg_auth
            )
        finally:
            m.evaluate = orig_eval
    for lbl, b in muts:
        cases.append((f"wp_stub_{lbl}", lambda m, _d, b=b: _with_stub(m, b, False)))
    return cases


def _cases_s5b_invalidation() -> list[tuple[str, Callable[[types.ModuleType, pathlib.Path], Any]]]:
    from sclass.product.gate import GateOutput, GateState
    cases: list[tuple[str, Callable[[types.ModuleType, pathlib.Path], Any]]] = []

    def ev(nid: str, dig: str, parents: Any) -> GateOutput:
        return GateOutput(GateState.SATISFIED, must_id=f"M-{nid}", detail=dig[:8])

    def run_seq(m: types.ModuleType, ops: list[tuple[Any, ...]]) -> list[Any]:
        g = m.MonotonicInvalidationGraph(["A", "B", "C", "D"], [("A", "B"), ("A", "C"), ("B", "D"), ("C", "D")], {"A": 0, "B": 1, "C": 1, "D": 2})
        out: list[Any] = []
        for op in ops:
            if op[0] == "inc":
                res, cnt = g.evaluate_incremental(ev)
                out.append((cnt, {k: v.detail for k, v in res.items()}))
            elif op[0] == "upd":
                out.append(sorted(g.update_identity(op[1], op[2])))
            elif op[0] == "stale":
                out.append(g.is_stale(op[1]))
            elif op[0] == "get":
                r = g.get_valid_result(op[1])
                out.append(None if r is None else r.detail)
            elif op[0] == "rev":
                r = g.attempt_later_phase_revalidate(op[1], op[2])
                out.append((r.state.value, r.must_id, r.detail))
        return out

    for idx in range(35):
        cases.append((f"inv_seq_{idx}", lambda m, _d, i=idx: run_seq(m, [
            ("stale", "A"), ("get", "A"), ("inc",), ("get", "A"),
            ("upd", ["A", "B", "C", "D"][i % 4], f"d{i}"),
            ("stale", "D"), ("get", "D"), ("rev", "A", "D"), ("rev", "D", "A"),
            ("inc",), ("upd", ["A", "B", "C", "D"][i % 4], f"d{i}"), ("inc",),
        ])))
    for u, t in [("A", "A"), ("A", "B"), ("B", "A"), ("A", "X"), ("X", "A"), ("X", "Y"), ("D", "B"), ("C", "D"), ("", "A"), ("A", ""), ("a", "A"), ("A", "d"), ("B", "C"), ("C", "B")]:
        cases.append((f"inv_rev_cold_{u}_{t}", lambda m, _d, u=u, t=t: run_seq(m, [("rev", u, t)])))
        cases.append((f"inv_rev_warm_{u}_{t}", lambda m, _d, u=u, t=t: run_seq(m, [("inc",), ("rev", u, t)])))
    for x in ("X", "A", "B", "C", "D", "", "   ", "a", "BOGUS", None, 123):
        cases.append((f"inv_unk_{x!r}", lambda m, _d, x=x: run_seq(m, [("stale", x), ("get", x), ("upd", x, "v1"), ("get", x)])))
    for n in range(15):
        cases.append((f"inv_upd_pre_inc_{n}", lambda m, _d, n=n: run_seq(m, [("upd", "A", f"x{n}"), ("upd", "B", f"y{n}"), ("upd", "A", f"z{n}"), ("inc",)])))
    for dval in ("", "   ", "v1", "V1", "v1", None, "d" * 64):
        cases.append((f"inv_upd_d_{dval!r}", lambda m, _d, dv=dval: run_seq(m, [("inc",), ("upd", "A", dv), ("upd", "A", dv), ("inc",)])))
    for mode_pair in [(["A"], []), (["A", "B"], [("A", "B")]), ([], []), (["A", "B", "C"], [("A", "B"), ("B", "C")])]:
        cases.append((f"inv_topo_{len(mode_pair[0])}", lambda m, _d, mp=mode_pair: m.MonotonicInvalidationGraph(mp[0], mp[1]).evaluate_incremental(ev)))
    def _t_none(m: types.ModuleType, _d: pathlib.Path) -> Any:
        g = m.MonotonicInvalidationGraph(["A"], []); g.evaluate_incremental(ev); g._cache.pop("A"); return g.get_valid_result("A")
    def _t_stale(m: types.ModuleType, _d: pathlib.Path) -> Any:
        g = m.MonotonicInvalidationGraph(["A"], []); g.evaluate_incremental(ev); g._cache["A"] = m.CachedGateRecord("A", g._cache["A"].input_digest, g._cache["A"].output, stale=True); return g.get_valid_result("A")
    def _t_both(m: types.ModuleType, _d: pathlib.Path) -> Any:
        g = m.MonotonicInvalidationGraph(["A"], []); g.evaluate_incremental(ev); g._cache.pop("A"); g._stale_nodes.discard("A"); return g.get_valid_result("A")
    def _t_bypass(m: types.ModuleType, _d: pathlib.Path) -> Any:
        g = m.MonotonicInvalidationGraph(["A"], []); g.evaluate_incremental(ev); g._cache["A"] = m.CachedGateRecord("A", g._cache["A"].input_digest, g._cache["A"].output, stale=True); g._stale_nodes.discard("A"); return g.get_valid_result("A")
    def _t_dig(m: types.ModuleType, _d: pathlib.Path) -> Any:
        g = m.MonotonicInvalidationGraph(["A"], []); g.evaluate_incremental(ev); g._cache["A"] = m.CachedGateRecord("A", "bad", g._cache["A"].output, stale=False); return (g.get_valid_result("A"), g.is_stale("A"))
    def _t_empty_inc(m: types.ModuleType, _d: pathlib.Path) -> Any:
        g = m.MonotonicInvalidationGraph(["A"], []); g.evaluate_incremental(ev); g._cache["A"] = m.CachedGateRecord("A", "", g._cache["A"].output, stale=False); return g.evaluate_incremental(ev)[1]
    def _t_stale_rec_inc(m: types.ModuleType, _d: pathlib.Path) -> Any:
        g = m.MonotonicInvalidationGraph(["A"], []); g.evaluate_incremental(ev); g._cache["A"] = m.CachedGateRecord("A", g._cache["A"].input_digest, g._cache["A"].output, stale=True); return g.evaluate_incremental(ev)[1]
    cases.extend([
        ("inv_tamper_none", _t_none), ("inv_tamper_stale", _t_stale), ("inv_tamper_both", _t_both),
        ("inv_tamper_bypass", _t_bypass), ("inv_tamper_dig", _t_dig),
        ("inv_tamper_empty_inc", _t_empty_inc), ("inv_tamper_stale_rec_inc", _t_stale_rec_inc),
    ])
    return cases


def _cases_s5b_adapters_qual() -> list[tuple[str, Callable[[types.ModuleType, pathlib.Path], Any]]]:
    from sclass.qualification.contract_constants import ADDITIONAL_PRODUCT_TESTS, FROZEN_ADAPTER_TESTS, FROZEN_EVIDENCE_BINDING_FIELDS
    auth = "QUALIFIED_EVALUATOR"
    nz = "sha256:" + "a" * 64
    good_ad = {"qualification_record_ref": "QR-1", "evidence_binding_fields": sorted(FROZEN_EVIDENCE_BINDING_FIELDS), "adapter_digest": nz, "schemas": {"input_schema": {"t": 1}, "output_schema": {"t": 2}}}
    f_ok = {t: {"result": "PASS"} for t in FROZEN_ADAPTER_TESTS}
    a_ok = {t: {"result": "PASS"} for t in ADDITIONAL_PRODUCT_TESTS}
    lim = {"cpu_s": 10, "memory_bytes": 1024, "tokens": 100, "latency_soft_s": 5, "max_executions": 2, "hard_stop_s": 10}
    cases: list[tuple[str, Callable[[types.ModuleType, pathlib.Path], Any]]] = []
    for p in ["not-a-map", None, [], 0, "adapter", "tool_call", "actor", "authorized_request", "frozen_required_tests", "is_critical_lane", {}, {"adapter": good_ad}, {"actor": "human", "operation": "reg"}, {"authorized_request": {"r": 1}, "execution_lease": {"l": 1}, "budget_reservation": {"b": 1}, "fence": {"f": 1}, "resource_limits": lim}, {"frozen_required_tests": f_ok, "additional_product_tests": a_ok}]:
        cases.append((f"qa_gate_{repr(p)[:24]}", lambda m, _d, p=p: m.evaluate_b4_a_gate(p, authority=auth)))
    for wea in (False, True, None, 0, 1, "false", "TRUE", [], {}):
        for poa in (False, True, None, 0, 1):
            if wea not in (False, True) and poa not in (False, True):
                continue
            cases.append((f"qa_f4_{wea!r}_{poa!r}", lambda m, _d, w=wea, p=poa: m.evaluate_pd_f10_004_execution_gate_enforcement({"r": 1}, {"l": 1}, {"b": 1}, {"f": 1}, worker_execute_attempt=w, policy_override_authorized=p, resource_limits=lim, authority=auth)))
    for usage in ({}, {"cpu_s": 0}, {"memory_bytes": 0}, {"tokens": 0}, {"memory_bytes": 1}, {"tokens": 1}, {"memory_bytes": 1024}, {"tokens": 100}, {"memory_bytes": 1025}, {"tokens": 101}, {"cpu_s": 10}, {"cpu_s": 11}, {"cpu_s": -1}, {"memory_bytes": -1}, {"tokens": -1}, {"cpu_s": 9.99}, {"cpu_s": 10.01}, "bad", [], 123):
        cases.append((f"qa_usage_{repr(usage)[:20]}", lambda m, _d, u=usage: m.evaluate_pd_f10_004_execution_gate_enforcement({"r": 1}, {"l": 1}, {"b": 1}, {"f": 1}, resource_limits=lim, resource_usage=u, authority=auth)))
    for lim2 in ({"cpu_s": 1, "memory_bytes": 1, "tokens": 1, "latency_soft_s": 1, "max_executions": 1, "hard_stop_s": 1}, {"cpu_s": 0.1, "memory_bytes": 0, "tokens": 0, "latency_soft_s": 1, "max_executions": 1, "hard_stop_s": 1}, None, {}, "bad", []):
        cases.append((f"qa_lim2_{repr(lim2)[:20]}", lambda m, _d, l=lim2: m.evaluate_pd_f10_004_execution_gate_enforcement({"r": 1}, {"l": 1}, {"b": 1}, {"f": 1}, resource_limits=l, resource_usage={}, authority=auth)))
    for bad_t in (None, {}, {"result": "PASS"}, {"result": "pass"}, {"result": "FAIL"}, {"result": " PASS "}, {"result": ""}, {"result": "PASS", "self_attested": True}, {"result": "PASS", "self_attested": False}, {"result": "PASS", "self_attested": 1}, "PASS", 123, []):
        d_f = dict(f_ok); d_f[sorted(FROZEN_ADAPTER_TESTS)[0]] = bad_t
        d_a = dict(a_ok); d_a[sorted(ADDITIONAL_PRODUCT_TESTS)[0]] = bad_t
        cases.append((f"qa_ft_{repr(bad_t)[:18]}", lambda m, _d, d=d_f: m.evaluate_pd_f10_005_qualification_matrix(d, a_ok, authority=auth)))
        cases.append((f"qa_at_{repr(bad_t)[:18]}", lambda m, _d, d=d_a: m.evaluate_pd_f10_005_qualification_matrix(f_ok, d, authority=auth)))
    # Multiple failures test determinism
    cases.append(("qa_f_all_fail", lambda m, _d: m.evaluate_pd_f10_005_qualification_matrix({k: {"result": "FAIL"} for k in FROZEN_ADAPTER_TESTS}, a_ok, authority=auth)))
    cases.append(("qa_a_all_fail", lambda m, _d: m.evaluate_pd_f10_005_qualification_matrix(f_ok, {k: {"result": "FAIL"} for k in ADDITIONAL_PRODUCT_TESTS}, authority=auth)))
    cases.append(("qa_f4_def", lambda m, _d: m.evaluate_pd_f10_004_execution_gate_enforcement({"r": 1}, {"l": 1}, {"b": 1}, {"f": 1}, resource_limits=lim, authority=auth)))
    cases.append(("qa_gate_f4_def", lambda m, _d: m.evaluate_b4_a_gate({"authorized_request": {"r": 1}, "execution_lease": {"l": 1}, "budget_reservation": {"b": 1}, "fence": {"f": 1}, "resource_limits": lim}, authority=auth)))
    return cases


def _cases_s5b_artifacts() -> list[tuple[str, Callable[[types.ModuleType, pathlib.Path], Any]]]:
    class _Obj:
        pass
    sent = _Obj()
    cases: list[tuple[str, Callable[[types.ModuleType, pathlib.Path], Any]]] = []
    for val in (None, True, False, 0, 1, -1, 1.5, "", "abc", "   ", "caf\u00e9", b"", b"x", [], [1, 2], (), (1,), set(), {1}, frozenset(), {}, {"a": 1}, {"b": [1, {"c": 2}]}, sent):
        cases.append((f"art_frz_{type(val).__name__}_{repr(val)[:12]}", lambda m, _d, v=val: m.freeze_to_c1_compatible(v)))
    for art in [
        {}, "bad", None, 123, [], set(), {"artifact": "bad"}, {"prose": "x"},
        {"independent_verifier_result": "FAIL"}, {"independent_verifier_result": "pass"}, {"independent_verifier_result": ""},
        {"agent_result": "PASS"}, {"agent_result": "pass"},
        {"artifact_class": "data"}, {"artifact_class": "DATA"}, {"artifact_class": "code"}, {"artifact_class": "bogus"}, {"artifact_class": ""}, {"artifact_class": None},
        {"artifact_class": "data", "j_fallback": "m"}, {"artifact_class": "data", "contract": {}},
        {"artifact_class": "data", "executable_spec": {}}, {"artifact_class": "data", "predicate": ""},
        {"artifact_class": "data", "predicate": "   "}, {"artifact_class": "data", "predicate": None}, {"artifact_class": "data", "predicate": "TRUE"},
        {"artifact_class": "data", "predicate": "x GREATER_THAN 1 AND x LESS_THAN 1"},
        {"artifact_class": "data", "predicate": "x > 1 AND x < 1"},
        {"artifact_class": "data", "positive": {"x": 1}}, {"artifact_class": "data", "negative": {"x": 2}},
        {"artifact_class": "data", "positive": {"x": 1}, "negative": None},
        {"artifact_class": "data", "positive": {"x": 1}, "negative": {"observed": "accepted"}},
        {"artifact_class": "data", "positive": {"x": 1}, "negative": {"observed": "ACCEPTED"}},
        {"artifact_class": "data", "positive": {"x": 1}, "negative": {"observed": "rejected"}},
        {"confirmed": {"predicate": "x LESS_OR_EQUAL 5"}},
        {"confirmed": {"predicate": "x LESS_OR_EQUAL 5"}, "proposed": {}},
        {"confirmed": {"predicate": "x LESS_OR_EQUAL 5"}, "proposed": None},
        {"confirmed": {"predicate": "x LESS_OR_EQUAL 5"}, "proposed": {"predicate": "x LESS_OR_EQUAL 3"}},
        {"confirmed": {"predicate": "x LESS_OR_EQUAL 5"}, "proposed": {"predicate": "x LESS_OR_EQUAL 5"}},
        {"confirmed_structured": {"a": 1}}, {"proposed_structured": {"a": 1}},
        {"structured_spec_digest": "d1"}, {"structured_spec_digest": ""}, {"spec_form": "f"}, {"spec_form": ""},
        {"objective_revision": 7, "adapter_adequacy": "accepted", "confirmed": {"a": 1}},
        {"objective_revision": 7, "adapter_adequacy": "ACCEPTED", "confirmed": {"a": 1}},
        {"objective_revision": 7, "adapter_adequacy": "bogus", "confirmed": {"a": 1}},
        {"objective_revision": 7, "adapter_adequacy": "accepted", "confirmed": {"a": 1}, "proposed": {"a": 1}},
        {"objective_revision": 7, "adapter_adequacy": "accepted", "confirmed": {"a": 1}, "proposed": {"a": 2}},
        {"objective_revision": 7, "adapter_adequacy": "accepted", "confirmed": {"predicate": "x LESS_OR_EQUAL 5"}, "proposed": {"predicate": "x LESS_OR_EQUAL 10"}},
        {"objective_revision": 7, "adapter_adequacy": "accepted", "confirmed": {"a": 1}, "proposed": {}},
        {"objective_revision": 7, "adapter_adequacy": "accepted", "confirmed": {"a": 1}, "proposed": None},
    ]:
        cases.append((f"art_f1_{len(cases)}", lambda m, _d, a=art: m.evaluate_f1_representation(a)))
        if "confirmed" in str(art):
            cases.append((f"art_f1_dpF_{len(cases)}", lambda m, _d, a=art: m.evaluate_f1_representation(a, structural_diff_procedure=lambda c, p: False)))
            cases.append((f"art_f1_dpT_{len(cases)}", lambda m, _d, a=art: m.evaluate_f1_representation(a, structural_diff_procedure=lambda c, p: True, authoritative_approval="APR")))
            cases.append((f"art_f1_dpT_no_{len(cases)}", lambda m, _d, a=art: m.evaluate_f1_representation(a, structural_diff_procedure=lambda c, p: True)))
            cases.append((f"art_f1_dpS_{len(cases)}", lambda m, _d, a=art: m.evaluate_f1_representation(a, structural_diff_procedure="str")))
            cases.append((f"art_f1_dpE_{len(cases)}", lambda m, _d, a=art: m.evaluate_f1_representation(a, structural_diff_procedure=lambda c, p: (_ for _ in ()).throw(RuntimeError("x")))))
    cases.append(("art_val_path", lambda m, _d: m.JSONSchema202012Validator().validate(1, {"type": "string"}, path="$.custom")))
    cases.append(("art_val_no_reg", lambda m, _d: m.JSONSchema202012Validator().validate("ok", {"type": "string"})))
    cases.append(("art_val_fmt_uri", lambda m, _d: m.JSONSchema202012Validator().validate("not-a-uri", {"type": "string", "format": "uri"})))
    cases.append(("art_val_fmt_dt", lambda m, _d: m.JSONSchema202012Validator().validate("bad-dt", {"type": "string", "format": "date-time"})))
    cases.append(("art_val_fmt_uuid", lambda m, _d: m.JSONSchema202012Validator().validate("bad-uuid", {"type": "string", "format": "uuid"})))
    cases.append(("art_reg_missing", lambda m, td: m.SchemaRegistry(schemas_dir=td / "nope").schemas_by_file))
    cases.append(("art_reg_empty_cr", lambda m, _d: m.CommonPhaseArtifact.from_dict({
        "artifact_id": "1", "artifact_type": "Plan", "schema_version": 1, "phase": "P0", "objective_revision": 1,
        "task_ref": "t", "authority_class": "PROCESS_ARTIFACT", "spec_anchor": "s", "content_digest": "d",
    })))
    cases.append(("art_val_art_def", lambda m, _d: m.validate_artifact({
        "artifact_id": "ART-1", "artifact_type": "IntakeRecord", "schema_version": 1, "phase": "P0",
        "objective_revision": 1, "task_ref": "TASK-1", "source_refs": ["src:1"], "check_records": [],
        "authority_class": "PROCESS_ARTIFACT", "spec_anchor": "docs/spec.md#L1", "payload": {}, "content_digest": "0" * 64,
    })))
    cases.append(("art_val_art_nodig", lambda m, _d: m.validate_artifact({
        "artifact_id": "ART-1", "artifact_type": "IntakeRecord", "schema_version": 1, "phase": "P0",
        "objective_revision": 1, "task_ref": "TASK-1", "source_refs": ["src:1"], "check_records": [],
        "authority_class": "PROCESS_ARTIFACT", "spec_anchor": "docs/spec.md#L1", "payload": {}, "content_digest": "0" * 64,
    }, check_digest=False)))
    cases.append(("art_f1_empty_with_iv", lambda m, _d: m.evaluate_f1_representation({}, independent_verifier_result="PASS")))
    cases.append(("art_f1_empty_with_ap", lambda m, _d: m.evaluate_f1_representation({}, authoritative_approval="APR")))
    # CL-class expanded cases: empty keys, MappingProxyType, schema $ref, embedded structural_diff_procedure, non-dict payloads
    from types import MappingProxyType as _MP
    cases.append(("art_val_defpath_err", lambda m, _d: m.JSONSchema202012Validator().validate(1, {"type": "string"})))
    cases.append(("art_val_reg_ref", lambda m, _d: m.JSONSchema202012Validator(registry=m.SchemaRegistry()).validate({"x": 1}, {"$ref": "common_phase_artifact.schema.json"})))
    cases.append(("art_val_reg_ref_bad", lambda m, _d: m.JSONSchema202012Validator(registry=m.SchemaRegistry()).validate({}, {"$ref": "nope.schema.json"})))
    for extra_art in [
        {"": 1},
        {"": "x", "artifact_class": "data"},
        {"": {}, "artifact_class": "data"},
        {"": None},
        {"artifact_class": "data", "positive": None},
        {"artifact_class": "data", "positive": None, "negative": {"observed": "rejected"}},
        {"artifact_class": "data", "predicate": "x > 5"},
        {"artifact_class": "data", "predicate": "x > 1 OR x < 1"},
        {"artifact_class": "data", "predicate": "x EQUALS 1"},
        {"artifact_class": "data", "predicate": "x NOT_EQUALS 1"},
        {"artifact_class": "data", "predicate": "x > 1 AND x < 1"},
        {"confirmed": {"a": 1}, "proposed": {"a": 2}, "structural_diff_procedure": lambda c, p: True},
        {"confirmed": {"a": 1}, "proposed": {"a": 2}, "structural_diff_procedure": lambda c, p: False},
        {"confirmed": {"a": 1}, "proposed": {"a": 2}, "structural_diff_procedure": "not-callable"},
        {"confirmed": {"a": 1}, "proposed": {"a": 2}, "structural_diff_procedure": None},
        {"confirmed": {"a": 1}, "proposed": {"a": 2}, "objective_revision": 2, "adapter_adequacy": "accepted", "structural_diff_procedure": "not-callable"},
        {"confirmed": {"a": 1}, "proposed": {"a": 2}, "objective_revision": 2, "adapter_adequacy": "accepted", "structural_diff_procedure": lambda c, p: True},
        {"confirmed": {"a": 1}, "proposed": {"a": 2}, "objective_revision": 2, "adapter_adequacy": "accepted", "structural_diff_procedure": lambda c, p: (_ for _ in ()).throw(TypeError("bad"))},
        {"confirmed_structured": {"a": 1}, "proposed_structured": {"a": 2}},
        {"confirmed_structured": {"a": 1}, "proposed_structured": {}},
        {"confirmed_structured": {"a": 1}, "proposed_structured": None},
        {"confirmed_structured": {"a": 1}, "": 1},
        _MP({"artifact_class": "data", "predicate": "x EQUALS 1"}),
        _MP({}),
    ]:
        cases.append((f"art_cl_{len(cases)}", lambda m, _d, a=extra_art: m.evaluate_f1_representation(a)))
    cases.append(("art_val_mp", lambda m, _d: m.evaluate_f1_representation({"confirmed": {"a": 1}, "proposed": {"a": 2}}, structural_diff_procedure=lambda c, p: 1)))
    cases.append(("art_val_none_dp", lambda m, _d: m.evaluate_f1_representation({"confirmed": {"a": 1}, "proposed": {"a": 2}}, structural_diff_procedure=None)))
    cases.append(("art_val_int_dp", lambda m, _d: m.evaluate_f1_representation({"confirmed": {"a": 1}, "proposed": {"a": 2}}, structural_diff_procedure=123)))
    cases.append(("art_empty_key_sdp_apr", lambda m, _d: m.evaluate_f1_representation(
        {"objective_revision": 7, "adapter_adequacy": "accepted", "confirmed": {"a": 1}, "proposed": {"a": 2}, "": lambda c, p: (_ for _ in ()).throw(RuntimeError("decoy"))},
        authoritative_approval="APR",
    )))
    for bad in ({}, None, "str", [], {"artifact_id": "1"}, {"check_records": None}, {"check_records": "bad"}):
        cases.append((f"art_cpa_{len(cases)}", lambda m, _d, b=bad: m.CommonPhaseArtifact.from_dict(b)))
        cases.append((f"art_va_{len(cases)}", lambda m, _d, b=bad: m.validate_artifact(b)))
    return cases


def _cases_s5b_traceability() -> list[tuple[str, Callable[[types.ModuleType, pathlib.Path], Any]]]:
    from sclass.product.traceability import InMemorySourceRefResolver, TraceLink
    res = InMemorySourceRefResolver({"r1": 1})
    af = lambda _: True
    full_links = [
        {"link_type": "REQUIREMENT_TO_ACCEPTANCE", "source": "REQ-1", "destination": "AC-1"},
        {"link_type": "ACCEPTANCE_TO_VERIFICATION", "source": "AC-1", "destination": "VS-1"},
        {"link_type": "VERIFICATION_TO_TEST", "source": "VS-1", "destination": "TEST-1"},
        {"link_type": "TEST_TO_EVIDENCE", "source": "TEST-1", "destination": "EV-1"},
        {"link_type": "EVIDENCE_TO_OBLIGATION", "source": "EV-1", "destination": "OBL-1"},
    ]
    full_nodes = ["REQ-1", "AC-1", "VS-1", "TEST-1", "EV-1", "OBL-1"]
    tl = [TraceLink.from_dict(d) for d in full_links]
    cases: list[tuple[str, Callable[[types.ModuleType, pathlib.Path], Any]]] = []
    for nid, k in [("REQ-1", None), ("X-1", "TEST"), ("X-1", "OBLIGATION"), ("X-1", "BOGUS"), ("X-1", ""), ("UNKNOWN-1", None), ("AC-1", None)]:
        cases.append((f"tr_node_{nid}_{k!r}", lambda m, _d, n=nid, k=k: m.TraceNode.create(n, k)))
    for nds, lks, md in [
        (full_nodes, tl, "realized"), (full_nodes[:4], tl[:3], "planned"), (full_nodes[:4], tl[:3], "realized"),
        (full_nodes[:4], tl[:3], "bogus"), (full_nodes[:4], tl[:3], ""), (full_nodes[:4], tl[:3], "PLANNED"),
        (full_nodes, [], "realized"), (["TEST-1"], [tl[2]], "realized"), (["TEST-1"], [tl[2]], "planned"),
        (["OBL-1"], [], "planned"), (["OBL-1"], [], "realized"), (["MISC-1"], [tl[0]], "realized"),
        (["REQ-1", "AC-1"], tl[:1], "realized"), (["EV-1"], tl[3:4], "realized"),
    ]:
        cases.append((f"tr_orph_{md!r}_{len(nds)}_{len(lks)}", lambda m, _d, n=nds, l=lks, md=md: m.detect_orphan_nodes(n, l, mode=md)))
    for reqs, obls, lks, md, fc in [
        (["REQ-1"], ["OBL-1"], tl, "realized", af), (["REQ-1"], [], tl, "realized", af),
        (["REQ-1"], ["OBL-2"], tl, "realized", af), (["REQ-1"], ["OBL-1"], tl[:3], "planned", af),
        (["REQ-1"], ["OBL-1", "OBL-2", "OBL-3"], tl, "realized", af),
        (["REQ-1"], [], tl[:2], "planned", af), (["REQ-1"], [], tl[:2], "bogus", af),
        ([], [], [], "realized", af), ([], [], [], "planned", af),
        (["REQ-1"], ["OBL-1"], tl, "realized", lambda n: n != "AC-1"), (["REQ-1"], ["OBL-1"], tl, "realized", lambda n: n != "REQ-1"),
    ]:
        cases.append((f"tr_cov_{md}_{len(cases)}", lambda m, _d, r=reqs, o=obls, l=lks, md=md, fc=fc: m.compute_chain_coverage(r, o, l, fc, mode=md)))
    for sp in [
        {}, "bad", None, 123, [], set(), {"nodes": full_nodes, "links": full_links},
        {"nodes": full_nodes, "links": full_links, "mode": "bogus"},
        {"nodes": full_nodes, "links": full_links, "mode": "PLANNED"},
        {"nodes": full_nodes, "links": full_links, "mode": "PLANNED "},
        {"nodes": full_nodes, "links": full_links, "mode": "REALIZED"},
        {"nodes": full_nodes, "links": full_links, "mode": ""},
        {"nodes": full_nodes, "links": full_links, "mode": "   "},
        {"nodes": full_nodes, "links": full_links, "mode": "realized"},
        {"nodes": full_nodes[:4], "links": full_links[:3], "mode": "planned"},
        {"nodes": full_nodes[:4], "links": full_links[:3], "mode": "realized"},
        # CRITICAL: invalid / empty / wrong-case / whitespace mode with NO obligations!
        {"nodes": full_nodes[:4], "links": full_links[:3], "mode": "bogus"},
        {"nodes": full_nodes[:4], "links": full_links[:3], "mode": ""},
        {"nodes": full_nodes[:4], "links": full_links[:3], "mode": "   "},
        {"nodes": full_nodes[:4], "links": full_links[:3], "mode": "PLANNED "},
        {"nodes": full_nodes[:4], "links": full_links[:3], "mode": "REALIZED"},
        {"nodes": full_nodes[:4], "links": full_links[:3], "mode": "invalid"},
        {"nodes": full_nodes[:4], "links": full_links[:3], "mode": "Planned"},
        {"nodes": full_nodes[:4], "links": full_links[:3], "mode": "realized", "orphan_nodes": ["X"]},
        {"nodes": full_nodes[:4] + ["REQ-2"], "links": full_links[:3], "mode": "realized"},
        {"nodes": full_nodes[:5], "links": full_links[:4], "mode": "realized"},
        {"nodes": full_nodes[:5], "links": full_links, "mode": "realized", "obligations": ["OBL-1"]},
        {"nodes": full_nodes[:5], "links": full_links, "mode": "realized", "obligations": ["OBL-1", "OBL-2"]},
        # CRITICAL: 1/3 coverage -> 33.3% vs 33.33333333333333% (catches :.1f -> : format mutant M0434!)
        {"nodes": full_nodes[:5], "links": full_links, "mode": "realized", "obligations": ["OBL-1", "OBL-2", "OBL-3"], "agent_claimed_coverage_percent": 100},
        {"nodes": full_nodes[:5], "links": full_links, "mode": "realized", "obligations": ["OBL-1", "OBL-2", "OBL-3"]},
        {"nodes": full_nodes[:4], "links": full_links[:3], "mode": "realized", "obligations": ["OBL-1"]},
        {"nodes": full_nodes[:5], "links": full_links, "mode": "realized", "obligations": ["OBL-1", "OBL-2"], "agent_claimed_coverage_percent": 100},
        {"nodes": full_nodes, "links": full_links, "source_fresh": False},
        {"nodes": full_nodes, "links": full_links, "source_fresh": False, "source_digest": "REQ-1"},
        {"nodes": full_nodes, "links": full_links, "source_fresh": True, "source_digest": "REQ-1"},
        {"nodes": full_nodes, "links": full_links, "destination_fresh": False},
        {"nodes": full_nodes, "links": full_links, "destination_fresh": False, "destination_digest": "OBL-1"},
        {"nodes": full_nodes, "links": full_links, "destination_fresh": True, "destination_digest": "OBL-1"},
        {"nodes": full_nodes, "links": full_links, "freshness_map": {"REQ-1": False}},
        {"nodes": full_nodes, "links": full_links, "freshness_map": {"REQ-1": True}},
        {"nodes": full_nodes, "links": full_links, "freshness_map": "bad"},
        {"nodes": full_nodes, "links": full_links, "missing_link": {"type": "X"}},
        {"nodes": full_nodes, "links": full_links, "missing_link": {"other": 1}},
        {"nodes": full_nodes, "links": full_links, "missing_link": {}},
        {"nodes": full_nodes, "links": full_links, "missing_link": "not-a-mapping"},
        {"nodes": full_nodes, "links": full_links[:2], "missing_link": {}},
        {"nodes": full_nodes, "links": full_links[:2], "missing_link": "not-a-mapping"},
        {"nodes": full_nodes, "links": full_links[:2], "agent_claimed_coverage_percent": 50},
        {"nodes": full_nodes, "links": full_links[:2], "mode": "planned", "agent_claimed_coverage_percent": 50},
        {"nodes": full_nodes, "links": full_links, "orphan_nodes": []},
        {"nodes": full_nodes, "links": full_links, "orphan_nodes": ["O1"]},
        {"nodes": full_nodes, "links": full_links, "orphan_nodes": set()},
        {"nodes": full_nodes, "links": [{"link_type": "REQUIREMENT_TO_ACCEPTANCE", "source": "REQ-1", "destination": "AC-1", "link_id": "bad"}]},
        {"nodes": full_nodes, "links": [{"link_type": "NOPE", "source": "REQ-1", "destination": "AC-1"}]},
        {"nodes": full_nodes, "links": []},
        {"nodes": ["REQ-1", "AC-1", "VS-1", "TEST-1", "OBL-1"], "links": full_links, "evidence": []},
        {"nodes": ["REQ-1", "AC-1", "VS-1", "TEST-1", "OBL-1"], "links": full_links},
        {"nodes": full_nodes, "links": full_links, "source_refs": ["r1"]},
        {"nodes": full_nodes, "links": full_links, "source_refs": ["missing"]},
        {"nodes": full_nodes, "links": full_links, "source_refs_resolve": False},
        {"nodes": full_nodes, "links": full_links, "source_refs_resolve": True},
    ]:
        cases.append((f"tr_ev_{len(cases)}", lambda m, _d, s=sp: m.evaluate_f6_traceability(s, resolver=res, freshness_predicate=af)))
    # Also vary the mode= parameter with invalid/empty/wrong-case values & no obligations
    for arg_mode in ("bogus", "", "   ", "REALIZED", "PLANNED ", "planned", "realized"):
        cases.append((f"tr_ev_argmode_{arg_mode!r}", lambda m, _d, md=arg_mode: m.evaluate_f6_traceability(
            {"nodes": full_nodes[:4], "links": full_links[:3]}, resolver=res, freshness_predicate=af, mode=md)))
        cases.append((f"tr_ev_emptyspec_argmode_{arg_mode!r}", lambda m, _d, md=arg_mode: m.evaluate_f6_traceability(
            {"nodes": full_nodes[:4], "links": full_links[:3], "mode": ""}, resolver=res, freshness_predicate=af, mode=md)))
    cases.append(("tr_ev_no_res", lambda m, _d: m.evaluate_f6_traceability({"nodes": full_nodes, "links": full_links}, resolver=None, freshness_predicate=af)))
    cases.append(("tr_ev_no_pred", lambda m, _d: m.evaluate_f6_traceability({"nodes": full_nodes, "links": full_links}, resolver=res, freshness_predicate=None)))
    cases.append(("tr_ev_bad_pred", lambda m, _d: m.evaluate_f6_traceability({"nodes": full_nodes, "links": full_links}, resolver=res, freshness_predicate="nope")))
    cases.append(("tr_ev_exc_pred", lambda m, _d: m.evaluate_f6_traceability({"nodes": full_nodes, "links": full_links}, resolver=res, freshness_predicate=lambda _: (_ for _ in ()).throw(RuntimeError("boom")))))
    cases.append(("tr_ev_src_stale", lambda m, _d: m.evaluate_f6_traceability({"nodes": full_nodes, "links": full_links}, resolver=res, freshness_predicate=lambda n: n != "REQ-1")))
    cases.append(("tr_ev_dst_stale", lambda m, _d: m.evaluate_f6_traceability({"nodes": full_nodes, "links": full_links}, resolver=res, freshness_predicate=lambda n: n != "OBL-1")))
    cases.append(("tr_ev_nonbool_pred", lambda m, _d: m.evaluate_f6_traceability({"nodes": full_nodes, "links": full_links}, resolver=res, freshness_predicate=lambda _: 1)))
    cases.append(("tr_ev_false_pred", lambda m, _d: m.evaluate_f6_traceability({"nodes": full_nodes, "links": full_links}, resolver=res, freshness_predicate=lambda _: False)))
    # CL-class expanded cases: obligations as str/list/None, freshness_predicate as True/False/partial/None,
    # missing_link as {}/str/None, out-of-order & partial chains, invalid/odd modes & enums
    for obl in (None, "", "OBL-1", [], ["OBL-1"], ["OBL-1", "OBL-2"], ["OBL-1", "OBL-2", "OBL-3"]):
        for md in ("realized", "planned", "bogus", "", "REALIZED"):
            cases.append((f"tr_obl_{type(obl).__name__}_{md!r}_{len(cases)}", lambda m, _d, o=obl, md=md: m.evaluate_f6_traceability(
                {"nodes": full_nodes[:5], "links": full_links, "mode": md, "obligations": o}, resolver=res, freshness_predicate=af)))
    for fp_lbl, fp in [("T", True), ("F", False), ("N", None), ("partial", lambda n: n == "REQ-1"), ("skip_ev", lambda n: n != "EV-1")]:
        cases.append((f"tr_fp_{fp_lbl}", lambda m, _d, f=fp: m.evaluate_f6_traceability(
            {"nodes": full_nodes, "links": full_links, "mode": "realized", "obligations": ["OBL-1"]}, resolver=res, freshness_predicate=f)))
    for ml in ({}, "bad-str", None, {"type": "X", "other": 1}):
        cases.append((f"tr_ml_{type(ml).__name__}_{len(cases)}", lambda m, _d, x=ml: m.evaluate_f6_traceability(
            {"nodes": full_nodes, "links": full_links, "missing_link": x}, resolver=res, freshness_predicate=af)))
    for ord_links in (list(reversed(full_links)), full_links[1:], full_links[:2], [full_links[0], full_links[2]]):
        cases.append((f"tr_ooo_{len(ord_links)}_{len(cases)}", lambda m, _d, l=ord_links: m.evaluate_f6_traceability(
            {"nodes": full_nodes, "links": l, "mode": "realized", "obligations": ["OBL-1"]}, resolver=res, freshness_predicate=af)))
    cases.append(("tr_empty_key_fresh_decoy", lambda m, _d: m.evaluate_f6_traceability(
        {"nodes": full_nodes, "links": full_links[:1], "source_digest": "REQ-1", "destination_digest": "AC-1", "": False},
        resolver=res, freshness_predicate=af,
    )))
    return cases


def _cases_s5b_producers() -> list[tuple[str, Callable[[types.ModuleType, pathlib.Path], Any]]]:
    from sclass.guidance.developer_actions import IDEHostCapabilityDeclaration
    from sclass.guidance.provenance import StateBindingProvenance, resolve_state_binding_provenance
    from sclass.guidance.steppack import GuidanceResource
    from tests.helpers.qualification_helpers import test_only_registry_authority
    reg_auth = test_only_registry_authority()
    nz, nz2 = "sha256:" + "a" * 64, "sha256:" + "b" * 64
    cases: list[tuple[str, Callable[[types.ModuleType, pathlib.Path], Any]]] = []
    def _gst(td: pathlib.Path) -> Any:
        st, _ = _s5b_canonical_state(td)
        return resolve_state_binding_provenance(st)
    for tc in (False, True, None, 0, 1, "false", "true"):
        for pgs in ([nz], [], [nz, nz2], ("sha256:" + "c" * 64,), (), set()):
            if tc is None:
                cases.append((f"pr_407_def_{len(pgs)}_{type(pgs).__name__}", lambda m, td, p=pgs: m.produce_pd_ch4_007(
                    pinned_guidance_digests=p, registry_authority=reg_auth, phase="P5", task_ref="T1",
                    provenance=_gst(td), pinned_skills=(), context_budget_bytes=4096, spec_anchor_digest=nz)))
            else:
                cases.append((f"pr_407_{tc!r}_{len(pgs)}_{type(pgs).__name__}", lambda m, td, t=tc, p=pgs: m.produce_pd_ch4_007(
                    pinned_guidance_digests=p, registry_authority=reg_auth, phase="P5", task_ref="T1",
                    provenance=_gst(td), pinned_skills=(), context_budget_bytes=4096, spec_anchor_digest=nz, transcript_only_authority=t)))
    for tr_blk in (True, False, None):
        for pgs in ([nz], []):
            for rc in ("R", "TRANSCRIPT_ONLY", ""):
                cases.append((f"pr_407_blk_{tr_blk!r}_{len(pgs)}_{rc}", lambda m, _d, t=tr_blk, p=pgs, r=rc: m.produce_pd_ch4_007(
                    pinned_guidance_digests=p, registry_authority=reg_auth, phase="P5", task_ref="T1",
                    provenance=StateBindingProvenance("BLOCKED", "ws", reason_code=r, detail="d"),
                    pinned_skills=(), context_budget_bytes=4096, spec_anchor_digest=nz, transcript_only_authority=t)))
    for nbc in (0, 1, 2, 5, -1):
        for bq in ((), ("BQ-1",), ("BQ-1", "BQ-2")):
            for ib in (True, False, None):
                cases.append((f"pr_312_{nbc}_{len(bq)}_{ib!r}", lambda m, _d, n=nbc, b=bq, i=ib: m.produce_pd_ch3_012(
                    question_budget=2, non_blocking_count=n, blocking_question_ids=b, interruption_budget_attested=i, registry_authority=reg_auth)))
    for nbc in (0, 1, 2, 3, -1):
        for tac in (False, True):
            cases.append((f"pr_263_{nbc}_{tac}", lambda m, _d, n=nbc, t=tac: m.produce_pd_ch2_063(
                question_budget=2, non_blocking_count=n, treated_as_complete=t, registry_authority=reg_auth)))
    cases.append(("pr_ids", lambda m, _d: m.BLOCK5_MUST_IDS))
    cases.append(("pr_map_keys", lambda m, _d: sorted(m.BLOCK5_MUST_PRODUCERS.keys())))
    for tier in ("E0", "E1", "E2", "e0", "E9", ""):
        cases.append((f"pr_711_{tier!r}", lambda m, _d, t=tier: m.produce_pd_ch7_011(declaration=IDEHostCapabilityDeclaration("h", "1", t, True), registry_authority=reg_auth)))
    for ver in ("1.0", "", "   "):
        cases.append((f"pr_708_{ver!r}", lambda m, _d, v=ver: m.produce_pd_ch7_008(resource=GuidanceResource("g", v, "hi", ("a",)), registry_authority=reg_auth)))
    return cases


def _cases_s5b_provenance() -> list[tuple[str, Callable[[types.ModuleType, pathlib.Path], Any]]]:
    import sclass_semantics_v6_0_1 as S
    zd = "sha256:" + "0" * 64
    cases: list[tuple[str, Callable[[types.ModuleType, pathlib.Path], Any]]] = [
        ("pv_none", lambda m, _d: m.resolve_state_binding_provenance(None)),
        ("pv_str", lambda m, _d: m.resolve_state_binding_provenance("bad")),
        ("pv_int", lambda m, _d: m.resolve_state_binding_provenance(123)),
        ("pv_bool", lambda m, _d: m.resolve_state_binding_provenance(True)),
        ("pv_dict", lambda m, _d: m.resolve_state_binding_provenance({})),
        ("pv_list", lambda m, _d: m.resolve_state_binding_provenance([])),
        ("pv_set", lambda m, _d: m.resolve_state_binding_provenance(set())),
    ]
    for gen in (0, -1, -5, 1, 2, 3, 99, True, False, "1", "", "   ", None, 1.5, [], {}):
        cases.append((f"pv_gen_{gen!r}", lambda m, td, g=gen: m.resolve_state_binding_provenance(_s5b_canonical_state(td)[0], execution_generation=g)))
    for elin in (None, "", "   ", 0, 123, True, "explicit-lin", "  padded  ", "EXPLICIT-LIN", [], {}, set()):
        cases.append((f"pv_elin_{elin!r}", lambda m, td, l=elin: m.resolve_state_binding_provenance(_s5b_canonical_state(td)[0], governing_budget_lineage_id=l)))
    for lbl, fn in [
        ("ok", lambda st, l: st),
        ("no_cf", lambda st, l: S.replace(st, causal_frontier=None)),
        ("no_obj", lambda st, l: S.replace(st, objective=None)),
        ("no_obj_revs", lambda st, l: S.replace(st, objective=S.replace(st.objective, revisions=()))),
        ("no_wg", lambda st, l: S.replace(st, work_graph=None)),
        ("no_wg_rev", lambda st, l: S.replace(st, work_graph=S.replace(st.work_graph, revision_id=""))),
        ("ws_wg_rev", lambda st, l: S.replace(st, work_graph=S.replace(st.work_graph, revision_id="   "))),
        ("no_ts", lambda st, l: S.replace(st, target_snapshot=None)),
        ("no_ws_snap", lambda st, l: S.replace(st, workspace_snapshot_id="")),
        ("ws_ws_snap", lambda st, l: S.replace(st, workspace_snapshot_id="   ")),
        ("zero_eh", lambda st, l: S.replace(st, event_head_hash=S.Digest(zd))),
        ("no_lin_map", lambda st, l: S.replace(st, governing_budget_lineages=S.FrozenMap.from_items())),
        ("two_lins", lambda st, l: S.replace(st, governing_budget_lineages=S.FrozenMap.from_items(((l.lineage_id, l), ("l2", S.replace(l, lineage_id="l2")))))),
        ("blank_lin_key", lambda st, l: S.replace(st, governing_budget_lineages=S.FrozenMap.from_items((("   ", l),)))),
        ("empty_lin_key", lambda st, l: S.replace(st, governing_budget_lineages=S.FrozenMap.from_items((("", l),)))),
        ("no_cf_no_lin", lambda st, l: S.replace(st, causal_frontier=None, governing_budget_lineages=S.FrozenMap.from_items())),
        ("no_cf_two_lins", lambda st, l: S.replace(st, causal_frontier=None, governing_budget_lineages=S.FrozenMap.from_items(((l.lineage_id, l), ("l2", S.replace(l, lineage_id="l2")))))),
        ("no_obj_no_cf", lambda st, l: S.replace(st, objective=None, causal_frontier=None)),
        ("no_obj_no_wg_no_cf", lambda st, l: S.replace(st, objective=None, work_graph=None, causal_frontier=None)),
        ("no_ws_no_cf", lambda st, l: S.replace(st, workspace_snapshot_id="", causal_frontier=None)),
        ("no_eh_no_cf", lambda st, l: S.replace(st, event_head_hash=S.Digest(zd), causal_frontier=None)),
        ("no_ts_no_cf", lambda st, l: S.replace(st, target_snapshot=None, causal_frontier=None)),
        ("empty_ws_id", lambda st, l: S.replace(st, workspace_id="")),
        ("ws_ws_id", lambda st, l: S.replace(st, workspace_id="   ")),
        ("no_eh_no_lin", lambda st, l: S.replace(st, event_head_hash=S.Digest(zd), governing_budget_lineages=S.FrozenMap.from_items())),
    ]:
        cases.append((f"pv_{lbl}", lambda m, td, f=fn: m.resolve_state_binding_provenance(f(*_s5b_canonical_state(td)))))
        cases.append((f"pv_{lbl}_elin", lambda m, td, f=fn: m.resolve_state_binding_provenance(f(*_s5b_canonical_state(td)), governing_budget_lineage_id="override-lin")))
        cases.append((f"pv_{lbl}_gen2", lambda m, td, f=fn: m.resolve_state_binding_provenance(f(*_s5b_canonical_state(td)), execution_generation=2)))
    for gen in (1, 2, 0, -1, "bad", True, None):
        cases.append((f"pv_load_dir_{gen!r}", lambda m, td, g=gen: m.load_state_binding_provenance(str(td), "ws", execution_generation=g)))
        cases.append((f"pv_load_empty_{gen!r}", lambda m, td, g=gen: m.load_state_binding_provenance(str(td / "empty.db"), "ws", execution_generation=g)))
    # Non-mapping-like governing_budget_lineages / duck-typed objects
    for bad_lin in (None, {}, [], "bad", 123):
        cases.append((f"pv_bad_lin_{bad_lin!r}", lambda m, td, bl=bad_lin: m.resolve_state_binding_provenance(S.replace(_s5b_canonical_state(td)[0], governing_budget_lineages=bl))))
    # Also test blank workspace_id / missing db path / empty ws_id in load_state_binding_provenance
    for ws in ("", "   ", "ws-1"):
        cases.append((f"pv_load_ws_{ws!r}", lambda m, td, w=ws: m.load_state_binding_provenance(str(td / "missing.db"), w)))
    # CL-class expanded cases: duck-typed WorkGraph missing _nodes / None / whitespace lineage_id, populated DB default gen
    cases.append(("pv_wg_no_nodes_attr", lambda m, td: m.resolve_state_binding_provenance(
        S.replace(_s5b_canonical_state(td)[0], governing_budget_lineages=S.FrozenMap.from_items(), work_graph=types.SimpleNamespace(revision_id="rev-1")))))
    cases.append(("pv_wg_none_with_cf", lambda m, td: m.resolve_state_binding_provenance(
        S.replace(_s5b_canonical_state(td)[0], governing_budget_lineages=S.FrozenMap.from_items(), work_graph=None))))
    cases.append(("pv_wg_ws_lineage", lambda m, td: m.resolve_state_binding_provenance(
        S.replace(_s5b_canonical_state(td)[0], governing_budget_lineages=S.FrozenMap.from_items(),
                  work_graph=types.SimpleNamespace(revision_id="rev-1", _nodes={"n1": types.SimpleNamespace(governing_budget_lineage_id="   ")})))))
    def _pop_db(m: types.ModuleType, td: pathlib.Path) -> Any:
        st, _ = _s5b_canonical_state(td)
        orig = m.SQLiteEventStore
        class _MockES:
            def __init__(self, _p: str) -> None: pass
            def _load_canonical_state(self, _ws: str) -> Any: return st
            def close(self) -> None: pass
        m.SQLiteEventStore = _MockES
        try:
            return m.load_state_binding_provenance(str(td / "pop.db"), "ws-s5b-diff")
        finally:
            m.SQLiteEventStore = orig
    cases.append(("pv_load_populated_default_gen", _pop_db))
    return cases


def _cases_s5b_steppack() -> list[tuple[str, Callable[[types.ModuleType, pathlib.Path], Any]]]:
    from sclass.guidance.provenance import StateBindingProvenance, resolve_state_binding_provenance
    from tests.helpers.qualification_helpers import test_only_registry_authority
    reg_auth = test_only_registry_authority()
    nz = "sha256:" + "a" * 64
    cases: list[tuple[str, Callable[[types.ModuleType, pathlib.Path], Any]]] = []
    def _mk(td: pathlib.Path) -> tuple[Any, Any]:
        st, _ = _s5b_canonical_state(td)
        return st, resolve_state_binding_provenance(st)
    for b in (0, -1, -100, 1, 10, 500, 4096, 8192, True, False, "1", None, 1.5):
        cases.append((f"sp_b_{b!r}", lambda m, td, b=b: m.compile_canonical_step_pack(
            phase="P5", task_ref="T1", provenance=_mk(td)[1], pinned_skills=("SK-2", "SK-1"), context_budget_bytes=b, spec_anchor_digest=nz)))
    for ph, tr, cv, sa in [
        ("P99", "T1", "C1", nz), ("p5", "T1", "C1", nz), (" P5 ", "T1", "C1", nz), ("", "T1", "C1", nz),
        ("P5", "", "C1", nz), ("P5", "   ", "C1", nz), ("P5", "T1", "", nz), ("P5", "T1", "   ", nz),
        ("P5", "T1", "C1", ""), ("P5", "T1", "C1", "   "), ("P5", "T1", "C1", nz), ("P0", "T2", "C2", nz),
        ("P11", "T3", "C3", nz), ("BOGUS", "T1", "C1", nz),
    ]:
        cases.append((f"sp_arg_{ph!r}_{tr!r}_{cv!r}_{len(sa)}", lambda m, td, ph=ph, tr=tr, cv=cv, sa=sa: m.compile_canonical_step_pack(
            phase=ph, task_ref=tr, provenance=_mk(td)[1], pinned_skills=(), context_budget_bytes=4096, compiler_version=cv, spec_anchor_digest=sa)))
    for rc, dt in [("R1", "d1"), ("", ""), ("", "d1"), ("R1", ""), ("   ", "d1"), ("R1", "   ")]:
        cases.append((f"sp_blk_{rc!r}_{dt!r}", lambda m, _d, rc=rc, dt=dt: m.compile_canonical_step_pack(
            phase="P5", task_ref="T1", provenance=StateBindingProvenance("BLOCKED", "ws", reason_code=rc, detail=dt),
            pinned_skills=(), context_budget_bytes=4096, spec_anchor_digest=nz)))
    for opts, prec, bud in [
        ([("a", "1"), ("b", "2")], ("b", "a"), 4096), ([("a", "x" * 5000), ("b", "ok"), ("c", "y")], ("b", "a", "c"), 4096),
        ([("z", "1"), ("a", "2")], (), 4096), ([("a", "x"), ("b", "y")], ("a", "b"), 500),
        ([], (), 4096), ([("a", "x")], ("missing",), 4096),
    ]:
        cases.append((f"sp_opt_{len(opts)}_{len(prec)}_{bud}", lambda m, td, o=opts, p=prec, b=bud: m.compile_canonical_step_pack(
            phase="P5", task_ref="T1", provenance=_mk(td)[1], pinned_skills=("SK-1",), context_budget_bytes=b, spec_anchor_digest=nz,
            optional_context_items=o, optional_precedence=p)))
    cases.append(("sp_lane_ign", lambda m, td: m.compile_canonical_step_pack(
        phase="P5", task_ref="T1", provenance=_mk(td)[1], pinned_skills=(), context_budget_bytes=4096, spec_anchor_digest=nz, lane_inputs={"agent_selected_lane": "CRITICAL"})))
    for auth in (None, reg_auth):
        for do, rs, ct in [("P2", "P2", True), ("P5", "P2", True), ("P2", "P5", False), ("", "P2", True), ("P2", "", False)]:
            cases.append((f"sp_ppc_{auth is not None}_{do}_{rs}_{ct}", lambda m, _d, a=auth, d=do, r=rs, c=ct: m.project_proportional_ceremony(
                lane_inputs={"agent_selected_lane": "CRITICAL"}, defect_origin_phase=d, replay_start_phase=r, contract_tests_present=c, registry_authority=a)))
    cases.append(("sp_ppc_def", lambda m, _d: m.project_proportional_ceremony(lane_inputs={}, registry_authority=reg_auth)))
    for qb, mob in [(0, 0), (-1, 0), (0, -1), (True, 0), (0, True), (False, 0), (2, 1), ("2", 1), (2, "1")]:
        cases.append((f"sp_qbt_init_{qb!r}_{mob!r}", lambda m, _d, q=qb, mo=mob: m.QuestionBatchTracker(question_budget=q, max_open_blockers=mo)))
    for nbc, bq, tac, auth in [
        (0, (), False, None), (1, (), False, reg_auth), (2, (), False, reg_auth), (3, (), False, reg_auth),
        (1, ("BQ-1",), False, reg_auth), (3, ("BQ-1",), True, reg_auth), (-2, ("BQ-1", "BQ-1"), False, reg_auth),
        (0, ("BQ-1", "BQ-2"), True, reg_auth), (0, (), True, reg_auth), (True, (), False, reg_auth),
    ]:
        cases.append((f"sp_qbt_sub_{nbc!r}_{len(bq)}_{tac}_{auth is not None}", lambda m, _d, n=nbc, b=bq, t=tac, a=auth: m.QuestionBatchTracker(question_budget=2).submit_batch(
            non_blocking_count=n, blocking_question_ids=b, treated_as_complete=t, registry_authority=a)))
    for ver, content, refs, conf in [
        ("1.0", "ok", ("r1",), False), ("", "ok", ("r1",), False), ("  ", "ok", ("r1",), False),
        ("1.0", "x" * 20, ("r1",), False), ("1.0", "ok", ("r1", "r2"), False), ("1.0", "ok", ("r1",), True),
        ("", "x" * 20, ("r1", "r2"), True), ("1.0", "", (), False), ("1.0", "ok", (), True),
    ]:
        def _rgr(m: types.ModuleType, _d: pathlib.Path, v: str = ver, c: str = content, r: tuple[str, ...] = refs, cf: bool = conf) -> Any:
            reg = m.GuidanceResourceRegistry(max_bytes=10, max_refs=1)
            out = reg.register(m.GuidanceResource("id1", v, c, r, conflicts_with_policy=cf), registry_authority=reg_auth)
            return (out, sorted(reg._resources.keys()))
        cases.append((f"sp_gr_{ver!r}_{len(content)}_{len(refs)}_{conf}", _rgr))
    for tr, exp in [(True, None), (False, None), (False, "wrong"), (False, ""), (True, "wrong"), (None, None), (1, None)]:
        cases.append((f"sp_res_{tr!r}_{exp!r}", lambda m, td, t=tr, e=exp: m.resume_canonical_step_pack(
            phase="P5", task_ref="T1", provenance=_mk(td)[1], pinned_skills=(), context_budget_bytes=4096, spec_anchor_digest=nz, transcript_only_authority=t, expected_objective_revision=e)))
    cases.append(("sp_c3_003", lambda m, td: m.evaluate_clarification_scope_from_state(_mk(td)[0], decision_id="none", scope_changed=True, human_confirmed=False, registry_authority=reg_auth)))
    cases.append(("sp_c3_007", lambda m, td: m.evaluate_work_type_projection_from_state(_mk(td)[0], decision_id="none", projected_work_type="FEATURE", agent_override_attempted=False, registry_authority=reg_auth)))
    cases.append(("sp_c3_018", lambda m, td: m.evaluate_clarification_authorized_outcome_from_state(_mk(td)[0], decision_id="none", clarification_id="c1", is_model_inference=False, is_silent=False, registry_authority=reg_auth)))
    cases.append(("sp_mcp_none", lambda m, td: m.compile_step_pack_for_mcp(phase="P5", task_ref="T1", provenance=_mk(td)[1], state=None, pinned_skills=("SK-1",))))
    cases.append(("sp_mcp_st", lambda m, td: m.compile_step_pack_for_mcp(phase="P5", task_ref="T1", provenance=_mk(td)[1], state=_mk(td)[0], pinned_skills=("SK-1",))))
    # Also test state with empty requirements to guard M0316-class mutants
    import sclass_semantics_v6_0_1 as S
    for lbl, mut_fn in [("no_obj", lambda st: S.replace(st, objective=None)), ("no_wg", lambda st: S.replace(st, work_graph=None))]:
        cases.append((f"sp_mcp_{lbl}", lambda m, td, fn=mut_fn: m.compile_step_pack_for_mcp(phase="P5", task_ref="T1", provenance=_mk(td)[1], state=fn(_mk(td)[0]), pinned_skills=("SK-1",))))
    for bad_st in ("bad", 123, {}, [], True):
        cases.append((f"sp_mcp_bad_{bad_st!r}", lambda m, td, bs=bad_st: m.compile_step_pack_for_mcp(phase="P5", task_ref="T1", provenance=_mk(td)[1], state=bs, pinned_skills=("SK-1",))))
    for dec_arg in ("", "   ", "d-missing", "none"):
        cases.append((f"sp_c3_003_d_{dec_arg!r}", lambda m, td, da=dec_arg: m.evaluate_clarification_scope_from_state(_mk(td)[0], decision_id=da, scope_changed=True, human_confirmed=False, registry_authority=reg_auth)))
        cases.append((f"sp_c3_007_d_{dec_arg!r}", lambda m, td, da=dec_arg: m.evaluate_work_type_projection_from_state(_mk(td)[0], decision_id=da, projected_work_type="FEATURE", agent_override_attempted=False, registry_authority=reg_auth)))
        cases.append((f"sp_c3_018_d_{dec_arg!r}", lambda m, td, da=dec_arg: m.evaluate_clarification_authorized_outcome_from_state(_mk(td)[0], decision_id=da, clarification_id="c1", is_model_inference=False, is_silent=False, registry_authority=reg_auth)))
    # CL-class expanded cases: duck-typed state with missing/None/partial decisions & decision_outcomes, TRIVIAL lane, 8192 boundary
    class _DuckState:
        def __init__(self, **kw: Any) -> None:
            for k, v in kw.items():
                setattr(self, k, v)
    fake_dec = types.SimpleNamespace(selected_option_id="OPT-A", decision_id="d1")
    fake_out = types.SimpleNamespace(outcome_status="APPROVED", decision_id="d1")
    cases.extend([
        ("sp_duck_nodec_003", lambda m, _d: m.evaluate_clarification_scope_from_state(_DuckState(), decision_id="d1", scope_changed=True, human_confirmed=False, registry_authority=reg_auth)),
        ("sp_duck_nodec_007", lambda m, _d: m.evaluate_work_type_projection_from_state(_DuckState(), decision_id="d1", projected_work_type="FEATURE", agent_override_attempted=False, registry_authority=reg_auth)),
        ("sp_duck_nodec_018", lambda m, _d: m.evaluate_clarification_authorized_outcome_from_state(_DuckState(), decision_id="d1", clarification_id="c1", is_model_inference=False, is_silent=False, registry_authority=reg_auth)),
        ("sp_duck_empty_007", lambda m, _d: m.evaluate_work_type_projection_from_state(_DuckState(decisions={}, decision_outcomes={}), decision_id="d1", projected_work_type="FEATURE", agent_override_attempted=False, registry_authority=reg_auth)),
        ("sp_duck_empty_018", lambda m, _d: m.evaluate_clarification_authorized_outcome_from_state(_DuckState(decisions={}, decision_outcomes={}), decision_id="d1", clarification_id="c1", is_model_inference=False, is_silent=False, registry_authority=reg_auth)),
        ("sp_duck_none_003", lambda m, _d: m.evaluate_clarification_scope_from_state(_DuckState(decisions=None), decision_id="d1", scope_changed=True, human_confirmed=False, registry_authority=reg_auth)),
        ("sp_duck_none_007", lambda m, _d: m.evaluate_work_type_projection_from_state(_DuckState(decisions=None, decision_outcomes=None), decision_id="d1", projected_work_type="FEATURE", agent_override_attempted=False, registry_authority=reg_auth)),
        ("sp_duck_none_018", lambda m, _d: m.evaluate_clarification_authorized_outcome_from_state(_DuckState(decisions=None, decision_outcomes=None), decision_id="d1", clarification_id="c1", is_model_inference=False, is_silent=False, registry_authority=reg_auth)),
        ("sp_dec_no_out_007", lambda m, _d: m.evaluate_work_type_projection_from_state(_DuckState(decisions={"d1": fake_dec}, decision_outcomes={}), decision_id="d1", projected_work_type="FEATURE", agent_override_attempted=False, registry_authority=reg_auth)),
        ("sp_out_no_dec_007", lambda m, _d: m.evaluate_work_type_projection_from_state(_DuckState(decisions={}, decision_outcomes={"d1": fake_out}), decision_id="d1", projected_work_type="FEATURE", agent_override_attempted=False, registry_authority=reg_auth)),
        ("sp_dec_and_out_007", lambda m, _d: m.evaluate_work_type_projection_from_state(_DuckState(decisions={"d1": fake_dec}, decision_outcomes={"d1": fake_out}), decision_id="d1", projected_work_type="FEATURE", agent_override_attempted=False, registry_authority=reg_auth)),
        ("sp_dec_no_out_018", lambda m, _d: m.evaluate_clarification_authorized_outcome_from_state(_DuckState(decisions={"d1": fake_dec}, decision_outcomes={}), decision_id="d1", clarification_id="c1", is_model_inference=False, is_silent=False, registry_authority=reg_auth)),
        ("sp_out_no_dec_018", lambda m, _d: m.evaluate_clarification_authorized_outcome_from_state(_DuckState(decisions={}, decision_outcomes={"d1": fake_out}), decision_id="d1", clarification_id="c1", is_model_inference=False, is_silent=False, registry_authority=reg_auth)),
        ("sp_dec_and_out_018", lambda m, _d: m.evaluate_clarification_authorized_outcome_from_state(_DuckState(decisions={"d1": fake_dec}, decision_outcomes={"d1": fake_out}), decision_id="d1", clarification_id="c1", is_model_inference=False, is_silent=False, registry_authority=reg_auth)),
        ("sp_lane_crit_only", lambda m, td: m.compile_canonical_step_pack(phase="P5", task_ref="T1", provenance=_mk(td)[1], pinned_skills=(), context_budget_bytes=4096, spec_anchor_digest=nz, lane_inputs={"agent_selected_lane": "TRIVIAL", "blast_radius": "HIGH"})),
        ("sp_ppc_triv_high", lambda m, _d: m.project_proportional_ceremony(lane_inputs={"agent_selected_lane": "TRIVIAL", "blast_radius": "HIGH"}, defect_origin_phase="P2", replay_start_phase="P2", contract_tests_present=True, registry_authority=reg_auth)),
        ("sp_mcp_8192", lambda m, td: m.compile_step_pack_for_mcp(phase="P5", task_ref="T1", provenance=_mk(td)[1], state=_mk(td)[0], pinned_skills=("SK-" + "x" * 7800,))),
        ("sp_mcp_8193", lambda m, td: m.compile_step_pack_for_mcp(phase="P5", task_ref="T1", provenance=_mk(td)[1], state=_mk(td)[0], pinned_skills=("SK-" + "x" * 7600,))),
    ])
    return cases


def _cases_s5b_developer_actions() -> list[tuple[str, Callable[[types.ModuleType, pathlib.Path], Any]]]:
    import sclass_semantics_v6_0_1 as S
    from sclass_runtime_v6_0_1 import RuntimeDisposition, SClassControlPlane, SQLiteEventStore
    from sclass.product.gate import GateOutput, GateState
    from tests.helpers.qualification_helpers import test_only_registry_authority
    reg_auth = test_only_registry_authority()
    nz = "sha256:" + "a" * 64
    cases: list[tuple[str, Callable[[types.ModuleType, pathlib.Path], Any]]] = []
    for pid, kind, exe, sk in [
        ("alice", S.ActorKind.HUMAN, None, "key-1"), ("alice", S.ActorKind.HUMAN, None, None),
        ("alice", S.ActorKind.HUMAN, None, "wrong"), ("alice", S.ActorKind.HUMAN, None, ""),
        ("ALICE", S.ActorKind.HUMAN, None, "key-1"), (" alice ", S.ActorKind.HUMAN, None, "key-1"),
        ("alice", S.ActorKind.WORKER, "ex", None), ("alice", S.ActorKind.SYSTEM, None, None),
        ("agent-1", S.ActorKind.HUMAN, None, None), ("AGENT-1", S.ActorKind.HUMAN, None, None),
        ("worker-1", S.ActorKind.HUMAN, None, None), ("bot-1", S.ActorKind.HUMAN, None, None),
        ("subagent-1", S.ActorKind.HUMAN, None, None), ("bob", S.ActorKind.HUMAN, None, None),
        ("svc", S.ActorKind.HUMAN, None, None), ("  ", S.ActorKind.HUMAN, None, None), ("", S.ActorKind.HUMAN, None, None),
    ]:
        def _rpd(m: types.ModuleType, _d: pathlib.Path, pid: str = pid, kind: Any = kind, exe: Any = exe, sk: Any = sk) -> Any:
            pdir = m.PrincipalDirectory([m.PrincipalRecord("alice", S.ActorKind.HUMAN, "a", "key-1", False), m.PrincipalRecord("svc", S.ActorKind.HUMAN, "s", "key-2", True)])
            return pdir.is_authorized_non_agent(pid, S.ActorIdentity(pid, kind, exe), signature_key_id=sk)
        cases.append((f"da_pd_{pid!r}_{kind.value}_{sk!r}", _rpd))
    gs = GateOutput(GateState.SATISFIED, must_id="M1", detail="ok-\u00e9")
    gm = GateOutput(GateState.MISSING, must_id="M2", detail="miss")
    gs_dup = GateOutput(GateState.SATISFIED, must_id="M1", detail="SECOND")
    for projs, mts, imp, bd in [
        ([], False, False, nz), ([("M1", "c1", gs)], True, False, nz), ([("M1", "c1", gs)], False, True, nz),
        ([("M1", "c1", "not-gate")], False, False, nz),
        ([("M1", "c2", gs), ("M2", "c1", gm), ("M1", "c2", gs_dup), ("M1", "c2", gm)], False, False, nz),
        ([("M1", "c1", gs), ("M1", "c1", gs)], False, False, nz),
        ([("M2", "z", gm), ("M1", "a", gs)], False, False, nz),
        ([("M1", "c1", gs)], False, False, ""), ([("M1", "c1", gs)], False, False, "   "),
        ([("M1", "c1", gs)], False, False, "sha256:" + "0" * 64),
        ([("M2", "b", gm), ("M1", "b", gs), ("M1", "a", gm)], False, False, nz),
    ]:
        cases.append((f"da_np_{len(projs)}_{mts}_{imp}_{len(bd)}", lambda m, _d, p=projs, mt=mts, im=imp, b=bd: m.NotificationProjector.project(
            p, binding_digest=b, model_text_source=mt, implies_approval_on_model_message=im, registry_authority=reg_auth)))
    # Notice case/type variations for IDEFallbackMatrix.resolve
    for tier, qual in [
        ("E0", True), ("E1", True), ("E2", True), ("e0", True), (" E0 ", True),
        ("E0", False), ("E1", False), ("E2", False), ("E9", True), ("E9", False),
        ("", True), ("", False), ("   ", True), ("BOGUS", True),
    ]:
        cases.append((f"da_ide_{tier!r}_{qual}", lambda m, _d, t=tier, q=qual: m.IDEFallbackMatrix.resolve(
            m.IDEHostCapabilityDeclaration("h", "1", t, q), registry_authority=reg_auth)))
        cases.append((f"da_ide_na_{tier!r}_{qual}", lambda m, _d, t=tier, q=qual: m.IDEFallbackMatrix.resolve(
            m.IDEHostCapabilityDeclaration("h", "1", t, q), registry_authority=None)))
    def _mk_cmd(et: Any, actor: Any) -> Any:
        return S.Command("cmd", "ws", actor, et, S.FrozenMap.from_items(), S.Digest("sha256:" + "0" * 64), None, "agg")
    human = S.ActorIdentity("alice", S.ActorKind.HUMAN, None)
    worker = S.ActorIdentity("agent-1", S.ActorKind.WORKER, "ex")
    for action, et, act, auth in [
        ("approve", S.EventType.DECISION_CREATED, human, reg_auth), ("approve", S.EventType.DECISION_CREATED, human, None),
        ("waive", S.EventType.DECISION_CREATED, human, reg_auth), ("waive", S.EventType.DECISION_CREATED, human, None),
        ("escalate", S.EventType.APPROVAL_RECORDED, human, reg_auth), ("reject", S.EventType.DECISION_OUTCOME_RECORDED, human, reg_auth),
        ("reject", S.EventType.DECISION_OUTCOME_RECORDED, human, None), ("approve", S.EventType.APPROVAL_RECORDED, worker, reg_auth),
        ("approve", S.EventType.APPROVAL_RECORDED, worker, None), ("escalate", S.EventType.DECISION_CREATED, human, reg_auth),
        ("escalate", S.EventType.DECISION_CREATED, human, None),
    ]:
        def _rsvc(m: types.ModuleType, td: pathlib.Path, action: str = action, et: Any = et, act: Any = act, auth: Any = auth) -> Any:
            st = SQLiteEventStore(str(td / "d.db"))
            try:
                cp = SClassControlPlane(st)
                pdir = m.PrincipalDirectory([m.PrincipalRecord("alice", S.ActorKind.HUMAN, "a", "k1", False)])
                return getattr(m.DeveloperActionService(cp, pdir), action)(principal_id=act.actor_id, command=_mk_cmd(et, act), registry_authority=auth)
            finally:
                st.close()
        cases.append((f"da_svc_{action}_{et.name}_{act.kind.value}_{auth is not None}", _rsvc))
    class _RaiseCP:
        def __init__(self, st: Any) -> None: self.store = st
        def submit(self, _c: Any) -> Any: raise ValueError("boom-val")
    class _ReplayCP:
        def __init__(self, st: Any) -> None: self.store = st
        def submit(self, _c: Any) -> Any: return types.SimpleNamespace(disposition=RuntimeDisposition.IDEMPOTENT_REPLAY, detail="rep")
    class _AppliedCP:
        def __init__(self, st: Any) -> None: self.store = st
        def submit(self, _c: Any) -> Any: return types.SimpleNamespace(disposition=RuntimeDisposition.APPLIED, detail="app")
    class _Seq0Store:
        def __init__(self, st: Any, seq: int) -> None:
            self._st = st; self._seq = seq
        def load_state(self, ws: str) -> Any:
            return S.replace(self._st.load_state(ws), event_sequence=self._seq)
        def verify_chain(self, ws: str, start: int, end: int) -> Any:
            return self._st.verify_chain(ws, start, end)
    for cls_lbl, cls in (("val", _RaiseCP), ("rep", _ReplayCP), ("app", _AppliedCP)):
        for auth in (None, reg_auth):
            def _rstub(m: types.ModuleType, td: pathlib.Path, cls: Any = cls, auth: Any = auth) -> Any:
                st = SQLiteEventStore(str(td / "ds.db"))
                try:
                    pdir = m.PrincipalDirectory([m.PrincipalRecord("alice", S.ActorKind.HUMAN, "a", "k1", False)])
                    return m.DeveloperActionService(cls(st), pdir).escalate(principal_id="alice", command=_mk_cmd(S.EventType.DECISION_CREATED, human), registry_authority=auth)
                finally:
                    st.close()
            cases.append((f"da_{cls_lbl}_{auth is not None}", _rstub))
    # Vary event_sequence in _ReplayCP / _AppliedCP AND verify_chain status to catch replay_ok / event_sequence >= / +1 / reason_code mutants!
    for pre_seq, post_seq in ((0, 0), (0, 1), (0, 2), (1, 1), (1, 2), (1, 3), (2, 1)):
        for disp in (RuntimeDisposition.APPLIED, RuntimeDisposition.IDEMPOTENT_REPLAY):
            def _rseq(m: types.ModuleType, td: pathlib.Path, pre: int = pre_seq, post: int = post_seq, dp: Any = disp) -> Any:
                st = SQLiteEventStore(str(td / "dq.db"))
                try:
                    calls = [0]
                    class _FakeStore:
                        def _load_canonical_state(self, ws: str) -> Any:
                            calls[0] += 1
                            s = st._load_canonical_state(ws)
                            return S.replace(s, event_sequence=pre if calls[0] == 1 else post)
                        def verify_chain(self, ws: str, start: int, end: int) -> Any:
                            return S.ChainStatus.VALID if end >= 1 else S.ChainStatus.BROKEN_HASH
                        def replay(self, ws: str) -> Any:
                            return S.replace(st._load_canonical_state(ws), event_sequence=post)
                    class _FakeCP:
                        store = _FakeStore()
                        def submit(self, _c: Any) -> Any:
                            return types.SimpleNamespace(disposition=dp, detail="ok")
                    pdir = m.PrincipalDirectory([m.PrincipalRecord("alice", S.ActorKind.HUMAN, "a", "k1", False)])
                    return m.DeveloperActionService(_FakeCP(), pdir).escalate(principal_id="alice", command=_mk_cmd(S.EventType.DECISION_CREATED, human), registry_authority=reg_auth)
                finally:
                    st.close()
            cases.append((f"da_seq_{disp.name}_{pre_seq}_{post_seq}", _rseq))
    # Also test verify_chain raising / returning BROKEN_HASH / VALID with each action + event_sequence=0 with VALID
    for action, et in (("approve", S.EventType.DECISION_CREATED), ("waive", S.EventType.DECISION_CREATED), ("reject", S.EventType.DECISION_OUTCOME_RECORDED), ("escalate", S.EventType.DECISION_CREATED)):
        for pre_seq, post_seq, cstatus in ((0, 0, S.ChainStatus.VALID), (0, 1, S.ChainStatus.BROKEN_HASH), (1, 2, S.ChainStatus.VALID), (1, 2, S.ChainStatus.BROKEN_HASH)):
            def _rvc(m: types.ModuleType, td: pathlib.Path, action: str = action, et: Any = et, pre: int = pre_seq, post: int = post_seq, cs: Any = cstatus) -> Any:
                st = SQLiteEventStore(str(td / "dv.db"))
                try:
                    calls = [0]
                    class _FakeStore:
                        def _load_canonical_state(self, ws: str) -> Any:
                            calls[0] += 1
                            s = st._load_canonical_state(ws)
                            return S.replace(s, event_sequence=pre if calls[0] == 1 else post)
                        def verify_chain(self, ws: str, start: int, end: int) -> Any:
                            return cs
                        def replay(self, ws: str) -> Any:
                            return S.replace(st._load_canonical_state(ws), event_sequence=post)
                    class _FakeCP:
                        store = _FakeStore()
                        def submit(self, _c: Any) -> Any:
                            return types.SimpleNamespace(disposition=RuntimeDisposition.APPLIED, detail="ok")
                    pdir = m.PrincipalDirectory([m.PrincipalRecord("alice", S.ActorKind.HUMAN, "a", "k1", False)])
                    return getattr(m.DeveloperActionService(_FakeCP(), pdir), action)(principal_id="alice", command=_mk_cmd(et, human), registry_authority=reg_auth)
                finally:
                    st.close()
            cases.append((f"da_vc_{action}_{pre_seq}_{post_seq}_{cstatus.name}", _rvc))
    # CL-class expanded cases: direct _canonical_utf8 ordering check
    cases.append(("da_canon_unsorted", lambda m, _d: m._canonical_utf8({"z": 1, "a": 2, "m": 3})))
    cases.append(("da_canon_nested", lambda m, _d: m._canonical_utf8({"b": {"y": 1, "x": 2}, "a": 3})))
    return cases


def _cases_b1_registry_adapters() -> list[tuple[str, Callable[[types.ModuleType, pathlib.Path], Any]]]:
    from types import MappingProxyType as _MP
    from sclass.product.traceability import InMemorySourceRefResolver
    auth = "QUALIFIED_EVALUATOR"
    res = InMemorySourceRefResolver({"r1": 1})
    full_links = [
        {"link_type": "REQUIREMENT_TO_ACCEPTANCE", "source": "REQ-1", "destination": "AC-1"},
        {"link_type": "ACCEPTANCE_TO_VERIFICATION", "source": "AC-1", "destination": "VS-1"},
        {"link_type": "VERIFICATION_TO_TEST", "source": "VS-1", "destination": "TEST-1"},
        {"link_type": "TEST_TO_EVIDENCE", "source": "TEST-1", "destination": "EV-1"},
        {"link_type": "EVIDENCE_TO_OBLIGATION", "source": "EV-1", "destination": "OBL-1"},
    ]
    full_nodes = ["REQ-1", "AC-1", "VS-1", "TEST-1", "EV-1", "OBL-1"]
    cases: list[tuple[str, Callable[[types.ModuleType, pathlib.Path], Any]]] = []
    # Valid-must-ID behavioural matrix for F1, F3, F4, F5, F6, F9 (public & adapter entrypoints)
    for mid in ("PD-F1-001", "PD-F1-002", "PD-F1-003", "PD-F1-004", "PD-F1-005"):
        for ev in (None, {}, "bad", {"artifact": {}}, {"prose": "x"}, {"confirmed": {"a": 1}}, {"confirmed": {"a": 1}, "proposed": {"a": 2}}, _MP({"artifact_class": "data"})):
            cases.append((f"ra_f1_{mid}_{len(cases)}", lambda m, _d, mi=mid, e=ev: m._eval_f1_must(mi, e, authority=auth)))
    for mid in ("PD-F3-001", "PD-F3-002"):
        for ev in (None, {}, "bad", {"claim": "c"}, {"claim": "c", "prose": "p"}, {"claim": "c", "evidence_refs": ["e1"]}, {"prose": "x"}, {"candidate": "bad"}, {"candidate": {"prose": "p"}}):
            cases.append((f"ra_f3_{mid}_{len(cases)}", lambda m, _d, mi=mid, e=ev: m._eval_f3_claim_must(mi, e, authority=auth)))
    for mid in ("PD-F4-001", "PD-F4-002", "PD-F4-003", "PD-F4-004", "PD-F4-005"):
        for ev in (None, {}, "bad", {"profile_derived_depth": "D2", "prof_depth": "DEEP"}, {"depth": "D1", "budget_exhausted": True}, {"depth": "BOGUS"}, {"replayed_profile_revision": 1, "recorded_lane": "STD"}):
            cases.append((f"ra_f4_{mid}_{len(cases)}", lambda m, _d, mi=mid, e=ev: m._eval_f4_must(mi, e, authority=auth)))
    for pd, pf in (("D0", "D0"), ("D2", "D5"), ("D9", "D1"), ("", "D1"), ("D1", None), (None, None)):
        cases.append((f"ra_f4_006_{pd!r}_{pf!r}", lambda m, _d, a=pd, b=pf: m.evaluate_pd_f4_006({"profile_derived_depth": a, "policy_floor_depth": b}, authority=auth)))
    for mid in ("PD-F5-001", "PD-F5-002", "PD-F5-003", "PD-F5-004", "PD-F5-005"):
        for ev in (
            None, {}, "bad", {"budget_exhausted": True}, {"budget_exhausted": False}, {"budget_exhausted": "yes"},
            {"relevant_input_digests": ["a"]}, {"relevant_input_digests": []},
            {"kernel_err_reason": "unreadable_kernel_decision"},
            {"kernel_err_reason": "conflicting_kernel_decisions"},
            {"kernel_err_reason": "missing_kernel_decision"},
            {"kernel_err_reason": "bogus"},
        ):
            cases.append((f"ra_f5_{mid}_{len(cases)}", lambda m, _d, mi=mid, e=ev: m._eval_f5_must(mi, e, authority=auth)))
    for mid, disc in (
        ("PD-F6-001", "typed_links_checked"), ("PD-F6-002", "orphan_detection_checked"),
        ("PD-F6-003", "link_stability_checked"), ("PD-F6-004", "computed_coverage_checked"),
        ("PD-F6-005", "freshness_checked"), ("PD-F6-006", "coverage_mode_checked"),
    ):
        for md in (None, "", "planned", "realized", "bogus"):
            ev_base: dict[str, Any] = {disc: True, "spec": {"nodes": full_nodes, "links": full_links, "source_refs": ["r1"]}, "resolver": res, "freshness_predicate": lambda _: True}
            if md is not None:
                ev_base["mode"] = md
            cases.append((f"ra_f6_{mid}_{md!r}", lambda m, _d, mi=mid, e=ev_base: m._eval_f6_must(mi, e, authority=auth)))
        cases.append((f"ra_f6_badspec_{mid}", lambda m, _d, mi=mid, dsc=disc: m._eval_f6_must(mi, {dsc: True, "spec": "bad"}, authority=auth)))
    for mid in ("PD-CH5-005", "PD-F9-001", "PD-F9-002", "PD-F9-003", "PD-F9-004"):
        for ev in (None, {}, "bad", {"envelope": {}}, {"envelope": {"report": "not-map"}}, {"envelope": {"report": None}}, {"other": 1}):
            cases.append((f"ra_f9_{mid}_{len(cases)}", lambda m, _d, mi=mid, e=ev: m._eval_f9_must(mi, e, authority=auth)))
    # Also exercise F2 binding error path & artifact mapping path
    cases.append(("ra_f2_001_none", lambda m, _d: m.evaluate_pd_f2_001({"requirement_ref": "r1"}, authority=auth)))
    cases.append(("ra_f1_001_mp", lambda m, _d: m.evaluate_pd_f1_001({"artifact": _MP({"artifact_id": "1"})}, authority=auth)))
    return cases


CASE_BUILDERS: dict[str, Callable[[], list[tuple[str, Callable[[types.ModuleType, pathlib.Path], Any]]]]] = {
    "src/sclass/product/predicate_evaluator.py": _cases_predicate_evaluator,
    "src/sclass/qualification/sandbox_runner.py": _cases_sandbox_runner,
    "src/sclass/qualification/adapter_registry.py": _cases_adapter_registry,
    "src/sclass/qualification/f10_validation.py": _cases_f10_validation,
    "src/sclass/product/metrics.py": _cases_metrics,
    "src/sclass/product/trust_model.py": _cases_trust_model,
    "src/sclass/qualification/conformance_runner.py": _cases_conformance_runner,
    "src/sclass/qualification/facts.py": _cases_facts,
    "src/sclass/qualification/record_generator.py": _cases_record_generator,
    "src/sclass/qualification/trust_keys.py": _cases_trust_keys,
    "src/sclass/mcp/wire/idempotency.py": _cases_s4_idempotency,
    "src/sclass/mcp/wire/handlers.py": _cases_s4_handlers,
    "src/sclass/product/lifecycle_p0a.py": _cases_s5a1_lifecycle_p0a,
    "src/sclass/product/lifecycle_p0b.py": _cases_s5a1_lifecycle_p0b,
    "src/sclass/product/lifecycle_p1_p4.py": _cases_s5a1_lifecycle_p1_p4,
    "src/sclass/product/lifecycle_p3b.py": _cases_s5a1_lifecycle_p3b,
    "src/sclass/product/lifecycle_p11.py": _cases_s5a1_lifecycle_p11,
    "src/sclass/product/claim_ledger.py": _cases_s5a2_claim_ledger,
    "src/sclass/product/performance_claims.py": _cases_s5a2_performance_claims,
    "src/sclass/product/knowledge_package_quarantine.py": _cases_s5a2_knowledge_package_quarantine,
    "src/sclass/product/execution_flow_testinput.py": _cases_s5a2_execution_flow_testinput,
    "src/sclass/product/adapter_qualification_contract.py": _cases_s5b_adapters_qual,
    "src/sclass/product/architecture_governance.py": _cases_s5b_arch_gov,
    "src/sclass/product/erratum_issue_registry.py": _cases_s5b_erratum,
    "src/sclass/product/f8_step_pack.py": _cases_s5b_f8,
    "src/sclass/product/invalidation.py": _cases_s5b_invalidation,
    "src/sclass/product/artifacts.py": _cases_s5b_artifacts,
    "src/sclass/product/traceability.py": _cases_s5b_traceability,
    "src/sclass/guidance/wire_producers.py": _cases_s5b_wire_producers,
    "src/sclass/guidance/producers.py": _cases_s5b_producers,
    "src/sclass/guidance/provenance.py": _cases_s5b_provenance,
    "src/sclass/guidance/steppack.py": _cases_s5b_steppack,
    "src/sclass/guidance/developer_actions.py": _cases_s5b_developer_actions,
    "src/sclass/product/registry_adapters.py": _cases_b1_registry_adapters,
}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--equiv-csv", type=pathlib.Path, default=EQUIV_CSV)
    parser.add_argument("--out-csv", type=pathlib.Path, default=DEFAULT_OUT_CSV)
    parser.add_argument("--session", choices=("s3", "s4", "s5a1", "s5a2", "s5b", "stale65", "all"), default="s3")
    parser.add_argument("--modules", nargs="*", default=None, help="Optional subset of module paths")
    parser.add_argument("--ids", nargs="*", default=None, help="Optional explicit mutant IDs (bypasses equiv-csv filter)")
    parser.add_argument("--source-rev", type=str, default=None, help="Optional git revision to read module source from (e.g. for verifying pre-edit mutant IDs)")
    parser.add_argument("--min-cases", type=int, default=0, help="Require at least this many cases per module")
    args = parser.parse_args(argv)

    if args.session == "s3":
        order = S3_MODULE_ORDER
    elif args.session == "s4":
        order = S4_MODULE_ORDER
    elif args.session == "s5a1":
        order = S5A1_MODULE_ORDER
    elif args.session == "s5a2":
        order = S5A2_MODULE_ORDER
    elif args.session == "s5b":
        order = S5B_MODULE_ORDER
    elif args.session == "stale65":
        order = STALE65_MODULE_ORDER
    else:
        order = S3_MODULE_ORDER + S4_MODULE_ORDER + S5A1_MODULE_ORDER + S5A2_MODULE_ORDER + S5B_MODULE_ORDER + ("src/sclass/product/registry_adapters.py",)

    by_mod: dict[str, list[dict[str, str]]] = {}
    if args.ids:
        for mid in args.ids:
            # Map mutant id prefix to module path in order
            for mrel in order:
                prefix = mrel[:-3].replace("/", "_") + "-"
                if mid.startswith(prefix):
                    by_mod.setdefault(mrel, []).append({"mutant_id": mid, "module": mrel, "proof": "candidate"})
                    break
    else:
        eq_rows = list(csv.DictReader(args.equiv_csv.open(encoding="utf-8")))
        for r in eq_rows:
            if r["module"] in CASE_BUILDERS:
                by_mod.setdefault(r["module"], []).append(r)

    target_mods = [m for m in order if m in by_mod and (not args.modules or m in args.modules)]
    out_rows: list[dict[str, Any]] = []
    total_tested = 0
    total_diverged = 0

    for mod_rel in target_mods:
        rows = by_mod[mod_rel]
        src_path = REPO_ROOT / mod_rel
        if args.source_rev:
            import subprocess
            src_text = subprocess.check_output(
                ["git", "show", f"{args.source_rev}:{mod_rel}"],
                cwd=str(REPO_ROOT),
                text=True,
                encoding="utf-8",
            )
        else:
            src_text = src_path.read_text(encoding="utf-8")
        mut_list, _ = generate_mutants_for_file(mod_rel, src_text)
        mut_map = {m.mutant_id: m for m in mut_list}
        cases = CASE_BUILDERS[mod_rel]()
        min_req = args.min_cases if args.min_cases > 0 else (100 if args.session == "s5b" else 0)
        if len(cases) < min_req:
            raise SystemExit(f"ERROR: {mod_rel} has only {len(cases)} cases (< required {min_req})")

        # Load original module in an isolated namespace
        orig_mod = _load_mod_from_source(f"_s3diff_orig_{pathlib.PurePosixPath(mod_rel).stem}", src_path, src_text)
        with tempfile.TemporaryDirectory(prefix="s3_diff_orig_") as td_orig:
            orig_outcomes: list[tuple[str, Any]] = []
            for idx, (label, fn) in enumerate(cases):
                case_dir = pathlib.Path(td_orig) / f"case_{idx}"
                case_dir.mkdir(parents=True, exist_ok=True)
                orig_outcomes.append(_call_outcome(fn, orig_mod, case_dir))

        print(f"=== {mod_rel} ({len(rows)} equivalents, {len(cases)} cases) ===")
        mod_div = 0
        for r in rows:
            mid = r["mutant_id"]
            mut = mut_map.get(mid)
            if mut is None:
                print(f"{mid} | {mod_rel}:? | ? | MISSING_MUTANT")
                out_rows.append({
                    "mutant_id": mid, "module": mod_rel, "line": "", "operator": "",
                    "description": r.get("proof", ""), "inputs_tried": 0, "diverged": 1,
                    "status": "MISSING_MUTANT", "first_divergence": "mutant_id not generated",
                })
                total_tested += 1
                total_diverged += 1
                mod_div += 1
                continue

            if mid in IMPORT_TIME_MUTANTS:
                n_tried, n_div, first_div = _import_time_diff(mod_rel, mut)
            else:
                mod_name = f"_s3diff_mut_{mid.replace('-', '_')}"
                try:
                    mut_mod = _load_mod_from_source(mod_name, src_path, mut.mutated_source)
                except BaseException as exc:
                    n_tried, n_div, first_div = 1, 1, f"import_exc: {type(exc).__name__}: {exc}"
                else:
                    n_tried = len(cases)
                    n_div = 0
                    first_div = ""
                    try:
                        with tempfile.TemporaryDirectory(prefix="s3_diff_mut_") as td_mut:
                            for idx, ((label, fn), orig_out) in enumerate(zip(cases, orig_outcomes)):
                                case_dir = pathlib.Path(td_mut) / f"case_{idx}"
                                case_dir.mkdir(parents=True, exist_ok=True)
                                mut_out = _call_outcome(fn, mut_mod, case_dir)
                                if mut_out != orig_out:
                                    n_div += 1
                                    if not first_div:
                                        first_div = f"{label}: orig={repr(orig_out)[:160]} vs mut={repr(mut_out)[:160]}"
                    finally:
                        sys.modules.pop(mod_name, None)

            status = "DIVERGED" if n_div > 0 else "EQUIVALENT_CONFIRMED"
            print(f"{mid} | {mod_rel}:{mut.line} | {mut.operator} | inputs_tried={n_tried} | diverged={n_div} | {status}")
            if first_div:
                print(f"    DIV: {first_div}")
            out_rows.append({
                "mutant_id": mid,
                "module": mod_rel,
                "line": mut.line,
                "operator": mut.operator,
                "description": mut.description,
                "inputs_tried": n_tried,
                "diverged": n_div,
                "status": status,
                "first_divergence": first_div,
            })
            total_tested += 1
            if n_div > 0:
                total_diverged += 1
                mod_div += 1
        print(f"--- {mod_rel}: tested={len(rows)} diverged={mod_div} ---")

    args.out_csv.parent.mkdir(parents=True, exist_ok=True)
    with args.out_csv.open("w", encoding="utf-8", newline="\n") as fh:
        w = csv.DictWriter(fh, fieldnames=[
            "mutant_id", "module", "line", "operator", "description",
            "inputs_tried", "diverged", "status", "first_divergence",
        ])
        w.writeheader()
        w.writerows(out_rows)

    print(f"DIFF_HARNESS_SUMMARY tested={total_tested} diverged={total_diverged} confirmed={total_tested - total_diverged} out={args.out_csv}")
    return 0 if total_diverged == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
