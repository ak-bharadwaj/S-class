"""CL Block 8 attack probes v1 (ships INSIDE the bundle; the builder must reach PROBE_FAILS 0 BEFORE reporting; never edit, L33).
Run from the repo root on Linux: PYTHONPATH=src:. python tools/cl_b8_probes.py
Interface contract IC-1..IC-6 (brief Part 5) is what these probes drive. Before Block 8 code exists every probe FAILS (fail-before)."""
import json, pathlib, shutil, subprocess, sys, tempfile
root = pathlib.Path.cwd()
fails = []
def ok(n, c, d=""):
    print(("OK  " if c else "FAIL"), n, str(d)[:170])
    if not c: fails.append(n)
MUSTS = ["PD-CH2-065","PD-CH3-014","PD-CH4-008","PD-CH5-004","PD-CH5-005","PD-CH5-010","PD-CH5-011","PD-CH5-012","PD-CH9-003",
         "PD-CH9-004","PD-CH9-005","PD-CH9-006","PD-CH9-007","PD-CH9-008","PD-CH9-009","PD-CH9-010","PD-F9-001","PD-F9-002","PD-F9-003","PD-F9-004"]
def ws():
    w = pathlib.Path(tempfile.mkdtemp())
    for d in ("product/assurance", "product/qualification", "packs"):
        if (root / d).exists(): shutil.copytree(root / d, w / d)
    return w
def cli(w, *a):
    env = {"PYTHONPATH": f"{root/'src'}:{root}", "PATH": "/usr/bin:/bin", "HOME": str(w)}
    return subprocess.run([sys.executable, "-m", "sclass.cli", "--workspace", str(w), *a], cwd=w, capture_output=True, text=True, env=env)
try:
    from sclass.lifecycle.assurance_gates import evaluate_all_assurance_gates
    have = True
except Exception as e:
    have = False; ok("A0 sclass.lifecycle.assurance_gates.evaluate_all_assurance_gates importable (IC-1)", False, repr(e))
def gates(w, **kw):
    o, r, s = evaluate_all_assurance_gates(workspace_root=w, **kw)
    return {k: v.state.value for k, v in o.items()}
if have:
    g = gates(ws())
    ok("A0 all 20 Block 8 MUSTs produced", sorted(g) == sorted(MUSTS), sorted(set(MUSTS) ^ set(g)))
    # A1 honest production mode: nothing measured/bound => the measurement-dependent MUSTs are MISSING/BLOCKED_ON_HUMAN, never SATISFIED
    need_data = ["PD-CH5-004","PD-CH5-011","PD-CH9-004","PD-CH9-006","PD-CH9-009","PD-CH9-010","PD-F9-003","PD-CH9-003","PD-CH9-007"]
    ok("A1 empty workspace: measurement-dependent MUSTs never SATISFIED", all(g.get(m) != "SATISFIED" for m in need_data), {m: g.get(m) for m in need_data if g.get(m) == "SATISFIED"})
    # A2 threat map tamper
    w = ws(); tm = w / "product/assurance/THREAT-MAP.json"
    if tm.exists():
        base = gates(w)
        ok("A2a tracked threat map => PD-CH4-008 and PD-CH9-008 SATISFIED (real fixtures exist and run)", base.get("PD-CH4-008") == "SATISFIED" and base.get("PD-CH9-008") == "SATISFIED", base.get("PD-CH4-008"))
        d = json.loads(tm.read_text()); row = d["threats"][0]
        for key in ("contain", "detect", "prevent", "fixture_id"):
            w2 = ws(); t2 = w2 / "product/assurance/THREAT-MAP.json"; dd = json.loads(t2.read_text()); dd["threats"][0].pop(key, None); t2.write_text(json.dumps(dd))
            gg = gates(w2); ok(f"A2b dropping `{key}` from a threat row => PD-CH4-008 and PD-CH9-008 MISSING", gg["PD-CH4-008"] != "SATISFIED" and gg["PD-CH9-008"] != "SATISFIED")
        w3 = ws(); t3 = w3 / "product/assurance/THREAT-MAP.json"; dd = json.loads(t3.read_text())
        fx = dd["threats"][0]["fixture_id"]; cand = list((w3 / "product/assurance").rglob(f"*{fx}*"))
        for c in cand: c.unlink() if c.is_file() else None
        gg = gates(w3); ok("A2c mapped fixture file deleted (or fixture does not exist) => MISSING", gg["PD-CH4-008"] != "SATISFIED" and gg["PD-CH9-008"] != "SATISFIED")
        w4 = ws(); t4 = w4 / "product/assurance/THREAT-MAP.json"; dd = json.loads(t4.read_text()); dd["threats"][0]["fixture_id"] = "NO-SUCH-FIXTURE"; t4.write_text(json.dumps(dd))
        gg = gates(w4); ok("A2d fixture_id that resolves to nothing => MISSING", gg["PD-CH4-008"] != "SATISFIED")
        # the Master 9.1 table lists 9 asset rows; fewer rows must not pass
        w5 = ws(); t5 = w5 / "product/assurance/THREAT-MAP.json"; dd = json.loads(t5.read_text()); dd["threats"] = dd["threats"][:-1]; t5.write_text(json.dumps(dd))
        gg = gates(w5); ok("A2e a missing listed threat class (9.1 has 9 rows) => MISSING", gg["PD-CH9-008"] != "SATISFIED")
    else:
        ok("A2 product/assurance/THREAT-MAP.json exists (IC-2)", False)
    # A3 retention: policy with units/version, artifacts beyond limit
    w = ws(); rp = w / "product/assurance/RETENTION-POLICY.json"
    ok("A3a RETENTION-POLICY.json exists with versioned values and units (IC-4)", rp.exists() and all(k in json.loads(rp.read_text()) for k in ("policy_version", "raw_benchmark_days", "aggregate_audit_days")) if rp.exists() else False)
# A4 CLI: real second command read-back (IC-5)
w = ws()
r1 = cli(w, "assurance", "threats", "list")
ok("A4a `sclass assurance threats list` works", r1.returncode == 0 and "PD-CH" not in r1.stderr and len(r1.stdout.strip()) > 0, r1.stderr[-120:])
tm = w / "product/assurance/THREAT-MAP.json"
if tm.exists():
    d = json.loads(tm.read_text()); d["threats"][0].pop("contain", None); tm.write_text(json.dumps(d))
    r2 = cli(w, "assurance", "threats", "check")
    ok("A4b after tampering the file, `threats check` exits non-zero and names the row", r2.returncode != 0 and (d["threats"][0].get("asset") or d["threats"][0].get("id", "?")) in (r2.stdout + r2.stderr))
    r3 = cli(w, "assurance", "threats", "list")
    ok("A4c second `threats list` output differs from the first (read-back, not a static print)", r3.stdout != r1.stdout)
rb = cli(w, "assurance", "bench", "status")
ok("A5 S-Bench N1 honest: `bench status` says N1 NOT RUN / BLOCKED_ON_OWNER, exit code != 0 or explicit state; never a number", ("BLOCKED_ON_OWNER" in rb.stdout or "NOT RUN" in rb.stdout), rb.stdout[:120])
# A6 no agent-reported metric contribution (PD-F9-004) through the real metrics collector (IC-3)
try:
    from sclass.assurance.metrics_collector import collect_metrics  # IC-3
    ok("A6 collect_metrics importable (IC-3)", True)
except Exception as e:
    ok("A6 sclass.assurance.metrics_collector.collect_metrics importable (IC-3)", False, repr(e))
print("PROBE_FAILS", len(fails), fails)
sys.exit(1 if fails else 0)
