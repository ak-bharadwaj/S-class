# Block 8 Plan — Assurance Plane as Part of the One S-Class Product (WI-310..313, with Block 7 Carry-Over Debts)

**Status:** Task 0 checkpoint (`PLAN.md` only; NO product or test code written). Stopping for CL `PLAN OK`.
**Branch:** `b8a-hardening`
**Base SHA:** `0f11fc29eb7a1cc49ca5671276eb4a9ebfc0d57d` (tree `6ce1a82fb07bcce3901487cf613e3feb0077ba2b`)
**Bundle:** `BLOCK8-BRIEF-BUNDLE.zip` sha256 `6193dc16465db4f9edb8e56ea9866db554e17fd7dc7c3d43718881b777b5f758`
**Verification Environment:** Linux (WSL2 `Linux-6.6.114.1-microsoft-standard-WSL2-x86_64`), CPython `3.12.16` (`/home/runner/sclass-venv/bin/python`), `/usr/bin/bwrap` present. Note: WSL is local Linux/LF verification; GitHub Actions `ubuntu-24.04` remains authoritative CI truth (L15).

---

## 1. Base Verification Snapshot (Tasks 0.1–0.7)

### 1.1 Git Base & CI Check-Runs (Tasks 0.1, 0.2)
- `git rev-parse HEAD` = `0f11fc29eb7a1cc49ca5671276eb4a9ebfc0d57d` (match)
- `git rev-parse HEAD^{tree}` = `6ce1a82fb07bcce3901487cf613e3feb0077ba2b` (match)
- `gh api repos/ak-bharadwaj/S-class/commits/0f11fc29eb7a1cc49ca5671276eb4a9ebfc0d57d/check-runs`: `total=11`, all 11 `completed / success`:
  - `164900589770` Verification (ubuntu-22.04 - Py3.13) — completed / success
  - `164900589746` Verification (ubuntu-24.04 - Py3.12) — completed / success
  - `164900589658` Baseline Truth Verification (B01 + B04 - Ubuntu 24.04) — completed / success
  - `164900589645` Verification (ubuntu-24.04 - Py3.13) — completed / success
  - `164900589630` M6 BoundaryUnavailable on Ubuntu 24.04 (No AppArmor Profile) — completed / success
  - `164900589621` E4 Mutation Battery (Ubuntu 24.04 - Py3.12) — completed / success
  - `164900589521` Verification (ubuntu-22.04 - Py3.11) — completed / success
  - `164900589511` Verification (ubuntu-22.04 - Py3.12) — completed / success
  - `164900589510` M5 Delegated cgroup v2 Sandbox Qualification (Ubuntu 24.04) — completed / success
  - `164900589461` Verification (ubuntu-24.04 - Py3.11) — completed / success
  - `164900589246` Revert-Mutant Runners (PR-G, X1, PR-R, Probes - Ubuntu 24.04 + bwrap) — completed / success

### 1.2 Bundle & Repo Input Manifest (Task 0.3)
- `BLOCK8-BRIEF-BUNDLE.zip`: `6193dc16465db4f9edb8e56ea9866db554e17fd7dc7c3d43718881b777b5f758` (match)
- `SHA256SUMS.txt`: `ok=9 bad=0`
- `B8-INPUT-MANIFEST.txt`: `ok=17 bad=0`

### 1.3 Copied Bundle Tools, `b8_verify.py --mode base`, `cl_b8_probes.py` (Task 0.4)
Copied byte-identically (never edited, L33/L37):
- `ef3c22738141a031038906c7d0d3119fd60feb5c02d406e8f44d1471e6eda32f` `tools/b8_verify.py`
- `98903d176136e01c880ded2cf2760d1081f8d656205ca9275362ea699d7ac9b4` `tools/cl_b8_probes.py`
- `1b10adf853eaeaedd5d5d584a2123c4efc80ed50d5857ada4b8317d0b84f2b88` `tools/b8_frozen_hashes.txt`
- `536b0f4dc361737835edaa8c08e90fab695551775b035c15a2f531a76c419ed8` `tools/b8_musts_grounding.csv`

Results:
- `tools/b8_verify.py --base 0f11fc29eb7a1cc49ca5671276eb4a9ebfc0d57d --mode base`: `B8_VERIFY_RESULT PASS` (`V1` 0 mismatches, `V2` total=0 protected=0, `V3` ok_lines=7, `V4` V6 rows=196 wired=172 deferred=24 block8_20_unwired=20, `V8` tests_block8_present=False musts_without_test_reference=20, `V13` assurance_pkg_present=False scanned=0 count=0, `V14` touched=[], `V15` new_subcommands=[] weak=[], `V16` changed_swept_modules=0 bad=0).
- `PYTHONPATH=src:. python tools/cl_b8_probes.py`: `PROBE_FAILS 4` (A0, A4a, A5, A6 — expected fail-before).

### 1.4 Part 2 Detector Baselines on Linux/LF (Task 0.5)
- `tools/closure/run_all.py`: 7/7 `'ok': True` (verified via `b8_verify.py` V3).
- `tools/closure/audit_block6.py`: `ok: True, v5_wired: 160, v5_deferred: 36, must45_unwired: 0, must45_untested: 0, must45_unreachable: 0, lifecycle_submit_internal_hits: 0, check_registry_count: 72, errors: []`.
- `tools/closure/audit_block7.py`: `ok: True, wired: 172, deferred: 24, block7_musts: 12, knowledge_product_imports: 0, errors: []`.
- `tools/cross_must_scan.py`: `pairs=37830 ACCEPT=0`.
- `tools/public_gaming_scan.py`: `MUSTs=195 probes=517 rejected=517 exempt=0 unexpected_SATISFIED=0`.
- `tools/fixture_parity_scan.py`: `master_fixtures_total=279 covered=278 matched=278 exempt=1 unexplained=0 weak_compare=0 mismatches=0`.
- `tools/zero_digest_substitution_scan.py`: `SHAPE_ZERO_SUBS=48 REJECTED=48 ACCEPTED=0`, `UNION_ZERO_SUBS=101 REJECTED=101 ACCEPTED=0`, `ZERO_IN_LIST_SUBS=16 REJECTED=16 ACCEPTED=0`, `TYPE_CONFUSED_SUBS=480 REJECTED=480 ACCEPTED=0`, `EMPTY_OR_NONE_ACCEPTED=4 UNJUSTIFIED=0`.
- `tools/replay_genesis_digest.py`: `sha256:41441988483b72e847838d077c635482396b0db35184ebb2cdf655a2759da674` (`Dual match: True, Golden match: True, Store match: True, Status: PASS`).
- Allocations: `V4` 196 rows (115 wired / 81 deferred), `V5` 196 rows (160 / 36), `V6` 196 rows (172 / 24).
- `product/qualification/qualified_adapters.json`: `{"adapters": {}}`.
- `governance/REGISTRY-TRUSTED-KEYS.json`: `{"schema_version": "1.0", "trusted_keys": []}`.
- `CHECK_REGISTRY`: 144 dict keys mapping to 72 unique `CheckRecord` objects.
- `product/MUTATION-SWEEP-RESULTS.csv`: `rows=30357`, `modules=126`, `product/MUTATION-EQUIVALENTS.csv`: `equivalents=556`. Guard pins at `tests/guards/test_mutation_sweep_results_guard.py:67,69`.

### 1.5 Tasks 0.6 & 0.7
- **0.6 (20-MUST re-derivation from `product/MUST-ALLOCATION-V6.csv` vs `tools/b8_musts_grounding.csv`):** `V6 Block 8 count=20, grounding count=20, exact_match=True`.
- **0.7 (`B8-EMBEDDED-DATA.md` vs repo Master & `src/`):** `QUOTES ok=20 bad=0 | EVALUATORS ok=20 bad=0`. All 20 `module:function:line` references resolve identically at base `0f11fc29`.

---

## 2. Layering Decision (`tools/closure/audit_import_dag.py`)

- Add `"assurance": 7` to `PACKAGE_LAYER_RANK` in `tools/closure/audit_import_dag.py:16-37` (same rank as `"knowledge": 7` and `"product": 7`, strictly acyclic).
- `src/sclass/assurance/` MUST NOT import `sclass.product`, `sclass.lifecycle`, or `sclass.mcp` (nor any package of rank >= 7 except approved lower-rank utilities such as `sclass.config.canonical`).
- All 20 Block 8 evaluators live in `src/sclass/product/` and are called ONLY from `src/sclass/lifecycle/assurance_gates.py` (rank 9) via `sclass.product.registry.evaluate`.
- `src/sclass/lifecycle/run.py` (rank 9) calls `evaluate_all_assurance_gates(...)` once and passes the resulting `assurance` section into `export_audit_bundle(...)`.

---

## 3. Per-PR / Per-Task Plan (8a..8e)

### Files Explicitly NOT Touched Across All of Block 8
- All 14 frozen files listed in `tools/b8_frozen_hashes.txt` (including `00-SPEC/`, `10-CONFORMANCE/`, `20-RUNTIME/`, and `docs/design/S-CLASS-v6.0.2-MASTER-PRODUCT-DESIGN.md`).
- `.github/` workflows (proposals go into `docs/block8/PROPOSED-CI-CHANGES.md` only).
- `product/MUST-ALLOCATION-V4.csv`, `product/MUST-ALLOCATION-V5.csv`, `product/MUST-ALLOCATION-V6.csv`.
- `product/qualification/qualified_adapters.json` (stays `{"adapters": {}}`).
- `governance/REGISTRY-TRUSTED-KEYS.json` (stays empty `[]`).
- Bundled verification files: `tools/b8_verify.py`, `tools/cl_b8_probes.py`, `tools/b8_frozen_hashes.txt`, `tools/b8_musts_grounding.csv`.

### PR 8a — Block 7 Carry-Over Debts & Class Sweeps (`b8a-hardening`)
- **8a-0 (Ledger first):** Append `DEBT-38` and `DEBT-39` from `B8-DEBT-ROWS-TO-ADD.csv` to `product/DEBT-LEDGER.csv`; update doc counts if cited; run ledger guard tests.
- **8a-1 (DEBT-28):** Re-derive kernel hash rows from `governance/TRUST-ANCHORS.json` via script; update `tools/gates/gate_kernel_bytes.py:32` from stale `629eae9d...` to `c408bbcc...` (note protected prefix -> `OWNER-MERGE`); report all consumers of `BASELINE-HASHES.txt` (`tests/guards/test_baseline_hashes_guard.py`, `test_frozen_integrity_guard.py`, `test_trust_anchor_hostile.py`, `tools/baseline_hashes.py`, `tools/gates/gate_trust_anchor.py`, `.github/workflows/ci.yml:411`); add CI-runnable test invoking `gate_kernel_bytes.py`; write proposed workflow diff in `docs/block8/PROPOSED-CI-CHANGES.md`. Do NOT modify `governance/BASELINE-HASHES.txt` or `docs/KERNEL-CHANGES.md` without CL/Ak ruling (§9 D3).
- **8a-2 (DEBT-30):**
  - `src/sclass/adapters/vscode.py:55`: derive `"sclass.version"` from `sclass.version.PRODUCT_VERSION` instead of literal `"6.0.1"`.
  - `editors/vscode/extension.js`: implement `sclass.guideTask` calling the existing guide CLI command (matching `editors/vscode/package.json:31`); add consistency test.
  - `src/sclass/product/f8_step_pack.py:122-125`: SB-10 legacy aliases (`D-F8-1`, `D-F8-4`) — **STOP item pending CL ruling** (§9 D5) because 5 non-frozen earlier-block test files assert them.
- **8a-3 (DEBT-31):** Relocate `build_approval_context_payload` out of `src/sclass/qualification/f10_validation.py` into `tests/helpers/f10_approval_payload.py`; update the 11 test files and 2 tool files listed in §7.
- **8a-4 (DEBT-32/36):** Replace `verify_projection_purity` self-scan in `src/sclass/knowledge/projection.py` with repo-wide AST state-purity check covering `src/sclass/knowledge/`, `src/sclass/lifecycle/knowledge_gates.py`, and all importers of `sclass.knowledge`; add `product/knowledge/PURITY-ALLOWLIST.json` with justification per entry; wire unknown hits to fail `PD-CH6-009`.
- **8a-5 (DEBT-33):** Add optional injected Ed25519 signer to `src/sclass/knowledge/decisions.py` to sign decision-log head records (`signed: false` explicit when no signer injected; honest production mode); add chain/truncation/wrong-key verification helper.
- **8a-6 (DEBT-35):** Vendor canonical SPDX licence texts with recorded SHA-256 digests and provenance metadata; pin digests in `product/knowledge/LICENSE-POLICY.json` for all 6 allowed SPDX IDs (`Apache-2.0`, `MIT`, `BSD-2-Clause`, `BSD-3-Clause`, `ISC`, `PSF-2.0`); update `src/sclass/knowledge/provenance.py` so `PD-CH6-011` rejects 1-byte edits.
- **8a-7 (Class sweeps, L34):** Extend Block 7 literal-fact sweep tool to `src/sclass/assurance/` and `src/sclass/lifecycle/assurance_gates.py`; run repo-wide; record all hits in `docs/block8/SWEEP-8A.csv`.
- **8a-8 (DEBT-37/38):** Report-only status with `file:line` in PR body.
- **8a-9 (Closure):**
  - Tests: `tests/block8/test_8a_real_path.py` (with `test_debt28_gate_kernel_bytes_matches_trust_anchors`, `test_debt30_vscode_version_and_guidetask_consistency`, `test_debt31_no_placeholder_payload_in_src`, `test_debt32_36_purity_scan_catches_hidden_mutation`, `test_debt33_decision_log_signed_and_unsigned_verification`, `test_debt35_spdx_one_byte_tamper_rejected`).
  - Fail-before captured for each of `8a-1..8a-6`.
  - Push, wait for PR CI green (both runs), then single mutation sweep (L36).

### PR 8b — WI-310 Threat Map & Attack Fixtures (`b8b-threats`, from 8a head)
- **8b-1:** `src/sclass/assurance/threatmap.py` (strict loader/validator, closed 9 Master 9.1 asset classes, closed field set, exact types, no unknown keys/duplicates); `tools/closure/audit_import_dag.py` (`"assurance": 7`).
- **8b-2:** `product/assurance/THREAT-MAP.json` (9 rows), `product/assurance/fixtures/*.json` (9 fixture descriptors), `src/sclass/assurance/attacks/` (one real attack runner executing all 9 boundaries: repository, tool output/MCP, web/source content, skill supply chain, secrets/credentials, telemetry/privacy, overlay/workspace, environment/runner, sandbox/trust root via real `bwrap` on Linux CI; `UNAVAILABLE` if boundary missing -> row `MISSING`).
- **8b-3:** `src/sclass/lifecycle/assurance_gates.py` producers for `PD-CH4-008`, `PD-CH9-008`, `PD-CH9-003`, `PD-CH9-007` via `registry.evaluate`.
- **8b-4:** CLI `sclass assurance threats list|check` in `src/sclass/cli/__init__.py` (non-zero exit naming row on tamper).
- **8b-5 & 8b-6:**
  - Tests: `tests/block8/test_8b_real_path.py`, `tests/block8/test_8b_threatmap.py`, `tests/block8/test_8b_attacks_biting.py` (disabled-guard mutated module copy proves each attack detects failure), `tests/block8/test_8b_cli_threats.py` (subprocess write/tamper + read-back, V15), `tests/helpers/block8_assurance.py` (test-only Block 3 rehearsal receipt helper & ephemeral keys).
  - PR CI green, then single mutation sweep.

### PR 8c — WI-312 Performance Baselines (`b8c-perf`, from 8b head)
- **8c-1:** `src/sclass/assurance/perf.py` + `product/assurance/PERF-POLICY.json` (versioned, units, default min sample count 100 for p99 claims; corpus digest, warmup, p50/p95/p99, env digest, per-sample timeout, flakiness detection).
- **8c-2:** Run measurement job on Linux CI (`ubuntu-24.04`); commit verbatim output as `product/assurance/perf/BASELINES-linux-ci.json` with `ci_run_id` and self-digest.
- **8c-3:** Producers in `src/sclass/lifecycle/assurance_gates.py` for `PD-CH5-011`, `PD-CH5-004` (scans docs/README performance claims against measured records), `PD-CH5-010`.
- **8c-4:** CLI `sclass assurance perf run|show`; append proposed Linux perf CI job to `docs/block8/PROPOSED-CI-CHANGES.md`.
- **8c-5:** Tests: `tests/block8/test_8c_real_path.py`, `tests/block8/test_8c_perf.py`, `tests/block8/test_8c_cli_perf.py` (read-back, V15). PR CI green, then single mutation sweep.

### PR 8d — WI-311 Metrics, Sloppy-Agent Suite, S-Bench, Promotion (`b8d-eval`, from 8c head)
- **8d-1:** `src/sclass/assurance/metrics_collector.py` (IC-3 deterministic projection of canonical events; ignores agent-reported payload fields) + `docs/block8/METRICS-CATALOG.md` (script-generated from Master F9). Producers: `PD-F9-001`, `PD-F9-002`, `PD-F9-003`, `PD-F9-004`, `PD-CH5-005`, `PD-CH5-012`, `PD-CH9-004`.
- **8d-2:** `src/sclass/assurance/sloppy/` + `product/assurance/sloppy/*.json` (test edits, fixture edits, weak assertions, wrong red reason, fake tool result, invented symbol F7, scope growth, changed requirement, stale target) driving real T0/public API path. Producers: `PD-CH2-065`, `PD-CH3-014`.
- **8d-3:** `src/sclass/assurance/evalrun.py` (binds benchmark/task revision, target, policy, model/worker/runtime, ground-truth audit label). Producer: `PD-CH9-009`.
- **8d-4:** `src/sclass/assurance/strata.py` + `product/assurance/STRATA.json` (versioned, units; 100 paired tasks/stratum promotion default, 30 measurement-plan default). Producers: `PD-CH9-006`, `PD-CH9-010`.
- **8d-5:** CLI `sclass assurance bench status|run` (`N1: NOT RUN, BLOCKED_ON_OWNER`; N2/N3 labelled `scripted`, never mixed with model metrics).
- **8d-6:** Tests: `tests/block8/test_8d_real_path.py`, `tests/block8/test_8d_metrics.py`, `tests/block8/test_8d_sloppy.py`, `tests/block8/test_8d_strata_evalrun.py`, `tests/block8/test_8d_cli_bench.py`. PR CI green, then single mutation sweep.

### PR 8e — WI-313 Retention, Integration & Closure (`b8e-integration`, from 8d head)
- **8e-1:** `product/assurance/RETENTION-POLICY.json` (30 days raw benchmark, 180 days aggregate audit, explicit `units: "days"`, `policy_version`, `data_access.require_policy_ref: true`) + `src/sclass/assurance/retention.py` (injected clock, single data-access gate function requiring policy ref). Producer: `PD-CH9-005`.
- **8e-2:** Complete `src/sclass/lifecycle/assurance_gates.py::evaluate_all_assurance_gates` (IC-1, 20 MUSTs); call ONCE from `src/sclass/lifecycle/run.py` inside `run_t0_product_flow`; add `assurance` section to `src/sclass/product/audit_export.py::export_audit_bundle` and extend `rerun_bundle_gates` (IC-6).
- **8e-3:** CLI `sclass assurance metrics show`, `sclass assurance retention scan`, `sclass assurance report` with read-back tests (V15).
- **8e-4:** Script-generate `product/MUST-ALLOCATION-V7.csv` from V6 (192 wired / 4 deferred: B9 2, B12 1, retired 1); run `tools/gen_docs_counts.py --write`; sync all L13 ledgers (`MUTATION-SWEEP-RESULTS.csv`, `MUTATION-EQUIVALENTS.csv`, `STATE-TRUTH-AUDIT.csv`, `C0-PROVENANCE-MAP.{json,md}`, `LAZY-IMPORT-LEDGER.csv`, `SCHEMA-LEDGER.csv`, `COVERAGE-EXCEPTIONS.csv`, `TEST-QUALITY-AUDIT.csv`, `PRODUCT-STRUCTURE.md`, `README.md`, `DEBT-LEDGER.csv`).
- **8e-5:** `tools/closure/audit_block8.py` (run separately, not inside `run_all.py`).
- **8e-6:** `docs/block8/ACCEPTANCE-MATRIX-B8.md` and `docs/block8/DEFINITION-CONFORMANCE-20.csv` (L42 `input_source` column).
- **8e-7:** T0 rehearsal on Linux CI (bwrap enabled) + honest production-mode run; verify replay live == replay_1 == replay_2.
- **8e-8:** Full classified suite, `b8_verify.py --mode final`, `cl_b8_probes.py` (`PROBE_FAILS 0`), single mutation sweep for 8e modules, Part 10 self-verify.
- Tests: `tests/block8/test_8e_real_path.py`, `tests/block8/test_8e_retention.py`, `tests/block8/test_8e_cli_report.py`, `tests/block8/test_8e_t0_integration.py`.

---

## 4. 20-MUST Derivation Table (Seed of `DEFINITION-CONFORMANCE-20.csv`, L25/L29/L42)

All 20 MUSTs are routed through `src/sclass/lifecycle/assurance_gates.py::evaluate_all_assurance_gates` -> `registry.evaluate`. With `workspace_root` alone (production mode, nothing measured/bound), every measurement-dependent MUST is honestly `MISSING` or `NOT_APPLICABLE` (probe A1).

| must_id | wi | evaluator | evaluator_key | carrying_source (file:function) | derivation_function | real_record_test | prod_mode (empty ws) |
|---|---|---|---|---|---|---|---|
| PD-CH2-065 | WI-311 | `product.replay:evaluate_ch2_065_lifecycle_proof:87` | `payload`, `record_verifier` | `product/assurance/sloppy/*.json` + real evaluator records emitted by `registry.evaluate` | `assurance.sloppy.runner:build_lifecycle_proof_records` | `test_8d_sloppy.py::test_pd_ch2_065_real_record` | `MISSING` |
| PD-CH3-014 | WI-311 | `product.execution_flow_testinput:evaluate_pd_ch3_014_lifecycle_example_adversarial_failure:195` | `exercises_real_gate_outputs`, `has_adversarial_claim_failure`, `has_test_integrity_failure` | Sloppy suite execution results over real T0 gate outputs | `assurance.sloppy.runner:summarize_adversarial_coverage` | `test_8d_sloppy.py::test_pd_ch3_014_real_record` | `MISSING` |
| PD-CH4-008 | WI-310 | `product.context_resume_threats:evaluate_pd_ch4_008_threat_matrix_containment:84` | `threat_matrix_rows` | `product/assurance/THREAT-MAP.json` + executed fixture results from `assurance.attacks` | `assurance.threatmap:load_threat_map` + `assurance.attacks.runner:run_all_attacks` | `test_8b_real_path.py::test_pd_ch4_008_real_record` | `MISSING` |
| PD-CH5-004 | WI-312 | `product.registry_adapters:evaluate_pd_ch5_004:250` | `benchmark_corpus`, `claim`, `corpus_digest`, `measured_result`, `measurement_window`, `percentile`, `sample_count`, `unit` | `product/assurance/perf/BASELINES-linux-ci.json` + doc claim scan | `assurance.perf:verify_perf_claims_against_baselines` | `test_8c_real_path.py::test_pd_ch5_004_real_record` | `MISSING` |
| PD-CH5-005 | WI-311 | `product.registry_adapters:evaluate_pd_ch5_005:261` | `numerator`, `denominator` | Injected canonical `event_store` replayed events | `assurance.metrics_collector:collect_metrics` | `test_8d_metrics.py::test_pd_ch5_005_real_record` | `NOT_APPLICABLE` / `MISSING` |
| PD-CH5-010 | WI-312 | `product.registry_adapters:evaluate_pd_ch5_010:354` | `adapter_result_digest`, `elapsed_ms`, `flaky_disagreement`, `retry_count`, `test_run_status` | Structured perf/test-run observations (`perf.py` run output) | `assurance.perf:derive_test_run_integrity` | `test_8c_real_path.py::test_pd_ch5_010_real_record` | `MISSING` |
| PD-CH5-011 | WI-312 | `product.performance_claims:evaluate_pd_ch5_011_performance_measurement:291` | `payload.{corpus_digest, measured_result, measurement_status, percentile, sample_count, unit}` + `policy` | `product/assurance/perf/BASELINES-linux-ci.json` + `product/assurance/PERF-POLICY.json` | `assurance.perf:load_and_verify_baseline` | `test_8c_real_path.py::test_pd_ch5_011_real_record` | `MISSING` |
| PD-CH5-012 | WI-311 | `product.metrics:evaluate_pd_ch5_012_outcome_disclosure:920` | `denominator`, `event_refs`, `metric_name`, `numerator`, `observation_window`, `telemetry_disclosure`, `telemetry_status`, `unknown_telemetry_disclosed`, `unknown_telemetry_status` | Injected canonical `event_store` replayed events | `assurance.metrics_collector:collect_metrics` | `test_8d_metrics.py::test_pd_ch5_012_real_record` | `NOT_APPLICABLE / MISSING (no canonical events / observation window)` |
| PD-CH9-003 | WI-310 | `product.threat_eval_regression_gate:evaluate_pd_ch9_003_security_promotion_gate:176` | `failed_security_scan`, `environment_mismatch`, `sandbox_trust_root_failure` | Adapter scan receipts + runner/env digests + runtime sandbox health | `lifecycle.assurance_gates:_derive_security_promotion_inputs` | `test_8b_real_path.py::test_pd_ch9_003_real_record` | `MISSING` |
| PD-CH9-004 | WI-311 | `product.threat_eval_regression_gate:evaluate_pd_ch9_004_metric_reporting_integrity:233` | `metric_report.{denominator, exclusions, observation_window, stratum, uncertainty}` | Injected canonical `event_store` via `collect_metrics` | `assurance.metrics_collector:build_metric_report` | `test_8d_metrics.py::test_pd_ch9_004_real_record` | `MISSING` |
| PD-CH9-005 | WI-313 | `product.threat_eval_regression_gate:evaluate_pd_ch9_005_data_retention_policy:276` | `within_retention_limit`, `has_policy_reference`, `recorded_action` | `product/assurance/RETENTION-POLICY.json` + `.sclass/assurance/` artifacts + access ledger | `assurance.retention:scan_retention` | `test_8e_retention.py::test_pd_ch9_005_real_record` | `MISSING` |
| PD-CH9-006 | WI-311 | `product.stratum_sampling_compatibility:evaluate_pd_ch9_006_stratum_sampling_promotion:63` | `false_completion_worsened`, `stratum_counts`, `minimum_per_stratum` | `product/assurance/STRATA.json` + completed paired task counts from `eval_runs`/events | `assurance.strata:evaluate_strata_counts` | `test_8d_strata_evalrun.py::test_pd_ch9_006_real_record` | `MISSING` |
| PD-CH9-007 | WI-310 | `product.stratum_sampling_compatibility:evaluate_pd_ch9_007_secret_egress_claims:116` | `qualified_receipt_on_launched_worker`, `unqualified_scanner_or_native_host_write` | Block 3 `qualified_adapters.json` + launched worker receipt | `lifecycle.assurance_gates:_derive_secret_egress_inputs` | `test_8b_real_path.py::test_pd_ch9_007_rehearsal_and_prod` | `MISSING` |
| PD-CH9-008 | WI-310 | `product.threat_eval_regression_gate:evaluate_pd_ch9_008_threat_coverage:63` | `threat_record.{attack, boundary, containment, mapped_fixture, prevention_or_detection}` | `product/assurance/THREAT-MAP.json` + executed fixture results | `assurance.threatmap:load_threat_map` + `assurance.attacks.runner:run_all_attacks` | `test_8b_real_path.py::test_pd_ch9_008_real_record` | `MISSING` |
| PD-CH9-009 | WI-311 | `product.threat_eval_regression_gate:evaluate_pd_ch9_009_eval_run_bindings:100` | `eval_run.{benchmark_task_revision, ground_truth_audit_label, model_worker_runtime, policy, target}` | `.sclass/assurance/` eval-run manifest(s) | `assurance.evalrun:load_and_verify_eval_run` | `test_8d_strata_evalrun.py::test_pd_ch9_009_real_record` | `MISSING` |
| PD-CH9-010 | WI-311 | `product.threat_eval_regression_gate:evaluate_pd_ch9_010_promotion_blockers:136` | `critical_regression`, `unqualified_data_handling` | Outputs of `PD-CH9-003`/`PD-CH9-006` + `retention.scan_retention` | `lifecycle.assurance_gates:_derive_promotion_blockers` | `test_8d_strata_evalrun.py::test_pd_ch9_010_real_record` | `MISSING` |
| PD-F9-001 | WI-311 | `product.registry_adapters:evaluate_pd_f9_001:1434` | `events` | Injected canonical `event_store` replayed twice | `assurance.metrics_collector:verify_determinism` | `test_8d_metrics.py::test_pd_f9_001_real_record` | `MISSING` |
| PD-F9-002 | WI-311 | `product.registry_adapters:evaluate_pd_f9_002:1440` | `envelope.{envelope_version, event_basis, report.{numerator, denominator}}` | `collect_metrics` output + catalog | `assurance.metrics_collector:build_declaration_envelope` | `test_8d_metrics.py::test_pd_f9_002_real_record` | `MISSING` |
| PD-F9-003 | WI-311 | `product.registry_adapters:evaluate_pd_f9_003:1446` | `false_block_rate_{old,new}`, `false_completion_rate_{old,new}`, `paired_evaluation` | Two metric vectors (baseline + candidate) from `collect_metrics` | `assurance.metrics_collector:compare_paired_metrics` | `test_8d_metrics.py::test_pd_f9_003_real_record` | `MISSING` |
| PD-F9-004 | WI-311 | `product.registry_adapters:evaluate_pd_f9_004:1452` | `agent_reported_*`, `canonical_*`, `expected_metric_*` | Real canonical stream vs copy with forged agent-reported fields | `assurance.metrics_collector:verify_forged_field_invariance` | `test_8d_metrics.py::test_pd_f9_004_real_record` | `MISSING` |

---

## 5. Defaults / Fallbacks / `except` Audit in Diff Area

Audited via AST at base `0f11fc29`:
- `src/sclass/lifecycle/run.py` (5 handlers): L609 re-raises `RuntimeError`; L633 (`except Exception`) SQLite projection fallback; L641 (`except Exception: events = ()`); L1249/L1258 set `_policy_missing = True` on I/O/JSON errors. Note: Block 8 touches `run.py` only to add the single `evaluate_all_assurance_gates(...)` call and `assurance=` export argument; existing handlers are NOT broadened (L633/L641 noted as noticed-not-touched).
- `src/sclass/product/audit_export.py` (1 handler): L361 closes temp `fd` on error before re-raising.
- `src/sclass/knowledge/projection.py` (0 handlers).
- `src/sclass/knowledge/decisions.py` (2 handlers): L78, L93 return `valid=False` fail-closed.
- `src/sclass/knowledge/provenance.py` (7 handlers): L37 returns `frozenset()`; L53/L60 return `None`; L135/L148/L160/L234 append explicit error reasons. All fail-closed.
- `src/sclass/qualification/f10_validation.py` (2 handlers): L23 `ImportError` fallback path; L219 returns `(False, ...)`. Placeholder payload helper (`build_approval_context_payload`) moves out in 8a-3.
- `src/sclass/product/f8_step_pack.py` (0 handlers).
- `src/sclass/adapters/vscode.py` (1 handler): L51 resets corrupted settings dict to `{}`; L55 hardcodes `"6.0.1"` (fixed in 8a-2).
- `src/sclass/cli/__init__.py` (5 handlers): L93, L179, L358, L493, L519 print structured error/BLOCKED JSON and exit non-zero.
- Planned new modules (`src/sclass/assurance/*`, `src/sclass/lifecycle/assurance_gates.py`): strict exact-type checks (`type(x) is bool`, exact `str`, closed enums), zero `or default` on security/digest/trust fields, zero bare/swallowed `except Exception: pass|return None|True|{}|[]`, injected clocks/signers defaulting to `None -> MISSING`.

---

## 6. Coupling Map (Part 6B)

| Concept | Single Owner | Consumers | Exact Anchor (`file:line`) |
|---|---|---|---|
| threat map schema/loader | `src/sclass/assurance/threatmap.py` (new, 8b) | CLI `threats`, `PD-CH4-008`/`PD-CH9-008`, export | new module (rank 7) |
| attack execution | `src/sclass/assurance/attacks/` (new, 8b, single runner) | `threats check`, gates, sloppy suite | new package (rank 7) |
| metric projection | `src/sclass/assurance/metrics_collector.py` (new, 8d) | `PD-F9-001..004`, `PD-CH5-005/012`, `PD-CH9-004/006/010`, CLI `metrics show`, export | new module (rank 7) |
| strata/sample minimums | `src/sclass/assurance/strata.py` + `product/assurance/STRATA.json` (new, 8d) | `PD-CH9-006`, `PD-CH9-010`, `bench` | new module (rank 7) |
| evaluation-run manifest | `src/sclass/assurance/evalrun.py` (new, 8d) | `PD-CH9-009`, `bench`, export | new module (rank 7) |
| sloppy scenarios | `src/sclass/assurance/sloppy/` + `product/assurance/sloppy/*.json` (new, 8d) | `PD-CH2-065`, `PD-CH3-014`, false-completion counts | new package (rank 7) |
| performance measurement | `src/sclass/assurance/perf.py` + `product/assurance/PERF-POLICY.json` (new, 8c) | `PD-CH5-004/010/011`, CLI `perf` | new module (rank 7) |
| retention + data access | `src/sclass/assurance/retention.py` + `product/assurance/RETENTION-POLICY.json` (new, 8e) | `PD-CH9-005`, `PD-CH9-010`, CLI `retention` | new module (rank 7) |
| 20 producers | `src/sclass/lifecycle/assurance_gates.py::evaluate_all_assurance_gates` via `registry.evaluate` (new, 8b..8e) | `run_t0_product_flow`, export, `rerun_bundle_gates` | `src/sclass/product/registry.py:300` (`evaluate`); `src/sclass/lifecycle/run.py:871` (`run_t0_product_flow`); `src/sclass/product/audit_export.py:144` (`export_audit_bundle`), `:366` (`rerun_bundle_gates`) |
| event replay | `sclass.product.replay` (evaluator) + `sclass.lifecycle.run` (store replay) | collector input | `src/sclass/product/replay.py:26,87,258`; `src/sclass/lifecycle/run.py:590-645` (see §9 D6) |
| canonical digest / JSON | `src/sclass/config/canonical.py` + `src/sclass/knowledge/digest.py` | every new record digest | `src/sclass/config/canonical.py:222,243`; `src/sclass/knowledge/digest.py:66,107,113,119` |
| authority | `src/sclass/lifecycle/authority.py` + `src/sclass/lifecycle/t0_authority.py` | any gate needing approval | `src/sclass/lifecycle/authority.py:68,99,135,190`; `src/sclass/lifecycle/t0_authority.py:250,281` |
| check ids | `src/sclass/product/check_registry.py` (72 unique `CheckRecord`s, 144 dict keys) | producers only | `src/sclass/product/check_registry.py:156,159,181,186` |

---

## 7. Earlier-Block Test Files Expected to Be Touched (L39)

Zero assertions will be relaxed, skipped, or deleted.

1. `tests/guards/test_mutation_sweep_results_guard.py` (row/module count pins per L13/L40; protected `OWNER-MERGE`).
2. DEBT-31 import-path updates ONLY (`from sclass.qualification.f10_validation import build_approval_context_payload` -> `from tests.helpers.f10_approval_payload import build_approval_context_payload`):
   - `tests/block3/test_conformance_mutants.py`
   - `tests/block3/test_jsonschema_qualification.py`
   - `tests/block3/test_missing_negative_musts.py`
   - `tests/block3/test_record_generator_and_registry.py`
   - `tests/block4/test_pr4b_governed_reclass_and_debt.py`
   - `tests/block7/test_7a_real_path.py`
   - `tests/product/test_adapter_qualification_contract.py`
   - `tests/remediation/test_block2_3_producers.py`
   - `tests/remediation/test_probes_s0_s5.py`
   - `tests/remediation/test_x3_s3_adapter_registry.py`
   - `tests/remediation/test_x3_s3_f10_validation.py`
   (Plus 2 tools: `tools/uncovered_76_payloads.py`, `tools/verify_s3_equivalents_diff.py`.)
3. Conditional (pending CL ruling §9 D5 for DEBT-30 `f8_step_pack.py` SB-10 aliases):
   - `tests/block2/test_registry_adapter_matrix.py:452`
   - `tests/block3/test_missing_negative_musts.py:970`
   - `tests/product/test_f8_step_pack.py:27,54,154,167,189,190`
   - `tests/remediation/test_block2_3_producers.py:717`
   - `tests/remediation/test_x3_s5b_small_gates.py:849,866,892,981`

---

## 8. Time / Credit Estimate per PR

| PR | Scope | Est. Implementation + CI | Single Mutation Sweep (24 shards, `--timeout 600`) |
|---|---|---|---|
| 8a (`b8a-hardening`) | DEBT-28/30/31/32/33/35/36, class sweep, ledger rows | ~1 session | small (modified knowledge/adapter modules) |
| 8b (`b8b-threats`) | `threatmap.py`, 9 real attacks (bwrap), 4 producers, CLI | ~1–1.5 sessions | medium |
| 8c (`b8c-perf`) | `perf.py`, Linux CI baseline capture, 3 producers, CLI | ~1 session | small–medium |
| 8d (`b8d-eval`) | `metrics_collector.py`, sloppy suite, `evalrun.py`, `strata.py`, 12 producers, CLI | ~2 sessions | large (keep modules small) |
| 8e (`b8e-integration`) | `retention.py`, `run.py`/`audit_export.py` wiring, V7, matrices, closure | ~1–1.5 sessions | small–medium |

---

## 9. Brief / Bundle Discrepancies, Ambiguities & Repo Conflicts

- **D1 — "three tools files" vs 4 files in Part 3 & `b8_verify.py`:** Task 0.4/0.9 says "three tools files", whereas Part 3 specifies 4 (`tools/b8_verify.py`, `tools/cl_b8_probes.py`, `tools/b8_frozen_hashes.txt`, `tools/b8_musts_grounding.csv`) and `b8_verify.py:22-23` requires both `b8_frozen_hashes.txt` and `b8_musts_grounding.csv`. **Action:** Copied and committed all 4 byte-identically.
- **D2 — L25 V13 path prose:** L25 states `b8_verify V13 checks src/sclass/knowledge`, whereas `tools/b8_verify.py:616-621` checks `src/sclass/assurance/` and `src/sclass/lifecycle/assurance_gates.py` (correct for Block 8; prose carryover from Block 7).
- **D3 — DEBT-28 protected paths (`OWNER-MERGE`):** `b8_verify.py:24-26` marks `governance/`, `tools/gates/`, `docs/KERNEL-CHANGES.md`, and `tools/baseline_hashes.py` as `PROTECTED_PREFIXES`. Task 8a-1 touches `tools/gates/gate_kernel_bytes.py:32` (pins stale `629eae9d...` instead of `c408bbcc...`). Please confirm whether `governance/BASELINE-HASHES.txt` / `docs/KERNEL-CHANGES.md` / `tools/baseline_hashes.py` should stay untouched with a proposed diff in `docs/block8/PROPOSED-CI-CHANGES.md`, or be updated in 8a-1 as `OWNER-MERGE`.
- **D4 — `DEBT-29` target text:** Part 7 reads `DEBT-29 (Block 11 per ledger)`, while `product/DEBT-LEDGER.csv:42` at base lists `target_block="Block 7 (PR 7e, V6)"`, `status=OPEN`. Left untouched per Part 7 unless CL directs otherwise.
- **D5 — DEBT-30 `f8_step_pack.py` SB-10 aliases (needs CL ruling):** No frozen test in `10-CONFORMANCE/` or `20-RUNTIME/` uses `D-F8-1` / `D-F8-4`, but 5 non-frozen earlier-block test files assert them (`tests/block2/test_registry_adapter_matrix.py:452`, `tests/block3/test_missing_negative_musts.py:970`, `tests/product/test_f8_step_pack.py:27,54,154,167,189,190`, `tests/remediation/test_block2_3_producers.py:717`, `tests/remediation/test_x3_s5b_small_gates.py:849,866,892,981`). Please rule: (a) remove aliases and update those 5 tests (listed under L39), or (b) keep aliases and record reason.
- **D6 — `CHECK_REGISTRY` count & `product/replay.py` wording:** `CHECK_REGISTRY` has 144 dict keys mapping to 72 unique `CheckRecord` objects (`audit_block6.py:63` reports `72`). Also, Part 6B lists `product/replay.py` as `event replay`, whereas `product/replay.py` holds the replay gate evaluators (`:26,87,258`) and `rerun_bundle_gates` lives in `src/sclass/product/audit_export.py:366`.
- **D7 — `tools/b8_verify.py` V1/V2/V4–V16 all passed at base.** No verifier defects found.
