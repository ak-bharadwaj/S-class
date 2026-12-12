# S-Class MCP Wire Contract v1 (`src/sclass/mcp/wire`)

Status: IMPLEMENTED (UNVERIFIED)

## Normative Master Appendix D Method Table (quoted verbatim)

> | Method | Required payload fields | Outcome |
> |---|---|---|
> | `session_open` | `task_ref`, `principal_ref`, `target_snapshot_ref`, `requested_capabilities` | canonical anchor + qualified supported capabilities |
> | `next_step` | `task_ref`, `phase`, `last_gate_digest` | deterministic StepPack and required anchors |
> | `artifact_submit` | `artifact_type`, `artifact_digest`, `task_ref`, `authority_class` | proposal validation and explicit accept/reject receipt |
> | `patch_validate` | `delta_ref`, `target_snapshot_ref`, `scope_digest`, `test_input_set_digest` | scope/check result, never independent authorization |
> | `failure_report` | `task_ref`, `adapter_result_ref`, `failure_fingerprint_inputs` | projection over structured receipt; retry consults frozen RetryBudget |
> | `developer_question` | `question_batch_digest`, `question_refs`, `answer_payload` | canonical Decision route where required |
> | `status` | `task_ref`, `cursor`, `page_size` | read-only F5 status projection |
>
> Response error codes and idempotency rules are defined in Chapter 7. Pagination default is 50 records and hard cap 200. Request payload cap defaults to 1 MiB, response payload to 1 MiB (pages default to 50 records); policy can lower but cannot silently raise security limits. Adapter timeout is supplied by the qualified capability record, not an arbitrary client value. NEVER let transport session metadata write canonical phase status.

## Chapter 7 §7.2 Error Enum (quoted verbatim)

> Error enum values: `INVALID_REQUEST`, `UNSUPPORTED_VERSION`, `NOT_AUTHORIZED`, `STALE_BINDING`, `DUPLICATE_REQUEST`, `RESOURCE_LIMIT`, `NOT_FOUND`, `ADAPTER_UNAVAILABLE`, `BLOCKED_ON_HUMAN`, `INTERNAL_ERROR`.

## Legacy Tools (Unchanged)

- `sclass_guide_task`, `sclass_validate_patch`, `sclass_get_status` remain preserved verbatim on `SClassMCPServer` (TD-25 retired `create_mcp_app` and all `mcp` SDK paths in `src/`, leaving the kernel-owned stdlib JSON-RPC stdio server under `SClassMCPServer` and `src/sclass/mcp/wire/` as the sole transport path).
- **TD-24 (Block 11)**: v1 methods are hidden from default `tools/list` (opt-in via `include_v1=True` / `expose_v1_tools=True`) solely because one legacy test (`tests/interfaces/test_mcp_server.py:80`) asserts the exact 3-tool set; default exposure for the VS Code host and updating that legacy test are scheduled for Block 11.
