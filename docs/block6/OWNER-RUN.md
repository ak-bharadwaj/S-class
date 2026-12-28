# Authoritative T0 Owner Run (`OWNER-RUN.md`)

Builders only run **REHEARSAL** mode with ephemeral test keys (`tests/helpers/block6_authority.py`).
Authoritative execution requires the owner (Ak) to supply real Ed25519 trust anchors (`OWNER-DECISION I`)
and signed non-agent `ApprovalRecord`s.

## Required Inputs (Owner-Held)
1. **Trusted keys JSON** (`--keys <path>`): `schema_version: "1.0"`, non-empty `trusted_keys` list with Ed25519 64-hex `public_key_hex`, `status: "ACTIVE"`, and at least one `actor_kind: "HUMAN"` key.
2. **ApprovalRecord bundle JSON** (`--approvals <path>`): `schema_version: "1.0"`, non-empty `approvals` list with valid Ed25519 `signature_hex` (128 hex chars) signed by an `ACTIVE` `HUMAN` key (agent-signed approvals are rejected).
3. **Full owner authority bundle JSON** (`--bundle <path>` / `--authority <path>`): combines `schema_version: "1.0"`, `authority_mode: "AUTHORITATIVE"`, `trusted_keys`, `approvals`, and `signing_keys` (or `signing_keys_path`) for live `SClassControlPlane` submission. `REHEARSAL` bundles are rejected in `AUTHORITATIVE` mode.
4. **OI-047**: Owner approval of `PRODUCT-DEFINITION`.
5. **S-Bench N1**: `NOT RUN, BLOCKED_ON_OWNER (model access)`.

## Exact Commands
```bash
# Option A: validate keys + approvals and run the full product T0 flow
python tools/t0_owner_run.py \
  --keys /secure/path/owner_trusted_keys.json \
  --approvals /secure/path/owner_approval_records.json \
  --bundle /secure/path/owner_authority_bundle.json \
  --workspace /path/to/git-worktree \
  --db /path/to/authority.sqlite

# Option B: invoke the CLI directly (calls the exact same run_t0_product_flow)
python -m sclass.cli --db /path/to/authority.sqlite --workspace default \
  t0 run --workspace /path/to/git-worktree --authority /secure/path/owner_authority_bundle.json

# Verify raw artifacts and replay-vs-store digest equality
python tools/b6_no_fabrication_scan.py \
  --bundle /path/to/git-worktree/.sclass/t0_audit_bundle.json \
  --evidence-dir /path/to/git-worktree/.sclass/evidence
```

## Expected Output
- Any missing file, empty file, `{}`, malformed JSON, wrong type, bad Ed25519 signature, agent-signed approval, missing key, or `REHEARSAL`/`AUTHORITATIVE` mode mismatch exits **`2`** with **`BLOCKED_ON_HUMAN: ...`** on `stderr`.
- On valid owner inputs, both `t0_owner_run.py` and `sclass t0 run` execute the full public-API lifecycle (KF-0 bootstrap, real `bwrap` red-to-green `normalize_repo_relpath`, authorize, execute, evidence, assessment, obligation, release evaluation, P5/P6/P7/P10 gates, stdio MCP script, and double genesis replay into two fresh SQLite stores) and print:
  ```
  T0 mode=AUTHORITATIVE events=<N> mcp_ok=True replays_equal=True live=sha256:... replay1=sha256:... replay2=sha256:... bundle=sha256:...
  ```
  where `events` is non-zero (`> 0`, typically `30` canonical events) and `live == replay1 == replay2`.
- `b6_no_fabrication_scan.py` prints `NO_FABRICATION_SCAN: PASS unresolved=0`.

## VS Code MCP Config (CL Ruling D)
- Tracked template: `docs/block6/vscode-mcp.example.json`
- `.vscode/` is ignored by `.gitignore:55:.vscode/`; copy the template to `.vscode/mcp.json` locally instead of force-adding it.
