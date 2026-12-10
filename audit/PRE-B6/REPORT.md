# NEON-PRODUCT-AUDIT-PRE-BLOCK6 (Re-Audit r2 vs `integration-r30-b1` @ `0e9bfe5e`)

| Field | Value |
|---|---|
| Audit Order | `NEON-PRODUCT-AUDIT-PRE-BLOCK6` (r2 post PRs #66-#70, CL ruling) |
| Audited Base | `integration-r30-b1` @ `0e9bfe5e7197e7099f121cc55a4215e2b27c4036` |
| Audit Branch | `audit-pre-b6-r2` (read-only on base; prior baseline on `origin/audit-pre-b6` @ `dba1bb5c` untouched) |
| GitHub CI Run | [`48436003753`](https://github.com/ak-bharadwaj/S-class/actions/runs/48436003753) (`12/12` `completed/success`) |
| Artifact CSV | [`audit/PRE-B6/completeness_196.csv`](completeness_196.csv) (`196` data rows + header = `197` lines) |
| Checksums | [`audit/PRE-B6/SHA256SUMS`](SHA256SUMS) |

---

## Executive Verdicts (Criteria 1-6)

| Criterion | Name | Verdict | Observed Evidence Summary |
|---|---|---|---|
| **1** | **CORRECTNESS** | **PASS** | GitHub CI `48436003753` = `12/12 success` (`Verification` 8x `3534p/0s/0f`, M5 `29p/0s`, M6 `1p/0s`); `ci_skip_detector.py` `PASS` (`all_zero_skips=true`); `tools/closure/run_all.py` exit `0`; `tests/closure/ + tests/remediation/` `216/216 PASS`; all detectors (`omission_matrix`, `mutate_registry` `195x3`, `run_hand_mutants_r6` `10k/4s`, `run_block5_mutants` `15/15`, `run_block5r_mutants` `107/107`, `audit_inert_keys`, `scan_negative_branches`, `audit_negative_branches`, `ci_fixture_step.sh`) exit `0`; frozen `13/13` vs `TRUST-ANCHORS.json` `0` mismatches; runtime LF `cf8199ca...`, master LF `340db978...`. Local WSL `verify_all.sh` Gate 2 `3138p/23f` + `m5/adversarial_linux` `16p/13f` are 100% `ENV` (`uv` Python `/home/runner/.local/...` outside `bwrap` bind). |
| **2** | **COMPLETENESS** | **PASS** | [`completeness_196.csv`](completeness_196.csv) maps all `196` `MUST-ALLOCATION-V3.csv` / `V4.csv` rows (`195` active in `registry_table.py`, `1` `RETIRED` `PD-CH4-013`). `115` wired producers (`83` B2 + `9` B3 + `8` B4 + `15` B5) + `81` explicit `WIRE-DEFERRED` (`5` B2 `needs_engine=Y`, `40` B6, `12` B7, `20` B8, `2` B9, `1` B12, `1` RETIRED). All `7` Appendix D methods, `3` legacy tools, `10` Ch.7 error codes, `10` `ERR-001..010`, and Roadmap `WI-B1..WI-135` mapped. |
| **3** | **COHERENCE** | **FAIL** | `tools/closure/audit_duplicate_constants.py` `ok=True`; `docs/KERNEL-CHANGES.md` Table 1 hashes `9/9` match `0e9bfe5e`; `gen_docs_counts.py --check` exit `0`; `49/49` schemas match `SCHEMA-LEDGER.csv` and pass `test_w7_schema_instances.py`. **Fails strict checks (`F2-02`..`F2-04`)**: `SCHEMA-LEDGER.csv:26` cites `threat_eval_regression_gate.py` as runtime validator for `metric_report.json` though it checks only a 5-key `frozenset` without `jsonschema`; external `S-CLASS-ROADMAP-FINAL.md` S1 lags Blocks 1-5; `PRODUCT-STRUCTURE.md:75` claims `81` conformance tests vs actual `57`; local `_HEX_64_RE` duplicate & stale `TD-22`/`TD-23` labels in `test_block5_registry_15_musts.py`. |
| **4** | **COUPLING** | **PASS** | `src/sclass` AST (`132` files, `38,470` LOC, `17` top-level pkgs): **`0` import-time cycles, `0` combined cycles** (`product<->qualification` & `guidance<->mcp` cycles from `5126414f` resolved). `21/21` lazy imports recorded in `LAZY-IMPORT-LEDGER.csv`; `0` bypass symbols; `0` unauthorized canonical state writes (`TD-28`); `63/74` `lifecycle_p*` funcs reachable via `registry.evaluate` and `11/11` aggregate gate wrappers wired via `registry.evaluate_phase_aggregate_gate`; `22` test private imports & `215` patches tracked under `TD-27`. |
| **5** | **SAFETY / GAMING** | **FAIL** | **34/35 live adversarial probes REJECT; 1 ACCEPT (`F2-01` / `S1-3`)**: `registry.evaluate("PD-CH7-012", {"session_bindings": {"task_id": "task-1", "target_snapshot": ZERO_DIG, "canonical_revision": "1", "pinned_skill_digests": [ZERO_DIG], "pinned_pack_digests": [ZERO_DIG]}, "transport_claims_canonical_authority": False}, authority=auth)` returns `GateState.SATISFIED`! |
| **6** | **DEBT RECONCILIATION** | **PASS** | All `14` tracked debt items (`TD-3, 9, 19, 22, 23, 24, 25, 26, TD-27..29`, `OWNER-DECISION I`, `item H`, `OI-047`, `jsonschema ApprovalRecord`) reconciled against `0e9bfe5e` artifacts (`TD-22`/`TD-23` RESOLVED by R1 `E-SEM-2`/`E-SM-1`; `TD-25`/`TD-26`/`OI-047` absent from repo). |

---

## Findings Table

| ID | Severity | File:Line | Reproduction Command | Observed vs Expected |
|---|---|---|---|---|
| **F2-01** | **FIX-IN-B6** (or CL rule `BLOCKS-B6`) | `src/sclass/product/wire_session_consequential_gate.py:238-246`; `src/sclass/guidance/wire_producers.py:61-75`; `tests/remediation/test_probes_s0_s5.py:272-275` | `python -c "from sclass.product.registry import evaluate; from tests.helpers.qualification_helpers import test_only_registry_authority; z='sha256:'+'0'*64; print(evaluate('PD-CH7-012', {'session_bindings': {'task_id':'t','target_snapshot':z,'canonical_revision':'1','pinned_skill_digests':[z],'pinned_pack_digests':[z]}, 'transport_claims_canonical_authority': False}, authority=test_only_registry_authority()))"` | **Observed**: Returns `GateState.SATISFIED` (`evaluate_pd_ch7_012_session_identity_bindings` checks `len(val)==0` only; `wire_producers.py` forwards unchecked; `test_probes_s0_s5.py:272` sent unknown key `state_binding_digest`). **Expected**: Reject all-zero or non-canonical digests via `is_nonzero_canonical_digest` with `GateState.MISSING`. |
| **F2-02** | **DEBT** | `product/SCHEMA-LEDGER.csv:19,26`; `src/sclass/product/threat_eval_regression_gate.py:40,233-265` | `python -c "import pathlib; t=pathlib.Path('src/sclass/product/threat_eval_regression_gate.py').read_text(); print('jsonschema' in t, 'get_registry' in t)"` | **Observed**: `SCHEMA-LEDGER.csv:26` marks `metric_report.json` `ACTIVE` with `src_callers=threat_eval_regression_gate.py`, which checks only a 5-field Python `frozenset` without invoking Draft 2020-12 `get_registry().validate(...)` (`gate_output.json` in row 19 likewise cites `gate.py`/`gate_evaluator.py` alongside `mcp/wire/schemas.py`). **Expected**: Real `get_registry().validate` caller or mark `DEFERRED` until Block 8 `WI-310`. |
| **F2-03** | **DEBT** | `C:/Users/dorni/Downloads/S-CLASS-ROADMAP-FINAL.md:11-22` | Compare `S-CLASS-ROADMAP-FINAL.md` S1 ledger vs `git log --oneline -n 10 0e9bfe5e` | **Observed**: External Roadmap S1 lists `WI-002` ACTIVE (`d790c7b4`), `WI-003..013` READY, `WI-014` BLOCKED, `WI-100` BLOCKED, `WI-101..135` LATER (last updated `2026-11-21`). **Expected**: CL S1 status ledger synchronized through Block 5 + R1-R5 (`0e9bfe5e`). |
| **F2-04** | **DEBT** | `PRODUCT-STRUCTURE.md:75`; `README.md:4`; `tests/block5/test_block5_registry_15_musts.py:68-92`; `src/sclass/qualification/trust_keys.py:35` | `python -m pytest --collect-only -q 10-CONFORMANCE/test_sclass_v6_0_1_conformance.py`; inspect `raw/c3_duplicate_constants.txt` | **Observed**: `PRODUCT-STRUCTURE.md:75` claims `81 tests` vs live `57`; `README.md:4` header says `v6.0.1 Canonical` vs `6.0.2`; `test_block5_registry_15_musts.py:68-92` retains pre-R1 `"TD-22"`/`"TD-23"` labels; `trust_keys.py:35` defines local `_HEX_64_RE` alongside `canonical.SHA256_HEX_RE`; 3 Enums (`EvaluationOutcome`/`FactsVerdict`/`SandboxVerdict`) share `{VERIFIED, UNVERIFIED}`. **Expected**: Exact doc/test-comment alignment and single regex definition. |
| **F2-ENV-WSL** | **ENV** (non-code) | WSL Ubuntu `/home/runner/.local/share/uv/python/...` vs `20-RUNTIME/sclass_runtime_v6_0_1.py` (`bwrap` mounts) | `bash tools/verify_all.sh` in WSL2 venv backed by `uv` Python | **Observed**: `verify_all.sh` Gate 2 `3138p/23f`, `test_m5` `3/5p`, `adversarial_linux` `13/24p` fail inside `bwrap` with `ModuleNotFoundError: No module named 'encodings'` because `/home/runner` is unbound inside container. **Expected**: Linux CI `48436003753` (`Verification` 8x `3534p/0s/0f`, M5 `29p/0s`, M6 `1p/0s`) is authoritative truth. |

---

## Criterion 1 — Correctness (Script Results on `0e9bfe5e`)

| Check / Tool | Command / CI Job | Result | Raw Evidence |
|---|---|---|---|
| GitHub CI (`48436003753`) | `gh api` 12/12 jobs on `0e9bfe5e` | **PASS** (`12/12 success`; `Verification` Py3.10-3.13 ubuntu-22.04/24.04 `3534/3534`, M5 `29/29`, M6 `1/1`, E4, Baseline) | [`c1_ci_jobs.txt`](raw/c1_ci_jobs.txt) |
| CI Skip Detector | `python tools/ci_skip_detector.py` (`48436003753`) | **PASS** (`all_zero_skips=true`, `m5_executed_total=29`, `m5_count_ok=true`) | [`c1_ci_skip_detector.txt`](raw/c1_ci_skip_detector.txt) |
| Frozen 13/13 & Master SHA | `TRUST-ANCHORS.json` + `gate_frozen_diff.py` + `gate_kernel_bytes.py` + `baseline_hashes.py` + `gate_vuln_ledger.py` | **PASS** (`13/13 OK`, `0` mismatches; runtime LF `cf8199ca...` match; master LF `340db978...` match; `E-SEM-2`/`E-SM-1`/`E-SPEC-1` verified) | [`c1_frozen_and_hashes.txt`](raw/c1_frozen_and_hashes.txt) |
| Closure Audit Suite | `python tools/closure/run_all.py` | **PASS** (exit `0`: DAG `ok=True`, V4 `115Y/81D`, Schema `49` `23A/26D`, Consts `ok=True`, Bypass `ok=True`) | [`c1_closure_run_all.txt`](raw/c1_closure_run_all.txt) |
| Closure & Remediation Pytest | `pytest -v tests/closure/ tests/remediation/` | **PASS** (`216 passed` in `5.28s`, `0` skipped, `0` failed) | [`c1_closure_tests.txt`](raw/c1_closure_tests.txt) |
| Docs Counts Guard | `python tools/gen_docs_counts.py --check` | **PASS** (`modules=132 subpkgs=16 tests=2375 files=154 musts=115/196`) | [`c1_gen_docs_counts.txt`](raw/c1_gen_docs_counts.txt) |
| W18/W22 Omission & Type Matrix | `python tools/omission_matrix.py` | **PASS** (`572` keys/`71` fixed/`0` remaining; `341` scenarios/`957` keys/`5742` substs/`119` fixed/`0` remaining) | [`c1_omission_matrix.txt`](raw/c1_omission_matrix.txt) |
| Registry Mutation | `python tools/mutate_registry.py` | **PASS** (`always_satisfied` `195/195`, `always_missing` `195/195`, `swallow_exception` `195/195` killed) | [`c1_mutate_registry.txt`](raw/c1_mutate_registry.txt) |
| Hand Mutants R6 | `python tools/run_hand_mutants_r6.py` | **PASS** (`Total=14 | Killed=10 | Survived=4 (R6-M02/04/07/12; Block2=0, TD-19=4) | Invalid=0 | InvalidBaseline=0`) | [`c1_hand_mutants_r6.txt`](raw/c1_hand_mutants_r6.txt) |
| Block 5 Mutants | `python tools/run_block5_mutants.py` | **PASS** (`15/15 KILLED`, `0` survived, `0` invalid) | [`c1_block5_mutants.txt`](raw/c1_block5_mutants.txt) |
| Block 5R Producer Mutants | `python tools/run_block5r_mutants.py` | **PASS** (`107/107 KILLED` (`92` B2/B3 + `15` B5), `0` survived, `0` invalid) | [`c1_block5r_mutants.txt`](raw/c1_block5r_mutants.txt) |
| W26 Inert Keys Audit | `python tools/audit_inert_keys.py` | **PASS** (`62` inert keys audited: `62` `inert-and-correct`, `0` `normative-but-unread`) | [`c1_inert_keys.txt`](raw/c1_inert_keys.txt) |
| W25 Negative-Branch Scan | `python tools/scan_negative_branches.py` | **PASS** (`31/31` branches mapped to passing negative tests) | [`c1_negative_branches.txt`](raw/c1_negative_branches.txt) |
| W17 Negative-Branch Audit | `python tools/audit_negative_branches.py` | **PASS** (`66/66` gaming fixtures non-SATISFIED; `195/195` MUSTs covered by `543` tests) | [`c1_audit_negative_branches.txt`](raw/c1_audit_negative_branches.txt) |
| Provenance / EGM / OSS / ZeroDig | `verify_c0_provenance_map.py` + `verify_egm_provenance.py` + `verify_s3_oss_decisions.py` + `verify_zero_digest_guard` | **PASS** (C0 `30/30`; EGM `PASS 11/11`; S3 OSS `PASS 11 rows`; ZeroDigest `OK=True TOTAL=10 VIOLATIONS=[]`) | [`c1_provenance_and_oss.txt`](raw/c1_provenance_and_oss.txt) |
| Fixture Step (8 stages) | `bash tools/ci_fixture_step.sh` | **PASS** (`8/8`: B1 `44/44`, B2 `29/29`, B3 `69/69` MUSTs / `80` vecs, B4-9 `123/123`, Master `247/247`, 3x auditors) | [`c1_ci_fixture_step.txt`](raw/c1_ci_fixture_step.txt) |
| WSL Full Suite (`verify_all.sh`) | `bash tools/verify_all.sh` | **ENV-FAIL locally** (Gates 1-6b `PASS` w/ `185/185` guards; Gate 2 `3138p/23f` exit `1` — all `23` are WSL `uv` `/home/runner` `bwrap` `encodings` ENV errors; GitHub CI `3534/3534` green) | [`c1_verify_all.txt`](raw/c1_verify_all.txt) |
| WSL M5 & Adversarial Linux | `pytest tests/security/test_boundary_hardening.py -k test_m5` + `tests/adversarial_linux/` | **ENV-FAIL locally** (`3/5` + `13/24` passed — `2 + 11` `bwrap` `uv` `encodings` ENV errors; GitHub CI M5 `29/29` green) | [`c1_m5_adversarial_linux.txt`](raw/c1_m5_adversarial_linux.txt) |

---

## Criterion 2 — Completeness (`196` V3/V4 Rows, Appendix D, Errors, WIs)

- **Full 196-Row Table**: [`audit/PRE-B6/completeness_196.csv`](completeness_196.csv) ([summary](raw/c2_completeness_summary.txt)).
- **Block Breakdown (`MUST-ALLOCATION-V4.csv`)**:

| Block | Total | Registry=`Y` | Producer=`Y` | Wire-Deferred (`N`) | Reason / Exception Summary |
|---|---|---|---|---|---|
| **Block 2** | `88` | `88` | `83` | `5` | `5` `needs_engine=Y` (`PD-CH4-002`, `PD-F1-004`, `PD-F7-003`, `PD-F7-004`, `PD-F7-006`) -> `WIRE-DEFERRED:WI-100` (`OWNER-DECISION I` / Block 6 adapters) |
| **Block 3** | `9` | `9` | `9` | `0` | All `9` (`PD-CH2-062`, `PD-CH3-011`, `PD-F10-001..007`) wired via `sclass.product.producers.b3_qualification` (`R4-M084..092` KILLED) |
| **Block 4** | `8` | `8` | `8` | `0` | `PD-CH4-010` (`tools.workspace_isolation`), `PD-CH4-014`, `PD-CH8-008..013` (`sclass.product.workspace_producers`) |
| **Block 5** | `15` | `15` | `15` | `0` | All `15` wired via `sclass.guidance.producers` (`B5-M01..M15` KILLED) |
| **Block 6-12** | `75` | `75` | `0` | `75` | `40` B6 (`WI-200..250`), `12` B7 (`WI-300..302`), `20` B8 (`WI-310..313`), `2` B9 (`WI-356`), `1` B12 (`WI-420`) |
| **RETIRED** | `1` | `0` | `0` | `1` | `PD-CH4-013` retired in v6.0.2; superseded by `PD-CH4-014` |
| **TOTAL** | **`196`** | **`195`** | **`115`** | **`81`** | Zero unallocated MUSTs; zero non-engine Block 2-5 `N` rows |

*(Note: Among the `115` Block 2-5 rows with `producer_present=Y`, `63` lack either a happy or gaming row in Master Appendix F (`NO_FIXTURE_IN_MASTER` / `NOT FOUND`); all `63` are covered by positive/negative unit tests and `audit_negative_branches.py` `195/195`.)*

- **Appendix D Methods & Chapter 7 §7.2 Error Codes** ([raw](raw/c2_appendix_d_and_errors.txt)):
  - **7 Wire Methods**: `session_open` (`handlers.py:487`), `next_step` (`:587`), `artifact_submit` (`:680`), `patch_validate` (`:729`), `failure_report` (`:809`), `developer_question` (`:891`), `status` (`:958`) — exposed via `SClassMCPServer` and `create_mcp_app`.
  - **3 Legacy Tools**: `sclass_guide_task` (`mcp/__init__.py:59`), `sclass_validate_patch` (`:130`), `sclass_get_status` (`:170`).
  - **10 `WireErrorCode` Values**: `INVALID_REQUEST`, `UNSUPPORTED_VERSION`, `NOT_AUTHORIZED`, `STALE_BINDING`, `DUPLICATE_REQUEST`, `RESOURCE_LIMIT`, `NOT_FOUND`, `ADAPTER_UNAVAILABLE`, `BLOCKED_ON_HUMAN`, `INTERNAL_ERROR` — all defined (`mcp/wire/schemas.py:40-49`) and raised across `schemas.py` and `handlers.py`.
- **Roadmap `WI-0xx..WI-13x` Deliverable Map**:

| WI Range | Deliverable | Mapped Files in `0e9bfe5e` | Status |
|---|---|---|---|
| `WI-B1`, `WI-001..003` | Foundation baseline, A6 restoration, F1 fail-open | `00-SPEC/`, `10-CONFORMANCE/`, `20-RUNTIME/`, `governance/TRUST-ANCHORS.json`, `governance/BASELINE-HASHES.txt`, `docs/KERNEL-CHANGES.md` | PRESENT |
| `WI-010..013`, `WI-015`, `WI-016` | MUST allocation, plan-integrity MUSTs | `product/MUST-ALLOCATION-V3.csv`, `V4.csv`, `product/horizons.json`, `docs/design-notes/S3-OSS-DECISION-MEMO.md` | PRESENT (`WI-014` per-category memo decentralized across `docs/design-notes/` & `product/qualification/records/`) |
| `WI-100..102` | S1 registry, audit export, replay, invalidation | `src/sclass/product/registry.py`, `registry_table.py`, `registry_adapters.py`, `audit_export.py`, `invalidation.py`, `replay.py`, `producers/` | PRESENT |
| `WI-110..113` | S2 qualification factory | `src/sclass/qualification/{facts,sandbox_runner,conformance_runner,record_generator,adapter_registry,f10_validation,trust_keys}.py` | PRESENT |
| `WI-120..123` | S3 C0 provenance, MCP wire, StepPack, dev actions | `src/sclass/guidance/{provenance,steppack,developer_actions,producers,wire_producers,zero_digest_guard}.py`, `src/sclass/mcp/wire/*`, `product/C0-PROVENANCE-MAP.json` | PRESENT |
| `WI-130..135` | S4 ExecutionGate, worker lifecycle, OOB, merge, budget, K-matrix | `20-RUNTIME/sclass_runtime_v6_0_1.py`, `src/sclass/workers/harness.py`, `src/sclass/workspace/*`, `src/sclass/product/workspace_producers.py`, `tools/kill_matrix.py`, `tools/workspace_isolation.py` | PRESENT |

---

## Criterion 3 & 4 — Coherence & Coupling

- **Coherence Scans**: [`c3_duplicate_constants.txt`](raw/c3_duplicate_constants.txt), [`c3_schema_map.txt`](raw/c3_schema_map.txt), [`c3_docs_vs_code.txt`](raw/c3_docs_vs_code.txt), [`c3_doc_claims_vs_symbols.txt`](raw/c3_doc_claims_vs_symbols.txt).
  - Single-def scan: `audit_duplicate_constants.py` = `ok=True`; exhaustive AST found `0` duplicate Enum names (`25` Enums total; `{VERIFIED, UNVERIFIED, BLOCKED}` overlaps across `FactsVerdict`, `SandboxVerdict`, `EvaluationOutcome`), `PROTOCOL_VERSION` intentionally mirrored in standalone bwrap `jsonschema_adapter_v1.py:19`, `SClassMCPServer.PROTOCOL_VERSION="2024-11-05"` (`mcp/__init__.py:36`, distinct MCP spec domain), `compute_sha256_json` wrapper in `f10_validation.py:58` forwarding to `canonical.py:158`, and local `_HEX_64_RE` in `trust_keys.py:35`.
  - Schemas: `49/49` (`48` `src/sclass/product/schemas/*.json` + `1` `src/sclass/qualification/schemas/adapter_protocol_v1.json`; `product/schemas/` absent) match `product/SCHEMA-LEDGER.csv` and pass `test_w7_schema_instances.py`; `23` ACTIVE (note `F2-02` on `metric_report.json` / `gate_output.json` caller precision), `26` DEFERRED.
- **Coupling AST & Runtime Boundary**: [`c4_import_graph.txt`](raw/c4_import_graph.txt), [`c4_state_writes.txt`](raw/c4_state_writes.txt), [`c4_authority_construction.txt`](raw/c4_authority_construction.txt), [`c4_orphans.txt`](raw/c4_orphans.txt), [`c4_lifecycle_callgraph.txt`](raw/c4_lifecycle_callgraph.txt), [`c4_test_hygiene.txt`](raw/c4_test_hygiene.txt).
  - **Resolved Cycles**: `product -> qualification` (`5` import-time, `7` lazy; `0` reverse) and `mcp -> guidance` (`4` import-time; `0` reverse) are strictly acyclic (`0` import-time SCCs, `0` combined SCCs). All `21` lazy imports recorded in `product/LAZY-IMPORT-LEDGER.csv`.
  - **`lifecycle_p*` Reachability**: `63/74` `evaluate_*` functions reachable from `registry.evaluate` (`REGISTRY_TABLE_ROWS`), and all `11` aggregate gate wrappers (`evaluate_p0a_gate`..`evaluate_b4_c_gate`) wired via `registry.evaluate_phase_aggregate_gate()` (`PHASE_AGGREGATE_GATE_MAP`, `src/sclass/product/registry.py:325-356`).

```mermaid
flowchart LR
    cli["cli (rank 13)"] -->|1 imp| root["root: client/facades (rank 11-12)"]
    cli -.->|4 lazy| product["product (rank 7)"]
    root -.->|1 lazy| product
    root -.->|2 lazy| intelligence["intelligence (rank 5)"]
    root -.->|1 lazy| verification["verification (rank 4)"]
    root -.->|1 lazy| workers["workers (rank 3)"]
    root -->|1 imp + 1 lazy| ref["reference_impl (rank 2)"]
    mcp["mcp (rank 9)"] -->|4 imp| guidance["guidance (rank 8)"]
    mcp -->|2 imp| product
    mcp -->|2 imp| intelligence
    mcp -->|1 imp| verification
    mcp -->|1 imp| config["config (rank 1)"]
    guidance -->|11 imp| product
    guidance -->|2 imp| config
    product -->|5 imp + 7 lazy| qualification["qualification (rank 6)"]
    product -->|43 imp| config
    product -->|1 imp| workers
    product -->|2 imp| workspace["workspace (rank 3)"]
    qualification -->|6 imp| config
    diagnostics["diagnostics (rank 10)"] -->|2 imp| workspace
    verification -->|6 imp| workspace
    verification -->|1 imp| config
    workers -->|1 imp| workspace
    workspace -->|1 imp| config
```

---

## Criterion 5 — Safety / Gaming (35 Live Probes Across S0-S5)

Full trace: [`audit/PRE-B6/raw/c5_adversarial_probes.txt`](raw/c5_adversarial_probes.txt) (**`34/35 REJECT`**, **`1 ACCEPT` = `F2-01`**).

| Plane | Fabricated Evidence | Replayed / Stale Evidence | Zero Digest | Type Confusion | Authority Self-Grant | Extras |
|---|---|---|---|---|---|---|
| **S0 Kernel** | `S0-1` **REJECT** (`BLOCKED`) | `S0-2` **REJECT** (`UNKNOWN_KEY`) | `S0-3` **REJECT** (`StateBindingRefusalError`) | `S0-4` **REJECT** (`AttributeError`) | `S0-5` **REJECT** (`UNKNOWN_KEY`) | `S0-EX1` **REJECT** (`PermissionError` unsigned submit) |
| **S1 Gate/Evidence** | `S1-1` **REJECT** (`ENGINE_NOT_QUALIFIED`) | `S1-2` **REJECT** (expired attestation) | **`S1-3` ACCEPT (`PD-CH7-012` `SATISFIED` = `F2-01`)**; `S1-3B` REJECT | `S1-4` **REJECT** (exact bool) | `S1-5` **REJECT** (`NO_TRUSTED_KEYS_CONFIGURED`) | `S1-EX1` **REJECT** (no-auth eval/agg) |
| **S2 Qualification** | `S2-1` **REJECT** (16-field mismatch) | `S2-2` **REJECT** (`loaded_count=0`) | `S2-3` **REJECT** (`False`) | `S2-4` **REJECT** (non-str status) | `S2-5` **REJECT** (`prod_loaded=0`) | — |
| **S3 Guidance** | `S3-1` **REJECT** (`MISSING`) | `S3-2` **REJECT** (`TRANSCRIPT_ONLY_AUTHORITY_REJECTED`) | `S3-3` **REJECT** (`ZERO_DIGEST_PROVENANCE`) | `S3-4` **REJECT** (bool budget) | `S3-5` **REJECT** (`NOT_AUTHORIZED`) | `S3-EX1` **REJECT** (`CONTROL_PLANE_DENIED`) |
| **S4 Worker/WS** | `S4-1` **REJECT** (`MISSING`) | `S4-2` **REJECT** (`oob=True -> MISSING`) | `S4-3` **REJECT** (`promoted=False`) | `S4-4` **REJECT** (`escapes workspace root`) | `S4-5` **REJECT** (`promoted=False`) | — |
| **S5 MCP** | `S5-1` **REJECT** (`INVALID_REQUEST`) | `S5-2` **REJECT** (`DUPLICATE_REQUEST`) | `S5-3` **REJECT** (`STALE_BINDING`) | `S5-4` **REJECT** (`INVALID_REQUEST`) | `S5-5` **REJECT** (`NOT_AUTHORIZED`) | `S5-EX1` **REJECT** (path traversal) |

---

## Criterion 6 — Debt Reconciliation

| Debt / Item | Status on `0e9bfe5e` | Blocking Block | File / Command Evidence |
|---|---|---|---|
| **TD-3** | **OPEN** (by CL scope) | Block 4 / Block 9 | `docs/KERNEL-CHANGES.md:623-641` (11 runtime tests scoped in Block 4); `tests/helpers/client_helpers.py:3` (no default/fallback signer in `src/` stays Block 9) |
| **TD-9** | **RESOLVED / GUARDED** | None | `tests/block4/test_pr4b_governed_reclass_and_debt.py:431-453` (`test_td9_calibrated_perf_contract_still_fails_on_10x_slowdown` PASSED) |
| **TD-19** | **OPEN** (accepted) | Block 6 | `tools/run_hand_mutants_r6.py:19` (`4` survived hand mutants `R6-M02/04/07/12` tagged `TD-19 (Block 6)`) |
| **TD-22** | **RESOLVED (R1 E-SEM-2)** | None | `10-CONFORMANCE/sclass_semantics_v6_0_1.py:3395` (`DECISION_CREATED`, `DECISION_OUTCOME_RECORDED` added to `object_fields`); `tests/remediation/test_r1_frozen_semantics_erratum.py` `26/26 PASS` (stale comment in `test_block5_registry_15_musts.py:71-87`) |
| **TD-23** | **RESOLVED (R1 E-SEM-2 + E-SM-1)** | None | `10-CONFORMANCE/state-machines.v6.0.1.json:281-339` (`ObligationStatus -> WAIVED`); `sclass_semantics_v6_0_1.py:3415,4906-4919`; `test_r1_frozen_semantics_erratum.py` `26/26 PASS` |
| **TD-24** | **OPEN** | Block 11 | `docs/design-notes/MCP-WIRE-CONTRACT-V1.md:26` (`expose_v1_tools=False` default preserved for `tests/interfaces/test_mcp_server.py:80`) |
| **TD-25** | **NOT FOUND IN `0e9bfe5e`** | Verify w/ CL | `0` grep hits in `0e9bfe5e`; underlying `EngineeringWorldModelBuilder` `TargetSnapshot`-only scope documented in `docs/PART-C-C0-SURVEY.md:159-170` & `product/C0-PROVENANCE-MAP.json` |
| **TD-26** | **NOT FOUND IN `0e9bfe5e`** | Verify w/ CL | `0` grep hits in `0e9bfe5e` |
| **OWNER-DECISION I** | **OPEN** (fail-closed) | Block 6 (`WI-100` `needs_engine=Y`) | `governance/REGISTRY-TRUSTED-KEYS.json` (`trusted_keys: []`); `product/qualification/qualified_adapters.json` (`adapters: {}`); `src/sclass/qualification/trust_keys.py:3-5` |
| **item H** | **OPEN** (fail-closed) | Master Amendment | `src/sclass/product/adapter_qualification_contract.py:99,115` (`EXTENSION` categories rejected pending Master amendment); `tests/block4/test_pr4b_governed_reclass_and_debt.py:216` |
| **OI-047** | **NOT FOUND IN `0e9bfe5e`** | Verify w/ CL | `0` grep hits in `0e9bfe5e` (Master references open `OI-003, OI-006, OI-008, OI-012`) |
| **`jsonschema` `ApprovalRecord`** | **OPEN (UNVERIFIED)** | Owner Review + Key Custody | `product/qualification/records/jsonschema.json:7,119,129` (`reasons=["PENDING_REVIEWER_REFERENCE"]`, `qualification_status="UNVERIFIED"`, `reviewer_reference="UNVERIFIED"`; awaiting human `ApprovalRecord` & `OWNER-DECISION I`) |
| **TD-27** | **OPEN (tracked)** | Gradual (`tests/`) | `docs/design-notes/TD-27-28-29.md:5` (`22` private imports & `215` patches across `tests/`; live count in `c4_test_hygiene.txt`) |
| **TD-28** | **ISOLATED** | Reference-only | `docs/design-notes/TD-27-28-29.md:6` (`src/sclass/reference_impl/store.py` direct SQLite isolated to reference harness) |
| **TD-29** | **OPEN (`81` deferred MUSTs)** | Blocks 6-12 | `docs/design-notes/TD-27-28-29.md:7`; `product/MUST-ALLOCATION-V4.csv` (`5` B2 `needs_engine=Y`, `75` B6-12, `1` RETIRED) |

---

## Package Inventory Summary (6 Groups, `132` Modules, `38,470` LOC)

Full module-by-module API/caller/callee/test/marker table: [`audit/PRE-B6/raw/pkg_inventory.txt`](raw/pkg_inventory.txt).

| Group | Modules | Purpose | Non-Init Orphans | Code Markers (`TODO/FIXME/XXX/UNVERIFIED/STUB/PLACEHOLDER`) |
|---|---|---|---|---|
| 1. `kernel` & `reference_impl` | `12` (`__init__`, `runtime`, `semantics`, `reference_impl/*`) | Frozen kernel facades + non-authoritative reference scaffold | `2` (`runtime.py`, `semantics.py` kept facades) | `0` |
| 2. `product` | `53` (`registry*`, `artifacts`, `producers/*`, `lifecycle_*`, `workspace_producers`, etc.) | `195` MUST evaluators, schemas, B2-4 producers, audit export | `0` | `22` (+ `6` `NotImplementedError` lines in `predicate_evaluator.py` / `workspace_producers.py`) |
| 3. `qualification` | `12` (`facts`, `sandbox_runner`, `conformance_runner`, `record_generator`, `adapter_registry`, `adapters/*`, `trust_keys`, `f10_validation`, `contract_constants`) | S2 OSS qualification factory & pinned Ed25519 trust keys | `0` | `17` (`UNVERIFIED` fail-closed record/verdict tokens) |
| 4. `verification` + `workspace` + `workers` | `14` (`engine`, `adapters/*`, `worktrees`, `preflight`, `mechanisms`, `environment`, `workers/harness`) | Multi-engine verification plane, git/env containment, worker lifecycle | `0` | `0` |
| 5. `guidance` + `mcp` + `intelligence` | `17` (`provenance`, `steppack`, `developer_actions`, `producers`, `wire_producers`, `zero_digest_guard`, `mcp/*`, `compiler`, `world_model`) | S3 StepPacks, dev actions, MCP JSON-RPC + v1 wire router, AST world model | `1` (`mcp.__main__`) | `2` (`verification_status="UNVERIFIED"` in `developer_actions.py`) |
| 6. `cli`/`client`/`integrations`/`plugins`/`diagnostics`/`adapters`/`config`/`security` | `24` (`cli/*`, `client`, `diagnostics/*`, `adapters/*`, `config/*`, `integrations/*`, `plugins/*`, `security/*`, `version`) | Python SDK, CLI, host adapters, canonical constants, OSS bridges, secret scan | `2` (`cli.__main__`, `diagnostics.__main__`) | `0` |

---

## Modules Block 6 Must Wire First (`PASS 1`, P0-P11)

| Priority | Module / Surface | Block 6 Responsibility |
|---|---|---|
| 1 | Fix `F2-01` (`src/sclass/product/wire_session_consequential_gate.py:238-246` + `src/sclass/guidance/wire_producers.py:61-75` + `test_probes_s0_s5.py:272-275`) | Reject zero/malformed digests in `PD-CH7-012` `session_bindings` before P0-P11 uses session bindings |
| 2 | Owner custody & `jsonschema` approval (`OWNER-DECISION I`: `governance/REGISTRY-TRUSTED-KEYS.json`, `product/qualification/qualified_adapters.json`, `product/qualification/records/jsonschema.json`) | Provision owner key & approve `jsonschema` (and `WI-200..250` engines: `pytest`, `ruff`, `mypy`, `coverage`, `bandit`, `semgrep`, `gitleaks`, `ripgrep`, `tree-sitter`, `deptry`, `scip`/`networkx`/`sqlglot`, `pip-audit`, `cyclonedx-bom`) so `11` `needs_engine=Y` MUSTs can qualify |
| 3 | `src/sclass/product/producers/` (new Block 6 pack modules `P0-P11`) | Wire the `5` Block 2 `needs_engine=Y` MUSTs (`PD-CH4-002`, `PD-F1-004`, `PD-F7-003/004/006`) + `40` Block 6 MUSTs (`WI-200..WI-250`) into unified `registry.evaluate` and `evaluate_phase_aggregate_gate` |
| 4 | `src/sclass/intelligence/world_model.py` + `src/sclass/guidance/provenance.py` + `src/sclass/client.py` | Wire real `EngineeringProgram` -> `WorkGraph` -> `CausalFrontier` / `StateBinding` creation via `SClassControlPlane.submit()` for `P0-P4` -> `P6` (`run_autonomous_cycle`) instead of Path-2 refusal |
| 5 | `src/sclass/product/audit_export.py` + `src/sclass/product/replay.py` + `src/sclass/product/invalidation.py` | Wire end-to-end `P0-P11` `T0` execution -> `audit_export` -> genesis replay verification (`WI-290`) |
