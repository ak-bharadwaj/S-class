# Block 6 Inherited Integration Design Note (MF-06 / BP-1 → TD-32)

Status: **CLOSED in Block 6 PR 6a (`b6a-producers`)** — originally recorded as `DEBT (TD-32)` under X4 closure (`NEON-BLOCK0-5-CLOSURE-ORDER.md` §X4).
Closed by: `src/sclass/lifecycle/collectors/snapshot.py` (`collect_worktree_snapshot`, `bootstrap_workspace_snapshot`, `record_workspace_delta_snapshot`) and `src/sclass/lifecycle/collectors/authorization.py`.

## Background (MF-06 / BP-1)

During PR-W (`#79`), the cross-block end-to-end trace test
[`tests/e2e/test_cross_block_trace.py`](../../tests/e2e/test_cross_block_trace.py)
exercised the full chain:

`SClassClient` → `resolve_state_binding_provenance` → `registry.evaluate` →
`ExecutionGate` → MCP stdio (`--workspace-id` / `--expose-v1-tools`) →
`export_audit_bundle` → replay verification.

Before Block 6 PR 6a, a freshly opened workspace had no live canonical
`TargetSnapshot`, frontier binding, or lineage producer.

## Resolved Behavior (Both Paths Preserved)

- **Populated path (PR 6a)**: `bootstrap_workspace_snapshot` emits a real
  SHA-256-bound `TargetSnapshot` via public `ControlPlane.submit()` (using
  HUMAN-signed `WORKSPACE_ROLLED_BACK` per CL Ruling 2 / `KF-0`). After
  authorization, `resolve_state_binding_provenance(st)` returns:
  - `status == "SOURCED"` (note: earlier draft wording said "VERIFIED"; CL Ruling 3 pins `"SOURCED"` without changing `provenance.py`)
  - `reason_code == "OK"`
  - digests matching the committed event stream (zero placeholder or zero digests).
- **Absent path (negative contract preserved)**: when canonical snapshot /
  frontier / lineage records are absent, `resolve_state_binding_provenance(st)`
  continues to return fail-closed:
  - `status == "BLOCKED"`
  - `reason_code == "MISSING_CANONICAL_TARGET_SNAPSHOT"`
- Downstream MCP `session_open` reports `MISSING`/`BLOCKED` rather than
  misreporting `STALE_BINDING`.

## Acceptance Criteria Verification (`TD-32` CLOSED)

1. Canonical snapshot/frontier/lineage events are produced by real Block 6
   collectors and persisted in the `ControlPlane` event stream — **MET**
   (`tests/block6/test_6a_snapshot.py`, `tests/block6/test_6a_real_path.py`).
2. `resolve_state_binding_provenance(st)` returns `status == "SOURCED"` /
   `reason_code == "OK"` with digests matching the committed event stream (zero
   placeholder or zero digests) — **MET** (`scan_emitted_digests` returns `[]`).
3. `tests/e2e/test_cross_block_trace.py` asserts `SOURCED` provenance on the
   populated path (`test_cross_block_trace_e2e_populated_provenance`) while
   keeping the negative test asserting `BLOCKED`
   (`MISSING_CANONICAL_TARGET_SNAPSHOT`) when absent — **MET**.

## Block 6 Closure Rulings (`SD-02`, `SD-03`, `SD-05`)
- **`SD-02` (WI-210 engines, Option A)**: per the WI-014 memo, `networkx` and `pydeps` are non-evidence tools with the kernel-owned AST `ImportGraph` fallback. `deptry` and `SQLGlot` move to **PASS 2**.
- **`SD-03` (WI-240 advisory pack, Option B)**: `Semgrep` and `pr-agent` remain deferred per the WI-014 memo. The vendored Google Elephant-Goldfish advisory pack lives at `packs/egm-review/` (Apache-2.0, `UNQUALIFIED`, L1 advisory only); see `docs/block6/EGM-REVIEW-PROVENANCE.md`.
- **`SD-05` (qualification sandbox, Option B / `DEBT-21`)**: `src/sclass/qualification/adapters/b6_common.py::run_in_bwrap` serves as the adapter-level sandbox for qualification (verified `--unshare-net` and `--ro-bind / /` in `test_sd05_b6_common_bwrap_no_network_and_readonly_mounts`). Consolidation into a unified sandbox with Block 4 `ExecutionGate` is tracked as `DEBT-21` in Block 9 (Security).
