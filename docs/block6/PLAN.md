# Block 6 — Walking Skeleton (PASS 1, T0 Vertical Slice) — T1 PLAN

Status: **PLAN CHECKPOINT (Task 0.8)** — awaiting CL `PLAN OK` (or correction list) before any `src/` or `tests/` code is written.

- **Repo**: `github.com/ak-bharadwaj/S-class`
- **Integration branch**: `integration-r30-b1`
- **Pinned base SHA**: `f12037de737b28b381a82865a29fbd902dfca0be` (merge of PR #101)
- **Pinned base tree**: `10ef15f646aede5fe262199b8c2c8b1035d49e23`
- **Working branch**: `b6a-producers` (PR stack: `6a -> 6b -> 6c -> 6d -> 6e`, each targeting `integration-r30-b1`; never merged/rebased/force-pushed by builder)
- **CI at base**: `11/11` check-runs `completed/success`; `tools/ci_skip_detector.py` `run_id=52088571299`, `all_zero_skips=true` (M5 `29/0`, M6 `1/0`, all 6 Verification jobs `4377/0`)
- **Environment for Task 0 verification**: WSL2 Ubuntu Linux (`Linux-6.6.114.1-microsoft-standard-WSL2-x86_64`), CPython `3.12.16` (`~/sclass-venv/bin/python`), `/usr/bin/bwrap` present. Windows host runs are ENV only, never evidence (L15).

---

## 1. Scope Boundary & Layering

### 1.1 Targets
- **45 MUSTs** (verified 45 vs 45, empty diff against `product/MUST-ALLOCATION-V4.csv`):
  - `WI-200` (6): `PD-CH2-056`, `PD-CH2-057`, `PD-F1-004`, `PD-F7-003`, `PD-F7-004`, `PD-F7-006`
  - `WI-210` (17): `PD-CH2-013..018`, `PD-CH2-020..026`, `PD-CH2-028`, `PD-CH2-029`, `PD-CH2-031`, `PD-CH2-032`
  - `WI-220` (18): `PD-CH2-033..048`, `PD-CH2-050`, `PD-CH4-002`
  - `WI-230` (1): `PD-CH2-051`
  - `WI-240` (1): `PD-CH2-052`
  - `WI-250` (2): `PD-CH2-053`, `PD-CH2-054`
  - Class mix: `E=8`, `M=22`, `M/E=9`, `M/E/J=4`, `M/J=2`
- **72 phase sub-checks**: `src/sclass/product/check_registry.py:get_registry()` returns `72` (unchanged).
- **Target allocation V5**: `product/MUST-ALLOCATION-V5.csv` with `wired=160`, `deferred=36` (V4 currently `wired=115`, `deferred=81`, `total=196`).

### 1.2 Files NEVER Touched
- All 13 frozen files in `00-SPEC/`, `10-CONFORMANCE/`, `20-RUNTIME/` + `docs/design/S-CLASS-v6.0.2-MASTER-PRODUCT-DESIGN.md` (14 hashes in `tools/b6_frozen_hashes.txt`, enforced by V1/V2).
- `product/qualification/qualified_adapters.json` (must remain `{"adapters": {}}`, L21).
- `governance/REGISTRY-TRUSTED-KEYS.json` (must remain `trusted_keys: []`, OWNER-DECISION I).
- `tools/b6_verify.py`, `tools/b6_frozen_hashes.txt`, `tools/b6_musts_grounding.csv` (copied verbatim from bundle; not edited).
- Existing frozen tests, `tools/gates/*`, `.github/*` (unless explicitly authorized by CL; none planned).
- Any protected path not listed under a PR below (only expected protected-path edit: `tests/guards/test_mutation_sweep_results_guard.py` row count when new mutation rows are added, flagged `OWNER-MERGE`).

### 1.3 Layering (`tools/closure/audit_import_dag.py`)
- Add `"lifecycle": 9` to `PACKAGE_LAYER_RANK` at `tools/closure/audit_import_dag.py:16-35` (above `guidance: 8`, below `mcp: 10`, shared rank `9` with `intelligence`).
- `sclass.lifecycle` may import `product` (7), `guidance` (8), `qualification` (6), `verification` (5), `workers` (4), `workspace` (3), `config`/`adapters`/`security` (2), `reference_impl` (1).
- `sclass.mcp` (10) may import `lifecycle` (9).
- Zero import-time cycles, zero `rank_violations`, zero imports of `_submit_internal` in `src/sclass/lifecycle/`. Any lazy import is recorded in `product/LAZY-IMPORT-LEDGER.csv`.

---

## 2. Verbatim Spec / Semantics / Runtime / Product Quotes (`file:line`)

### 2.1 6a-2 Required Verbatim Definitions

**`TargetSnapshot` and `target_snapshot_digest`** (`10-CONFORMANCE/sclass_semantics_v6_0_1.py:164-186`):
```python
class TargetSnapshot:
    snapshot_id: str
    workspace_id: str
    repository_identity_digest: Digest
    workspace_state_digest: Digest
    dependency_lock_digest: Optional[Digest]
    generated_state_digest: Optional[Digest]
    untracked_manifest_digest: Digest
    environment_digest: Digest
    toolchain_digest: Digest
    external_state_reference_digests: tuple[Digest, ...]
    dependency_digests: FrozenMap                  # dependency key -> exact current digest
    target_policy_version: str
    created_at: UtcInstant

def target_snapshot_digest(snapshot: TargetSnapshot) -> Digest:
    """Canonical identity of the complete immutable target snapshot."""
    return digest("sclass/target-snapshot/v1", (
        snapshot.snapshot_id, snapshot.workspace_id, snapshot.repository_identity_digest,
        snapshot.workspace_state_digest, snapshot.dependency_lock_digest, snapshot.generated_state_digest,
        snapshot.untracked_manifest_digest, snapshot.environment_digest, snapshot.toolchain_digest,
        snapshot.external_state_reference_digests, dependency_map_digest(snapshot.dependency_digests),
        snapshot.target_policy_version, snapshot.created_at))
```

**`canonical_current_state_binding`** (`10-CONFORMANCE/sclass_semantics_v6_0_1.py:4794-4810`):
```python
def canonical_current_state_binding(state: EngineeringState, execution_generation: int, governing_budget_lineage_id: str) -> StateBinding:
    if state.objective is None or state.work_graph is None or state.target_snapshot is None or state.causal_frontier is None:
        raise ValueError("complete canonical state binding requires objective/workgraph/target/frontier")
    if not governing_budget_lineage_id:
        raise ValueError("governing budget lineage is required")
    return StateBinding(
        state.workspace_id,
        state.objective.revisions[-1].revision_id,
        state.work_graph.revision_id,
        state.policy_version,
        state.workspace_snapshot_id,
        target_snapshot_digest(state.target_snapshot),
        digest("sclass/causal-frontier/v1",state.causal_frontier),
        governing_budget_lineage_id,
        execution_generation,
        state.causal_frontier.authorization_epoch,
        state.event_head_hash)
```

**TD-32 Acceptance Criteria** (`docs/design-notes/BLOCK6-INHERITED-INTEGRATION.md:39-48`):
> 1. Canonical snapshot/frontier/lineage events are produced by real Block 6
>    collectors and persisted in the `ControlPlane` event stream.
> 2. `resolve_state_binding_provenance(st)` returns a `VERIFIED` / resolved
>    provenance object whose digests match the committed event stream (zero
>    placeholder or zero digests).
> 3. `tests/e2e/test_cross_block_trace.py` asserts resolved provenance on the
>    populated path while keeping a negative test asserting `BLOCKED`
>    (`MISSING_CANONICAL_TARGET_SNAPSHOT`) when those canonical records are absent.

**`resolve_state_binding_provenance` key lines** (`src/sclass/guidance/provenance.py:101-163`):
- Requires non-empty `state.workspace_snapshot_id` (`L106-107`), `state.target_snapshot` (`L108-109`), `state.causal_frontier` (`L110-111`), `state.objective.revisions` (`L102-103`), `state.work_graph.revision_id` (`L104-105`), nonzero `state.event_head_hash` (`L112-113`), and unambiguous `governing_budget_lineage_id` (`L115-117`).
- Calls `S.canonical_current_state_binding(state, execution_generation, lineage_id)` (`L140`).
- Returns `StateBindingProvenance(status="SOURCED", ..., reason_code="OK", ...)` (`L153-163`).

**Reducer snapshot/frontier handlers** (`10-CONFORMANCE/sclass_semantics_v6_0_1.py:3728-3731, 3854-3864`):
- `VERIFIED_WORKSPACE_DELTA_RECORDED` (`L3728-3731`) updates `verified_deltas`, `target_snapshot`, `target_snapshots`, **NOT** `workspace_snapshot_id`.
- `WORKSPACE_ROLLED_BACK` (`L3854-3859`) updates `workspace_snapshot_id = obj.snapshot_id`, `target_snapshot = obj`, `target_snapshots`, and marks evidence invalidations.
- Any event carrying `governing_budget_lineage` (`L3860-3861`) or `causal_frontier` (`L3862-3864`) updates those maps/fields (specifically `AUTHORIZATION_GRANTED` per `L3149`).

### 2.2 Public APIs Called Across PRs 6a–6e (exact `file:line` from `inspect`)
- `SClassControlPlane.submit` | `20-RUNTIME/sclass_runtime_v6_0_1.py:1160` | `def submit(self, command: 'Command') -> 'CommandResult'`
- `SClassControlPlane.authorize_work_node` | `20-RUNTIME/sclass_runtime_v6_0_1.py:1166` | `def authorize_work_node(self, command: 'Command') -> 'CommandResult'`
- `SClassControlPlane.accept_evidence` | `20-RUNTIME/sclass_runtime_v6_0_1.py:1229` | `def accept_evidence(self, command: 'Command') -> 'CommandResult'`
- `SClassControlPlane.record_assessment` | `20-RUNTIME/sclass_runtime_v6_0_1.py:1233` | `def record_assessment(self, command: 'Command') -> 'CommandResult'`
- `SClassControlPlane.satisfy_obligation` | `20-RUNTIME/sclass_runtime_v6_0_1.py:1237` | `def satisfy_obligation(self, command: 'Command') -> 'CommandResult'`
- `SClassControlPlane.execute_authorized_work` | `20-RUNTIME/sclass_runtime_v6_0_1.py:1315` | `def execute_authorized_work(self, request: 'AuthorizedWorkRequest', argv: 'Sequence[str]', *, allow_write: 'bool' = False, allow_network: 'bool' = False, env: 'Optional[Mapping[str, str]]' = None, timeout_ms: 'int' = 30000, max_output_bytes: 'int' = 1000000) -> 'ExecutionOutcome'`
- `SClassControlPlane.register_retry_budget_canonical` | `20-RUNTIME/sclass_runtime_v6_0_1.py:1362` | `def register_retry_budget_canonical(self, workspace_id: 'str', budget: 'RetryBudget', *, now: 'Optional[UtcInstant]' = None) -> 'RetryBudget'`
- `SClassControlPlane.consume_retry_canonical` | `20-RUNTIME/sclass_runtime_v6_0_1.py:1389` | `def consume_retry_canonical(self, workspace_id: 'str', budget_id: 'str', failure_fingerprint: 'Digest', *, now: 'Optional[UtcInstant]' = None) -> 'RetryBudget'`
- `SClassControlPlane.issue_nonce` | `20-RUNTIME/sclass_runtime_v6_0_1.py:1523` | `def issue_nonce(self, workspace_id: 'str', audience: 'str', request_digest: 'Digest', expires_at: 'UtcInstant', nonce: 'Optional[str]' = None) -> 'str'`
- `SClassControlPlane.atomic_reserve_and_consume_nonce` | `20-RUNTIME/sclass_runtime_v6_0_1.py:1528` | `def atomic_reserve_and_consume_nonce(self, workspace_id: 'str', audience: 'str', nonce: 'str', request_digest: 'Digest', authorization_lease_id: 'str', execution_lease_id: 'str', lineage_id: 'str', amount: 'ResourceBudget', expires_at: 'UtcInstant')`
- `registry.evaluate` | `src/sclass/product/registry.py:300` | `def evaluate(must_id: 'str', evidence: 'Mapping[str, object] | None', *, authority: 'object | None' = None) -> 'GateOutput'`
- `registry.evaluate_phase_aggregate_gate` | `src/sclass/product/registry.py:460` | `def evaluate_phase_aggregate_gate(phase_group: 'str', payload: 'Mapping[str, Any]', *, authority: 'object | None' = None) -> 'Any'`
- `check_registry.get_registry` | `src/sclass/product/check_registry.py:159` | `def get_registry() -> 'Dict[str, CheckRecord]'`
- `audit_export.export_audit_bundle` | `src/sclass/product/audit_export.py:143` | `def export_audit_bundle(...) -> 'Dict[str, Any]'`
- `audit_export.verify_and_load_bundle_dict` | `src/sclass/product/audit_export.py:313` | `def verify_and_load_bundle_dict(bundle: 'Mapping[str, Any]') -> 'Dict[str, Any]'`
- `steppack.compile_canonical_step_pack` | `src/sclass/guidance/steppack.py:83` | `def compile_canonical_step_pack(...) -> 'CompiledStepPackResult'`
- `facts.verify_facts_row` | `src/sclass/qualification/facts.py:189` | `def verify_facts_row(row: 'Mapping[str, Any]', *, as_of: 'Optional[str]' = None, freshness_days: 'int' = 30, requirements: 'Optional[Sequence[str]]' = None) -> 'FactsVerificationResult'`
- `sandbox_runner.run_sandbox_install` | `src/sclass/qualification/sandbox_runner.py:211` | `def run_sandbox_install(lock_path: 'pathlib.Path | str', transcript_path: 'pathlib.Path | str', *, find_links: 'Optional[pathlib.Path | str]' = None, no_index: 'bool' = True, use_bwrap: 'Optional[bool]' = None, timeout_s: 'int' = 120) -> 'SandboxInstallResult'`
- `conformance_runner.run_conformance_suite` | `src/sclass/qualification/conformance_runner.py:250` | `def run_conformance_suite(...) -> 'ConformanceSuiteResult'`
- `record_generator.generate_qualification_record` | `src/sclass/qualification/record_generator.py:87` | `def generate_qualification_record(...) -> 'Dict[str, Any]'`
- `record_generator.verify_qualification_record` | `src/sclass/qualification/record_generator.py:256` | `def verify_qualification_record(record: 'Mapping[str, Any]') -> 'Tuple[bool, str]'`

---

## 3. Per-PR Plan (6a..6e)

All new test files live in `tests/block6/` (except the existing `tests/e2e/test_cross_block_trace.py` update required by TD-32 #3). ZERO kernel mocks (L1), public API only (L3), exact `type(x) is bool`/`str` validation (L12), fail-before recorded for every new test/guard (L16), mutation sweep + ledger sync on every PR (L13, L14).

### PR 6a — Canonical Producers & Authority Wiring (`b6a-producers`)
Files NOT touched: frozen files, `product/qualification/*`, `src/sclass/product/*` evaluators, `src/sclass/guidance/*`.
Existing files touched: `tools/closure/audit_import_dag.py` (`"lifecycle": 9`), `tests/e2e/test_cross_block_trace.py` (TD-32 #3), ledgers per L13 (`product/MUTATION-SWEEP-RESULTS.csv`, `product/MUTATION-EQUIVALENTS.csv`, `product/STATE-TRUTH-AUDIT.csv`, `product/LAZY-IMPORT-LEDGER.csv`, `product/SCHEMA-LEDGER.csv`, `product/COVERAGE-EXCEPTIONS.csv`, `product/TEST-QUALITY-AUDIT.csv`, `product/DEBT-LEDGER.csv`, `docs/` counts via `tools/gen_docs_counts.py --write`, `tests/guards/test_mutation_sweep_results_guard.py` row count flagged `OWNER-MERGE`).

| Task | Files Created / Touched | Tests Added (`tests/block6/...`) | Proves / L-Rules |
| --- | --- | --- | --- |
| **6a-1** AuthorityBundle & policy activation | `src/sclass/lifecycle/__init__.py`, `src/sclass/lifecycle/authority.py`, `tests/helpers/block6_authority.py` (test-only banner, ephemeral Ed25519 keys) | `test_6a_authority.py`: `test_activate_policy_positive_replay_equal`, `test_activate_policy_missing_fields_raise`, `test_activate_policy_unsigned_denied`, `test_activate_policy_wrong_signer_denied`, `test_activate_policy_unknown_principal_denied`, `test_activate_policy_revoked_verifier_later_activation`, `test_activate_policy_alias_double_count_one_approver`, `test_activate_policy_malformed_map_rejected`, `test_activate_policy_empty_key_rejected`, `test_activate_policy_stale_head_rejected` | L1, L3, L11, L12, L16 |
| **6a-2** Workspace snapshotter (closes TD-32) | `src/sclass/lifecycle/collectors/__init__.py`, `src/sclass/lifecycle/collectors/snapshot.py`, `tests/e2e/test_cross_block_trace.py` | `test_6a_snapshot.py`: `test_snapshot_deterministic_real_git_worktree`, `test_snapshot_emits_and_resolves_td32_provenance`, `test_snapshot_tampered_byte_stale_refused`, `test_snapshot_symlink_escape_rejected`, `test_snapshot_added_file_after_snapshot_detected`, `test_snapshot_absent_stays_blocked_missing_canonical_target_snapshot`, `test_snapshot_non_regular_file_rejected`, `test_snapshot_wrong_type_inputs_rejected`; plus `tests/e2e/test_cross_block_trace.py::test_cross_block_trace_e2e_populated_provenance` (keeps negative `MISSING_CANONICAL_TARGET_SNAPSHOT`) | TD-32 #1–3, L2, L3, L12 |
| **6a-3** Authorization collector | `src/sclass/lifecycle/collectors/authorization.py` | `test_6a_authorization.py`: `test_authorize_auto_applied_real_path`, `test_authorize_non_auto_applied_real_path`, `test_authorize_unsigned_denied`, `test_authorize_expired_key_denied`, `test_authorize_wrong_node_denied`, `test_authorize_stale_head_denied`, `test_authorize_replayed_command_id_different_content_denied`, `test_authorize_actor_without_authority_denied`, `test_authorize_tampered_decision_digests_denied`, `test_authorize_caller_supplied_frontier_or_lineage_denied` | L1, L2, L3, L12 |
| **6a-4** Canonical digest collectors (TD-30 32 MUSTs) | `src/sclass/lifecycle/collectors/digests.py` (sole digest emitter) | `test_6a_digests.py`: `test_digest_helper_canonical_sha256_64hex`, `test_digest_helper_rejects_wrong_types_and_str_subclass`, `test_td30_emitted_digests_zero_placeholder_or_opaque_scan` | TD-30, L11, L12 |
| **6a-5** Raw-artifact content-addressed store | `src/sclass/lifecycle/collectors/raw.py` | `test_6a_raw_store.py`: `test_raw_store_content_addressed_roundtrip`, `test_raw_store_tampered_byte_fails_verify`, `test_raw_store_path_traversal_rejected`, `test_raw_store_missing_digest_fails_closed` | 6e-3 prereq, L11, L12 |
| **6a-6** Guard status proof (revert-mutant proof) | No `src/` edit unless a gap is found (then KF/STOP) | `test_6a_guard_gaps.py`: `test_zero_digest_guard_str_subclass_rejected`, `test_zero_digest_guard_mapping_key_rejected`, `test_zero_digest_guard_bytes_rejected` (each verified with revert-mutant) | L16 |
| **6a-7** PR 6a closure | Ledger sync (L13) | `test_6a_real_path.py`: `test_6a_real_path_activate_snapshot_authorize_replay_equal` | L2, L3, L13, L23 |

- **Bypass list & default/fallback/except closure (6a)**:
  - `AuthorityBundle`: every field defaults to `None`; missing/empty/wrong-type raises `MissingAuthority` (no default key, no key generation in `src/`).
  - `snapshot.py`: rejects symlinks escaping worktree root, non-regular files (FIFOs/sockets/devices), empty paths, non-`str` subclasses; never swallows `OSError`/`UnicodeDecodeError` — propagates typed collection error -> `MISSING`.
  - `authorization.py`: rejects caller-supplied `causal_frontier`/`governing_budget_lineage`/`state_binding_digest`; enforces exact `ActorKind.HUMAN` + signature match + policy approval maps; no fallback approver.
  - `digests.py`: sole digest constructor emitting `"sha256:" + 64 lowercase hex`; rejects `bytes` subclasses, `str` subclasses, `bool` for `int`, zero digests.
  - `raw.py`: verifies `sha256(bytes) == digest` on read; rejects `..`/absolute paths/symlinks inside evidence dir; missing file raises `RawArtifactMissing`.

### PR 6b — Engine Adapters Through the Factory (`b6b-adapters`, base = 6a head)
Engines per WI-014 memo (`4.4`): `pytest`, `coverage.py`, `mypy`, `ripgrep`, `bandit`, `pip-audit`, `cyclonedx-bom`, `jsonschema` (finish record), `ruff` (L1 claim only, never gate evidence), `gitleaks` (optional L1; facts UNVERIFIED if unavailable).
NOT used in Block 6 (memo overrides roadmap): Tree-sitter, ast-grep, Hypothesis (dev-only), cosmic-ray (D3+ -> MISSING), Semgrep, pr-agent.
Files NOT touched: `product/qualification/qualified_adapters.json` (stays `{}`), frozen files.

| Task | Files Created / Touched | Tests Added (`tests/block6/...`) | Proves / L-Rules |
| --- | --- | --- | --- |
| **6b-1** Facts capture at grant time | `product/qualification/facts/<engine>/*` (raw JSON + `.sha256`), `tools/b6_capture_facts.py` | `test_6b_facts_and_locks.py`: `test_facts_files_present_hashed_and_fresh_or_unverified` | L21, L22 |
| **6b-2** Hash-locked installs | `product/qualification/locks/<engine>.txt` (`--require-hashes`), licence/obligations metadata | `test_6b_facts_and_locks.py`: `test_lockfiles_require_hashes_no_floating_versions` | L20, L21 |
| **6b-3** Adapter modules (template: `jsonschema_adapter_v1.py`) | `src/sclass/qualification/adapters/{pytest,coverage,mypy,ripgrep,bandit,pip_audit,cyclonedx,ruff}_adapter_v1.py` (+ `gitleaks_adapter_v1.py` optional) + matching `*_reference.py` oracles | `test_6b_adapters_bwrap.py`: real-bwrap (`require_sandbox=True`) execution, structured parsing (JUnit XML, coverage JSON, mypy JSON, rg `--json`, bandit JSON, pip-audit JSON, CycloneDX JSON, ruff JSON claim), identity binding (tool+version+binary digest, input digest, snapshot digest, env digest), missing-binary/timeout/crash -> `MISSING` | L2, L12, L20, L21 |
| **6b-4** Conformance A1/A2/A3 + malformed + >=10 negatives/engine | `src/sclass/qualification/adapters/*` | `test_6b_conformance.py`: parametrized per engine covering A1 pass/fail oracle, A2 seeded accept-all liar caught, A3 stale snapshot digest invalidated, malformed/truncated/empty JSON/XML, exit-0 liar tool ("all passed" with failing JUnit, "0 errors" with mypy JSON errors, empty coverage, valid output wrong digest, wrong protocol version, duplicate JSON keys) | L12, L16, L21 |
| **6b-5** 16-field qualification records | `product/qualification/records/<engine>.json` (generated via `record_generator`; `reviewer_reference=UNVERIFIED`; level L1/UNQUALIFIED-CANDIDATE) | `test_6b_records.py`: `test_records_verify_schema_and_qualified_adapters_remains_empty` | L21, L22 |
| **6b-6** Rehearsal registry helper (tests-only) + real-path closure | `tests/helpers/b6_rehearsal_registry.py` (banner comment, temp dir only, tags `authority_mode="REHEARSAL"`) | `test_6b_real_path.py`: `test_rehearsal_export_rejected_by_production_verifier`, `test_engine_table_script_zero_blanks` | L11, L21, L23 |

- **Bypass list & default/fallback/except closure (6b)**:
  - Exit code alone never yields PASS/SATISFIED; adapter parses structured output strictly (`object_pairs_hook` rejects duplicate keys; rejects `NaN`/`Infinity`).
  - Missing binary, timeout, truncated output, wrong digest, or network failure returns structured `MISSING` — never `SATISFIED` and never silent `except Exception: return OK`.
  - `ruff` adapter emits `claim_class="L1_CLAIM"` only; any attempt to treat ruff claim as gate evidence fails closed.
  - `bwrap` runs with `require_sandbox=True` on Linux; zero skips allowed.

### PR 6c — W1 + W2 Packs, P0–P4 (`b6c-w1w2`, base = 6b head)
Covers **23 MUSTs**: WI-200 (6): `PD-CH2-056`, `PD-CH2-057`, `PD-F1-004`, `PD-F7-003`, `PD-F7-004`, `PD-F7-006`; WI-210 (17): `PD-CH2-013`, `PD-CH2-014`, `PD-CH2-015`, `PD-CH2-016`, `PD-CH2-017`, `PD-CH2-018`, `PD-CH2-020`, `PD-CH2-021`, `PD-CH2-022`, `PD-CH2-023`, `PD-CH2-024`, `PD-CH2-025`, `PD-CH2-026`, `PD-CH2-028`, `PD-CH2-029`, `PD-CH2-031`, `PD-CH2-032`.
Files created:
- `src/sclass/lifecycle/phases/__init__.py`, `p0.py`, `p1.py`, `p2.py`, `p3.py`, `p4.py`
- `src/sclass/lifecycle/steppacks_b6.py` (deterministic StepPack inputs for P0–P4, Appendix B)
- `src/sclass/lifecycle/schemas_b6.py` (Appendix A JSON Schema validation via jsonschema adapter / kernel validator)
- `docs/block6/PACK-W1.md`, `docs/block6/PACK-W2.md` (PK2 engine tables + PK6 VS Code MCP E0/E1/E2 honest declaration + PK8 check/MUST tables)
- `tests/block6/test_6c_p0_p4_musts.py` — for EVERY one of the 23 MUSTs, 5 test cases: (a) real-path happy, (b) Master gaming fixture -> exact `MISSING[<ID>]` (or R34 pinned token), (c) per-field omitted-evidence `MISSING`, (d) type-confusion/zero-digest rejected, (e) replay digest equal; plus dual-mode tests for engine-bound MUSTs (`PD-F1-004`, `PD-F7-003`, `PD-F7-004`, `PD-F7-006`, `PD-CH2-056`, `PD-CH2-057`): `SATISFIED` with rehearsal grant, `MISSING`/`BLOCKED` with no grant.
- `tests/block6/test_6c_real_path.py` — full P0->P4 real-path run on a fixture repo through public API, ending with verified audit export + equal replay digest.
- `tests/block6/test_6c_steppack_determinism.py` — identical bytes on two runs, budget overflow -> `MISSING`.
- **PK1–PK8 mapping**: PK1 phase modules `p0..p4.py` calling `registry.evaluate` / `evaluate_phase_aggregate_gate` only; PK2 tables in `PACK-W1.md`/`PACK-W2.md`; PK3 adapters from 6b; PK4 `steppacks_b6.py`; PK5 real-producer Appendix F fixtures in `test_6c_p0_p4_musts.py`; PK6 VS Code MCP config note (stdio `--expose-v1-tools`, honest E0/E1/E2); PK7 deferred (Block 8); PK8 docs.
- **Bypass list & default/fallback/except closure (6c)**:
  - Absent qualified adapter -> `MISSING` (never default pass; no `is_f10_qualified=True` shortcut).
  - Absent human `ApprovalRecord` on J-class checks -> `BLOCKED_ON_HUMAN`.
  - Unknown/undecidable invariant (`PD-CH2-020`, `PD-CH2-025`) -> `MISSING`/`BLOCKED_ON_HUMAN`; human review cannot waive absent analysis.
  - Explicit `mode` validation (`planned|realized`) for F6 calls, exact `type(x) is bool`/`str` on every evidence field.

### PR 6d — W3–W6 Packs, P5–P11 (`b6d-w3w6`, base = 6c head)
Covers **22 MUSTs**: WI-220 (18): `PD-CH2-033..048`, `PD-CH2-050`, `PD-CH4-002`; WI-230 (1): `PD-CH2-051`; WI-240 (1): `PD-CH2-052`; WI-250 (2): `PD-CH2-053`, `PD-CH2-054`.
Files created:
- `src/sclass/lifecycle/phases/p5.py`, `p6.py`, `p7.py`, `p8.py`, `p9.py`, `p10.py`, `p11.py`
- `src/sclass/lifecycle/ast_matcher.py` (kernel-owned stdlib-`ast` pattern matcher for P8, per WI-014 memo overriding ast-grep)
- `src/sclass/lifecycle/import_graph.py` (kernel-owned `ast` import graph for P11 change impact; fallback/companion to networkx/pydeps)
- `docs/block6/PACK-W3.md`, `docs/block6/PACK-W4.md`, `docs/block6/PACK-W5.md`, `docs/block6/PACK-W6.md`
- `tests/block6/test_6d_p5_p11_musts.py` — (a–e) per MUST across all 22 MUSTs, including R34 tokens (`MISSING[PD-CH2-050]` for nondeterministic `[PASS, FAIL]`; `PD-CH2-053` combined `DENIED` -> `GateState.MISSING` with `explain.combined="DENIED"`, `explain.action_result="BLOCKED"`).
- `tests/block6/test_6d_real_path.py` — full P5->P11 real-path run on fixture repo with:
  - P5 real valid red from JUnit XML + invalid-red rejections (import error, collection error, timeout -> NOT valid red) + `P5-FIRST` event-order enforcement
  - P6 real bwrap execution against authorized lease; out-of-scope write -> `BoundaryViolation` -> `MISSING`; `P6-TESTS-FROZEN` and `P6-DELTA-AUTH`
  - P7 green bound to exact same `TestInputSet` digest as P5 red; pytest+coverage+mypy via adapters; `P7-INDEPENDENCE` via `record_assessment`/`accept_evidence` with `verifier_profiles`; D3+ request -> `MISSING` (no mutation adapter in PASS 1)
  - P8 bounded repair loop using `register_retry_budget_canonical`/`consume_retry_canonical` + budget exhaustion -> `BLOCKED`/`MISSING` (never `SATISFIED`)
  - P9 Bandit adapter + review claim ledger + EGM advisory-only + `P9-HARDENING` `MISSING` when category 7 adapter unavailable
  - P10 pip-audit + cyclonedx-bom + `ReleaseEvaluation` (`DENIED` -> `GateState.MISSING` + explain per R34-05/06) + rollback evidence (`provenance == ()` per DEBT-15)
  - P11 signal identity + change impact + invalidation test (edit tracked file after P7 -> P7/P9/P10 evidence stale -> `MISSING` until re-verified)
- **Bypass list & default/fallback/except closure (6d)**:
  - Red run caused by import/collection error or timeout cannot earn `P5-RED-VALID`.
  - P7 green with mismatched `TestInputSet` digest fails `P7-TEST-MATCH`.
  - P8 retry loop has hard budget from frozen `RetryBudget`; cannot loop forever or fake `SATISFIED` on exhaustion.
  - Combined kernel `DENIED` at P10 is never overridden; no new `GateState` enum member added.

### PR 6e — T0 Vertical Slice, Integration & Closure (`b6e-t0`, base = 6d head)
| Task | Files Created / Touched | Tests / Checks |
| --- | --- | --- |
| **6e-1** T0 orchestrator + CLI + target patch | `src/sclass/lifecycle/run.py`, `src/sclass/lifecycle/t0_target.py` (<=40-line pure target function: e.g. `normalize_repo_relpath` canonical relative-path validator/normalizer with real red test failing on base and passing after patch), `src/sclass/cli/` (`sclass t0 run --workspace <dir> --authority <bundle> [--rehearsal]`), `.vscode/mcp.json` (documented stdio `--expose-v1-tools` config, no VS Code extension) | `tests/block6/test_6e_t0_vertical_slice.py`: scripted MCP client driving `session_open` -> `next_step` -> `patch_validate` -> `status` through kernel stdio MCP server on a real git worktree at base, applying the <=40-line T0 patch, real pytest/coverage/mypy (+ruff claim) via adapters -> gate decision -> audit export -> replay |
| **6e-2** Rehearsal vs Authoritative modes | `tools/t0_owner_run.py` (reads Ak's key/ApprovalRecord paths, refuses without them, never writes keys; NOT run by builder), `docs/block6/OWNER-RUN.md` | `test_6e_owner_run_refuses_without_keys` |
| **6e-3** No-fabrication scan | `tools/b6_no_fabrication_scan.py` (re-hashes every raw artifact referenced by audit export against content-addressed store; 0 unresolved on T0 rehearsal) | `test_6e_no_fabrication_scan.py`: `test_scan_passes_on_t0_rehearsal`, `test_scan_fails_on_flipped_raw_artifact_byte`, `test_scan_fails_on_flipped_event_payload_byte` |
| **6e-4** Replay verification | Uses `tools/replay_genesis_digest.py` + T0 store double-replay | `test_6e_replay_t0_double_equals_live_and_export`, existing 2,000 random-sequence replay test |
| **6e-5** Closure tooling + Allocation V5 | `tools/closure/audit_block6.py` (see Conflict 1 below on `run_all.py`), extend `tools/build_allocation_v4.py` -> `tools/build_allocation_v5.py` generating `product/MUST-ALLOCATION-V5.csv` (`wired=160 deferred=36`), verify `sclass.lifecycle` has 0 imports of `_submit_internal` | `python tools/b6_verify.py --base f12037de737b28b381a82865a29fbd902dfca0be --mode final` |
| **6e-6** Mutation closure, ledgers & debt | All L13 ledgers synced; `product/DEBT-LEDGER.csv` closes `TD-32`, keeps `DEBT-14/15/16`, logs new debts with owners; `docs/` counts + `PRODUCT-STRUCTURE.md` + `README.md` | `mutation_sweep.py --verify-results ... --equivalents ... --sample-size 100` (0 mismatches) |
| **6e-7** Integration doc | `docs/block6/INTEGRATION-B0-5.md` (verified against code, listing every correction to Part 6 skeleton) | Scripted link/symbol verification |
| **6e-8** Kernel findings log | `docs/block6/KERNEL-FINDINGS.md` (any KF-n discovered, L9 format; empty with proof if 0) | Checked in final report |

- **S-Bench N1** (WI-290): `N1: NOT RUN, BLOCKED_ON_OWNER (model access)`. No fake harness result.

---

## 4. Brief Conflicts, Ambiguities, and Repo Discrepancies (with Evidence)

Proof of check commands run on `f12037de737b28b381a82865a29fbd902dfca0be` in WSL2: `tools/b6_verify.py`, `tools/closure/run_all.py`, `tools/closure/audit_completeness_v4.py`, `tools/closure/audit_import_dag.py`, `inspect` extraction over `10-CONFORMANCE/sclass_semantics_v6_0_1.py`, `20-RUNTIME/sclass_runtime_v6_0_1.py`, `src/sclass/guidance/provenance.py`, and `docs/design-notes/BLOCK6-INHERITED-INTEGRATION.md`.

### Conflict 1 — `b6_verify.py` `V3_CLOSURE` expects `7` vs Task 6e-5 "added to `run_all`"
- **Evidence**: `tools/b6_verify.py:71-76`:
  ```python
  def v3_closure() -> None:
      out = sh(sys.executable, "tools/closure/run_all.py")
      ok = out.count("'ok': True")
      print(f"V3_CLOSURE ok_lines={ok} (expected 7)")
      if ok != 7:
          fails.append("V3:closure")
  ```
  Adding `audit_block6.py` to `tools/closure/run_all.py` makes `ok_lines=8`, which FAILS `V3_CLOSURE`.
- **Options**:
  - **Option A (recommended)**: Keep `tools/closure/run_all.py` at 7 checks (so unmodified `tools/b6_verify.py` passes V3) and run `tools/closure/audit_block6.py` as a separate required step in Part 10 / CI.
  - **Option B**: CL issues an updated `b6_verify.py` expecting `ok_lines=8` and adds `audit_block6.py` to `run_all.py`.

### Conflict 2 — 6a-2 initial `TargetSnapshot` & `workspace_snapshot_id` event in frozen kernel
- **Evidence**:
  - `src/sclass/guidance/provenance.py:106-109` requires BOTH non-empty `state.workspace_snapshot_id` AND non-None `state.target_snapshot`.
  - `10-CONFORMANCE/sclass_semantics_v6_0_1.py:3728-3731` (`VERIFIED_WORKSPACE_DELTA_RECORDED`) sets `target_snapshot` and `target_snapshots`, **NOT** `workspace_snapshot_id`.
  - Only `EventType.WORKSPACE_ROLLED_BACK` (`10-CONFORMANCE/sclass_semantics_v6_0_1.py:3854-3859`) sets `updates["workspace_snapshot_id"] = obj.snapshot_id` (and `target_snapshot`), and `20-RUNTIME/sclass_runtime_v6_0_1.py` allows `HUMAN` actors to submit it via public `submit()`.
  - Also `WORKSPACE_ROLLED_BACK` calls `_mark_invalidation(...)` (`L3858-3859`), which is harmless on initial empty state before any evidence exists, though semantically named "rolled back" rather than "captured".
- **Options**:
  - **Option A (recommended, no kernel edit)**: Emit initial snapshot via `EventType.WORKSPACE_ROLLED_BACK` (HUMAN-signed via public `submit()`) once at workspace bootstrap, and subsequent deltas via `VERIFIED_WORKSPACE_DELTA_RECORDED` — note that calling `WORKSPACE_ROLLED_BACK` later invalidates prior evidence, so document it explicitly as a bootstrap-only workaround and log a note in `KERNEL-FINDINGS.md`.
  - **Option B**: Pause 6a-2 TD-32 and wait for CL to issue a kernel erratum adding a `workspace_snapshot_id` update to `VERIFIED_WORKSPACE_DELTA_RECORDED` or a new `TARGET_SNAPSHOT_RECORDED` event.

### Conflict 3 — `resolve_state_binding_provenance` status string: `"VERIFIED"` vs `"SOURCED"`
- **Evidence**: `docs/design-notes/BLOCK6-INHERITED-INTEGRATION.md:43` and Task 6a-2 say "`VERIFIED` / resolved provenance object", while `src/sclass/guidance/provenance.py:35,154,160` defines `status: str  # "SOURCED" | "BLOCKED"` and returns `status="SOURCED"`, `reason_code="OK"`.
- **Proposed handling**: Do NOT change `provenance.py` unless CL asks; assert `prov.status == "SOURCED"` and `prov.reason_code == "OK"` with matching non-zero digests in TD-32 tests.

### Conflict 4 — `audit_completeness_v4.py` hardcodes `product/MUST-ALLOCATION-V4.csv`
- **Evidence**: `tools/closure/audit_completeness_v4.py:11`: `V4_PATH = REPO_ROOT / "product" / "MUST-ALLOCATION-V4.csv"`.
- **Proposed handling**: Keep `product/MUST-ALLOCATION-V4.csv` unchanged (`115/81`) so `audit_completeness_v4.py` stays green inside `run_all.py`, and generate `product/MUST-ALLOCATION-V5.csv` (`160/36`) alongside it for `b6_verify.py --mode final` (`V4_ALLOCATION`) and `audit_block6.py`.

### Conflict 5 — `S-Class` roadmap §6 vs WI-014 memo (already ruled in brief §4.4)
- Confirmed and respected: Tree-sitter/ast-grep deferred (Block 11), `ruff` L1 claim only, `cosmic-ray` not in PASS 1 (D3+ -> MISSING), Spec Kit/BMAD withdrawn. No conflict remaining.

---

## 5. Engine Facts-Capture Plan (6b-1 / 6b-2)

- **Verified network access in WSL2**:
  - `curl -sI https://pypi.org/pypi/pytest/json` -> `HTTP/2 200`
  - `curl -sI https://api.github.com/repos/pytest-dev/pytest` -> `HTTP/2 200`
- **PyPI engines we can capture live**: `jsonschema`, `pytest`, `coverage`, `mypy`, `bandit`, `pip-audit`, `cyclonedx-bom`, `ruff` (claim), `networkx`, `pydeps` — raw PyPI JSON + GitHub repo/release JSON + SHA-256 checksums saved to `product/qualification/facts/<engine>/`, locks generated with `--require-hashes` into `product/qualification/locks/`.
- **System binaries / optional**: `ripgrep` (GitHub releases API + binary SHA-256 if downloaded/verified); `gitleaks` (optional L1 — mark `UNVERIFIED` if checksum/binary provenance cannot be pinned deterministically).
- **Cells we CANNOT capture (always marked `UNVERIFIED`, L22)**:
  - `reviewer_reference` (needs Ak's ApprovalRecord, OWNER-DECISION I).
  - Transitive advisory sign-off (`TD-26`) and any SPDX field unconfirmed by metadata (`pip-audit` classifier-only note in WI-014 memo).
  - `product/qualification/qualified_adapters.json` remains `{"adapters": {}}` (L21).

---

## 6. CI & Bubblewrap (`bwrap`) Plan

- **Local Linux/LF verification (WSL2 Ubuntu)**: CPython `3.12.16` (`~/sclass-venv/bin/python`), real `/usr/bin/bwrap` (`require_sandbox=True`), LF checkout at `~/sclass-block6`. Used for fast iteration, fail-before captures, mutation sweep verification, and real-path tests.
- **Authoritative truth (GitHub Actions `S-Class CI`, L15)**:
  - For every PR `6a..6e`: BOTH `push` and `pull_request` `S-Class CI` runs must finish `11/11 success`.
  - `tools/ci_skip_detector.py <head_sha>` must return `status: "PASS"`, `all_zero_skips: true` (0 skipped, 0 xfailed).
  - `Trust Anchor Gate` output pasted verbatim (flagged `OWNER-MERGE` where applicable).
  - `tests/block6/test_<pr>_real_path.py` runs green on Linux CI before starting the next PR (L23).

---

## 7. Risk Items Likely to Become Kernel Findings (KFs, L9)

1. **KF-Risk-1 (`WORKSPACE_ROLLED_BACK` bootstrap for `workspace_snapshot_id`)**: See Conflict 2 — `VERIFIED_WORKSPACE_DELTA_RECORDED` does not update `workspace_snapshot_id`, forcing initial bootstrap via `WORKSPACE_ROLLED_BACK` (which semantically triggers invalidation).
2. **KF-Risk-2 (Non-AUTO `authorize_work_node` + `POLICY_ACTIVATED` directory maps)**: `E-SEM-7` requires `principal_id in principal_directory` for approval/waiver validation; any edge case where policy activation ordering or `authorize_work_node` rejects a legitimate HUMAN-signed non-AUTO decision (or alias collision) becomes a KF.
3. **KF-Risk-3 (`DEBT-15` zero-producer `provenance_records`)**: `evaluate_release` rejects any non-empty `release.provenance`; T0 release keeps `provenance == ()`, but if any P10 path requires non-empty provenance it must be filed as a KF.
4. **KF-Risk-4 (Public-API path for P10 `RELEASE_EVALUATED` / `ACCEPTANCE_SNAPSHOT_RECORDED`)**: Confirm during 6d whether `SClassControlPlane.submit()` accepts HUMAN-signed `RELEASE_EVALUATED` / `ACCEPTANCE_SNAPSHOT_RECORDED` or requires an unavailable privileged actor (`SYSTEM`/`VERIFIER`), which would be a KF (L3).
5. **KF-Risk-5 (P8 `register_retry_budget_canonical` / `consume_retry_canonical` exhaustion semantics)**: Confirm exact state transitions and `BLOCKED_ON_HUMAN` vs `DENIED` behavior when budget hits max retries on the real SQLite store without mocks.

---

## 8. Task 0 Verification Summary (Base `f12037de737b28b381a82865a29fbd902dfca0be`)

- **0.1**: `HEAD=f12037de737b28b381a82865a29fbd902dfca0be`, `HEAD^{tree}=10ef15f646aede5fe262199b8c2c8b1035d49e23` — MATCH.
- **0.2**: `11/11` check-runs `completed/success` — MATCH.
- **0.3**: All `8/8` bundle file sha256 hashes match Part 3 manifest — MATCH.
- **0.4**: `tools/b6_verify.py --base f12037de737b28b381a82865a29fbd902dfca0be --mode base` -> `B6_VERIFY_RESULT PASS` (`V1=0`, `V2=0`, `V3=7`, `V4=115/81`, `V5=0`, `V6=0`, `V7=0`, `V8=45`).
- **0.5**: All Part 2 detectors match baseline verbatim (`closure 7/7`, `fixture_parity 279/278/278/1/0/0/0`, `zero_digest SHAPE 42/UNION 96/ZERO_IN_LIST 16/TYPE_CONFUSED 420 ACCEPTED=0 EMPTY_OR_NONE=6 UNJUSTIFIED=0`, `gen_docs_counts modules=133 subpkgs=16 tests=2771 files=222 musts=115/196`, `baseline_hashes PASS`, `verify_c0_provenance_map rows=30 failures=0`, `MUTATION_SWEEP_ROWS=20753`, `MUTATION_EQUIVALENTS_ROWS=280`, `replay_genesis_digest=sha256:41441988483b72e847838d077c635482396b0db35184ebb2cdf655a2759da674`, `CHECK_REGISTRY_COUNT=72`, `ci_skip_detector all_zero_skips=true`).
- **0.6**: `45` MUSTs re-derived from `product/MUST-ALLOCATION-V4.csv` vs `tools/b6_musts_grounding.csv`: empty diff (`[]` / `[]`).
