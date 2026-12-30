# S-Class: Universal Trust & Control Plane

<!-- BEGIN_GENERATED_HEADER -->
> **Version**: Kernel v6.0.1 / Product Design v6.0.2  
> **Status**: IMPLEMENTED (UNVERIFIED) — S0 through S5 + K1–K12 + IDE MCP Wire v1  
> **Normative Contract**: `00-SPEC/S-CLASS-v6.0.1-FINAL-FIXED-DESIGN.md` & `docs/design/S-CLASS-v6.0.2-MASTER-PRODUCT-DESIGN.md`  
<!-- END_GENERATED_HEADER -->

S-Class is the universal trust and control plane between autonomous AI coding agents and developer workspaces. Operating as an IDE governance plugin, it enforces that AI model or user actions altering workspace state require verifiable authority, bounded execution leases, deterministic observation, independent multi-engine verification, and canonical event reduction.

---

## Branch Taxonomy & Repository Map

To avoid confusion when navigating the repository, branches are strictly divided into **Active Development Lines** and **Historical Archives**:

```mermaid
gitGraph
   commit id: "legacy-v5"
   branch archive/v5-pre-canonical
   commit id: "v5-archive-head"
   checkout main
   branch research
   commit id: "research-head"
   checkout main
   branch working-pre-d0
   commit id: "pre-d0-head"
   checkout main
   branch survival-v0
   commit id: "survival-head"
   checkout main
   commit id: "787e8a1 (v6.0.1-canonical)"
   commit id: "P0-Security-Enclosure"
   commit id: "K1-K12-Durability"
   commit id: "Intelligence-Compiler"
   commit id: "MCP-IDE-Plugin (HEAD)"
```

### 1. Active Development Branches
* **`integration-r30-b1`** *(Primary / Default Integration Branch)*:
  The active integration branch for S-Class Blocks 0–5 (runtime, fail-closed `ExecutionGate`, K1–K12 crash consistency engine, multi-engine verification plane, product gate evaluators, and stdio MCP server with Appendix D v1 wire contract).
* **`v6.0.1-canonical`**:
  The upstream-synchronized canonical reference branch tracking the frozen v6.0.1 specification line.

*(Note: legacy `main` is not the active integration target; all stacked PRs target `integration-r30-b1`.)*

### 2. Historical & Archived Branches (Do Not Delete)
* **`archive/v5-pre-canonical`**:  
  Safety archive backing up the entire pre-v6 legacy `main` branch before the v6.0.1 canonical promotion. Preserves all past commit history and documentation.
* **`survival-v0`**:  
  Historical branch containing the early v5 survival-mode architecture prototype.
* **`working-pre-d0`**:  
  Historical branch containing early development prior to the D0 canonical event store milestones.
* **`research`**:  
  Historical exploratory research branch.
* **`audit/truth-and-authority-gate`**:  
  Local audit checkpoint from the September 25 DEFECT-07 compliance evaluation.

---

## Architecture Overview

S-Class replaces fragmented heuristics with a mathematically rigorous, fail-closed state machine architecture:

```text
IDE User / Plain English Prompt
    ↓
Intent-to-Engineering Compiler (src/sclass/intelligence)
    ↓
Engineering World Model & ContextPackage Guardrails
    ↓
ActionRequest / WorkProposal
    ↓
Authority / Policy Conjunction
    ↓
Admission & Capability Token (14-Step Gate)
    ↓
Descriptor-Relative Snapshot Boundary & Quiescence Proof
    ↓
Runtime Execution (Subprocess / Patch Agent)
    ↓
Independent Observation Diff & Receipt Capture
    ↓
Multi-Engine Verifier (Pytest, Hypothesis, Ruff)
    ↓
Signed Evidence Closure
    ↓
Canonical Reducer & SQLite EventStore (WAL + FULL)
    ↓
Replay-Equivalence & Release Evaluation (ReleaseVerdict.READY)
```

---

## Repository Structure

The canonical v6.0.1 repository is organized into strict, decoupled layers:

```text
.
├── 00-SPEC/
│   └── S-CLASS-v6.0.1-FINAL-FIXED-DESIGN.md   # Active normative contract and formal specification
├── 10-CONFORMANCE/
│   ├── sclass_semantics_v6_0_1.py            # Canonical semantic kernel (260 types, 56 events, C1)
│   ├── test_sclass_v6_0_1_conformance.py      # Conformance & 24 adversarial gates
│   ├── test_sclass_v6_0_1_property.py         # Hypothesis property verification matrices
│   ├── c1-vectors.v6.0.1.json                 # C1 canonicalization test vectors
│   └── state-machines.v6.0.1.json             # Canonical state transition definitions
├── 20-RUNTIME/
│   ├── sclass_runtime_v6_0_1.py               # ExecutionGate, LinuxExecutionBoundary, ControlPlane
│   └── test_sclass_runtime_v6_0_1.py          # End-to-end runtime & verification lifecycle tests
├── src/sclass/                                # Core package (16 subpackages + root facade; detailed below)
├── tests/
│   ├── adversarial/                           # ZV1–ZV10 Zero-Violation property tests
│   ├── benchmarks/                            # SLA & scale performance contract tests
│   ├── e2e/                                   # Golden vertical slice end-to-end tests
│   ├── errata/                                # ERR-001 through ERR-010 regression tests
│   ├── intelligence/                          # Intent compiler & world model tests
│   ├── interfaces/                            # MCP stdio JSON-RPC server tests
│   ├── stage_exit/                            # S1–S5 & K1–K12 crash consistency exit tests
│   ├── verification/                          # Verification engine & injection sanitization tests
│   └── workers/                               # Worker harness security & fail-closed tests
├── tools/
│   ├── cli/sclass.py                          # High-level CLI commands (sclass run, verify, release)
│   ├── mcp/sclass_mcp_server.py               # Stdio MCP Server (JSON-RPC 2.0)
│   ├── promote_canonical.py                   # Canonical promotion tool
│   ├── run_all_s0_partitions.py               # S0 5-partition mutation runner
│   └── run_cr.py                              # Cosmic Ray mutation testing wrapper
├── pyproject.toml                             # Package build definition & test configuration
├── cosmic-ray.toml                            # Cosmic Ray mutation configuration
└── S0_CLOSURE_REPORT.md                       # Executable S0 certification evidence
```

### Package Layout (`src/sclass`)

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

---

## Verification & Test Execution

<!-- BEGIN_GENERATED_COUNTS -->
### 1. Run Automated Test Suite (2995 Test Functions Across 266 Files)
- **Source Python Modules (`src/sclass`)**: `198` modules across `18` subpackages (`19` package nodes incl. `<root>`)
- **MUST Allocation (`product/MUST-ALLOCATION-V4.csv`)**: `196` rows (`115` wired producers, `81` `WIRE-DEFERRED`)
- **JSON Schemas**: `50` (`49` Appendix A product + `1` qualification)
- **Test Inventory (AST)**: `2995` test functions across `266` test files (`10-CONFORMANCE`: `57`, `20-RUNTIME`: `35`)
<!-- END_GENERATED_COUNTS -->
```bash
python -m pytest tests/ 10-CONFORMANCE/ 20-RUNTIME/
```

### 2. Verify Adversarial & Durability Properties
```bash
# ZV1 through ZV10 Zero-Violation Gates
python -m pytest tests/adversarial/

# K1 through K12 Full Crash Consistency Matrix
python -m pytest tests/stage_exit/test_s4_exit.py
```

### 3. Verify Spec Integrity & Linting
```bash
python 10-CONFORMANCE/spec_integrity.py
python -m ruff check src tests tools
```

---

## IDE Integration via MCP Server

To use S-Class as an autonomous Senior Staff co-pilot in **VS Code**, **Cursor**, **Windsurf**, or **Antigravity**, register the stdio server in your editor's MCP configuration (`mcpServers`):

```json
{
  "mcpServers": {
    "sclass": {
      "command": "python",
      "args": ["tools/mcp/sclass_mcp_server.py"],
      "env": {
        "PYTHONPATH": "."
      }
    }
  }
}
```

### Available Tools:
1. `sclass_guide_task(intent: str)`: Indexes repository symbols and returns structured architectural guardrails, constraints, and test obligations for the IDE model.
2. `sclass_validate_patch(patch: str, target_file: str)`: Runs the proposed diff through the sandboxed 14-step `ExecutionGate` and multi-engine verifiers before admitting changes.
3. `sclass_get_status()`: Inspects active obligations, budget allocations, and release readiness.

---

## CI & Platform Scope (Truth Table)

| Surface | Status in CI | Notes |
| --- | --- | --- |
| Ubuntu Linux (`ubuntu-22.04`, `ubuntu-24.04`, Python 3.11–3.13) | CI-EXECUTED | Authoritative CI matrix (`S-Class CI`: Python 3.11–3.13 Verification, E4 Mutation Battery, Revert-Mutant Runners + bwrap, M5 cgroup v2, M6 AppArmor fallback, Baseline Truth) |
| Windows / macOS hosts | NOT CI-TESTED | Out of scope for current CI matrix; host-specific runs are ENV only |
| Frozen kernel (`00-SPEC/`, `10-CONFORMANCE/`, `20-RUNTIME/`) | HASH-CHECKED | Diff-bound errata (`E-SEM-1`, `E-SEM-2`, `E-SEM-3`, `E-SM-1`, `E-RUN-1`, `E-RUN-2`, `E-RUN-3`) enforced by `gate_frozen_diff.py` and `tests/guards/` |
| Registry signing keys (`governance/REGISTRY-TRUSTED-KEYS.json`) | EMPTY (FAIL-CLOSED) | Owner key custody pending (`OWNER-DECISION I`); `product/qualification/qualified_adapters.json` ships `{}` |
| Root `LICENSE` / `NOTICE` files | PRESENT (`DEBT-01` FIXED) | Unmodified Apache-2.0 `LICENSE` + PyPI-metadata `NOTICE` (`Copyright 2026 the S-Class authors`; flagged `certifi`/`hypothesis` MPL-2.0, `yattag` LGPL) |
| `requirements-audit.txt` (`filelock==4.7.0`) | CLEAN (`MF-07` FIXED) | 0 OSV advisories across all lockfiles under `requires-python >=3.11` (Python 3.10 dropped per Decision D1) |

---

## License
Apache-2.0 (`LICENSE`). Third-party notices are recorded in `NOTICE` (`Copyright 2026 the S-Class authors`).
