# Block 6 Phase Pack — W6 (P10–P11, WI-250)

Generated from `tools/b6_musts_grounding.csv` and `sclass.product.check_registry.get_registry()`.

- **Engines / fallback**: pip-audit + cyclonedx-bom adapters, `cp.record_release_evaluation` (E-RUN-7, `provenance==()` per DEBT-15), kernel-owned `import_graph.py` for P11.
- **Host enforcement**: VS Code over stdio MCP (`--expose-v1-tools`); E0/E1 outside worker boundary, E2 inside ExecutionGate bwrap worker.
- **Process-source content**: Reference only (L20). Zero engine qualification grants in repo (L21).

## MUSTs (2)

| MUST | Class | Needs Engine | Gaming Fixture |
| --- | --- | --- | --- |
| `PD-CH2-053` | M/J | N | `CH2-T53/CH2-FT53` (master:L10350) |
| `PD-CH2-054` | M/E/J | N (kernel-internal evaluator; WI-014 tab | `CH2-T54/CH2-FT54` (master:L10358) |

## Sub-checks (8)

| Phase | Check ID | Class | Check Name | Failure Route |
| --- | --- | --- | --- | --- |
| P10 | `35dcd69fa3681c74e31f7c63cfe7075b76c968668240593e73f59808ceec49be` | M/J | P10-KERNEL-RELEASE | deny delivery; human route only through frozen path |
| P10 | `534da0dd2159bb684e5e9f92a184c1e8f7122b5297790b082a21ae6296f70384` | M | P10-CLOSURE | return P7/P9 |
| P10 | `a3321d26f4576268e2eab1e0389e0c1d795b2a4d9e8970dc51938199da88b146` | M | P10-FRESHNESS | invalidate/reverify |
| P10 | `5161b0470543511abee98057bb4e0f28883db22c888840e7ccef64d844f245e6` | E/J | P10-ROLLBACK | block or human Decision |
| P11 | `45615b977ce384c85b88a6db0bc02044bf8c48f4479eedca83fac8cba95fb7c9` | M | P11-SIGNAL-IDENTITY | discard ungrounded signal |
| P11 | `b8b9f3d230c79ab4465cbe1c988a8c7d2bec384fe503a20a7f103b43a68e3f76` | E | P11-CHANGE-IMPACT | over-invalidate if uncertain; route earliest affected phase |
| P11 | `a184bc8594290ffc82b3587b9d0937fc617c710a1373c0bcad399cfbd00d2a48` | M | P11-REENTRY | no background mutation; route to intake |
| P11 | `5dec9bc8d9d3a384f44be3b4f4b1b13d97c96ca1676b7aa03ffce4115993f6c3` | J | P11-POLICY | BLOCKED_ON_HUMAN |
