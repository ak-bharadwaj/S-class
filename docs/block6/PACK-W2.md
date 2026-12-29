# Block 6 Pack W2 (P3–P4, WI-210)

## Scope (17 MUSTs)
| MUST | Phase | Class | Evaluator module (via `registry.evaluate`) | Fallback when missing |
| --- | --- | --- | --- | --- |
| `PD-CH2-013` | P3 | M | `lifecycle_p3a` | `MISSING[PD-CH2-013]` |
| `PD-CH2-014` | P3 | M | `lifecycle_p3a` | `MISSING[PD-CH2-014]` |
| `PD-CH2-015` | P3 | M | `lifecycle_p3a` | `MISSING[PD-CH2-015]` |
| `PD-CH2-016` | P3 | M | `lifecycle_p3a` | `MISSING[PD-CH2-016]` |
| `PD-CH2-017` | P3 | M | `lifecycle_p3a` | `MISSING[PD-CH2-017]` |
| `PD-CH2-018` | P3 | M | `lifecycle_p3a` | `MISSING[PD-CH2-018]` |
| `PD-CH2-020` | P3 | M/E | `lifecycle_p3b` | `MISSING[PD-CH2-020]` |
| `PD-CH2-021` | P3 | M | `lifecycle_p3b` | `MISSING[PD-CH2-021]` |
| `PD-CH2-022` | P3 | M | `lifecycle_p3b` | `MISSING[PD-CH2-022]` |
| `PD-CH2-023` | P3 | M/E | `lifecycle_p3b` | `MISSING[PD-CH2-023]` |
| `PD-CH2-024` | P3 | M | `lifecycle_p3b` | `MISSING[PD-CH2-024]` |
| `PD-CH2-025` | P3 | M/J | `lifecycle_p3b` | `MISSING[PD-CH2-025]` |
| `PD-CH2-026` | P3 | M | `lifecycle_p3c_p8_p10` | `MISSING[PD-CH2-026]` |
| `PD-CH2-028` | P3 | M | `lifecycle_p3c_p8_p10` | `MISSING[PD-CH2-028]` |
| `PD-CH2-029` | P4 | M | `lifecycle_p1_p4` | `MISSING[PD-CH2-029]` |
| `PD-CH2-031` | P4 | M | `lifecycle_p1_p4` | `MISSING[PD-CH2-031]` |
| `PD-CH2-032` | P4 | M/E/J | `lifecycle_p1_p4` | `BLOCKED_ON_HUMAN[PD-CH2-032]` / `MISSING[PD-CH2-032]` |

## Engine Memo (PK2)
- All 17 MUSTs route through `sclass.product.registry.evaluate` (`needs_engine=False` in `registry_table.py`).
- Dependency graphs use stdlib `ast` import extraction fallback when `networkx`/`pydeps` are unqualified.
- Taskmaster / Beads / Backlog.md are reference content only (L20).

## Sub-check Summary (PK8)
- §2.9 P3: 10 sub-checks (`P3-DOMAIN-COVERAGE` .. `P3-SUBSTANCE`).
- §2.10 P4: 6 sub-checks (`P4-ENTRY-APPLICABILITY` .. `P4-VERIFIER-QUAL`).

## Roadmap Notes (`SD-02` Ruling — Option A)
- Per the WI-014 engine memo, `networkx` and `pydeps` are **non-evidence tools** in Block 6; the kernel-owned stdlib `ast` `ImportGraph` (`src/sclass/lifecycle/import_graph.py`) is the canonical fallback.
- `deptry` and `SQLGlot` move to **PASS 2** (`src/sclass/integrations/sqlglot_analyzer.py` remains unused in PASS 1).
