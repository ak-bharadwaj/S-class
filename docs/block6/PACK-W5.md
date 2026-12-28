# Block 6 Phase Pack — W5 (P9, WI-240)

Generated from `tools/b6_musts_grounding.csv` and `sclass.product.check_registry.get_registry()`.

- **Engines / fallback**: Bandit adapter (category 7; missing -> P9-HARDENING MISSING), review claim ledger, elephant/goldfish advisory pack (advisory only).
- **Host enforcement**: VS Code over stdio MCP (`--expose-v1-tools`); E0/E1 outside worker boundary, E2 inside ExecutionGate bwrap worker.
- **Process-source content**: Reference only (L20). Zero engine qualification grants in repo (L21).

## MUSTs (1)

| MUST | Class | Needs Engine | Gaming Fixture |
| --- | --- | --- | --- |
| `PD-CH2-052` | M/E/J | N (kernel-internal evaluator; WI-014 tab | `CH2-T52/CH2-FT52` (master:L10342) |

## Sub-checks (4)

| Phase | Check ID | Class | Check Name | Failure Route |
| --- | --- | --- | --- | --- |
| P9 | `cdee8476ea49cba41ecaf8e4cb52ed9151c377fa4760e1dcc9d3e4e92a9c2ffc` | M | P9-COMPLETENESS | missing task result → MISSING |
| P9 | `8c579da6ea7120084b6b6dfbe7f90db2b28c9ff3a2785ae303a680e7e565ddd5` | M | P9-FRESHNESS | invalidate and rerun P7 |
| P9 | `4b2806af83fd739f60a72d74cc3c7c4025ced99ae9cd05b7d7ebaa00a9b865ad` | M/E | P9-FINDINGS | open finding blocks |
| P9 | `be0eea3eb8323fb30d35a68c75340b38f1643e9e27d9454efc072ad34972165c` | E | P9-HARDENING | repair P8/P6/P5 or BLOCKED |
