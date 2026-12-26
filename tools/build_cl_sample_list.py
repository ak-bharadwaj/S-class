#!/usr/bin/env python3
"""Generate product/CL-SAMPLE-LIST.csv for W7 independent CL verification.

Selects with random.Random(20261226):
- Exactly 50 EQUIV rows stratified:
    >=5 S3, >=5 S4, >=5 S5a, >=10 S5b, >=5 B1, >=5 predicate_evaluator/registry_adapters
    (preferring SHADOWED-DEAD-CODE and EQUIVALENT-CONDITIONAL rows)
- Exactly 50 KILL rows stratified across all 61 modules
    (preferring mutants killed by a single test per cov_map.json).
"""
from __future__ import annotations

import argparse
import collections
import csv
import json
import pathlib
import random
from typing import Dict, List, Set

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
SEED = 20261226

B1_MODS = frozenset({
    "src/sclass/product/gate.py",
    "src/sclass/product/gate_cache.py",
    "src/sclass/product/gate_evaluator.py",
    "src/sclass/product/registry.py",
    "src/sclass/product/registry_single_dict_keys.py",
    "src/sclass/guidance/zero_digest_guard.py",
    "src/sclass/reference_impl/gate.py",
    "src/sclass/product/f4_lane_selection.py",
})
PE_RA_MODS = frozenset({
    "src/sclass/product/predicate_evaluator.py",
    "src/sclass/product/registry_adapters.py",
})
S3_MODS = frozenset({
    "src/sclass/product/trust_model.py",
    "src/sclass/qualification/conformance_runner.py",
    "src/sclass/product/metrics.py",
    "src/sclass/qualification/sandbox_runner.py",
    "src/sclass/qualification/facts.py",
    "src/sclass/qualification/f10_validation.py",
    "src/sclass/qualification/adapter_registry.py",
    "src/sclass/qualification/record_generator.py",
    "src/sclass/qualification/trust_keys.py",
    "src/sclass/qualification/contract_constants.py",
})
S4_MODS = frozenset({
    "src/sclass/mcp/wire/schemas.py",
    "src/sclass/mcp/wire/handlers.py",
    "src/sclass/mcp/wire/session.py",
    "src/sclass/mcp/wire/idempotency.py",
})
S5A_MODS = frozenset({
    "src/sclass/product/lifecycle_p0a.py",
    "src/sclass/product/lifecycle_p0b.py",
    "src/sclass/product/lifecycle_p1_p4.py",
    "src/sclass/product/lifecycle_p3a.py",
    "src/sclass/product/lifecycle_p3b.py",
    "src/sclass/product/lifecycle_p3c_p8_p10.py",
    "src/sclass/product/lifecycle_p5.py",
    "src/sclass/product/lifecycle_p6.py",
    "src/sclass/product/lifecycle_p7.py",
    "src/sclass/product/lifecycle_p11.py",
    "src/sclass/product/lifecycle_phase_admission.py",
    "src/sclass/product/claim_ledger.py",
    "src/sclass/product/performance_claims.py",
    "src/sclass/product/isolation_claims.py",
    "src/sclass/product/enforcement_workspace_gate.py",
    "src/sclass/product/wire_session_consequential_gate.py",
    "src/sclass/product/replay.py",
    "src/sclass/product/stratum_sampling_compatibility.py",
    "src/sclass/product/knowledge_package_quarantine.py",
    "src/sclass/product/execution_flow_testinput.py",
    "src/sclass/product/oss_qualification_playbook.py",
    "src/sclass/product/threat_eval_regression_gate.py",
})
S5B_MODS = frozenset({
    "src/sclass/product/adapter_qualification_contract.py",
    "src/sclass/product/artifacts.py",
    "src/sclass/product/traceability.py",
    "src/sclass/product/adapter_diff_spec_anchors.py",
    "src/sclass/product/architecture_governance.py",
    "src/sclass/guidance/steppack.py",
    "src/sclass/guidance/developer_actions.py",
    "src/sclass/guidance/producers.py",
    "src/sclass/guidance/provenance.py",
    "src/sclass/guidance/wire_producers.py",
    "src/sclass/product/f8_step_pack.py",
    "src/sclass/product/erratum_issue_registry.py",
    "src/sclass/product/invalidation.py",
    "src/sclass/product/context_resume_threats.py",
    "src/sclass/product/notification_skill_normalization.py",
})


def _bucket(mod: str) -> str:
    if mod in PE_RA_MODS:
        return "PE_RA"
    if mod in B1_MODS:
        return "B1"
    if mod in S3_MODS:
        return "S3"
    if mod in S4_MODS:
        return "S4"
    if mod in S5A_MODS:
        return "S5A"
    if mod in S5B_MODS:
        return "S5B"
    return "OTHER"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--results-csv", default=str(REPO_ROOT / "product" / "MUTATION-SWEEP-RESULTS.csv"))
    ap.add_argument("--equiv-csv", default=str(REPO_ROOT / "product" / "MUTATION-EQUIVALENTS.csv"))
    ap.add_argument("--cov-map", default="")
    ap.add_argument("--out-csv", default=str(REPO_ROOT / "product" / "CL-SAMPLE-LIST.csv"))
    args = ap.parse_args()

    rng = random.Random(SEED)
    print(f"CL_SAMPLE_SEED={SEED}")

    res_rows = list(csv.DictReader(pathlib.Path(args.results_csv).open(encoding="utf-8")))
    eq_rows = list(csv.DictReader(pathlib.Path(args.equiv_csv).open(encoding="utf-8")))
    res_by_id = {r["mutant_id"]: r for r in res_rows}
    cov_map: Dict[str, Dict[str, List[str]]] = (
        json.loads(pathlib.Path(args.cov_map).read_text(encoding="utf-8"))
        if args.cov_map and pathlib.Path(args.cov_map).is_file()
        else {}
    )

    # --- 50 EQUIV stratified ---
    quotas = [("S3", 5), ("S4", 5), ("S5A", 5), ("S5B", 10), ("B1", 5), ("PE_RA", 5)]
    by_b: Dict[str, List[Dict[str, str]]] = collections.defaultdict(list)
    for r in eq_rows:
        by_b[_bucket(r["module"])].append(r)

    def _pref_rank(r: Dict[str, str]) -> int:
        p = r["proof"]
        if "SHADOWED-DEAD-CODE" in p or "EQUIVALENT-CONDITIONAL" in p:
            return 0
        return 1

    picked_eq: List[Dict[str, str]] = []
    picked_eq_ids: Set[str] = set()
    for bname, q in quotas:
        pool = sorted(by_b[bname], key=lambda x: x["mutant_id"])
        pref = [x for x in pool if _pref_rank(x) == 0]
        rest = [x for x in pool if _pref_rank(x) == 1]
        rng.shuffle(pref)
        rng.shuffle(rest)
        ordered = pref + rest
        if len(ordered) < q:
            raise RuntimeError(f"Bucket {bname} has only {len(ordered)} equivs (< quota {q})")
        for r in ordered[:q]:
            picked_eq.append(r)
            picked_eq_ids.add(r["mutant_id"])

    # Fill remaining 15 EQUIV slots preferring SDC/CONDITIONAL then random across all remaining
    rem_pool = [r for r in eq_rows if r["mutant_id"] not in picked_eq_ids]
    rem_pref = sorted([r for r in rem_pool if _pref_rank(r) == 0], key=lambda x: x["mutant_id"])
    rem_rest = sorted([r for r in rem_pool if _pref_rank(r) == 1], key=lambda x: x["mutant_id"])
    rng.shuffle(rem_pref)
    rng.shuffle(rem_rest)
    for r in (rem_pref + rem_rest)[: (50 - len(picked_eq))]:
        picked_eq.append(r)
        picked_eq_ids.add(r["mutant_id"])
    assert len(picked_eq) == 50

    # --- 50 KILL stratified across 61 modules, preferring single-test kills ---
    killed_by_mod: Dict[str, List[Dict[str, str]]] = collections.defaultdict(list)
    for r in res_rows:
        if r["status"] == "KILLED":
            killed_by_mod[r["module"]].append(r)

    mods = sorted(killed_by_mod.keys())
    rng.shuffle(mods)
    chosen_mods = mods[:50]
    picked_kill: List[Dict[str, str]] = []
    for m in sorted(chosen_mods):
        pool = sorted(killed_by_mod[m], key=lambda x: x["mutant_id"])
        single = [r for r in pool if len(cov_map.get(m, {}).get(str(r["line"]), ())) == 1]
        if single:
            rng.shuffle(single)
            picked_kill.append(single[0])
        else:
            rng.shuffle(pool)
            picked_kill.append(pool[0])
    assert len(picked_kill) == 50

    out_rows = []
    for r in sorted(picked_eq, key=lambda x: (x["module"], int(x["line"]), x["mutant_id"])):
        rr = res_by_id[r["mutant_id"]]
        out_rows.append({
            "mutant_id": r["mutant_id"],
            "module": r["module"],
            "line": r["line"],
            "operator": r["operator"],
            "status": rr["status"],
            "kind": "EQUIV",
            "killing_test_or_proof": r["proof"],
        })
    for r in sorted(picked_kill, key=lambda x: (x["module"], int(x["line"]), x["mutant_id"])):
        out_rows.append({
            "mutant_id": r["mutant_id"],
            "module": r["module"],
            "line": r["line"],
            "operator": r["operator"],
            "status": r["status"],
            "kind": "KILL",
            "killing_test_or_proof": r["killing_test"],
        })

    out_p = pathlib.Path(args.out_csv)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    with out_p.open("w", encoding="utf-8", newline="\n") as fh:
        w = csv.DictWriter(
            fh,
            fieldnames=["mutant_id", "module", "line", "operator", "status", "kind", "killing_test_or_proof"],
            lineterminator="\n",
        )
        w.writeheader()
        w.writerows(out_rows)

    eq_buckets = collections.Counter(_bucket(r["module"]) for r in picked_eq)
    print(f"WROTE={out_p} total={len(out_rows)} equiv=50 kill=50")
    print(f"EQUIV_BUCKETS={dict(sorted(eq_buckets.items()))}")
    print(f"EQUIV_SDC_OR_COND={sum(1 for r in picked_eq if _pref_rank(r) == 0)}")
    print(f"KILL_UNIQUE_MODULES={len({r['module'] for r in picked_kill})}")
    single_k = sum(1 for r in picked_kill if len(cov_map.get(r["module"], {}).get(str(r["line"]), ())) == 1)
    print(f"KILL_SINGLE_TEST_LINES={single_k}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
