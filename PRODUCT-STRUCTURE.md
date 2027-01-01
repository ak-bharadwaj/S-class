# S-Class v6.0.1 Product Structure & Architecture Blueprint

**Normative Authority:** `00-SPEC/S-CLASS-v6.0.1-FINAL-FIXED-DESIGN.md`  
**Date:** 2026-10-03  
**Status:** Canonical v6.0.1 Product Layout  

---

## 1. Architectural Zones & Authority Model

Per `01-ARCHITECTURE/S-CLASS-OSS-FIRST-ARCHITECTURE.md` and `00-SPEC/S-CLASS-v6.0.1-FINAL-FIXED-DESIGN.md`, the S-Class system operates under four strictly segregated runtime zones:

```text
                            USER / IDE / API
                                   |
                                   v
                         [ ZONE A: CANONICAL KERNEL ]
                         - Objective / Requirements
                         - Obligations / Decisions
                         - Single Authority EventStore (SQLite WAL)
                         - ReferenceReducer -> EngineeringState
                         - 14-Step ExecutionGate + NonceStore
                         - Ed25519 KeyDirectory
                                   |
                                   | (Authorized Lease + Tokens)
                                   v
                      [ ZONE B: CAPABILITY BROKER & ADAPTERS ]
                      - SClassClient (High-Level SDK)
                      - SClassMCPServer (IDE Protocol)
                      - CLI (tools/cli/sclass.py)
                      - Editor Adapters (VS Code, Cursor, Windsurf, Claude Code)
                      - Verifier Adapters (Schemathesis, Testcontainers, Playwright)
                      - OSS Bridges (SCIP, SQLGlot, OpenTelemetry, ACP)
                                   |
                                   | (Contained Dispatch)
                                   v
                         [ ZONE C: EXTERNAL RUNTIMES ]
                         - Sandboxed Subprocesses (Compilers, linters)
                         - External Agent Workers (OpenHands, mini-SWE-agent)
                         - Verifier Tool Binaries (pytest, ruff, playwright)
                                   |
                                   | (Quiescence Proof + Execution Records)
                                   v
                         [ ZONE D: EVIDENCE INGESTION ]
                         - ObservationCollector (Before/After fs diffs)
                         - MultiEngineVerificationPlane
                         - SignedEvidencePayload Receipts (Ed25519)
                         - EvidenceClosure & AcceptanceSnapshot
                                   |
                                   +---> Commits to Zone A
```

### The Single Authority Invariant
1. **Zero Competing Stores:** `SQLiteEventStore` is the **only** persistent canonical store. Projections, caches, graph indexes, and worktrees are rebuildable disposable planes.
2. **Zero Bypass Paths:** No code mutation may touch disk outside the 14-step `ExecutionGate.execute()` lifecycle.
3. **No Learned Acceptance:** LLMs and coding agents are Zone C untrusted workers. Worker completion or transcripts are never Acceptance. Acceptance requires verifiable evidence receipts in Zone D.
4. **Hierarchical Policy:** SDK Floor $\to$ Baseline Policy $\to$ Org Policy $\to$ Project Policy $\to$ Task Constraints. Lower layers may tighten but cannot weaken higher safety floors.

---

## 2. Repository Directory Blueprint

```text
S-CLASS/
├── 00-SPEC/
│   └── S-CLASS-v6.0.1-FINAL-FIXED-DESIGN.md    # Normative design authority (§0–§25)
│
├── 10-CONFORMANCE/
│   ├── c1-vectors.v6.0.1.json                  # Canonical serialization test vectors
│   ├── coverage-map.v6.0.1.json                # Full specification coverage map
│   ├── sclass_kernel_v6_0_1.py                 # Cryptographic primitives & c1 pack
│   ├── sclass_semantics_v6_0_1.py              # 260 canonical types, 56 events, reducer
│   ├── spec_integrity.py                       # Spec-to-code AST integrity verifier
│   ├── state-machines.v6.0.1.json              # State machine transition matrices
│   └── test_sclass_v6_0_1_conformance.py       # Conformance test suite (57 tests)
│
├── 20-RUNTIME/
│   ├── sclass_runtime_v6_0_1.py                # EventStore, ExecutionGate, KeyDirectory,
│   │                                           # Boundary, RecoveryEngine, ControlPlane
│   └── test_sclass_runtime_v6_0_1.py           # Core runtime unit tests
│
├── src/sclass/                                 # Core Python package (detailed in §2.1 below)
│
├── editors/                                    # Editor Extension Artifacts
│   └── vscode/                                 # VS Code Extension
│       ├── extension.js                        # VS Code extension client implementation
│       ├── package.json                        # VS Code extension manifest
│       └── README.md                           # Extension documentation
│
├── tools/                                      # Developer & Operational Tooling
│   ├── cli/                                    # Command Line Interface
│   │   └── sclass.py                           # sclass CLI entrypoint
│   ├── diagnostics/                            # System Health & Probes
│   │   ├── __init__.py                         # Diagnostics exports
│   │   └── doctor.py                           # SClassDoctor 5-point diagnostic probe
│   ├── mcp/                                    # Model Context Protocol Server
│   │   ├── __init__.py                         # MCP exports
│   │   └── sclass_mcp_server.py                # Stdio JSON-RPC 2.0 MCP server
│   ├── promote_canonical.py                    # Branch promotion utility
│   ├── run_all_s0_partitions.py                # S0 conformance partition runner
│   └── run_cr.py                               # Cosmic Ray mutation runner
│
├── tests/                                      # Test Suites (generated inventory in §2.2 below)
│   ├── adversarial/                            # Property-based Zero-Violation Tests
│   │   ├── test_zv1_to_zv5.py                  # ZV1–ZV5 security properties
│   │   └── test_zv6_to_zv10.py                 # ZV6–ZV10 lifecycle properties
│   ├── benchmarks/                             # Performance Contracts
│   │   └── test_perf_contracts.py              # Performance threshold benchmarks
│   ├── boundaries/                             # Architectural Product Boundaries
│   │   └── test_product_boundaries.py          # 23 tests proving all scaffolded boundaries
│   ├── e2e/                                    # Golden Vertical Slice
│   │   ├── conftest.py                         # Test fixtures
│   │   ├── helpers.py                          # Minimal test state builders
│   │   ├── test_golden_vertical_slice.py       # Autonomous intent -> release cycle
│   │   └── test_helpers_sanity.py              # Test helper validation
│   ├── errata/                                 # Errata Regressions
│   │   └── test_errata_regression.py           # ERR-001 through ERR-010 regressions
│   ├── intelligence/                           # Intent & Context Tests
│   │   └── test_compiler_and_world_model.py    # AST indexing & compiler tests
│   ├── interfaces/                             # Protocol Tests
│   │   └── test_mcp_server.py                  # JSON-RPC 2.0 MCP server tests
│   ├── stage_exit/                             # Survival Stage Exit Gates
│   │   ├── test_s1_exit.py                     # S1 crash recovery & replay equivalence
│   │   ├── test_s2_exit.py                     # S2 authority & execution gate
│   │   ├── test_s3_exit.py                     # S3 observation & evidence receipts
│   │   ├── test_s4_exit.py                     # S4 full K1–K12 crash recovery matrix
│   │   ├── test_s5_exit.py                     # S5 operating loop & scheduler
│   │   └── test_release_exit.py                # Signed release certificate evaluation
│   ├── verification/                           # Verifier Engine Tests
│   │   └── test_verification_engine.py         # Multi-engine execution tests
│   └── workers/                                # Worker Harness Tests
│       └── test_worker_harness.py              # Sandbox & patch application tests
│
├── policies.json                               # Baseline policy rules configuration
├── pyproject.toml                              # Build configuration & entrypoints
├── plugin.json                                 # Core plugin manifest
├── sclass.config.json                          # Workspace configuration
└── README.md                                   # Root documentation & branch taxonomy
```

### 2.1 Generated `src/sclass/` Package Layout

<!-- BEGIN_GENERATED_PACKAGES -->
```text
src/sclass/ (18 subpackages + root facade; generated by tools/gen_docs_counts.py)
├── __init__.py / client.py / runtime.py / semantics.py
├── adapters/          # IDE & Editor Hook Adapters (Claude Code, Cursor, VS Code, Windsurf)
├── cli/               # Package CLI entrypoint (`python -m sclass.cli`)
├── config/            # Hierarchical policy loader & canonical single definitions (`canonical.py`)
├── diagnostics/       # System health checks & `SClassDoctor` diagnostic probe
├── guidance/          # S3 StepPack compiler, provenance map, developer actions, zero-digest guard
├── integrations/      # Open-Source Bridges (ACP, OpenTelemetry, SCIP, SQLGlot)
├── intelligence/      # IntentCompiler & EngineeringWorldModelBuilder
├── knowledge/         # Package module
├── lifecycle/         # Package module
├── mcp/               # SClassMCPServer & Appendix D kernel JSON-RPC stdio wire contract
├── plugins/           # Extension plugin manifest & registry
├── product/           # Gate evaluators (195 MUSTs), Draft 2020-12 schemas, & Block 2-3 producers
├── qualification/     # F10 adapter qualification factory, sandbox runner, & trust keys
├── reference_impl/    # Reference EventStore, ExecutionGate, ControlPlane, & Worker
├── security/          # Pre-execution regex secret scanner
├── verification/      # MultiEngineVerificationPlane (pytest, hypothesis, ruff) & evidence signing
├── workers/           # WorkerHarness, SubprocessToolWorker, PatchAgentWorker
└── workspace/         # Git WorktreeManager, preflight scanner, & workspace containment
```
<!-- END_GENERATED_PACKAGES -->

### 2.2 Generated Automated Inventory Counts

<!-- BEGIN_GENERATED_COUNTS -->
### Automated Suite & Blueprint Inventory (3109 Test Functions / 200 Modules)
- **Source Python Modules (`src/sclass`)**: `200` modules across `18` subpackages (`19` package nodes incl. `<root>`)
- **MUST Allocation (`product/MUST-ALLOCATION-V4.csv`)**: `196` rows (`115` wired producers, `81` `WIRE-DEFERRED`)
- **JSON Schemas**: `50` (`49` Appendix A product + `1` qualification)
- **Test Inventory (AST)**: `3109` test functions across `288` test files (`10-CONFORMANCE`: `57`, `20-RUNTIME`: `35`)
<!-- END_GENERATED_COUNTS -->

---

## 3. Product Layer Invariants

| Layer | Responsibility | Allowed Dependencies | Authority State |
|---|---|---|---|
| **Core Kernel (`10-CONFORMANCE`, `20-RUNTIME`)** | Reducer, EventStore, KeyDirectory, ExecutionGate, Budgets | Python stdlib, `cryptography` | **SOLE CANONICAL AUTHORITY** |
| **Facade SDK (`src/sclass/client.py`)** | Programmatic client connecting to control plane | Core Kernel | Pure delegator; zero independent state |
| **Interfaces (`tools/mcp/`, `tools/cli/`)** | stdio JSON-RPC, terminal subcommands | SDK, Core Kernel | Input translation only; no bypass |
| **Editor Adapters (`src/sclass/adapters/`)** | Configuration of `.vscode/`, `.cursor/`, `.claude/` | SDK, MCP | Configuration generation only |
| **Verifier Adapters (`src/sclass/verification/adapters/`)** | Normalizing external tools (pytest, playwright) | External tool subprocesses | Normalizes to `SignedEvidencePayload` |
| **OSS Integrations (`src/sclass/integrations/`)** | AST parsing, code indexing, telemetry | `ast`, optional tools | Capability only; zero authority |
| **Workspace Management (`src/sclass/workspace/`)** | Preflight environment scan, isolated worktrees | `git`, `subprocess`, `shutil` | Sandbox provisioning |
| **Security (`src/sclass/security/`)** | Secret scanning in code / diffs | `re` | Fail-closed validation |
