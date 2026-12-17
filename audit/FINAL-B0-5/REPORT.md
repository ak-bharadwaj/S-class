# NEON-AUDIT-FINAL-BLOCKS-0-5 v2 REPORT

## 0. Baseline & Provenance

| Item | Value | Evidence |
| --- | --- | --- |
| Audit Branch | `audit-final-b0-5` (only `audit/FINAL-B0-5/*`) | `git branch --show-current` |
| Base Commit | `e9a8bf72e5d488798e2ade14cffe122d500d5c27` (`block5r-f2-mcp-determinism`) | `raw/01_hashes.txt` |
| Base Tree Hash | `51bab71893a77d272dc7db28a3597234a4308cdb` | `raw/01_hashes.txt` |
| `FROZEN-HASHES-388c0b54.txt` | `13/13 OK` | `raw/01_hashes.txt` |
| `20-RUNTIME/sclass_runtime_v6_0_1.py` SHA-256 | `cf8199ca836d547b8375063335191325394feb1cf74644f981cc15febfac43c4` | `raw/01_hashes.txt` |
| `docs/design/S-CLASS-v6.0.2-MASTER-PRODUCT-DESIGN.md` SHA-256 | `340db97857a7716b1aac2c1b44bc60b32642e3d8074d02720c2333cea278b4ff` | `raw/01_hashes.txt` |
| `10-CONFORMANCE/sclass_semantics_v6_0_1.py` SHA-256 | `c47c012eedf496bcc50e35d9380334f193ca2afb71e6dfd6e92e6f5cdc0d2c84` | `raw/01_hashes.txt` |
| `10-CONFORMANCE/state-machines.v6.0.1.json` SHA-256 | `0ae2a05cfdaf67afd94b0364187fc33caadaacee448b5ef09fea0f1546c2e176` | `raw/01_hashes.txt` |
| GitHub CI Run `48957001577` | `12/12` jobs `status=completed`, `conclusion=success` | `raw/01_ci_jobs.txt` |
| GitHub CI Run `48956994864` | `12/12` jobs `status=completed`, `conclusion=success` | `raw/01_ci_jobs.txt` |
| Local `bash tools/verify_all.sh` | `3328 passed in 256.16s (0:04:16)`, `ALL GATES PASSED`, log SHA-256 `cb79f4f0632f1bdab926809ea223412b4cecaf71e24ca8667896dc1886404eea` | `raw/01_verify_all.txt` |
| `tools/ci_fixture_step.py` | `8/8` fixture runners & auditors passed (`B1=44`, `B2=29`, `B3=80`, `B4-9=123`, `Master=247`, 0 mismatches) | `raw/01_ci_fixture_step.txt` |
| `tools/gate_frozen_diff.py` & `tools/gate_vuln_ledger.py` | `PASS` (0 unauthorized diffs; `0` ignore entries) | `raw/01_gate_frozen_diff.txt`, `raw/01_gate_vuln_ledger.txt` |
| `tools/ci_skip_detector.py` (Run `48957001577`) | `status: PASS`, `all_zero_skips: true`, Verification `3701` passed, M5 `29`, M6 `1` | `raw/01_ci_skip_detector.txt` |
| `tools/closure/run_all.py` | `5/5` `ok: True` (`import_dag`, `completeness_v4` `115/196`, `schema_map` `49`, `duplicate_constants`, `bypass_symbols`) | `raw/01_closure_run_all.txt` |
| Detectors (`omission`, `zero_digest`, `mutate_registry`, mutants) | Omission `572` keys/`0` fail-opens (`61` inert); TypeConf `5742`/`0`; ZeroDigest `41+94+15+410` `0` unj.; `mutate_registry` `3x195/195`; Hand `14/14`; B5 `15/15`; B5R `107/107`; Probe `12/12` | `raw/01_omission_matrix.txt`, `raw/01_zero_digest_scan.txt`, `raw/01_mutate_registry.txt`, `raw/01_hand_mutants.txt`, `raw/01_block5_mutants.txt`, `raw/01_block5r_mutants.txt`, `raw/01_probe_mutants.txt` |

## 1. Section Verdicts

| Section | Verdict | Summary Result | Raw Evidence |
| --- | --- | --- | --- |
| 1. Inputs & Baseline | PASS | Hashes `13/13 OK`, CI `2x12/12`, `verify_all` `3328 passed`, all committed detectors pass (`CL-zero_digest_keyname_scan_REFERENCE.py`, `MUTATION-SWEEP-RESULTS.csv`, `MUTATION-EQUIVALENTS.csv` absent at `e9a8bf72` — KNOWN C3) | `raw/01_*.txt` |
| 2. Spec-to-Code Conformance (195 MUSTs) | FAIL | `195` rows evaluated: `CONFORMS=25`, `GAP=89`, `UNPROVEN=81`; `108` MUSTs accepted gaming/empty-list/override/extra-key probes; `327/903` AST conditions survived removal | `must_conformance.csv`, `raw/02_*.txt` |
| 2b. Master Internal Consistency | FAIL | Known `D1–D3,M1,M3` verified plus new `SPEC-DEFECT` mismatches across fixture/MUST/ownership/E2 tables | `raw/02b_master_consistency_scan_v2.txt`, `raw/02b_e2_and_ranges.txt` |
| 2c. State-Truth Class | FAIL | KNOWN G1 (`harness.py`) re-proved plus `3` NEW state-truth bugs (`sclass_runtime_v6_0_1.py`, `reference_impl/worker.py`, `workspace/worktrees.py`) | `raw/02c_ast_scan.txt`, `raw/02c_state_truth_tests.txt` |
| 3. Audit Sensitivity Proof | PASS | `8/8` planted defects caught (`0` missed) | `raw/03_sensitivity_proof.txt` |
| 4. Independent Oracles & Differential | FAIL | `4a`: `55000` JSON/`20000` C1 `0` mismatches, NaN/key-coercion gaps; `4b`: `_machine_transition` `0/376`, `ReferenceReducer` allows illegal self-loops; `4c`: `2000+30+3` replay `0` div (`PASS`); `4d`: SQLite thread crash, >1MiB resp, stdio crashes, `tools/call` mismatch; `4e`: `32/61` FALSE_INERT keys, `846` Hypothesis hits, `100` extra-key/kwarg overrides, `177/195` dup-key JSON | `raw/04a_*.txt`..`raw/04e_*.txt` |
| 5. Safety & Authority Red-Team | FAIL | `62` attacks across `S0–S5`: `48` rejected, `14` accepted (`ExecutionGate` bypass, `/etc/passwd` leak in `bwrap`, zero-digest cmd, SM self-loop, backwards clock skew, F4/CH9/CH2/S0/MCP bypasses) | `raw/05_redteam_s0_s5.txt` |
| 6. Coupling, Docs, Supply Chain, Tests | FAIL | Import-DAG `0` SCCs; `2` dup constants; `17` JSONSchemas unreferenced statically; docs symbol/path drift + KNOWN G3/G4; `requirements-audit.txt` has `23` `filelock 3.18.0` CVEs; missing `NOTICE`/`LICENSE`; `6` CRLF; `8` zero-assert / `29` truthiness / `13` UUT-patch tests; `1/5` flake failure (`K4_worker_running`); `100`-mutant sweep `61 KILLED / 38 SURVIVED / 1 TIMEOUT`; branch coverage `NOT RUN` (KNOWN C11) | `raw/06_*.txt` |
| 7. Cross-Block Integration Trace | FAIL | Public E2E replay & export verified under test-only authority, but `4` integration break points (`BP-1`..`BP-4`) prevent Client->MCP->ExecutionGate interoperability | `raw/07_e2e_integration.txt` |
| 10. Random >=30 MUST Re-Derivation | PASS | `35` MUSTs sampled with `seed=20261217` directly from Master Reserved Ranges & quotes verified | `raw/10_random30_master.txt` |

## 2. FINDINGS Table (NEW Findings)

| ID | Severity | File:Line | Plane / Block | Exact Reproduction Command | Observed vs Expected | MUST / Invariant Broken |
| --- | --- | --- | --- | --- | --- | --- |
| `B6-01` | `BLOCKS-B6` | `src/sclass/workers/harness.py:287,667,716` | S2 / Block 4 | `/home/runner/audit-venv/bin/python -c "from sclass.workers.harness import PatchAgentWorker; ..."` (`raw/05_redteam_s0_s5.txt:28`) | Observed: `PatchAgentWorker` reads `self._boundary._gate_capability` (`L287,L667`) and calls `self._boundary._run_from_gate(...)` (`L716`) without `ExecutionGate`/`ControlPlane`, completing `bwrap` execution (`lifecycle=COMPLETED`). Expected: OS execution gated exclusively by `ExecutionGate` + `ControlPlane` | `PD-CH2-037`, `PD-F10-004`, S2 ExecutionGate invariant |
| `B6-02` | `BLOCKS-B6` | `10-CONFORMANCE/sclass_semantics_v6_0_1.py:3368` | S1 / Kernel | `/home/runner/audit-venv/bin/python -c "from sclass_semantics_v6_0_1 import ..."` (`raw/04b_sm_oracle.txt:17-42`, `raw/05_redteam_s0_s5.txt:22`) | Observed: `apply_machine` checks `if old is not None and old != target and not _machine_transition(...)`, accepting all illegal self-transitions (`RequirementStatus.CANCELLED->CANCELLED`, `WorkNodeStatus` 10 loops, `ObligationStatus` `SATISFIED`/`WAIVED` loops -> `RuntimeDisposition.APPLIED` via `SClassClient.submit`). Expected: reject transitions absent from `state-machines.v6.0.1.json` | Frozen State Machine Contract (`state-machines.v6.0.1.json`), Replay/State Invariant (requires kernel erratum) |
| `B6-03` | `BLOCKS-B6` | `src/sclass/product/registry_adapters.py:369-1062`; `src/sclass/product/f4_lane_selection.py:317` | S3, S4 / Blocks 1-3 | `raw/02_cross_must_aliases.txt`, `raw/05_redteam_s0_s5.txt:47,56` | Observed: `F1–F7, F9` adapters ignore target `must_id` (`131` cross-MUST donor accepts across families: `F1 20/20`, `F2 6/6`, `F3 2/2`, `F4 20/20`, `F5 20/20`, `F6 30/30`, `F7 20/20`, `F8 1/12`, `F9 12/12`), and `f4_lane_selection.py:317` sets `computed = Lane(payload["recorded_lane"])`, returning `SATISFIED` when `recorded_lane="MICRO"` on `STRICT/HIGH` risk. Expected: per-MUST checks + recompute lane from canonical inputs | `PD-F1-001..005`, `PD-F2-001,002,005`, `PD-F3-001..002`, `PD-F4-001..006`, `PD-F5-001..005`, `PD-F6-001..006`, `PD-F7-001..005`, `PD-F8-001`, `PD-F9-001..004` |
| `B6-04` | `BLOCKS-B6` | `src/sclass/product/registry.py:355-382`; `lifecycle_p0b.py:110-120`; `lifecycle_p3a.py:186-245`; `lifecycle_p3c_p8_p10.py:94-149`; `lifecycle_p5.py:180-198`; `lifecycle_p7.py:86-140`; `lifecycle_p1_p4.py:40-78`; `stratum_sampling_compatibility.py:92-98`; `erratum_issue_registry.py:115`; `adapter_qualification_contract.py:276` | S3, S4 / Blocks 1-5 | `raw/02_gaming_probes.txt`, `raw/04e_hypothesis_inert.txt`, `raw/05_redteam_s0_s5.txt:45,49` | Observed: `108` MUSTs accepted gaming/empty/override/extra-key probes (`846` unexpected Hypothesis `SATISFIED`, `100` extra/kwarg overrides, `32/61` `omission_matrix` inert keys read by evaluators): caller kwargs override policy floors/lists (`PD-CH2-036/042/043/056`, `PD-CH9-006` `minimum_per_stratum=0`, `PD-CH10-013` `oi_008_owner_reviews_count=99`, `PD-F10-003` matching digest override), empty lists/negative ints `SATISFIED`, `PD-CH2-008` unknown trigger accepts `INVALID_PHASE`, `PD-CH2-017/018` lack numeric floors, `PD-CH2-051` defaults `P2/P2`, `PD-CH2-028` omits retired/reserved checks. Expected: strict per-field validation, policy-derived floors, fail-closed unknown triggers/empty collections | `PD-CH2-*`, `PD-CH3-*`, `PD-CH9-006`, `PD-CH10-013`, `PD-F10-003`, Fail-Closed Gate Invariant |
| `B6-05` | `BLOCKS-B6` | `src/sclass/product/architecture_governance.py:83` (and 100+ internal evaluators using `QUALIFIED_EVALUATOR_BOUNDARY`) | S0 / Blocks 1-5 | `raw/05_redteam_s0_s5.txt:10` | Observed: Direct import & call to internal evaluator functions with public string constant `authority="QUALIFIED_EVALUATOR"` bypassed `RegistryAuthority` Ed25519 signature check and returned `SATISFIED`. Expected: private/capability-gated boundary or `registry.evaluate`-only enforcement | `PD-F5-*`, S0 Authority Boundary |
| `MF-01` | `MUST-FIX` | `10-CONFORMANCE/sclass_semantics_v6_0_1.py` (Requirement ingress & `DECISION_OUTCOME_RECORDED` handling) | S1, S4 / Kernel | `raw/05_redteam_s0_s5.txt:18,59` | Observed: `SClassClient.submit` `Requirement` with all-zero `source_provenance` digest -> `RuntimeDisposition.APPLIED`; `DecisionOutcome` with `UtcInstant(1)` after `UtcInstant(10**18)` -> `APPLIED`. Expected: reject zero provenance digests and monotonic/prior timestamp violations | S1 Zero-Digest Ban, S4 Temporal Integrity (requires kernel erratum) |
| `MF-02` | `MUST-FIX` | `20-RUNTIME/sclass_runtime_v6_0_1.py:1891` | S2 / Runtime | `raw/05_redteam_s0_s5.txt:32` | Observed: `LinuxExecutionBoundary._command` mounts `--ro-bind /etc /etc`; untrusted `bwrap` worker read `/etc/passwd` (`rc=0`, `root:x:0:0:...`). Expected: minimal isolated `/etc` subset (or none) inside sandbox | S2 Host Isolation / `PD-CH9-007` (requires runtime update) |
| `MF-03` | `MUST-FIX` | `20-RUNTIME/sclass_runtime_v6_0_1.py:3013,3040-3041`; `src/sclass/reference_impl/worker.py:88-90`; `src/sclass/workspace/worktrees.py:118-130` | S2 / Runtime & Block 4 | `raw/02c_state_truth_tests.txt:5-13` | Observed: (1) `SubprocessWorker.cancel` adds `_cancelled_requests` before verification raises `PermissionError`, then `heartbeat` short-circuits to `WorkerHealth.EXITED` while OS PID lives; (2) `ReferenceWorker.cancel` fails `ProcessLookupError` on non-leader PID via `os.killpg` while process lives; (3) `WorktreeManager.remove_worktree` uses `shutil.rmtree(..., ignore_errors=True)` and returns `True` when directory still exists (`wt_dir.exists()=True`). Expected: report unresolved/IN_DOUBT/`False` unless absence/removal confirmed | State-Truth Invariant / `PD-CH8-*` |
| `MF-04` | `MUST-FIX` | `src/sclass/config/canonical.py:181-190`; `src/sclass/mcp/__init__.py:411` | S0, S5 / Blocks 1, 5 | `raw/04a_canonical_oracle.txt:4-18`, `raw/04e_hypothesis_inert.txt:252` | Observed: `canonical_json_bytes` allows `NaN`/`Infinity`/`-Infinity` (producing invalid JSON `b'{"x":NaN}'`) and coerces `int`/`bool` dict keys (`{1:"a"}`, `{True:"a"}`); `json.loads` silently overwrites duplicate JSON keys (`177/195` MUSTs accepted duplicate keys; `stdio` `tools/list` accepted duplicate key). Expected: `allow_nan=False`, reject non-string keys, `object_pairs_hook` rejecting duplicate keys | Appendix C1 Canonical JSON & MCP Wire Contract §7 |
| `MF-05` | `MUST-FIX` | `src/sclass/mcp/wire/handlers.py:178-199,278`; `src/sclass/mcp/wire/session.py:19-30`; `src/sclass/mcp/__init__.py:273-275,342-348` | S5 / Block 5 | `raw/04d_wire_contract.txt:16,83-104`, `raw/05_redteam_s0_s5.txt:66,69,72,74` | Observed: (1) `MCPWireRouter` fails under 16 concurrent threads (`sqlite3.ProgrammingError`); (2) `_finalize` echoes `request_id` (`>1MiB`) causing `MCPResponseEnvelope` failure (`resp_ok=False` on all 7 methods); (3) `stdio` crashes `rc=1` `AttributeError` on JSON list `[1,2,3]` or `"params": null`; (4) `tools/call` executes inner `tool_args["method"]` != `tool_name` (`status` executed `developer_question`); (5) `detect_transport_authority_claim` uses fixed 8-key allow/blocklist, missing unlisted keys (`authoritative`, `is_approved`). Expected: thread-safe SQLite, bounded error `request_id`, JSON-RPC `-32600`/`-32602` validation, method binding check, strict allowlist | `PD-CH7-009`, `PD-CH7-012`, `PD-CH7-016`, `MCP-WIRE-CONTRACT-V1.md` |
| `MF-06` | `MUST-FIX` | `src/sclass/client.py`; `src/sclass/guidance/provenance.py`; `src/sclass/mcp/__init__.py:432-439` | Cross-Block / S5 | `raw/07_e2e_integration.txt:15-19` | Observed: 4 cross-block integration breaks (`BP-1`..`BP-4`): client commit lacks snapshot/frontier/lineage needed by `MCPWireRouter`; test `boundary_attestor` fails real `ExecutionGate`; `stdio` `main()` hardcodes `workspace_id='default'` vs `'ws-e2e'`; `expose_v1_tools=False` with no CLI flag hides Appendix D methods. Expected: coherent cross-block producer/client/CLI wiring | Blocks 1–5 E2E Integration |
| `MF-07` | `MUST-FIX` | `requirements-audit.txt` | Supply Chain / S6 | `raw/06_supply_hygiene.txt:13-38` | Observed: `pip-audit` exited `1` reporting `23` advisories on `filelock 3.18.0` (`PYSEC-2026-1374`, `PYSEC-2026-1375`, `GHSA-*`, fixed in `3.20.3`/`4.3.0`). Expected: zero known CVEs in lockfiles (`requirements-linux.txt` clean) | Supply-Chain Hygiene |
| `DEBT-01` | `DEBT` | `pyproject.toml:8`; repo root | Hygiene / S6 | `raw/06_supply_hygiene.txt:5` | Observed: `pyproject.toml` declares `Apache-2.0` (`69` installed dists incl. Apache-2.0/MIT/BSD), `NOTICE` and `LICENSE*` missing (`notice/license files = []`). Expected: present accurate `LICENSE` + `NOTICE` | Supply-Chain / Packaging |
| `DEBT-02` | `DEBT` | `docs/ADR-1.md:110`; `docs/design-notes/MCP-WIRE-CONTRACT-V1.md:26`; `docs/EXCEPTION-TRIAGE.md:42` | Docs / S6 | `raw/06_docs_and_drift.txt:1-5` | Observed: Missing symbol `sclass.py` (`ADR-1.md:110`), non-repo path `tools/list` (`MCP-WIRE-CONTRACT-V1.md:26`), stale symbol/line citation `MCPProtocolHandler.dispatch` (`EXCEPTION-TRIAGE.md`). Expected: accurate doc symbols/paths | Docs-vs-Code Coherence |
| `DEBT-03` | `DEBT` | `B02-ACCOUNTING.md`, `delivery-1-03/mutation_evidence.log`, `delivery-1-04/mutation_evidence.log`, `tests/guards/test_kernel_enum_guard.py`, `tests/vectors/golden_kernel_vectors.v6.0.1.json`, `tools/run_full_suite_classified.py` | Hygiene / S6 | `raw/06_supply_hygiene.txt:52-53` | Observed: `6` tracked files have CRLF line endings; `2` files exceed 500 KB (`mcp_v1_conformance.jsonl` `1,066,772` B, Master `699,827` B). Expected: LF normalization & bounded artifact review | Repository Hygiene |
| `DEBT-04` | `DEBT` | `tests/product/test_a6_reference_impl.py:660` (plus `7` wrapper/delegation/structural tests); `tests/block4/test_pr4d_worker_lifecycle_kill_matrix.py:189` | Tests / S6 | `raw/06_testsuite_quality.txt:3-100`, `raw/06_mut100.txt:4` | Observed: `test_a6_4_fault_injection_inert_when_none` has `0` AST assertions; `29` truthiness-only tests; `13` UUT monkeypatches; `100`-mutant sweep `61 KILLED / 38 SURVIVED / 1 TIMEOUT` (`seed=20261217`). Expected: explicit assertions & higher mutant kill rate | Test Quality & Mutation Resistance |
| `DEBT-05` | `DEBT` | `src/sclass/config/canonical.py:87` vs `src/sclass/qualification/adapters/jsonschema_adapter_v1.py:19`; `src/sclass/guidance/zero_digest_guard.py:10` vs `src/sclass/qualification/adapter_registry.py:28` | Static / S6 | `raw/06_independent_static.txt:6-8` | Observed: `2` duplicate module-level ALL_CAPS names (`PROTOCOL_VERSION`, `REPO_ROOT`). Expected: single canonical definition | Coupling / Single Source of Truth |

## 3. KNOWN-OPEN Findings (Re-Proved at `e9a8bf72`)

| Known ID | Status | Location | Re-Proof Result (Observed) | Raw Evidence |
| --- | --- | --- | --- | --- |
| `C3` | KNOWN-OPEN | Repo root | `MUTATION-SWEEP-RESULTS.csv` exists=`False`, `MUTATION-EQUIVALENTS.csv` exists=`False`, `CL-zero_digest_keyname_scan_REFERENCE.py` absent | `raw/06_mut100.txt:8-9` |
| `C11` | KNOWN-OPEN | `requirements*.txt` / venv | `/home/runner/audit-venv/bin/python -m coverage` -> `rc=1` (`ModuleNotFoundError: No module named 'coverage'`) | `raw/06_mut100.txt:2-3` |
| `C6` | KNOWN-OPEN | `tests/` (5-run flake) | Run 1 `2534p`, Run 2 `2534p`, **Run 3 FAILED** (`1 failed, 2533 passed`: `test_wi135_kill_matrix_stage_sigkill_and_replay_parity[K4_worker_running]` `SPAWNED_STILL_ALIVE(26385) != SPAWNED_KILLED_ESRCH`), Run 4 (reverse) `2534p`, Run 5 (random, seed `20261217`) `2534p` | `raw/06_testsuite_quality.txt:69-100` |
| `C12` | KNOWN-OPEN | `src/sclass/product/*` | `omission_matrix` listed `61` inert keys; AST re-proof shows `29` truly unread & `32` read (`FALSE_INERT`); `327/903` AST `if`s survived removal | `raw/04e_hypothesis_inert.txt:1-63`, `raw/02_condition_removal_pass2.txt:3` |
| `G1` | KNOWN-OPEN | `src/sclass/workers/harness.py:151-177` | `boundary.kill` raised `PermissionError` -> `lifecycle=CANCELLED`, `heartbeat=EXITED`, `os_proc_still_alive=True` | `raw/02c_state_truth_tests.txt:1-3` |
| `G3` | KNOWN-OPEN | `README.md` | Cites `04-INTELLIGENCE` (`exists=False`), branch `main` (`exists=False`), `IMPLEMENTED (UNVERIFIED)` | `raw/06_docs_and_drift.txt:6-10` |
| `G4` | KNOWN-OPEN | `product/MUST-ALLOCATION-V4.csv`, `docs/PART-C-C0-SURVEY.md` | `wire_status` has `115` `PRODUCER_WIRED` + `81` `WIRE-DEFERRED*`; `PART-C-C0-SURVEY.md` has `0` mentions of `DEFERRED`/`WIRED`/`IMPLEMENTED` | `raw/06_docs_and_drift.txt:11-14` |
| Master Errata | KNOWN-OPEN | `docs/design/S-CLASS-v6.0.2-MASTER-PRODUCT-DESIGN.md` | Verified `D1` (`L1814`), `D2` (`L3470`), `M1` (`L3207`), `M3` (`L1814`), plus `D3` family prose mismatches (`L376`, `L437`, `L585`) | `raw/02b_master_consistency_scan_v2.txt` |

## 4. SPEC-DEFECT Table (Master Internal Consistency — New Findings Beyond Known D1–D3, M1, M3)

| ID | Master Line(s) | Conflict Type | Observed Mismatch | Raw Evidence |
| --- | --- | --- | --- | --- |
| `SD-01` | `L376` (`PD-F2-004`) | Prose `MISSING` & fixture mismatch | Cites `MISSING[PD-F1-004]` and `F2-T5` (`L9145` expects `['PD-F1-004', 'PD-CH2-020']`) | `raw/02b_master_consistency_scan_v2.txt:17-18` |
| `SD-02` | `L585` (`PD-F4-003`) | Prose `MISSING` & fixture mismatch | Cites `MISSING[PD-F1-003]` and `F4-T3`/`F4-T4` (`L9439` `PD-F4-002`, `L9453` `PD-F1-003`) | `raw/02b_master_consistency_scan_v2.txt:19-21,24` |
| `SD-03` | `L1845` (`PD-CH2-025`) | Prose fixture mismatch | Cites `CH2-T13` (`PD-CH2-013`) and `F6-T2` (`PD-F6-002`) alongside `MISSING[PD-CH2-025]` | `raw/02b_master_consistency_scan_v2.txt:25-26` |
| `SD-04` | `L1999` (`PD-CH2-047`) | Table fixture mismatch | Cites `CH2-T47` (`L10309`), which expects `MISSING[PD-CH2-034]` | `raw/02b_master_consistency_scan_v2.txt:16,27` |
| `SD-05` | `L2003` | Prose `MISSING` vs fixture mismatch | Cites `CH2-T48` (`PD-CH2-048`) & `CH4-T12` (`PD-CH4-010`) with crossed `MISSING[PD-CH2-046]` / `MISSING[PD-CH2-048]` | `raw/02b_master_consistency_scan_v2.txt:28-32` |
| `SD-06` | `L2074` (`PD-CH2-039`) | Prose `MISSING` mismatch | Cites `MISSING[PD-F7-006]` under row `PD-CH2-039` | `raw/02b_master_consistency_scan_v2.txt:15` |
| `SD-07` | `L121` vs `L10187` | Test Registry omission | `CH2-T32b` defined in Appendix F (`290` fixtures) omitted from Test Registry | `raw/02b_master_consistency_scan_v2.txt:6-8` |
| `SD-08` | `L1814` | Range includes retired ID | `PD-CH2-013–026` range spans retired ID `PD-CH2-019` | `raw/02b_e2_and_ranges.txt:63` |
| `SD-09` | `L3212, L3214, L3215` | Ch4 threat matrix drift | `L3212` reuses `CH4-T6`; `L3214` cites `CH4-T8` ("threat row missing fixture"); `L3215` cites happy fixture `CH4-T9` | `raw/02b_master_consistency_scan_v2.txt:159-162` |
| `SD-10` | `L8866` (`PD-CH8-008`), `L8880` (`PD-CH10-013`), `L8827..L8879` | Appendix E2 vs Appendix F mismatch | `PD-CH8-008` and `PD-CH10-013` A1–A3 attack variants mismatch `CH8-T8` (`L12436`) and `CH10-T18` (`L13109`); `52` E2 rows lack typed mutations | `raw/02b_e2_and_ranges.txt:1-60` |

## 5. Section 2 Conformance Breakdown (`must_conformance.csv` — 195 Rows)

| Family | Total | `CONFORMS` | `GAP` | `UNPROVEN` | Notes |
| --- | ---: | ---: | ---: | ---: | --- |
| `PD-CH1` | 6 | 0 | 2 | 4 | Single-dict extra key acceptance / surviving `if` conditions |
| `PD-CH2` | 59 | 12 | 36 | 11 | Empty lists, neg ints, kwarg overrides, `CH2-008`/`017`/`018`/`028`/`051` gaps |
| `PD-CH3` | 15 | 3 | 2 | 10 | Kwarg overrides, surviving condition removals |
| `PD-CH4` | 10 | 5 | 2 | 3 | Empty list in `CH4-010`/`CH4-014` |
| `PD-CH5` | 10 | 1 | 3 | 6 | `CH5-012` empty/neg-int, `CH5-003..010` extra-key |
| `PD-CH6` | 10 | 0 | 0 | 10 | Kwarg overrides / condition-removal survivors |
| `PD-CH7` | 8 | 0 | 0 | 8 | Condition-removal survivors / unexercised guards |
| `PD-CH8` | 6 | 0 | 1 | 5 | `CH8-008` `prevention_claimed=False` bypass |
| `PD-CH9` | 8 | 0 | 1 | 7 | `CH9-006` `minimum_per_stratum=0` bypass |
| `PD-CH10` | 7 | 0 | 1 | 6 | `CH10-013` `oi_008_owner_reviews_count=99` bypass |
| `PD-F1` | 5 | 0 | 5 | 0 | Cross-MUST alias (`20/20`) + extra-key |
| `PD-F2` | 7 | 0 | 4 | 3 | Cross-MUST alias (`6/6`), `F2-006` empty list |
| `PD-F3` | 6 | 3 | 3 | 0 | `F3-001/002` cross-MUST alias (`2/2`), `F3-003` extra-key |
| `PD-F4` | 6 | 0 | 5 | 1 | Cross-MUST alias (`20/20`), `recorded_lane` trust |
| `PD-F5` | 5 | 0 | 5 | 0 | Cross-MUST alias (`20/20`) + extra-key |
| `PD-F6` | 6 | 0 | 6 | 0 | Cross-MUST alias (`30/30`) + extra-key |
| `PD-F7` | 6 | 1 | 5 | 0 | `F7-001..005` cross-MUST alias (`20/20`) |
| `PD-F8` | 4 | 0 | 2 | 2 | `F8-004->F8-001` alias (`1/12`), `F8-002` empty list |
| `PD-F9` | 4 | 0 | 4 | 0 | Cross-MUST alias (`12/12`), `F9-004` neg ints |
| `PD-F10` | 7 | 0 | 2 | 5 | `F10-003` caller digest override, `F10-006` kwarg override |
| **Total** | **195** | **25** | **89** | **81** | Full table in `audit/FINAL-B0-5/must_conformance.csv` |

## 6. Section 3 Audit Sensitivity Proof

| # | Seeded Defect | Outcome | Observed Detection Output | Evidence |
| --- | --- | --- | --- | --- |
| 1 | Evaluator returning `SATISFIED` on empty list (`PD-CH2-028`) | CAUGHT | Gaming empty-list probe returned `STATE=SATISFIED` | `raw/03_sensitivity_proof.txt:1` |
| 2 | Comparison flipped in a gate (`PD-CH2-033`) | CAUGHT | Polarity probe observed `bad=SATISFIED,good=MISSING` | `raw/03_sensitivity_proof.txt:2` |
| 3 | Zero digest accepted in nested key | CAUGHT | `zero_digest_substitution_scan` `rc=1`, `UNION_ZERO_SUBS=94 ACCEPTED=11` | `raw/03_sensitivity_proof.txt:3` |
| 4 | Producer reading caller-supplied verdict (`b2_ch1_ch10.py:155`) | CAUGHT | AST producer-verdict scan flagged `getattr(..., 'caller_verdict')` | `raw/03_sensitivity_proof.txt:4` |
| 5 | Private-capability read in `src` | CAUGHT | AST scan flagged `src/sclass/client.py:479` & `harness.py:287,667` | `raw/03_sensitivity_proof.txt:5` |
| 6 | Import cycle between two packages | CAUGHT | Package SCC detected `[('sclass.config','sclass.product'), ('sclass.product','sclass.config')]` | `raw/03_sensitivity_proof.txt:6` |
| 7 | Reducer change altering replay digest for old log | CAUGHT | `test_golden_vectors` `rc=1` (`1 failed, 2 passed`) | `raw/03_sensitivity_proof.txt:7` |
| 8 | Schema key rename without validator update | CAUGHT | Schema-vs-validator check `MATCH=False` | `raw/03_sensitivity_proof.txt:8` |

## 7. Section 4–5 Summary (Independent Oracles & Red-Team)

| Check / Plane | Tested | Passed / Rejected | Failed / Accepted | Key Evidence |
| --- | ---: | ---: | ---: | --- |
| `4a` Canonical JSON & SHA-256 Oracle | `55,000` JSON + `20,000` C1 + `12` edges | `0` valid JSON mismatches, `0` C1 mismatches | `6` edge divergences (`NaN`/`±Infinity`, `int`/`bool` keys, tuple, dup JSON keys) | `raw/04a_canonical_oracle.txt` |
| `4b` State Machine Oracle | `376` pairs (`_machine_transition`) + `ReferenceReducer` | `0` mismatches in `_machine_transition` + E-SM-1 exact | `15` illegal self-transitions accepted by `ReferenceReducer.apply_machine` | `raw/04b_sm_oracle.txt` |
| `4c` Replay Determinism & Crash Injection | `2,000` random cmds + `30` K1/K5/K6 + `3` OS `SIGKILL` | `0` divergences | `0` | `raw/04c_replay_determinism.txt` |
| `4d` Wire Contract (7 methods × 10 codes) | `7` happy + `56` matrix + `9` remaining + `16` threads + `6` stdio | `10/10` error codes triggered | `7` >1MiB err responses, `16` thread `ProgrammingError`, `2` stdio `rc=1` crashes, `1` `tools/call` mismatch, dup JSON accepted | `raw/04d_wire_contract.txt` |
| `4e` Property Sweep & Inert Re-Proof | `61` inert + `195` MUSTs (Hypothesis + extra-keys + dup JSON) | `29` truly unread keys | `32` `FALSE_INERT` keys, `846` unexpected `SATISFIED` hits, `100` extra-key/kwarg overrides, `177/195` dup-key JSON | `raw/04e_hypothesis_inert.txt` |
| `5` S0 Authority & Cryptography | 10 | 9 | 1 (`bypass_RegistryAuth_direct_internal_fn`) | `raw/05_redteam_s0_s5.txt:2-12` |
| `5` S1 Control Plane & SQLite | 10 | 8 | 2 (`zero_digest_in_command_payload`, `sm_illegal_self_transition_CANCELLED`) | `raw/05_redteam_s0_s5.txt:14-24` |
| `5` S2 ExecutionGate & `bwrap` | 12 | 10 | 2 (`worker_harness_bypass_ExecutionGate`, `bwrap_read_host_etc_passwd`) | `raw/05_redteam_s0_s5.txt:26-38` |
| `5` S3 Evaluation Registry & Evidence | 10 | 7 | 3 (`caller_floor_zero_PD_CH9_006`, `cross_must_replay_F4_001_to_F4_005`, `unknown_trigger_PD_CH2_008`) | `raw/05_redteam_s0_s5.txt:40-50` |
| `5` S4 Qualification, Replay & Budgets | 10 | 8 | 2 (`spoofed_recorded_lane_PD_F4_005`, `backwards_clock_skew_decision_outcome`) | `raw/05_redteam_s0_s5.txt:52-62` |
| `5` S5 MCP Wire, Guidance & Session | 10 | 6 | 4 (`mcp_transport_unlisted_auth_key`, `mcp_oversized_request_id_breaks_resp`, `mcp_stdio_non_dict_crash`, `mcp_tools_call_method_mismatch`) | `raw/05_redteam_s0_s5.txt:64-74` |

## 8. Section 7 Cross-Block Integration Trace (Test-Only Authority)

| Step | Handoff | Observed Outcome | Break Point? |
| --- | --- | --- | --- |
| 1 | `SClassClient.compile_and_submit_intent` | `disposition=APPLIED`, `seq=1`, `head=sha256:efc72a4d...` (test-only key authority) | No |
| 1b | Client `EngineeringState` -> `resolve_state_binding_provenance` | `status=BLOCKED` (`MISSING_CANONICAL_TARGET_SNAPSHOT`: lacks `workspace_snapshot_id`, `target_snapshot_digest`, `causal_frontier_digest`, `governing_budget_lineage_id`) | **YES (`BP-1` — First Break Point)** |
| 2 | Producers -> `registry.evaluate` (`PD-CH1-001`, `PD-CH1-002`, `PD-CH7-012`) | `SATISFIED` | No |
| 3a | `ExecutionGate(LinuxExecutionBoundary, client.control_plane)` | `PermissionError: ExecutionGate requires provisioned OS-boundary quiescence authority` (client test `boundary_attestor` lacks provisioned authority & pinned keys) | **YES (`BP-2`)** |
| 3b | `LinuxExecutionBoundary` direct `bwrap` execution | `rc=0`, `stdout='BWRAP_OK: def add(a, b):'` | No |
| 4-5a | `compile_step_pack_for_mcp` + `SClassMCPServer.handle_jsonrpc('next_step', ...)` (with explicit test-populated state) | `gate_output=SATISFIED`, `result=OK`, `refs=['sclass://steppack/sha256:d9eead92...']` | No |
| 4-5b | Real `stdio` `python -m sclass.mcp` `session_open` & `tools/list` | `session_open` `BLOCKED` (`STALE_BINDING`: `workspace_id='default'` vs `'ws-e2e'`); `tools/list` returns only 3 convenience tools (`expose_v1_tools=False`, no CLI flag) | **YES (`BP-3`, `BP-4`)** |
| 6 | `export_audit_bundle` + `verify_and_load_bundle_dict` + replay digest | `ok=True` (`bundle_gates=2`), `replay digest match=True` (`sha256:dc68fb2cc4e215cde...`) | No |

## 9. NOT RUN Table

| Check | Status | Exact Reason |
| --- | --- | --- |
| Branch Coverage per gate module (`coverage.py`) | `NOT RUN` | `ModuleNotFoundError: No module named 'coverage'` in pinned `/home/runner/audit-venv` & lockfiles (`KNOWN C11`, `raw/06_mut100.txt:2-3`) |
| Committed `MUTATION-SWEEP-RESULTS.csv` comparison | `NOT RUN` | `MUTATION-SWEEP-RESULTS.csv` absent at `e9a8bf72` (`KNOWN C3`; replaced by independent `100`-mutant sweep `seed=20261217`: `61 KILLED, 38 SURVIVED, 1 TIMEOUT`, `raw/06_mut100.txt:8-49`) |
| 50-entry review of `MUTATION-EQUIVALENTS.csv` | `NOT RUN` | `MUTATION-EQUIVALENTS.csv` absent at `e9a8bf72` (`KNOWN C3`, `raw/06_mut100.txt:9`) |
| `CL-zero_digest_keyname_scan_REFERENCE.py` | `NOT RUN` | Reference script absent from repo tree at `e9a8bf72` (`tools/zero_digest_substitution_scan.py` present and executed) |

## 10. Random >=30 MUST Re-Derivation from Master (Section 10)

| Parameter | Value | Evidence |
| --- | --- | --- |
| PRNG Seed | `20261217` | `raw/10_random30_master.txt:1` |
| Sampling Source | Master Reserved Ranges Table (`L88–115`), `195` active IDs -> `35` sampled | `raw/10_random30_master.txt:1` |
| Verification | All `35` Master line quotes verbatim + AST-discovered evaluators + empty-dict vs happy probe (`SATISFIED`/`MISSING`) | `raw/10_random30_master.txt:3-73` |
