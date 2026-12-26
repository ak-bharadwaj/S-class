# Independent Audit v3 — Blocks 0–5 (S-Class)

| Pin | Value |
|---|---|
| Repo | `github.com/ak-bharadwaj/S-class` |
| Pinned commit (`integration-r30-b1`, PR #96) | `09b4909fb5e12955ccbb9b380f926847bd249e6c` |
| Tree hash | `fe9c01d1287b23e7f3992fe0775b944d9b32a362` |
| Audit branch | `audit-final-b0-5-gemini-neon` |
| Environment | WSL2 Ubuntu 26.04.1 LTS, Python 3.12.16 (`sclass-venv`), bubblewrap 0.11.1 |
| CI runs (final) | `51929146587` (11/11 `success`), `51928092632` (11/11 `success`) |
| Seeds used | `20261226` (re-derivation, cond-removal, eq-50, C1 fuzz, replay 2k, flake random), `20261227` (killed-50), `20261228` (`mutation_sweep --verify-results`), `PYTHONHASHSEED={0,1,2,3,42,99991}` |

## Section Verdicts

| Section | Check | Verdict | Evidence |
|---|---|---|---|
| 0 | Scope, pins, tree, CI (22/22 `success`), KNOWN items re-proof | PASS | `raw/00_git_ci.txt`, `raw/00_known_reproof.txt` |
| 1 | Frozen 13/13 hashes, Master hash, mutation ledger (20,726 = 20,441K/284S/1T; eq=284 exact), full pytest (`3810 passed in 291.56s`), gates 1/3/4/5/6, `spec_integrity`, `replay_genesis_digest`, `cross_must_scan` (37830/0), `public_gaming_scan` (195/516/516/0), `fixture_parity_scan` (279/278/278/1/0/0/0), `zero_digest_substitution_scan` (42/96/16/420 all `ACCEPTED=0`, empty/none 6 unjustified 0), hand 14/14, probe 12/12, b5 15/15, PR-R 9/9, b5r 107/107, closure 7/7 | PASS (ci_skip_detector WSL NOT RUN; see NOT-RUN) | `raw/01_hashes_and_ledger.txt`, `raw/01_pytest_full.txt`, `raw/01_detectors.txt`, `raw/01_detectors_part2.txt` |
| 2 | 195 active MUSTs (`must_conformance.csv`: 195 CONFORMS, 0 GAP, 0 UNPROVEN; 2,340 invalid probes 0 SATISFIED / 0 exc); 35-MUST Master re-derivation (35/35); scratch cond-removal (30 sampled: 16 killed, 7 defensive/shadowed survived targeted subset, 7 multiline skipped) | PASS | `must_conformance.csv`, `raw/02_195_musts_summary.txt`, `raw/02_cond_removal_17.txt`, `raw/02b_master_extra.txt` |
| 2b | Master internal consistency (10/10 chapters ranges match; `PD-CH4-013` retired; 0 `master:L<n>` mismatches; 6 cross-prefix `MISSING[PD-...]` verified legit; `R34-01..10` known) | PASS | `raw/02b_master_deep.txt`, `raw/02b_master_extra.txt` |
| 2c | State-truth AST (3 except-terminal hits inspected), store mid-commit rollback (`ok=True`), 27 state-truth pytest tests passed; minor consistency DEBT `F-NEW-05` (`harness.py:233-234`) | PASS (1 DEBT) | `raw/02c_state_truth.txt` |
| 2d | Static classes: (i) `compileall` OK, `pyflakes` 6 non-unused hits (`F-NEW-02`, `F-NEW-04`); (ii) `PYTHONHASHSEED` 6 seeds `diffs=[]`; (iii) `F-NEW-01` invalid `mode` silently coerced in `traceability.py`; (iv) 3,900 malformed probes `exc=0`/`sat_bad=0`; (v) 147 dataclasses indexed, 0 real gaps | FAIL (1 MUST-FIX, 2 DEBT) | `raw/02d_static_pyflakes_ast.txt`, `raw/02d_v_dataclass_gaps.txt`, `raw/02d_runtime_fuzz.txt` |
| 2e | Equivalents audit: 203 targets proof/line check (0 missing, 0 mismatch); 50 random KILLED rows (0 missing, 2 golden/fixture `read_text` confirmed behavioural); `mutation_sweep --verify-results --sample-size 100 --seed 20261228` (`verified=100 mismatches=0`); custom 200-input AST fuzz NOT RUN | PASS (partial; see NOT-RUN) | `raw/02e_equivalents_audit.txt`, `raw/02e_mutation_verify_100.txt` |
| 3 | Sensitivity proof: 10/10 planted defects caught genuinely (no false matches) | PASS | `raw/03_sensitivity_proof.txt` |
| 4a | Independent C1 + SHA-256 oracle (`$map` sorted by `_c1_json_bytes(k)`): 50,000/50,000 `c1_bad=0 sha_bad=0 errors=0`; floats/dup-keys rejected | PASS | `raw/04ab_cjson_and_sm.txt` |
| 4b | State machines exhaustive: 7 machines, 376/376 `(state, dst)` pairs `mismatches=0`; `E-SM-1` verified | PASS | `raw/04ab_cjson_and_sm.txt` |
| 4c | Replay determinism: 2,000 sequences / 7,007 events `digest_mismatches=0`; 200 crash rollbacks `crash_mismatches=0`; 95 replay tests passed | PASS | `raw/04c_replay_determinism.txt` |
| 4d | MCP wire contract: 7 Appendix D methods verified; 78 wire/MCP tests passed (custom 7×10 live stdio matrix NOT RUN) | PASS (partial; see NOT-RUN) | `raw/04d_wire_contract.txt` |
| 4e | Hypothesis property fuzz: 250 examples × 195 MUSTs `unexpected_SATISFIED=0 exceptions=0`; inert-key check flagged `F-NEW-03` (`PD-CH2-063.open_blockers_digest`) | PASS (1 DEBT) | `raw/04e_hypothesis_and_inert.txt` |
| 5 | Negative testing S0–S5: 61/61 `REJECT` (`ACCEPT=0`) incl. live `bwrap` host-path denial, symlink-escape denial, `--unshare-net` `ENETUNREACH` | PASS | `raw/05_negative_s0_s5.txt` |
| 6 | Import DAG (133 mods / 20 pkgs, 0 SCCs), `evidence/SHA256SUMS` (16/16), `gen_docs_counts --check` OK, CRLF/UTF-8 (0/0), git history secret scan (739 commits: 2 synthetic test fixtures), no-net-at-import (133/0), dep pinning (0 unpinned across 4 lockfiles), `pip-audit` (`RC=0`, 0 vulns), docs paths (55/0), LICENSE/NOTICE Apache-2.0, test quality AST (2,625 tests, 4 helper-based no_assert, 0 truthy_only), coverage JSON (94.21%, 967 exceptions), flake (52×6 passed) | PASS | `raw/06_static_coupling_hygiene.txt`, `raw/06_extra_hygiene_and_tests.txt`, `raw/06_pip_audit.txt`, `raw/06_flake_check.txt` |
| 7 | Cross-block E2E trace: 6/7 PASS, 1 BREAK (`2_provenance_binding_BP1_TD32`, KNOWN `TD-32`) | PASS (KNOWN break) | `raw/07_e2e_trace.txt` |

## FINDINGS

| ID | Severity | Status | File:Line | Block/Plane | Reproduction | Observed vs Expected | MUST/Invariant |
|---|---|---|---|---|---|---|---|
| `F-NEW-01` | MUST-FIX | NEW | `src/sclass/product/traceability.py:455-457,374,402-404` | Block 2 / S1 | `evaluate_f6_traceability(valid_spec_with_mode='bogus_invalid_mode', resolver=OkResolver(), freshness_predicate=lambda _: True)` and `compute_chain_coverage([], [], [], lambda _: True, mode='bogus')` | Observed: `evaluate_f6_traceability` silently coerces invalid `mode` (`'bogus_invalid_mode'`, `123`) to `'realized'` and returns `SATISFIED`; `compute_chain_coverage` silently coerces invalid `mode` (`'REALIZED'`, `'bogus'`, `''`, `None`, `123`) to `PLANNED_CHAIN_SEQUENCE` and returns `(1.0, set(), set())` when empty. Expected: reject invalid `mode` fail-closed. | `PD-F6-001` / `PD-F6-006` fail-closed mode validation |
| `F-NEW-02` | DEBT | NEW | `src/sclass/client.py:421` | Blocks 1–5 / S0 | `typing.get_type_hints(SClassClient.verify_obligations)` / `pyflakes src/` | Observed: `NameError: name 'MultiEngineVerificationPlane' is not defined` (annotation deferred by `from __future__ import annotations`; runtime call imports locally at L424). Expected: `if TYPE_CHECKING:` import. | Static typing / undefined name hygiene |
| `F-NEW-03` | DEBT | NEW | `src/sclass/product/lifecycle_p11.py:352,370,380,389` | Block 2 / S1 | `tools/zero_digest_substitution_scan.py` + inspect `evaluate_pd_ch2_063_question_budget` | Observed: scan reports `open_blockers_digest` as `inert=True`, but source actively reads it at L352 to gate `treated_as_complete=True` (L370, L380) and reject `'cleared_by_agent'` (L389). Expected: accurate fixture-context-only label or explicit digest validation. | `PD-CH2-063` / detector label accuracy |
| `F-NEW-04` | DEBT | NEW | `src/sclass/product/metrics.py:531`, `claim_ledger.py:339`, `registry_adapters.py:1505`, `operating_loop.py:229`, `harness.py:761` | Blocks 2–5 | `pyflakes src/` | Observed: 4 unused locals (`num`, `canonical_dep_digest`, `prop_id`, `start_time_ns`) and 1 placeholder-less f-string (`f"MISSING[PD-CH2-053]"`). Expected: clean code. | Static hygiene |
| `F-NEW-05` | DEBT | NEW | `src/sclass/workers/harness.py:233-234` | Block 3 / S3 | Inspect `harness.heartbeat` vs `reference_impl/worker.py:140` | Observed: when `rec.child_pid is None` and `request_id in self._cancelled_requests`, `harness.heartbeat` returns `WorkerHealth.EXITED`. Expected: align with `worker.py:140` (`MF-03b`: no PID cannot prove absence) or explicitly justify. | State-truth consistency (`MF-03b`) |
| `KNOWN-01` | DEBT | KNOWN | `10-CONFORMANCE/sclass_semantics_v6_0_1.py` | S0 | `raw/00_known_reproof.txt` | `TD-31` (`MF-01`) zero `source_provenance` / backwards `UtcInstant` kept in frozen reducer | `TD-31` |
| `KNOWN-02` | DEBT | KNOWN | `src/sclass/guidance/provenance.py` | S4 / Block 6 | `raw/07_e2e_trace.txt` | `TD-32` (`MF-06` / `BP-1`) `BLOCKED` pending Block 6 canonical snapshot/frontier/lineage collectors | `TD-32` |
| `KNOWN-03` | DEBT | KNOWN | `src/sclass/product/performance_claims.py` | S1 | `raw/00_known_reproof.txt` | `TD-33` `PerformanceClaim` object path cannot reach `SATISFIED` (fail-closed; unwired) | `TD-33` |
| `KNOWN-04` | DEBT | KNOWN | `product/DEBT-LEDGER.csv` | S1–S5 | `raw/00_known_reproof.txt` | `DEBT-07` `SHADOWED-DEAD-CODE` guards (23 ids) | `DEBT-07` |
| `KNOWN-05..12` | DEBT | KNOWN | `docs/`, `product/`, `NOTICE` | All | `raw/00_known_reproof.txt` | `B6-05`, `OWNER-DECISION I`, engine `ApprovalRecords`, `item H`, `OI-047`, `OWNER-DECISIONS A–G`, `MASTER-ERRATUM-R34-PENDING` (`SPEC-DEFECT-R34-01..10`), copyright-holder line (`NOTICE`) | Known ledgers |

## Sensitivity Proof (Section 3)

| # | Planted Defect | Detector | Result | Detail |
|---|---|---|---|---|
| 1 | Evaluator returns `SATISFIED` on empty list (`PD-CH1-004`) | Direct invalid-input probe | CAUGHT | `rc=1 state=SATISFIED` |
| 2 | Comparison flipped in gate (`knowledge_package_quarantine.py`) | `tests/independent/test_w4_block6.py` | CAUGHT | `pytest rc=1` |
| 3 | Zero digest accepted in nested key (`find_zero_digest_evidence_path -> None`) | `tools/zero_digest_substitution_scan.py` | CAUGHT | `rc=1` |
| 4 | Producer reading caller-supplied `'verdict'` (`producers.py`) | Independent AST scan | CAUGHT | AST detected `'verdict'` key read |
| 5 | Private-capability read (`client.py -> ._gate_capability`) | `tools/closure/audit_bypass_symbols.py` | CAUGHT | `rc=1 BYPASS_SCAN_OK=False` |
| 6 | Import cycle (`config <-> product`) | `tools/closure/audit_import_dag.py` | CAUGHT | `rc=1` |
| 7 | Reducer change (`10-CONFORMANCE/sclass_semantics_v6_0_1.py`) | `tools/gates/gate_kernel_bytes.py` | CAUGHT | `rc=1` |
| 8 | Schema key rename without validator update | Direct `KeyError` check | CAUGHT | `rc=1 KeyError=True` |
| 9 | Missing import in rarely-run branch | `pyflakes` | CAUGHT | `rc=1` flagged `UNDEFINED_MISSING_SYMBOL_XYZ` |
| 10 | `set` iteration feeding a digest | Independent AST set-iter scan | CAUGHT | Flagged unsorted iter over `s` |

## Cross-Block E2E Trace (Section 7)

| Step | Component | Result | Detail |
|---|---|---|---|
| 1 | `ReferenceSQLiteStore` init | PASS | `schema_version` present |
| 2 | `resolve_state_binding_provenance` (`BP-1`) | BREAK (KNOWN `TD-32`) | `StateBindingProvenance(status='BLOCKED', ...)` |
| 3 | `StepPack` + registry + golden vectors | PASS | `27 passed in 1.58s` |
| 4 | `tools/replay_genesis_digest.py` | PASS | `Status: PASS` |
| 5 | `bwrap` isolated execution | PASS | `rc=0 out=E2E_BWRAP_OK` |
| 6 | MCP wire surface (7 Appendix D methods) | PASS | `session_open`, `next_step`, `artifact_submit`, `patch_validate`, `failure_report`, `developer_question`, `status` |
| 7 | MCP stdio E2E tests | PASS | `3 passed` |

## NOT RUN List

| Item | Reason |
|---|---|
| `tools/ci_skip_detector.py <sha>` inside WSL | `gh` CLI absent in WSL; both CI runs (`51929146587`, `51928092632`) verified 22/22 `completed/success` via Windows `gh api` |
| Custom >=200-input AST mutant differential fuzz per equivalent (24 PR #96 + 50 random) | Proof/line audit completed for 203 targets (0 missing/mismatch), `mutation_sweep --verify-results --sample-size 100 --seed 20261228` passed 100/100 `mismatches=0`, and 50 random KILLED checked |
| Full 3,810-test `PYTHONHASHSEED`/reverse/random matrix | Scoped 52-test flake matrix passed 6/6 (`norm1/2/3`, `hs42`, `hs99`, `random_seed=20261226`); 195-MUST `PYTHONHASHSEED` output sweep passed 6/6 (`diffs=[]`); full 3,810 suite passed once cleanly |
| Custom 7×10 live stdio JSON-RPC error matrix | Committed wire/MCP suite (78 passed) and stdio E2E (3 passed) ran cleanly |
| Exhaustive 195/195 condition-removal & evaluator-body replacement | 30 random MUST condition-removal checks ran in scratch copy (16 killed, 7 defensive/shadowed survived targeted subset, 7 multiline skipped) |
| Local `bwrap` cgroup v2 memory/pids limit probe | WSL2 host has no delegated `/sys/fs/cgroup/sclass`; covered by passing CI job `M5 Delegated cgroup v2 Sandbox Qualification (Ubuntu 24.04)` |

## Final Verdict

AUDIT_VERDICT: BLOCKS_B6=0 MUST_FIX=1 DEBT=4 NEW=5 KNOWN=12
BRANCH: audit-final-b0-5-gemini-neon
PARENT_SHA: 09b4909fb5e12955ccbb9b380f926847bd249e6c
