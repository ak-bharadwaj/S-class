# Block 6 Inherited Integration Design Note (MF-06 / BP-1 → TD-32)

Status: **DEBT (TD-32)** — recorded under X4 closure (`NEON-BLOCK0-5-CLOSURE-ORDER.md` §X4).
Target closure block: **Block 6** (live canonical snapshot/frontier/lineage producers).

## Background (MF-06 / BP-1)

During PR-W (`#79`), the cross-block end-to-end trace test
[`tests/e2e/test_cross_block_trace.py`](../../tests/e2e/test_cross_block_trace.py)
exercised the full chain:

`SClassClient` → `resolve_state_binding_provenance` → `registry.evaluate` →
`ExecutionGate` → MCP stdio (`--workspace-id` / `--expose-v1-tools`) →
`export_audit_bundle` → replay verification.

On `BP-1` (`resolve_state_binding_provenance(st)`), a freshly opened client
workspace has committed `IntentSubmitted` events (`st.event_head_hash` present),
but **no canonical `TargetSnapshot`, frontier binding, or lineage record** has
been emitted by any Block 0–5 producer yet.

## Honest Current Behavior (Fail-Closed Path-2)

- `resolve_state_binding_provenance(st)` returns:
  - `status == "BLOCKED"`
  - `reason_code == "MISSING_CANONICAL_TARGET_SNAPSHOT"`
- It **never** synthesizes a fake snapshot digest, placeholder frontier, or
  unbacked lineage entry.
- Downstream MCP `session_open` honestly reports `MISSING`/`BLOCKED` rather than
  misreporting `STALE_BINDING` workspace mismatch.

## Why Deferred to Block 6 (`TD-32`)

Synthesizing `TargetSnapshot`, frontier, and lineage records inside Block 0–5
would violate the anti-fabrication rule ("never invent canonical authority").
Block 6 owns the live workspace snapshotter and canonical collector producers
that emit genuine SHA-256-bound `TargetSnapshot`, frontier, and lineage events
through `ControlPlane.submit()`.

## Acceptance Criteria to Close `TD-32` in Block 6

1. Canonical snapshot/frontier/lineage events are produced by real Block 6
   collectors and persisted in the `ControlPlane` event stream.
2. `resolve_state_binding_provenance(st)` returns a `SOURCED` (`reason_code == "OK"`) / resolved
   provenance object whose digests match the committed event stream (zero
   placeholder or zero digests).
3. `tests/e2e/test_cross_block_trace.py` asserts resolved provenance on the
   populated path while keeping a negative test asserting `BLOCKED`
   (`MISSING_CANONICAL_TARGET_SNAPSHOT`) when those canonical records are absent.
