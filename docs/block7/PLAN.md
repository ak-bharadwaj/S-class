# Block 7 Plan — Knowledge Plane as Part of the One S-Class Product (WI-300..302, with Block 6 hardening)

Status: **PLAN CHECKPOINT (Task 0.9)** — awaiting CL `PLAN OK` before any `src/` or `tests/` edits.
No builder merges. No branch deletions. No frozen kernel edits.

---

## 1. Base Verification Snapshot (Tasks 0.1–0.7)

- Repo: `https://github.com/ak-bharadwaj/S-class.git` (clean clone `/home/runner/sclass-block7`, WSL Ubuntu Linux/LF, Python 3.12.16, `/usr/bin/bwrap`)
- Branch: `integration-r30-b1`
- Base SHA: `a5cee98fb027456a4860805dbdb94cb8b88dec45`
- Base Tree: `3c28d8f0e6c43016678dda4c5ae126811542a87b`
- CI check-runs at base: 11/11 `completed / success`
- Bundle hash check (`BLOCK7-BRIEF-BUNDLE.zip`): 10/10 matched Part 3 (`mismatches=0`)
- Tool copies installed (unchanged from bundle):
  - `tools/b7_verify.py` (28317 bytes, `chmod +x`)
  - `tools/b7_frozen_hashes.txt` (1463 bytes)
  - `tools/b7_musts_grounding.csv` (3978 bytes)
- `tools/b7_verify.py --base a5cee98fb027456a4860805dbdb94cb8b88dec45 --mode base`: `B7_VERIFY_RESULT PASS`
  - `V1_FROZEN_HASHES mismatches=0 []`
  - `V4_ALLOCATION file=product/MUST-ALLOCATION-V5.csv rows=196 wired=160 deferred=36 block7_12_unwired=12`
  - `V8_MUST_TESTS tests_block7_present=False musts_without_test_reference=12`
  - `V13_PACK_FACTS_DERIVED knowledge_pkg_present=False count=0`
- Part 2 baseline detectors (Linux/LF):
  - `cross_must_scan.py`: `pairs=37830 ACCEPT=0`
  - `public_gaming_scan.py`: `MUSTs=195 probes=517 rejected=517 exempt=0 unexpected_SATISFIED=0`
  - `fixture_parity_scan.py`: `master_fixtures_total=279 covered=278 matched=278 exempt=1 unexplained=0 weak_compare=0 mismatches=0`
  - `zero_digest_substitution_scan.py`: `SHAPE=48/48`, `UNION=101/101`, `ZERO_IN_LIST=16/16`, `TYPE_CONFUSED=480/480`, `EMPTY_OR_NONE_ACCEPTED=4 UNJUSTIFIED=0`
  - `tools/closure/run_all.py`: 7/7 `'ok': True`
  - `tools/closure/audit_block6.py`: `'ok': True, 'v5_wired': 160, 'v5_deferred': 36, 'check_registry_count': 72`
  - `tools/replay_genesis_digest.py`: `sha256:41441988483b72e847838d077c635482396b0db35184ebb2cdf655a2759da674` (genesis `sha256:cb417280b6d7fa6c7ab1224f0c5d52ef63b2fd906fd0b1ac59edf22e6603afef`)
  - `CHECK_REGISTRY` unique records: `72` (dict has `144` keys: indexed by both `check_id` and `check_name`)
  - `product/qualification/qualified_adapters.json`: `adapters == {}`
  - `governance/REGISTRY-TRUSTED-KEYS.json`: `trusted_keys == []`
  - `packs/egm-review/MANIFEST.json` SHA-256: `78494c0c5d7a2071b2de7c1d124eb4322e6f8d1d22d5d6dfc606c77cdbff6c91`
- Task 0.6 (`product/MUST-ALLOCATION-V5.csv` WI-300..302 vs `tools/b7_musts_grounding.csv`): `ID_DIFF only_in_v5=[] only_in_grounding=[]`, `FIELD_DIFFS=[]` (12/12 exact match).
- Task 0.7 (`docs/design/S-CLASS-v6.0.2-MASTER-PRODUCT-DESIGN.md` quotes at `master_line`): `MASTER_QUOTE_DIFFS=0` (12/12 exact match).

---

## 2. Layering Decision (`tools/closure/audit_import_dag.py`)

Current base output:
```
IMPORT_DAG_OK=True IMP_SCCS=[] ALL_SCCS=[] RANK_VIOLATIONS=0 LAZY=16/20
```

Current `PACKAGE_LAYER_RANK` (`tools/closure/audit_import_dag.py:16-36`):
- `config`, `version`, `adapters`, `security`: `2`
- `workspace`: `3`, `workers`: `4`, `verification`: `5`
- `qualification`: `6`
- `product`: `7`
- `guidance`: `8`
- `intelligence`, `lifecycle`: `9`
- `mcp`: `10`
- `diagnostics`, `integrations`, `plugins`: `11`
- `<root>`: `12`, `cli`: `13`

Decision:
1. Add **only** `"knowledge": 7` to `PACKAGE_LAYER_RANK` in `tools/closure/audit_import_dag.py` (no checker logic weakened).
2. `src/sclass/knowledge/` (rank 7) imports **only** ranks `< 7`: `sclass.config` (2), `sclass.version` (2), `sclass.qualification` (6). It MUST NOT import `sclass.product` (7), `sclass.guidance` (8), `sclass.lifecycle` (9), or `sclass.mcp` (10).
3. Manifest schema validation reads the JSON schema file by filesystem path/resource (`src/sclass/product/schemas/knowledge_pack_manifest.json` and the product-layer extended schema `src/sclass/product/schemas/knowledge_pack_manifest_v1_ext.json` — see Conflict 9), zero Python import of `sclass.product`.
4. Known check IDs (the 72 unique `CheckRecord` IDs/names from `sclass.product.check_registry` plus phase check IDs) are **injected** into `knowledge/lint.py` by callers (`lifecycle`, `cli`), never imported inside `knowledge/`.
5. **Ed25519 signature verification reuse**: `src/sclass/qualification/trust_keys.py` (rank 6) already implements `verify_ed25519_with_runtime` and pinned Ed25519 key loading (`SQLiteKeyDirectory` over frozen runtime). Both `knowledge/trust.py` (rank 7) and `lifecycle/` (rank 9) can reuse `sclass.qualification.trust_keys` directly with **zero** rank violation (see Conflict 5).
6. All 12 `registry.evaluate(...)` calls live in `src/sclass/lifecycle/knowledge_gates.py` (rank 9 -> imports `knowledge` rank 7 and `product` rank 7).
7. `guidance` (8), `lifecycle` (9), and `cli` (13) may all import `sclass.knowledge` (7) directly at top level.

---

## 3. Per-PR / Per-Task Plan (7a..7e)

### Files Explicitly NOT Touched Across All of Block 7
- All 13 frozen files + `docs/design/S-CLASS-v6.0.2-MASTER-PRODUCT-DESIGN.md` (LF hashes pinned in `tools/b7_frozen_hashes.txt`)
- `product/MUST-ALLOCATION-V4.csv`, `product/MUST-ALLOCATION-V5.csv` (V14)
- `product/qualification/qualified_adapters.json` (must stay `adapters: {}`, V14)
- `governance/REGISTRY-TRUSTED-KEYS.json` (must stay `trusted_keys: []`, V14)
- `packs/egm-review/MANIFEST.json` (must stay byte-identical, sha256 `78494c0c5d7a2071b2de7c1d124eb4322e6f8d1d22d5d6dfc606c77cdbff6c91`)
- `tools/b6_verify.py`, `tools/b7_verify.py`, `tools/b7_frozen_hashes.txt`, `tools/b7_musts_grounding.csv`
- `src/sclass/product/schemas/knowledge_pack_manifest.json` (kept byte-identical pending CL decision on Conflict 9)
- `tests/guards/` (unless `tests/guards/test_mutation_sweep_results_guard.py` row/module pins must move — flagged `OWNER-MERGE`)

---

### PR 7a — Block 6 Hardening (`b7a-hardening`, base = `a5cee98fb027456a4860805dbdb94cb8b88dec45`)

| ID | Scope | Files touched | Tests (`tests/block7/test_7a_real_path.py`) | Fail-before |
|---|---|---|---|---|
| 7a-1 | DEBT-17: Add typed kernel accessor `src/sclass/lifecycle/kernel_view.py` over public ControlPlane/state API (eliminating `getattr` duck-typing and private `state.obligations._obligations` in `phases/p7.py:43` and `phases/p10.py:22-78`). Remove caller-asserted non-kernel claims from `run_p0..run_p11` where kernel state carries them; widen V9-equivalent check inside tests to P0..P11. | `src/sclass/lifecycle/kernel_view.py` (new), `src/sclass/lifecycle/phases/p0.py..p11.py`, `src/sclass/lifecycle/run.py`, `src/sclass/lifecycle/t0_inputs.py` | `test_7a1_kernel_view_ignores_caller_spoof`, `test_7a1_no_private_obligations_access`, `test_7a1_p0_p11_no_kernel_fact_literals` | Wrong caller-supplied claim previously accepted by `run_p*` or `_obligations` accessed directly |
| 7a-2 | DEBT-18: Fix `cmd_audit_export` (`src/sclass/cli/__init__.py:53-69`) so it exports real recorded run gate inputs/sources/outputs/digests (accepting `--run-export` / workspace DB) instead of calling `evaluate(m.must_id, {}, authority=None)`. Verify `rerun_bundle_gates` reproduces every result and detects tamper. | `src/sclass/cli/__init__.py`, `src/sclass/product/audit_export.py` | `test_7a2_audit_export_records_real_inputs`, `test_7a2_rerun_bundle_gates_reproduces_and_detects_tamper` | Base `cmd_audit_export` emits `inputs: {}` for all MUSTs |
| 7a-3 | DEBT-19: `PD-CH2-043` (`BUDGET_TABLE['D1'].interruption_budget == 0` in `f4_lane_selection.py:118` vs `evaluate_pd_ch2_043` requiring `>= 1` at `lifecycle_p7.py:143`) and `PD-CH2-044` (`evidence_digest` vs `current_code_digest` at `lifecycle_p7.py:206`). **See Conflict 7**: quote Master lines and resolve strictly per CL option (do not edit both silently). | Pending Conflict 7 ruling: `src/sclass/lifecycle/t0_inputs.py` and/or `src/sclass/product/lifecycle_p7.py` | `test_7a3_pd_ch2_043_floor_semantics`, `test_7a3_pd_ch2_044_digest_binding` | Base D1 floor mismatch / distinct-digest MISSING |
| 7a-4 | DEBT-22: `PD-CH2-014` (`lifecycle_p3a.py:95-130`): accept derived `required_invariants` set from Requirement/DomainModel and verify subset coverage in `domain_entities[].invariants` (reject unrelated invariant). Update `t0_inputs.py` producer. | `src/sclass/product/lifecycle_p3a.py`, `src/sclass/lifecycle/t0_inputs.py` | `test_7a4_pd_ch2_014_unrelated_invariant_rejected`, `test_7a4_pd_ch2_014_required_subset_satisfied` | Entity with unrelated invariant returns `SATISFIED` at base |
| 7a-5 | DEBT-23: Real producers (or explicit `None` -> `MISSING` with structured reason) for invariants, contradictions, question log, and invalidation phase in T0 flow (`t0_inputs.py`). Record unqualified-engine gaps honestly. | `src/sclass/lifecycle/t0_inputs.py`, `src/sclass/lifecycle/run.py` | `test_7a5_missing_producers_explicit_reason` | Absent/unreasoned gaps in export |
| 7a-6 | DEBT-24: Remove proxy derivations: `policy_floor_respected` compares active policy floor vs pack/profile floor (not pack manifest validity); `index_coverage_ratio` from repo index completeness fact (not heuristic constant); P3 `domain_entities` documents actual carrying source (if none exists today, `None` -> `MISSING` + debt). | `src/sclass/lifecycle/t0_inputs.py`, `src/sclass/lifecycle/phases/p1.py` | `test_7a6_policy_floor_not_proxy`, `test_7a6_index_coverage_not_proxy`, `test_7a6_p3_entities_source_honest` | Base derives `policy_floor_respected` from proxy |
| 7a-7 | DEBT-20: Kill behaviourally or fuzz-prove equivalent (>=120 adversarial inputs, L14) the 217 active survivors in `src/sclass/lifecycle/run.py` (`docs/block6/DEBT-20-SURVIVORS.md`). | `tests/block7/test_7a_run_mutations.py`, `product/MUTATION-SWEEP-RESULTS.csv`, `product/MUTATION-EQUIVALENTS.csv`, `docs/block6/DEBT-20-SURVIVORS.md` | Behavioural kill assertions for `run.py` survivors | `d3_run_changed_line_mutation.csv` survivors un-killed |
| 7a-8 | Housekeeping: fix stale `MASTER-ERRATUM-R34-PENDING.md` ref in `docs/design-notes/SECOND-AUDIT-FIXTURE-PARITY-NOTE.md:19` -> `MASTER-ERRATUM-R34.md`; fix bandit category mismatch (`t0_inputs.py:1079` `"security analyzers"` vs `bandit_adapter_v1.py:16` `ADAPTER_CATEGORY = "security/supply-chain"` in `EXTENSION_CATEGORIES`). **See Conflict 6**. | `docs/design-notes/SECOND-AUDIT-FIXTURE-PARITY-NOTE.md`, `src/sclass/lifecycle/t0_inputs.py` | `test_7a8_bandit_category_contract` | `t0_inputs.py:1079` passes mismatched string `"security analyzers"` |
| 7a-9 | PR 7a closure: add `DEBT-23` and `DEBT-24` rows to `product/DEBT-LEDGER.csv` and close `DEBT-17,18,19,20,22,23,24` with evidence; sync all L13 ledgers; verify T0 rehearsal `live == replay_1 == replay_2`, no-fabrication scan 0, `b7_verify` checks V1..V3, V5, V6, V9..V12 PASS. | L13 ledgers + `product/DEBT-LEDGER.csv` | `tests/block7/test_7a_real_path.py` full suite | Base ledger lacks DEBT-23/24 |

---

### PR 7b — Knowledge Plane Core (`b7b-knowledge-core`, base = 7a head)

New package `src/sclass/knowledge/` (rank 7 in `tools/closure/audit_import_dag.py`). All code obeys **V13** (no literal bool/int/str/None/empty-container assignments to `V13_FACT_KEYS`, no `or` fallback on trust/digest/signature/license/provenance names).

| ID | Scope | Files touched | Tests (`tests/block7/test_7b_real_path.py`) | Fail-before |
|---|---|---|---|---|
| 7b-1 | Strict manifest loader (6.1, App A, B7-R1, B7-R2): exact types, closed schema, no coercion, 2 MiB artifact cap, 10,000 references cap, `capabilities` required, `supported_stack_ids` & `created_at` optional, `sha256:` + 64 lower hex digests, single work-type mapping helper (`BUGFIX` -> `BUG_FIX`, `SECURITY` rejected/mapped per B7-R2). New `docs/design/MASTER-ERRATUM-R35.md`. Product-layer schema extension per Conflict 9. | `src/sclass/knowledge/__init__.py`, `src/sclass/knowledge/manifest.py`, `src/sclass/knowledge/work_types.py`, `docs/design/MASTER-ERRATUM-R35.md`, `src/sclass/product/schemas/knowledge_pack_manifest_v1_ext.json` (if Conflict 9 Option A), `tools/closure/audit_import_dag.py` (`"knowledge": 7`) | `test_7b1_manifest_strict_types`, `test_7b1_size_over_2mib`, `test_7b1_refs_over_10000`, `test_7b1_work_type_mapping` | Loader rejects malformed/overflow inputs |
| 7b-2 | Canonical content digest: single owner `src/sclass/knowledge/digest.py` computing `sha256:` over canonical JSON (`sclass.config.canonical.canonical_json_bytes`) of sorted `(relpath, sha256(raw_bytes))` under `content/`; no byte normalization. Add `.gitattributes` marking `packs/** -text`. | `src/sclass/knowledge/digest.py`, `.gitattributes` | `test_7b2_tampered_content_byte`, `test_7b2_crlf_conversion_fails` | Flipped byte or CRLF copy fails digest check |
| 7b-3 | Ed25519 signature & trust (`knowledge/trust.py`): verify manifest signature over canonical manifest bytes WITHOUT `signature` field, reusing `sclass.qualification.trust_keys.verify_ed25519_with_runtime` (rank 6). Resolve `publisher_key_ref` only through injected `product/knowledge/TRUSTED-PUBLISHERS.json` (ships `{"publishers": {}}`). Zero key generation in `src/`. Ephemeral test keys only in `tests/helpers/block7_packs.py`. | `src/sclass/knowledge/trust.py`, `product/knowledge/TRUSTED-PUBLISHERS.json` (new, empty), `tests/helpers/block7_packs.py` (new, test-only banner) | `test_7b3_wrong_key`, `test_7b3_unknown_key_ref`, `test_7b3_unsigned_production_mode`, `test_7b3_signature_over_different_bytes`, `test_7b3_tampered_manifest_field` | Each yields distinct reason code |
| 7b-4 | Provenance & licence (`knowledge/provenance.py`, PD-CH6-011): verify `provenance_refs` resolve to in-pack records (source URL, exact revision/commit, per-file sha256, author-review ref); verify `license_id` in injected `product/knowledge/LICENSE-POLICY.json` and licence text file sha256 match; derive `public_url_only`. | `src/sclass/knowledge/provenance.py`, `product/knowledge/LICENSE-POLICY.json` (new, owner-merge note) | `test_7b4_missing_license`, `test_7b4_unknown_license_id`, `test_7b4_url_only_provenance`, `test_7b4_license_digest_mismatch` | Unclear/URL-only stays UNVERIFIED & blocks promotion |
| 7b-5 | Lint (`knowledge/lint.py`, PD-CH6-010): (a) `check_refs` subset of injected known registry + phase check IDs else `unknown_checks`; (b) floors equal/tighter than active policy/F4 floors else `weakened_floors`; (c) `invalid_signature` from 7b-3; (d) `unsupported_compatibility` via explicit grammar parser (`6.0.1`, `6.0.x`, `6.1.0`, malformed) against `sclass.version.KERNEL_BASELINE_VERSION`/`PRODUCT_VERSION`; derive `quarantined`. | `src/sclass/knowledge/lint.py` | `test_7b5_unknown_check_ref`, `test_7b5_floor_weakened_by_1`, `test_7b5_version_range_grammar`, `test_7b5_malformed_version` | Each sets exact derived flag & quarantines |
| 7b-6 | Resolution (`knowledge/resolve.py`, PD-CH6-008): precedence Policy -> selected qualified pack -> org overlay (`.sclass/overlays/`) -> project overlay -> defaults; deterministic sorted IDs + stable tie-break; derive `precedence_deterministic` by resolving twice with shuffled input order and comparing digests; derive `lower_tier_removes_mandatory` by diffing mandatory-check sets before/after each overlay. | `src/sclass/knowledge/resolve.py` | `test_7b6_shuffled_order_determinism`, `test_7b6_lower_tier_removal_rejected` | Shuffled order matches; removal rejected |
| 7b-7 | Lifecycle projection (`knowledge/projection.py`, PD-CH6-009): pure function returning `CANDIDATE`/`QUARANTINED`/`QUALIFIED`/`ACTIVE`/`REVOKED`/`REPLACED` from `(verification, qualification, revocations, activations, replacements)`. No stored pack state, no transition table, no `transition`/`advance`/`set_state` method, no new EventType. Derive `is_evidence_projection` and `independent_state_machine` via AST/structure scan + order-invariance test. Activation/revocation recorded via existing public kernel API (`accept_evidence` / approval route). | `src/sclass/knowledge/projection.py` | `test_7b7_label_cannot_be_set_externally`, `test_7b7_order_invariant_projection`, `test_7b7_ast_no_state_machine` | External label override ignored/rejected |
| 7b-8 | Qualification record (`knowledge/qualification.py`, PD-CH6-014, PD-CH6-003): build 16-field envelope matching `OSS_QUALIFICATION_FIELDS` (`src/sclass/qualification/contract_constants.py:64-81`); every field stays `UNVERIFIED` until independent evidence; derive `scope_specific_qualification` for exact `(pack, version, kernel_version, stack, adapter_families)` tuple and `effective_revocation_present` from stream revocations. | `src/sclass/knowledge/qualification.py` | `test_7b8_16_field_envelope_unverified`, `test_7b8_incomplete_record_blocks_promotion`, `test_7b8_scope_mismatch_blocks_activation` | Claimed VERIFIED without evidence -> MISSING |
| 7b-9 | Revocation & in-flight invalidation (6.6, PD-CH2-055): revoking a pack invalidates in-flight StepPacks that pinned it via existing `PD-CH2-055` (`src/sclass/product/producers/b2_ch2.py:352`), forcing re-compilation with updated/blocked digests; rollback re-pins prior digests. | `src/sclass/knowledge/resolve.py`, `src/sclass/lifecycle/steppacks_b6.py` | `test_7b9_revoke_invalidates_inflight_steppack`, `test_7b9_rollback_repins_prior_digest` | In-flight StepPack invalidated on revoke |
| 7b-10 | Pinning (PD-CH6-012): feed `compile_canonical_step_pack(... pinned_skills=...)` (`src/sclass/guidance/steppack.py:151`) from resolver output; derive `in_flight`, `content_digest_pinned`, `compiler_digest_pinned` by reading back recorded StepPack and comparing against resolved digests; zero/placeholder digests rejected. | `src/sclass/lifecycle/steppacks_b6.py`, `src/sclass/lifecycle/knowledge_gates.py` (new) | `test_7b10_steppack_pins_content_and_compiler_digests`, `test_7b10_zero_digest_rejected` | Missing/zero digest fails PD-CH6-012 |
| 7b-11 | PR 7b closure: all 19 negatives from brief 7b-11 verified with fail-before; mutation sweep (`tools/mutation_sweep.py`) for every new module under `src/sclass/knowledge/`; L13 ledger sync; `b7_verify` PASS for checks in scope. | L13 ledgers | `tests/block7/test_7b_real_path.py` | Full negative matrix |

---

### PR 7c — S-Class Python Backend Pack & Playbook End-to-End (`b7c-python-pack`, base = 7b head)

| ID | Scope | Files touched | Tests (`tests/block7/test_7c_real_path.py`) | Fail-before |
|---|---|---|---|---|
| 7c-1 | `packs/python-backend/`: `pack.json` (UNSIGNED, `signature` absent, `trust_tier: "CANDIDATE"` per Conflict 1/2), `content/playbook-feature.md`, `content/playbook-bugfix.md`, `content/checks.json` (every Appendix B.1 P0..P11 & B.2 bullet mapped to an existing `check_registry` ID or listed in `blocked_checks` with reason; no phases/loops/retries/state), `PACK-SIGNATURE-PENDING.md`. | `packs/python-backend/**` | `test_7c1_appendix_b_full_coverage_diff`, `test_7c1_no_alternate_lifecycle_keys` | Missing bullet fails diff |
| 7c-2 | Stack pack (PD-CH6-013): capability families resolved to `src/sclass/qualification/adapters/` + `adapter_registry.is_adapter_qualified`; unqualified families explicitly in `blocked_checks` with policy `BLOCK_APPLICABLE_CHECKS`; derive `explicitly_blocks_applicable_checks`. | `packs/python-backend/content/checks.json`, `src/sclass/lifecycle/knowledge_gates.py` | `test_7c2_unqualified_family_must_be_blocked`, `test_7c2_silent_drop_fails` | Unblocked unqualified family -> MISSING |
| 7c-3 | Playbook content gate (PD-CH6-006): derive `playbook_content` from `checks.json` (P0..P11 present, families not brands, no unqualified adapter claimed usable). | `src/sclass/knowledge/playbook.py` (new), `src/sclass/lifecycle/knowledge_gates.py` | `test_7c3_missing_phase_fails`, `test_7c3_brand_name_rejected`, `test_7c3_unqualified_claimed_usable_fails` | Each mutation -> MISSING |
| 7c-4 | Pack builder `tools/b7_build_pack.py`: computes content digest & signs a COPY when given an injected key path (never in `src/`). Tracked pack ships UNSIGNED (`signature` absent). Rehearsal helper signs temp copy with ephemeral key + temp `TRUSTED-PUBLISHERS.json`. Report both production (CANDIDATE/UNTRUSTED -> MISSING) and rehearsal side by side. | `tools/b7_build_pack.py` (new), `tests/helpers/block7_packs.py` | `test_7c4_production_mode_unsigned_missing`, `test_7c4_rehearsal_signed_copy_verified` | Tracked pack honestly MISSING |
| 7c-5 | End-to-end T0 integration with rehearsal-signed copy: StepPacks carry python-backend digest; P4/P5/P6/P7 consume pack `check_refs`; unknown `check_ref` in mutated copy makes gate MISSING. | `src/sclass/lifecycle/run.py`, `src/sclass/lifecycle/t0_inputs.py`, `src/sclass/lifecycle/phases/p4.py..p7.py` | `test_7c5_t0_pins_pack_digest`, `test_7c5_unknown_check_ref_fails_gate` | Unknown check_ref fails gate |
| 7c-6 | PR 7c closure: L13 ledgers, mutation sweep for new modules, 12-phase table with pack columns. | L13 ledgers | `tests/block7/test_7c_real_path.py` | - |

---

### PR 7d — Process-Source Normalization & Advisory Content (`b7d-normalization`, base = 7c head)

| ID | Scope | Files touched | Tests (`tests/block7/test_7d_real_path.py`) | Fail-before |
|---|---|---|---|---|
| 7d-1 | Normalizer `src/sclass/knowledge/normalize.py` (WI-302, PD-CH7-015): treat external process-source content (Spec Kit/BMAD withdrawn WEAK; OpenSpec, Taskmaster, Beads, Backlog.md reference-only) as untrusted data; emit `checks.json`-schema checks or `dropped` records with reason; derive `creates_alternate_lifecycle_or_loop` from closed forbidden-construct list (Master 2.x lifecycle vocabulary); derive `normalized_into_sclass_owned_checks` from registry membership + complete source-item mapping. | `src/sclass/knowledge/normalize.py` (new), `src/sclass/lifecycle/knowledge_gates.py` | `test_7d1_alternate_phase_loop_rejected`, `test_7d1_unmapped_source_item_rejected`, `test_7d1_valid_normalization_satisfied` | CH7-T22-style source with loop -> MISSING |
| 7d-2 | External tool trust (PD-CH3-006): derive `tool_identity` `(tool, version, digest)` from adapter registry/pack record; derive `qualification_recorded` from qualification registry for exact identity; derive `claimed_authoritative` from normalized claim class (`!= L1/EVIDENCE_CANDIDATE` or `gate_admissible != False`). | `src/sclass/lifecycle/knowledge_gates.py` | `test_7d2_unqualified_claimed_authoritative_missing`, `test_7d2_candidate_l1_satisfied` | CH3-T6 -> MISSING |
| 7d-3 | `egm-review` provenance & licence: add `packs/egm-review/PROVENANCE.json` and `docs/block7/EGM-REVIEW-LICENCE-RECORD.md`; keep `packs/egm-review/MANIFEST.json` byte-identical (`78494c0c5d7a2071b2de7c1d124eb4322e6f8d1d22d5d6dfc606c77cdbff6c91`). Replace `_verify_egm_manifest` (`src/sclass/lifecycle/run.py:99-124`) with thin delegation into `sclass.knowledge` loading `egm-review` as L1 advisory UNQUALIFIED pack; export verdict in audit bundle. | `packs/egm-review/PROVENANCE.json` (new), `docs/block7/EGM-REVIEW-LICENCE-RECORD.md` (new), `src/sclass/lifecycle/run.py` | `test_7d3_egm_manifest_byte_identical`, `test_7d3_egm_advisory_unqualified_via_knowledge` | Tampered file detected; MANIFEST sha pinned |
| 7d-4 | PR 7d closure: L13 ledgers, mutation sweep for `normalize.py`. | L13 ledgers | `tests/block7/test_7d_real_path.py` | - |

---

### PR 7e — Integration into the One Product (`b7e-integration`, base = 7d head)

| ID | Scope | Files touched | Tests (`tests/block7/test_7e_real_path.py`) | Fail-before |
|---|---|---|---|---|
| 7e-1 | `run_t0_product_flow`: step 0 (after authority validation, before P0) resolves `selected_packs` + overlays from `product/t0_plan.json` (listed in `product/t0_plan_declaration_keys.json`), verifies, projects, pins; calls 12 MUST producers in `lifecycle/knowledge_gates.py` via `registry.evaluate`; records gate outputs in export; `steppacks_b6.py` receives pinned digests from resolver only. | `product/t0_plan.json`, `product/t0_plan_declaration_keys.json`, `src/sclass/lifecycle/t0_plan.py`, `src/sclass/lifecycle/run.py`, `src/sclass/lifecycle/knowledge_gates.py`, `src/sclass/lifecycle/steppacks_b6.py` | `test_7e1_t0_flow_step0_pack_resolution`, `test_7e1_all_12_musts_recorded` | Unresolved pack blocks step 0 |
| 7e-2 | MCP/session: `session_open` (`src/sclass/mcp/wire/handlers.py:518`) reports pack resolution status and pinned digests in response & StepPack; `next_step` (`handlers.py:618`) returns new StepPack after revocation. | `src/sclass/mcp/wire/handlers.py` | `test_7e2_session_open_reports_pack_digests`, `test_7e2_next_step_after_revocation` | Stale pack rejected on `next_step` |
| 7e-3 | CLI: `sclass pack list|verify|resolve|activate|revoke` (`src/sclass/cli/__init__.py`). `verify`/`resolve` read-only; `activate`/`revoke` require signed HUMAN authority bundle (`BLOCKED_ON_HUMAN` when absent). Subprocess tests with distinct inputs/exit codes/reason codes (L27). | `src/sclass/cli/__init__.py` | `test_7e3_cli_pack_subcommands_distinct_exits` | Missing authority -> `BLOCKED_ON_HUMAN` |
| 7e-4 | Audit export & replay: add `knowledge` section to `src/sclass/product/audit_export.py`; `open_bundle_readonly` and `rerun_bundle_gates` include pack gates; `live == replay_1 == replay_2`. | `src/sclass/product/audit_export.py` | `test_7e4_export_knowledge_section_and_replay` | Tampered knowledge section fails verification |
| 7e-5 | `tools/build_allocation_v6.py` -> `product/MUST-ALLOCATION-V6.csv` (wired=172, deferred=24; V4/V5 untouched) and `tools/closure/audit_block7.py` (NOT in `run_all.py`). | `tools/build_allocation_v6.py` (new), `product/MUST-ALLOCATION-V6.csv` (new), `tools/closure/audit_block7.py` (new) | Run script + verify `[closure:block7]` ok | - |
| 7e-6 | `tools/b7_definition_conformance.py` -> `docs/block7/DEFINITION-CONFORMANCE-12.csv`, plus `docs/block7/ACCEPTANCE-MATRIX-B7.md` (12 MUSTs, Ch6.1..6.8/7.8/App A-C clauses, E1..E7, coupling map, zero open STOP-DEFECT). | `tools/b7_definition_conformance.py` (new), `docs/block7/DEFINITION-CONFORMANCE-12.csv` (new), `docs/block7/ACCEPTANCE-MATRIX-B7.md` (new) | Self-check + seeded re-derivation | - |
| 7e-7 | Extend `tools/b6_no_fabrication_scan.py` to cover pack section; final T0 rehearsal on Linux CI with real `bwrap` (`live == replay_1 == replay_2`, no-fab 0); honest production-mode run; `tools/b7_verify.py --mode final` PASS (V1..V14). | `tools/b6_no_fabrication_scan.py`, L13 ledgers | Full Linux CI suite + `b7_verify --mode final` | - |

---

## 4. `7a-1` `run_p0..run_p11` Parameter Inventory

Classification: `K` = kernel fact (read via `lifecycle/kernel_view.py`), `C` = collector fact (from real bytes/AST/JUnit/adapter/resolver), `P` = plan declaration (from `t0_plan.json` / caller config), `A` = authority injection (`None` fail-closed).

| Phase (`file:line`) | Parameter | Class | Current / Target Owner |
|---|---|---|---|
| `p0.py:12` | `workspace_id, work_type, lane, risk_tier` | `P` | `t0_plan.json` |
| `p0.py:12` | `target_snapshot_digest` | `K` | `kernel_view.target_snapshot_digest(state)` |
| `p0.py:12` | `human_gate_required, human_approved` | `K` | `kernel_view.human_gate_flags(state, risk_tier, task_id)` (currently caller-supplied bool) |
| `p1.py:12` | `discovery` | `C` | repo AST/env collector (index coverage not heuristic — DEBT-24) |
| `p1.py:12` | `target_snapshot_resolved, target_snapshot_digest, policy_digest` | `K` | `kernel_view` |
| `p1.py:12` | `skills_resolved, pinned_skill_digests` | `C` | `knowledge/resolve.py` (7c/7e) |
| `p1.py:12` | `evaluator_record_ref, profile_digest, policy_floor_digest` | `K` | `kernel_view` |
| `p1.py:12` | `f7_003_evidence, f7_004_evidence, f7_006_evidence` | `C`/`K` | derived from state/collector |
| `p1.py:12` | `authority` | `A` | injected |
| `p2.py:10` | `requirements` | `P`/`K` | `state.requirements` via `kernel_view` |
| `p2.py:10` | `f1_004_evidence` | `C` | `derive_test_contract_facts` |
| `p2.py:10` | `question_budget_remaining, open_high_impact_questions` | `C` | question log producer (`None` -> MISSING, DEBT-23) |
| `p2.py:10` | `authority` | `A` | injected |
| `p3.py:10` | `requirements, must_ids` | `P`/`K` | `kernel_view` + `t0_plan.json` |
| `p3.py:10` | `domain_entities, architecture_elements, material_dependencies, represented_edges, domain_model, architecture_record, invariants, constraints, change_surface_boundaries, dependency_edges, data_flows, interfaces, adr_sources` | `C` | collectors (P3 entities source audited in 7a-6 / DEBT-24; required invariants in 7a-4 / DEBT-22) |
| `p3.py:10` | `has_unknown_contradiction` | `C` | contradiction producer (`None` -> MISSING, DEBT-23) |
| `p3.py:10` | `human_waiver_attempted` | `K` | `kernel_view` (stop accepting caller bool) |
| `p3.py:10` | `authority` | `A` | injected |
| `p4.py:10` | `lane_type, task_units, task_count, tasks, total_units` | `P` | `t0_plan.json` |
| `p4.py:10` | `graph_edges` | `C` | `import_graph.forward` |
| `p4.py:10` | `authority` | `A` | injected |
| `p5.py:35` | `test_delta_seq, impl_delta_seq` | `K` | `kernel_view.delta_seqs(events, ...)` |
| `p5.py:35` | `run_failed_designed_test, failure_class, harness_error, skipped_or_xfail, timeout, unstable_flaky, primary_test_digest, bound_test_input_set, adapter_structured_result` | `C` | JUnit / pytest adapter bytes |
| `p5.py:35` | `designed_class, designed_test_tuple, is_executable_f1_f2, finite_domain, is_prose_only` | `C`/`P` | test AST contract facts |
| `p5.py:35` | `adapter_name, adapter_digest, category, adapter_refs, adapter_store_path` | `C` | `adapter_registry` |
| `p5.py:35` | `agent_assertion_used` | `C` | remove caller-asserted default; derive or reject |
| `p5.py:35` | `authority` | `A` | injected |
| `p6.py:45` | `has_execution_gate_auth` | `K` | derive from `state` via `kernel_view.execution_gate_auth` (stop caller bool) |
| `p6.py:45` | `task_id, scope, target, declared_scope` | `P` | `t0_plan.json` |
| `p6.py:45` | `is_out_of_scope, delta_files, claimed_symbols, post_delta_symbols, p6_tests_frozen_invoked, p6_modifies_test_input_set, test_input_paths, frozen_test_input_set_digest, post_impl_test_input_set_digest, environment_digest_match, test_is_green` | `C`/`K` | workspace delta + frozen TestInputSet + adapter |
| `p6.py:45` | `execution_outcome, state, delta_id` | `K` | `kernel_view` |
| `p6.py:45` | `adapter_refs, authority` | `C`/`A` | adapter / injected |
| `p7.py:55` | `evidence_identity_bound, current_target_bound, current_step_bound` | `K` | derive from `state` via `kernel_view` (stop caller bools) |
| `p7.py:55` | `adapter_name, adapter_digest, category, adapter_refs, adapter_store_path` | `C` | `adapter_registry` |
| `p7.py:55` | `independence_level, required_floor` | `K` | `kernel_view` + F4 table (DEBT-19) |
| `p7.py:55` | `evidence_digest, current_code_digest, recorded_evaluation_instant, evidence_recorded_at` | `K`/`C` | `kernel_view` + target bytes (DEBT-19) |
| `p7.py:55` | `rerun_results, rerun_cap, has_execution_claim, has_structured_results, raw_result_digest, red_test_input_set_digest, green_test_input_set_digest` | `C` | real green-run adapter artifacts (DEBT-17) |
| `p7.py:55` | `depth` | `P` | `t0_plan.json` |
| `p7.py:55` | `state, evidence_id, obligation_id` | `K` | `kernel_view` (replace `state.obligations._obligations` private access at `p7.py:43`!) |
| `p7.py:55` | `authority` | `A` | injected |
| `p8.py:22` | `retry_budget_remaining` | `K` | `kernel_view.retry_budget_remaining(state, ...)` |
| `p8.py:22` | `earliest_affected_phase, routed_phase` | `C` | invalidation graph producer (`None` -> MISSING, DEBT-23) |
| `p8.py:22` | `authority` | `A` | injected |
| `p9.py:10` | `required_p7_tasks` | `P` | `t0_plan.json:tasks[].task_id` |
| `p9.py:10` | `aggregated_p7_tasks` | `C` | derived from `p7` `PhaseResult` |
| `p9.py:10` | `open_mandatory_findings` | `C` | `mypy`/lint adapter results |
| `p9.py:10` | `category7_adapter_available` | `C` | `adapter_registry.is_adapter_qualified("bandit", ...)` (remove `= True` default!) |
| `p9.py:10` | `advisory_notes` | `C` | `egm-review` advisory verdict |
| `p9.py:10` | `authority` | `A` | injected |
| `p10.py:85` | `state, release_id` | `K` | `kernel_view` (replace `getattr` duck-typing in `p10.py:22-78`) |
| `p10.py:85` | `product_checks_pass` | `C` | derived from P0..P9 `PhaseResult`s (remove `= True` default!) |
| `p10.py:85` | `detail, provenance, authority` | `C`/`K`/`A` | derived / `DEBT-15` `()` / injected |
| `p11.py:12` | `digest_binding, source_event_ref, terminal_state` | `K` | `kernel_view` |
| `p11.py:12` | `proposed_action` | `P` | `t0_plan.json` |
| `p11.py:12` | `import_graph, changed_modules` | `C` | real repo graph & delta |
| `p11.py:12` | `authority` | `A` | injected |

---

## 5. Derived-Fact Mapping (L25 / L29) for All 12 Block 7 MUSTs

| MUST | Evaluator Input | Master Definition / Carrying Source | Deriving Function (no literal defaults) |
|---|---|---|---|
| `PD-CH6-007` | `package_metadata` (`closed_schema`, `content_digest`, `provenance`, `license_reference`, `declared_capability_set`, `signature_binding`) | `pack.json` bytes + `content/` bytes + `TRUSTED-PUBLISHERS.json` + `LICENSE-POLICY.json` | `knowledge/manifest.py:load_pack` + `digest.py` + `trust.py` + `provenance.py` |
| `PD-CH6-008` | `precedence_deterministic`, `lower_tier_removes_mandatory` | Resolved output across Policy + selected pack + org/project overlays (two shuffled orders; pre/post mandatory sets) | `knowledge/resolve.py:resolve_knowledge_packs` |
| `PD-CH6-009` | `is_evidence_projection`, `independent_state_machine` | AST/structure scan of `src/sclass/knowledge/projection.py` + order-invariance call result over `(verification, qual, revoc, act, repl)` | `knowledge/projection.py:verify_projection_purity` |
| `PD-CH6-010` | `unknown_checks`, `weakened_floors`, `invalid_signature`, `unsupported_compatibility`, `quarantined` | Injected check registry + active policy/F4 floors + `trust.py` verdict + `sclass.version` range parse; `quarantined = any(...)` | `knowledge/lint.py:lint_knowledge_pack` |
| `PD-CH6-011` | `license_verified`, `provenance_verified`, `public_url_only` | In-pack provenance records + licence text file sha256 + `product/knowledge/LICENSE-POLICY.json` | `knowledge/provenance.py:verify_pack_provenance_and_license` |
| `PD-CH6-012` | `in_flight`, `content_digest_pinned`, `compiler_digest_pinned` | Active session StepPack (`selected_skill_pack_digests` + compiler version/digest) vs resolved pack digests | `lifecycle/knowledge_gates.py:produce_pd_ch6_012` |
| `PD-CH6-013` | `stack_pack` (`adapter_capability_families`, `explicitly_blocked_checks`) | `packs/python-backend/content/checks.json` + `adapter_registry.is_adapter_qualified` | `knowledge/playbook.py:build_stack_pack_evidence` |
| `PD-CH6-014` | `record` (16 `OSS_QUALIFICATION_FIELDS`) | Pack provenance + evidence refs (each field `UNVERIFIED` unless independent evidence ref present) | `knowledge/qualification.py:build_oss_qualification_record` |
| `PD-CH6-003` | `scope_specific_qualification`, `effective_revocation_present` | 16-field record matching exact `(pack, version, kernel_version, stack, adapter_families)` + kernel event stream revocations | `knowledge/qualification.py:derive_activation_facts` |
| `PD-CH6-006` | `playbook_content` (`phases`, `unqualified_adapter_claimed_usable`) | `packs/python-backend/content/checks.json` + `adapter_registry.is_adapter_qualified` | `knowledge/playbook.py:build_playbook_evidence` |
| `PD-CH7-015` | `normalized_into_sclass_owned_checks`, `creates_alternate_lifecycle_or_loop` | External process-source bytes + closed forbidden-construct list (Master 2.x) + injected registry check IDs | `knowledge/normalize.py:normalize_process_source` |
| `PD-CH3-006` | `tool_identity`, `qualification_recorded`, `claimed_authoritative` | Adapter registry / pack record `(tool, version, digest)` + qualification registry + normalized claim class | `lifecycle/knowledge_gates.py:produce_pd_ch3_006` |

---

## 6. Bypass List per Guard

1. **Manifest schema (`knowledge/manifest.py`)**: extra keys (`additionalProperties: false`), `bool` passed as `int`, `str` subclass carrying zero digest, duplicate JSON keys (use `strict_json_loads`), artifact > 2 MiB, > 10,000 references, symlink escape outside pack dir, path traversal (`..`).
2. **Content digest (`knowledge/digest.py`)**: single flipped byte, CRLF conversion on Windows/Linux checkout (prevented by `.gitattributes` `packs/** -text` AND raw-bytes hashing with zero normalization), unlisted extra file under `content/`, missing listed file, zero digest.
3. **Signature & trust (`knowledge/trust.py`)**: missing `signature`, wrong Ed25519 key, unknown `publisher_key_ref`, signature over modified manifest bytes (canonical JSON without `signature`), empty `TRUSTED-PUBLISHERS.json` (fails closed to UNTRUSTED), non-hex/uppercase/short signature.
4. **Provenance & licence (`knowledge/provenance.py`)**: URL-only provenance without commit/sha256/author-review, SPDX id absent from `LICENSE-POLICY.json`, licence text digest mismatch, broken relative `provenance_ref` escaping pack root.
5. **Lint (`knowledge/lint.py`)**: invented `check_ref` not in injected registry/phase IDs, weakened numeric floor (e.g. -1), kernel version out of range (`6.1.0` vs `6.0.x`), malformed version string, attempting to pass `quarantined=False` from caller (ignored — derived).
6. **Resolution (`knowledge/resolve.py`)**: overlay removing or weakening a mandatory check, input-order dependency (caught by double-resolve with shuffled order), duplicate pack IDs with conflicting digests, overlay bypassing strict loader/lint.
7. **Lifecycle projection (`knowledge/projection.py`)**: caller passing desired label `ACTIVE`/`QUALIFIED`, hidden mutable state, `Enum` transition table, new EventType, order-dependent projection over evidence sets.
8. **Qualification record (`knowledge/qualification.py`)**: missing any of the 16 fields (e.g. `reviewer_reference`), marking a field `VERIFIED` without independent evidence ref, tuple mismatch on `(pack, version, kernel_version, stack, adapter_families)`, ignoring active revocation record.
9. **Pinning & invalidation (`steppacks_b6.py`, `PD-CH2-055`)**: zero/placeholder digest in `pinned_skills`, omitting compiler digest, continuing with stale StepPack after pack revocation, side-channel skill list bypassing resolver.
10. **Normalizer (`knowledge/normalize.py`)**: embedded phase/loop/retry/stop/agent-role/state keys (Master 2.x vocabulary), silently dropping a source item without a `dropped` record, emitting non-registry check ID.
11. **External tool trust (`PD-CH3-006`)**: unqualified tool claiming `gate_admissible=True` or trust level other than `L1/EVIDENCE_CANDIDATE`, mismatched `(tool, version, digest)` identity.
12. **Static scanners (`b7_verify.py` V9–V14)**: literal trust facts or `or` fallbacks in `src/sclass/knowledge/` (V13), literal verification facts in `t0_inputs.py` (V12), caller literals in `run_p*` (V9), V4/V5/qualified_adapters/trusted_keys mutation (V14).

---

## 7. Defaults / Fallbacks / `except` Audit in Diff Area

- `src/sclass/lifecycle/run.py:99-124` (`_verify_egm_manifest`): catches `(OSError, UnicodeDecodeError, json.JSONDecodeError)` returning `(None, False)` and `OSError` returning `(dig, False)`. Replaced in 7d-3 by thin call into `sclass.knowledge` returning typed verdict + explicit reason code.
- `src/sclass/lifecycle/run.py:491` (`_replay_store_copy`): catches SQLite/replay errors — verify not swallowed; preserve structured error.
- `src/sclass/lifecycle/run.py:508,516` (`replay_from_genesis_twice`): review `except Exception:` blocks during 7a-7 (DEBT-20) to ensure errors are re-raised or explicitly recorded without silent fallback.
- `src/sclass/lifecycle/t0_inputs.py:132,172,214`: `ET.ParseError` / `SyntaxError` fail-closed returns — verify explicit error field is propagated (no silent `or` default).
- `src/sclass/lifecycle/phases/p9.py:10`: `category7_adapter_available: bool = True` default — **remove** in 7a-1 (must derive from `adapter_registry.is_adapter_qualified`, fail closed).
- `src/sclass/lifecycle/phases/p10.py:85`: `product_checks_pass: bool = True` default — **remove** in 7a-1 (must derive from P0..P9 `PhaseResult`s).
- `src/sclass/lifecycle/phases/p0.py:12`: `human_approved: bool = False` — **remove** caller authority bool in 7a-1, derive from `kernel_view`.
- `src/sclass/lifecycle/phases/p3.py:10`: `human_waiver_attempted: bool = False` — **remove** caller bool in 7a-1, derive from `kernel_view`.
- `src/sclass/lifecycle/phases/p7.py:55`: `depth: str = "D1"` — require explicit plan declaration (no silent default).
- `src/sclass/lifecycle/phases/p8.py:22`: `earliest_affected_phase=None, routed_phase=None` — safe fail-closed `None` -> `MISSING` (DEBT-23).
- `src/sclass/lifecycle/phases/p11.py:12`: `proposed_action: str = "propose_p0_reentry"` — pass explicitly from `t0_plan.json`.
- `src/sclass/lifecycle/phases/p10.py:22-78` & `p7.py:30-50`: `getattr(..., {})` fallbacks & `state.obligations._obligations` — replace with strict typed `lifecycle/kernel_view.py` accessors in 7a-1.
- `src/sclass/cli/__init__.py:53-69` (`cmd_audit_export`): evaluates `{}` with `authority=None` — replace in 7a-2.
- `src/sclass/qualification/trust_keys.py:67-68`: `except Exception: return ()` — fail-closed empty tuple; `knowledge/trust.py` wraps with explicit reason code (`trusted_publishers_unreadable`).

---

## 8. Coupling Map (Part 6B)

| Concept | Single Owner | Consumers (`file:line`) |
|---|---|---|
| pack manifest parse + schema | `src/sclass/knowledge/manifest.py` (new, 7b-1) | `src/sclass/cli/__init__.py:cmd_pack*`, `src/sclass/lifecycle/run.py:1030`, `src/sclass/lifecycle/steppacks_b6.py:26`, `src/sclass/product/audit_export.py:143` |
| content digest | `src/sclass/knowledge/digest.py` (new, 7b-2) | `knowledge/manifest.py`, `knowledge/trust.py`, `knowledge/resolve.py`, `lifecycle/steppacks_b6.py:45`, `product/audit_export.py` |
| signature/trust | `src/sclass/knowledge/trust.py` (new, 7b-3) reusing `src/sclass/qualification/trust_keys.py:143` | `knowledge/resolve.py`, `cli/__init__.py` (`pack verify`), `lifecycle/knowledge_gates.py` |
| provenance/licence | `src/sclass/knowledge/provenance.py` (new, 7b-4) | `knowledge/lint.py`, `lifecycle/knowledge_gates.py` (`PD-CH6-011`), `product/audit_export.py` |
| lint (unknown checks/floors/compat) | `src/sclass/knowledge/lint.py` (new, 7b-5) | `knowledge/resolve.py`, `lifecycle/knowledge_gates.py` (`PD-CH6-010`) |
| precedence/resolution | `src/sclass/knowledge/resolve.py` (new, 7b-6) | `src/sclass/mcp/wire/handlers.py:518`, `src/sclass/lifecycle/run.py:746`, `lifecycle/knowledge_gates.py` (`PD-CH6-008`) |
| lifecycle label | `src/sclass/knowledge/projection.py` (new, 7b-7) | `cli/__init__.py` (`pack list`), `product/audit_export.py`, `lifecycle/knowledge_gates.py` (`PD-CH6-009`, `PD-CH6-003`) |
| qualification record | `src/sclass/knowledge/qualification.py` (new, 7b-8) | `lifecycle/knowledge_gates.py` (`PD-CH6-003`, `PD-CH6-014`) |
| pinned digests in StepPack | `src/sclass/guidance/steppack.py:151` (existing, fed by resolver only) | `src/sclass/lifecycle/steppacks_b6.py:51`, `lifecycle/knowledge_gates.py` (`PD-CH6-012`), `src/sclass/product/producers/b2_ch2.py:352` (`PD-CH2-055`) |
| check ids | `src/sclass/product/check_registry.py` (existing, 72 unique `CheckRecord`s) | `knowledge/lint.py` (injected), `packs/python-backend/content/checks.json`, `lifecycle/phases/p4.py..p7.py` |
| work-type mapping | `src/sclass/knowledge/work_types.py` (new, 7b-1) | `src/sclass/lifecycle/t0_plan.py:21`, `knowledge/manifest.py` |
| normalization | `src/sclass/knowledge/normalize.py` (new, 7d-1) | `lifecycle/knowledge_gates.py` (`PD-CH7-015`, `PD-CH3-006`) |
| 12 MUST producers | `src/sclass/lifecycle/knowledge_gates.py` (new) via `registry.evaluate` | `src/sclass/lifecycle/run.py:746`, `src/sclass/product/audit_export.py`, `src/sclass/product/replay.py` |
| authority for activate/revoke | `src/sclass/lifecycle/authority.py:52` + `src/sclass/lifecycle/t0_authority.py:250` (existing) | `src/sclass/cli/__init__.py` (`pack activate`, `pack revoke`) |

---

## 9. Brief Discrepancies, Ambiguities & Repo Conflicts

1. **Conflict 1 — `trust_tier` value in 7c-1 vs Appendix A / Appendix C / 7c-4**
   - Brief 7c-1 says `packs/python-backend/` has `trust_tier S-Class-owned`.
   - Appendix A (`src/sclass/product/schemas/knowledge_pack_manifest.json`) and Appendix C restrict `trust_tier` to `enum: ["CANDIDATE", "QUARANTINED", "QUALIFIED", "ACTIVE", "REVOKED", "REPLACED"]`, and 7c-4 requires the tracked unsigned pack to be `CANDIDATE`.
   - **Options**: (A, recommended) set `trust_tier: "CANDIDATE"` in `packs/python-backend/pack.json` and record S-Class ownership in `provenance_refs` / `publisher_key_ref`; (B) extend `trust_tier` enum in `MASTER-ERRATUM-R35.md`.

2. **Conflict 2 — `signature` required in Appendix A vs unsigned tracked pack in 7c-4**
   - `src/sclass/product/schemas/knowledge_pack_manifest.json` lists `"signature"` in `required`.
   - Brief 7c-4 requires tracked `packs/python-backend/pack.json` to ship UNSIGNED with `signature` absent (no placeholder per L11).
   - **Resolution**: strict loader accepts absent `signature` only as a `signature_missing` verification verdict (never passes schema-complete/trusted gate): production mode yields `CANDIDATE` / `UNTRUSTED` / `MISSING[PD-CH6-007, PD-CH6-010]`, while the rehearsal copy carries a real Ed25519 signature.

3. **Conflict 3 — `.gitattributes` missing at base**
   - Verified `NO .gitattributes` in repo root.
   - **Resolution**: add `.gitattributes` with `packs/** -text` in PR 7b (per 7b-2) so Windows checkouts cannot alter raw pack bytes/digests.

4. **Conflict 4 — `V13` & `V9` in `tools/b7_verify.py` (FIXED in patched bundle)**
   - Original `b7_verify.py` flagged `None` literals, boolean `or` conditions, and mutated accumulator initializers as false positives, omitted `src/sclass/lifecycle/knowledge_gates.py` from V13, and omitted `tests/block7/*real_path*.py` from V9.
   - **Fixed** in `BLOCK7-BRIEF-BUNDLE.zip` (`b7_verify.py` SHA-256 `ae69266d34c8fc9ecea024e42e1110165326c6206c5ec1f10d380763e6e3f32f`) and synced to `tools/b7_verify.py`: `None` exempted, boolean-condition `or` exempted, mutated empty `[]`/`set()` accumulators exempted, V13 widened to `knowledge_gates.py` + any `src/sclass/**/*.py` calling `evaluate()` with a Block 7 MUST, V9 widened to `tests/block7/*real_path*.py`, stale `MUST45`/`_e_run_7_runtime_authorized()` cleaned.

5. **Conflict 5 — Layering of Ed25519 primitive reuse (Part 6B)**
   - Part 6B says `knowledge/trust.py (+ lifecycle/authority.py primitive reuse)`, but `knowledge` (rank 7) cannot import `lifecycle` (rank 9).
   - **Resolution**: reuse `src/sclass/qualification/trust_keys.py:143` (`verify_ed25519_with_runtime`, rank 6), which both `knowledge` (7) and `lifecycle` (9) can legally import without touching `audit_import_dag.py` logic.

6. **Conflict 6 — 7a-8 bandit category vs `EXTENSION_CATEGORIES`**
   - `src/sclass/lifecycle/t0_inputs.py:1079` calls `is_adapter_qualified("bandit", category="security analyzers", ...)`.
   - `src/sclass/qualification/adapters/bandit_adapter_v1.py:16` sets `ADAPTER_CATEGORY = "security/supply-chain"`, which is in `EXTENSION_CATEGORIES` (`src/sclass/qualification/contract_constants.py:60-61`), explicitly rejected by `is_adapter_qualified` (`adapter_registry.py:201`).
   - **Options**: (A, recommended) pass `bandit_adapter_v1.ADAPTER_CATEGORY` (contract constant) so the call matches the adapter contract and remains honestly `False` (extension category excluded from F10 qualification); (B) change `bandit_adapter_v1.ADAPTER_CATEGORY` (changes qualification contract).

7. **Conflict 7 — 7a-3 DEBT-19 `PD-CH2-043` (`required_floor`) and `PD-CH2-044` (`evidence_digest` vs `current_code_digest`)**
   - `src/sclass/product/f4_lane_selection.py:118` defines `BUDGET_TABLE["D1"] = BudgetTriple("D1", 128, "EVAL-SMALL", 0)` (`interruption_budget == 0`), whereas `src/sclass/product/lifecycle_p7.py:143` requires `required_floor >= 1 and independence_level >= 1`. Master `L588`/`L2146`/`L10277-10279` specifies independence floor aligned with F4 depth table (CH2-T43 tests `required_independence: 2, independent_receipts: 1 -> MISSING`).
   - `src/sclass/product/lifecycle_p7.py:206` checks `evidence_digest != current_code_digest`, while T0 D-3 produces distinct digests (adapter `canonical_output` vs `t0_target.py` bytes). Master `L2147`/`L10285-10287` compares `dependency_digest_at_evaluation` vs `evidence_dependency_digest`.
   - **Options for CL ruling** (no silent change to both sides):
     - `PD-CH2-043`: (A) allow `required_floor == 0` for D0/D1 in `evaluate_pd_ch2_043` (keep `BUDGET_TABLE`); (B) fix `derive_independence_and_floor` to read `INDEPENDENCE_FLOOR_TABLE` / non-zero policy floor rather than `interruption_budget`.
     - `PD-CH2-044`: (A) compare target-binding digest on evidence against `current_code_digest` (separate `target_binding_digest` from `raw_result_digest` in T0 producer); (B) keep `evidence_digest == current_code_digest` honest `MISSING` until schema separates them.

8. **Conflict 8 — `CHECK_REGISTRY` dict length vs unique count & Appendix C `check_refs`**
   - `len(CHECK_REGISTRY)` is `144` (each of the 72 unique `CheckRecord`s is registered under both `check_id` and `check_name`). `audit_block6.py` reports `check_registry_count: 72`.
   - Verified all 4 Appendix C sample `check_refs` (`P4-ENTRY-APPLICABILITY`, `P5-INPUT-BINDING`, `P6-TESTS-FROZEN`, `P7-TEST-MATCH`) **exist** in the 72 unique `CheckRecord.check_name`s.

9. **Conflict 9 — `knowledge_pack_manifest.json` vs `tests/remediation/test_w7_schema_instances.py:257`**
   - `test_w7_schema_instances.py:257-270` validates a fixture matching Appendix A **without** `capabilities`. Adding `"capabilities"` to `required` inside `src/sclass/product/schemas/knowledge_pack_manifest.json` would break that test.
   - **Options**: (A, recommended) keep `knowledge_pack_manifest.json` byte-identical for Appendix A conformance and add product-layer extended schema `src/sclass/product/schemas/knowledge_pack_manifest_v1_ext.json` (documented in `docs/design/MASTER-ERRATUM-R35.md` and `product/SCHEMA-LEDGER.csv`); (B) edit `knowledge_pack_manifest.json` and update `test_w7_schema_instances.py` together.

10. **Conflict 10 — `t0_plan.py:21` vs Appendix A `supported_work_types`**
    - `t0_plan.py:21` allows `{"BUGFIX", "FEATURE", "REFACTOR", "MAINTENANCE", "SECURITY"}`; Appendix A allows `["FEATURE", "BUG_FIX", "REFACTOR", "MIGRATION_UPGRADE", "SPIKE_RESEARCH", "INCIDENT_HOTFIX", "MAINTENANCE"]`.
    - **Resolution per B7-R2**: single mapping function in `src/sclass/knowledge/work_types.py` (maps `BUGFIX` <-> `BUG_FIX`; rejects `SECURITY` as unmapped or requires CL ruling if `SECURITY` should map to `INCIDENT_HOTFIX`/`FEATURE`).

---

## 10. Blocks 0–6 Coupling & Integration Verification Matrix (Verified Against Base `a5cee98f`)

| Block | Subsystem / Seam | Exact Base File:Line | Block 7 Integration Contract & Verified Gap |
|---|---|---|---|
| **B0** | Master, Frozen Hashes, Allocation V4/V5 | `tools/b7_frozen_hashes.txt` (14 files); `product/MUST-ALLOCATION-V5.csv` (160 wired / 36 deferred) | `V1` enforces LF SHA-256 unchanged; `V14` keeps V4/V5 untouched; `tools/build_allocation_v6.py` generates V6 (`172`/`24`). |
| **B0** | Debt Ledger | `product/DEBT-LEDGER.csv` (34 rows, ends at `DEBT-22`) | Patched `B7-DEBT-IN-SCOPE.csv` now mirrors all 34 rows (no silently dropped open/partial rows). `DEBT-23` and `DEBT-24` added in PR 7a. |
| **B1** | Frozen Kernel Public API & No New EventTypes | `src/sclass/lifecycle/authority.py:68,99,135,190` (`validate_authority_bundle`, `make_policy_approval`, `activate_policy`, `record_approval`) | Activation/revocation MUST record via existing public kernel API (`accept_evidence` / `record_approval`), zero new `EventType`, zero `_submit_internal` calls (L3/PD-CH6-009). |
| **B2** | Gate Registry Dispatch (12 Block 7 MUSTs) | `src/sclass/product/registry_table.py:92,124-133,140` | All 12/12 MUSTs verified present with `status_in_registry='IMPLEMENTED'` and `single_dict_param=False`. Exact `param_names` match Part 4.2 verbatim (all `evaluate_*(..., *, authority)`). |
| **B2** | Downstream Invalidation (`PD-CH2-055`) | `src/sclass/product/producers/b2_ch2.py:352-363` (`produce_pd_ch2_055`) | Reuses existing `recomputation_key["dependency_digest"]` vs `authoritative_dependency_digest` + `active_stale_entries`; revoking a pack invalidates in-flight StepPacks via this exact path (7b-9). |
| **B2** | Audit Export (`knowledge` section & tamper hash) | `src/sclass/product/audit_export.py:296-325` (`export_audit_bundle`, `verify_and_load_bundle_dict`) | Top-level `body` currently has keys `schema_version, truncated, total_count, exported_count, sources, gates, bundle_sha256`; **PR 7e-4 adds top-level `"knowledge"`** included in `_compute_bundle_sha256(body)`. Tamper check hashes all keys except `bundle_sha256`. |
| **B2** | Replay & `rerun_bundle_gates` | `src/sclass/product/audit_export.py:355`, `src/sclass/product/replay.py:26,87,258` | `rerun_bundle_gates` must re-evaluate recorded pack gate inputs/outputs; `live == replay_1 == replay_2` verified on Linux/WSL. |
| **B2** | Check Registry (72 unique `CheckRecord`s) | `src/sclass/product/check_registry.py` (`len(CHECK_REGISTRY)==144`, 72 unique) | `knowledge/lint.py` (rank 7) receives the 72 check IDs/names by **injection** from callers (`lifecycle`/`cli`) to preserve strict DAG rank (`product=7, knowledge=7`). All 4 Appendix C sample `check_refs` exist in `check_registry`. |
| **B3** | Ed25519 Verification Primitive | `src/sclass/qualification/trust_keys.py:143` (`verify_ed25519_with_runtime`, rank 6) | Legal import from both `knowledge/trust.py` (rank 7) and `lifecycle/` (rank 9). Reuses frozen runtime `SQLiteKeyDirectory`. `governance/REGISTRY-TRUSTED-KEYS.json` stays empty (`[]`). |
| **B3** | Qualification Adapters & Capability Families | `src/sclass/qualification/adapters/*_adapter_v1.py` (10 adapters) | Exact `ADAPTER_CATEGORY` values verified: `jsonschema`=`"schema validators"`, `mypy`=`"type checkers"`, `pytest`/`coverage`=`"contract testers"`, `ripgrep`=`"repository-intelligence"`, `ruff`=`"L1_CLAIM_ONLY"`, `bandit`/`cyclonedx`/`gitleaks`/`pip_audit`=`"security/supply-chain"` (`EXTENSION_CATEGORIES`). **Gap noted for 7c-2**: NO adapter exists for `property` or `mutation-calibration` — `checks.json` must list both explicitly in `blocked_checks` (`BLOCK_APPLICABLE_CHECKS`). `qualified_adapters.json` stays `{}` (V14). |
| **B3** | 16-field OSS Qualification Record | `src/sclass/qualification/contract_constants.py:64-81` (`OSS_QUALIFICATION_FIELDS`) | Legal import from `knowledge/qualification.py` (rank 7 -> rank 6). Exactly 16 fields match Master §6.8 / `PD-CH6-014`. |
| **B4** | Sandbox Execution (`bwrap`) | `src/sclass/qualification/adapters/b6_common.py` (DEBT-21) | T0 rehearsal runs real `/usr/bin/bwrap` on Linux CI (`require_sandbox=True`). Block 7 adds no second sandbox. |
| **B5** | StepPack Compiler (`selected_skill_pack_digests` + `compiler_digest`) | `src/sclass/guidance/steppack.py:86-152` (`compile_canonical_step_pack`) | **Gap verified**: `steppack.py` records `compiler_version` (`L142`) and `selected_skill_pack_digests` (`L151`), **not** `compiler_digest`. PR 7b-10 / 7e-1 must add canonical `compiler_digest` derived from the compiler output/version config so `PD-CH6-012` (`compiler_digest_pinned`) and Exit Criterion E2 derive real pinned digests rather than asserting them. |
| **B5** | MCP Wire Handlers (`session_open`, `next_step`) | `src/sclass/mcp/wire/handlers.py:518-565, 618-660` | `_handle_next_step` passes `pinned_skills=self._pinned_skill_digests` (`L644`) into `self._step_pack_compiler`. **Gap verified**: `_handle_session_open` does not yet report pack resolution status or pinned digests, and `_handle_next_step` reads static `self._pinned_skill_digests` — PR 7e-2 wires dynamic resolver lookup + revocation invalidation check. |
| **B6** | T0 Product Flow, Plan Loader, `steppacks_b6.py`, `_verify_egm_manifest` | `src/sclass/lifecycle/run.py:99-124,746,1030`; `t0_plan.py:21`; `steppacks_b6.py:26-59` | Step 0 of `run_t0_product_flow` resolves packs before P0; `steppacks_b6.py` receives digests from resolver only; `_verify_egm_manifest` replaced by thin call into `sclass.knowledge` (no second implementation); `t0_plan.py:21` work types mapped via single `knowledge/work_types.py` helper. |
| **B6** | Block 6 Phase Packs Hardening (PR 7a) | `src/sclass/lifecycle/phases/p0.py..p11.py`; `src/sclass/cli/__init__.py:53-69`; `src/sclass/lifecycle/t0_inputs.py:1079` | Closes DEBT-17/18/19/20/22/23/24 and bandit category mismatch before layering Block 7 producers on top. |

### CL Rulings Applied (v2 / v3, 2026-12-30)

- **L33 (Verifier Ownership)**: The builder-edited `tools/b7_verify.py` copy from `4cbb6c07` is replaced byte-for-byte with CL's v2/v3 `b7_verify.py` (`c2e4285cea0c5631bcd0f636d7d5029339a75ae80b6b12e0909f0ac1f2a91f42`). Findings go here in §9; bundle and verifier are never edited by the builder.
- **Conflict 1 (`trust_tier`, B7-R12)**: `packs/python-backend/pack.json` uses `trust_tier: "CANDIDATE"`; S-Class ownership is in `provenance_refs` / `publisher_key_ref`.
- **Conflict 2 (`signature` absent, B7-R11)**: Absent `signature` yields `signature_missing` (never a pass); only `knowledge_pack_manifest_v1_ext.json` permits absence; Appendix A schema stays byte-identical.
- **Conflict 5 (Ed25519 reuse)**: Reuse `src/sclass/qualification/trust_keys.py:143` (`verify_ed25519_with_runtime`, rank 6).
- **Conflict 6 (bandit category, B7-R9)**: Pass `bandit_adapter_v1.ADAPTER_CATEGORY` (`"security/supply-chain"`); contract unchanged, stays honestly `False`.
- **Conflict 7 (DEBT-19 PD-CH2-043 / PD-CH2-044, B7-R7 / B7-R8)**: `PD-CH2-043` floor comes from F4 `INDEPENDENCE_FLOOR_TABLE` via `required_independence_dimensions(depth)` (`D0=0, D1=0, D2=2, D3=3, D4=4, D5=5`; `DEBT-25`), NOT `BUDGET_TABLE.interruption_budget`; evaluator accepts `required_floor >= 0`. `PD-CH2-044` compares dependency/target binding digests (separate `target_binding_digest` on evidence record, never raw adapter result vs code digest).
- **Conflict 9 (manifest schema, B7-R1)**: Keep `knowledge_pack_manifest.json` byte-identical; add `knowledge_pack_manifest_v1_ext.json` + `SCHEMA-LEDGER.csv` row + `docs/design/MASTER-ERRATUM-R35.md`.
- **Conflict 10 (work types, B7-R2 / B7-R10)**: Single mapping in `knowledge/work_types.py`; `BUGFIX` -> `BUG_FIX`; `SECURITY` rejected with a precise reason; `product/t0_plan.json` unchanged (`FEATURE`).
- **B7-R13 (PD-F5-004)**: `MASTER-ERRATUM-R34` `R34-01` is normative — missing/empty/zero/malformed `relevant_input_digests` returns `MISSING[PD-F5-004]` regardless of `pinned_evaluator_version`.
- **B7-R14 (DEBT-26..30)**: `DEBT-26` (TD-7 frozen runtime outer except) is NOT fixed in Block 7 (needs E-RUN decision); `DEBT-27..30` scheduled per ledger rows.

### v3 Bundle SHA-256 Manifest (`BLOCK7-BRIEF-BUNDLE.zip`, 11/11 verified)
```text
405c55bd713d0188fffe1a8b8aa304503a56f809b63e9bd84a522c607b2e63bd  B7-API-SURFACE-B0-6.txt
c8bfbf83dfc941d48b525814bc389d904506baea3fcc4f8df5ed6e3267f0c8af  B7-BRIEF-STANDARD.md
4264d41fe37eca664c1f4e66c0d846f392e91a10f9c9d523d0a7d12969e3b8c1  B7-DEBT-IN-SCOPE.csv
ed97671c341fc348427f5f1f9284364cfdb76c0bd5e9ddf4869cf60cca490581  B7-DEBT-ROWS-TO-ADD.csv
1b10adf853eaeaedd5d5d584a2123c4efc80ed50d5857ada4b8317d0b84f2b88  B7-FROZEN-HASHES.txt
46bae582b73427cb035d16a3ed94e8f8ba94a98a76942523e970a96f318056b3  B7-MASTER-CH6-PROSE.md
a7ed9527be751e048f0e043834751cc6ddc9acd0eac3ab1a1f9a921bb8a09285  B7-MASTER-EXTRACTS.md
a7e785468bc94326d1e3027e224cfdfeeaff5c2d79bfd0b1b76cf5bba511dea5  B7-MUSTS-GROUNDING.csv
deb5fba8cdf2de2bab5715264d0fc5bb055bb635f2bd9b18252bf14d60d9419a  B7-WI-014-ENGINE-MEMO.md
730ddd197c60d9812797fab768ce8c24a00daa958b5496699064a39842281632  S-CLASS-RULES-FOR-BUILDERS.md
c2e4285cea0c5631bcd0f636d7d5029339a75ae80b6b12e0909f0ac1f2a91f42  b7_verify.py
```

---

## v3 Deltas (verified at base `a5cee98fb027456a4860805dbdb94cb8b88dec45`)

- **L34 / L35 & `7a-9`**: New repo-wide literal-fact sweep `tools/b7_literal_sweep.py` scanning `src/sclass/**/*.py` for digest literals, hardcoded evidence verdicts/booleans/numerics, `a or constant` fallbacks, and reader/writer key mismatches; tests read real writer outputs (no override dicts).
- **`7a-0`**: Append 8 debt rows `DEBT-23..DEBT-30` from `B7-DEBT-ROWS-TO-ADD.csv` to `product/DEBT-LEDGER.csv` (LF CSV) before code edits.
- **`7a-10(A)` (PD-CH3-011)**: Verified `src/sclass/product/producers/b3_qualification.py:148` reads `rec.get("qualification_status")` while `src/sclass/qualification/adapter_registry.py:83,156` stores `"status"`.
- **`7a-10(B)` (`b2_f4_f8.py`)**: Verified `src/sclass/product/producers/b2_f4_f8.py:123-144` (`_ceremony_evidence`) and `:206-226` (`_determinism_evidence`) hardcode decision-bearing values (`ddl_present=True`, `budget_exhausted=False`, `checks=[...]`, `timeout_ms=5000`, `elapsed_ms=100`, `relevant_input_digests=["sha256:"+"1"*64]`, `kernel_execution_gate="ALLOW"`).
- **`7a-10(C)` (PD-F5-004, B7-R13)**: Verified `src/sclass/product/registry_adapters.py:940-943` accepts omitted `relevant_input_digests` when `pinned_evaluator_version` is present, and `src/sclass/product/gate_evaluator.py:300` coerces `None` to `()`. Enforce `MASTER-ERRATUM-R34` `R34-01`.
- **`7a-10(D)` (`trust_keys.py`)**: Verified `src/sclass/qualification/trust_keys.py:94` calls `is_valid_sha256_hex(pub_hex, allow_zero=True)`. Reject all-zero public keys (`allow_zero=False`).
- **`7b-3`**: Reject all-zero and unknown publisher keys before calling the Ed25519 primitive.
- **`7e-2`**: Compute real `compiler_digest` from `src/sclass/guidance/steppack.py`; replace literal `config_digest` / fixed versions at `src/sclass/intelligence/compiler.py:424,433,445`; remove default pins `("sha256:"+"1"*64,)` / `("sha256:"+"2"*64,)` at `src/sclass/mcp/wire/handlers.py:130-131`.
- **`7e-5`**: Verified real symbols in `src/sclass/product/workspace_producers.py`: `promote_with_rollback_evidence` (`:128`), `check_before_continue` (`:216`), `check_and_merge` (`:271`), `AstRepositoryIntelligenceIndex` (`:346`), `evaluate_budget_and_retry` (`:458`). Correct `PD-CH8-009..013` `producer_ref` in V6 only (V4/V5 untouched).
- **`B7-R14`**: `DEBT-26` (TD-7 frozen runtime `20-RUNTIME/sclass_runtime_v6_0_1.py`) deferred to E-RUN decision; `DEBT-27..30` scheduled per ledger rows.
