# T6 — MCP Python SDK (`mcp==2.3.0`) Advisory Qualification (`UNVERIFIED`)

Status: **`UNVERIFIED (Local Sandbox + Advisory Review Completed; Zero CI Evidence)`**  
Registry record: `product/qualification/records/mcp_sdk.json` (`qualification_status: "UNVERIFIED"`, `reviewer_reference` empty, `qualified_adapters.json` = `{}`)  
Candidate lock: `product/qualification/locks/mcp-sdk.lock` (**28** hash-pinned packages; isolated from CI, `requirements*.txt`, `pyproject.toml`, `constraints.txt`, and `governance/VULN-LEDGER.json`)

## 1. Live Package Facts (`retrieved_at`: `2026-12-09T03:11:38.632120+00:00`)

- **PyPI package / version**: `mcp==2.3.0` (latest on PyPI at retrieval: `2.3.0`)
- **Source URLs**: `https://pypi.org/pypi/mcp/json` / `https://github.com/modelcontextprotocol/python-sdk`
- **Pinned tag / commit**: `v2.3.0@2118f14f8a19bc158d8a1cf90af58d85d187f849`
- **Licence SPDX**: `MIT` (`archived=False`)
- **Python range**: `>=3.10`
- **First release**: `0.9.1` (`2024-11-20`)
- **Latest (`2.3.0`) release date**: `2026-10-02`
- **Yanked flags**: `chosen_version_any_yanked=False` (`historical_yanked_files_count=0`)
- **Artifacts (`2.3.0`)**:
  - `mcp-2.3.0-py3-none-any.whl` (`bdist_wheel`, `sha256:dd0c44c089d16453e8ae31a3877a0054d7a2314caaa81f5e0541b9b1734b2377`)
  - `mcp-2.3.0.tar.gz` (`sdist`, `sha256:8b147a50441cf059dc88c684e0aeed3687f0aa0f39c6cde7b90330effd2b34d8`)

## 2. Full GitHub Security Advisory Review (12 Advisories)

Queried both `repos/modelcontextprotocol/python-sdk/security-advisories` and `advisories?ecosystem=pip&affects=mcp`: **0** advisories affect chosen version `mcp==2.3.0` (`unfixed_high_critical_affecting_chosen=[]`).

| GHSA ID | CVE ID | Severity | Affected Ranges | First Patched Versions | Affects `2.3.0` |
|---|---|---|---|---|---|
| `GHSA-3qhf-m339-9g5v` | `CVE-2025-53366` | `high` | `< 1.9.4` | `1.9.4` | `False` |
| `GHSA-5h93-6whr-6q8j` | `CVE-2026-116685` | `medium` | `>= 2.0.0, < 2.2.0; >= 1.8.0, < 1.30.0` | `2.2.0, 1.30.0` | `False` |
| `GHSA-84m7-p3x7-pcfv` | `CVE-2026-59951` | `high` | `>= 1.8.0, < 1.30.0; >= 2.0.0, < 2.2.0` | `1.30.0, 2.2.0` | `False` |
| `GHSA-9h52-p55h-vw2f` | `CVE-2025-66416` | `high` | `<1.23.0; < 1.23.0` | `1.23.0` | `False` |
| `GHSA-fmmv-w9g8-j3gc` | `CVE-2026-109527` | `high` | `< 1.29.1; >= 2.0.0, < 2.1.0` | `None in global field` | `False` |
| `GHSA-hvrp-rf83-w775` | `CVE-2026-52870` | `high` | `>= 1.23.0, <= 1.27.1` | `1.27.2` | `False` |
| `GHSA-j975-95f5-7wqh` | `CVE-2025-53365` | `high` | `< 1.10.0` | `1.10.0` | `False` |
| `GHSA-jpw9-pfvf-9f58` | `CVE-2026-52869` | `high` | `<=1.27.1; <= 1.27.1` | `1.27.2` | `False` |
| `GHSA-qx49-fqc8-xw99` | `CVE-2026-115563` | `high` | `>= 2.0.0a1, < 2.2.0; >= 1.9.1, < 1.30.0` | `2.2.0, 1.30.0` | `False` |
| `GHSA-rwrf-2pqf-9j8j` | `CVE-2026-116686` | `medium` | `>= 2.0.0, < 2.2.0; >= 1.10.0, < 1.30.0` | `2.2.0, 1.30.0` | `False` |
| `GHSA-vj7q-gjh5-988w` | `CVE-2026-59950` | `high` | `< 1.28.1` | `1.28.1` | `False` |
| `GHSA-w4fh-qvv9-3v23` | `CVE-2026-116684` | `medium` | `>= 2.0.0, < 2.2.0; >= 1.10.0, < 1.30.0` | `2.2.0, 1.30.0` | `False` |

## 3. Sandbox Install & Local Wire Conformance (WSL2 Linux, NOT CI)

- **Install runner**: `sclass.qualification.sandbox_runner.run_sandbox_install` with `--require-hashes --no-deps --no-index` against `product/qualification/locks/mcp-sdk.lock`
  - `install_digest`: `d44a688881e02928eaee8c27dff6cc105639a7b0bc4282bdb6ad692b8bad4956` (`1022` files installed)
  - Transcript: `product/qualification/transcripts/mcp_sdk_install_transcript.txt` (`sha256:fdf31b22838edf4704dedab711d8aa0ae6c8efb27723c8ef8dbb0e923edd52b8`)
- **Wire conformance (`create_mcp_app`)**: `3/17` cases matched the stdlib `SClassMCPServer` canonical envelope payload (`17/17` golden matches on stdlib; `14` SDK cases raised `UnexpectedToolError` -> `sqlite3.ProgrammingError` due to `anyio.to_thread.run_sync`)
  - Transcript: `product/qualification/transcripts/mcp_sdk_conformance_transcript.txt` (`sha256:1d1b4e6e309307cde84fafe2359da310f2f6f643c88c779770c97a557e143230`)
  - Structured report: `product/qualification/evidence/mcp_sdk_conformance.json` (`sha256:35e4faac895008144da0ed2b9ac4e45686ffa9665541b9603d3f510d29d53907`)

### Observed Divergences from Stdlib `SClassMCPServer` Path

1. `Thread-affinity failure in SDK tool execution: mcp==2.3.0 MCPServer executes sync tool wrappers via anyio.to_thread.run_sync(), causing TransportIdempotencyStore sqlite3 calls to fail with sqlite3.ProgrammingError (UnexpectedToolError) on every request that passes schema/version validation and reaches SQLite lookup, whereas stdlib SClassMCPServer.handle_jsonrpc passes 17/17 golden conformance cases deterministically on a single thread.`
2. `tools/list exposure: create_mcp_app exposes 10 tools unconditionally while SClassMCPServer default tools/list exposes 3 legacy tools (TD-24; include_v1=True needed for 10).`
3. `Call framing: SDK v1 tools accept nested argument {'envelope': <MCPRequestEnvelope>} and return CallToolResult(content=[TextContent(text=canonical_json)], structured_content={'result': canonical_json}) whereas stdlib handle_jsonrpc returns outcome.envelope directly (or indented JSON under tools/call).`
4. `Dependency footprint: mcp==2.3.0 installs 28 wheels (including starlette, uvicorn, sse-starlette, pydantic, cryptography, jsonschema) whereas stdlib SClassMCPServer requires zero extra MCP SDK dependencies.`

## 4. Recommendation for CL (Block 11 Production Path)

- **Recommended Block 11 production path**: Keep the **kernel-owned stdlib stdio JSON-RPC server** (`SClassMCPServer` + `src/sclass/mcp/wire/`) as the primary production MCP transport for Block 11. It passes all **17/17** golden wire conformance cases deterministically on a single thread with zero additional external runtime dependencies, whereas `mcp==2.3.0` (`MCPServer` / `anyio.to_thread.run_sync`) pulls 28 third-party wheels, wraps arguments under `{'envelope': ...}`, unconditionally exposes all 10 tools (`TD-24`), and breaks `TransportIdempotencyStore` thread affinity (`sqlite3.ProgrammingError`) unless refactored to per-call/async DB access.
- **Candidate SDK role**: Keep `mcp==2.3.0` recorded as `ADOPT-FALLBACK` (`UNVERIFIED`, eligible for the Block 3 factory, **not** `QUALIFIED` and **not** wired into CI) pending CL's Block 11 transport decision.
