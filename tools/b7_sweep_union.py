#!/usr/bin/env python3
"""CL-supplied: union of per-run merged sweep CSVs. Each module must come from exactly one run; every expected mutant has exactly one row; INVALID=0.
usage: b7_sweep_union.py OUT_DIR MODULES_FILE RUN1_results_merged.csv RUN1_PROVENANCE.txt [RUN2_results_merged.csv RUN2_PROVENANCE.txt ...]"""
import csv, collections, pathlib, sys
out, modfile, *rest = sys.argv[1:]
pairs = list(zip(rest[0::2], rest[1::2])); fail = []
prov = [dict(l.strip().split("=", 1) for l in open(p) if "=" in l) for _, p in pairs]
for k in ("src_tree", "tool_sha256"):
    if len({d[k] for d in prov}) != 1: fail.append(f"{k} differs between runs: {[d[k][:12] for d in prov]}")
header, rows, owner = None, [], {}
for i, (f, _) in enumerate(pairs):
    with open(f, newline="", encoding="utf-8") as fh:
        r = csv.reader(fh); h = next(r)
        header = header or h
        if h != header: fail.append(f"header mismatch run {i}")
        mi = h.index("module")
        for x in r:
            if x:
                if owner.setdefault(x[mi], i) != i: fail.append(f"module {x[mi]} appears in runs {owner[x[mi]]} and {i}")
                rows.append(x)
sys.path.insert(0, "tools"); sys.path.insert(0, "src")
import mutation_sweep as ms
mods = [l.strip() for l in open(modfile) if l.strip() and not l.lstrip().startswith("#")]
exp = {}
for m in mods:
    g, _ = ms.generate_mutants_for_file(m, pathlib.Path(m).read_text(encoding="utf-8"), skip_prose=True)
    exp.update({u.mutant_id: m for u in g})
ids = [x[0] for x in rows]; dup = [k for k, c in collections.Counter(ids).items() if c > 1]
if dup: fail.append(f"duplicate ids {dup[:3]}")
if set(exp) - set(ids): fail.append(f"{len(set(exp)-set(ids))} expected mutants missing")
if set(ids) - set(exp): fail.append(f"{len(set(ids)-set(exp))} unexpected rows")
si = header.index("status"); mi = header.index("module")
tab = collections.defaultdict(collections.Counter)
for x in rows: tab[x[mi]][x[si]] += 1; tab[x[mi]]["TOTAL"] += 1
bad = {m: c["INVALID"] for m, c in tab.items() if c["INVALID"]}
if bad: fail.append(f"INVALID rows: {bad}")
rows.sort(key=lambda x: x[0]); od = pathlib.Path(out); od.mkdir(parents=True, exist_ok=True)
with (od / "results_union.csv").open("w", newline="", encoding="utf-8") as fh:
    w = csv.writer(fh, lineterminator="\n"); w.writerow(header); w.writerows(rows)
print(f"{'module':<58}{'TOTAL':>6}{'KILLED':>8}{'SURV':>6}{'TIMEOUT':>8}{'INVALID':>8}")
for m in sorted(tab): c = tab[m]; print(f"{m:<58}{c['TOTAL']:>6}{c['KILLED']:>8}{c['SURVIVED']:>6}{c['TIMEOUT']:>8}{c['INVALID']:>8}")
print(f"UNION rows={len(rows)} expected={len(exp)} modules={len(tab)}/{len(mods)}")
fail = list(dict.fromkeys(fail))
print("UNION_RESULT", "FAIL " + "; ".join(fail) if fail else "PASS"); sys.exit(1 if fail else 0)
