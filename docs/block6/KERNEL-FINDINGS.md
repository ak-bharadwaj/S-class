# Block 6 Kernel Findings (L9 Format)

Frozen kernel files (`00-SPEC/`, `10-CONFORMANCE/`, `20-RUNTIME/`, Master) are NOT edited in Block 6 (L4).

## KF-0 | `workspace_snapshot_id` has no non-rollback setter event (bootstrap design gap)

- **Status**: Documented design gap — CL Ruling 2 Option A approved for Block 6 (no frozen erratum in Block 6).
- **Event / method**: `EventType.WORKSPACE_ROLLED_BACK` vs `EventType.VERIFIED_WORKSPACE_DELTA_RECORDED` in `ReferenceReducer.reduce`.
- **Repro (real path, public API)**:
  ```python
  st0 = store.replay(ws)
  assert st0.workspace_snapshot_id == ""  # genesis leaves it empty
  # VERIFIED_WORKSPACE_DELTA_RECORDED sets target_snapshot only, NOT workspace_snapshot_id.
  # Only WORKSPACE_ROLLED_BACK sets workspace_snapshot_id = obj.snapshot_id.
  cp.submit(signed_human_cmd(EventType.WORKSPACE_ROLLED_BACK, ws, {"target_snapshot": snap}))
  st1 = store.replay(ws)
  assert st1.workspace_snapshot_id == snap.snapshot_id
  ```
- **Raw probe output**:
  ```text
  PROBE1 WORKSPACE_ROLLED_BACK: APPLIED | detail: canonical event committed
    workspace_snapshot_id: 'snap-init-1' target_snapshot.snapshot_id: snap-init-1
  ```
- **Spec & semantics quotes**:
  - `00-SPEC/S-CLASS-v6.0.1-FINAL-FIXED-DESIGN.md:3631`:
    `| WorkspaceRolledBack                                 | snapshot id                                | `workspace_snapshot_id` reset; dependent evidence re-evaluated         |`
  - `10-CONFORMANCE/sclass_semantics_v6_0_1.py:3854-3859`:
    ```python
    elif et is EventType.WORKSPACE_ROLLED_BACK and obj is not None:
        if obj.workspace_id != s.workspace_id: raise ValueError("rollback target workspace mismatch")
        updates["workspace_snapshot_id"]=obj.snapshot_id
        updates["target_snapshot"]=obj; updates["target_snapshots"]=fmap_update(s.target_snapshots,obj.snapshot_id,obj)
        inv=_revision_change_invalidations(s,et)
        updates["evidence_invalidations"]=_mark_invalidation(s,machine_maps,inv,event.event_id)
    ```
  - `10-CONFORMANCE/sclass_semantics_v6_0_1.py:4145-4146`:
    ```python
    workspace_snapshot_id="",
    target_snapshot=None,
    ```
- **Why not a test artifact**: `src/sclass/guidance/provenance.py:106-109` requires non-empty `state.workspace_snapshot_id` and non-None `state.target_snapshot`. Genesis leaves `workspace_snapshot_id=""`, and `VERIFIED_WORKSPACE_DELTA_RECORDED` (`L3728-3731`) never updates `workspace_snapshot_id`.
- **Operational implications (CL Ruling 2 conditions)**:
  1. Block 6 bootstraps initial workspace state via HUMAN-signed `WORKSPACE_ROLLED_BACK` through public `cp.submit()`.
  2. `workspace_snapshot_id` stays at the bootstrap snapshot id after later `VERIFIED_WORKSPACE_DELTA_RECORDED` events (bound but stale; only `target_snapshot` moves).
  3. Any later `WORKSPACE_ROLLED_BACK` invalidates dependent evidence (correct re-baseline semantics).
  4. Every audit export begins with a `WORKSPACE_ROLLED_BACK` bootstrap event.

## KF-1 | `SClassControlPlane._submit` omits `actor_signature.key_id == actor.actor_id` check

- **Status**: Non-blocking finding (mitigated at Block 6 caller layer in `src/sclass/lifecycle/authority.py`; kernel untouched per L4).
- **Event / method**: `SClassControlPlane._submit` (`20-RUNTIME/sclass_runtime_v6_0_1.py:1258-1261`).
- **Repro (real path, public API)**:
  ```python
  # Register both 'human-1' and 'other-h' under trust root 'root'.
  # Submit POLICY_ACTIVATED with actor.actor_id='human-1' signed by key_id='other-h'.
  # cp.submit() returned APPLIED instead of DENIED.
  ```
- **Raw output**:
  `CommandResult(disposition=<RuntimeDisposition.APPLIED: 'APPLIED'>, command_id='c-wrong-sig', ...)`
- **Spec / code comparison**:
  - `authorize_work_node` (`20-RUNTIME/sclass_runtime_v6_0_1.py:1178`) checks `command.actor_signature.key_id != command.actor.actor_id`.
  - `_submit_verifier_command` (`20-RUNTIME/sclass_runtime_v6_0_1.py:1217`) checks `command.actor_signature.key_id != command.actor.actor_id`.
  - `_submit` (`20-RUNTIME/sclass_runtime_v6_0_1.py:1258-1261`) only calls `self.keys.verify_current(command.actor_signature, ...)` without checking `key_id == actor.actor_id`.
- **Why not a test artifact**: Reproduced directly on unmocked `SClassControlPlane.submit()`.

## KF-2 | `RELEASE_EVALUATED` public `submit()` cannot satisfy `evaluation.evaluated_at == event.recorded_at`

- **Status**: **CLOSED by Erratum `E-RUN-7`** (CL ruling Option A, 2026-12-28).
  - Old runtime LF SHA-256 (E-RUN-6): `0d77c2e51c8ed5bbe7f85776e1c8e7abc0b96db20891446faea56f3e639d289c`
  - New runtime LF SHA-256 (E-RUN-7): `c408bbcc147145657f9686ec35831cc7f8e6c14c235f9442396919c1b17fd5f7`
- **Event / method**: `EventType.RELEASE_EVALUATED` via `SClassControlPlane.submit()`.
- **Repro (real path, public API)**:
  ```python
  st = store.replay(ws)
  ev = S.evaluate_release(st, rel, st.active_policy, now_ns)
  cp.submit(signed_human_cmd(EventType.RELEASE_EVALUATED, ws, {"release": rel, "release_id": rel.release_id, "evaluation": ev}))
  # Raises ValueError: release evaluation is not derived from canonical state
  ```
- **Raw output**: `ValueError: release evaluation is not derived from canonical state`
- **Spec / code lines**:
  - `20-RUNTIME/sclass_runtime_v6_0_1.py:1297` stamps `recorded_at=_now()` inside `_submit()` with no caller clock or server-side evaluator.
  - `10-CONFORMANCE/sclass_semantics_v6_0_1.py:3723-3725` verifies `evaluation == evaluate_release(s, obj, s.active_policy, event.recorded_at)`.
- **Resolution**: Added `SClassControlPlane.record_release_evaluation(command)` (E-RUN-7), which captures `t = _now()` once inside the transaction, computes `S.evaluate_release(state, release, state.active_policy, t)`, and records `recorded_at=t`. Public `submit()` for `RELEASE_EVALUATED` remains unchanged.
