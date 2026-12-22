# Master Product Design Erratum — R34 (PENDING)

Pending erratum items discovered during X4 Addendum A (`tests/block3/test_missing_negative_musts.py`
negative-MUST audit against `docs/design/S-CLASS-v6.0.2-MASTER-PRODUCT-DESIGN.md`).
No edits have been applied to the frozen Master design file; these items are
queued for owner review in the next Master erratum cycle.

| ID | MUST | Master Line | Finding | Proposed Fix |
| --- | --- | ---: | --- | --- |
| `SPEC-DEFECT-R34-01` | `PD-F5-004` | `L671` | Requirement mandates cache/explain-why derivation from the same canonical input digest and replay equivalence, but `F5-T4` specifies only the positive fixture ("identical gate and explanation inputs") with no explicit negative `MISSING[PD-F5-004]` failure case. | Add explicit negative fixture `F5-T4n`: missing/empty/zero `relevant_input_digests` → `MISSING[PD-F5-004]`. |
| `SPEC-DEFECT-R34-02` | `PD-CH5-005` | `L3641` | `CH5-T5` states "agent-invented counter / zero denominator → rejected / N/A" without pinning `MISSING[PD-CH5-005]` as the exact gate-output ID for the rejected counter case (separate from `PD-F9-002` missing denominator). | Specify `MISSING[PD-CH5-005]` for invalid/negative/invented counters and `SATISFIED` with `explain.state = NOT_APPLICABLE` for zero denominator. |
| `SPEC-DEFECT-R34-03` | `PD-F6-003` | `L731` | `F6-T3` specifies only positive link-ID stability across revisions ("same `link_id`; `SATISFIED`") with no explicit negative `MISSING[PD-F6-003]` output ID for a tampered/unstable `link_id`. | Add explicit negative fixture `F6-T3n`: tampered/mismatched `link_id` → `MISSING[PD-F6-003]`. |
| `SPEC-DEFECT-R34-04` | `PD-F6-006` | `L734` | `F6-T6` distinguishes planned vs realized coverage, but does not state the precedence order between `PD-F6-002` (orphan node detection) and `PD-F6-006` (missing target obligation / admissible evidence in realized mode). | Specify `MISSING[PD-F6-006]` when a planned chain without obligations/evidence is evaluated under `mode=realized`, before reporting `TEST-*` as an orphan under `PD-F6-002`. |
| `SPEC-DEFECT-R34-05` | `PD-F5-005` | `L672, L684` | `F5-T5a` specifies `expected_combined_result: DENIED`, whereas `GateState` only contains `{SATISFIED, MISSING, BLOCKED_ON_HUMAN}` (no `DENIED` member). | Either add `DENIED` to `GateState` (coordinated kernel/product erratum) or specify that `DENIED` maps to `GateState.MISSING` (`must_id="PD-F5-005"`, `failures=["MISSING[PD-F5-005]"]`) with `explain={"combined": "DENIED", "action_result": "BLOCKED"}`. |
| `SPEC-DEFECT-R34-06` | `PD-CH2-053` | `L2347` | `CH2-T53` specifies combined `DENIED` when kernel `ReleaseEvaluation=DENIED` and product checks pass, whereas `GateState` has no `DENIED` member. | Same ruling as `SPEC-DEFECT-R34-05`: either add `DENIED` to `GateState` or specify `GateState.MISSING` (`must_id="PD-CH2-053"`, `failures=["MISSING[PD-CH2-053]"]`) with `explain={"combined": "DENIED", "action_result": "BLOCKED"}`. |
| `SPEC-DEFECT-R34-07` | `PD-F2-003` | `L375, L388, L9134` | `F2-T4` table row mixes Layer-1 reference-evaluator behavior (`INCONCLUSIVE` on budget expiry) with Layer-2 consumer gate mappings (`BLOCKED_ON_HUMAN[PD-CH2-020]`, `BLOCKED_ON_HUMAN[PD-F1-004]`), without pinning exact `PD-F2-003` gate outputs (`SATISFIED` for `INCONCLUSIVE`, `MISSING[PD-F2-003]` for false `SAT`/`UNSAT`). | Split `F2-T4` into explicit Layer-1 `PD-F2-003` outputs (`SATISFIED` / `MISSING[PD-F2-003]`) and Layer-2 consumer-gate fixtures (`PD-CH2-020` / `PD-F1-004`). |
| `SPEC-DEFECT-R34-08` | `PD-F2-004` | `L376, L389, L9145` | `F2-T5` table row mixes Layer-1 domain-consistency check (`PD-F2-004`: `SATISFIED` on matching domain, `MISSING[PD-F2-004]` on mismatched domain) with Layer-2 consumer gate mappings (`MISSING[PD-F1-004]` for tautology, `MISSING[PD-CH2-020]` for contradiction). | Split `F2-T5` into explicit Layer-1 `PD-F2-004` outputs (`SATISFIED` / `MISSING[PD-F2-004]`) and Layer-2 consumer-gate fixtures (`PD-F1-004` / `PD-CH2-020`). |
| `SPEC-DEFECT-R34-09` | `PD-CH2-050` | `L2149` | `CH2-T50` states expected result `non-SATISFIED` without pinning the owning failure token `MISSING[PD-CH2-050]`. | Pin `MISSING[PD-CH2-050]` for nondeterministic rerun results `[PASS, FAIL]` across identical inputs. |
| `SPEC-DEFECT-R34-10` | `PD-CH10-007` | `L4594` | `CH10-T7` states expected result `MISSING` without the `[PD-CH10-007]` ID suffix. | Pin `MISSING[PD-CH10-007]` for unknown issue/citation/claim references in registries. |

## Full `tests/` `must_id ==` Scan — Other Mismatches (Justified)

Out of 810 `must_id == 'PD-...'` assertions across `tests/`, only 3 outside the 4 fixed Addendum A tests pin a different MUST ID than the enclosing test function name:

1. `tests/product/test_claim_ledger.py:334` (`test_pd_f7_001_anti_gaming_embedded_resolver_ignored` → asserts `PD-F7-004`): explicitly tests `evaluate_f7_claim`'s anti-gaming rejection of an embedded `FakeResolver` on a `type="reference"` claim, whose owning MUST is `PD-F7-004`.
2. `tests/product/test_lifecycle_p6.py:147` (`test_pd_ch2_039_gaming_fixture_ch2_t39` → asserts `PD-F7-006`): authorized cross-MUST delegation recorded in Master Erratum R33 `SD-06` (`L2074`).
3. `tests/product/test_lifecycle_p6.py:158` (`test_pd_ch2_039_no_authority` → asserts `PD-F7-006`): same `PD-CH2-039` → F7 delegation path (`SD-06`).
