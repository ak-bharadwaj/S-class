# Authoritative T0 Owner Run (`OWNER-RUN.md`)

Builders only run **REHEARSAL** mode with ephemeral test keys (`tests/helpers/`).
Authoritative execution requires the owner (Ak) to supply real trust anchors (`OWNER-DECISION I`).

## Required Inputs (Owner-Held)
1. **Trusted keys JSON** (`--keys <path>`): Ed25519 public key directory and custody record (`governance/REGISTRY-TRUSTED-KEYS.json` stays empty in git during Block 6).
2. **ApprovalRecord bundle JSON** (`--approvals <path>`): Signed non-agent `ApprovalRecord`s for each qualified engine adapter (`product/qualification/qualified_adapters.json` stays `{"adapters": {}}` in Block 6).
3. **OI-047**: Owner approval of `PRODUCT-DEFINITION`.
4. **S-Bench N1**: `NOT RUN, BLOCKED_ON_OWNER (model access)`.

## Exact Commands
```bash
python tools/t0_owner_run.py \
  --keys /secure/path/owner_trusted_keys.json \
  --approvals /secure/path/owner_approval_records.json \
  --workspace /path/to/git-worktree \
  --db /path/to/authority.sqlite

python -m sclass.cli --db /path/to/authority.sqlite --workspace default \
  t0 run --workspace /path/to/git-worktree --authority /secure/path/owner_authority_bundle.json

python tools/b6_no_fabrication_scan.py \
  --bundle /path/to/git-worktree/.sclass/t0_audit_bundle.json \
  --evidence-dir /path/to/git-worktree/.sclass/evidence
```

## Expected Output
- `t0_owner_run.py` exits `0` (`OWNER_INPUTS_VALIDATED`), refusing with exit `2` (`BLOCKED_ON_HUMAN`) if any owner input is missing.
- `sclass t0 run` prints `T0 mode=AUTHORITATIVE mcp_ok=True replays_equal=True bundle=sha256:...`.
- `b6_no_fabrication_scan.py` prints `NO_FABRICATION_SCAN: PASS unresolved=0`.

## VS Code MCP Config (CL Ruling D)
- Tracked template: `docs/block6/vscode-mcp.example.json`
- `.vscode/` is ignored by `.gitignore:55:.vscode/`; copy the template to `.vscode/mcp.json` locally instead of force-adding it.
