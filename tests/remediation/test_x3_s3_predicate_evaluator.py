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
        import inspect
        spec.loader.exec_module(probe)
        assert probe.BaseResult.SAT.value == "SAT"
        assert probe.BaseResult.UNSAT.value == "UNSAT"
        assert probe.BaseResult.INCONCLUSIVE.value == "INCONCLUSIVE"
        for cls in (probe.BaseEvaluation, probe.ClassificationEvaluation, probe.EvaluationResult, probe.VariableType, probe.BoolLiteralNode, probe.PathExistsNode, probe.CmpLiteralNode, probe.CmpPathNode, probe.InSetNode, probe.CardCmpNode, probe.NotNode, probe.AndNode, probe.OrNode, probe.Token):
            assert cls.__dataclass_params__.frozen is True
        assert probe.BaseEvaluation(probe.BaseResult.SAT, "d", 1).evaluated_assignments == 0
        assert probe.BaseEvaluation(probe.BaseResult.SAT, "d", 1).budget_exhausted is False
        assert probe.TokenType.IDENT.value == "IDENT"
        assert probe.TokenType.INTEGER.value == "INTEGER"
        assert probe.TokenType.QUOTED_STRING.value == "QUOTED_STRING"
        assert probe.TokenType.TRUE.value == "TRUE"
        assert probe.TokenType.FALSE.value == "FALSE"
        assert probe.TokenType.AND.value == "AND"
        assert probe.TokenType.OR.value == "OR"
        assert probe.TokenType.NOT.value == "NOT"
        assert probe.TokenType.EQUALS.value == "EQUALS"
        assert probe.TokenType.NOT_EQUALS.value == "NOT_EQUALS"
        assert probe.TokenType.GREATER_THAN.value == "GREATER_THAN"
        assert probe.TokenType.GREATER_OR_EQUAL.value == "GREATER_OR_EQUAL"
        assert probe.TokenType.LESS_THAN.value == "LESS_THAN"
        assert probe.TokenType.LESS_OR_EQUAL.value == "LESS_OR_EQUAL"
        assert probe.TokenType.IN.value == "IN"
        assert probe.TokenType.NOT_IN.value == "NOT_IN"
        assert probe.TokenType.EXISTS.value == "EXISTS"
        assert probe.TokenType.NOT_EXISTS.value == "NOT_EXISTS"
        assert probe.TokenType.CARD.value == "CARD"
        assert probe.TokenType.LPAREN.value == "("
        assert probe.TokenType.RPAREN.value == ")"
        assert probe.TokenType.LBRACE.value == "{"
        assert probe.TokenType.RBRACE.value == "}"
        assert probe.TokenType.COMMA.value == ","
        assert probe.TokenType.DOT.value == "."
        assert probe.TokenType.FORALL.value == "FORALL"
        assert probe.TokenType.TEMPORAL.value == "TEMPORAL"
        assert probe._OPERATOR_MAP == {
            "&&": probe.TokenType.AND, "||": probe.TokenType.OR, "!": probe.TokenType.NOT,
            "==": probe.TokenType.EQUALS, "=": probe.TokenType.EQUALS, "!=": probe.TokenType.NOT_EQUALS,
            ">=": probe.TokenType.GREATER_OR_EQUAL, ">": probe.TokenType.GREATER_THAN,
            "<=": probe.TokenType.LESS_OR_EQUAL, "<": probe.TokenType.LESS_THAN,
            "and": probe.TokenType.AND, "AND": probe.TokenType.AND,
            "or": probe.TokenType.OR, "OR": probe.TokenType.OR,
            "not": probe.TokenType.NOT, "NOT": probe.TokenType.NOT,
            "equals": probe.TokenType.EQUALS, "EQUALS": probe.TokenType.EQUALS,
            "not_equals": probe.TokenType.NOT_EQUALS, "NOT_EQUALS": probe.TokenType.NOT_EQUALS,
            "greater_than": probe.TokenType.GREATER_THAN, "GREATER_THAN": probe.TokenType.GREATER_THAN,
            "greater_or_equal": probe.TokenType.GREATER_OR_EQUAL, "GREATER_OR_EQUAL": probe.TokenType.GREATER_OR_EQUAL,
            "less_than": probe.TokenType.LESS_THAN, "LESS_THAN": probe.TokenType.LESS_THAN,
            "less_or_equal": probe.TokenType.LESS_OR_EQUAL, "LESS_OR_EQUAL": probe.TokenType.LESS_OR_EQUAL,
            "in": probe.TokenType.IN, "IN": probe.TokenType.IN,
            "not in": probe.TokenType.NOT_IN, "NOT_IN": probe.TokenType.NOT_IN,
            "exists": probe.TokenType.EXISTS, "EXISTS": probe.TokenType.EXISTS,
            "missing": probe.TokenType.NOT_EXISTS, "NOT_EXISTS": probe.TokenType.NOT_EXISTS,
            "true": probe.TokenType.TRUE, "TRUE": probe.TokenType.TRUE,
            "false": probe.TokenType.FALSE, "FALSE": probe.TokenType.FALSE,
            "card": probe.TokenType.CARD, "CARD": probe.TokenType.CARD,
        }
        assert probe._TEMPORAL_KEYWORDS == {"ALWAYS", "EVENTUALLY", "UNTIL", "NEXT"}
        assert inspect.signature(probe.map_to_gate_output).parameters["consumer"].default == "p3_invariant"
        assert inspect.signature(probe.evaluate_predicate_input).parameters["consumer"].default == "p3_invariant"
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
    assert res_bad_ct[0] is False and res_bad_ct[2] == "Constraint 'c1' has invalid constraint_type: NOT_A_TYPE"
    assert pe.resolve_frozen_bindings({"requirement_ref": "r1"}, {"r1": "wrong"})[2] == (
        "Reference 'r1' resolved to type 'str', expected frozen kernel type 'Requirement'"
    )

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
    assert (vt_range.name, vt_range.domain, vt_range.min_val, vt_range.max_val) == ("Int", (1, 2, 3), 1, 3)
    vt_rev = pe.VariableType.from_dict("x", {"type": "Int", "domain": [5, 1], "note": ".."})
    assert (vt_rev.name, vt_rev.domain, vt_rev.min_val, vt_rev.max_val) == ("Int", (5, 1), 1, 5)
    vt_seq = pe.VariableType.from_dict("x", {"type": "Int", "domain": [5, 6, 7]})
    assert (vt_seq.name, vt_seq.domain, vt_seq.min_val, vt_seq.max_val) == ("Int", (5, 6, 7), 5, 7)
    vt_noncontig = pe.VariableType.from_dict("x", {"type": "Int", "domain": [1, 5]})
    assert (vt_noncontig.name, vt_noncontig.domain, vt_noncontig.min_val, vt_noncontig.max_val) == ("Int", (1, 5), 1, 5)
    vt_pair_contig = pe.VariableType.from_dict("x", {"type": "Int", "domain": [1, 2]})
    assert (vt_pair_contig.name, vt_pair_contig.domain, vt_pair_contig.min_val, vt_pair_contig.max_val) == ("Int", (1, 2), 1, 2)

    vb = pe.VariableType.from_dict("b", {"type": "Bool"})
    assert vb.name == "Bool" and vb.domain == (False, True)
    with pytest.raises(ValueError, match="non-empty values list"):
        pe.VariableType.from_dict("e", {"type": "Enum", "values": []})
    ve = pe.VariableType.from_dict("e", {"type": "Enum", "values": ["a", "b"]})
    assert ve.name == "Enum" and ve.domain == ("a", "b")
    vs = pe.VariableType.from_dict("s", {"type": "String", "domain": ["x"]})
    assert vs.name == "String" and vs.domain == ("x",)
    vst_def = pe.VariableType.from_dict("st", {"type": "Set", "element_domain": [1, 2, 3, 4]})
    assert vst_def.name == "Set" and len(vst_def.domain) == 15  # C(4,0)+C(4,1)+C(4,2)+C(4,3)
    vst = pe.VariableType.from_dict("st", {"type": "Set", "element_domain": [1, 2], "max_cardinality": 2})
    assert vst.name == "Set" and len(vst.domain) == 4
    vst1 = pe.VariableType.from_dict("st", {"type": "Set", "element_domain": [1, 2], "max_cardinality": 1})
    assert vst1.name == "Set" and len(vst1.domain) == 3
    vls = pe.VariableType.from_dict("ls", {"type": "List", "element_domain": [1, 2], "max_length": 2})
    assert vls.name == "List" and len(vls.domain) == 7
    vls1 = pe.VariableType.from_dict("ls", {"type": "List", "element_domain": [1, 2], "max_length": 1})
    assert len(vls1.domain) == 3
    vsingle = pe.VariableType.from_dict("x", {"type": "Int", "domain": [5]})
    assert vsingle.domain == (5,) and vsingle.min_val == 5 and vsingle.max_val == 5
    # Out-of-order and non-int/empty Int domains (kills M0126, M0128, M0129, M0130, M0131)
    v_ooo = pe.VariableType.from_dict("x", {"type": "Int", "domain": [3, 1, 2]})
    assert (v_ooo.domain, v_ooo.min_val, v_ooo.max_val) == ((3, 1, 2), 1, 3)
    with pytest.raises(ValueError, match="empty"):
        pe.VariableType.from_dict("x", {"type": "Int", "domain": []})
    v_f1 = pe.VariableType.from_dict("x", {"type": "Int", "domain": [1.0]})
    assert (v_f1.domain, v_f1.min_val, v_f1.max_val) == ((1.0,), 1.0, 1.0)
    with pytest.raises(TypeError, match="float"):
        pe.VariableType.from_dict("x", {"type": "Int", "domain": [1.0, 2.0]})
    with pytest.raises(TypeError, match="float"):
        pe.VariableType.from_dict("x", {"type": "Int", "domain": [1.5, 2.5, 3.5]})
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
    with pytest.raises(KeyError, match="Variable 'x' not bound in environment"):
        pe.CmpLiteralNode("x", "EQUALS", 1).evaluate({})
    with pytest.raises(ValueError, match="Unknown comparison operator"):
        pe.CmpLiteralNode("x", "BAD", 1).evaluate({"x": 1})

    # BoolLiteralNode evaluate returns exact bool
    assert pe.BoolLiteralNode(True).evaluate({}) is True
    assert pe.BoolLiteralNode(False).evaluate({}) is False

    # CmpPathNode all 6 ops + exact canonical + missing var (left and right) + unknown op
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
        assert n.canonical() == f"(x {op} y)"
    assert pe.CmpPathNode("x", "EQUALS", "y").free_variables() == {"x", "y"}
    with pytest.raises(KeyError, match="Paths 'x' or 'y' not bound in environment"):
        pe.CmpPathNode("x", "EQUALS", "y").evaluate({"x": 1})
    with pytest.raises(KeyError, match="Paths 'x' or 'y' not bound in environment"):
        pe.CmpPathNode("x", "EQUALS", "y").evaluate({"y": 1})
    with pytest.raises(ValueError, match="Unknown comparison operator"):
        pe.CmpPathNode("x", "BAD", "y").evaluate({"x": 1, "y": 1})

    # InSetNode
    ins = pe.InSetNode("x", True, ("b", "a"))
    assert ins.canonical() == '(x IN {"a", "b"})'
    assert ins.evaluate({"x": "a"}) is True
    nins = pe.InSetNode("x", False, (1, 2))
    assert nins.canonical() == "(x NOT_IN {1, 2})"
    assert nins.evaluate({"x": 3}) is True
    with pytest.raises(KeyError, match="Variable 'x' not bound in environment"):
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
    with pytest.raises(KeyError, match="Variable 's' not bound in environment"):
        pe.CardCmpNode("s", "EQUALS", 0).evaluate({})
    with pytest.raises(ValueError, match="Unknown card comparison operator"):
        pe.CardCmpNode("s", "BAD", 0).evaluate({"s": []})

    # NotNode / AndNode / OrNode empty, singleton, and multi canonical forms
    assert pe.NotNode(pe.BoolLiteralNode(True)).canonical() == "NOT(TRUE)"
    assert pe.AndNode(()).canonical() == "TRUE"
    assert pe.AndNode((pe.BoolLiteralNode(False),)).canonical() == "FALSE"
    assert pe.AndNode((pe.BoolLiteralNode(True), pe.BoolLiteralNode(False))).canonical() == "(TRUE AND FALSE)"
    assert pe.OrNode(()).canonical() == "FALSE"
    assert pe.OrNode((pe.BoolLiteralNode(True),)).canonical() == "TRUE"
    assert pe.OrNode((pe.BoolLiteralNode(True), pe.BoolLiteralNode(False))).canonical() == "(TRUE OR FALSE)"


def test_tokenize_and_parser_all_branches() -> None:
    # Structured token sequence forms (exact TokenType and value assertions!)
    seq_toks = pe.tokenize([
        "IDENT(a)", "EQUALS", "QUOTED_STRING(\"hi\")", "AND",
        "DIGIT(1)", "LETTER(b)", "ESCAPED_QUOTE", "ESCAPED_BACKSLASH",
        "SET_OPEN", "INTEGER(2)", "COMMA", "SET_CLOSE", "LPAREN", "RPAREN", "FORALL", "CUSTOM",
    ])
    assert [(t.type, t.value) for t in seq_toks] == [
        (pe.TokenType.IDENT, "a"),
        (pe.TokenType.EQUALS, "EQUALS"),
        (pe.TokenType.QUOTED_STRING, "hi"),
        (pe.TokenType.AND, "AND"),
        (pe.TokenType.INTEGER, 1),
        (pe.TokenType.IDENT, "b"),
        (pe.TokenType.QUOTED_STRING, '"'),
        (pe.TokenType.QUOTED_STRING, "\\"),
        (pe.TokenType.LBRACE, "{"),
        (pe.TokenType.INTEGER, 2),
        (pe.TokenType.COMMA, ","),
        (pe.TokenType.RBRACE, "}"),
        (pe.TokenType.LPAREN, "("),
        (pe.TokenType.RPAREN, ")"),
        (pe.TokenType.FORALL, "FORALL"),
        (pe.TokenType.IDENT, "CUSTOM"),
    ]

    # String escapes including unknown escape (\q -> q, L742) & exact word/punct tokens
    toks = pe.tokenize(r'a == "line\n\r\t\"\\\qx" AND b NOT_EXISTS AND c NOT_IN {1, 2} AND d GREATER_OR_EQUAL 0 AND e LESS_OR_EQUAL 5 AND f GREATER_THAN -1 AND g LESS_THAN 9 AND h NOT_EQUALS 3 AND i EQUALS 4 AND (j not in {3})')
    assert [(t.type, t.value) for t in toks[:3]] == [
        (pe.TokenType.IDENT, "a"),
        (pe.TokenType.EQUALS, "=="),
        (pe.TokenType.QUOTED_STRING, 'line\n\r\t"\\qx'),
    ]
    tok_pairs = [(t.type, t.value) for t in toks]
    for expected_pair in (
        (pe.TokenType.NOT_EXISTS, "NOT_EXISTS"),
        (pe.TokenType.NOT_IN, "NOT_IN"),
        (pe.TokenType.GREATER_OR_EQUAL, "GREATER_OR_EQUAL"),
        (pe.TokenType.LESS_OR_EQUAL, "LESS_OR_EQUAL"),
        (pe.TokenType.GREATER_THAN, "GREATER_THAN"),
        (pe.TokenType.LESS_THAN, "LESS_THAN"),
        (pe.TokenType.NOT_EQUALS, "NOT_EQUALS"),
        (pe.TokenType.EQUALS, "EQUALS"),
        (pe.TokenType.LBRACE, "{"),
        (pe.TokenType.RBRACE, "}"),
        (pe.TokenType.COMMA, ","),
        (pe.TokenType.LPAREN, "("),
        (pe.TokenType.RPAREN, ")"),
    ):
        assert expected_pair in tok_pairs
    # Negative twins for structured token wrappers missing closing paren / prefix (kills M0526-M0555)
    neg_toks = pe.tokenize(["IDENT(x", "INTEGER(1", 'QUOTED_STRING("a"', "DIGIT(1", "LETTER(a", "FOO)"])
    assert [(t.type, t.value) for t in neg_toks] == [
        (pe.TokenType.IDENT, "IDENT(x"),
        (pe.TokenType.IDENT, "INTEGER(1"),
        (pe.TokenType.IDENT, 'QUOTED_STRING("a"'),
        (pe.TokenType.IDENT, "DIGIT(1"),
        (pe.TokenType.IDENT, "LETTER(a"),
        (pe.TokenType.IDENT, "FOO)"),
    ]
    # Exact QUOTED_STRING inner slice check (kills M0541, M0542)
    assert pe.tokenize(['QUOTED_STRING("ab")']) == [pe.Token(pe.TokenType.QUOTED_STRING, "ab")]
    assert pe.tokenize(["QUOTED_STRING(abc)"]) == [pe.Token(pe.TokenType.QUOTED_STRING, "abc")]
    # Temporal keyword word-boundary negative twins (kills M0604, M0605)
    assert pe.tokenize("MYALWAYS == 1")[0].type == pe.TokenType.IDENT
    assert pe.tokenize("ALWAYS_ON == 1")[0].type == pe.TokenType.IDENT
    # Adjacent operators with zero whitespace verify exact pos += len advances (kills M0618-M0692)
    for expr, exp_types in [
        ("a NOT_IN(1)", [pe.TokenType.IDENT, pe.TokenType.NOT_IN, pe.TokenType.LPAREN, pe.TokenType.INTEGER, pe.TokenType.RPAREN]),
        ("a NOT_EXISTS)b", [pe.TokenType.IDENT, pe.TokenType.NOT_EXISTS, pe.TokenType.RPAREN, pe.TokenType.IDENT]),
        ("a GREATER_OR_EQUAL(1)", [pe.TokenType.IDENT, pe.TokenType.GREATER_OR_EQUAL, pe.TokenType.LPAREN, pe.TokenType.INTEGER, pe.TokenType.RPAREN]),
        ("a LESS_OR_EQUAL(1)", [pe.TokenType.IDENT, pe.TokenType.LESS_OR_EQUAL, pe.TokenType.LPAREN, pe.TokenType.INTEGER, pe.TokenType.RPAREN]),
        ("a GREATER_THAN(1)", [pe.TokenType.IDENT, pe.TokenType.GREATER_THAN, pe.TokenType.LPAREN, pe.TokenType.INTEGER, pe.TokenType.RPAREN]),
        ("a LESS_THAN(1)", [pe.TokenType.IDENT, pe.TokenType.LESS_THAN, pe.TokenType.LPAREN, pe.TokenType.INTEGER, pe.TokenType.RPAREN]),
        ("a NOT_EQUALS(1)", [pe.TokenType.IDENT, pe.TokenType.NOT_EQUALS, pe.TokenType.LPAREN, pe.TokenType.INTEGER, pe.TokenType.RPAREN]),
        ("a EQUALS(1)", [pe.TokenType.IDENT, pe.TokenType.EQUALS, pe.TokenType.LPAREN, pe.TokenType.INTEGER, pe.TokenType.RPAREN]),
        ("a==1", [pe.TokenType.IDENT, pe.TokenType.EQUALS, pe.TokenType.INTEGER]),
        ("a=1", [pe.TokenType.IDENT, pe.TokenType.EQUALS, pe.TokenType.INTEGER]),
        ("(a)", [pe.TokenType.LPAREN, pe.TokenType.IDENT, pe.TokenType.RPAREN]),
        ("{1,2}", [pe.TokenType.LBRACE, pe.TokenType.INTEGER, pe.TokenType.COMMA, pe.TokenType.INTEGER, pe.TokenType.RBRACE]),
    ]:
        assert [t.type for t in pe.tokenize(expr)] == exp_types
    # Trailing escaped quote right before EOF (kills M0708)
    with pytest.raises(ValueError, match="Unterminated quoted string"):
        pe.tokenize('"\\"')
    # Integer starting at pos=0 and underscore boundary (kills M0746, M0747, M0760)
    assert pe.tokenize("1 == x")[0] == pe.Token(pe.TokenType.INTEGER, 1)
    with pytest.raises(ValueError, match=r"Unrecognized token at position 0: 1_a"):
        pe.tokenize("1_a")

    # FORALL token in string input (L771)
    assert pe.tokenize("FORALL x")[0].type == pe.TokenType.FORALL
    # Consume wrong expected token (exact separator kills M0794)
    with pytest.raises(ValueError, match=r"Expected token TokenType\.LPAREN, got TokenType\.IDENT"):
        pe.PredicateEvaluator.parse("CARD x")
    # FORALL string rejected with exact quantifier message (kills M0803)
    with pytest.raises(ValueError, match="Quantifiers \\(FORALL\\) are forbidden"):
        pe.PredicateEvaluator.parse("FORALL x")
    with pytest.raises(ValueError, match="Quantifiers \\(FORALL\\) are forbidden"):
        pe.PredicateEvaluator.parse("a == 1 AND FORALL")
    # TRUE parses to BoolLiteralNode(True) (kills M0840)
    assert pe.PredicateEvaluator.parse("TRUE") == pe.BoolLiteralNode(True)
    # Comma-separated set literal (kills M0878)
    assert pe.PredicateEvaluator.parse("x IN {1, 2}").canonical() == "(x IN {1, 2})"
    # Invalid operator after identifier (kills M0882)
    with pytest.raises(ValueError, match="Unexpected token in atom"):
        pe.PredicateEvaluator.parse("x AND 1")
    # Integer immediately followed by ident char falls through to unrecognized (L759->765)
    with pytest.raises(ValueError, match="Unrecognized token"):
        pe.tokenize("1abc")

    # Unterminated string & unrecognized char exact position + 10-char snippet (kills M0777)
    with pytest.raises(ValueError, match="Unterminated quoted string"):
        pe.tokenize('"abc')
    with pytest.raises(ValueError, match=r"Unrecognized token at position 2: @ 12345678$"):
        pe.tokenize("x @ 1234567890")
    # Negative number boundaries & lowercase "not in"
    assert [(t.type, t.value) for t in pe.tokenize("(-1)")] == [
        (pe.TokenType.LPAREN, "("), (pe.TokenType.INTEGER, -1), (pe.TokenType.RPAREN, ")")
    ]
    assert pe.tokenize("a not in {1}")[1].type == pe.TokenType.NOT_IN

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
    with pytest.raises(KeyError, match="Variable 'x' not defined in finite domain schema"):
        pe.PredicateEvaluator.evaluate_base(pe.PredicateEvaluator.parse("x == 1"), {})

    # Single-var CmpLiteralNode exact satisfying_assignments_count, domain_estimate, evaluated_assignments & UNSAT count==0
    sat_1v = pe.PredicateEvaluator.evaluate_base(
        pe.PredicateEvaluator.parse("x >= 2"),
        {"x": {"type": "Int", "domain": [1, 2, 3]}},
    )
    assert (sat_1v.base_result, sat_1v.domain_estimate, sat_1v.satisfying_assignments_count, sat_1v.satisfying_witness) == (pe.BaseResult.SAT, 3, 2, {"x": 2})
    unsat_1v = pe.PredicateEvaluator.evaluate_base(
        pe.PredicateEvaluator.parse("x > 9"),
        {"x": {"type": "Int", "domain": [1, 2]}},
    )
    assert (unsat_1v.base_result, unsat_1v.evaluated_assignments, unsat_1v.satisfying_assignments_count, unsat_1v.satisfying_witness) == (pe.BaseResult.UNSAT, 0, 0, None)
    # Top-level AndNode prunes immediately without residual enumeration (kills M0905, M0912, M0914)
    unsat_and = pe.PredicateEvaluator.evaluate_base(
        pe.PredicateEvaluator.parse("x == 1 AND x == 2"),
        {"x": {"type": "Int", "domain": [1, 2]}},
    )
    assert (unsat_and.base_result, unsat_and.evaluated_assignments, unsat_and.satisfying_assignments_count) == (pe.BaseResult.UNSAT, 0, 0)
    # Single-var CmpLiteralNode AND FALSE must be UNSAT (kills M0922)
    assert pe.PredicateEvaluator.evaluate_base(
        pe.PredicateEvaluator.parse("x == 1 AND FALSE"),
        {"x": {"type": "Int", "domain": [1, 2]}},
    ).base_result == pe.BaseResult.UNSAT
    # Cross-variable AndNode MUST NOT take closed-form fast path (kills M0918)
    sat_and_cv = pe.PredicateEvaluator.evaluate_base(
        pe.PredicateEvaluator.parse("x == 1 AND x == y"),
        {"x": {"type": "Int", "domain": [1, 2]}, "y": {"type": "Int", "domain": [1]}},
    )
    assert (sat_and_cv.base_result, sat_and_cv.evaluated_assignments, sat_and_cv.satisfying_witness) == (pe.BaseResult.SAT, 1, {"x": 1, "y": 1})
    # OrNode / NotNode cross-variable collection prevents closed-form fast path (kills M0953, M0955)
    assert pe.PredicateEvaluator.evaluate_base(
        pe.PredicateEvaluator.parse("(x == 1) OR (x == y)"),
        {"x": {"type": "Int", "domain": [1]}, "y": {"type": "Int", "domain": [2]}},
    ).base_result == pe.BaseResult.SAT
    assert pe.PredicateEvaluator.evaluate_base(
        pe.PredicateEvaluator.parse("NOT (x == y)"),
        {"x": {"type": "Int", "domain": [1]}, "y": {"type": "Int", "domain": [2]}},
    ).evaluated_assignments == 1

    # Budget exhausted -> INCONCLUSIVE
    inc = pe.PredicateEvaluator.evaluate_base(
        pe.PredicateEvaluator.parse("x == y"),
        {"x": {"type": "Int", "domain": [1, 2]}, "y": {"type": "Int", "domain": [1, 2]}},
        budget=0,
    )
    assert inc.base_result == pe.BaseResult.INCONCLUSIVE and inc.budget_exhausted is True

    # Cross-variable SAT and UNSAT exact evaluated_assignments & satisfying_assignments_count (kills M0930, M0937, M0940, M0944)
    sat_cv = pe.PredicateEvaluator.evaluate_base(
        pe.PredicateEvaluator.parse("x == y"),
        {"x": {"type": "Int", "domain": [1, 2]}, "y": {"type": "Int", "domain": [2, 3]}},
    )
    assert (sat_cv.base_result, sat_cv.evaluated_assignments, sat_cv.satisfying_witness, sat_cv.satisfying_assignments_count) == (
        pe.BaseResult.SAT, 3, {"x": 2, "y": 2}, 1
    )
    unsat_cv = pe.PredicateEvaluator.evaluate_base(
        pe.PredicateEvaluator.parse("x == y"),
        {"x": {"type": "Int", "domain": [1]}, "y": {"type": "Int", "domain": [2]}},
    )
    assert (unsat_cv.base_result, unsat_cv.evaluated_assignments, unsat_cv.satisfying_assignments_count) == (pe.BaseResult.UNSAT, 1, 0)

    # Classify schema changes (added var, retyped, widened) with exact reasons
    with pytest.raises(ValueError, match="new_pred is required"):
        pe.PredicateEvaluator.classify(new_pred=None)
    c_vs = pe.PredicateEvaluator.classify("TRUE", "TRUE", old_schema={"x": {"type": "Int", "domain": [1]}}, new_schema={})
    assert (c_vs.classification, c_vs.reason) == (pe.Classification.WEAKENING, "Variable set changed between schemas")
    c_rt = pe.PredicateEvaluator.classify("TRUE", "TRUE", old_schema={"x": {"type": "Int", "domain": [1]}}, new_schema={"x": {"type": "Bool"}})
    assert (c_rt.classification, c_rt.reason) == (pe.Classification.WEAKENING, "Variable 'x' retyped from Int to Bool")
    # Base Node ABC methods raise NotImplementedError (L292, L295, L298)
    base_node = pe.Node()
    with pytest.raises(NotImplementedError):
        base_node.canonical()
    with pytest.raises(NotImplementedError):
        base_node.free_variables()
    with pytest.raises(NotImplementedError):
        base_node.evaluate({})

    # Classify with widened and equal schema domains (L1099->1115, L1108->1099)
    c_wd = pe.PredicateEvaluator.classify("TRUE", "TRUE", old_schema={"x": {"type": "Int", "domain": [1]}}, new_schema={"x": {"type": "Int", "domain": [1, 2]}})
    assert (c_wd.classification, c_wd.reason) == (pe.Classification.WEAKENING, "Variable 'x' domain widened")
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

    # Single-predicate TAUTOLOGY, CONTRADICTORY, UNCLASSIFIED (contingent & inconclusive) + exact queries
    s_int = {"x": {"type": "Int", "domain": [1, 2]}}
    c_taut = pe.PredicateEvaluator.classify(None, "x >= 1", s_int)
    assert c_taut.classification == pe.Classification.TAUTOLOGY
    assert c_taut.queries == ({"query": "NOT((x GREATER_OR_EQUAL 1))", "base_result": "UNSAT"}, {"query": "(x GREATER_OR_EQUAL 1)", "base_result": "SAT"})
    assert pe.PredicateEvaluator.classify(None, "x > 5", s_int).classification == pe.Classification.CONTRADICTORY
    # Classify with target_schema=None (kills M0958) & partial INCONCLUSIVE (kills M0993, M0994, M0997, M1012, M1013, M1016)
    assert pe.PredicateEvaluator.classify(None, "TRUE").classification == pe.Classification.TAUTOLOGY
    assert pe.PredicateEvaluator.classify(None, "x == 1", s_int, budget=0).classification == pe.Classification.UNCLASSIFIED
    # Force one INCONCLUSIVE and one UNSAT/SAT (kills M0993/994/997 and M1012/1013/1016)
    assert pe.PredicateEvaluator.classify(None, "x == 1 AND x == 2", s_int, budget=0).classification == pe.Classification.UNCLASSIFIED
    assert pe.PredicateEvaluator.classify("x == 1 AND x == 2", "TRUE", s_int, budget=0).classification == pe.Classification.UNCLASSIFIED
    assert pe.PredicateEvaluator.classify(
        "x == 1 AND y == 2", "x == y",
        {"x": {"type": "Int", "domain": [1, 2]}, "y": {"type": "Int", "domain": [1, 2]}},
        budget=1,
    ).classification == pe.Classification.UNCLASSIFIED
    assert pe.PredicateEvaluator.classify(None, "x == 1", s_int).classification == pe.Classification.UNCLASSIFIED

    # Old vs New: EQUIVALENT, TIGHTENING, WEAKENING, INCONCLUSIVE + exact queries
    c_eq = pe.PredicateEvaluator.classify("x == 1", "x < 2", s_int)
    assert c_eq.classification == pe.Classification.EQUIVALENT
    assert c_eq.queries == (
        {"query": "((x LESS_THAN 2) AND NOT((x EQUALS 1)))", "base_result": "UNSAT"},
        {"query": "((x EQUALS 1) AND NOT((x LESS_THAN 2)))", "base_result": "UNSAT"},
    )
    assert pe.PredicateEvaluator.classify("x >= 1", "x == 1", s_int).classification == pe.Classification.TIGHTENING
    assert pe.PredicateEvaluator.classify("x == 1", "x >= 1", s_int).classification == pe.Classification.WEAKENING
    assert pe.PredicateEvaluator.classify("x == 1", "x >= 1", s_int, budget=0).classification == pe.Classification.UNCLASSIFIED

    # map_to_gate_output full matrix across all 3 consumers with exact must_id & detail
    g_bogus = pe.map_to_gate_output(consumer="bogus")
    assert (g_bogus.state, g_bogus.must_id, g_bogus.detail) == (GateState.MISSING, "PD-F2-001", "Unsupported consumer: 'bogus'")
    g_empty = pe.map_to_gate_output()
    assert (g_empty.state, g_empty.must_id, g_empty.detail) == (GateState.MISSING, "PD-F2-001", "Missing evaluation results")
    for cls_val, (exp_wc, mid_wc), (exp_f1, mid_f1), (exp_p3, mid_p3) in [
        (pe.Classification.EQUIVALENT, (GateState.SATISFIED, None), (GateState.MISSING, "PD-F1-004"), (GateState.MISSING, "PD-CH2-020")),
        (pe.Classification.TIGHTENING, (GateState.SATISFIED, None), (GateState.MISSING, "PD-F1-004"), (GateState.MISSING, "PD-CH2-020")),
        (pe.Classification.WEAKENING, (GateState.BLOCKED_ON_HUMAN, "PD-F1-005"), (GateState.MISSING, "PD-F1-004"), (GateState.MISSING, "PD-CH2-020")),
        (pe.Classification.TAUTOLOGY, (GateState.BLOCKED_ON_HUMAN, "PD-F1-005"), (GateState.MISSING, "PD-F1-004"), (GateState.SATISFIED, None)),
        (pe.Classification.CONTRADICTORY, (GateState.BLOCKED_ON_HUMAN, "PD-F1-005"), (GateState.MISSING, "PD-F1-004"), (GateState.MISSING, "PD-CH2-020")),
        (pe.Classification.UNCLASSIFIED, (GateState.BLOCKED_ON_HUMAN, "PD-F1-005"), (GateState.BLOCKED_ON_HUMAN, "PD-F1-004"), (GateState.BLOCKED_ON_HUMAN, "PD-CH2-020")),
    ]:
        ce = pe.ClassificationEvaluation(cls_val)
        gw = pe.map_to_gate_output(class_res=ce, consumer="weakening_control")
        gf = pe.map_to_gate_output(class_res=ce, consumer="f1_adequacy")
        gp = pe.map_to_gate_output(class_res=ce, consumer="p3_invariant")
        assert (gw.state, gw.must_id) == (exp_wc, mid_wc)
        assert (gf.state, gf.must_id) == (exp_f1, mid_f1)
        assert (gp.state, gp.must_id) == (exp_p3, mid_p3)
    assert pe.map_to_gate_output(class_res=pe.ClassificationEvaluation(pe.Classification.EQUIVALENT), consumer="f1_adequacy").detail == "Classification 'EQUIVALENT' has no decision for f1_adequacy"
    assert pe.map_to_gate_output(class_res=pe.ClassificationEvaluation(pe.Classification.EQUIVALENT), consumer="p3_invariant").detail == "Classification 'EQUIVALENT' has no decision for p3_invariant"
    assert pe.map_to_gate_output(class_res=pe.ClassificationEvaluation(pe.Classification.TAUTOLOGY), consumer="f1_adequacy").detail is None
    assert pe.map_to_gate_output(class_res=pe.ClassificationEvaluation(pe.Classification.CONTRADICTORY), consumer="f1_adequacy").detail is None
    assert pe.map_to_gate_output(class_res=pe.ClassificationEvaluation(pe.Classification.CONTRADICTORY), consumer="p3_invariant").detail is None
    assert pe.map_to_gate_output(class_res=pe.ClassificationEvaluation(pe.Classification.WEAKENING), consumer="weakening_control", authoritative_approval="APR-1").state == GateState.SATISFIED
    # Approval MUST NOT override UNCLASSIFIED (kills M1064)
    assert pe.map_to_gate_output(class_res=pe.ClassificationEvaluation(pe.Classification.UNCLASSIFIED), consumer="weakening_control", authoritative_approval="APR-1").state == GateState.BLOCKED_ON_HUMAN

    for br, (exp_p3, mid_p3), (exp_f1, mid_f1), (exp_wc, mid_wc) in [
        (pe.BaseResult.SAT, (GateState.SATISFIED, None), (GateState.SATISFIED, None), (GateState.MISSING, "PD-F1-005")),
        (pe.BaseResult.UNSAT, (GateState.MISSING, "PD-CH2-020"), (GateState.MISSING, "PD-F1-004"), (GateState.MISSING, "PD-F1-005")),
        (pe.BaseResult.INCONCLUSIVE, (GateState.BLOCKED_ON_HUMAN, "PD-CH2-020"), (GateState.BLOCKED_ON_HUMAN, "PD-F1-004"), (GateState.BLOCKED_ON_HUMAN, "PD-F1-005")),
    ]:
        be = pe.BaseEvaluation(br, "d", 1)
        gp = pe.map_to_gate_output(eval_res=be, consumer="p3_invariant")
        gf = pe.map_to_gate_output(eval_res=be, consumer="f1_adequacy")
        gw = pe.map_to_gate_output(eval_res=be, consumer="weakening_control")
        assert (gp.state, gp.must_id) == (exp_p3, mid_p3)
        assert (gf.state, gf.must_id) == (exp_f1, mid_f1)
        assert (gw.state, gw.must_id) == (exp_wc, mid_wc)
    assert pe.map_to_gate_output(eval_res=pe.BaseEvaluation(pe.BaseResult.SAT, "d", 1), consumer="weakening_control").detail == "BaseResult 'SAT' cannot decide weakening control without classification"


def test_evaluate_predicate_input_and_f2_evaluators_all_branches() -> None:
    assert pe.evaluate_predicate_input("bad").error == "Predicate input specification must be a mapping"  # type: ignore[arg-type]
    for rk in ("requirement_ref", "constraint_ref", "acceptance_contract_ref", "verification_step_ref"):
        r_ref = pe.evaluate_predicate_input({rk: "r1"})
        assert (r_ref.gate_output.state, r_ref.gate_output.must_id, r_ref.gate_output.detail) == (
            GateState.MISSING, "PD-F2-007", "Missing required frozen binding resolver"
        )
    assert pe.evaluate_predicate_input({"requirement_ref": "r1"}, resolver={}).gate_output.must_id == "PD-F2-007"
    assert pe.evaluate_predicate_input({}).error == "Missing predicate input or input_tokens"

    # Domain widening without predicate (only old_domain falls through to missing predicate)
    assert pe.evaluate_predicate_input({"old_domain": {"x": [1]}}).error == "Missing predicate input or input_tokens"
    r_dw = pe.evaluate_predicate_input({"old_domain": {"x": [1]}, "new_domain": {"x": [1, 2]}})
    assert r_dw.outcome == pe.EvaluationOutcome.VERIFIED and r_dw.gate_output.state == GateState.BLOCKED_ON_HUMAN

    # Old/new comparison missing schema / bad schema / bounded_domain key / valid / only old_predicate
    assert pe.evaluate_predicate_input({"old_predicate": "x == 1"}).error == "Missing predicate input or input_tokens"
    r_cmp_miss = pe.evaluate_predicate_input({"old_predicate": "x == 1", "new_predicate": "x >= 1"})
    assert r_cmp_miss.gate_output.must_id == "PD-F2-002" and r_cmp_miss.error == "Predicate comparison requires declared finite schema"
    r_cmp_bad = pe.evaluate_predicate_input({"old_predicate": "x == 1", "new_predicate": "x >= 1", "schema": {"x": {"type": "Bad"}}})
    assert r_cmp_bad.gate_output.must_id == "PD-F2-002" and r_cmp_bad.error.startswith("Schema finite domain error:")
    r_cmp = pe.evaluate_predicate_input({"old_predicate": "x == 1", "new_predicate": "x >= 1", "bounded_domain": {"x": [1, 2]}}, consumer="weakening_control")
    assert r_cmp.classification.classification == pe.Classification.WEAKENING
    r_cmp_ok = pe.evaluate_predicate_input({"old_predicate": "x == 1", "new_predicate": "x >= 1", "schema": {"x": [1, 2]}, "authoritative_approval": "APR-1"}, consumer="weakening_control")
    assert r_cmp_ok.gate_output.state == GateState.SATISFIED
    # evaluation_budget_assignments=0 in comparison yields UNCLASSIFIED (kills M1270)
    r_cmp_b0 = pe.evaluate_predicate_input({"old_predicate": "x == 1", "new_predicate": "x >= 1", "schema": {"x": [1, 2]}, "evaluation_budget_assignments": 0}, consumer="weakening_control")
    assert r_cmp_b0.classification.classification == pe.Classification.UNCLASSIFIED

    # Temporal / parse error / free var without schema / bad schema
    assert pe.evaluate_predicate_input({"predicate": "ALWAYS x == 1"}).gate_output.state == GateState.BLOCKED_ON_HUMAN
    r_pe = pe.evaluate_predicate_input({"predicate": "???"})
    assert r_pe.gate_output.must_id == "PD-F2-001" and r_pe.error.startswith("Parse failure:")
    assert pe.evaluate_predicate_input({"predicate": "x == 1"}).error == "Predicate has free variables without declared schema"
    assert "Schema finite domain error" in (pe.evaluate_predicate_input({"predicate": "x == 1", "schema": {"x": {"type": "Bad"}}}).error or "")

    # TRUE / FALSE / UNSAT queries & optimized mismatch & f1_adequacy tautology check
    r_tr = pe.evaluate_predicate_input({"predicate": "TRUE"})
    assert r_tr.classification.queries == ({"query": "FALSE", "base_result": "UNSAT"},)
    r_un = pe.evaluate_predicate_input({"predicate": "x > 5", "schema": {"x": [1, 2]}})
    assert r_un.classification.queries == ({"query": "(x GREATER_THAN 5)", "base_result": "UNSAT"},)
    r_unc = pe.evaluate_predicate_input({"predicate": "x == y", "schema": {"x": [1], "y": [1]}, "residual_enumerator_completed": False})
    assert r_unc.base.base_result == pe.BaseResult.INCONCLUSIVE
    r_opt = pe.evaluate_predicate_input({"predicate": "x == 1", "schema": {"x": [1]}, "optimized_result": "UNSAT"})
    assert r_opt.error == "Optimized/reference evaluation mismatch"
    assert r_opt.gate_output.detail == "Optimized result 'UNSAT' disagrees with reference result 'SAT'"
    r_f1_taut = pe.evaluate_predicate_input({"predicate": "x >= 1", "schema": {"x": [1, 2]}}, consumer="f1_adequacy")
    assert r_f1_taut.classification.classification == pe.Classification.TAUTOLOGY
    assert r_f1_taut.gate_output.state == GateState.MISSING
    r_p3_taut = pe.evaluate_predicate_input({"predicate": "x >= 1", "schema": {"x": [1, 2]}}, consumer="p3_invariant")
    assert r_p3_taut.classification is None and r_p3_taut.gate_output.state == GateState.SATISFIED

    # PD-F2-003, PD-F2-004, PD-F2-006 exact must_id & detail assertions
    r_f3_auth = pe.evaluate_pd_f2_003_reference_evaluator_budget({"base_result": "SAT"}, authority="AGENT")
    assert (r_f3_auth.state, r_f3_auth.must_id, r_f3_auth.detail) == (GateState.MISSING, "PD-F2-003", "Caller lacks qualified evaluator authority")
    r_f3_none = pe.evaluate_pd_f2_003_reference_evaluator_budget(None, authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert (r_f3_none.state, r_f3_none.must_id, r_f3_none.detail) == (GateState.MISSING, "PD-F2-003", "Omitted or invalid evidence mapping")
    r_f3_mbr = pe.evaluate_pd_f2_003_reference_evaluator_budget({}, authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert (r_f3_mbr.state, r_f3_mbr.must_id, r_f3_mbr.detail) == (GateState.MISSING, "PD-F2-003", "Missing base_result in reference evaluation")
    r_f3_bad = pe.evaluate_pd_f2_003_reference_evaluator_budget({"base_result": "BAD"}, authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert (r_f3_bad.state, r_f3_bad.must_id, r_f3_bad.detail) == (GateState.MISSING, "PD-F2-003", "Invalid base_result: 'BAD'")
    r_f3_inc = pe.evaluate_pd_f2_003_reference_evaluator_budget({"base_result": "INCONCLUSIVE", "assignments_evaluated": 10, "budget_limit": 10}, authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert (r_f3_inc.state, r_f3_inc.must_id, r_f3_inc.detail) == (GateState.SATISFIED, "PD-F2-003", "Reference evaluator returned INCONCLUSIVE on budget exhaustion")
    r_f3_s0 = pe.evaluate_pd_f2_003_reference_evaluator_budget({"base_result": "SAT", "satisfying_assignment_found": False}, authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert (r_f3_s0.must_id, r_f3_s0.detail) == ("PD-F2-003", "SAT returned without satisfying bounded assignment")
    r_f3_s1 = pe.evaluate_pd_f2_003_reference_evaluator_budget({"base_result": "SAT", "assignments_evaluated": 5, "satisfying_assignment_found": True, "valid_satisfying_assignment": True}, authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert (r_f3_s1.must_id, r_f3_s1.detail) == ("PD-F2-003", "SAT returned for satisfying bounded assignment")
    r_f3_u0 = pe.evaluate_pd_f2_003_reference_evaluator_budget({"base_result": "UNSAT", "complete_search": False, "complete_bounded_evaluation": False}, authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert (r_f3_u0.must_id, r_f3_u0.detail) == ("PD-F2-003", "UNSAT returned without complete bounded evaluation")
    r_f3_u1 = pe.evaluate_pd_f2_003_reference_evaluator_budget({"base_result": "UNSAT", "complete_search": True}, authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert (r_f3_u1.must_id, r_f3_u1.detail) == ("PD-F2-003", "UNSAT returned after complete bounded evaluation")
    r_f3_bf1 = pe.evaluate_pd_f2_003_reference_evaluator_budget({"base_result": "SAT", "satisfying_assignment_found": "yes"}, authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert (r_f3_bf1.state, r_f3_bf1.must_id) == (GateState.MISSING, "PD-F2-003")
    r_f3_bf2 = pe.evaluate_pd_f2_003_reference_evaluator_budget({"base_result": "UNSAT", "complete_search": "yes"}, authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert (r_f3_bf2.state, r_f3_bf2.must_id) == (GateState.MISSING, "PD-F2-003")
    assert pe.evaluate_pd_f2_003_reference_evaluator_budget({"base_result": "UNSAT", "complete_bounded_evaluation": True}, authority=QUALIFIED_EVALUATOR_BOUNDARY).detail == "UNSAT returned after complete bounded evaluation"
    r_f3_inc_ok = pe.evaluate_pd_f2_003_reference_evaluator_budget({"base_result": "INCONCLUSIVE", "complete_search": False}, authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert (r_f3_inc_ok.state, r_f3_inc_ok.must_id, r_f3_inc_ok.detail) == (GateState.SATISFIED, "PD-F2-003", "Reference evaluator budget rules verified")

    r_f4_auth = pe.evaluate_pd_f2_004_predicate_classification_domains({"classification": "TAUTOLOGY"}, authority="AGENT")
    assert (r_f4_auth.state, r_f4_auth.must_id, r_f4_auth.detail) == (GateState.MISSING, "PD-F2-004", "Caller lacks qualified evaluator authority")
    r_f4_none = pe.evaluate_pd_f2_004_predicate_classification_domains(None, authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert (r_f4_none.state, r_f4_none.must_id, r_f4_none.detail) == (GateState.MISSING, "PD-F2-004", "Omitted or invalid evidence mapping")
    r_f4_mc = pe.evaluate_pd_f2_004_predicate_classification_domains({}, authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert (r_f4_mc.state, r_f4_mc.must_id, r_f4_mc.detail) == (GateState.MISSING, "PD-F2-004", "Missing classification")
    r_f4_uc = pe.evaluate_pd_f2_004_predicate_classification_domains({"classification": "WEIRD"}, authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert (r_f4_uc.state, r_f4_uc.must_id, r_f4_uc.detail) == (GateState.MISSING, "PD-F2-004", "Unregistered classification: 'WEIRD'")
    assert pe.evaluate_pd_f2_004_predicate_classification_domains({"classification": "EQUIVALENT", "declared_bounded_domain_matched": True}, authority=QUALIFIED_EVALUATOR_BOUNDARY).state == GateState.SATISFIED

    r_f6_auth = pe.evaluate_pd_f2_006_f2_adapter_differential_match({}, authority="AGENT")
    assert (r_f6_auth.state, r_f6_auth.must_id, r_f6_auth.detail) == (GateState.MISSING, "PD-F2-006", "Caller lacks qualified evaluator authority")
    r_f6_none = pe.evaluate_pd_f2_006_f2_adapter_differential_match(None, authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert (r_f6_none.state, r_f6_none.must_id, r_f6_none.detail) == (GateState.MISSING, "PD-F2-006", "Omitted or invalid evidence mapping")
    r_f6_bex_bad = pe.evaluate_pd_f2_006_f2_adapter_differential_match({"budget_exhausted": True, "adapter_budget_result": "SAT"}, authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert (r_f6_bex_bad.state, r_f6_bex_bad.must_id, r_f6_bex_bad.detail) == (GateState.MISSING, "PD-F2-006", "Budget exhausted but adapter returned 'SAT' instead of INCONCLUSIVE")
    r_f6_bex_ok = pe.evaluate_pd_f2_006_f2_adapter_differential_match({"budget_exhausted": True, "adapter_budget_result": "INCONCLUSIVE"}, authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert (r_f6_bex_ok.state, r_f6_bex_ok.must_id, r_f6_bex_ok.detail) == (GateState.SATISFIED, "PD-F2-006", "Adapter correctly returned INCONCLUSIVE on budget exhaustion")
    r_f6_emp = pe.evaluate_pd_f2_006_f2_adapter_differential_match({"adapter_outputs": [], "reference_outputs": []}, authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert (r_f6_emp.state, r_f6_emp.must_id, r_f6_emp.detail) == (GateState.MISSING, "PD-F2-006", "Omitted or empty adapter or reference outputs")
    r_f6_f4 = pe.evaluate_pd_f2_006_f2_adapter_differential_match({"adapter_outputs": ["SAT"], "reference_outputs": ["SAT"], "uses_applicable_f4_budget": False}, authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert r_f6_f4.state == GateState.MISSING and r_f6_f4.must_id == "PD-F2-006"
    r_f6_ok = pe.evaluate_pd_f2_006_f2_adapter_differential_match({"adapter_outputs": ["SAT"], "reference_outputs": ["SAT"], "uses_applicable_f4_budget": True}, authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert (r_f6_ok.state, r_f6_ok.must_id, r_f6_ok.detail) == (GateState.SATISFIED, "PD-F2-006", "F2 adapter differential match verified")

    # evaluate_predicate_gate authority, empty items & non-Mapping exact must_id & detail
    r_g_auth = pe.evaluate_predicate_gate([], authority="AGENT")
    assert (r_g_auth.state, r_g_auth.must_id, r_g_auth.detail) == (GateState.MISSING, "PD-F2-001", "Caller lacks qualified evaluator authority")
    r_g_emp = pe.evaluate_predicate_gate([], authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert (r_g_emp.state, r_g_emp.must_id, r_g_emp.detail) == (GateState.MISSING, "PD-F2-001", "No predicate evidence provided")
    assert pe.evaluate_predicate_gate(["bad"], authority=QUALIFIED_EVALUATOR_BOUNDARY).detail == "Invalid evidence item"  # type: ignore[list-item]
    # Same-domain comparison calls PredicateEvaluator.classify("TRUE", "TRUE", ...) (kills M1243)
    r_same_dom = pe.evaluate_predicate_input({"old_domain": {"x": [1, 2]}, "new_domain": {"x": [1, 2]}})
    assert r_same_dom.outcome == pe.EvaluationOutcome.VERIFIED
    assert r_same_dom.gate_output.state == GateState.SATISFIED


def test_predicate_evaluator_m0761_tokenize_bounded_timeout_guard() -> None:
    """Bounded-timeout subprocess guard against infinite loop in tokenize identifier regex (kills M0761)."""
    env_t = dict(os.environ)
    src_p = str(REPO_ROOT / "src")
    env_t["PYTHONPATH"] = f"{src_p}{os.pathsep}{env_t['PYTHONPATH']}" if env_t.get("PYTHONPATH") else src_p
    try:
        proc_t = subprocess.run(
            [sys.executable, "-B", "-c", "from sclass.product.predicate_evaluator import tokenize; t=tokenize('x == 1'); assert len(t)==3 and t[0].value=='x'"],
            cwd=str(REPO_ROOT), env=env_t, timeout=5, capture_output=True, text=True, check=False,
        )
    except subprocess.TimeoutExpired:
        pytest.fail("tokenize('x == 1') hung (infinite loop)")
    assert proc_t.returncode == 0, f"{proc_t.stdout}\n{proc_t.stderr}"
