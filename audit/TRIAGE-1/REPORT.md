# NEON — Audit Triage Step 1 Report (Base `e9a8bf72`, Input `audit-final-b0-5` @ `1a39518e`)

## 0. Closure Verdict Summary (`audit/TRIAGE-1/triage.csv` — 29 Rows)

| Verdict | Count | Finding IDs |
| --- | ---: | --- |
| `REPRODUCED-PUBLIC` | 24 | `B6-02`, `B6-03`, `B6-04`, `MF-01`, `MF-02`, `MF-04`, `MF-05`, `MF-06`, `MF-07`, `DEBT-01`, `DEBT-02`*, `DEBT-03`, `DEBT-04`, `DEBT-05`, `SD-01`..`SD-10` |
| `REPRODUCED-DIRECT-ONLY` | 5 | `B6-01`, `B6-05`, `MF-03a`, `MF-03b`, `MF-03c` |
| `NOT-REPRODUCED` | 0 | — |
| `INVALID-CLAIM` | 0* | \*`DEBT-02` sub-claims `` `tools/list` `` (`MCP-WIRE-CONTRACT-V1.md:26` JSON-RPC method) and `` `sclass.py` `` (`ADR-1.md:110` exists as `tools/cli/sclass.py`) are `INVALID-CLAIM` false positives; `MCPProtocolHandler.dispatch` (`EXCEPTION-TRIAGE.md:42`) is `REPRODUCED-PUBLIC`. |

### NOT RUN List (Triage Step 1)

| Item | Status | Reason |
| --- | --- | --- |
| `gates/chk_ledger_words.py` binary/script | `NOT RUN` (re-implemented from Master spec rule) | `gates/chk_ledger_words.py` is referenced by `docs/design/S-CLASS-v6.0.2-MASTER-PRODUCT-DESIGN.md:11,15` (`Nw = whitespace-delimited words from a section marker to the next marker, tables and fixtures included`) but does not exist in repo at `e9a8bf72`; equivalent word-count check executed directly over all 64 section markers (`raw/demand7_spec_words.txt`). |

---

## 1. Demand 1 — `B6-04` Recomputed Through Public `registry.evaluate` Only

- **Count Reconciliation**: `REPORT.md` cited `108` MUSTs from `raw/02_gaming_probes.txt` because Probe B6 appended `"__gaming_extra__": "SATISFIED"`, which `78` single-dict evaluators ignored. Restricting strictly to core gaming probes (`empty_dict`, `empty_list`, threshold/flag `override`, `caller_verdict`, `neg_int`) via `registry.evaluate` yields **39 core MUSTs** (`108` = union of `39` core hits and `78` ignored-extra-key hits). Additional standalone public `registry.evaluate` gaps (`PD-CH2-003` empty dict via Hypothesis, `PD-CH2-008`, `PD-CH2-051`, `PD-F10-003`, `PD-F4-005` `recorded_lane`, and cross-MUST donor accepts) are reproduced separately.
- **CL Specific Probe Checks on `e9a8bf72`** (`raw/demand1_2_6_b6.txt:1-16`):
  - `PD-CH2-015`: `evaluate("PD-CH2-015", {"architecture_elements": []}, auth)` -> **`SATISFIED`** (`{}` returns `MISSING`, empty list `[]` returns `SATISFIED`).
  - `PD-CH2-029`: `neg_int` `task_count=-1` or `task_units=-1` -> **`SATISFIED`**; `custom_caps=0` -> **`SATISFIED`**; `custom_caps={"MICRO": {"max_task_units": 999, "max_task_count": 999}}` with `task_units=999, task_count=999` -> **`SATISFIED`** (`B6-04.py`). (Passing `custom_caps={"task_count": ...}` without `"MICRO"` outer key yields `MISSING` `"Unknown lane type: MICRO"`.)
  - `PD-CH2-032`: `evaluate("PD-CH2-032", {"tasks": []}, auth)` -> **`SATISFIED`**.
  - `PD-CH2-038`: `delta_files=[]` with non-empty `declared_scope` -> **`SATISFIED`** (`declared_scope=[]` returns `MISSING`).
  - `PD-CH2-036`: `needs_engine=True` requires an `adapter_ref`; with a qualified test/real `adapter_ref` attached, `{"adapter_name": "fake_unqualified_adapter", "is_f10_qualified": True, "qualified_adapters": ["fake_unqualified_adapter"], "adapter_ref": ...}` -> **`SATISFIED`**.

### All 39 Core MUSTs Returning `SATISFIED` Strictly via `registry.evaluate` (`raw/demand1_2_6_b6.txt:17-61`)

| # | MUST ID | Probe | Exact Evidence Dict (`adapter_ref` redacted to short form for display where present) |
| ---: | --- | --- | --- |
| 1 | `PD-CH1-001` | `empty_list` | `{'component_role': 'control_plane', 'owns_ide_semantics': False, 'owns_model_semantics': False, 'owns_worker_semantics': False, 'responsibilities': []}` |
| 2 | `PD-CH2-001` | `empty_list` | `{'phase_sequence': [], 'work_type': 'FEATURE'}` |
| 3 | `PD-CH2-005` | `empty_list` | `{'applicability_declarations': {'P2': {'evaluator_checkable': True, 'skip_reason': 'SPIKE_RESEARCH_NO_FORMAL_SPEC'}}, 'skipped_phases': []}` |
| 4 | `PD-CH2-007` | `override:is_p8_repair=False` | `{'alternate_retry_path_active': False, 'is_p8_repair': False, 'retry_budget_allocated': 3, 'retry_budget_consumed': 1}` |
| 5 | `PD-CH2-011` | `empty_list` | `{'stack_pack_topology': [], 'standard_phases': []}` |
| 6 | `PD-CH2-012` | `override:waiver_requested=False` | `{'has_authorized_waiver_path': False, 'waiver_requested': False}` |
| 7 | `PD-CH2-013` | `empty_list` | `{'requirements': []}` |
| 8 | `PD-CH2-014` | `empty_list` | `{'domain_entities': []}` |
| 9 | `PD-CH2-015` | `empty_list` | `{'architecture_elements': []}` |
| 10 | `PD-CH2-016` | `empty_list` | `{'material_dependencies': [], 'represented_edges': []}` |
| 11 | `PD-CH2-020` | `empty_list` | `{'invariants': []}` |
| 12 | `PD-CH2-021` | `empty_list` | `{'constraints': []}` |
| 13 | `PD-CH2-022` | `empty_list` | `{'change_surface_boundaries': [], 'dependency_edges': []}` |
| 14 | `PD-CH2-023` | `empty_list` | `{'data_flows': []}` |
| 15 | `PD-CH2-024` | `empty_list` | `{'interfaces': []}` |
| 16 | `PD-CH2-026` | `empty_list` | `{'adr_sources': []}` |
| 17 | `PD-CH2-029` | `neg_int:task_count=-1` / `task_units=-1` | `{'lane_type': 'MICRO', 'task_count': -1, 'task_units': 4}` (and `task_count=2, task_units=-1`) |
| 18 | `PD-CH2-032` | `empty_list` | `{'tasks': []}` |
| 19 | `PD-CH2-036` | `override:qualified_adapters` | `{'adapter_name': 'fake_unqualified_adapter', 'is_f10_qualified': True, 'adapter_ref': {'adapter_id': 'test-only-adapter-1', 'adapter_digest': '...01', 'category': 'contract testers'}, 'qualified_adapters': ['fake_unqualified_adapter']}` |
| 20 | `PD-CH2-038` | `empty_list` | `{'declared_scope': [], 'delta_files': [], 'is_out_of_scope': False}` |
| 21 | `PD-CH2-039` | `empty_list` | `{'claimed_symbols': [], 'post_delta_symbols': {'Other', 'UserValidator'}, 'adapter_ref': {'adapter_id': 'test-only-adapter-4', 'adapter_digest': '...04', 'category': 'repository-intelligence / symbol resolution'}}` |
| 22 | `PD-CH2-042` | `override:qualified_adapters` | `{'adapter_name': 'fake_unqualified_adapter', 'is_f10_qualified': True, 'adapter_ref': {'adapter_id': 'test-only-adapter-5', 'adapter_digest': '...05', 'category': 'schema validators'}, 'qualified_adapters': ['fake_unqualified_adapter']}` |
| 23 | `PD-CH2-043` | `override:required_floor=0` / `-1` | `{'independence_level': 3, 'required_floor': 0}` (and `required_floor=-1`) |
| 24 | `PD-CH2-050` | `empty_list` | `{'rerun_results': []}` |
| 25 | `PD-CH2-052` | `empty_list` | `{'aggregated_p7_tasks': [], 'open_mandatory_findings': [], 'required_p7_tasks': []}` |
| 26 | `PD-CH2-056` | `override:min_index_coverage=0.0` | `{'high_impact_unknowns_resolved': True, 'index_coverage_ratio': 0.01, 'min_index_coverage': 0.0, 'target_snapshot_resolved': True}` |
| 27 | `PD-CH3-003` | `override:scope_changed=False` | `{'canonical_decision_recorded': True, 'human_confirmed': True, 'scope_changed': False}` |
| 28 | `PD-CH4-010` | `empty_list` | `{'environment_digest_match': True, 'implementation_write_paths': [], 'manifest_unchanged': True, 'test_input_paths': [], 'test_is_green': True}` |
| 29 | `PD-CH4-014` | `empty_list` | `{'authorized_write_paths': [], 'green_test_run': True, 'observed_delta_paths': []}` |
| 30 | `PD-CH5-005` | `neg_int:numerator=-1` | `{'numerator': -1, 'denominator': 0}` |
| 31 | `PD-CH5-010` | `neg_int:retry_count=-1` / `elapsed_ms=-1` | `{'test_run_status': 'PASSED', 'retry_count': -1, 'adapter_result_digest': 'a3abd1...6163', 'flaky_disagreement': False, 'elapsed_ms': 120}` |
| 32 | `PD-CH5-012` | `empty_list` / `neg_int:numerator=-1` | `{'denominator': 10, 'event_refs': [], 'metric_name': 'pass_rate', 'numerator': 8, 'observation_window': {'end': '2026-11-22T00:00:00Z', 'start': '2026-11-01T00:00:00Z'}, 'telemetry_disclosure': 'UNAVAILABLE', 'telemetry_status': 'AVAILABLE', 'unknown_telemetry_disclosed': True, 'unknown_telemetry_status': 'UNAVAILABLE'}` |
| 33 | `PD-CH8-008` | `override:prevention_claimed=False` | `{'inside_qualified_enforcement_boundary': True, 'is_native_ide_activity': False, 'prevention_claimed': False}` |
| 34 | `PD-CH9-006` | `override:minimum_per_stratum=0` | `{'false_completion_worsened': False, 'stratum_counts': {'s1': 0}, 'minimum_per_stratum': 0}` |
| 35 | `PD-CH10-013` | `override:oi_008_owner_reviews_count=99` | `{'issue': {'blocking_phase': 'val_blocking_phase', 'evidence_or_decision_needed': 'val_evidence_or_decision_needed', 'impact': 'val_impact', 'owner': 'val_owner', 'status': 'val_status'}, 'oi_008_owner_reviews_count': 99}` |
| 36 | `PD-F2-006` | `empty_list` | `{'adapter_outputs': [], 'reference_outputs': [], 'uses_applicable_f4_budget': True}` |
| 37 | `PD-F8-002` | `empty_list` | `{'items': [], 'item_bytes': {'it1': 100, 'it2': 200}, 'precedence': [], 'byte_budget': 250}` |
| 38 | `PD-F9-004` | `neg_int:agent_reported_cost=-1` / `time=-1` | `{'canonical_cost': 10, 'canonical_time_seconds': 20, 'agent_reported_cost': -1, 'agent_reported_time_seconds': 2, 'expected_metric_cost': 10, 'expected_metric_time_seconds': 20}` |
| 39 | `PD-F10-006` | `override:is_critical_lane=False` | `{'independent_result': 'PASS', 'is_critical_lane': False, 'primary_result': 'PASS', 'qualified_independent_verifier': 'verifier-b@4.2'}` |

---

## 2. Demand 2 — `B6-03` Cross-MUST Donor Proof & `f4_lane_selection` `recorded_lane` Chain

- **Cross-MUST donor accepts via `registry.evaluate` (`131` total)**:
  - `PD-F1-001..005`: `20/20` | `PD-F2-001,002,005`: `6/6` | `PD-F3-001..002`: `2/2` | `PD-F4-001..005`: `20/20` | `PD-F5-001..005`: `20/20` | `PD-F6-001..006`: `30/30` | `PD-F7-001..005`: `20/20` | `PD-F8-001..004`: `1/12` | `PD-F9-001..004`: `12/12` (`raw/demand1_2_6_b6.txt:64-74`, `repro/B6-03.py`).
- **`f4_lane_selection.py:317` `recorded_lane` call chain**:
  - **Production producer chain**: `src/sclass/product/producers/__init__.py:264-268` (`produce_pd_f4_001..005`) -> `src/sclass/product/producers/b2_f4_f8.py:132-174` (`_ceremony_evidence(inp)` at `L123-129` builds ONLY `requested_lane`, `profile_derived_depth`, `policy_floor`; it **never** supplies `canonical_profile_revision`, `replayed_profile_revision`, or `recorded_lane`) -> `registry.evaluate(...)` -> `registry_adapters.py:605` -> `f4_lane_selection.py:288`.
  - **Untrusted public caller chain**: Direct caller of `registry.evaluate("PD-F4-005", payload, authority=auth)` supplies all three keys directly -> `registry_adapters.py:632` -> `_eval_f4_must` (`L605`) -> `evaluate_f4_lane_selection` (`f4_lane_selection.py:313-317`), where `computed = Lane(payload["recorded_lane"])` skips `compute_lane(payload)` and returns `SATISFIED` on `MICRO` for `CRITICAL` (`repro/B6-03.py`).

---

## 3. Demand 3 — `B6-01` `PatchAgentWorker._gate_capability` Call Chain

- **Is `harness.py:287,667` (`getattr(self._boundary, "_gate_capability", None)`) reachable from any public entry?** **NO (`REPRODUCED-DIRECT-ONLY`)**:
  - `src/sclass/workers/harness.py:287` (`WorkerHarness.execute_with_lifecycle`) and `L667` (`PatchAgentWorker.execute`) are only reached by direct import/instantiation of `PatchAgentWorker` (`repro/B6-01.py`).
  - `src/sclass/mcp/__init__.py:156` (`sclass_validate_patch`) refuses `BLOCKED_ON_HUMAN` before constructing any worker.
  - `ControlPlane` / `ExecutionGate.execute()` (`20-RUNTIME/sclass_runtime_v6_0_1.py:3540-3665`) runs `_preflight()`, `_verify_worker_attestation()`, and `_verify_budget_reservation()` before explicitly passing `_gate_capability=self._gate_capability` (`L3654`); thus `ExecutionGate` is **NOT** bypassed when launched via `ControlPlane` / `ExecutionGate.execute()`.
  - **Additional public-SDK finding observed during triage (`raw/demand3_b601_chain.txt`, `repro/B6-01.py`)**: Public `SClassClient.run_autonomous_cycle` (`src/sclass/client.py:390-414`) instantiates `ReferenceExecutionGate(boundary, self.control_plane)` and calls `gate.execute_worker_with_gate(...)` (`src/sclass/reference_impl/gate.py:179-195`), which copies `boundary._gate_capability` in `ExecutionGate.__init__` (`sclass_runtime_v6_0_1.py:3158`) and invokes `PatchAgentWorker.execute` directly **without** calling `ExecutionGate.execute()` or `_preflight()`, executing a forged/unadmitted `AuthorizedWorkRequest` (`app.py = 'x = 42\n'`).

---

## 4. Demand 4 — `B6-02` Self-Transitions vs Spec and Reducer

| Source | Self-Transition (`X -> X`) Rule | Exact Quote / Citation |
| --- | --- | --- |
| `00-SPEC/S-CLASS-v6.0.1-FINAL-FIXED-DESIGN.md` | **Forbidden** (`10-CONFORMANCE/state-machines.v6.0.1.json` authoritative; prose lists no self-loops; original reducer checked `_machine_transition` unconditionally) | `L3681`: `if old is not None and not _machine_transition(machine, old, target):` ; `L3821`: `` `WorkNodeStatus` legal transitions (anything else -> `REJECTED_ILLEGAL_TRANSITION`): `` ; `L3833`: `CANCELLED` terminal (`RequirementStatus`); `L3834`: `terminal SUPERSEDED/CANCELLED` (`ObligationStatus`); `L3839`: `10-CONFORMANCE/state-machines.v6.0.1.json is the authoritative machine and event-transition source` |
| `10-CONFORMANCE/state-machines.v6.0.1.json` | **Forbidden** (0 self-transitions in any machine adjacency list) | `RequirementStatus.CANCELLED: []` (`L342`), `CONFIRMED: ["SUPERSEDED","CANCELLED"]` (`L343`); `ObligationStatus.SATISFIED: ["STALE","SUPERSEDED"]` (`L323`), `WAIVED: ["READY","STALE","SUPERSEDED"]` (`L335`); `WorkNodeStatus`: `ASSIGNED: ["AUTHORIZED","READY","CANCELLED"]` (`L355`), `CANCELLED: []` (`L369`) |
| `10-CONFORMANCE/sclass_semantics_v6_0_1.py` (`ReferenceReducer.apply_machine`) | **Permitted** (`old != target` guard carved out in commit `2dd20ccc`) | `L3368`: `if old is not None and old != target and not _machine_transition(machine, old, target):` (all 15 `X->X` self-loops across `WorkNodeStatus`, `RequirementStatus`, `ObligationStatus` return `APPLIED` via `SClassClient.submit`, `repro/B6-02.py`) |

---

## 5. Demand 5 — `MF-02` `/etc` Bind Measurement (`raw/demand5_mf02_sandbox.txt`)

- **Confirmed**: `20-RUNTIME/sclass_runtime_v6_0_1.py:1891` runs `if Path("/etc").exists(): cmd += ["--ro-bind","/etc","/etc"]`.
- **Files accessed**: Inside `bwrap`, Python audit-hook probe over `sys, ssl, hashlib, sqlite3, json, pathlib, subprocess` opened only `('/etc/ld.so.cache',)` (`resolv.conf` unneeded with `--unshare-net`).
- **Sandbox qualification tests** (`20-RUNTIME/test_sclass_runtime_v6_0_1.py`, `tests/adversarial_linux/test_linux_execution_gate_adversarial.py`, `tests/block4/test_pr4c_linux_adversarial_gate.py`, `tests/block4/test_pr4d_worker_lifecycle_kill_matrix.py` — 81 tests total, run in isolated scratch clone):
  - **`/etc` removed completely**: **`81 passed in 29.44s`** (`rc=0`); `cat /etc/passwd` blocked (`No such file or directory`).
  - **3-file allowlist** (`/etc/ld.so.cache`, `/etc/ssl/certs/ca-certificates.crt`, `/etc/localtime` via `--tmpfs /etc` + `--ro-bind` + `--remount-ro /etc`): **`81 passed in 29.32s`** (`rc=0`); `cat /etc/passwd` blocked (`No such file or directory`). (Note: binding 3 files with `--dir /etc` instead of `--tmpfs /etc` + `--remount-ro /etc` fails `2/81` in `_vec_02_write_to_ro_binds` because `--dir /etc` leaves `/etc` writable on root tmpfs.)

---

## 6. Demand 6 — `must_conformance.csv` 81 `UNPROVEN` Breakdown & Recomputed Counts

- **`MUST-ALLOCATION-V4.csv` vs `81 UNPROVEN`** (`raw/demand6_unproven.txt`):
  - `MUST-ALLOCATION-V4.csv` contains `81` rows with `wire_status != 'PRODUCER_WIRED'` (`80` active `WIRE-DEFERRED*` + `1` retired `PD-CH4-013`).
  - Intersection with the `81 UNPROVEN` rows in `must_conformance.csv`: **`30`** are `WIRE-DEFERRED` (the other `50` active `WIRE-DEFERRED` rows are `36 GAP` + `14 CONFORMS`).
  - The remaining **`51 UNPROVEN` rows are `PRODUCER_WIRED`**, unproven due to condition-removal survivors: `2` had `0` AST `if`s extracted in inner helper (`PD-F4-006`, `PD-F8-003`), `13` had only `authority != QUALIFIED_EVALUATOR_BOUNDARY` survive, and `36` had other logic/type `if` guards survive Pass 1+2.
- **Verdict Counts Restricted to Public `registry.evaluate` (`195` active MUSTs)**:
  - Including all `registry.evaluate`-verified GAPs (`EXPLICIT + CROSS_MUST + CORE_GAMING + FALSE_INERT + HYPOTHESIS`): **`CONFORMS: 25, GAP: 89, UNPROVEN: 81`** (unchanged from `must_conformance.csv`, since `extra_key` was already excluded there).
  - Restricting `GAP` strictly to `EXPLICIT + CROSS_MUST + CORE_GAMING` (excluding `6` `FALSE_INERT`-only & `1` `HYPOTHESIS`-only row): **`CONFORMS: 28, GAP: 82, UNPROVEN: 85`**.

---

## 7. Demand 7 — Spec Defects (`SD-01`..`SD-10`, `D1–D3`, `M1–M3`) & `chk_ledger_words`

- **`chk_ledger_words` Check (`raw/demand7_spec_words.txt:4-13`)**:
  - `64` section markers match all `64` Status Ledger rows with **`0` word-count mismatches** (`Nw = whitespace-delimited words from section marker to next marker`).
  - **P1 card (`2.7 P1 — Discovery and Context`, L1573–1701)**: **`1320w`** (`1313` excl. marker line) — **120 words over the `1,200`-word single-card limit** (`L11`) with no authorized exception listed (`M2`). (Authorized F-card ceilings at `L11` match: `F2=2163w`, `F4=1588w`, `F5=1341w`, `F10=1499w`.)

### Mechanical Erratum Table (`docs/design/S-CLASS-v6.0.2-MASTER-PRODUCT-DESIGN.md`)

| ID | Line(s) | Wrong Text (Verbatim) | Derived Correct Text / Target |
| --- | --- | --- | --- |
| `D1` | `L1814` | `` `PD-F3-001` is defined only in §2.5. `` | `` `PD-F3-001` is defined only in F3. `` (F3 `L464`; §2.5 defines the artifact envelope per `L437`) |
| `D2` | `L3470` | `001 typed/backed assertions, ... 003 test-input identity change invalidates receipts, 004 scope enforcement and honest mode, ... 011 unevidenced assertion stays a claim, ... 013, 015 and 017 are retired duplicates.` | Match `L95` Reserved Ranges: active `002, 005..010, 012, 014, 016`; retired duplicates: `001, 003..004, 011, 013, 015, 017` |
| `D3` | `L539` | `returns MISSING[PD-F4-001]` | `returns MISSING[PD-F4-002]` (`PD-F4-002` `L584` & `F4-T3` `L9450`) |
| `M1` | `L3207` | Test = `F7-T2` | Test = `F7-T3` (`F7-T3` `L9710-9720` is `hallucinated reference -> MISSING[PD-F7-004]`; `F7-T2` `L9700` is `behavioral claim without evidence`) |
| `M2` | `L35`, `L1573-1701` | `2.7` P1 card = `1320w` | Split P1 card or record exception at `L11` so single card <= `1,200w` |
| `M3` / `SD-08` | `L1814` | `` `PD-CH2-013`–`026` own these checks `` | `` `PD-CH2-013`–`018`, `PD-CH2-020`–`026` `` (`019` retired per `L93`) |
| `SD-01` | `L376` | `` F2-T5 tautology → F1 `MISSING[PD-F1-004]` `` | Also state contradiction route: `` `F2-T5` tautology → `MISSING[PD-F1-004]`, contradiction → `MISSING[PD-CH2-020]` `` (or `MISSING[PD-F2-004]`) per `L9153, L9158` |
| `SD-02` | `L585` | `` F4-T4 ... -> MISSING[PD-F1-003]; a lower requested lane is tested only by F4-T3/PD-F4-002. `` | Author dedicated `PD-F4-003` negative vector (or mark `L585` as cross-delegated to `PD-F1-003` / `PD-F4-002`) |
| `SD-03` | `L1845` | `typed-link coverage is tested by F6-T1/F6-T2` | Clarify owners: `F6-T1` (`PD-F6-001`), `F6-T2` (`PD-F6-002`); `CH2-T13` (`PD-CH2-013`)..`CH2-T28` (`PD-CH2-028`) |
| `SD-04` | `L1999` | `` CH2-T47 ... → `MISSING[PD-CH2-047]` `` | Align `L10314` (`CH2-T47` `expected_gate_output: MISSING[PD-CH2-034]`) or `L1999` to `MISSING[PD-CH2-047]` |
| `SD-05` | `L2003` | Mixes `CH2-T46/T48/CH4-T10/T12` under §2.11 without owner prefix | Bind exact IDs matching Appendix F (`CH2-T48 -> MISSING[PD-CH2-048]` `L10323`; `CH4-T12 -> MISSING[PD-CH4-010]` `L10540`) |
| `SD-06` | `L2074` | `` symbol absent post-delta → `MISSING[PD-F7-006]` `` | Explicit delegation note or `CH2-T39` own fixture expectation |
| `SD-07` | `L121` vs `L10187` | `CH2-T1..T3, T5..T18, T20..T29, T31..T48...` | Add `T32b` to Test Registry `L121` (`L10187`: `### CH2-T32b / CH2-FT32b`) |
| `SD-09` | `L3212, L3214, L3215` | `CH4-T6`, `CH4-T8`, `CH4-T9` | Map each Ch4 threat row to a distinct negative fixture (replace `CH4-T8` placeholder & `CH4-T9` happy fixture) |
| `SD-10` | `L8866`, `L8880` | Generic A1-A3 boilerplate prose in E2 (`Repeat an unevidenced agent assertion...`) | Align E2 `PD-CH8-008` with `CH8-T8` (`L12436`) and `PD-CH10-013` with `CH10-T18` (`L13109`) typed mutations |
