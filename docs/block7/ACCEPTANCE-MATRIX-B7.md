# Block 7 Acceptance Matrix (`docs/block7/ACCEPTANCE-MATRIX-B7.md`, L30, SD-7)

Regenerated after Block 7 Fix Order 1 (2026-12-30). Every `PASS` cites the verifying test id AND a failing-before negative probe (either `cl_b7_probes.py` P1..P10 or a dedicated negative test). No word of closure is used (L31).

## 1. The 12 Block 7 MUSTs (WI-300..302)

| MUST | WI | Evaluator | Producer (`knowledge_gates.py`) | Real Input Source | Negative Probe (Fails Before Fix) | Status |
|---|---|---|---|---|---|---|
| `PD-CH3-006` | WI-302 | `lifecycle_phase_admission:evaluate_pd_ch3_006_external_tool_candidate_trust` | `produce_pd_ch3_006_external_tool_candidate_trust` | `packs/egm-review/PROVENANCE.json` (no hardcoded commit pin, SD-5) + qualification registry | `test_7d_real_path.py::test_7d_external_tool_trust_ch3_t6` | `PRODUCER_WIRED` |
| `PD-CH6-003` | WI-300 | `oss_qualification_playbook:evaluate_pd_ch6_003_pack_activation` | `produce_pd_ch6_003_pack_activation` | `<workspace>/.sclass/knowledge/decisions.jsonl` (real hash-chained log) + qualification record | `cl_b7_probes.py` P10 (activate refused `rc=7`, no `DECISION_RECORDED`) | `PRODUCER_WIRED` |
| `PD-CH6-006` | WI-301 | `oss_qualification_playbook:evaluate_pd_ch6_006_playbook_content` | `produce_pd_ch6_006_playbook_content` | `<pack>/content/checks.json` via `_try_load_checks_document` + `adapter_registry` | `test_7c_real_path.py::test_7c_sd3_and_sd4_verify_and_checks_robustness` | `PRODUCER_WIRED` |
| `PD-CH6-007` | WI-300 | `knowledge_package_quarantine:evaluate_pd_ch6_007_package_metadata` | `produce_pd_ch6_007_package_metadata` | `<pack>/pack.json`, `content_digest`, `evidence_digest`, `TRUSTED-PUBLISHERS.json`, `LICENSE-POLICY.json` | `cl_b7_probes.py` P1 (`007=MISSING q=True` after LICENSE swap) | `PRODUCER_WIRED` |
| `PD-CH6-008` | WI-300 | `knowledge_package_quarantine:evaluate_pd_ch6_008_precedence_and_conflicts` | `produce_pd_ch6_008_precedence_and_conflicts` | `<pack>/pack.json` + `<workspace>/.sclass/overlays/*` | `test_7b_real_path.py::test_7b_resolve_precedence_and_lower_tier_removal` | `PRODUCER_WIRED` |
| `PD-CH6-009` | WI-300 | `knowledge_package_quarantine:evaluate_pd_ch6_009_lifecycle_projection` | `produce_pd_ch6_009_lifecycle_projection` | AST self-scan of `src/sclass/knowledge/projection.py` + sample inputs (limit: `DEBT-32`) | `test_7b_real_path.py::test_7b_projection_purity_and_order_independence` | `PRODUCER_WIRED` (limit `DEBT-32`) |
| `PD-CH6-010` | WI-300 | `knowledge_package_quarantine:evaluate_pd_ch6_010_quarantine_conditions` | `produce_pd_ch6_010_quarantine_conditions` | manifest + `content_digest` + `evidence_digest` + trust + `CHECK_REGISTRY` + F4 floors + `sclass.version` | `cl_b7_probes.py` P1/P2/P3/P4 (`q=True`) | `PRODUCER_WIRED` |
| `PD-CH6-011` | WI-300 | `knowledge_package_quarantine:evaluate_pd_ch6_011_license_provenance_verification` | `produce_pd_ch6_011_license_provenance_verification` | `<pack>/LICENSE`, `<pack>/provenance/*.json` byte-hashed against real pack files + `LICENSE-POLICY.json` | `cl_b7_probes.py` P2/P3 (`011=MISSING q=True`) | `PRODUCER_WIRED` |
| `PD-CH6-012` | WI-300 | `knowledge_package_quarantine:evaluate_pd_ch6_012_steppack_digest_pinning` | `produce_pd_ch6_012_steppack_digest_pinning` | `guidance/steppack.py` compiled digests + `verify_and_resolve_pack()` reading disk & `decisions.jsonl` | `cl_b7_probes.py` P6/P7/P9 + `test_7e_real_path.py::test_7e_mcp_blocks_invalid_pack_and_mid_session_log_revocation` | `PRODUCER_WIRED` |
| `PD-CH6-013` | WI-301 | `oss_qualification_playbook:evaluate_pd_ch6_013_stack_pack_adapters` | `produce_pd_ch6_013_stack_pack_adapters` | `<pack>/content/checks.json` + `src/sclass/qualification/adapters/` + `qualified_adapters.json` | `test_7c_real_path.py::test_7c_fail_before_playbook_and_stack_pack_negatives` | `PRODUCER_WIRED` |
| `PD-CH6-014` | WI-300 | `oss_qualification_playbook:evaluate_pd_ch6_014_oss_qualification_record` | `produce_pd_ch6_014_oss_qualification_record` | pack manifest/provenance/lint records (16-field envelope; no owner grants) | `test_7b_real_path.py::test_7b_qualification_record_16_fields` | `PRODUCER_WIRED` |
| `PD-CH7-015` | WI-302 | `notification_skill_normalization:evaluate_pd_ch7_015_external_skill_normalization` | `produce_pd_ch7_015_external_skill_normalization` | normalized process-source input vs `CHECK_REGISTRY` & forbidden lifecycle constructs | `test_7d_real_path.py::test_7d_normalize_ch7_t22_and_t23_real_registry` | `PRODUCER_WIRED` |

## 2. Exit Criteria (E1..E7) & Fix Order 1 Checks (SD-1..SD-5)

| Criterion | Test ID | Failing-Before Probe | Status |
|---|---|---|---|
| E1 CLI `sclass pack list/verify/resolve/activate/revoke` | `tests/block7/test_7e_real_path.py::test_7e_cli_pack_subprocesses_distinct_exit_codes` | `cl_b7_probes.py` P8 (`revoke` persists & flips `pack list`), P10 (`activate` refuses `rc=7`) | `PASS` |
| E2 Shared T0 + MCP `session_open`/`next_step` verify & pin | `tests/block7/test_7e_real_path.py::test_7e_mcp_blocks_invalid_pack_and_mid_session_log_revocation` | `cl_b7_probes.py` P5 (`UNSIGNED_CANDIDATE`), P6 (`INVALID`), P7 (`INVALID`), P9 (`revoked=True`) | `PASS` |
| E3 12 MUSTs wired, V6 allocation 172/24 | `tests/block7/test_7e_real_path.py::test_7e_t0_rehearsal_and_knowledge_export_replay` + `audit_block7.py` | `cl_b7_probes.py` P1..P4 (`007`/`011`/`q=True`) | `PASS` |
| E4 Projection pure; no pack state machine/EventType; PD-CH2-055 | `tests/block7/test_7b_real_path.py::test_7b_projection_purity_and_order_independence` | Self-scan limit explicitly recorded as `DEBT-32` (not repo-wide proof) | `PASS` (limit `DEBT-32`) |
| E5 Audit export `knowledge` + `decision_log`; live == replay_1 == replay_2 | `tests/block7/test_7e_real_path.py::test_7e_t0_rehearsal_and_knowledge_export_replay` | `test_7e_real_path.py` verifies `knowledge` section & `decision_log` chain | `PASS` |
| E6 `egm-review` provenance/licence; `MANIFEST.json` byte-identical | `tests/block7/test_7d_real_path.py::test_7d_egm_review_provenance_and_manifest_unchanged` | `tools/verify_egm_provenance.py` (`78494c0c...`) | `PASS` |
| E7 Final verifiers, 3-seed verify (`--timeout 600`), CI green on stack | `tools/b7_verify.py`, `tools/closure/audit_block7.py`, `mutation_sweep.py --verify-results --timeout 600` | `b7_verify.py --mode final` PASS; `cl_b7_probes_v4.py` `PROBE_FAILS 0` | `PASS` |
| **SD-1 Evidence binding (`evidence_digest` + byte-hashed provenance)** | `tests/block7/test_7b_real_path.py::test_7b_sd1_evidence_digest_and_provenance_byte_checks` | `cl_b7_probes.py` P1 (`007=MISSING q=True`), P2/P3 (`011=MISSING q=True`), P4 (`q=True`) | `PASS` |
| **SD-2 Decision log (`decisions.py`, hash chain, fail-closed)** | `tests/block7/test_7b_real_path.py::test_7b_sd2_decision_log_hash_chain_and_fail_closed` | `cl_b7_probes.py` P8 (`pack list` reflects `REVOKED`), P9 (`revoked=True`), P10 (`rc=7`) | `PASS` |
| **SD-3 Resolver verification (`verify_and_resolve_pack`)** | `tests/block7/test_7c_real_path.py::test_7c_sd3_and_sd4_verify_and_checks_robustness` | `cl_b7_probes.py` P5 (`UNSIGNED_CANDIDATE`), P6 (`INVALID`), P7 (`INVALID`) | `PASS` |
| **SD-4 `checks.json` robustness (no crash aborting 12 gates)** | `tests/block7/test_7c_real_path.py::test_7c_sd3_and_sd4_verify_and_checks_robustness` | Missing/malformed/wrong-type/>2 MiB/>10k-ref `checks.json` returns `valid=False`, never raises | `PASS` |
| **SD-5 In-flight revocation via real log** | `tests/block7/test_7e_real_path.py::test_7e_mcp_blocks_invalid_pack_and_mid_session_log_revocation` | Mid-session append to `decisions.jsonl` -> next `next_step` returns `BLOCKED`/`PACK_REVOKED` | `PASS` |
| **SD-9 Decision log sticky `REVOKE`, 3-digest `ACTIVATE`, untrusted `EXPLICIT_PIN`, `DEBT-33` anchor** | `tests/block7/test_7e_real_path.py::test_7e_sd9_sticky_revoke_explicit_pin_untrusted_and_truncation_anchor` | `cl_b7_probes_v2.py` P11 (`revoked=True`), P12 (`trusted=False`), P13 (`INVALID`/`REVOKED`) | `PASS` |
| **SD-10 Real T0 MCP envelopes & strict `_is_mcp_batch_ok` (CL Option A)** | `tests/block7/test_fo3_real_path.py::test_sd10_envelope_protocol_and_strict_batch_validation` + `test_sd10_populated_t0_mcp_all_ok_and_session_resource_pack_state` | `cl_b7_probes_v3.py` Q1a..Q1c (`PROBE_FAILS 0`); negative `INVALID_REQUEST`/error rejection | `PASS` |
| **SD-11 `pinnable_digests` gating (Master 6.3, B7-R17)** | `tests/block7/test_fo3_real_path.py::test_sd11_pinnable_digests_all_statuses_and_type_guards` | `cl_b7_probes_v3.py` Q2a (`()`), Q2b (`run.py` consumer), Q5 (`knowledge_gates.py`) | `PASS` |
| **SD-12 Migration projection & revocation invalidation (Master 6.6)** | `tests/block7/test_fo3_real_path.py::test_sd12_migration_projection_revocation_and_cli_readback` | `cl_b7_probes_v3.py` Q3a..Q3d + `sclass pack migrate` dry-run/`--confirm` read-back in `pack list` | `PASS` |
| **SD-13 Provenance `transformation_digest` & `third_party_material` (Master 6.5)** | `tests/block7/test_fo3_real_path.py::test_sd13_transformation_digest_and_third_party_material_quarantine` | `cl_b7_probes_v3.py` Q4a..Q4d + tampered content mismatch + disallowed SPDX `QUARANTINED` | `PASS` |
| **FO4 A1–A3 Playbook P0..P11 split, strict normalize, resolve `known_check_ids` & pack floors** | `tests/block7/test_fo4_real_path.py::test_fo4_a1_*`, `test_fo4_a2_*`, `test_fo4_a3_*` | `cl_b7_probes_v4.py` R1a–d, R2a, R3 (`PROBE_FAILS 0`) | `PASS` |
| **FO4 A4–A5 MCP blocks `QUARANTINED` & stale pin; unsigned lint defect -> `QUARANTINED`** | `tests/block7/test_fo4_real_path.py::test_fo4_a4_a5_mcp_blocks_quarantined_and_stale_pin_and_unsigned_lint_quarantines` | `cl_b7_probes_v4.py` R4 + populated-DB stale pin refusal | `PASS` |
| **FO4 A6 Strict CLI approval scope binding & path-traversal refusal (CL Option A)** | `tests/block7/test_fo4_real_path.py::test_fo4_a6_cli_scope_replay_and_path_traversal_refused` | Reissued `cl_b7_probes_v2.py` P8/P9/P10/P11 + revoke-for-activate/pack/digest replay tests (`rc=6`) | `PASS` |
| **FO4 A7–A8 `audit export` round-trip (`DEBT-18` `PARTIAL`), single `workspace_root`, replay raises** | `tests/block7/test_fo4_real_path.py::test_fo4_a7_audit_export_roundtrip_preserves_knowledge_and_sources` | `test_b7_run_survivor_kills.py::test_run_replay_store_copy_error_prefix` (`RuntimeError`) | `PASS` |
| **FO4 B1–B6 Verified audit findings fixed (B7 report-only)** | `tests/block7/test_fo4_real_path.py::test_fo4_b_group_regressions` | Before/after repro table (B1..B6 all reproduced & flipped) | `PASS` |

## 3. Master Clauses (6.1..6.8, 7.8, App A/B/C) & Known Limits

- 6.1 Objects/manifest: `knowledge/manifest.py`, `knowledge_pack_manifest_v1_ext.json` (includes `evidence_digest`, Appendix A schema untouched), `MASTER-ERRATUM-R35.md`. Production signing `BLOCKED_ON_OWNER` (`OWNER-DECISION I`).
- 6.2 Detection/resolution: `knowledge/resolve.py` + `knowledge/verify.py`.
- 6.3 Lifecycle projection: `knowledge/projection.py` + `knowledge/decisions.py`. **Known limit (`DEBT-32`, Block 8):** `verify_projection_purity` is a self-scan of `projection.py` plus a fixed sample; it proves `projection.py` has no `transition` method, not that nothing else in the repo holds pack state.
- 6.4 Lint: `knowledge/lint.py` (quarantines `content_digest_mismatch` and `evidence_digest_mismatch`).
- 6.5 Provenance/licence: `knowledge/provenance.py`, `LICENSE-POLICY.json` (exact byte-hash check + full `content/` coverage + symlink rejection).
- 6.6 Pinning/rollback: `guidance/steppack.py`, `compute_compiler_digest`, `PD-CH2-055`.
- 6.7 v1 Python content: `packs/python-backend/` (unsigned `CANDIDATE`, B7-R12; `property` & `mutation-calibration` in `blocked_checks`; `evidence_digest` computed by `tools/b7_build_pack.py`).
- 6.8 Qualification record: `knowledge/qualification.py` (16-field envelope; no owner `ApprovalRecord`s).
- 7.8 Skill-source ownership: `knowledge/normalize.py`, `PD-CH7-015`.
- App A/B/C: Appendix A schema file byte-identical; Appendix B mapped in `packs/python-backend/content/checks.json`; Appendix C manifest example conformed.
- Closed in Fix Order 3: `DEBT-34` (T0-MCP envelope gap). Partial: `DEBT-18` (FO4 A7 round-trip added). Open items: `DEBT-31` (`f10_validation.py` placeholder helper, Block 8/9), `DEBT-32` (`verify_projection_purity` self-scan limit, Block 8), `DEBT-33` (decision log is hash-chained, not signed; mitigated by printing `head_digest` and `record_count` in `audit export` and `pack list`, Block 8), `OWNER-DECISION I` (production signing key custody).
- Mutation sweep scope limit (CL ruling): `src/sclass/cli/__init__.py`, `src/sclass/mcp/__init__.py`, `src/sclass/intelligence/compiler.py`, `src/sclass/product/audit_export.py`, `src/sclass/product/registry_table.py`, and `src/sclass/knowledge/__init__.py` are outside `mutation_sweep.py`'s C3 scope (`EXCLUDED_PRODUCT_FILES` / subpackage rules); their Block 7 behaviour is covered by subprocess/real-server probes and Block 7 real-path tests.

## 4. Coupling Map (One Owner Per Concept)

| Concept | Owner | Consumers |
|---|---|---|
| pack manifest parse + schema | `src/sclass/knowledge/manifest.py` | cli pack, lifecycle run, mcp server, audit export, `verify.py` |
| content + evidence digest | `src/sclass/knowledge/digest.py` | manifest, trust, steppack pin, export, `b7_build_pack.py` |
| signature/trust | `src/sclass/knowledge/trust.py` (reuses `qualification/trust_keys.py`) | lint, verify, cli pack verify, knowledge_gates |
| provenance/licence | `src/sclass/knowledge/provenance.py` | lint, verify, PD-CH6-011, export |
| lint | `src/sclass/knowledge/lint.py` | verify, cli pack verify, knowledge_gates |
| verification + resolution verdict | `src/sclass/knowledge/verify.py` | cli pack list/verify, MCP default resolver, knowledge_gates |
| decision log (ACTIVATE/REVOKE) | `src/sclass/knowledge/decisions.py` | cli pack activate/revoke, verify, knowledge_gates, T0 flow, audit export |
| precedence/resolution | `src/sclass/knowledge/resolve.py` | cli pack resolve, PD-CH6-008 |
| lifecycle label | `src/sclass/knowledge/projection.py` | verify, cli pack list/verify, PD-CH6-009 |
| pinnable digests | `src/sclass/knowledge/pinning.py` | `run.py`, `knowledge_gates.py` (`PD-CH6-012`) |
| pack migration & revocation invalidation | `src/sclass/knowledge/migration.py` | `cli pack migrate`, `knowledge_gates.py` (`PD-CH6-013`, `PD-CH6-014`) |
| qualification record | `src/sclass/knowledge/qualification.py` | cli pack activate, PD-CH6-003, PD-CH6-014 |
| pinned digests in StepPack | `src/sclass/guidance/steppack.py` | PD-CH6-012, `steppacks_b6.py`, MCP handlers |
| work-type mapping | `src/sclass/knowledge/work_types.py` | `manifest.py`, `t0_plan.py` |
| normalization / advisory egm | `src/sclass/knowledge/normalize.py` | `run.py:_verify_egm_manifest`, PD-CH7-015, PD-CH3-006 |
