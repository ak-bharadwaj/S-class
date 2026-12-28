# Block 6 Pack W1 (P0–P2, WI-200)

## Scope (6 MUSTs)
| MUST | Phase | Class | Engine / Internal | Fallback when missing |
| --- | --- | --- | --- | --- |
| `PD-CH2-056` | P1 | M | kernel-internal (`lifecycle_p1_p4`) | `MISSING[PD-CH2-056]` |
| `PD-CH2-057` | P1 | M | kernel-internal (`lifecycle_p1_p4`) | `MISSING[PD-CH2-057]` |
| `PD-F1-004` | P2 | M/E | `ANY_DECLARED` (rehearsal: `jsonschema`/`pytest`) | `MISSING[PD-F1-004]` (`ENGINE_NOT_QUALIFIED`) |
| `PD-F7-003` | P1 | E | `repository-intelligence` (`ripgrep` + stdlib `ast`) | `MISSING[PD-F7-003]` (`ENGINE_NOT_QUALIFIED`) |
| `PD-F7-004` | P1 | E | `repository-intelligence` (pre-delta view) | `MISSING[PD-F7-004]` (`ENGINE_NOT_QUALIFIED`) |
| `PD-F7-006` | P1 | E | `repository-intelligence` (post-delta overlay) | `MISSING[PD-F7-006]` (`ENGINE_NOT_QUALIFIED`) |

## Engine Memo (PK2 — WI-014 Override)
- Tree-sitter is NOT used (fails >=1.0 rule; deferred to Block 11). Discovery uses `ripgrep` (structured `--json`) + kernel-owned stdlib `ast` (`collect_python_symbols`).
- Spec Kit / BMAD are withdrawn (WEAK); P2 uses Master F1/F2 executable contract format.
- Tracked `product/qualification/qualified_adapters.json` stays `{}` (L21). No engine is qualified without Ak's `ApprovalRecord`.

## Host Enforcement (PK6)
- VS Code connects over stdio MCP only (`--expose-v1-tools`, documented in `.vscode/mcp.json` in PR 6e).
- Enforcement level: **E0** (advisory / transport only) outside the S-Class bubblewrap worker boundary; **E2** inside `ExecutionGate` / `bwrap`.

## Sub-check Summary (PK8)
- §2.6 P0: 6 sub-checks (`Profile completeness`, `Work-type resolution`, `Risk floor`, `Required depth`, `Profile observations`, `Human profile gate`).
- §2.7 P1: 6 sub-checks (`Target identity`, `Declared-area coverage`, `Context admissibility`, `High-impact unknown closure`, `Change-surface completeness`, `Dependency map`).
- §2.8 P2: 8 sub-checks (`Requirement identity/uniqueness`, `Binding authority`, `No PROPOSED requirement relied upon`, `Provenance`, `Testability`, `Contradiction`, `Scope completeness`, `Traceability seed`).
