# Block 6 Phase Pack — W4 (P8, WI-230)

Generated from `tools/b6_musts_grounding.csv` and `sclass.product.check_registry.get_registry()`.

- **Engines / fallback**: Kernel-owned stdlib-ast pattern matcher (`ast_matcher.py`, overrides ast-grep per WI-014 memo) + pytest loop + frozen RetryBudget.
- **Host enforcement**: VS Code over stdio MCP (`--expose-v1-tools`); E0/E1 outside worker boundary, E2 inside ExecutionGate bwrap worker.
- **Process-source content**: Reference only (L20). Zero engine qualification grants in repo (L21).

## MUSTs (1)

| MUST | Class | Needs Engine | Gaming Fixture |
| --- | --- | --- | --- |
| `PD-CH2-051` | M/E | N (kernel-internal evaluator; WI-014 tab | `CH2-T51/CH2-FT51` (master:L10334) |

## Sub-checks (4)

| Phase | Check ID | Class | Check Name | Failure Route |
| --- | --- | --- | --- | --- |
| P8 | `a4f872ecde2ab1919da2089da4b255721bd416439765077e5126211d22b1d6be` | E | P8-CAUSE | unknown cause → J |
| P8 | `752e2a05c293a86977596706d026418fbaba2c82b19efe1f4415b2d44f8e3510` | M/E | P8-EARLIEST | invalidate downstream; return earliest phase |
| P8 | `8a4ef6df02e574b86f58bc95c1a819fefd398c6fc87557256901f70e6d5ecb87` | M | P8-RETRY-BUDGET | escalate; BLOCKED |
| P8 | `2f50b89acb0da91eb9ac6557c0e209275e4285292a79ea6c0082a6b9f7e68591` | M/E | P8-REGRESSION | return P5/P6; no closure |
