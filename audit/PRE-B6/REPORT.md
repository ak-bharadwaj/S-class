# NEON-PRODUCT-AUDIT-PRE-BLOCK6 — Read-Only Whole-Product Audit (Blocks 0–5)

| Field | Value |
|---|---|
| Audit Order | `NEON-PRODUCT-AUDIT-PRE-BLOCK6` (CL order 2026-12-09) |
| Base Branch / SHA | `integration-r30-b1` @ `5126414f623ea9821de0c80633ce7b33babf70d7` |
| Audit Branch | `audit-pre-b6` (contains ONLY new files under `audit/PRE-B6/*`) |
| Linux CI Truth Run | GitHub Actions `S-Class CI` run `48224943926` (`12/12` `success`) |
| Local Linux Host | WSL2 Ubuntu, Python `3.12.16`, `pytest 9.2.0`, `/usr/bin/bwrap`, `/sys/fs/cgroup/sclass` |
| Completeness CSV | `audit/PRE-B6/completeness_196.csv` (196 rows: 195 active + 1 retired `PD-CH4-013`) |
| Raw Outputs Manifest | `audit/PRE-B6/SHA256SUMS` (all files in `audit/PRE-B6/raw/*.txt`, CSV, and this report) |

---

## 0. Criterion Verdicts (1–6)

| Criterion | Verdict | Summary Evidence (Script-Printed Facts) | Raw Output |
|---|---|---|---|
| **1. CORRECTNESS** | **PASS** | GitHub Linux CI `48224943926` `12/12` `success`; `ci_skip_detector` `PASS` (`all_zero_skips=true`, `m5_executed_total=29`, `3318 passed / 0 skipped / 0 failed` across all 8 Verification matrix jobs); all local Linux detectors match exact expected values (`omission_matrix` `Remaining: 0`; `mutate_registry` `195x3` killed; `run_hand_mutants_r6` `10 killed / 4 survived` `R6-M02/04/07/12`, `Invalid=0 InvalidBaseline=0`; `run_block5_mutants` `15/15`; `audit_inert_keys` `0` unread; `scan_negative_branches` `31/31` exit 0; `audit_negative_branches` `195/195`; `ci_fixture_step.sh` `8/8` exit 0, `247/247` fixtures); frozen `13/13` `0` mismatches; runtime LF SHA-256 `cf8199ca836d547b8375063335191325394feb1cf74644f981cc15febfac43c4`; master SHA-256 `340db97857a7716b1aac2c1b44bc60b32642e3d8074d02720c2333cea278b4ff`. Local WSL `verify_all.sh` Gate 2 had 25 `ENV` failures (`uv` python under `/home/runner` excluded from `bwrap` mount; 2,920 passed, 0 CODE failures); M6 AppArmor-absent job `NOT RUN` locally (verified `success` in CI job `148034211425`). | `raw/c1_*.txt` |
| **2. COMPLETENESS** | **FAIL** | `195/195` active MUSTs present in `REGISTRY_TABLE_ROWS` (`1` retired `PD-CH4-013`); Appendix D `7/7` methods and Ch.7 §7.2 `10/10` error codes present; Block 4 `8/8` `Y/Y/Y/Y`; Block 5 `15/15` registry+producer (`4` lack Master happy fixture, covered in `uncovered_76_payloads.py`). **Gaps**: Block 2 has `0/88` runtime producers wired to `registry.evaluate` (`40/88` lack Master happy fixture); Block 3 has `1/9` wired (`PD-F10-002`); Block 0 docs (`WI-011` matrix doc, `WI-012` hostile review, `WI-015` owner decisions, `S-CLASS-ROADMAP-FINAL.md`) not tracked in repo. | `completeness_196.csv`, `raw/c2_*.txt` |
| **3. COHERENCE** | **FAIL** | Duplicate enum `AuthorityClass` (`artifacts.py:53` & `metrics.py:40`); `8` separate `P0–P11` phase definitions; `QUALIFIED_EVALUATOR_BOUNDARY` redefined in `36` files with `3` distinct values; `4+` duplicate SHA-256 regexes and `6+` canonical JSON/hash helpers; `DEFAULT_QUESTION_BATCH_CAP`, `REGISTERED_WORK_TYPES`, `SUPPORTED_PROTOCOL_VERSIONS`, `PROTOCOL_VERSION` duplicated across 2 files each; `product/schemas` absent; `34/49` schemas have 0 direct `src/` callers and `38/49` have 0 instance-validation tests; external Roadmap §1 is stale vs git; `docs/KERNEL-CHANGES.md` Hunks 1–3, 5–6, 9–11 line ranges drifted; `README.md:139` (`252 Tests`) and `PRODUCT-STRUCTURE.md:156` (`245 Passing Tests`, 7 packages omitted) stale. | `raw/c3_*.txt` |
| **4. COUPLING** | **FAIL** | `2` package SCC cycles: `guidance <-> mcp` (`1/3` import-time edges) and `<root> <-> product <-> qualification <-> verification <-> workers <-> workspace` (incl. `product <-> qualification` `8/4` edges, `workers <-> workspace` `1/1` import-time, `<root> <-> product` `1/4`). Shipped non-kernel code bypasses `ExecutionGate` via `boundary._run_from_gate(boundary._gate_capability, ...)` (`workspace/mechanisms.py:135,150`; `workers/kill_matrix.py:529,532`), uses `R._BOUNDARY_TEST_TOKEN` (`workers/kill_matrix.py:162`), commits unsigned `SYSTEM` events via `control_plane._submit_internal` (`client.py:251`), and auto-generates an ephemeral Ed25519 key (`verification/engine.py:426`). `5` non-`__init__` modules unimported by `src/`/`tests/` (3 `__main__.py` + `runtime.py` + `semantics.py`); `63/74` `lifecycle_p*` evaluators reachable (`11` aggregate `evaluate_p*_gate` wrappers unreachable); tests have `21` private imports and `211` patch calls. | `raw/c4_*.txt` |
| **5. SAFETY / GAMING** | **FAIL** | `29/30` live adversarial probes REJECTED; **`1/30` ACCEPTED (`S1_GATE` authority self-grant)**: `RegistryAuthority(attacker_att, trusted_keys_path=attacker_json)` mints a verified `RegistryAuthority` accepted by `registry.evaluate('PD-CH1-002')` -> `SATISFIED` despite empty `governance/REGISTRY-TRUSTED-KEYS.json`. Extra S0 probe confirmed `SClassClient.compile_and_submit_intent()` writes `OBJECTIVE_CREATED` (`pre_seq=0 -> post_seq=1`) via `_submit_internal` with `actor_signature=None`. | `raw/c5_adversarial_probes.txt` |
| **6. DEBT RECONCILIATION** | **PASS** | All `12` required items (`TD-3, 9, 19, 22, 23, 24, 25, 26`, `OWNER-DECISION I`, `item H`, `OI-047`, `jsonschema ApprovalRecord`) reconciled against repo and GitHub PRs #35–#65; `TD-25`, `TD-26`, `OI-047` honestly marked `NOT FOUND IN REPO / GITHUB PRs` (G8); newly discovered debt added; zero fixes applied. | `raw/c6_debt_reconciliation.txt` |

---

## 1. FINDINGS Table

| ID | Severity | File:Line | Reproduction Command | Observed vs Expected |
|---|---|---|---|---|
| **F-01** | **BLOCKS-B6** | `src/sclass/product/registry.py:74-123,210` | `python -c "import json,pathlib,tempfile,time; from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey; from cryptography.hazmat.primitives import serialization; from sclass.product.registry import *; from sclass.qualification.trust_keys import SignatureBlock,signature_preimage_bytes; from tools.uncovered_76_payloads import UNCOVERED_HAPPY_PAYLOADS; td=pathlib.Path(tempfile.mkdtemp()); p=Ed25519PrivateKey.generate(); kf=td/'k.json'; kf.write_text(json.dumps({'schema_version':'1.0','trusted_keys':[{'key_id':'k','trust_root':'r','public_key_hex':p.public_key().public_bytes(serialization.Encoding.Raw,serialization.PublicFormat.Raw).hex(),'principal_id':'a','status':'ACTIVE'}]})); n=time.time_ns(); m=signature_preimage_bytes(REGISTRY_AUTHORITY_DOMAIN,('k','r',REGISTRY_AUTHORITY_SCOPE,'n',n,n+60**6)); a=RegistryAuthority(RegistryAuthorityAttestation('k','r',REGISTRY_AUTHORITY_SCOPE,'n',n,n+60**6,SignatureBlock('ed25519','k','r','c1',p.sign(m))),trusted_keys_path=kf); print(evaluate('PD-CH1-002',UNCOVERED_HAPPY_PAYLOADS['PD-CH1-002'],authority=a))"` | **Observed**: `RegistryAuthority` accepts caller-supplied `trusted_keys_path=attacker_json`, sets `_is_verified()=True`, and `registry.evaluate('PD-CH1-002')` returns `GateState.SATISFIED` while `governance/REGISTRY-TRUSTED-KEYS.json` is empty (`OWNER-DECISION I`). **Expected**: Production `RegistryAuthority` / `evaluate()` must reject arbitrary caller-supplied trust key files (or bind verification strictly to the canonical pinned key store). |
| **F-02** | **BLOCKS-B6** | `src/sclass/workspace/mechanisms.py:135-155` | `git grep -n "_gate_capability" src/sclass/` | **Observed**: Shipped `run_bwrap_ro_test_input_isolation()` instantiates `LinuxExecutionBoundary(str(root))` and invokes private `boundary._run_from_gate(boundary._gate_capability, ...)` directly, bypassing `ExecutionGate` lease/budget/quiescence checks. **Expected**: Zero bypass paths outside `ExecutionGate` (`PRODUCT-STRUCTURE.md:55`). |
| **F-03** | **BLOCKS-B6** | `src/sclass/workers/kill_matrix.py:158-162,241,329,459,529,532` | `git grep -n "_BOUNDARY_TEST_TOKEN\|_gate_capability\|ApprovalRecord" src/sclass/workers/kill_matrix.py` | **Observed**: Shipped module under `src/sclass/workers/` imports and passes `R._BOUNDARY_TEST_TOKEN` to `LocalQuiescenceAttestor`, generates Ed25519 keys, constructs `ApprovalRecord`/`AuthorizedWorkRequest`/`LeaseRecord`, and calls `b._run_from_gate(b._gate_capability, ...)`. **Expected**: Fault-harness code using `_BOUNDARY_TEST_TOKEN` must live under `tests/` or `tools/`, never inside shipped `src/sclass/`. |
| **F-04** | **BLOCKS-B6** | `src/sclass/client.py:240-251` | `python -c "import tempfile; from sclass.client import SClassClient; td=tempfile.mkdtemp(); c=SClassClient.connect(td+'/db.sqlite'); pre=c.get_state('ws').event_sequence; c.compile_and_submit_intent('x','ws'); post=c.get_state('ws').event_sequence; print(pre, post)"` | **Observed**: `SClassClient.compile_and_submit_intent()` writes `OBJECTIVE_CREATED` directly into `SQLiteEventStore` (`pre_seq=0 -> post_seq=1`) via private `self.control_plane._submit_internal(cmd)` with `actor=ActorKind.SYSTEM` and `actor_signature=None`. **Expected**: Non-kernel SDK must submit authenticated signed commands via public `ControlPlane.submit()`. |
| **F-05** | **BLOCKS-B6** | `src/sclass/client.py:362` | `git grep -n "_gate_capability" src/sclass/client.py` | **Observed**: `SClassClient.run_autonomous_cycle()` reads private `gate._gate_capability` directly from `ExecutionGate` to pass to `PatchAgentWorker`. **Expected**: Capability handoff must stay inside `ExecutionGate`, not be extracted by SDK code. |
| **F-06** | **FIX-IN-B6** | `src/sclass/verification/engine.py:426,475,502` | `git grep -n "Ed25519PrivateKey.generate\|SignedEvidencePayload" src/sclass/verification/engine.py` | **Observed**: `MultiEngineVerificationPlane.__init__` falls back to `Ed25519PrivateKey.generate()` when `private_key` is omitted and constructs `SignedEvidencePayload` + `SignatureBlock` outside kernel key custody. **Expected**: Authority/signing keys must be caller-injected and fail closed (`None` default, never auto-generated). |
| **F-07** | **FIX-IN-B6** | `src/sclass/guidance/producers.py:25`; `src/sclass/mcp/__init__.py:25`; `src/sclass/mcp/wire/{handlers:12,session:8}.py` | `raw/c4_import_graph.txt` | **Observed**: Import-time 2-cycle `guidance <-> mcp` (`1` import-time edge `guidance -> mcp`, `3` import-time edges `mcp -> guidance`). **Expected**: Acyclic package graph. |
| **F-08** | **FIX-IN-B6** | `src/sclass/product/registry.py:27`; `src/sclass/qualification/{adapter_registry,conformance_runner,record_generator}.py`; `src/sclass/workers/harness.py:65`; `src/sclass/workspace/mechanisms.py:33-36` | `raw/c4_import_graph.txt` | **Observed**: 6-package SCC cycle `<root> <-> product <-> qualification <-> verification <-> workers <-> workspace`, including import-time 2-cycles `product <-> qualification` (`1` import-time + `7` call-time vs `4` import-time) and `workers <-> workspace` (`1/1` import-time). **Expected**: Acyclic layered dependencies. |
| **F-09** | **FIX-IN-B6** | `src/sclass/product/*.py` (Block 2: `0/88` wired; Block 3: `1/9` wired) | `audit/PRE-B6/completeness_196.csv` & `raw/c2_completeness_summary.txt` | **Observed**: Unlike Block 4 (`8/8`) and Block 5 (`15/15`), `88/88` Block 2 MUSTs and `8/9` Block 3 MUSTs lack canonical producer functions feeding `registry.evaluate()`. **Expected**: Block 6 P0–P11 wiring requires real canonical producers feeding `registry.evaluate()`. |
| **F-10** | **FIX-IN-B6** | `src/sclass/product/{artifacts:53,metrics:40,lifecycle_p0a,p0b,p11,replay}.py`; `src/sclass/guidance/steppack.py:38` | `raw/c3_duplicate_constants.txt` | **Observed**: Duplicate `AuthorityClass` enum (`2` defs), `8` separate `P0–P11` phase definitions, `36` redefinitions of `QUALIFIED_EVALUATOR_BOUNDARY` (`3` distinct values), `9` SHA-256 regex/validators, `7` canonical JSON/hash helpers, and `4` duplicated protocol/work-type/budget constants. **Expected**: Single canonical definition imported across modules. |
| **F-11** | **FIX-IN-B6** | `src/sclass/product/schemas/*.json` (`34/48` no direct caller; `38/48` no instance test) | `raw/c3_schema_map.txt` | **Observed**: `product/schemas/` absent; of `48` schemas in `src/sclass/product/schemas/`, `34` have `0` direct runtime validator callers and `38` have `0` instance-validation tests (only Draft 2020-12 meta-schema checks). **Expected**: Every schema used by P0–P11 has a runtime validator caller and instance tests. |
| **F-12** | **DEBT** | `docs/KERNEL-CHANGES.md:38-252`; `README.md:139`; `PRODUCT-STRUCTURE.md:75-163`; external `S-CLASS-ROADMAP-FINAL.md:8-22` | `raw/c3_docs_vs_code.txt`, `raw/c3_doc_claims_vs_symbols.txt` | **Observed**: `docs/KERNEL-CHANGES.md` Hunks 1–3, 5–6, 9–11 line ranges drifted (hashes match 9/9); `README.md:139` claims `252 Tests` and `PRODUCT-STRUCTURE.md:156` claims `245 Passing Tests` (actual CI `3,318`) and omits 7 packages; `S-CLASS-ROADMAP-FINAL.md` not in repo and external §1 ledger is stale. **Expected**: Synchronized docs. |
| **F-13** | **DEBT** | `src/sclass/product/lifecycle_p*.py` (11 aggregate `evaluate_p*_gate` wrappers); `src/sclass/{runtime,semantics}.py` | `raw/c4_lifecycle_callgraph.txt`, `raw/c4_orphans.txt` | **Observed**: `11` aggregate `evaluate_p*_gate` wrappers unreachable from `registry.evaluate` (`63/74` individual MUST evaluators reachable); `runtime.py` and `semantics.py` have `0` `src/`/`tests/`/`tools/` importers. **Expected**: Remove or document legacy wrappers/facades. |
| **F-14** | **DEBT** | `tests/**/*.py` (`21` private imports; `211` `monkeypatch`/`mock.patch` calls) | `raw/c4_test_hygiene.txt` | **Observed**: `21` imports of `_private` symbols from `sclass.*`/`20-RUNTIME`/`10-CONFORMANCE` and `211` patch calls across `tests/`. **Expected**: Minimize private-symbol coupling and unit-under-test patching. |
| **F-15** | **DEBT** | `src/sclass/reference_impl/store.py:46-221` | `raw/c4_state_writes.txt` | **Observed**: `ReferenceSQLiteStore` subclasses `SQLiteEventStore` and executes raw SQL (`CREATE TABLE`, `INSERT`/`UPDATE store_meta`) outside frozen `20-RUNTIME/sclass_runtime_v6_0_1.py` (isolated to `reference_impl`). **Expected**: Keep isolated from production `ControlPlane`. |

---

## 2. Criterion 1 — CORRECTNESS (Printed Script Results)

| Check / Detector | Environment | Expected | Observed (Printed) | Verdict | Raw File |
|---|---|---|---|---|---|
| GitHub Actions `S-Class CI` (`48224943926`) | GitHub Linux CI | 12/12 `success` | `12/12` `completed`/`success` | **PASS** | `raw/c1_ci_jobs.txt` |
| `tools/ci_skip_detector.py 5126414f...` | Windows `gh` -> CI logs | `PASS`, `all_zero_skips=true` | `status="PASS"`, `all_zero_skips=true`, `m5_executed_total=29`, `m5_count_ok=true`, 8× Verification `3318 passed / 0 skipped / 0 failed` | **PASS** | `raw/c1_ci_skip_detector.txt` |
| Frozen 13/13 LF SHA-256 (`TRUST-ANCHORS.json`) | WSL Linux | `0` mismatches | `FROZEN_13_TOTAL=13 MISMATCHES=0` | **PASS** | `raw/c1_frozen_and_hashes.txt` |
| `20-RUNTIME/sclass_runtime_v6_0_1.py` LF SHA-256 | WSL Linux | `cf8199ca836d547b8375063335191325394feb1cf74644f981cc15febfac43c4` | `cf8199ca836d547b8375063335191325394feb1cf74644f981cc15febfac43c4` (`MATCH=True`) | **PASS** | `raw/c1_frozen_and_hashes.txt` |
| `docs/design/S-CLASS-v6.0.2-MASTER-PRODUCT-DESIGN.md` | WSL Linux | `340db97857a7716b1aac2c1b44bc60b32642e3d8074d02720c2333cea278b4ff` | `340db97857a7716b1aac2c1b44bc60b32642e3d8074d02720c2333cea278b4ff` (`MATCH=True`) | **PASS** | `raw/c1_frozen_and_hashes.txt` |
| `gate_frozen_diff`, `gate_kernel_bytes`, `baseline_hashes --check`, `gate_vuln_ledger --check` | WSL Linux | All `RC=0` / `PASS` | All `4/4` `PASS` (`RC=0`) | **PASS** | `raw/c1_frozen_and_hashes.txt` |
| `tools/omission_matrix.py` | WSL Linux | `Remaining: 0` | `Unexpected fail-opens remaining: 0`; W22 `Scenarios: 341`, `Remaining: 0`, `EXIT_CODE: 0` | **PASS** | `raw/c1_omission_matrix.txt` |
| `tools/mutate_registry.py` | WSL Linux | `195x3` killed, `0` survived | `always_satisfied: 195/195`, `always_missing: 195/195`, `swallow_exception_satisfied: 195/195` (`EXIT_CODE: 0`) | **PASS** | `raw/c1_mutate_registry.txt` |
| `tools/run_hand_mutants_r6.py` | WSL Linux | `10 killed / 4 survived` (`R6-M02/04/07/12`), `Invalid=0 InvalidBaseline=0` | `Total=14 \| Killed=10 \| Survived=4 (Block2=0, TD-19=4) \| Invalid=0 \| InvalidBaseline=0` (`R6-M02/04/07/12`) | **PASS** | `raw/c1_hand_mutants_r6.txt` |
| `tools/run_block5_mutants.py` | WSL Linux | `15/15` killed | `Total=15 \| Killed=15 \| Survived=0 \| Invalid=0 \| InvalidBaseline=0` (`EXIT_CODE: 0`) | **PASS** | `raw/c1_block5_mutants.txt` |
| `tools/audit_inert_keys.py` | WSL Linux | `normative-but-unread: 0` | `Total inert keys audited: 62`, `inert-and-correct: 62`, `normative-but-unread: 0` (`EXIT_CODE: 0`) | **PASS** | `raw/c1_inert_keys.txt` |
| `tools/scan_negative_branches.py` | WSL Linux | `Exit code: 0` | `Total branches scanned: 31 \| Mapped tests passing: 31/31 \| Exit code: 0` | **PASS** | `raw/c1_negative_branches.txt` |
| `tools/audit_negative_branches.py` | WSL Linux | `195/195`, `0` lacking | `66` gaming fixtures passed; `543` negative tests; `195 / 195` (`EXIT_CODE: 0`) | **PASS** | `raw/c1_audit_negative_branches.txt` |
| C0 provenance, EGM provenance, S3 OSS decisions, zero-digest guard | WSL Linux | All `PASS` / `0` violations | C0 `30` rows `0` fail; EGM `11/11` `PASS`; S3 `11` rows `qualified=0`; `ZERO_DIGEST_OK=True` `VIOLATIONS=[]` | **PASS** | `raw/c1_provenance_and_oss.txt` |
| `tools/ci_fixture_step.sh` | WSL Linux | `8/8` pass | `8/8` passed; Whole Master `247 MATCH, 0 MISMATCH`; 3 claims auditors mutated & passed (`EXIT_CODE: 0`) | **PASS** | `raw/c1_ci_fixture_step.txt` |
| `tools/verify_all.sh` | WSL Linux | Gates 1–7 pass | Gates 1,3,4,5,6,6b (`185` guard tests) `PASS`; Gate 2: `2920 passed, 25 failed` — all 25 **ENV** (`uv` python under `/home/runner` excluded from `bwrap` mount: `ModuleNotFoundError: No module named 'encodings'`). Linux CI job `Verification (ubuntu-24.04 - Py3.12)` (`148034211611`): `3318 passed / 0 failed`. | **ENV (CI PASS)** | `raw/c1_verify_all.txt` |
| M5 / `tests/adversarial_linux/` | WSL Linux | Zero fail/skip | Local WSL: `13 passed, 11 failed` (same `uv`-python-in-`bwrap` ENV cause). Linux CI job `M5 Delegated cgroup v2 Sandbox Qualification (Ubuntu 24.04)` (`148034211418`): `29 passed, 0 skipped, 0 failed`. | **ENV (CI PASS)** | `raw/c1_m5_adversarial_linux.txt` |
| M6 AppArmor-absent confinement | Local WSL | `BoundaryUnavailable` | **NOT RUN** locally (WSL2 has no Ubuntu 24.04 AppArmor `unprivileged_userns` restriction). Verified in CI job `M6 BoundaryUnavailable on Ubuntu 24.04 (No AppArmor Profile)` (`148034211425`) = `success` (`1 passed, 0 skipped`). | **NOT RUN (CI PASS)** | `raw/c1_ci_jobs.txt` |

---

## 3. Criterion 2 — COMPLETENESS

### 3.1 196-Row MUST Completeness Summary (`audit/PRE-B6/completeness_196.csv`)

| Block | Total MUSTs | Registry (`Y`) | Wired Producer (`Y`) | Master Happy (`Y`) | Master Gaming (`Y`) | Strict `Y/Y/Y/Y` | Exceptions |
|---|---:|---:|---:|---:|---:|---:|---|
| **Block 2** | 88 | 88 | 0 | 48 | 74 | 0 | 88 lack wired `registry.evaluate` producer (standalone evaluators / unwired modules); 40 lack Master happy fixture (`uncovered_76_payloads.py`); 14 lack Master gaming fixture |
| **Block 3** | 9 | 9 | 1 | 1 | 9 | 0 | Only `PD-F10-002` wired via `registry.py`/`adapter_registry.py`; 8 have qualification modules unwired to `registry.evaluate`; 8 lack Master happy fixture |
| **Block 4** | 8 | 8 | 8 | 8 | 8 | **8** | None (8/8 complete) |
| **Block 5** | 15 | 15 | 15 | 11 | 15 | 11 | 4 (`PD-CH3-003/007/012/018`) lack Master happy fixture (covered in `tests/block5/` + `uncovered_76_payloads.py`); 3 read hand-built `EngineeringState` (`TD-22`); `PD-CH7-013` waive blocked (`TD-23`) |
| **Block 6** | 40 | 40 | 0 | 3 | 39 | — | Deferred to Block 6 |
| **Block 7** | 12 | 12 | 0 | 1 | 12 | — | Deferred to Block 7 |
| **Block 8** | 20 | 20 | 0 | 17 | 19 | — | Deferred to Block 8 |
| **Block 9** | 2 | 2 | 0 | 2 | 2 | — | Deferred to Block 9 |
| **Block 12** | 1 | 1 | 0 | 1 | 1 | — | Deferred to Block 12 |
| **RETIRED** | 1 | 0 | 0 | 0 | 0 | — | `PD-CH4-013` (retired, flagged in CSV row 196) |
| **TOTAL** | **196** | **195** | **24** | **92** | **179** | **19 / 120** (Blocks 2–5) | Full 196-row CSV: `audit/PRE-B6/completeness_196.csv` |

### 3.2 Appendix D Methods & Chapter 7 §7.2 Error Codes (`raw/c2_appendix_d_and_errors.txt`)

| Appendix D Method | Required Fields Match | Schema Location | Handler Location | Tests | Status |
|---|---|---|---|---|---|
| `session_open` | 4/4 | `src/sclass/mcp/wire/schemas.py:20,161` | `src/sclass/mcp/wire/handlers.py:390,487` | `tests/block5/test_mcp_wire_contract.py` + `mcp_v1_conformance.jsonl` | **PRESENT** |
| `next_step` | 3/3 | `src/sclass/mcp/wire/schemas.py:21,174` | `src/sclass/mcp/wire/handlers.py:400,587` | `tests/block5/test_mcp_wire_contract.py` + `mcp_v1_conformance.jsonl` | **PRESENT** |
| `artifact_submit` | 4/4 | `src/sclass/mcp/wire/schemas.py:22,185` | `src/sclass/mcp/wire/handlers.py:408,680` | `tests/block5/test_mcp_wire_contract.py` + `mcp_v1_conformance.jsonl` | **PRESENT** |
| `patch_validate` | 4/4 | `src/sclass/mcp/wire/schemas.py:23,198` | `src/sclass/mcp/wire/handlers.py:414,729` | `tests/block5/test_mcp_wire_contract.py`, `tests/interfaces/test_mcp_server.py` | **PRESENT** |
| `failure_report` | 3/3 | `src/sclass/mcp/wire/schemas.py:24,217` | `src/sclass/mcp/wire/handlers.py:422,809` | `tests/block5/conformance/mcp_v1_conformance.jsonl` | **PRESENT** |
| `developer_question` | 3/3 | `src/sclass/mcp/wire/schemas.py:25,230` | `src/sclass/mcp/wire/handlers.py:429,891` | `tests/block5/conformance/mcp_v1_conformance.jsonl` | **PRESENT** |
| `status` | 3/3 | `src/sclass/mcp/wire/schemas.py:26,243` | `src/sclass/mcp/wire/handlers.py` + `src/sclass/mcp/__init__.py` | `tests/block5/test_mcp_wire_contract.py`, `tests/interfaces/test_mcp_server.py` | **PRESENT** |

All `10/10` Ch.7 §7.2 `WireErrorCode` values (`INVALID_REQUEST`, `UNSUPPORTED_VERSION`, `NOT_AUTHORIZED`, `STALE_BINDING`, `DUPLICATE_REQUEST`, `RESOURCE_LIMIT`, `NOT_FOUND`, `ADAPTER_UNAVAILABLE`, `BLOCKED_ON_HUMAN`, `INTERNAL_ERROR`) are defined in `src/sclass/mcp/wire/schemas.py:32-44` and emitted across `schemas.py` and `handlers.py`.

### 3.3 Roadmap `WI-0xx..WI-13x` Deliverable Map (`raw/c2_roadmap_wi_map.txt`)

| WI | Block | Status (`5126414f`) | Mapped Files / Missing Deliverables |
|---|---|---|---|
| `WI-B1` | Block 1 | **PRESENT** | `governance/{BASELINE-HASHES.txt,FROZEN-MANIFEST.sha256,TRUST-ANCHORS.json}`, `docs/KERNEL-CHANGES.md`, `B02-ACCOUNTING.md`, `delivery-evidence/test_classification_report.md` |
| `WI-001` | Block 1 | **PRESENT** | `tools/{baseline_hashes.py,run_full_suite_classified.py,replay_genesis_digest.py}`, `tests/guards/{test_kernel_enum_guard.py,test_frozen_integrity_guard.py}` |
| `WI-002` | Block 1 | **PRESENT** | `src/sclass/reference_impl/worker.py`, `tests/conformance_ext/`, `docs/KERNEL-CHANGES.md`, `src/sclass/client.py` |
| `WI-003` | Block 0/1 | **PRESENT** | `src/sclass/product/artifacts.py`, `tests/product/test_fail_open_hardened.py` |
| `WI-010` | Block 0 | **PRESENT** | `product/MUST-ALLOCATION-V3.{csv,md}`, `tools/build_allocation_v3.py` |
| `WI-011` | Block 0 | **PARTIAL** | Embedded in `product/MUST-ALLOCATION-V3.csv` & `registry_table.py`; standalone `ENGINE-NEED-MATRIX.md` **MISSING** in repo |
| `WI-012` | Block 0 | **MISSING** | Hostile roadmap review artifact not committed in repo |
| `WI-013` | Block 0 | **PRESENT** | `product/qualification/evidence/live_facts_capture.json`, `product/oss-evidence/` |
| `WI-014` | Block 0 | **PARTIAL** | `docs/design-notes/S3-OSS-DECISION-MEMO.md` present; repo-level PASS 1 `WI-014-ENGINE-DECISION-MEMO.md` **MISSING** in `S-class` repo |
| `WI-015` | Block 0 | **MISSING** | Owner decisions recorded only in external `S-CLASS-ROADMAP-FINAL.md` §9h; `OWNER-DECISIONS.md` not committed in repo |
| `WI-100` | Block 2 | **PRESENT** | `src/sclass/product/{registry.py,registry_table.py}`, `tools/{master_fixtures.py,mutate_registry.py}`, `product/MUST-RESULT-TABLE.csv` |
| `WI-101` | Block 2 | **PRESENT** | `src/sclass/product/{audit_export.py,replay.py}`, `tests/block2/` |
| `WI-102` | Block 2 | **PRESENT** | `src/sclass/product/{invalidation.py,gate_cache.py}`, `tests/block2/` |
| `WI-110` | Block 3 | **PRESENT** | `src/sclass/qualification/facts.py`, `tests/block3/` |
| `WI-111` | Block 3 | **PRESENT** | `src/sclass/qualification/sandbox_runner.py`, `tests/block3/` |
| `WI-112` | Block 3 | **PRESENT** | `src/sclass/qualification/{conformance_runner.py,f10_validation.py}`, `tests/block3/` |
| `WI-113` | Block 3 | **PRESENT** | `src/sclass/qualification/{record_generator.py,adapter_registry.py,trust_keys.py}`, `product/qualification/qualified_adapters.json` |
| `WI-120` | Block 5 | **PRESENT** | `product/C0-PROVENANCE-MAP.json`, `docs/design-notes/C0-PROVENANCE-MAP.md`, `src/sclass/guidance/{provenance.py,zero_digest_guard.py}`, `tools/verify_c0_provenance_map.py` |
| `WI-121` | Block 5 | **PRESENT** | `src/sclass/mcp/wire/{schemas,handlers,idempotency,session,producers}.py`, `src/sclass/mcp/__init__.py`, `docs/design-notes/MCP-WIRE-CONTRACT-V1.md` |
| `WI-122` | Block 5 | **PRESENT** | `src/sclass/guidance/steppack.py`, `src/sclass/product/f8_step_pack.py`, `product/golden/` |
| `WI-123` | Block 5 | **PRESENT** | `src/sclass/guidance/{developer_actions.py,producers.py}` (`IDEFallbackMatrix` inside `developer_actions.py`) |
| `WI-130` | Block 4 | **PRESENT** | `20-RUNTIME/sclass_runtime_v6_0_1.py`, `tests/adversarial_linux/`, `tests/security/test_boundary_hardening.py`, `tools/ci_skip_detector.py` |
| `WI-131` | Block 4 | **PRESENT** | `src/sclass/workers/harness.py`, `tests/workers/test_worker_harness.py`, `tests/block4/` |
| `WI-132` | Block 4 | **PRESENT** | `src/sclass/workspace/{mechanisms.py,worktrees.py,preflight.py}`, `tests/block4/test_pr4e_workspace_mechanisms.py` |
| `WI-133` | Block 4 | **PRESENT** | `src/sclass/workspace/mechanisms.py` (`ParallelWorkMergeCoordinator`, `AstRepositoryIntelligenceIndex`), `src/sclass/intelligence/world_model.py`, `src/sclass/integrations/scip_indexer.py` |
| `WI-134` | Block 4 | **PRESENT** | `src/sclass/workspace/mechanisms.py` (`AuthoritativeBudgetGate`), `src/sclass/integrations/opentelemetry_bridge.py` |
| `WI-135` | Block 4 | **PRESENT** | `src/sclass/workers/kill_matrix.py`, `tests/block4/test_pr4d_worker_lifecycle_kill_matrix.py` |

---

## 4. Criterion 3 — COHERENCE

### 4.1 Duplicate Constants, Enums, Digest Rules, Phase IDs, Schema Versions (`raw/c3_duplicate_constants.txt`)

| Category | Symbol / Pattern | Count | Locations |
|---|---|---:|---|
| Enum | `AuthorityClass` | 2 | `src/sclass/product/artifacts.py:53`, `src/sclass/product/metrics.py:40` (identical 5 members) |
| Phase IDs (`P0–P11`) | `Phase`, `ALL_PHASES_ORDERED`, `STANDARD_LIFECYCLE_PHASES` (×2), `STANDARD_PHASES`, `ALL_PHASES`, `REQUIRED_PLAYBOOK_PHASES`, `PHASE_ORDER` | 8 | `artifacts.py:38`, `steppack.py:38`, `adapter_diff_spec_anchors.py:30`, `lifecycle_p0a.py:21`, `lifecycle_p0b.py:20`, `lifecycle_p11.py:22`, `oss_qualification_playbook.py:42`, `replay.py:24` |
| Evaluator boundary | `QUALIFIED_EVALUATOR_BOUNDARY` | 36 | 33 files set `'QUALIFIED_EVALUATOR'`; `check_registry.py:24` sets `'sclass.product.check_registry'`; `gate_cache.py:19` sets `'sclass.product.gate_cache'`; `registry_adapters.py:70` sets `'sclass.product.registry_adapters'` |
| Work types | `REGISTERED_WORK_TYPES` | 2 | `src/sclass/product/lifecycle_p0a.py:39`, `src/sclass/product/lifecycle_p11.py:26` |
| Question cap | `DEFAULT_QUESTION_BATCH_CAP = 5` | 2 | `src/sclass/guidance/steppack.py:54`, `src/sclass/product/lifecycle_p11.py:31` |
| Protocol versions | `SUPPORTED_PROTOCOL_VERSIONS` (`{'1.0','v1','1.0.0'}`), `PROTOCOL_VERSION` (`'1.0'`) | 4 | `mcp/wire/schemas.py:11` & `product/wire_session_consequential_gate.py:26`; `jsonschema_adapter_v1.py:19` & `conformance_runner.py:32` |
| Digest regex / validators | `_SHA256_HEX_RE` (×2), `_SHA256_RE`, `_VALID_SHA256_RE`, `_is_digest_value`, `is_nonzero_canonical_digest`, `_is_valid_digest`, `_is_valid_sha256`, `_is_valid_sha256_hex` | 9 | `sclass_semantics_v6_0_1.py:3096`, `guidance/provenance.py:44`, `qualification/{adapter_registry,record_generator,facts,sandbox_runner}.py` |
| Canonical JSON / SHA-256 helpers | `canonical_c1`, `canonical_json_bytes`, `_canonical_json`, `canonical_json`, `compute_sha256_json`, `compute_sha256`, `_sha256_bytes` | 7 | `sclass_semantics_v6_0_1.py:450`, `mcp/wire/schemas.py:341`, `product/audit_export.py:27`, `qualification/f10_validation.py:49,53`, `verification/engine.py:67`, `workspace/mechanisms.py:55` |
| Repo root path | `REPO_ROOT` | 3 | `guidance/zero_digest_guard.py:10`, `qualification/adapter_registry.py:27`, `workers/kill_matrix.py:26` |

### 4.2 Schema Validator Caller & Test Map (`raw/c3_schema_map.txt`)

| Directory | Schema Files | Direct `src/` Callers > 0 | Direct `src/` Callers = 0 | Direct Instance Tests > 0 | Direct Instance Tests = 0 | Notes |
|---|---:|---:|---:|---:|---:|---|
| `product/schemas/` | 0 (absent) | 0 | 0 | 0 | 0 | Directory does not exist |
| `src/sclass/product/schemas/` | 48 | 14 | **34** | 10 (incl. 9 CPA payloads in `test_artifact_schemas.py` + `gate_output`/`metric_report`/`test_input_set`/`release_summary`/`spec_anchor`) | **38** (meta-schema only in `test_schema_meta_schemas_valid_draft202012`) | `SchemaRegistry` (`artifacts.py:270`) globs all 48 passively |
| `src/sclass/qualification/schemas/` | 1 (`adapter_protocol_v1.json`) | 1 (`conformance_runner.py`) | 0 | 3 (`tests/block3/*`) | 0 | Fully covered |

### 4.3 Docs vs Code & Docstring Claims (`raw/c3_docs_vs_code.txt`, `raw/c3_doc_claims_vs_symbols.txt`)

| Document | Check | Observed vs Code at `5126414f` |
|---|---|---|
| `S-CLASS-ROADMAP-FINAL.md` §1 | In repo? / Status ledger | **Not tracked in repo** (external copy dated 2026-11-22). Cited SHAs (`4e1ab92f`, `fc7a6516`, `7ba3374a`, `d790c7b4`) exist in git, but §1 ledger is stale (`WI-002` `ACTIVE`, `WI-003/010..013` `READY`, `WI-014/100` `BLOCKED`, `WI-101..135` `LATER` despite Blocks 2–5 merged). |
| `docs/KERNEL-CHANGES.md` | Table hashes & hunk line ranges | **Hashes**: `9/9` table hashes + `2/2` `BASELINE_*` vars match exact LF SHA-256. **Line ranges**: Hunks 1–3, 5–6, 9–11 drifted after Block 4 errata (`BoundaryUnavailable` cited L1371–1374 -> L67; `_assert_cgroup_v2` cited L1478–1484 -> L1785–1795; `is_provisioned` cited L1867–1908 -> L2627–2646). |
| `README.md` | Path & test-count claims | `0` missing paths; line 139 claims `252 Tests` (actual CI suite: `3,318`). |
| `PRODUCT-STRUCTURE.md` | Blueprint vs repo | `0` missing backticked paths; line 156 claims `245 Passing Tests`; directory tree omits 7 packages (`product`, `qualification`, `guidance`, `mcp`, `cli`, `diagnostics`, `reference_impl`). |
| `src/sclass/**/*.py` docstrings | Missing paths / unimplemented claims | `0` broken path refs in module docstrings; `10` normative `UNVERIFIED`/`PLACEHOLDER` policy references (fail-closed specifications, not stubbed code). |

---

## 5. Criterion 4 — COUPLING (`src/sclass`: 122 `.py` files, 36,251 LOC, 17 top-level packages)

### 5.1 Mermaid Package Coupling Diagram (Cycles Highlighted)

```mermaid
flowchart LR
  root["sclass (root: client, __init__)"]
  product["product (45 mods)"]
  qualification["qualification (11 mods)"]
  guidance["guidance (5 mods)"]
  mcp["mcp + mcp.wire (8 mods)"]
  workers["workers (3 mods)"]
  workspace["workspace (5 mods)"]
  verification["verification (7 mods)"]
  intelligence["intelligence (3 mods)"]
  cli["cli"]
  diagnostics["diagnostics"]
  reference_impl["reference_impl"]

  %% Cycle 1: guidance <-> mcp (IMPORT-TIME)
  guidance -- "1 import-time" --> mcp
  mcp -- "3 import-time" --> guidance

  %% Cycle 2: 6-package SCC
  product -- "1 import-time, 7 call-time" --> qualification
  qualification -- "4 import-time" --> product
  workers -- "1 import-time" --> workspace
  workspace -- "1 import-time" --> workers
  root -- "1 call-time" --> product
  product -- "4 import-time" --> root
  root -- "1 call-time" --> workers
  root -- "1 call-time" --> verification
  verification -- "6 import-time" --> workspace
  workspace -- "2 import-time" --> product
  workspace -- "1 import-time" --> qualification
  workers -- "1 call-time" --> product

  %% Acyclic edges
  guidance -- "9 import-time" --> product
  guidance -- "1 import-time" --> root
  mcp -- "3 import-time" --> product
  mcp -- "2 import-time" --> intelligence
  mcp -- "1 import-time" --> verification
  mcp -- "1 import-time" --> root
  cli -- "4 call-time" --> product
  cli -- "2 import-time" --> root
  diagnostics -- "2 import-time" --> root
  diagnostics -- "2 import-time" --> workspace
  root -- "1 import-time" --> reference_impl
  root -- "2 call-time" --> intelligence
  workers -- "1 import-time" --> intelligence

  style product fill:#ffdddd,stroke:#c00
  style qualification fill:#ffdddd,stroke:#c00
  style guidance fill:#ffdddd,stroke:#c00
  style mcp fill:#ffdddd,stroke:#c00
  style workers fill:#ffdddd,stroke:#c00
  style workspace fill:#ffdddd,stroke:#c00
```

### 5.2 Exact Cycle Import Lines (`raw/c4_import_graph.txt`)

| Cycle | Direction | File:Line | Timing | Exact Import Statement |
|---|---|---|---|---|
| `product <-> qualification` | `product -> qualification` | `src/sclass/product/registry.py:27` | **IMPORT-TIME** | `from sclass.qualification.trust_keys import SignatureBlock, signature_preimage_bytes, verify_ed25519_with_runtime` |
| `product <-> qualification` | `product -> qualification` | `src/sclass/product/registry.py:221` | CALL-TIME | `from sclass.qualification.adapter_registry import has_qualified_adapter_for_must` |
| `product <-> qualification` | `product -> qualification` | `src/sclass/product/adapter_diff_spec_anchors.py:78` | CALL-TIME | `from sclass.qualification.f10_validation import canonical_json` |
| `product <-> qualification` | `product -> qualification` | `src/sclass/product/adapter_qualification_contract.py:332,389,475` | CALL-TIME (×3) | `from sclass.qualification.f10_validation import verify_non_agent_approval_set / validate_resource_limits / compute_sha256_json` |
| `product <-> qualification` | `product -> qualification` | `src/sclass/product/lifecycle_p5.py:201` | CALL-TIME | `from sclass.qualification.adapter_registry import is_adapter_qualified` |
| `product <-> qualification` | `product -> qualification` | `src/sclass/product/lifecycle_p7.py:90` | CALL-TIME | `from sclass.qualification.adapter_registry import is_adapter_qualified` |
| `product <-> qualification` | `qualification -> product` | `src/sclass/qualification/adapter_registry.py:11` | **IMPORT-TIME** | `from sclass.product.adapter_qualification_contract import DECLARED_ADAPTER_CATEGORIES, EXTENSION_CATEGORIES` |
| `product <-> qualification` | `qualification -> product` | `src/sclass/qualification/conformance_runner.py:15` | **IMPORT-TIME** | `from sclass.product.adapter_qualification_contract import ADDITIONAL_PRODUCT_TESTS, DECLARED_ADAPTER_CATEGORIES, EXTENSION_CATEGORIES, FROZEN_ADAPTER_TESTS` |
| `product <-> qualification` | `qualification -> product` | `src/sclass/qualification/record_generator.py:9,14` | **IMPORT-TIME** (×2) | `from sclass.product.adapter_qualification_contract import ...`; `from sclass.product.oss_qualification_playbook import OSS_QUALIFICATION_FIELDS` |
| `guidance <-> mcp` | `guidance -> mcp` | `src/sclass/guidance/producers.py:25` | **IMPORT-TIME** | `from sclass.mcp.wire.producers import evaluate_wire_envelope_must, evaluate_wire_idempotency_must, evaluate_wire_session_bindings_must` |
| `guidance <-> mcp` | `mcp -> guidance` | `src/sclass/mcp/__init__.py:25` | **IMPORT-TIME** | `from sclass.guidance.steppack import compile_step_pack_for_mcp` |
| `guidance <-> mcp` | `mcp -> guidance` | `src/sclass/mcp/wire/handlers.py:12` | **IMPORT-TIME** | `from sclass.guidance.provenance import StateBindingProvenance, is_nonzero_canonical_digest, resolve_state_binding_provenance` |
| `guidance <-> mcp` | `mcp -> guidance` | `src/sclass/mcp/wire/session.py:8` | **IMPORT-TIME** | `from sclass.guidance.provenance import StateBindingProvenance` |
| `workers <-> workspace` | `workers -> workspace` | `src/sclass/workers/harness.py:65` | **IMPORT-TIME** | `from sclass.workspace.environment import make_minimal_environment` |
| `workers <-> workspace` | `workspace -> workers` | `src/sclass/workspace/mechanisms.py:36` | **IMPORT-TIME** | `from sclass.workers.harness import WorkerHarness` |
| `<root> <-> product` | `<root> -> product` | `src/sclass/client.py:420` | CALL-TIME | `from sclass.product.registry import ProductReleaseVerdict, release_verdict` |
| `<root> <-> product` | `product -> <root>` | `src/sclass/product/{artifacts:26,gate_evaluator:18,metrics:24,trust_model:37}.py` | **IMPORT-TIME** (×4) | `from sclass import ...` |

### 5.3 Boundary Integrity, Orphans, Call-Graph Reachability, Test Hygiene

| Check | Script Finding | Raw File |
|---|---|---|
| State writes outside reducer path | `src/sclass/client.py:251` commits `OBJECTIVE_CREATED` via private `control_plane._submit_internal(cmd)` (unsigned `SYSTEM`). `src/sclass/reference_impl/store.py:46-221` executes raw SQL on `store_meta`/`canonical_*` tables (reference subclass). `src/sclass/mcp/wire/idempotency.py:35-143` writes to separate non-authoritative `mcp_transport_idempotency` SQLite table. `diagnostics/doctor.py:66` and `qualification/trust_keys.py:167` open read-only/in-memory SQLite. | `raw/c4_state_writes.txt` |
| Authority object construction outside kernel gate | **Bypass sites**: `src/sclass/workers/kill_matrix.py:158-532` (uses `R._BOUNDARY_TEST_TOKEN`, generates Ed25519 keys, constructs `ApprovalRecord`, `AuthorizedWorkRequest`, `LeaseRecord`, invokes `b._run_from_gate(b._gate_capability, ...)`); `src/sclass/workspace/mechanisms.py:135-155` (invokes `boundary._run_from_gate(boundary._gate_capability, ...)`); `src/sclass/client.py:362` (reads `gate._gate_capability`); `src/sclass/verification/engine.py:426,475,502` (auto-generates Ed25519 key if omitted, constructs `SignedEvidencePayload` + `SignatureBlock`); `src/sclass/product/registry.py:74-123` (`RegistryAuthority` accepts caller `trusted_keys_path`). **Deserialization-only**: `qualification/f10_validation.py:179-201` (reconstructs `ApprovalSet`/`ApprovalRecord` strictly for frozen `validate_approval_set`); `diagnostics/doctor.py:90` (self-test probe). | `raw/c4_authority_construction.txt` |
| Modules with no `src/` or `tests/` importer | **5** non-`__init__` modules: `src/sclass/cli/__main__.py`, `src/sclass/diagnostics/__main__.py`, `src/sclass/mcp/__main__.py`, **`src/sclass/runtime.py`**, **`src/sclass/semantics.py`** (`0` `tools/` importers). | `raw/c4_orphans.txt` |
| `lifecycle_p*` reachability from `registry.evaluate` (call graph) | `11` `lifecycle_p*.py` files contain `74` `evaluate_*` functions. `62` are directly dispatched by `registry.py:232-233` via `importlib.import_module(row['module'])` from `REGISTRY_TABLE_ROWS` + `1` (`evaluate_pd_ch2_053_p10_kernel_release_evaluation`) is reachable in 2 hops via `registry_adapters.evaluate_pd_ch2_053` = **`63/74` REACHABLE**. **`11/74` UNREACHABLE**: the 11 aggregate wrappers (`evaluate_p0a_gate`, `evaluate_p0b_gate`, `evaluate_p11_gate`, `evaluate_p1_p4_gate`, `evaluate_p3a_gate`, `evaluate_p3b_gate`, `evaluate_p3c_p8_p10_gate`, `evaluate_p5_gate`, `evaluate_p6_gate`, `evaluate_p7_gate`, `evaluate_b4_c_gate`). | `raw/c4_lifecycle_callgraph.txt` |
| Test hygiene | `21` imports of private `_name` symbols from `sclass.*`/`20-RUNTIME`/`10-CONFORMANCE`; `211` `monkeypatch.setattr`/`mock.patch` calls across `tests/`. | `raw/c4_test_hygiene.txt` |

---

## 6. Criterion 5 — SAFETY / GAMING (30 Live Adversarial Probes, `raw/c5_adversarial_probes.txt`)

| Plane | 1. Fabricated Evidence | 2. Replayed / Stale Evidence | 3. Zero Digest | 4. Type Confusion | 5. Authority Self-Grant |
|---|---|---|---|---|---|
| **S0 Kernel** (`SClassClient`) | **REJECT** (`ProductReleaseVerdict.BLOCKED`) | **REJECT** (`DENIED`: `UNKNOWN_KEY`) | **REJECT** (`StateBindingRefusalError`) | **REJECT** (`AttributeError`) | **REJECT** (`DENIED`: `UNKNOWN_KEY`) |
| **S1 Gate** (`registry.evaluate`) | **REJECT** (`MISSING`: `ENGINE_NOT_QUALIFIED`) | **REJECT** (`PermissionError`: expired attestation) | **REJECT** (`MISSING`: missing binding) | **REJECT** (`MISSING`: strict bool check) | **ACCEPT — FINDING F-01** (`RegistryAuthority(..., trusted_keys_path=attacker_json)` -> `SATISFIED`) |
| **S2 Qualification** (`adapter_registry` / `record_generator`) | **REJECT** (`ok=False`: 16-field mismatch) | **REJECT** (`loaded={}` on tampered entry) | **REJECT** (`ValueError`: non-zero sha256 required) | **REJECT** (`ok=False`: field mismatch) | **REJECT** (`PermissionError`: `OWNER-DECISION I` empty keys) |
| **S3 Guidance** (`steppack` / `DeveloperActionService`) | **REJECT** (`MISSING_CANONICAL_STATE_BINDING`) | **REJECT** (`TRANSCRIPT_ONLY_AUTHORITY_REJECTED`) | **REJECT** (`MISSING`) | **REJECT** (`MISSING`) | **REJECT** (`NOT_AUTHORIZED`: forbidden `WORKER` kind) |
| **S4 Worker / Workspace** (`mechanisms` / `PatchAgentWorker`) | **REJECT** (`MISSING`: rejects `MODEL_REPORTED`) | **REJECT** (`MISSING`: `out_of_band_edits_detected=True`) | **REJECT** (`promoted=False`, `MISSING`) | **REJECT** (`PermissionError`: path escape) | **REJECT** (`promoted=False`, `MISSING`) |
| **S5 MCP** (`SClassMCPServer.handle_jsonrpc`) | **REJECT** (`INVALID_REQUEST`: `'CANONICAL'` invalid enum) | **REJECT** (`DUPLICATE_REQUEST`: `VERSION_CONFLICT`) | **REJECT** (`STALE_BINDING`) | **REJECT** (`INVALID_REQUEST`: extra property rejected) | **REJECT** (`NOT_AUTHORIZED`: `'approved'` cannot claim authority) |

**Extra S0 Probe**: `SClassClient.compile_and_submit_intent('unsigned intent write test', 'ws-1')` committed `OBJECTIVE_CREATED` (`pre_seq=0 -> post_seq=1`) via `_submit_internal` with `actor_signature=None` -> **F-04**.

---

## 7. Criterion 6 — DEBT RECONCILIATION (`raw/c6_debt_reconciliation.txt`)

| Item | Status | Blocking Block | File / GitHub Evidence |
|---|---|---|---|
| **TD-3** | OPEN (deferred) | Block 9 | `20-RUNTIME/sclass_runtime_v6_0_1.py:2739,2801,2827,2925` (code-path separation only, in-process signer); `docs/KERNEL-CHANGES.md:623-641` (11 scoped/weak runtime tests) |
| **TD-9** | RESOLVED (PR #58) | None (monitor) | PR #58 merged (`Block 4b`: calibrated `test_perf_event_append_and_commit_latency_contract`); green in CI `48224943926` |
| **TD-19** | OPEN (4 survivors) | Block 6 | `tools/run_hand_mutants_r6.py:368,385` — `4` survivors (`R6-M02`, `R6-M04`, `R6-M07`, `R6-M12`), `0` Block 2 survivors (`raw/c1_hand_mutants_r6.txt`) |
| **TD-22** | OPEN (gap-guarded) | Block 6 (frozen semantics erratum) | `tests/block5/test_developer_actions_and_ide.py:534-602` (`10-CONFORMANCE/sclass_semantics_v6_0_1.py:3392-3409` omits `DECISION_CREATED`/`DECISION_OUTCOME_RECORDED` in reducer) |
| **TD-23** | OPEN (gap-guarded) | Block 6 (frozen state-machine erratum) | `tests/block5/test_developer_actions_and_ide.py:610-638` (`10-CONFORMANCE/state-machines.v6.0.1.json:181-183,329` omits `WAIVED` outgoing transitions) |
| **TD-24** | OPEN (deferred) | Block 11 | `docs/design-notes/MCP-WIRE-CONTRACT-V1.md:26`; `product/qualification/evidence/mcp_sdk_conformance.json:249` (v1 tools hidden from default `tools/list` unless `expose_v1_tools=True`) |
| **TD-25** | **NOT FOUND** | UNVERIFIED | `0` hits in repo (`git grep`) and `0` hits in GitHub PRs #35–#65 (`raw/c6_debt_reconciliation.txt`) |
| **TD-26** | **NOT FOUND** | UNVERIFIED | `0` hits in repo (`git grep`) and `0` hits in GitHub PRs #35–#65 (`raw/c6_debt_reconciliation.txt`) |
| **OWNER-DECISION I** | OPEN (owner key custody) | Block 6 (before qualifying any engine) | `governance/REGISTRY-TRUSTED-KEYS.json` (`"trusted_keys": []`); `src/sclass/qualification/trust_keys.py:3`; `src/sclass/qualification/adapter_registry.py:205` |
| **item H** | OPEN (Master amendment) | Block 8 (`PD-CH9-007`) | `src/sclass/product/adapter_qualification_contract.py:78,141,157`; `product/MUST-ALLOCATION-V3.csv:137` (category 7 `security/supply-chain` rejected pending amendment) |
| **OI-047** | **NOT FOUND** | UNVERIFIED | `0` hits in repo, Master design (`OI-001..OI-046`), and GitHub PRs #35–#65 |
| **jsonschema ApprovalRecord** | OPEN (`UNVERIFIED`) | Block 6 | `product/qualification/records/jsonschema.json` (`qualification_status="UNVERIFIED"`, `reviewer_reference="UNVERIFIED"`, `reasons=["PENDING_REVIEWER_REFERENCE"]`); `qualified_adapters.json` = `{}` |
| **NEW: F-01..F-15** | DISCOVERED (not fixed) | Blocks 6 / 11 | Section 1 FINDINGS table (`F-01`..`F-05` `BLOCKS-B6`; `F-06`..`F-11` `FIX-IN-B6`; `F-12`..`F-15` `DEBT`) |

---

## 8. Package-by-Package Inventory (`raw/pkg_inventory.txt`)

| Package Group | Files | LOC | Public Classes / Funcs | External Callers / Callees | Unreferenced Public Funcs | Markers (`TODO`/`UNVERIFIED`) | Exercising Test Files |
|---|---:|---:|---:|---:|---:|---|---:|
| **1. Kernel (`10-CONFORMANCE`, `20-RUNTIME`) + `reference_impl`** | 15 | 13,370 | 307 / 208 | 1 / 2 | 0 | `UNVERIFIED: 1` | 113 |
| **2. `src/sclass/product`** | 45 | 19,721 | 90 / 288 | 12 / 5 | 4 (`create_draft202012_format_checker`, `verify_and_load_bundle_dict`, `infer_node_kind_from_id`, `query_check_record_source`) | `UNVERIFIED: 22`, `TODO: 1` | 85 |
| **3. `src/sclass/qualification`** | 11 | 3,369 | 11 / 31 | 3 / 4 | 0 | `UNVERIFIED: 24` | 12 |
| **4. `verification` + `workspace` + `workers`** | 15 | 4,768 | 29 / 27 | 3 / 7 | 2 (`compute_manifest_digest`, `compute_paths_digest`) | `0` | 14 |
| **5. `guidance` + `mcp` + `intelligence`** | 16 | 5,172 | 31 / 37 | 2 / 9 | 0 | `UNVERIFIED: 2` | 9 |
| **6. `cli` + `client` + `integrations` + `plugins` + `diagnostics` + `adapters`/`config`/`security`/root** | 25 | 1,754 | 23 / 11 | 6 / 12 | 9 (`cli.cmd_*` 8 subcommand handlers + `redact_telemetry_payload`) | `0` | 133 |

---

## 9. Modules Block 6 Must Wire First (Ordered by Dependency & Risk)

| Priority | Module(s) | Why Block 6 Must Wire / Fix First |
|---:|---|---|
| 1 | `src/sclass/product/registry.py` (`RegistryAuthority`) & `governance/REGISTRY-TRUSTED-KEYS.json` | Close **F-01** (`trusted_keys_path` self-grant bypass) and resolve **OWNER-DECISION I** + `jsonschema` ApprovalRecord so `needs_engine=True` gates (11 MUSTs, incl. `PD-CH2-034/036/039/042/047`) can execute legally. |
| 2 | `10-CONFORMANCE/sclass_semantics_v6_0_1.py` & `10-CONFORMANCE/state-machines.v6.0.1.json` (CL-authorized errata) | Resolve **TD-22** (`DECISION_CREATED`/`DECISION_OUTCOME_RECORDED` reducer omission) and **TD-23** (`ObligationStatus` `WAIVED` transition omission) so P0–P11 decisions and waivers round-trip through canonical state. |
| 3 | `src/sclass/client.py`, `src/sclass/workspace/mechanisms.py`, `src/sclass/workers/kill_matrix.py`, `src/sclass/verification/engine.py` | Close **F-02, F-03, F-04, F-05, F-06**: remove `_gate_capability` / `_BOUNDARY_TEST_TOKEN` / `_submit_internal` bypasses and ephemeral Ed25519 key generation before wiring real P5–P7 workers and verifiers. |
| 4 | `src/sclass/product/lifecycle_p{0a,0b,1_p4,3a,3b,3c_p8_p10,5,6,7,11}.py`, `lifecycle_phase_admission.py` | Wire real canonical producers for all 40 Block 6 MUSTs (W1–W6) + Block 2 cross-phase MUSTs feeding `registry.evaluate()`, and retire or route the 11 unused aggregate `evaluate_p*_gate` wrappers. |
| 5 | `src/sclass/product/artifacts.py` + `src/sclass/product/schemas/*.json` | Bind the 34 uncalled Appendix A schemas (`ChangeSurfaceAnalysis`, `Plan`, `WorkGraphRecord`, `RedRunRecord`, `VerificationEvidenceSet`, `ReviewRecord`, `DeliveryRecord`, etc.) to phase artifact producers and instance-validation tests (**F-11**). |
| 6 | `src/sclass/product/{performance_claims,lifecycle_phase_admission,wire_session_consequential_gate}.py` + cycle modules | Kill the 4 **TD-19** hand-mutant survivors (`R6-M02`, `R6-M04`, `R6-M07`, `R6-M12`) and break the `guidance <-> mcp` and `product <-> qualification` / `workers <-> workspace` import cycles (**F-07, F-08, F-10**). |
