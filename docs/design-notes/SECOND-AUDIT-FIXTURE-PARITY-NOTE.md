# Second Independent Audit Note — Registry-Routed Fixture Parity (X3-F2)

Add to the `NEON-AUDIT` second-audit checklist:

1. **Run `tools/fixture_parity_scan.py`** (also wired as step `[9/9]` in `tools/ci_fixture_step.sh`):
   - Verifies Master PAIR (`132`) and Block-2 SINGLE (`17`) fixtures strictly through `sclass.product.registry.evaluate(must_id, evidence, authority=test_auth)` instead of calling internal evaluators directly.
   - Expected: `mismatches=0`, `product/FIXTURE-PARITY-EXEMPTIONS.csv` empty (`0` rows) unless explicitly justified with Master line citation.
2. **Why this check was added (`X3-F2`, 2026-12-21)**:
   - Legacy `tools/fixture_runner.py` (`BLOCK2_17_SINGLE_BINDINGS`, including `F5-T5a`) and per-block `run_*_fixtures.py` scripts invoked internal evaluators directly (`evaluate_f5_gate(...)`), bypassing `registry.evaluate()` and `registry_adapters._eval_f5_must()`.
   - As a result, `registry.evaluate("PD-F5-005", ...)` returned `SATISFIED` for `DENY`, `DENIED`, `UNKNOWN_STATUS`, `""`, and garbage because `_eval_f5_must` returned `res.product_gate` and discarded `res.combined` / `res.action_result`.
3. **Multi-field result object adapter scan (`X3-F2` Part 2c)**:
   - `src/sclass/product/registry_adapters.py:986` (`_eval_f5_must` → `evaluate_f5_gate -> F5Result`): **FIXED** in X3-F2; now enforces exact closed-set `ALLOW`/`DENY` classification, rejects disagreement/unreadable/missing kernel decisions, preserves `MISSING`/`BLOCKED_ON_HUMAN` product blocks, and preserves `combined`/`action_result` in `explain`.
   - `src/sclass/product/registry_adapters.py:554` (`_eval_f2_must` → `evaluate_predicate_input -> EvaluationResult`): audited; every `EvaluationResult` construction keeps `outcome` consistent with `gate_output` (`UNVERIFIED` → `MISSING`/`BLOCKED_ON_HUMAN`, `VERIFIED` → `gate_out`). `EvaluationResult.error` is not copied to `gate_output.detail` when absent.
   - `src/sclass/product/predicate_evaluator.py:1599` (`evaluate_predicate_gate` → `EvaluationResult.gate_output`): same `EvaluationResult` envelope; consistent.
   - `src/sclass/product/registry_adapters.py:1447` (`evaluate_pd_ch2_053` → `ReleaseEvaluationOutput`): maps `res.status == "SATISFIED"` to `SATISFIED`, all else to `MISSING[PD-CH2-053]` with `res.detail` and `res.failures`, and **now preserves** `explain={"combined": "DENIED", "action_result": "BLOCKED"}` when `res.status == "DENIED"`.
4. **`DENIED` representation gap (`GateState` vs Master `L672`/`L684`/`L2347`)**:
   - `sclass.product.gate.GateState` defines only `{SATISFIED, MISSING, BLOCKED_ON_HUMAN}` (no `DENIED` member).
   - Both `PD-F5-005` (`F5-T5a`, Master `L672`/`L684`) and `PD-CH2-053` (`CH2-T53`, Master `L2347`) mandate combined `DENIED` when the kernel denies.
   - Until a Master erratum resolves this (`SPEC-DEFECT-R34-05` / `SPEC-DEFECT-R34-06` in `docs/design/MASTER-ERRATUM-R34-PENDING.md`), both adapters fail closed with `GateState.MISSING`, owning `must_id`, `failures=["MISSING[<must_id>]"]`, and exact `explain={"combined": "DENIED", "action_result": "BLOCKED"}`.
