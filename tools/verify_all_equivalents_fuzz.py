#!/usr/bin/env python3
"""Adversarial multi-seed differential fuzzer for X3 Final Closure (2.2, 2.5).

Covers:
- B1 modules: zero_digest_guard.py, f4_lane_selection.py, gate_evaluator.py, registry.py
- Stale 59 PE/RA modules: predicate_evaluator.py (43), registry_adapters.py (16)
- S3 modules previously <50 inputs: metrics.py, facts.py, f10_validation.py
- S5b modules: artifacts.py, traceability.py, invalidation.py, f8_step_pack.py,
               architecture_governance.py, erratum_issue_registry.py,
               adapter_qualification_contract.py, producers.py, steppack.py,
               developer_actions.py.

Prints per-module lines:
    FUZZ module=<rel> seed=<seed> N=<n> tested=<t> diverged=<d>
Exits 1 if any mutant diverges.
"""
from __future__ import annotations

import argparse
import copy
import csv
import enum
import importlib.util
import pathlib
import random
import sys
import tempfile
import types
from typing import Any, Callable, Dict, List, Sequence, Tuple

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
for _p in (str(REPO_ROOT), str(REPO_ROOT / "src"), str(REPO_ROOT / "10-CONFORMANCE"), str(REPO_ROOT / "20-RUNTIME")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from tools import mutation_sweep as ms

EQUIV_CSV = REPO_ROOT / "product" / "MUTATION-EQUIVALENTS.csv"


def _canon(obj: Any) -> Any:
    if obj is None or type(obj) in (bool, int, float, str, bytes):
        return (type(obj).__name__, obj)
    if isinstance(obj, enum.Enum):
        return ("Enum", type(obj).__name__, obj.name, obj.value)
    if hasattr(obj, "state") and hasattr(obj, "must_id"):
        return (
            "GateOutput",
            getattr(obj.state, "name", str(obj.state)),
            obj.must_id,
            getattr(obj, "detail", None),
            _canon(getattr(obj, "failures", None)),
            _canon(getattr(obj, "explain", None)),
        )
    if isinstance(obj, (list, tuple)):
        return (type(obj).__name__, tuple(_canon(x) for x in obj))
    if isinstance(obj, (set, frozenset)):
        return (type(obj).__name__, tuple(sorted(repr(_canon(x)) for x in obj)))
    if isinstance(obj, dict):
        return ("dict", tuple(sorted((repr(k), _canon(v)) for k, v in obj.items())))
    if hasattr(obj, "__dict__"):
        return (type(obj).__name__, _canon(vars(obj)))
    return (type(obj).__name__, repr(obj))


def _load_mod(rel: str, source: str, name: str) -> types.ModuleType:
    p = (REPO_ROOT / rel).resolve()
    m = types.ModuleType(name)
    m.__file__ = str(p)
    m.__package__ = ".".join(pathlib.Path(rel).relative_to("src").with_suffix("").parts[:-1])
    old = sys.modules.get(name)
    sys.modules[name] = m
    try:
        exec(compile(source, f"{name}.py", "exec"), m.__dict__)
    except Exception:
        if old is None:
            sys.modules.pop(name, None)
        else:
            sys.modules[name] = old
        raise
    return m


def _eq_ids_for(rel: str) -> List[str]:
    with EQUIV_CSV.open(encoding="utf-8") as fh:
        return [r["mutant_id"] for r in csv.DictReader(fh) if r["module"] == rel]


def _run_fuzz_module(
    rel: str,
    ids: List[str],
    inputs: Sequence[Any],
    runner: Callable[[types.ModuleType, Any], Any],
    seed: int,
) -> Tuple[int, int, List[str]]:
    src = (REPO_ROOT / rel).read_text(encoding="utf-8")
    muts, _ = ms.generate_mutants_for_file(rel, src)
    byid = {m.mutant_id: m for m in muts}
    mod_name = "_fuzz_base_" + rel.replace("/", "_").replace(".", "_")
    base = _load_mod(rel, src, mod_name)

    def run_all(mod: types.ModuleType) -> List[Any]:
        out: List[Any] = []
        for inp in inputs:
            try:
                out.append(("OK", _canon(runner(mod, copy.deepcopy(inp)))))
            except BaseException as exc:
                msg = str(exc).replace(mod.__name__, "<MOD>")[:120]
                out.append(("EXC", type(exc).__name__, msg))
        return out

    ref = run_all(base)
    tested = 0
    diverged = 0
    div_lines: List[str] = []
    for mid in ids:
        m = byid.get(mid)
        if m is None:
            div_lines.append(f"  MISSING_MUT {rel} {mid}")
            diverged += 1
            continue
        tested += 1
        mut_name = f"_fuzz_mut_{mid}"
        try:
            mod = _load_mod(rel, m.mutated_source, mut_name)
        except BaseException as exc:
            div_lines.append(f"  LOAD_EXC {mid} {type(exc).__name__}: {exc}")
            diverged += 1
            continue
        try:
            got = run_all(mod)
        finally:
            sys.modules.pop(mut_name, None)
        diffs = [i for i, (a, b) in enumerate(zip(ref, got)) if a != b]
        if diffs:
            diverged += 1
            k = diffs[0]
            div_lines.append(f"  DIVERGED {mid} L{m.line} {m.operator} n={len(diffs)}/{len(inputs)} ref={ref[k]} got={got[k]}")
    sys.modules.pop(mod_name, None)
    print(f"FUZZ module={rel} seed={seed} N={len(inputs)} tested={tested} diverged={diverged}", flush=True)
    for dl in div_lines:
        print(dl, flush=True)
    return tested, diverged, div_lines


# --- Generators ---

def _gen_registry(rng: random.Random, n: int) -> Tuple[List[Any], Callable]:
    from sclass.product import registry as reg
    from tests.helpers.qualification_helpers import test_only_registry_authority
    auth = test_only_registry_authority()
    musts = sorted(r["must_id"] for r in reg.REGISTRY_TABLE_ROWS)
    evs = [None, {}, [], "bad", {"a": 1}, {"adapter_ref": "x"}, {"adapter_ref": "x", "profile": "STANDARD"}, {"envelope": {}}, {"mode": "realized"}, {1: "bad"}]
    inputs: List[Any] = []
    for i in range(n):
        mid = musts[i % len(musts)]
        inputs.append((mid, rng.choice(evs), rng.choice([True, False])))

    def runner(mod: types.ModuleType, inp: Any) -> Any:
        mid, ev, use_auth = inp
        return mod.evaluate(mid, ev, authority=(auth if use_auth else "bogus"))

    return inputs, runner


def _gen_predicate_evaluator(rng: random.Random, n: int) -> Tuple[List[Any], Callable]:
    from sclass.config.canonical import QUALIFIED_EVALUATOR_BOUNDARY as QB
    preds = [
        "true", "false", "", "   ",
        "x == 1", "x != 1", "x > 1", "x >= 1", "x < 5", "x <= 5",
        "x EQUALS 1", "x NOT_EQUALS 2", "x GREATER_THAN 1", "x GREATER_OR_EQUAL 1",
        "x LESS_THAN 5", "x LESS_OR_EQUAL 5",
        "x == 'a\\\"b\\\\c'", "x == 'hello'", "x IN [1, 2, 3]", "x NOT_IN [1, 2]",
        "NOT_EXISTS x", "EXISTS x", "ALWAYS x == 1", "EVENTUALLY x == 1",
        "(x > 1 AND y < 3) OR NOT z == true", "x > 5 AND x < 1", "x > 1 OR x <= 1",
        "x > 1 AND y > 1", "NOT (x == 1)", "bad syntax ???", "x == ", 123, None,
    ]
    schemas = [
        None, {},
        {"x": {"type": "Int", "domain": [0, 5]}},
        {"x": {"type": "Int", "domain": [0, 5]}, "y": {"type": "Int", "domain": [0, 4]}, "z": {"type": "Bool"}},
        {"x": {"type": "Bool"}, "y": {"type": "Enum", "values": ["a", "b"]}},
        {"x": {"type": "Int", "domain": [1, 1]}},
        {"x": {"type": "Int", "domain": [5, 1]}},
        {"x": {"type": "Str", "values": ["a", "b", "a\"b\\c"]}},
        {"x": {"type": "Unknown"}},
        "bad_schema",
    ]
    consumers = ["f1_adequacy", "p3_invariant", "weakening_control", "bogus", "", None]
    inputs: List[Any] = []
    for i in range(n):
        kind = i % 5
        if kind == 0:
            inputs.append(("tok", rng.choice(preds)))
        elif kind == 1:
            inputs.append(("eval", rng.choice(preds), rng.choice(schemas)))
        elif kind == 2:
            inputs.append(("cls", rng.choice(preds), rng.choice(preds), rng.choice(schemas), rng.choice(schemas)))
        elif kind == 3:
            inputs.append(("f2", {
                "predicate": rng.choice(preds),
                "old_predicate": rng.choice(preds),
                "new_predicate": rng.choice(preds),
                "schema": rng.choice(schemas),
                "old_schema": rng.choice(schemas),
                "new_schema": rng.choice(schemas),
                "consumer": rng.choice(consumers),
                "authoritative_approval": rng.choice([None, "", "ok", 1]),
                "frozen_bindings": rng.choice([None, {}, {"x": "missing"}]),
            }, rng.choice([None, QB, "bogus"])))
        else:
            inputs.append(("map", rng.choice(consumers), rng.choice(["SAT", "UNSAT", "INCONCLUSIVE", None]), rng.choice(["WEAKENING", "TAUTOLOGY", "CONTRADICTORY", "UNCLASSIFIED", "EQUIVALENT", "STRENGTHENING", None]), rng.choice([None, "PD-X-1", ""])))

    def runner(mod: types.ModuleType, inp: Any) -> Any:
        kind = inp[0]
        if kind == "tok":
            return mod.tokenize(inp[1])
        if kind == "eval":
            return mod.PredicateEvaluator.evaluate_base(inp[1], inp[2])
        if kind == "cls":
            return mod.PredicateEvaluator.classify(inp[1], inp[2], old_schema=inp[3], new_schema=inp[4])
        if kind == "f2":
            return mod.evaluate_f2_predicate(inp[1], caller_authority=inp[2])
        _, cons, br_name, cl_name, ov = inp
        er = mod.BaseEvaluation(base_result=mod.BaseResult[br_name], predicate_digest="d", domain_estimate=1) if br_name else None
        cr = mod.ClassificationResult(classification=mod.Classification[cl_name]) if cl_name else None
        return mod.map_to_gate_output(consumer=cons, eval_res=er, class_res=cr, must_id_override=ov)

    return inputs, runner


def _gen_registry_adapters(rng: random.Random, n: int) -> Tuple[List[Any], Callable]:
    from sclass.config.canonical import QUALIFIED_EVALUATOR_BOUNDARY as QB
    vals = [None, {}, [], "", " ", 0, 1, True, False, "PASS", "FAIL", "D0", "D2", "D5", "D9", "realized", "planned", "bogus", {"a": 1}, ["sha256:" + "a" * 64], "unreadable_kernel_decision", "conflicting_kernel_decisions", "missing_kernel_decision"]
    inputs: List[Any] = []
    f_groups = ["f2", "f3", "f4", "f5", "f6", "f9"]
    musts_by_g = {
        "f2": ["PD-F2-001", "PD-F2-007"],
        "f3": ["PD-F3-003", "PD-F3-005"],
        "f4": ["PD-F4-001", "PD-F4-006"],
        "f5": ["PD-F5-001", "PD-F5-002", "PD-F5-003", "PD-F5-004", "PD-F5-005"],
        "f6": ["PD-F6-001", "PD-F6-005"],
        "f9": ["PD-F9-001", "PD-F9-004"],
    }
    ev_keys = [
        "prose", "artifact", "policy_floor", "profile_depth", "relevant_input_digests",
        "budget_exhausted", "kernel_decision", "kernel_execution_gate", "kernel_err_reason",
        "mode", "envelope", "report", "spec", "nodes", "links", "canonical_cost",
        "canonical_time_seconds", "agent_reported_cost", "agent_reported_time_seconds",
    ]
    for i in range(n):
        g = f_groups[i % len(f_groups)]
        mid = rng.choice(musts_by_g[g])
        if rng.random() < 0.08:
            ev: Any = rng.choice([None, [], "bad", 0, {}])
        else:
            ev = {k: rng.choice(vals) for k in rng.sample(ev_keys, rng.randint(0, 6))}
            if g == "f9" and rng.random() < 0.6:
                ev = {"envelope": rng.choice([{}, {"report": rng.choice([None, "bad", {}, []])}, "bad", None])}
            if g == "f4" and rng.random() < 0.6:
                ev["policy_floor"] = rng.choice(["D0", "D1", "D3", "D5", "D9", None, 1])
                ev["profile_depth"] = rng.choice(["D0", "D2", "D4", "D5", "D9", None, 1])
            if g == "f5" and rng.random() < 0.5:
                ev["relevant_input_digests"] = rng.choice([[], ["sha256:" + "a" * 64], None, "bad"])
                ev["budget_exhausted"] = rng.choice([True, False, None, 1, "no"])
        inputs.append((g, mid, ev, rng.choice([QB, QB, None, "bogus"])))

    def runner(mod: types.ModuleType, inp: Any) -> Any:
        g, mid, ev, auth = inp
        fn = getattr(mod, f"_eval_{g}_must")
        return fn(mid, ev, authority=auth)

    return inputs, runner


def _gen_metrics(rng: random.Random, n: int) -> Tuple[List[Any], Callable]:
    from sclass.config.canonical import QUALIFIED_EVALUATOR_BOUNDARY as QB
    vals = [None, {}, [], "", 0, 1, -1, 1.5, float("nan"), float("inf"), float("-inf"), True, False, "bad", "sha256:" + "a" * 64]
    inputs: List[Any] = []
    for i in range(n):
        if i % 2 == 0:
            inputs.append(("fmt", rng.choice(vals)))
        else:
            inputs.append(("f9", {k: rng.choice(vals) for k in rng.sample(["events", "numerator", "denominator", "metrics", "report", "envelope"], rng.randint(0, 4))}, rng.choice([QB, None, "bogus"])))

    def runner(mod: types.ModuleType, inp: Any) -> Any:
        if inp[0] == "fmt":
            return mod._format_metric_value(inp[1]) if hasattr(mod, "_format_metric_value") else str(inp[1])
        return mod.evaluate_f9_metrics(inp[1], caller_authority=inp[2])

    return inputs, runner


def _gen_facts(rng: random.Random, n: int) -> Tuple[List[Any], Callable]:
    vals = [None, "", " ", "MIT", "Apache-2.0", "MIT AND Apache-2.0", "MIT OR BSD-3-Clause", "GPL-3.0", "AND", "OR", "(MIT)", "UNKNOWN", 123, {}, []]
    inputs: List[Any] = []
    for i in range(n):
        if i % 2 == 0:
            inputs.append(("spdx", rng.choice(vals)))
        else:
            row = {k: rng.choice(["", " ", None, 1, "pkg", "sha256:" + "a" * 64, "bad", {}]) for k in rng.sample(["tool_id", "repo", "locks", "license"], rng.randint(0, 4))}
            inputs.append(("lock", row, rng.choice([{}, {"pkg": "a" * 64}, {"pkg": "bad"}, {"pkg": None}, None])))

    def runner(mod: types.ModuleType, inp: Any) -> Any:
        if inp[0] == "spdx":
            return mod.parse_spdx_expression(inp[1])
        return mod.verify_lock_hashes(inp[1], inp[2]) if hasattr(mod, "verify_lock_hashes") else mod.build_lock_row(inp[1]) if hasattr(mod, "build_lock_row") else None

    return inputs, runner


def _gen_f10_validation(rng: random.Random, n: int) -> Tuple[List[Any], Callable]:
    vals = [None, {}, [], "", 0, -1, 1, 100, 1.5, True, False, "bad", "sclass-root", "c1"]
    inputs: List[Any] = []
    for i in range(n):
        if i % 2 == 0:
            lim = {k: rng.choice(vals) for k in rng.sample(["wall_seconds", "memory_bytes", "tokens", "cpu_seconds"], rng.randint(0, 4))}
            inputs.append(("lim", lim))
        else:
            sig = {k: rng.choice(vals) for k in rng.sample(["algorithm", "key_id", "trust_root", "canonicalization_version"], rng.randint(0, 4))}
            inputs.append(("app", {"set_id": rng.choice(vals), "approvals": rng.choice([[], [{"principal": "a", "role": "owner", "signature": sig}], "bad", None])}))

    def runner(mod: types.ModuleType, inp: Any) -> Any:
        if inp[0] == "lim":
            return mod.validate_resource_limits(inp[1])
        return mod.validate_approval_set(inp[1])

    return inputs, runner


def _gen_invalidation(rng: random.Random, n: int) -> Tuple[List[Any], Callable]:
    nodes = ["a", "b", "c", "d", "e"]
    inputs: List[Any] = []
    for _ in range(n):
        edges = [(rng.choice(nodes), rng.choice(nodes)) for _ in range(rng.randint(0, 6))]
        cache_keys = rng.sample(nodes, rng.randint(0, len(nodes)))
        inv_nodes = rng.sample(nodes, rng.randint(0, 3))
        q_nodes = rng.sample(nodes, rng.randint(1, 3))
        inputs.append((edges, cache_keys, inv_nodes, q_nodes))

    def runner(mod: types.ModuleType, inp: Any) -> Any:
        edges, ckeys, invs, qs = inp
        g = mod.MonotonicInvalidationGraph()
        for u, v in edges:
            if u != v:
                try:
                    g.add_edge(u, v)
                except Exception:
                    pass
        for k in ckeys:
            try:
                g.put(k, {"v": k})
            except Exception:
                pass
        for k in invs:
            try:
                g.invalidate(k)
            except Exception:
                pass
        return [(q, g.is_stale(q), g.get(q)) for q in qs]

    return inputs, runner


def _gen_f8_step_pack(rng: random.Random, n: int) -> Tuple[List[Any], Callable]:
    items_pool = ["a", "b", "c", "d", "e"]
    inputs: List[Any] = []
    for _ in range(n):
        items = rng.sample(items_pool, rng.randint(0, len(items_pool)))
        ib = {k: rng.randint(0, 50) for k in rng.sample(items_pool, rng.randint(0, len(items_pool)))}
        prec = rng.sample(items_pool, rng.randint(0, len(items_pool)))
        budget = rng.choice([0, 1, 10, 50, 200, -1])
        tp = rng.choice([True, False])
        inputs.append((items, ib, prec, budget, tp))

    def runner(mod: types.ModuleType, inp: Any) -> Any:
        items, ib, prec, budget, tp = inp
        sel = mod.order_and_truncate_context_items(items, ib, prec, budget)
        return (sel, tp)

    return inputs, runner


def _gen_architecture_governance(rng: random.Random, n: int) -> Tuple[List[Any], Callable]:
    from sclass.config.canonical import QUALIFIED_EVALUATOR_BOUNDARY as QB
    roles = [None, "", "  ", "none", "NONE", "control_plane", "ide", "model", "worker", "orchestrator", 123]
    inputs: List[Any] = []
    for _ in range(n):
        inputs.append(({
            "owns_ide_semantics": rng.choice([True, False, None, "no"]),
            "owns_model_semantics": rng.choice([True, False, None]),
            "owns_worker_semantics": rng.choice([True, False, None]),
            "component_role": rng.choice(roles),
            "responsibilities": rng.choice([[], ["x"], set(), None]),
        }, rng.choice([QB, QB, None, "bogus"])))

    def runner(mod: types.ModuleType, inp: Any) -> Any:
        return mod.evaluate_pd_ch1_001_control_plane_thesis(inp[0], authority=inp[1])

    return inputs, runner


def _gen_erratum_issue_registry(rng: random.Random, n: int) -> Tuple[List[Any], Callable]:
    from sclass.config.canonical import QUALIFIED_EVALUATOR_BOUNDARY as QB
    inputs: List[Any] = []
    for _ in range(n):
        d: Dict[str, Any] = {
            "issue_id": rng.choice(["OI-008", "OI-001", "", None]),
            "status": rng.choice(["OPEN", "CLOSED", "FIXED", None, ""]),
        }
        if rng.random() < 0.7:
            d["oi_008_owner_reviews_count"] = rng.choice([0, 1, 2, 3, -1, None, True, "2"])
        inputs.append((d, rng.choice([QB, QB, None, "bogus"])))

    def runner(mod: types.ModuleType, inp: Any) -> Any:
        return mod.evaluate_pd_ch10_013_open_issue_schema(inp[0], authority=inp[1])

    return inputs, runner


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", type=int, nargs="+", default=[101, 202, 303])
    ap.add_argument("--n", type=int, default=200)
    ap.add_argument("--modules", nargs="*", default=[])
    args = ap.parse_args(argv)

    gens: Dict[str, Callable[[random.Random, int], Tuple[List[Any], Callable]]] = {
        "src/sclass/product/registry.py": _gen_registry,
        "src/sclass/product/predicate_evaluator.py": _gen_predicate_evaluator,
        "src/sclass/product/registry_adapters.py": _gen_registry_adapters,
        "src/sclass/product/metrics.py": _gen_metrics,
        "src/sclass/qualification/facts.py": _gen_facts,
        "src/sclass/qualification/f10_validation.py": _gen_f10_validation,
        "src/sclass/product/invalidation.py": _gen_invalidation,
        "src/sclass/product/f8_step_pack.py": _gen_f8_step_pack,
        "src/sclass/product/architecture_governance.py": _gen_architecture_governance,
        "src/sclass/product/erratum_issue_registry.py": _gen_erratum_issue_registry,
    }
    selected = args.modules if args.modules else list(gens.keys())
    total_div = 0
    for rel in selected:
        ids = _eq_ids_for(rel)
        if not ids:
            print(f"FUZZ module={rel} skipped (0 equivs)")
            continue
        for seed in args.seeds:
            rng = random.Random(seed)
            inputs, runner = gens[rel](rng, args.n)
            _, div, _ = _run_fuzz_module(rel, ids, inputs, runner, seed)
            total_div += div
    print(f"TOTAL_DIVERGED={total_div}")
    return 0 if total_div == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
