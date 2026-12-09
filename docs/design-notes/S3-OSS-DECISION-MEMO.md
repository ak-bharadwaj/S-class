# S3-Plane OSS Decision Memo (`R9-257`..`R9-267`)

Status: **DESIGNED / EVIDENCE-RECORDED (`UNVERIFIED`; zero external engines `QUALIFIED`)**  
Machine-readable artifact: `product/oss-evidence/s3-decisions.json`  
Verifier script: `tools/verify_s3_oss_decisions.py`

## Scope & Decision Policy

Per Roadmap Appendix A and WI-014 Section D, every S3-plane OSS ledger record (`R9-257`..`R9-267`, 11 rows) receives exactly one decision in `{ADOPT-PRIMARY, ADOPT-FALLBACK, CONTENT-ONLY, DEFER, REJECT}` backed by live-retrieved repository/PyPI metadata (`source_url`, `retrieved_at`, or literal `UNVERIFIED` per G8 when upstream identity cannot be established) and mapped to an F10 category (`none` when outside the six normative Master F10 L973 categories).

- `ADOPT-FALLBACK` means **eligible to enter the Block 3 qualification factory only**; `qualification_status` remains **`UNVERIFIED`** (no CI evidence, no reviewer approval, zero `QUALIFIED` entries in `product/qualification/qualified_adapters.json`).
- Any package not required by a Block 5 or Block 6 requirement defaults to `DEFER`.

## 11-Row Decision Summary

| ID | Tool / Spec | Decision | F10 Category | Qual Status | Summary Rationale |
|---|---|---|---|---|---|
| `R9-257` | LiteLLM | `DEFER` | `none` | `NOT_APPLICABLE` | `BerriAI/litellm` (`litellm==1.112.3`, PyPI `MIT`, GH `NOASSERTION`); multi-provider LLM router not needed in Block 5/6. |
| `R9-258` | any-llm | `DEFER` | `none` | `NOT_APPLICABLE` | `mozilla-ai/any-llm` (`any-llm-sdk==1.57.0`, `Apache-2.0`); external LLM SDK not needed in Block 5/6. |
| `R9-259` | Instructor | `DEFER` | `none` | `NOT_APPLICABLE` | `567-labs/instructor` (`instructor==1.18.0`, `MIT`); LLM extraction wrapper unused by deterministic StepPack/Wire plane. |
| `R9-260` | Outlines | `DEFER` | `none` | `NOT_APPLICABLE` | `dottxt-ai/outlines` (`outlines==1.3.3`, `Apache-2.0`); constrained decoding unused by Block 5/6. |
| `R9-261` | BAML | `DEFER` | `none` | `NOT_APPLICABLE` | `BoundaryML/baml` (`baml-py==0.226.3`, GH `Apache-2.0`); sub-1.0 DSL unused by Block 5/6. |
| `R9-262` | Pydantic AI | `DEFER` | `none` | `NOT_APPLICABLE` | `pydantic/pydantic-ai` (`pydantic-ai==2.79.0`, `MIT`); external agent framework unused by Block 5/6. |
| `R9-263` | A2A protocol | `DEFER` | `none` | `NOT_APPLICABLE` | `a2aproject/A2A` (`Apache-2.0`); inter-agent protocol outside WI-121 MCP v1 scope. |
| `R9-264` | AGENTS.md convention | `CONTENT-ONLY` | `none` | `NOT_APPLICABLE` | `agentsmd/agents.md` (`MIT`); advisory projection/documentation convention only (`PD-CH7-008`), never gate authority. |
| `R9-265` | Model Context Protocol | `ADOPT-FALLBACK` | `none` | `UNVERIFIED` | `modelcontextprotocol/python-sdk` (`mcp==2.3.0`, `MIT`, 0 unfixed HIGH/CRITICAL advisories affecting `2.3.0`); hash-locked candidate for Block 3 factory fallback while kernel-owned stdlib JSON-RPC stdio server (`SClassMCPServer` + `src/sclass/mcp/wire/`) stays primary recommendation for Block 11. |
| `R9-266` | opencodex | `DEFER` | `none` | `NOT_APPLICABLE` | Upstream repo `UNVERIFIED` (competing GitHub search matches with conflicting licences including `MIT` and `AGPL-3.0`); not needed by Block 5/6. |
| `R9-267` | Plano | `DEFER` | `none` | `NOT_APPLICABLE` | `katanemo/plano` (`Apache-2.0`); prompt/model proxy gateway outside Block 5/6 scope. |

*(Full retrieved metadata, timestamps, and machine-checked invariants live in `product/oss-evidence/s3-decisions.json`, verified by `tools/verify_s3_oss_decisions.py`.)*
