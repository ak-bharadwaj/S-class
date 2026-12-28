# Block 0–5 Integration Verification (`INTEGRATION-B0-5.md`)

Verified directly against repo files on the Block 6 stack (`f12037de` -> `b6e-t0`).

| Block | Component | Verified Status | Corrections vs Part 6 Skeleton |
| --- | --- | --- | --- |
| **B0** | Allocation (`MUST-ALLOCATION-V4.csv` -> `V5`) | `V4` kept untouched (`115/81`); `V5` generated (`160/36`) | Part 6 implied replacing V4 in-place; CL Ruling 4 preserves V4 for `audit_completeness_v4.py` inside `run_all.py`. |
| **B1** | Frozen kernel (`10-CONFORMANCE/`, `20-RUNTIME/`) | `13` frozen files + Master verified; `E-RUN-7` added `record_release_evaluation` (`KF-2` CLOSED) | Part 6 stated "Never edit" — CL Ruling Option A authorized dedicated PR #105 (`E-RUN-7`) for `20-RUNTIME/sclass_runtime_v6_0_1.py` (`0d77c2e5` -> `c408bbcc`). `workspace_snapshot_id` bootstrap uses `WORKSPACE_ROLLED_BACK` (`KF-0`). `SClassControlPlane._submit` omits `key_id == actor.actor_id` (`KF-1`, mitigated in `authority.py`). |
| **B2** | Gate & evidence plane (`sclass.product.registry`) | `195` active MUSTs reachable, `72` sub-checks in `check_registry.get_registry()` | `PD-CH2-053` returns `GateOutput` (no `.combined` attr); `DENIED` sets `explain={"combined": "DENIED", "action_result": "BLOCKED"}`. `PD-CH2-054` evaluator accepts empty/None `digest_binding` (baseline `EMPTY_OR_NONE_ACCEPTED=6`); `p11.py` enforces canonical non-zero `digest_binding` at lifecycle boundary. |
| **B3** | Qualification factory (`sclass.qualification`) | `qualified_adapters.json` remains `{"adapters": {}}` (L21); Block 6 records live in `product/qualification/records_b6/` | Part 6 omitted `records_b6/` separation needed to preserve `tests/block3/test_t6_factory_records.py`. |
| **B4** | Worker & workspace (`ExecutionGate`, bwrap) | Real `/usr/bin/bwrap` verified in `b6_common.run_in_bwrap` and CI | Added `--ro-bind` for `/tmp/*` `sys.prefix` after `--tmpfs /tmp` so venvs under `/tmp` stay visible in CI. |
| **B5** | Guidance plane (`sclass.mcp`, `provenance.py`) | Stdio MCP server (`--workspace-id`, `--expose-v1-tools`) driven by T0 scripted client | `resolve_state_binding_provenance` returns `status="SOURCED"`, `reason_code="OK"` (not `"VERIFIED"`; CL Ruling 3). |
| **B5R** | Closure & detectors | `run_all.py` stays at `7` checks; `audit_block6.py` runs standalone | CL Ruling 1 keeps `run_all.py` at `7` ok lines so `b6_verify.py` `V3=7` passes unchanged. |

## S-Bench N1 Status (WI-290)
- `N1: NOT RUN, BLOCKED_ON_OWNER (model access)` (requires flash + flagship baseline models not available to builder).

## Open Debts Recorded in Block 6
- **DEBT-17** (`OPEN`, target: Block 7 / PR 7a, scope: `src/sclass/lifecycle/phases/p5.py..p11.py`, `tests/block6/test_6d_p5_p11_musts.py`): phase packs P5–P11 accept caller-asserted non-kernel claims (`rerun_results`, `evidence_identity_bound` and similar) and read state by duck-typed `getattr`, including the private `state.obligations._obligations`. Evaluator unit tests use `SimpleNamespace` fakes and are labelled as such. It will be closed in Block 7 (first PR, 7a) by consuming real evidence objects with exact type checks.
