# Evaluator Trust Boundary & Threat Model (B6-05 DEBT)

Status: IMPLEMENTED (UNVERIFIED) — Debt disposition recorded for B6-05.

## Threat Model & Boundary Invariant
1. **Sole Public Entry Point**: `sclass.product.registry.evaluate` (`src/sclass/product/registry.py`) is the single public trust boundary for evaluating product MUST obligations.
2. **In-Process Trusted Evaluators (B6-05 DEBT)**: Individual evaluator functions under `src/sclass/product/` (`evaluate_pd_*`, `evaluate_f*`, etc.) are in-process trusted library components inside the S-Class control plane. They use the shared `QUALIFIED_EVALUATOR_BOUNDARY` marker constant (enforced as a single definition in `src/sclass/config/canonical.py`) to reject accidental unauthenticated calls and are NOT exposed as an untrusted external boundary.
3. **Closed Input Enforcement at `registry.evaluate`**:
   - Caller-supplied authority must validate via `RegistryAuthority`.
   - Zero-digest strings at any depth fail closed (`ZERO_DIGEST_EVIDENCE:<path>`).
   - Both kwarg/positional evaluators (`single_dict_param=False`) and single-dict evaluators (`single_dict_param=True` via `SINGLE_DICT_ALLOWED_KEYS` in `src/sclass/product/registry_single_dict_keys.py`) reject undeclared keys fail-closed.
   - `needs_engine=True` MUSTs require a valid adapter reference verified against the adapter registry before dispatching.
4. **Caller Path Enforcement**:
   - No untrusted caller boundary (`src/sclass/mcp/`, `src/sclass/guidance/`, `src/sclass/client.py`, `tools/cli/`) may import or invoke individual `evaluate_pd_*` or `evaluate_f*` functions directly; all MUST evaluations route through `sclass.product.registry.evaluate`.
   - Permanently guarded by AST inspection in `tests/remediation/test_evaluator_trust_boundary.py`.
