# PR 7a Repository-Wide Literal-Fact & Key-Mismatch Sweep (7a-9, Rule L34)

Tool: `tools/b7_literal_sweep.py`
Base summary: `total_hits=47 counts={"A_HEX_LITERAL": 23, "B_EVIDENCE_LITERAL": 12, "C_OR_FALLBACK": 12} key_mismatches=2`
Post-7a summary: `total_hits=37 counts={"A_HEX_LITERAL": 22, "B_EVIDENCE_LITERAL": 2, "C_OR_FALLBACK": 13} key_mismatches=1`

## Fixed in PR 7a (7a-10)

| Item | Location | Base Hit | Fix & Verification |
|---|---|---|---|
| `7a-10(A)` | `src/sclass/product/producers/b3_qualification.py:148` | `D_KEY_PAIR adapter_registry_entry`: `only_in_reader=['qualification_status']` (registry writes `'status'`) | Shared `REGISTRY_ENTRY_STATUS_KEY = "status"` from `adapter_registry.py`; `b7_literal_sweep.py` now reports `OK`; real writer->loader->producer test in `test_7a_real_path.py::test_7a10a_pd_ch3_011_real_registry_writer_round_trip` |
| `7a-10(B)` | `src/sclass/product/producers/b2_f4_f8.py:133,137,140,216,219-221,223,225` | 10 hits: `floor_enforcement_checked=True`, `ddl_present=True`, `budget_exhausted=False`, `checks=[{'status':'SATISFIED'}]`, `timeout_ms=5000`, `elapsed_ms=100`, `relevant_input_digests=['sha256:'+'1'*64]`, `kernel_execution_gate='ALLOW'` | Replaced with optional dataclass fields defaulting to `None` (omitted -> evaluator `MISSING`); `test_7a10b_b2_f4_f8_omitted_inputs_fail_closed` |
| `7a-10(C)` | `src/sclass/product/registry_adapters.py:940-943`, `gate_evaluator.py:300` | `PD-F5-004` accepted omitted `relevant_input_digests` when `pinned_evaluator_version` present | Enforced `MASTER-ERRATUM-R34` `R34-01` (`B7-R13`) in both modules; `test_7a10c_pd_f5_004_r34_01_with_pinned_evaluator_version`; reused `is_zero_digest` (no `'0'*64` literal) |
| `7a-10(D)` | `src/sclass/qualification/trust_keys.py:94` | `is_valid_sha256_hex(pub_hex, allow_zero=True)` accepted all-zero public key | Changed to `allow_zero=False`; `test_7a10d_trust_keys_rejects_all_zero_public_key` |

## Remaining Hits Classification (All 37 Hits + 1 Key Pair)

| Kind | File:Line | Classification | Justification / Owner |
|---|---|---|---|
| `A_HEX_LITERAL` | `src/sclass/config/canonical.py:111,143,179` | `CONSTANT-BY-SPEC` | Canonical zero-digest rejection patterns (`is_zero_digest`) |
| `A_HEX_LITERAL` | `src/sclass/intelligence/compiler.py:424,433,445` | `DEFECT` (deferred `7e-2`) | Fixed `config_digest` placeholders (`1*64`, `2*64`, `3*64`) — scheduled in PR `7e-2` |
| `A_HEX_LITERAL` | `src/sclass/lifecycle/t0_authority.py:26` | `CONSTANT-BY-SPEC` | Zero-digest rejection sentinel constant |
| `A_HEX_LITERAL` | `src/sclass/mcp/wire/handlers.py:130,131` | `DEFECT` (deferred `7e-2`) | Default static MCP pin args (`1*64`, `2*64`) — removed in PR `7e-2` |
| `A_HEX_LITERAL` | `src/sclass/product/adapter_qualification_contract.py:198` | `CONSTANT-BY-SPEC` | Zero-digest rejection guard |
| `A_HEX_LITERAL` | `src/sclass/qualification/adapter_registry.py:94` | `CONSTANT-BY-SPEC` | Zero-digest rejection guard |
| `A_HEX_LITERAL` | `src/sclass/qualification/conformance_runner.py:470,554` | `DERIVED` | Oracle comparison target (distinct from `adapter_digest`) |
| `A_HEX_LITERAL` | `src/sclass/qualification/f10_validation.py:116,144` | `TEST-OR-FIXTURE-ONLY` | `build_approval_context_payload` (only called by `tests/`/`tools/`); ledgered as `DEBT-31` |
| `A_HEX_LITERAL` | `src/sclass/qualification/facts.py:175,180` | `CONSTANT-BY-SPEC` | Zero-commit/zero-digest rejection guard |
| `A_HEX_LITERAL` | `src/sclass/qualification/sandbox_runner.py:132,160,462` | `CONSTANT-BY-SPEC` | Zero-hash placeholder rejection guard |
| `A_HEX_LITERAL` | `src/sclass/reference_impl/worker.py:199,209` | `CONSTANT-BY-SPEC` | Reference impl adjacent (not edited per 7a-9) |
| `B_EVIDENCE_LITERAL` | `src/sclass/lifecycle/phases/p10.py:57` | `CONSTANT-BY-SPEC` | `explain["debt_15_provenance"] = "NON_EMPTY_PROVENANCE_DENIED"` fail-closed reason label |
| `B_EVIDENCE_LITERAL` | `src/sclass/product/producers/b2_cache_f1_f4.py:455` | `CONSTANT-BY-SPEC` | Routing discriminator required by `registry_adapters.py:589-607` `_F3_DISCRIMINATORS`; real provenance verified by `evaluate_claim` |
| `C_OR_FALLBACK` | `src/sclass/guidance/producers.py:202` | `DERIVED` | Empty string display normalization on `res.step_pack_digest` |
| `C_OR_FALLBACK` | `src/sclass/guidance/steppack.py:394` | `DERIVED` | Empty string normalization on `blockers_digest` |
| `C_OR_FALLBACK` | `src/sclass/lifecycle/run.py:253` | `DERIVED` | Passes `""` when `target_binding_digest` is `None` -> `PD-CH2-044` returns `MISSING` |
| `C_OR_FALLBACK` | `src/sclass/lifecycle/t0_inputs.py:420` (x2) | `DERIVED` | Adapter verdict missing -> `"MISSING"` (fail-closed) |
| `C_OR_FALLBACK` | `src/sclass/lifecycle/t0_inputs.py:1095,1096` | `DERIVED` | `mypy`/`ruff` verdict missing -> `"MISSING"` (fail-closed) |
| `C_OR_FALLBACK` | `src/sclass/product/audit_export.py:241` | `CONSTANT-BY-SPEC` | Genesis sentinel label when event stream empty |
| `C_OR_FALLBACK` | `src/sclass/product/claim_ledger.py:152` | `DERIVED` | Empty string serialization on optional digest field |
| `C_OR_FALLBACK` | `src/sclass/product/registry_adapters.py:123` | `DERIVED` | Empty tuple when `input_digests` absent |
| `C_OR_FALLBACK` | `src/sclass/qualification/adapter_registry.py:241,243` | `DERIVED` | Empty list/string when approval set lacks entries (fails closed) |
| `C_OR_FALLBACK` | `src/sclass/qualification/adapters/b6_common.py:191` | `DERIVED` | Unavailable binary digest label (fail-closed) |
| `D_KEY_PAIR` | `qualification_record` | `DERIVED` | `unsupported_verified_claims` is an evaluator input computed/checked by `evaluate_pd_ch6_014_oss_qualification_record`, not a stored field |
