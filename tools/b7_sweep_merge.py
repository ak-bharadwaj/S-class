#!/usr/bin/env python3
"""CL-supplied merge + completeness check for sharded mutation sweeps (L33: builder does not edit)."""
import argparse, csv, collections, hashlib, pathlib, subprocess, sys
ap = argparse.ArgumentParser(); ap.add_argument("shards_dir"); ap.add_argument("out_dir")
ap.add_argument("--shards", type=int, required=True); ap.add_argument("--modules", required=True); ap.add_argument("--only-ids", default="")
a = ap.parse_args()
sd, od = pathlib.Path(a.shards_dir), pathlib.Path(a.out_dir); od.mkdir(parents=True, exist_ok=True)
rows, header, fail = [], None, []
for i in range(a.shards):
    f = sd / f"shard-{i}" / f"results_{i}.csv"
    if not f.exists(): fail.append(f"missing shard {i}"); continue
    with f.open(newline="", encoding="utf-8") as fh:
        r = csv.reader(fh); h = next(r, None)
        if header is None: header = h
        elif h != header: fail.append(f"header mismatch shard {i}")
        rows += [x for x in r if x]
ids = [x[0] for x in rows]; dup = [k for k, c in collections.Counter(ids).items() if c > 1]
if dup: fail.append(f"duplicate mutant ids: {dup[:5]} (n={len(dup)})")
mods = [l.strip() for l in open(a.modules) if l.strip() and not l.lstrip().startswith("#")]
# independent expected count: enumerate mutants with the tool's own generator, no tests run
sys.path.insert(0, "tools"); sys.path.insert(0, "src")
import mutation_sweep as ms  # noqa
expected = {}
for m in mods:
    p = pathlib.Path(m); g, _ = ms.generate_mutants_for_file(m, p.read_text(encoding="utf-8"), skip_prose=True)
    for mu in g: expected[mu.mutant_id] = m
if a.only_ids:
    keep = {l.strip() for l in open(a.only_ids) if l.strip()}; expected = {k: v for k, v in expected.items() if k in keep}
missing = sorted(set(expected) - set(ids)); extra = sorted(set(ids) - set(expected))
if missing: fail.append(f"{len(missing)} expected mutants have no row, e.g. {missing[:3]}")
if extra: fail.append(f"{len(extra)} rows for unexpected mutants, e.g. {extra[:3]}")
ci = header.index("status") if header else None; mi = header.index("module") if header else None
rows.sort(key=lambda x: x[0])
with (od / "results_merged.csv").open("w", newline="", encoding="utf-8") as fh:
    w = csv.writer(fh, lineterminator="\n"); w.writerow(header); w.writerows(rows)
tab = collections.defaultdict(collections.Counter)
for x in rows: tab[x[mi]][x[ci]] += 1; tab[x[mi]]["TOTAL"] += 1
print(f"{'module':<58}{'TOTAL':>6}{'KILLED':>8}{'SURVIVED':>9}{'TIMEOUT':>8}{'INVALID':>8}")
for m in sorted(tab):
    c = tab[m]; print(f"{m:<58}{c['TOTAL']:>6}{c['KILLED']:>8}{c['SURVIVED']:>9}{c['TIMEOUT']:>8}{c['INVALID']:>8}")
    if c["INVALID"]: fail.append(f"INVALID rows in {m}: {c['INVALID']}")
tree = subprocess.run(["git", "rev-parse", "HEAD:src"], capture_output=True, text=True).stdout.strip()
tool = hashlib.sha256(pathlib.Path("tools/mutation_sweep.py").read_bytes().replace(b"\r\n", b"\n")).hexdigest()
(od / "PROVENANCE.txt").write_text(f"src_tree={tree}\ntool_sha256={tool}\nrows={len(rows)}\nexpected={len(expected)}\n")
print(f"MERGE rows={len(rows)} expected={len(expected)} src_tree={tree[:12]} tool_sha={tool[:12]}")
print("MERGE_RESULT", "FAIL " + "; ".join(fail) if fail else "PASS")
sys.exit(1 if fail else 0)
