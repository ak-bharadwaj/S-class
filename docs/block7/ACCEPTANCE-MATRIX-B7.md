# Block 7 Acceptance Matrix (`docs/block7/ACCEPTANCE-MATRIX-B7.md`, L30)

## 1. The 12 Block 7 MUSTs (WI-300..302)

| MUST | WI | Evaluator | Producer (`knowledge_gates.py`) | Derivation Source | Status |
|---|---|---|---|---|---|
| `PD-CH3-006` | WI-302 | `lifecycle_phase_admission:evaluate_pd_ch3_006_external_tool_candidate_trust` | `produce_pd_ch3_006_external_tool_candidate_trust` | `knowledge.normalize:derive_external_tool_trust` | `PRODUCER_WIRED` |
| `PD-CH6-003` | WI-300 | `oss_qualification_playbook:evaluate_pd_ch6_003_pack_activation` | `produce_pd_ch6_003_pack_activation` | `knowledge.qualification:derive_activation_facts` | `PRODUCER_WIRED` |
| `PD-CH6-006` | WI-301 | `oss_qualification_playbook:evaluate_pd_ch6_006_playbook_content` | `produce_pd_ch6_006_playbook_content` | `knowledge.playbook:verify_playbook_content` | `PRODUCER_WIRED` |
| `PD-CH6-007` | WI-300 | `knowledge_package_quarantine:evaluate_pd_ch6_007_package_metadata` | `produce_pd_ch6_007_package_metadata` | `knowledge.manifest` + `trust` + `provenance` | `PRODUCER_WIRED` |
| `PD-CH6-008` | WI-300 | `knowledge_package_quarantine:evaluate_pd_ch6_008_precedence_and_conflicts` | `produce_pd_ch6_008_precedence_and_conflicts` | `knowledge.resolve:resolve_knowledge_packs` | `PRODUCER_WIRED` |
| `PD-CH6-009` | WI-300 | `knowledge_package_quarantine:evaluate_pd_ch6_009_lifecycle_projection` | `produce_pd_ch6_009_lifecycle_projection` | `knowledge.projection:verify_projection_purity` | `PRODUCER_WIRED` |
| `PD-CH6-010` | WI-300 | `knowledge_package_quarantine:evaluate_pd_ch6_010_quarantine_conditions` | `produce_pd_ch6_010_quarantine_conditions` | `knowledge.lint:lint_knowledge_pack` | `PRODUCER_WIRED` |
| `PD-CH6-011` | WI-300 | `knowledge_package_quarantine:evaluate_pd_ch6_011_license_provenance_verification` | `produce_pd_ch6_011_license_provenance_verification` | `knowledge.provenance:verify_pack_provenance_and_license` | `PRODUCER_WIRED` |
| `PD-CH6-012` | WI-300 | `knowledge_package_quarantine:evaluate_pd_ch6_012_steppack_digest_pinning` | `produce_pd_ch6_012_steppack_digest_pinning` | `guidance.steppack:CompiledStepPackResult` | `PRODUCER_WIRED` |
| `PD-CH6-013` | WI-301 | `oss_qualification_playbook:evaluate_pd_ch6_013_stack_pack_adapters` | `produce_pd_ch6_013_stack_pack_adapters` | `knowledge.playbook:verify_stack_pack_adapters` | `PRODUCER_WIRED` |
| `PD-CH6-014` | WI-300 | `oss_qualification_playbook:evaluate_pd_ch6_014_oss_qualification_record` | `produce_pd_ch6_014_oss_qualification_record` | `knowledge.qualification:build_pack_qualification_record` | `PRODUCER_WIRED` |
| `PD-CH7-015` | WI-302 | `notification_skill_normalization:evaluate_pd_ch7_015_external_skill_normalization` | `produce_pd_ch7_015_external_skill_normalization` | `knowledge.normalize:normalize_process_source` | `PRODUCER_WIRED` |

## 2. Exit Criteria (E1..E7)

| Criterion | Evidence | Status |
|---|---|---|
| E1 | `sclass pack list/verify/resolve/activate/revoke` subprocess tests in `tests/block7/test_7e_real_path.py` (distinct exit codes 0..6 & reason codes) | `PASS` |
| E2 | `run_t0_product_flow` pins `python-backend` digests into StepPacks + `compiler_digest`; MCP `session_open`/`next_step` uses per-request resolver | `PASS` |
| E3 | 12 MUSTs wired via `src/sclass/lifecycle/knowledge_gates.py`; `product/MUST-ALLOCATION-V6.csv` `wired=172 deferred=24` | `PASS` |
| E4 | `knowledge/projection.py` pure function; AST-checked zero state machine/EventType; revocation invalidation via PD-CH2-055 tested in `test_7b_real_path.py` | `PASS` |
| E5 | `audit_export.py` `knowledge` section; `live == replay_1 == replay_2`; `open_bundle_readonly` & `rerun_bundle_gates` reproduce pack gates | `PASS` |
| E6 | `packs/egm-review/PROVENANCE.json` + `docs/block7/EGM-REVIEW-LICENCE-RECORD.md`; `MANIFEST.json` byte-identical `78494c0c...`; UNQUALIFIED L1 advisory | `PASS` |
| E7 | `tools/b7_verify.py --mode final` PASS, `tools/closure/audit_block7.py` ok, `DEFINITION-CONFORMANCE-12.csv` generated, CI 11/11 pending final verification | `PENDING_FINAL_CI` |

## 3. Master Clauses (6.1..6.8, 7.8, App A/B/C) & Open Items

- 6.1 Objects/manifest: Implemented (`knowledge/manifest.py`, `knowledge_pack_manifest_v1_ext.json`, `MASTER-ERRATUM-R35.md`). Production signing `BLOCKED_ON_OWNER` (`OWNER-DECISION I`).
- 6.2 Detection/resolution: Implemented (`knowledge/resolve.py`).
- 6.3 Lifecycle projection: Implemented (`knowledge/projection.py`).
- 6.4 Lint: Implemented (`knowledge/lint.py`).
- 6.5 Provenance/licence: Implemented (`knowledge/provenance.py`, `LICENSE-POLICY.json`).
- 6.6 Pinning/rollback: Implemented (`guidance/steppack.py`, `compute_compiler_digest`, `PD-CH2-055`).
- 6.7 v1 Python content: Implemented (`packs/python-backend/`, unsigned `CANDIDATE` per B7-R12; `property` & `mutation-calibration` in `blocked_checks`).
- 6.8 Qualification record: Implemented (`knowledge/qualification.py`, 16-field envelope; no owner `ApprovalRecord`s).
- 7.8 Skill-source ownership: Implemented (`knowledge/normalize.py`, `PD-CH7-015`).
- App A/B/C: Appendix A schema file byte-identical; Appendix B mapped in `packs/python-backend/content/checks.json`; Appendix C manifest example conformed.
- Open STOP-DEFECT count: `0`.

## 4. Coupling Map (One Owner Per Concept)

| Concept | Owner | Consumers |
|---|---|---|
| pack manifest parse + schema | `src/sclass/knowledge/manifest.py` | cli pack, lifecycle run, mcp server, audit export |
| content digest | `src/sclass/knowledge/digest.py` | manifest, trust, steppack pin, export |
| signature/trust | `src/sclass/knowledge/trust.py` (reuses `qualification/trust_keys.py`) | lint, cli pack verify, knowledge_gates |
| provenance/licence | `src/sclass/knowledge/provenance.py` | lint, PD-CH6-011, export |
| lint | `src/sclass/knowledge/lint.py` | cli pack verify, knowledge_gates |
| precedence/resolution | `src/sclass/knowledge/resolve.py` | cli pack resolve, PD-CH6-008 |
| lifecycle label | `src/sclass/knowledge/projection.py` | cli pack list/verify, PD-CH6-009 |
| qualification record | `src/sclass/knowledge/qualification.py` | PD-CH6-003, PD-CH6-014 |
| pinned digests in StepPack | `src/sclass/guidance/steppack.py` | PD-CH6-012, `steppacks_b6.py` |
| work-type mapping | `src/sclass/knowledge/work_types.py` | `manifest.py`, `t0_plan.py` |
| normalization / advisory egm | `src/sclass/knowledge/normalize.py` | `run.py:_verify_egm_manifest`, PD-CH7-015, PD-CH3-006 |
| 12 MUST producers | `src/sclass/lifecycle/knowledge_gates.py` | `run.py`, export, replay |
