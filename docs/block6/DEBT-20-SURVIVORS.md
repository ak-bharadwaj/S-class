# DEBT-20 Survivors Classification (`src/sclass/lifecycle/run.py`, D-3 → D-4)

Script-generated breakdown of all **221** measured `SURVIVED` mutants from the D-3 changed-line sweep
(`693` selected across 787 changed lines vs `6400d0a3`: `470 KILLED`, `221 SURVIVED`, `2 TIMEOUT`).
After D-4 deletes `run_t0_vertical_slice` (lines 882–952), **4** survivors (and 2 killed rows) are removed,
leaving **687** active rows in `docs/block6/d3_run_changed_line_mutation.csv` (`468 KILLED`, `217 SURVIVED`, `2 TIMEOUT`).

> Zero fabricated proofs were added to `product/MUTATION-EQUIVALENTS.csv` (L14).
> Note: the 2 `TIMEOUT` rows on line 285 (`M0143`, `M0144`: `if proc.stdin is not None:`) are genuine
> non-terminating stdio deadlocks (not counted among the 221 survivors).

## Category Counts (all 221 D-3 survivors)

| Category | Count | Active Post-D-4 | Notes |
|---|---:|---:|---|
| Fixture ID/label strings (`fixture_id_label_strings`) | 89 | 89 | T0 bootstrap IDs, labels, descriptions, domains |
| Fixture numeric constants (`fixture_numeric_constants`) | 89 | 89 | T0 bootstrap budgets/TTLs/epochs/versions/booleans (+1 slack) |
| `sort_keys` flags (`sort_keys_flags`) | 5 | 5 | `json.dumps(..., sort_keys=True -> False)` (parsed JSON compared) |
| Defensive branches (`defensive_branches`) | 18 | 18 | Defensive guards, optional-file checks, diagnostic messages, platform default |
| Deleted with `run_t0_vertical_slice` | 4 | 0 | Removed in D-4 (`M0749`, `M0752`, `M0765`, `M0767`) |
| Other (`other`) | 16 | 16 | 8 `sys.path` bootstrap lines + 8 individually labelled non-fixture survivors below |
| **Total** | **221** | **217** | |

## Non-Fixture Survivors Explicitly Labelled

| Mutant ID | Line | Operator | Mutation | Label & Reason Not Killed in D-4 |
|---|---:|---|---|---|
| `src_sclass_lifecycle_run-M0132` | L281 | `int_inc` | `3 -> 4` | **NON-FIXTURE (RPC id)** — JSON-RPC request id 3 -> 4 in drive_stdio_mcp_script; echo server mirrors id and test asserted method/params only (not id) |
| `src_sclass_lifecycle_run-M0186` | L423 | `int_inc` | `493 -> 494` | **NON-FIXTURE (file mode)** — py_wrap.chmod(0o755 -> 0o756); owner execute bit (0o100) remains set on POSIX so wrapper still runs |
| `src_sclass_lifecycle_run-M0187` | L427 | `str_empty` | `non-empty str -> ''` | **NON-FIXTURE (red target body)** — Initial failing t0_target.py fixture body written before red run |
| `src_sclass_lifecycle_run-M0191` | L434 | `str_empty` | `non-empty str -> ''` | **NON-FIXTURE (pytest arg)** — pytest arg '-p' -> '' or 'no:cacheprovider' -> ''; test still executes inside bwrap |
| `src_sclass_lifecycle_run-M0614` | L759 | `bool_const_flip` | `False -> True` | **NON-FIXTURE (security arg)** — execute_authorized_work allow_write=False->True; worker still runs read-only under bwrap/policy lease, not re-swept in D-4 — prioritize in Block 7 7a |
| `src_sclass_lifecycle_run-M0719` | L846 | `bool_op_swap` | `and -> or` | **NON-FIXTURE (replay guard)** — replays_eq = (len(events) > 0) and (live_digest == rep1_digest == rep2_digest); happy run has 31 events so len>1/len+/-1/and->or evaluate identically; extract helper in Block 7 7a to test len==0 |
| `src_sclass_lifecycle_run-M0721` | L846 | `len_off_by_one` | `len() +1` | **NON-FIXTURE (replay guard)** — replays_eq = (len(events) > 0) and (live_digest == rep1_digest == rep2_digest); happy run has 31 events so len>1/len+/-1/and->or evaluate identically; extract helper in Block 7 7a to test len==0 |
| `src_sclass_lifecycle_run-M0722` | L846 | `len_off_by_one` | `len() -1` | **NON-FIXTURE (replay guard)** — replays_eq = (len(events) > 0) and (live_digest == rep1_digest == rep2_digest); happy run has 31 events so len>1/len+/-1/and->or evaluate identically; extract helper in Block 7 7a to test len==0 |

## Full 221-Row Table

| Mutant ID | Line | Operator | Mutation | Category | Source Snippet |
|---|---:|---|---|---|---|
| `src_sclass_lifecycle_run-M0001` | L27 | `int_inc` | `3 -> 4` | `other` | `_REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]` |
| `src_sclass_lifecycle_run-M0002` | L28 | `str_empty` | `non-empty str -> ''` | `other` | `for _p in (_REPO_ROOT / "10-CONFORMANCE", _REPO_ROOT / "20-RUNTIME"):` |
| `src_sclass_lifecycle_run-M0003` | L28 | `str_empty` | `non-empty str -> ''` | `other` | `for _p in (_REPO_ROOT / "10-CONFORMANCE", _REPO_ROOT / "20-RUNTIME"):` |
| `src_sclass_lifecycle_run-M0004` | L29 | `branch_true_false` | `if cond -> if True` | `other` | `if _p.is_dir() and str(_p) not in sys.path:` |
| `src_sclass_lifecycle_run-M0005` | L29 | `branch_true_false` | `if cond -> if False` | `other` | `if _p.is_dir() and str(_p) not in sys.path:` |
| `src_sclass_lifecycle_run-M0006` | L29 | `bool_op_swap` | `and -> or` | `other` | `if _p.is_dir() and str(_p) not in sys.path:` |
| `src_sclass_lifecycle_run-M0007` | L29 | `in_swap` | `not in -> in` | `other` | `if _p.is_dir() and str(_p) not in sys.path:` |
| `src_sclass_lifecycle_run-M0008` | L30 | `int_inc` | `0 -> 1` | `other` | `sys.path.insert(0, str(_p))` |
| `src_sclass_lifecycle_run-M0009` | L55 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `_T0_DEPTH = "D1"` |
| `src_sclass_lifecycle_run-M0010` | L56 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `_T0_TASK_ID = "t0-task"` |
| `src_sclass_lifecycle_run-M0011` | L57 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `_T0_TEST_ID = "test_target::test_norm"` |
| `src_sclass_lifecycle_run-M0020` | L66 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `_T0_CLAIMED_SYMBOL = "normalize_repo_relpath"` |
| `src_sclass_lifecycle_run-M0025` | L90 | `str_empty` | `non-empty str -> ''` | `defensive_branches` | `raise RuntimeError(f"kernel command {operation} not APPLIED: {result}")` |
| `src_sclass_lifecycle_run-M0026` | L90 | `str_empty` | `non-empty str -> ''` | `defensive_branches` | `raise RuntimeError(f"kernel command {operation} not APPLIED: {result}")` |
| `src_sclass_lifecycle_run-M0092` | L229 | `branch_true_false` | `if cond -> if False` | `defensive_branches` | `if proc.stdin is None or proc.stdout is None:` |
| `src_sclass_lifecycle_run-M0093` | L229 | `bool_op_swap` | `or -> and` | `defensive_branches` | `if proc.stdin is None or proc.stdout is None:` |
| `src_sclass_lifecycle_run-M0096` | L230 | `str_empty` | `non-empty str -> ''` | `defensive_branches` | `raise RuntimeError(f"MCP server pipes unavailable during {method}")` |
| `src_sclass_lifecycle_run-M0132` | L281 | `int_inc` | `3 -> 4` | `other` | `responses.append(_mcp_rpc(proc, 3, "patch_validate", {"session_id": session_id, "workspace` |
| `src_sclass_lifecycle_run-M0142` | L285 | `branch_true_false` | `if cond -> if True` | `defensive_branches` | `if proc.stdin is not None:` |
| `src_sclass_lifecycle_run-M0149` | L324 | `str_empty` | `non-empty str -> ''` | `defensive_branches` | `return f"REPLAY_ERROR:{digest_bytes(str(exc).encode('utf-8'))}"` |
| `src_sclass_lifecycle_run-M0153` | L345 | `str_empty` | `non-empty str -> ''` | `defensive_branches` | `live_digest = str(row[0]) if row else "LIVE_STATE_UNREADABLE"` |
| `src_sclass_lifecycle_run-M0154` | L353 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `with tempfile.TemporaryDirectory(prefix="sclass_t0_replay_") as td:` |
| `src_sclass_lifecycle_run-M0157` | L364 | `int_inc` | `100 -> 101` | `fixture_numeric_constants` | `def _budget(tokens: int = 100, wall_ms: int = 60_000, cost: int = 10) -> R.ResourceBudget:` |
| `src_sclass_lifecycle_run-M0158` | L364 | `int_inc` | `60000 -> 60001` | `fixture_numeric_constants` | `def _budget(tokens: int = 100, wall_ms: int = 60_000, cost: int = 10) -> R.ResourceBudget:` |
| `src_sclass_lifecycle_run-M0159` | L364 | `int_inc` | `10 -> 11` | `fixture_numeric_constants` | `def _budget(tokens: int = 100, wall_ms: int = 60_000, cost: int = 10) -> R.ResourceBudget:` |
| `src_sclass_lifecycle_run-M0173` | L396 | `str_empty` | `non-empty str -> ''` | `defensive_branches` | `raise T0AuthorityError(f"missing signing key for role {role!r} required for live T0 submis` |
| `src_sclass_lifecycle_run-M0174` | L396 | `str_empty` | `non-empty str -> ''` | `defensive_branches` | `raise T0AuthorityError(f"missing signing key for role {role!r} required for live T0 submis` |
| `src_sclass_lifecycle_run-M0175` | L407 | `bool_const_flip` | `True -> False` | `defensive_branches` | `wt.mkdir(parents=True, exist_ok=True)` |
| `src_sclass_lifecycle_run-M0186` | L423 | `int_inc` | `493 -> 494` | `other` | `py_wrap.chmod(0o755)` |
| `src_sclass_lifecycle_run-M0187` | L427 | `str_empty` | `non-empty str -> ''` | `other` | `target.write_text("def normalize_repo_relpath(raw: str) -> str:\n    return raw\n", encodi` |
| `src_sclass_lifecycle_run-M0190` | L431 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `request_id="t0-red",` |
| `src_sclass_lifecycle_run-M0191` | L434 | `str_empty` | `non-empty str -> ''` | `other` | `args=("-p", "no:cacheprovider", str(test_file)),` |
| `src_sclass_lifecycle_run-M0193` | L440 | `branch_true_false` | `if cond -> if True` | `defensive_branches` | `if red_junit_bytes:` |
| `src_sclass_lifecycle_run-M0197` | L443 | `bool_const_flip` | `True -> False` | `sort_keys_flags` | `json.dumps(red_res, sort_keys=True, default=str).encode("utf-8")` |
| `src_sclass_lifecycle_run-M0204` | L462 | `branch_true_false` | `if cond -> if True` | `defensive_branches` | `if green_xml_1.is_file():` |
| `src_sclass_lifecycle_run-M0208` | L465 | `bool_const_flip` | `True -> False` | `sort_keys_flags` | `json.dumps(green_res_1, sort_keys=True, default=str).encode("utf-8")` |
| `src_sclass_lifecycle_run-M0214` | L479 | `branch_true_false` | `if cond -> if True` | `defensive_branches` | `if green_xml_2.is_file():` |
| `src_sclass_lifecycle_run-M0218` | L482 | `bool_const_flip` | `True -> False` | `sort_keys_flags` | `json.dumps(green_res_2, sort_keys=True, default=str).encode("utf-8")` |
| `src_sclass_lifecycle_run-M0228` | L498 | `int_inc` | `10000 -> 10001` | `fixture_numeric_constants` | `max_b = _budget(tokens=10_000, wall_ms=600_000, cost=1_000)` |
| `src_sclass_lifecycle_run-M0229` | L498 | `int_inc` | `600000 -> 600001` | `fixture_numeric_constants` | `max_b = _budget(tokens=10_000, wall_ms=600_000, cost=1_000)` |
| `src_sclass_lifecycle_run-M0230` | L498 | `int_inc` | `1000 -> 1001` | `fixture_numeric_constants` | `max_b = _budget(tokens=10_000, wall_ms=600_000, cost=1_000)` |
| `src_sclass_lifecycle_run-M0231` | L513 | `int_inc` | `3 -> 4` | `fixture_numeric_constants` | `3,` |
| `src_sclass_lifecycle_run-M0232` | L514 | `bool_const_flip` | `True -> False` | `fixture_numeric_constants` | `True,` |
| `src_sclass_lifecycle_run-M0233` | L519 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `risk = S.RiskMapping("risk-t0", (), profiles)` |
| `src_sclass_lifecycle_run-M0234` | L520 | `int_inc` | `600000 -> 600001` | `fixture_numeric_constants` | `auth = S.AuthorizationRules(600_000, 1_000, ("worker", "worker-1"), False, ())` |
| `src_sclass_lifecycle_run-M0235` | L520 | `int_inc` | `1000 -> 1001` | `fixture_numeric_constants` | `auth = S.AuthorizationRules(600_000, 1_000, ("worker", "worker-1"), False, ())` |
| `src_sclass_lifecycle_run-M0236` | L520 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `auth = S.AuthorizationRules(600_000, 1_000, ("worker", "worker-1"), False, ())` |
| `src_sclass_lifecycle_run-M0238` | L520 | `bool_const_flip` | `False -> True` | `fixture_numeric_constants` | `auth = S.AuthorizationRules(600_000, 1_000, ("worker", "worker-1"), False, ())` |
| `src_sclass_lifecycle_run-M0239` | L521 | `bool_const_flip` | `False -> True` | `fixture_numeric_constants` | `evidence = S.EvidenceRules((), False, 1024)` |
| `src_sclass_lifecycle_run-M0240` | L521 | `int_inc` | `1024 -> 1025` | `fixture_numeric_constants` | `evidence = S.EvidenceRules((), False, 1024)` |
| `src_sclass_lifecycle_run-M0241` | L522 | `int_inc` | `3 -> 4` | `fixture_numeric_constants` | `retry = S.RetryRules(3, 1)` |
| `src_sclass_lifecycle_run-M0242` | L522 | `int_inc` | `1 -> 2` | `fixture_numeric_constants` | `retry = S.RetryRules(3, 1)` |
| `src_sclass_lifecycle_run-M0243` | L523 | `int_inc` | `5000 -> 5001` | `fixture_numeric_constants` | `budget = S.BudgetRules(max_b, 5000)` |
| `src_sclass_lifecycle_run-M0244` | L524 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `rel = S.ReleaseRules(("test",), (), True, 1000)` |
| `src_sclass_lifecycle_run-M0245` | L524 | `bool_const_flip` | `True -> False` | `fixture_numeric_constants` | `rel = S.ReleaseRules(("test",), (), True, 1000)` |
| `src_sclass_lifecycle_run-M0246` | L524 | `int_inc` | `1000 -> 1001` | `fixture_numeric_constants` | `rel = S.ReleaseRules(("test",), (), True, 1000)` |
| `src_sclass_lifecycle_run-M0247` | L525 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `waiver = S.WaiverRules(("sec-admin", "policy-admin"), 1000, False)` |
| `src_sclass_lifecycle_run-M0248` | L525 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `waiver = S.WaiverRules(("sec-admin", "policy-admin"), 1000, False)` |
| `src_sclass_lifecycle_run-M0249` | L525 | `int_inc` | `1000 -> 1001` | `fixture_numeric_constants` | `waiver = S.WaiverRules(("sec-admin", "policy-admin"), 1000, False)` |
| `src_sclass_lifecycle_run-M0250` | L525 | `bool_const_flip` | `False -> True` | `fixture_numeric_constants` | `waiver = S.WaiverRules(("sec-admin", "policy-admin"), 1000, False)` |
| `src_sclass_lifecycle_run-M0251` | L526 | `bool_const_flip` | `False -> True` | `fixture_numeric_constants` | `dep = S.DependencyRules(False, True)` |
| `src_sclass_lifecycle_run-M0252` | L526 | `bool_const_flip` | `True -> False` | `fixture_numeric_constants` | `dep = S.DependencyRules(False, True)` |
| `src_sclass_lifecycle_run-M0253` | L528 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `red = S.RedactionPolicy((), "[REDACTED]", False)` |
| `src_sclass_lifecycle_run-M0254` | L528 | `bool_const_flip` | `False -> True` | `fixture_numeric_constants` | `red = S.RedactionPolicy((), "[REDACTED]", False)` |
| `src_sclass_lifecycle_run-M0255` | L529 | `bool_const_flip` | `False -> True` | `fixture_numeric_constants` | `egress = S.ProviderEgressPolicy((), S.DataClassification.SECRET, (), False, True)` |
| `src_sclass_lifecycle_run-M0256` | L529 | `bool_const_flip` | `True -> False` | `fixture_numeric_constants` | `egress = S.ProviderEgressPolicy((), S.DataClassification.SECRET, (), False, True)` |
| `src_sclass_lifecycle_run-M0257` | L530 | `int_inc` | `1 -> 2` | `fixture_numeric_constants` | `retention = S.RetentionPolicy(1, 1, 1)` |
| `src_sclass_lifecycle_run-M0258` | L530 | `int_inc` | `1 -> 2` | `fixture_numeric_constants` | `retention = S.RetentionPolicy(1, 1, 1)` |
| `src_sclass_lifecycle_run-M0259` | L530 | `int_inc` | `1 -> 2` | `fixture_numeric_constants` | `retention = S.RetentionPolicy(1, 1, 1)` |
| `src_sclass_lifecycle_run-M0260` | L531 | `bool_const_flip` | `True -> False` | `fixture_numeric_constants` | `telemetry = S.TelemetryPrivacyPolicy((), True, True)` |
| `src_sclass_lifecycle_run-M0261` | L531 | `bool_const_flip` | `True -> False` | `fixture_numeric_constants` | `telemetry = S.TelemetryPrivacyPolicy((), True, True)` |
| `src_sclass_lifecycle_run-M0262` | L535 | `int_inc` | `1 -> 2` | `fixture_numeric_constants` | `1, "floor-1", R.Digest(digest_bytes(b"sclass/t0/policy-hash")),` |
| `src_sclass_lifecycle_run-M0270` | L552 | `str_empty` | `non-empty str -> ''` | `defensive_branches` | `if authority.authority_mode not in ("AUTHORITATIVE", "REHEARSAL"):` |
| `src_sclass_lifecycle_run-M0277` | L560 | `cmp_flip` | `is -> is not` | `defensive_branches` | `use_bwrap = (sys.platform == "linux") if require_sandbox is None else bool(require_sandbox` |
| `src_sclass_lifecycle_run-M0278` | L560 | `cmp_flip` | `== -> !=` | `defensive_branches` | `use_bwrap = (sys.platform == "linux") if require_sandbox is None else bool(require_sandbox` |
| `src_sclass_lifecycle_run-M0279` | L560 | `str_empty` | `non-empty str -> ''` | `defensive_branches` | `use_bwrap = (sys.platform == "linux") if require_sandbox is None else bool(require_sandbox` |
| `src_sclass_lifecycle_run-M0280` | L564 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `with tempfile.TemporaryDirectory(prefix="sclass_t0_rg_") as rg_td:` |
| `src_sclass_lifecycle_run-M0283` | L571 | `int_inc` | `120000000000 -> 120000000001` | `fixture_numeric_constants` | `ttl_ns = 120_000_000_000` |
| `src_sclass_lifecycle_run-M0288` | L581 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `cp.keys.add_root("root")` |
| `src_sclass_lifecycle_run-M0291` | L582 | `int_inc` | `0 -> 1` | `fixture_numeric_constants` | `cp.keys.register("human-1", "root", human_pub, 0, 2**63 - 1)` |
| `src_sclass_lifecycle_run-M0294` | L582 | `int_inc` | `1 -> 2` | `fixture_numeric_constants` | `cp.keys.register("human-1", "root", human_pub, 0, 2**63 - 1)` |
| `src_sclass_lifecycle_run-M0297` | L583 | `int_inc` | `0 -> 1` | `fixture_numeric_constants` | `cp.keys.register("worker-1", "root", human_pub, 0, 2**63 - 1)` |
| `src_sclass_lifecycle_run-M0300` | L583 | `int_inc` | `1 -> 2` | `fixture_numeric_constants` | `cp.keys.register("worker-1", "root", human_pub, 0, 2**63 - 1)` |
| `src_sclass_lifecycle_run-M0303` | L584 | `int_inc` | `0 -> 1` | `fixture_numeric_constants` | `cp.keys.register("worker-boot", "root", human_pub, 0, 2**63 - 1)` |
| `src_sclass_lifecycle_run-M0306` | L584 | `int_inc` | `1 -> 2` | `fixture_numeric_constants` | `cp.keys.register("worker-boot", "root", human_pub, 0, 2**63 - 1)` |
| `src_sclass_lifecycle_run-M0309` | L585 | `int_inc` | `0 -> 1` | `fixture_numeric_constants` | `cp.keys.register("auth-k", "root", auth_pub, 0, 2**63 - 1)` |
| `src_sclass_lifecycle_run-M0312` | L585 | `int_inc` | `1 -> 2` | `fixture_numeric_constants` | `cp.keys.register("auth-k", "root", auth_pub, 0, 2**63 - 1)` |
| `src_sclass_lifecycle_run-M0315` | L586 | `int_inc` | `0 -> 1` | `fixture_numeric_constants` | `cp.keys.register("verifier-1", "root", v_pub, 0, 2**63 - 1)` |
| `src_sclass_lifecycle_run-M0318` | L586 | `int_inc` | `1 -> 2` | `fixture_numeric_constants` | `cp.keys.register("verifier-1", "root", v_pub, 0, 2**63 - 1)` |
| `src_sclass_lifecycle_run-M0321` | L587 | `int_inc` | `0 -> 1` | `fixture_numeric_constants` | `cp.keys.register("assessor-1", "root", a_pub, 0, 2**63 - 1)` |
| `src_sclass_lifecycle_run-M0324` | L587 | `int_inc` | `1 -> 2` | `fixture_numeric_constants` | `cp.keys.register("assessor-1", "root", a_pub, 0, 2**63 - 1)` |
| `src_sclass_lifecycle_run-M0330` | L613 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `aid, S.ApprovalKind.POLICY_RELAXATION, "human-1", "sec-admin",` |
| `src_sclass_lifecycle_run-M0331` | L613 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `aid, S.ApprovalKind.POLICY_RELAXATION, "human-1", "sec-admin",` |
| `src_sclass_lifecycle_run-M0332` | L615 | `int_inc` | `10000000000 -> 10000000001` | `fixture_numeric_constants` | `R.UtcInstant(now_ns - 10_000_000_000), R.UtcInstant(now_ns + 600_000_000_000),` |
| `src_sclass_lifecycle_run-M0333` | L615 | `int_inc` | `600000000000 -> 600000000001` | `fixture_numeric_constants` | `R.UtcInstant(now_ns - 10_000_000_000), R.UtcInstant(now_ns + 600_000_000_000),` |
| `src_sclass_lifecycle_run-M0334` | L616 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `R.SignatureBlock("ed25519", "human-1", "root", "c1", b""),` |
| `src_sclass_lifecycle_run-M0335` | L616 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `R.SignatureBlock("ed25519", "human-1", "root", "c1", b""),` |
| `src_sclass_lifecycle_run-M0336` | L616 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `R.SignatureBlock("ed25519", "human-1", "root", "c1", b""),` |
| `src_sclass_lifecycle_run-M0337` | L616 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `R.SignatureBlock("ed25519", "human-1", "root", "c1", b""),` |
| `src_sclass_lifecycle_run-M0343` | L622 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `art_dig = R.Digest(raw_digests.get("pytest_green_junit_1", test_digest))` |
| `src_sclass_lifecycle_run-M0344` | L623 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `env_dig = R.Digest(digest_bytes(f"env:{sys.platform}:{sys.version_info[:2]}".encode("utf-8` |
| `src_sclass_lifecycle_run-M0345` | L623 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `env_dig = R.Digest(digest_bytes(f"env:{sys.platform}:{sys.version_info[:2]}".encode("utf-8` |
| `src_sclass_lifecycle_run-M0346` | L623 | `int_inc` | `2 -> 3` | `fixture_numeric_constants` | `env_dig = R.Digest(digest_bytes(f"env:{sys.platform}:{sys.version_info[:2]}".encode("utf-8` |
| `src_sclass_lifecycle_run-M0348` | L624 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `tc_dig = R.Digest(digest_bytes(f"tc:{sys.executable}:{sys.version.split()[0]}".encode("utf` |
| `src_sclass_lifecycle_run-M0349` | L624 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `tc_dig = R.Digest(digest_bytes(f"tc:{sys.executable}:{sys.version.split()[0]}".encode("utf` |
| `src_sclass_lifecycle_run-M0350` | L624 | `int_inc` | `0 -> 1` | `fixture_numeric_constants` | `tc_dig = R.Digest(digest_bytes(f"tc:{sys.executable}:{sys.version.split()[0]}".encode("utf` |
| `src_sclass_lifecycle_run-M0352` | L628 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `"snap-t0", ws, R.Digest(digest_bytes(str(workspace_root).encode("utf-8"))),` |
| `src_sclass_lifecycle_run-M0354` | L629 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `R.Digest(test_digest), None, None, env_dig, tc_dig, ext_dig, (), _fmap(), "pol-t0", R.UtcI` |
| `src_sclass_lifecycle_run-M0368` | L639 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `"activation_approvals": (_make_pol_approval("app-pol-t0", pol),),` |
| `src_sclass_lifecycle_run-M0382` | L647 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `"es-t0", 1, R.Digest(digest_bytes(b"sclass/t0/es-base")),` |
| `src_sclass_lifecycle_run-M0383` | L647 | `int_inc` | `1 -> 2` | `fixture_numeric_constants` | `"es-t0", 1, R.Digest(digest_bytes(b"sclass/t0/es-base")),` |
| `src_sclass_lifecycle_run-M0384` | L648 | `int_inc` | `1 -> 2` | `fixture_numeric_constants` | `S.ContentManifestState(R.Digest(test_digest), 1),` |
| `src_sclass_lifecycle_run-M0385` | L649 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `"wm-t0", "pol-t0", "risk-t0", "sdk-1", "toolchain-1", tc_dig,` |
| `src_sclass_lifecycle_run-M0386` | L649 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `"wm-t0", "pol-t0", "risk-t0", "sdk-1", "toolchain-1", tc_dig,` |
| `src_sclass_lifecycle_run-M0387` | L649 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `"wm-t0", "pol-t0", "risk-t0", "sdk-1", "toolchain-1", tc_dig,` |
| `src_sclass_lifecycle_run-M0388` | L649 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `"wm-t0", "pol-t0", "risk-t0", "sdk-1", "toolchain-1", tc_dig,` |
| `src_sclass_lifecycle_run-M0389` | L649 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `"wm-t0", "pol-t0", "risk-t0", "sdk-1", "toolchain-1", tc_dig,` |
| `src_sclass_lifecycle_run-M0390` | L651 | `int_inc` | `1 -> 2` | `fixture_numeric_constants` | `intent = S.StructuredIntent(1, "Verify normalize_repo_relpath red-to-green", ("t0",), (), ` |
| `src_sclass_lifecycle_run-M0391` | L651 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `intent = S.StructuredIntent(1, "Verify normalize_repo_relpath red-to-green", ("t0",), (), ` |
| `src_sclass_lifecycle_run-M0392` | L651 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `intent = S.StructuredIntent(1, "Verify normalize_repo_relpath red-to-green", ("t0",), (), ` |
| `src_sclass_lifecycle_run-M0393` | L651 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `intent = S.StructuredIntent(1, "Verify normalize_repo_relpath red-to-green", ("t0",), (), ` |
| `src_sclass_lifecycle_run-M0404` | L659 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `_T0_TEST_DELTA_ID, "snap-t0", R.Digest(digest_bytes(b"sclass/t0/tests-before")),` |
| `src_sclass_lifecycle_run-M0405` | L660 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `R.Digest(test_digest), R.Digest(raw_digests.get("pytest_red_junit", test_digest)),` |
| `src_sclass_lifecycle_run-M0406` | L661 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `(), _T0_EVIDENCE_ID, "verifier-1", ext_dig, dep_dig,` |
| `src_sclass_lifecycle_run-M0411` | L666 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `_T0_IMPL_DELTA_ID, "snap-t0", R.Digest(digest_bytes(b"sclass/t0/impl-before")),` |
| `src_sclass_lifecycle_run-M0413` | L668 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `(), _T0_EVIDENCE_ID, "verifier-1", ext_dig, dep_dig,` |
| `src_sclass_lifecycle_run-M0419` | L672 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `req_rec = S.Requirement("rq-t0", "Normalize repo relative path", S.Authority.USER, S.Sourc` |
| `src_sclass_lifecycle_run-M0420` | L672 | `int_inc` | `10000 -> 10001` | `fixture_numeric_constants` | `req_rec = S.Requirement("rq-t0", "Normalize repo relative path", S.Authority.USER, S.Sourc` |
| `src_sclass_lifecycle_run-M0421` | L672 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `req_rec = S.Requirement("rq-t0", "Normalize repo relative path", S.Authority.USER, S.Sourc` |
| `src_sclass_lifecycle_run-M0426` | L674 | `int_inc` | `1 -> 2` | `fixture_numeric_constants` | `obl = S.Obligation(_T0_OBLIGATION_ID, "obj-t0", 1, "Verify normalize_repo_relpath", S.Obli` |
| `src_sclass_lifecycle_run-M0427` | L674 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `obl = S.Obligation(_T0_OBLIGATION_ID, "obj-t0", 1, "Verify normalize_repo_relpath", S.Obli` |
| `src_sclass_lifecycle_run-M0435` | L676 | `bool_const_flip` | `True -> False` | `fixture_numeric_constants` | `req_ev = S.RequiredEvidence("req-key-t0", S.EvidenceKind.BEHAVIORAL, "verifier-1", ind, ()` |
| `src_sclass_lifecycle_run-M0440` | L677 | `int_inc` | `1000 -> 1001` | `fixture_numeric_constants` | `ac = S.AcceptanceContract("contract-t0", _T0_OBLIGATION_ID, 1, (req_ev,), S.EvidenceCompos` |
| `src_sclass_lifecycle_run-M0441` | L677 | `bool_const_flip` | `False -> True` | `fixture_numeric_constants` | `ac = S.AcceptanceContract("contract-t0", _T0_OBLIGATION_ID, 1, (req_ev,), S.EvidenceCompos` |
| `src_sclass_lifecycle_run-M0450` | L679 | `int_inc` | `5000 -> 5001` | `fixture_numeric_constants` | `vstep = S.VerificationStep("step-t0", S.EvidenceKind.BEHAVIORAL, "verifier-1", "1.0", art_` |
| `src_sclass_lifecycle_run-M0462` | L686 | `int_inc` | `100 -> 101` | `fixture_numeric_constants` | `req_b = _budget(tokens=100, wall_ms=60_000, cost=10)` |
| `src_sclass_lifecycle_run-M0463` | L686 | `int_inc` | `60000 -> 60001` | `fixture_numeric_constants` | `req_b = _budget(tokens=100, wall_ms=60_000, cost=10)` |
| `src_sclass_lifecycle_run-M0464` | L686 | `int_inc` | `10 -> 11` | `fixture_numeric_constants` | `req_b = _budget(tokens=100, wall_ms=60_000, cost=10)` |
| `src_sclass_lifecycle_run-M0468` | L689 | `bool_const_flip` | `False -> True` | `fixture_numeric_constants` | `prule = S.ProcessRule(exe_dig, argv_dig, False, ())` |
| `src_sclass_lifecycle_run-M0471` | L692 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `node = S.WorkNode("n-1", _T0_OBLIGATION_ID, frozenset({_T0_OBLIGATION_ID}), "Run T0 author` |
| `src_sclass_lifecycle_run-M0472` | L692 | `int_inc` | `100 -> 101` | `fixture_numeric_constants` | `node = S.WorkNode("n-1", _T0_OBLIGATION_ID, frozenset({_T0_OBLIGATION_ID}), "Run T0 author` |
| `src_sclass_lifecycle_run-M0473` | L692 | `int_inc` | `50 -> 51` | `fixture_numeric_constants` | `node = S.WorkNode("n-1", _T0_OBLIGATION_ID, frozenset({_T0_OBLIGATION_ID}), "Run T0 author` |
| `src_sclass_lifecycle_run-M0474` | L692 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `node = S.WorkNode("n-1", _T0_OBLIGATION_ID, frozenset({_T0_OBLIGATION_ID}), "Run T0 author` |
| `src_sclass_lifecycle_run-M0479` | L695 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `wg = S.WorkGraph("wg-t0", st_pre_wg.work_graph.objective_revision, st_pre_wg.work_graph.ob` |
| `src_sclass_lifecycle_run-M0480` | L695 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `wg = S.WorkGraph("wg-t0", st_pre_wg.work_graph.objective_revision, st_pre_wg.work_graph.ob` |
| `src_sclass_lifecycle_run-M0481` | L695 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `wg = S.WorkGraph("wg-t0", st_pre_wg.work_graph.objective_revision, st_pre_wg.work_graph.ob` |
| `src_sclass_lifecycle_run-M0495` | L700 | `int_inc` | `60000000000 -> 60000000001` | `fixture_numeric_constants` | `cap = S.Capability(S.ActionType.CODE_READ, scope, (), R.UtcInstant(now_ns - 60_000_000_000` |
| `src_sclass_lifecycle_run-M0496` | L700 | `int_inc` | `2 -> 3` | `fixture_numeric_constants` | `cap = S.Capability(S.ActionType.CODE_READ, scope, (), R.UtcInstant(now_ns - 60_000_000_000` |
| `src_sclass_lifecycle_run-M0497` | L701 | `int_inc` | `1 -> 2` | `fixture_numeric_constants` | `att_u = S.AdapterAttestation(1, "worker-issuer", "root", "worker-1", "worker-1", exe_dig, ` |
| `src_sclass_lifecycle_run-M0498` | L701 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `att_u = S.AdapterAttestation(1, "worker-issuer", "root", "worker-1", "worker-1", exe_dig, ` |
| `src_sclass_lifecycle_run-M0502` | L701 | `int_inc` | `60000000000 -> 60000000001` | `fixture_numeric_constants` | `att_u = S.AdapterAttestation(1, "worker-issuer", "root", "worker-1", "worker-1", exe_dig, ` |
| `src_sclass_lifecycle_run-M0503` | L701 | `int_inc` | `2 -> 3` | `fixture_numeric_constants` | `att_u = S.AdapterAttestation(1, "worker-issuer", "root", "worker-1", "worker-1", exe_dig, ` |
| `src_sclass_lifecycle_run-M0504` | L701 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `att_u = S.AdapterAttestation(1, "worker-issuer", "root", "worker-1", "worker-1", exe_dig, ` |
| `src_sclass_lifecycle_run-M0505` | L701 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `att_u = S.AdapterAttestation(1, "worker-issuer", "root", "worker-1", "worker-1", exe_dig, ` |
| `src_sclass_lifecycle_run-M0506` | L701 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `att_u = S.AdapterAttestation(1, "worker-issuer", "root", "worker-1", "worker-1", exe_dig, ` |
| `src_sclass_lifecycle_run-M0507` | L701 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `att_u = S.AdapterAttestation(1, "worker-issuer", "root", "worker-1", "worker-1", exe_dig, ` |
| `src_sclass_lifecycle_run-M0515` | L711 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `S.AuthorizationState.ALLOW, S.Authority.USER, "human-1", ("rule-1",), "bootstrap frontier"` |
| `src_sclass_lifecycle_run-M0517` | L712 | `int_inc` | `1000000000 -> 1000000001` | `fixture_numeric_constants` | `R.UtcInstant(now_ns - 1_000_000_000), R.UtcInstant(now_ns + ttl_ns * 2),` |
| `src_sclass_lifecycle_run-M0518` | L712 | `int_inc` | `2 -> 3` | `fixture_numeric_constants` | `R.UtcInstant(now_ns - 1_000_000_000), R.UtcInstant(now_ns + ttl_ns * 2),` |
| `src_sclass_lifecycle_run-M0529` | L718 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `"authorize_work_node(boot)",` |
| `src_sclass_lifecycle_run-M0530` | L724 | `int_inc` | `4000 -> 4001` | `fixture_numeric_constants` | `4000, S.ContextItem("rm", S.ContextItemKind.REPO_MAP, "s", None, None, None, pend_dig, S.D` |
| `src_sclass_lifecycle_run-M0531` | L724 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `4000, S.ContextItem("rm", S.ContextItemKind.REPO_MAP, "s", None, None, None, pend_dig, S.D` |
| `src_sclass_lifecycle_run-M0532` | L724 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `4000, S.ContextItem("rm", S.ContextItemKind.REPO_MAP, "s", None, None, None, pend_dig, S.D` |
| `src_sclass_lifecycle_run-M0533` | L724 | `int_inc` | `1 -> 2` | `fixture_numeric_constants` | `4000, S.ContextItem("rm", S.ContextItemKind.REPO_MAP, "s", None, None, None, pend_dig, S.D` |
| `src_sclass_lifecycle_run-M0534` | L724 | `int_inc` | `100 -> 101` | `fixture_numeric_constants` | `4000, S.ContextItem("rm", S.ContextItemKind.REPO_MAP, "s", None, None, None, pend_dig, S.D` |
| `src_sclass_lifecycle_run-M0535` | L725 | `int_inc` | `0 -> 1` | `fixture_numeric_constants` | `(), _T0_OBLIGATION_ID, (), (), R.TokenUsage(0, 0, 0, 0, 100, 100, 0), R.RedactionReport("p` |
| `src_sclass_lifecycle_run-M0536` | L725 | `int_inc` | `0 -> 1` | `fixture_numeric_constants` | `(), _T0_OBLIGATION_ID, (), (), R.TokenUsage(0, 0, 0, 0, 100, 100, 0), R.RedactionReport("p` |
| `src_sclass_lifecycle_run-M0537` | L725 | `int_inc` | `0 -> 1` | `fixture_numeric_constants` | `(), _T0_OBLIGATION_ID, (), (), R.TokenUsage(0, 0, 0, 0, 100, 100, 0), R.RedactionReport("p` |
| `src_sclass_lifecycle_run-M0538` | L725 | `int_inc` | `0 -> 1` | `fixture_numeric_constants` | `(), _T0_OBLIGATION_ID, (), (), R.TokenUsage(0, 0, 0, 0, 100, 100, 0), R.RedactionReport("p` |
| `src_sclass_lifecycle_run-M0539` | L725 | `int_inc` | `100 -> 101` | `fixture_numeric_constants` | `(), _T0_OBLIGATION_ID, (), (), R.TokenUsage(0, 0, 0, 0, 100, 100, 0), R.RedactionReport("p` |
| `src_sclass_lifecycle_run-M0540` | L725 | `int_inc` | `100 -> 101` | `fixture_numeric_constants` | `(), _T0_OBLIGATION_ID, (), (), R.TokenUsage(0, 0, 0, 0, 100, 100, 0), R.RedactionReport("p` |
| `src_sclass_lifecycle_run-M0541` | L725 | `int_inc` | `0 -> 1` | `fixture_numeric_constants` | `(), _T0_OBLIGATION_ID, (), (), R.TokenUsage(0, 0, 0, 0, 100, 100, 0), R.RedactionReport("p` |
| `src_sclass_lifecycle_run-M0542` | L725 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `(), _T0_OBLIGATION_ID, (), (), R.TokenUsage(0, 0, 0, 0, 100, 100, 0), R.RedactionReport("p` |
| `src_sclass_lifecycle_run-M0543` | L725 | `int_inc` | `0 -> 1` | `fixture_numeric_constants` | `(), _T0_OBLIGATION_ID, (), (), R.TokenUsage(0, 0, 0, 0, 100, 100, 0), R.RedactionReport("p` |
| `src_sclass_lifecycle_run-M0544` | L725 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `(), _T0_OBLIGATION_ID, (), (), R.TokenUsage(0, 0, 0, 0, 100, 100, 0), R.RedactionReport("p` |
| `src_sclass_lifecycle_run-M0552` | L731 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `ex_id = S.ExecutionIdentity(str(exe_path), str(exe_path), exe_dig, "1.0", "python", exe_di` |
| `src_sclass_lifecycle_run-M0553` | L731 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `ex_id = S.ExecutionIdentity(str(exe_path), str(exe_path), exe_dig, "1.0", "python", exe_di` |
| `src_sclass_lifecycle_run-M0555` | L731 | `int_inc` | `1 -> 2` | `fixture_numeric_constants` | `ex_id = S.ExecutionIdentity(str(exe_path), str(exe_path), exe_dig, "1.0", "python", exe_di` |
| `src_sclass_lifecycle_run-M0556` | L732 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `lease_tmpl = S.ExecutionLease(_T0_LEASE_ID, ws, "n-1", pend_dig, 1, "attempt-1", sb_dig, "` |
| `src_sclass_lifecycle_run-M0560` | L732 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `lease_tmpl = S.ExecutionLease(_T0_LEASE_ID, ws, "n-1", pend_dig, 1, "attempt-1", sb_dig, "` |
| `src_sclass_lifecycle_run-M0561` | L732 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `lease_tmpl = S.ExecutionLease(_T0_LEASE_ID, ws, "n-1", pend_dig, 1, "attempt-1", sb_dig, "` |
| `src_sclass_lifecycle_run-M0563` | L732 | `int_inc` | `1 -> 2` | `fixture_numeric_constants` | `lease_tmpl = S.ExecutionLease(_T0_LEASE_ID, ws, "n-1", pend_dig, 1, "attempt-1", sb_dig, "` |
| `src_sclass_lifecycle_run-M0564` | L732 | `int_inc` | `1000000000 -> 1000000001` | `fixture_numeric_constants` | `lease_tmpl = S.ExecutionLease(_T0_LEASE_ID, ws, "n-1", pend_dig, 1, "attempt-1", sb_dig, "` |
| `src_sclass_lifecycle_run-M0577` | L740 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `S.AuthorizationState.ALLOW, S.Authority.USER, "human-1", ("rule-1",), "t0 auth",` |
| `src_sclass_lifecycle_run-M0579` | L741 | `int_inc` | `1000000000 -> 1000000001` | `fixture_numeric_constants` | `R.UtcInstant(now_ns - 1_000_000_000), R.UtcInstant(now_ns + ttl_ns * 2),` |
| `src_sclass_lifecycle_run-M0580` | L741 | `int_inc` | `2 -> 3` | `fixture_numeric_constants` | `R.UtcInstant(now_ns - 1_000_000_000), R.UtcInstant(now_ns + ttl_ns * 2),` |
| `src_sclass_lifecycle_run-M0590` | L747 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `"authorize_work_node(n-1)",` |
| `src_sclass_lifecycle_run-M0598` | L752 | `int_inc` | `2 -> 3` | `fixture_numeric_constants` | `nonce = cp.issue_nonce(ws, "worker-1", req_dig, R.UtcInstant(now_ns + ttl_ns * 2), "nonce-` |
| `src_sclass_lifecycle_run-M0599` | L752 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `nonce = cp.issue_nonce(ws, "worker-1", req_dig, R.UtcInstant(now_ns + ttl_ns * 2), "nonce-` |
| `src_sclass_lifecycle_run-M0603` | L753 | `int_inc` | `1000000000 -> 1000000001` | `fixture_numeric_constants` | `claims = S.AuthorizationLeaseClaims("auth-lease-t0", _T0_DECISION_ID, req_dig, sb_dig, pol` |
| `src_sclass_lifecycle_run-M0614` | L759 | `bool_const_flip` | `False -> True` | `other` | `exec_outcome = cp.execute_authorized_work(awr, argv_ok, allow_write=False, env={})` |
| `src_sclass_lifecycle_run-M0619` | L761 | `bool_const_flip` | `True -> False` | `sort_keys_flags` | `json.dumps({"gate_result": str(exec_outcome.gate_result), "observation_id": str(getattr(ex` |
| `src_sclass_lifecycle_run-M0624` | L766 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `pub_submit("c-t0-vs", R.EventType.VERIFICATION_STARTED, "n-1", {"step_id": "step-t0"})` |
| `src_sclass_lifecycle_run-M0631` | L773 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `"c1", "verifier-1", "step-t0", S.EvidenceKind.BEHAVIORAL, _T0_OBLIGATION_ID, "req-key-t0",` |
| `src_sclass_lifecycle_run-M0638` | L776 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `"verifier-1", "1.0", R.UtcInstant(now_ns), (),` |
| `src_sclass_lifecycle_run-M0639` | L776 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `"verifier-1", "1.0", R.UtcInstant(now_ns), (),` |
| `src_sclass_lifecycle_run-M0640` | L778 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `r_tmp = S.EvidenceReceipt("tmp", S.EvidenceKind.BEHAVIORAL, r_payload, R.SignatureBlock("e` |
| `src_sclass_lifecycle_run-M0653` | L784 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `closure = S.EvidenceClosure(_T0_EVIDENCE_ID, _T0_OBLIGATION_ID, (obs_id,), st_ev.workspace` |
| `src_sclass_lifecycle_run-M0662` | L787 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `"accept_evidence",` |
| `src_sclass_lifecycle_run-M0664` | L791 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `ass_u = S.IndependentAssessment("ass-t0", _T0_EVIDENCE_ID, st_as.policy_version, st_as.wor` |
| `src_sclass_lifecycle_run-M0666` | L791 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `ass_u = S.IndependentAssessment("ass-t0", _T0_EVIDENCE_ID, st_as.policy_version, st_as.wor` |
| `src_sclass_lifecycle_run-M0667` | L791 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `ass_u = S.IndependentAssessment("ass-t0", _T0_EVIDENCE_ID, st_as.policy_version, st_as.wor` |
| `src_sclass_lifecycle_run-M0668` | L791 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `ass_u = S.IndependentAssessment("ass-t0", _T0_EVIDENCE_ID, st_as.policy_version, st_as.wor` |
| `src_sclass_lifecycle_run-M0669` | L791 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `ass_u = S.IndependentAssessment("ass-t0", _T0_EVIDENCE_ID, st_as.policy_version, st_as.wor` |
| `src_sclass_lifecycle_run-M0670` | L791 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `ass_u = S.IndependentAssessment("ass-t0", _T0_EVIDENCE_ID, st_as.policy_version, st_as.wor` |
| `src_sclass_lifecycle_run-M0671` | L791 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `ass_u = S.IndependentAssessment("ass-t0", _T0_EVIDENCE_ID, st_as.policy_version, st_as.wor` |
| `src_sclass_lifecycle_run-M0686` | L797 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `"record_assessment",` |
| `src_sclass_lifecycle_run-M0693` | L801 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `"satisfy_obligation",` |
| `src_sclass_lifecycle_run-M0700` | L810 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `_T0_RELEASE_ID, st_rel.policy_version, art_dig, "test",` |
| `src_sclass_lifecycle_run-M0701` | L811 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `tuple(sorted(S._release_scope_obligations(st_rel))), (), ("ass-t0",), (),` |
| `src_sclass_lifecycle_run-M0702` | L812 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `rel_snap, "asnap-t0", S.acceptance_snapshot_digest(st_rel.acceptance_snapshots["asnap-t0"]` |
| `src_sclass_lifecycle_run-M0707` | L816 | `str_empty` | `non-empty str -> ''` | `fixture_id_label_strings` | `"record_release_evaluation",` |
| `src_sclass_lifecycle_run-M0716` | L841 | `bool_const_flip` | `True -> False` | `sort_keys_flags` | `mcp_transcript = json.dumps({"called": called, "responses": responses}, sort_keys=True).en` |
| `src_sclass_lifecycle_run-M0719` | L846 | `bool_op_swap` | `and -> or` | `other` | `replays_eq = (len(events) > 0) and (live_digest == rep1_digest == rep2_digest)` |
| `src_sclass_lifecycle_run-M0721` | L846 | `len_off_by_one` | `len() +1` | `other` | `replays_eq = (len(events) > 0) and (live_digest == rep1_digest == rep2_digest)` |
| `src_sclass_lifecycle_run-M0722` | L846 | `len_off_by_one` | `len() -1` | `other` | `replays_eq = (len(events) > 0) and (live_digest == rep1_digest == rep2_digest)` |
| `src_sclass_lifecycle_run-M0723` | L846 | `int_inc` | `0 -> 1` | `fixture_numeric_constants` | `replays_eq = (len(events) > 0) and (live_digest == rep1_digest == rep2_digest)` |
| `src_sclass_lifecycle_run-M0749` | L902 | `branch_true_false` | `if cond -> if True` | `deleted_with_run_t0_vertical_slice` | `if authority_bundle_path is None:` |
| `src_sclass_lifecycle_run-M0752` | L904 | `str_empty` | `non-empty str -> ''` | `deleted_with_run_t0_vertical_slice` | `validate_t0_authority_bundle(authority_bundle_path, expected_mode="AUTHORITATIVE")` |
| `src_sclass_lifecycle_run-M0765` | L930 | `str_empty` | `non-empty str -> ''` | `deleted_with_run_t0_vertical_slice` | `enriched["event_store_digest"] = live_state_digest` |
| `src_sclass_lifecycle_run-M0767` | L932 | `str_empty` | `non-empty str -> ''` | `deleted_with_run_t0_vertical_slice` | `enriched["replay_2_digest"] = replay_2_digest` |
