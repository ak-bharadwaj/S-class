"""X3 Session S3: Exact-outcome mutation-kill & branch-closure tests for sclass.product.predicate_evaluator."""
from __future__ import annotations

import importlib.util
import os
import pathlib
import subprocess
import sys
from types import SimpleNamespace

import pytest

from sclass_semantics_v6_0_1 import (
    AcceptanceContract,
    Constraint,
    ConstraintType,
    Digest,
    Requirement,
    VerificationStep,
)

from sclass.config.canonical import QUALIFIED_EVALUATOR_BOUNDARY
from sclass.product import predicate_evaluator as pe
from sclass.product.gate import GateState

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
MOD_PATH = REPO_ROOT / "src" / "sclass" / "product" / "predicate_evaluator.py"


def test_predicate_evaluator_import_time_and_fallback_probe() -> None:
    assert pe.BaseResult.SAT.value == "SAT"
    assert pe.BaseResult.UNSAT.value == "UNSAT"
    assert pe.BaseResult.INCONCLUSIVE.value == "INCONCLUSIVE"
    assert pe.Classification.TAUTOLOGY.value == "TAUTOLOGY"
    assert pe.Classification.CONTRADICTORY.value == "CONTRADICTORY"
    assert pe.Classification.EQUIVALENT.value == "EQUIVALENT"
    assert pe.Classification.TIGHTENING.value == "TIGHTENING"
    assert pe.Classification.WEAKENING.value == "WEAKENING"
    assert pe.Classification.UNCLASSIFIED.value == "UNCLASSIFIED"
    assert pe.EvaluationOutcome.VERIFIED.value == "VERIFIED"
    assert pe.EvaluationOutcome.UNVERIFIED.value == "UNVERIFIED"
    assert pe.PredicateEvaluator.DEFAULT_BUDGET == 100_000
    assert pe.REQUIRED_FROZEN_BINDING_TYPES == {
        "requirement_ref": Requirement,
        "constraint_ref": Constraint,
        "acceptance_contract_ref": AcceptanceContract,
        "verification_step_ref": VerificationStep,
    }

    # Subprocess with only src on PYTHONPATH exercises ImportError fallback (L38-L41).
    env = dict(os.environ)
    env["PYTHONPATH"] = str(REPO_ROOT / "src")
    code = (
        "import sclass.product.predicate_evaluator as pe\n"
        "assert pe.BaseResult.INCONCLUSIVE.value == 'INCONCLUSIVE'\n"
        "assert pe.PredicateEvaluator.DEFAULT_BUDGET == 100_000\n"
        "assert pe.evaluate_f2_gate is pe.evaluate_predicate_gate\n"
    )
    proc = subprocess.run([sys.executable, "-B", "-c", code], cwd=str(REPO_ROOT), env=env, capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"{proc.stdout}\n{proc.stderr}"

    # Isolated exec_module probe with sclass_semantics_v6_0_1 hidden covers L38-L41 in C11.
    probe_name = "_sclass_predicate_evaluator_cov_probe"
    orig_sem = sys.modules.pop("sclass_semantics_v6_0_1", None)
    orig_path = list(sys.path)
    conf_str = str(REPO_ROOT / "10-CONFORMANCE")
    try:
        sys.path[:] = [p for p in sys.path if p != conf_str]
        spec = importlib.util.spec_from_file_location(probe_name, MOD_PATH)
        assert spec is not None and spec.loader is not None
        probe = importlib.util.module_from_spec(spec)
        sys.modules[probe_name] = probe
        spec.loader.exec_module(probe)
        assert probe.BaseResult.SAT.value == "SAT"
    finally:
        sys.modules.pop(probe_name, None)
        sys.path[:] = orig_path
        if orig_sem is not None:
            sys.modules["sclass_semantics_v6_0_1"] = orig_sem


def test_resolve_frozen_bindings_and_digest_branches() -> None:
    d = Digest("sha256:" + "a" * 64)
    req = SimpleNamespace(__class__=Requirement)
    # Use Magic-free checks via real errors for invalid resolver / empty ref / invalid constraint_type
    assert pe.resolve_frozen_bindings({}, None) == (False, {}, "Missing required frozen binding resolver")
    assert pe.resolve_frozen_bindings({}, {}) == (False, {}, "Missing required reference 'requirement_ref' in bindings")
    assert pe.resolve_frozen_bindings({"requirement_ref": "  "}, {}) == (
        False, {}, "Reference 'requirement_ref' must be a non-empty string identifier"
    )
    assert pe.resolve_frozen_bindings({"requirement_ref": "r1"}, 123)[0] is False  # type: ignore[arg-type]
    assert "Unsupported resolver type: int" in pe.resolve_frozen_bindings({"requirement_ref": "r1"}, 123)[2]  # type: ignore[arg-type]
    assert "Unknown or unresolvable" in pe.resolve_frozen_bindings({"requirement_ref": "r1"}, {})[2]
    assert "expected frozen kernel type 'Requirement'" in pe.resolve_frozen_bindings({"requirement_ref": "r1"}, {"r1": "wrong"})[2]
    # Callable resolver & mapping resolver
    assert "Unknown or unresolvable" in pe.resolve_frozen_bindings({"requirement_ref": "r1"}, lambda ref: None)[2]
    assert pe.InMemoryFrozenResolver().resolve("x") is None

    # Fake Constraint instance with invalid constraint_type hits L172->173
    bad_c = object.__new__(Constraint)
    object.__setattr__(bad_c, "constraint_type", "NOT_A_TYPE")
    fake_req = object.__new__(Requirement)
    res_bad_ct = pe.resolve_frozen_bindings(
        {"requirement_ref": "r1", "constraint_ref": "c1", "acceptance_contract_ref": "a1", "verification_step_ref": "v1"},
        {"r1": fake_req, "c1": bad_c},
    )
    assert res_bad_ct[0] is False and "invalid constraint_type" in (res_bad_ct[2] or "")

    # compute_predicate_digest string fallback branch (L185->188)
    dig_str = pe.compute_predicate_digest("TRUE")
    dig_node = pe.compute_predicate_digest(pe.BoolLiteralNode(True))
    assert dig_str == dig_node and len(dig_str) == 64


def test_variable_type_from_dict_all_branches() -> None:
    with pytest.raises(ValueError, match="explicit finite domain"):
        pe.VariableType.from_dict("x", {"type": "Int"})
    with pytest.raises(ValueError, match="Invalid Int domain"):
        pe.VariableType.from_dict("x", {"type": "Int", "domain": "bad"})
    vt_range = pe.VariableType.from_dict("x", {"type": "Int", "domain": [1, 3], "note": ".."})
    assert vt_range.domain == (1, 2, 3) and vt_range.min_val == 1 and vt_range.max_val == 3
    vt_seq = pe.VariableType.from_dict("x", {"type": "Int", "domain": [5, 6, 7]})
    assert vt_seq.domain == (5, 6, 7)
    vt_noncontig = pe.VariableType.from_dict("x", {"type": "Int", "domain": [1, 5]})
    assert vt_noncontig.domain == (1, 5) and vt_noncontig.min_val == 1 and vt_noncontig.max_val == 5

    assert pe.VariableType.from_dict("b", {"type": "Bool"}).domain == (False, True)
    with pytest.raises(ValueError, match="non-empty values list"):
        pe.VariableType.from_dict("e", {"type": "Enum", "values": []})
    assert pe.VariableType.from_dict("e", {"type": "Enum", "values": ["a", "b"]}).domain == ("a", "b")
    assert pe.VariableType.from_dict("s", {"type": "String", "domain": ["x"]}).domain == ("x",)
    assert len(pe.VariableType.from_dict("st", {"type": "Set", "element_domain": [1, 2], "max_cardinality": 2}).domain) == 4
    assert len(pe.VariableType.from_dict("ls", {"type": "List", "element_domain": [1, 2], "max_length": 2}).domain) == 7
    with pytest.raises(ValueError, match="Unsupported variable type"):
        pe.VariableType.from_dict("u", {"type": "Float"})


def test_ast_nodes_all_operators_and_error_branches() -> None:
    # PathExistsNode nested + missing + NOT_EXISTS
    pn = pe.PathExistsNode("a.b", True)
    assert pn.canonical() == "a.b EXISTS" and pn.free_variables() == {"a"}
    assert pn.evaluate({"a": {"b": 1}}) is True
    assert pn.evaluate({"a": {}}) is False
    pn_no = pe.PathExistsNode("a.b", False)
    assert pn_no.canonical() == "a.b NOT_EXISTS"
    assert pn_no.evaluate({"a": {}}) is True

    # CmpLiteralNode all 6 ops + missing var + unknown op
    for op, val, lit, expected in [
        ("EQUALS", 2, 2, True),
        ("NOT_EQUALS", 2, 3, True),
        ("GREATER_THAN", 3, 2, True),
        ("GREATER_OR_EQUAL", 2, 2, True),
        ("LESS_THAN", 1, 2, True),
        ("LESS_OR_EQUAL", 2, 2, True),
    ]:
        n = pe.CmpLiteralNode("x", op, lit)
        assert n.evaluate({"x": val}) is expected
        assert op in n.canonical()
    assert pe.CmpLiteralNode("x", "EQUALS", "hi").canonical() == '(x EQUALS "hi")'
    with pytest.raises(KeyError):
        pe.CmpLiteralNode("x", "EQUALS", 1).evaluate({})
    with pytest.raises(ValueError, match="Unknown comparison operator"):
        pe.CmpLiteralNode("x", "BAD", 1).evaluate({"x": 1})

    # CmpPathNode all 6 ops + missing var + unknown op
    for op, lv, rv, expected in [
        ("EQUALS", 2, 2, True),
        ("NOT_EQUALS", 2, 3, True),
        ("GREATER_THAN", 3, 2, True),
        ("GREATER_OR_EQUAL", 2, 2, True),
        ("LESS_THAN", 1, 2, True),
        ("LESS_OR_EQUAL", 2, 2, True),
    ]:
        n = pe.CmpPathNode("x", op, "y")
        assert n.evaluate({"x": lv, "y": rv}) is expected
    assert pe.CmpPathNode("x", "EQUALS", "y").free_variables() == {"x", "y"}
    with pytest.raises(KeyError):
        pe.CmpPathNode("x", "EQUALS", "y").evaluate({"x": 1})
    with pytest.raises(ValueError, match="Unknown comparison operator"):
        pe.CmpPathNode("x", "BAD", "y").evaluate({"x": 1, "y": 1})

    # InSetNode
    ins = pe.InSetNode("x", True, ("b", "a"))
    assert ins.canonical() == '(x IN {"a", "b"})'
    assert ins.evaluate({"x": "a"}) is True
    nins = pe.InSetNode("x", False, (1, 2))
    assert nins.canonical() == "(x NOT_IN {1, 2})"
    assert nins.evaluate({"x": 3}) is True
    with pytest.raises(KeyError):
        ins.evaluate({})

    # CardCmpNode all 6 ops + missing var + unknown op
    for op, col, lit, expected in [
        ("EQUALS", [1, 2], 2, True),
        ("NOT_EQUALS", [1], 2, True),
        ("GREATER_THAN", [1, 2, 3], 2, True),
        ("GREATER_OR_EQUAL", [1, 2], 2, True),
        ("LESS_THAN", [1], 2, True),
        ("LESS_OR_EQUAL", [1, 2], 2, True),
    ]:
        cn = pe.CardCmpNode("s", op, lit)
        assert cn.evaluate({"s": col}) is expected
        assert cn.canonical() == f"(CARD(s) {op} {lit})"
    with pytest.raises(KeyError):
        pe.CardCmpNode("s", "EQUALS", 0).evaluate({})
    with pytest.raises(ValueError, match="Unknown card comparison operator"):
        pe.CardCmpNode("s", "BAD", 0).evaluate({"s": []})

    # AndNode / OrNode empty and singleton canonical forms
    assert pe.AndNode(()).canonical() == "TRUE"
    assert pe.AndNode((pe.BoolLiteralNode(False),)).canonical() == "FALSE"
    assert pe.OrNode(()).canonical() == "FALSE"
    assert pe.OrNode((pe.BoolLiteralNode(True),)).canonical() == "TRUE"


def test_tokenize_and_parser_all_branches() -> None:
    # Structured token sequence forms
    seq_toks = pe.tokenize([
        "IDENT(a)", "EQUALS", "QUOTED_STRING(\"hi\")", "AND",
        "DIGIT(1)", "LETTER(b)", "ESCAPED_QUOTE", "ESCAPED_BACKSLASH",
        "SET_OPEN", "INTEGER(2)", "COMMA", "SET_CLOSE", "LPAREN", "RPAREN", "FORALL", "CUSTOM",
    ])
    assert any(t.type == pe.TokenType.ESCAPED_QUOTE if False else t.value == '"' for t in seq_toks)
    assert any(t.value == "\\" for t in seq_toks)
    assert any(t.type == pe.TokenType.FORALL for t in seq_toks)

    # String escapes including unknown escape (\q -> q, L742) & all word operators
    toks = pe.tokenize(r'a == "line\n\r\t\"\\\qx" AND b NOT_EXISTS AND c NOT_IN {1, 2} AND d GREATER_OR_EQUAL 0 AND e LESS_OR_EQUAL 5 AND f GREATER_THAN -1 AND g LESS_THAN 9 AND h NOT_EQUALS 3 AND i EQUALS 4')
    types = [t.type for t in toks]
    for needed in (
        pe.TokenType.NOT_EXISTS, pe.TokenType.NOT_IN, pe.TokenType.GREATER_OR_EQUAL,
        pe.TokenType.LESS_OR_EQUAL, pe.TokenType.GREATER_THAN, pe.TokenType.LESS_THAN,
        pe.TokenType.NOT_EQUALS, pe.TokenType.EQUALS,
    ):
        assert needed in types
    assert toks[2].value == 'line\n\r\t"\\qx'
    # FORALL token in string input (L771)
    assert pe.tokenize("FORALL x")[0].type == pe.TokenType.FORALL
    # Consume wrong expected token (L800)
    with pytest.raises(ValueError, match="Expected token"):
        pe.PredicateEvaluator.parse("CARD x")
    # Integer immediately followed by ident char falls through to unrecognized (L759->765)
    with pytest.raises(ValueError, match="Unrecognized token"):
        pe.tokenize("1abc")

    # Unterminated string & unrecognized char
    with pytest.raises(ValueError, match="Unterminated quoted string"):
        pe.tokenize('"abc')
    with pytest.raises(ValueError, match="Unrecognized token"):
        pe.tokenize("x @ 1")

    # Temporal & FORALL
    assert pe.tokenize("ALWAYS x == 1")[0].type == pe.TokenType.TEMPORAL
    with pytest.raises(NotImplementedError, match="Temporal predicates"):
        pe.PredicateEvaluator.parse("ALWAYS x == 1")
    with pytest.raises(ValueError, match="FORALL"):
        pe.PredicateEvaluator.parse(["FORALL", "x"])

    # Parser error paths
    with pytest.raises(ValueError, match="Empty token stream"):
        pe.PredicateEvaluator.parse("")
    with pytest.raises(ValueError, match="Extraneous tokens"):
        pe.PredicateEvaluator.parse("TRUE FALSE")
    with pytest.raises(ValueError, match="Expected atom, got EOF"):
        pe.PredicateEvaluator.parse("NOT")
    with pytest.raises(ValueError, match="Incomplete atom"):
        pe.PredicateEvaluator.parse("x")
    with pytest.raises(ValueError, match="Expected comparison operator after CARD"):
        pe.PredicateEvaluator.parse("CARD(s) AND 1")
    with pytest.raises(ValueError, match="Invalid comparison target"):
        pe.PredicateEvaluator.parse("x == )")
    with pytest.raises(ValueError, match="Unexpected token in atom"):
        pe.PredicateEvaluator.parse(")")
    with pytest.raises(ValueError, match="Unexpected end of input"):
        pe.PredicateEvaluator.parse("CARD(s) ==")

    # Valid parses for FALSE, EXISTS, NOT_EXISTS, IN, NOT_IN, CARD, CmpPath
    assert pe.PredicateEvaluator.parse("FALSE").canonical() == "FALSE"
    assert pe.PredicateEvaluator.parse("a EXISTS").canonical() == "a EXISTS"
    assert pe.PredicateEvaluator.parse("a NOT_EXISTS").canonical() == "a NOT_EXISTS"
    assert pe.PredicateEvaluator.parse("CARD(s) >= 1").canonical() == "(CARD(s) GREATER_OR_EQUAL 1)"
    assert isinstance(pe.PredicateEvaluator.parse("x == y"), pe.CmpPathNode)


def test_evaluate_base_classify_and_map_to_gate_output_all_branches() -> None:
    # Undefined free variable
    with pytest.raises(KeyError, match="not defined in finite domain schema"):
        pe.PredicateEvaluator.evaluate_base(pe.PredicateEvaluator.parse("x == 1"), {})

    # Budget exhausted -> INCONCLUSIVE
    inc = pe.PredicateEvaluator.evaluate_base(
        pe.PredicateEvaluator.parse("x == y"),
        {"x": {"type": "Int", "domain": [1, 2]}, "y": {"type": "Int", "domain": [1, 2]}},
        budget=0,
    )
    assert inc.base_result == pe.BaseResult.INCONCLUSIVE and inc.budget_exhausted is True

    # Cross-variable SAT and UNSAT
    sat_cv = pe.PredicateEvaluator.evaluate_base(
        pe.PredicateEvaluator.parse("x == y"),
        {"x": {"type": "Int", "domain": [1, 2]}, "y": {"type": "Int", "domain": [2, 3]}},
    )
    assert sat_cv.base_result == pe.BaseResult.SAT and sat_cv.satisfying_witness == {"x": 2, "y": 2}
    unsat_cv = pe.PredicateEvaluator.evaluate_base(
        pe.PredicateEvaluator.parse("x == y"),
        {"x": {"type": "Int", "domain": [1]}, "y": {"type": "Int", "domain": [2]}},
    )
    assert unsat_cv.base_result == pe.BaseResult.UNSAT and unsat_cv.satisfying_assignments_count == 0

    # Classify schema changes (added var, retyped, widened)
    with pytest.raises(ValueError, match="new_pred is required"):
        pe.PredicateEvaluator.classify(new_pred=None)
    assert pe.PredicateEvaluator.classify("TRUE", "TRUE", old_schema={"x": {"type": "Int", "domain": [1]}}, new_schema={}).classification == pe.Classification.WEAKENING
    assert pe.PredicateEvaluator.classify("TRUE", "TRUE", old_schema={"x": {"type": "Int", "domain": [1]}}, new_schema={"x": {"type": "Bool"}}).classification == pe.Classification.WEAKENING
    # Base Node ABC methods raise NotImplementedError (L292, L295, L298)
    base_node = pe.Node()
    with pytest.raises(NotImplementedError):
        base_node.canonical()
    with pytest.raises(NotImplementedError):
        base_node.free_variables()
    with pytest.raises(NotImplementedError):
        base_node.evaluate({})

    # Classify with widened and equal schema domains (L1099->1115, L1108->1099)
    assert pe.PredicateEvaluator.classify("TRUE", "TRUE", old_schema={"x": {"type": "Int", "domain": [1]}}, new_schema={"x": {"type": "Int", "domain": [1, 2]}}).classification == pe.Classification.WEAKENING
    assert pe.PredicateEvaluator.classify("TRUE", "TRUE", old_schema={"x": {"type": "Int", "domain": [1]}}, new_schema={"x": {"type": "Int", "domain": [1]}}).classification == pe.Classification.EQUIVALENT
    # evaluate_base single-var CmpLiteralNode with empty domain (L994->1007)
    # and cross-variable OrNode with CmpLiteralNode (L973->970)
    assert pe.PredicateEvaluator.evaluate_base(
        pe.PredicateEvaluator.parse("x == 1 AND y == 2"),
        {"x": {"type": "Int", "domain": [1]}, "y": {"type": "Int", "domain": [2]}},
    ).base_result == pe.BaseResult.SAT
    # evaluate_predicate_input f1_adequacy SAT non-tautology (L1449->1453)
    r_f1_sat = pe.evaluate_predicate_input({"predicate": "x == 1", "schema": {"x": [1, 2]}}, consumer="f1_adequacy")
    assert r_f1_sat.classification is None and r_f1_sat.gate_output.state == GateState.SATISFIED

    # Single-predicate TAUTOLOGY, CONTRADICTORY, UNCLASSIFIED (contingent & inconclusive)
    s_int = {"x": {"type": "Int", "domain": [1, 2]}}
    assert pe.PredicateEvaluator.classify(None, "x >= 1", s_int).classification == pe.Classification.TAUTOLOGY
    assert pe.PredicateEvaluator.classify(None, "x > 5", s_int).classification == pe.Classification.CONTRADICTORY
    assert pe.PredicateEvaluator.classify(None, "x == 1", s_int).classification == pe.Classification.UNCLASSIFIED
    assert pe.PredicateEvaluator.classify(None, "x == 1", s_int, budget=0).classification == pe.Classification.UNCLASSIFIED

    # Old vs New: EQUIVALENT, TIGHTENING, WEAKENING, INCONCLUSIVE
    assert pe.PredicateEvaluator.classify("x == 1", "x < 2", s_int).classification == pe.Classification.EQUIVALENT
    assert pe.PredicateEvaluator.classify("x >= 1", "x == 1", s_int).classification == pe.Classification.TIGHTENING
    assert pe.PredicateEvaluator.classify("x == 1", "x >= 1", s_int).classification == pe.Classification.WEAKENING
    assert pe.PredicateEvaluator.classify("x == 1", "x >= 1", s_int, budget=0).classification == pe.Classification.UNCLASSIFIED

    # map_to_gate_output full matrix across all 3 consumers
    assert pe.map_to_gate_output(consumer="bogus").state == GateState.MISSING
    assert pe.map_to_gate_output().state == GateState.MISSING
    for cls_val, expected_wc, expected_f1, expected_p3 in [
        (pe.Classification.EQUIVALENT, GateState.SATISFIED, GateState.MISSING, GateState.MISSING),
        (pe.Classification.TIGHTENING, GateState.SATISFIED, GateState.MISSING, GateState.MISSING),
        (pe.Classification.WEAKENING, GateState.BLOCKED_ON_HUMAN, GateState.MISSING, GateState.MISSING),
        (pe.Classification.TAUTOLOGY, GateState.BLOCKED_ON_HUMAN, GateState.MISSING, GateState.SATISFIED),
        (pe.Classification.CONTRADICTORY, GateState.BLOCKED_ON_HUMAN, GateState.MISSING, GateState.MISSING),
        (pe.Classification.UNCLASSIFIED, GateState.BLOCKED_ON_HUMAN, GateState.BLOCKED_ON_HUMAN, GateState.BLOCKED_ON_HUMAN),
    ]:
        ce = pe.ClassificationEvaluation(cls_val)
        assert pe.map_to_gate_output(class_res=ce, consumer="weakening_control").state == expected_wc
        assert pe.map_to_gate_output(class_res=ce, consumer="f1_adequacy").state == expected_f1
        assert pe.map_to_gate_output(class_res=ce, consumer="p3_invariant").state == expected_p3
    assert pe.map_to_gate_output(class_res=pe.ClassificationEvaluation(pe.Classification.WEAKENING), consumer="weakening_control", authoritative_approval="APR-1").state == GateState.SATISFIED

    for br, exp_p3, exp_f1, exp_wc in [
        (pe.BaseResult.SAT, GateState.SATISFIED, GateState.SATISFIED, GateState.MISSING),
        (pe.BaseResult.UNSAT, GateState.MISSING, GateState.MISSING, GateState.MISSING),
        (pe.BaseResult.INCONCLUSIVE, GateState.BLOCKED_ON_HUMAN, GateState.BLOCKED_ON_HUMAN, GateState.BLOCKED_ON_HUMAN),
    ]:
        be = pe.BaseEvaluation(br, "d", 1)
        assert pe.map_to_gate_output(eval_res=be, consumer="p3_invariant").state == exp_p3
        assert pe.map_to_gate_output(eval_res=be, consumer="f1_adequacy").state == exp_f1
        assert pe.map_to_gate_output(eval_res=be, consumer="weakening_control").state == exp_wc


def test_evaluate_predicate_input_and_f2_evaluators_all_branches() -> None:
    assert pe.evaluate_predicate_input("bad").outcome == pe.EvaluationOutcome.UNVERIFIED  # type: ignore[arg-type]
    assert pe.evaluate_predicate_input({"requirement_ref": "r1"}).gate_output.must_id == "PD-F2-007"
    assert pe.evaluate_predicate_input({"requirement_ref": "r1"}, resolver={}).gate_output.must_id == "PD-F2-007"
    assert pe.evaluate_predicate_input({}).error == "Missing predicate input or input_tokens"

    # Domain widening without predicate
    r_dw = pe.evaluate_predicate_input({"old_domain": {"x": [1]}, "new_domain": {"x": [1, 2]}})
    assert r_dw.outcome == pe.EvaluationOutcome.VERIFIED and r_dw.gate_output.state == GateState.BLOCKED_ON_HUMAN

    # Old/new comparison missing schema / bad schema / valid
    assert pe.evaluate_predicate_input({"old_predicate": "x == 1", "new_predicate": "x >= 1"}).error == "Predicate comparison requires declared finite schema"
    assert "Schema finite domain error" in (pe.evaluate_predicate_input({"old_predicate": "x == 1", "new_predicate": "x >= 1", "schema": {"x": {"type": "Bad"}}}).error or "")
    r_cmp = pe.evaluate_predicate_input({"old_predicate": "x == 1", "new_predicate": "x >= 1", "schema": {"x": [1, 2]}}, consumer="weakening_control")
    assert r_cmp.classification.classification == pe.Classification.WEAKENING

    # Temporal / parse error / free var without schema / bad schema
    assert pe.evaluate_predicate_input({"predicate": "ALWAYS x == 1"}).gate_output.state == GateState.BLOCKED_ON_HUMAN
    assert pe.evaluate_predicate_input({"predicate": "???"}).gate_output.must_id == "PD-F2-001"
    assert pe.evaluate_predicate_input({"predicate": "x == 1"}).error == "Predicate has free variables without declared schema"
    assert "Schema finite domain error" in (pe.evaluate_predicate_input({"predicate": "x == 1", "schema": {"x": {"type": "Bad"}}}).error or "")

    # Residual uncompleted & optimized mismatch & f1_adequacy tautology check
    r_unc = pe.evaluate_predicate_input({"predicate": "x == y", "schema": {"x": [1], "y": [1]}, "residual_enumerator_completed": False})
    assert r_unc.base.base_result == pe.BaseResult.INCONCLUSIVE
    r_opt = pe.evaluate_predicate_input({"predicate": "x == 1", "schema": {"x": [1]}, "optimized_result": "UNSAT"})
    assert r_opt.error == "Optimized/reference evaluation mismatch"
    r_f1_taut = pe.evaluate_predicate_input({"predicate": "x >= 1", "schema": {"x": [1, 2]}}, consumer="f1_adequacy")
    assert r_f1_taut.classification.classification == pe.Classification.TAUTOLOGY
    assert r_f1_taut.gate_output.state == GateState.MISSING

    # PD-F2-003, PD-F2-004, PD-F2-006 edge cases
    assert pe.evaluate_pd_f2_003_reference_evaluator_budget({"base_result": "BAD"}, authority=QUALIFIED_EVALUATOR_BOUNDARY).state == GateState.MISSING
    assert pe.evaluate_pd_f2_003_reference_evaluator_budget({"base_result": "INCONCLUSIVE"}, authority=QUALIFIED_EVALUATOR_BOUNDARY).state == GateState.SATISFIED
    assert pe.evaluate_pd_f2_003_reference_evaluator_budget({"base_result": "SAT", "satisfying_assignment_found": "yes"}, authority=QUALIFIED_EVALUATOR_BOUNDARY).state == GateState.MISSING
    assert pe.evaluate_pd_f2_006_f2_adapter_differential_match(None, authority=QUALIFIED_EVALUATOR_BOUNDARY).state == GateState.MISSING
    assert pe.evaluate_pd_f2_006_f2_adapter_differential_match({"adapter_outputs": [], "reference_outputs": []}, authority=QUALIFIED_EVALUATOR_BOUNDARY).state == GateState.MISSING
    assert pe.evaluate_pd_f2_006_f2_adapter_differential_match({"adapter_outputs": ["SAT"], "reference_outputs": ["SAT"], "uses_applicable_f4_budget": False}, authority=QUALIFIED_EVALUATOR_BOUNDARY).state == GateState.MISSING

    # evaluate_predicate_gate empty items & non-Mapping
    assert pe.evaluate_predicate_gate([], authority=QUALIFIED_EVALUATOR_BOUNDARY).detail == "No predicate evidence provided"
    assert pe.evaluate_predicate_gate(["bad"], authority=QUALIFIED_EVALUATOR_BOUNDARY).detail == "Invalid evidence item"  # type: ignore[list-item]
