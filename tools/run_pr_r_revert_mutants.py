#!/usr/bin/env python3
"""PR-R Revert-Mutant Runner (>=8 mutants proving cross-MUST and public-gaming guards bite).

Re-introduces 9 distinct vulnerabilities fixed in PR-R inside an isolated temporary scratch
copy of the repo and verifies each mutated run fails the permanent regression tests
(rc == 1, failed > 0, errors == 0). Prints EXPECTED_REVERT_MUTANTS upfront.
"""
from __future__ import annotations

import pathlib
import sys
import tempfile
from dataclasses import dataclass
from typing import Dict, Sequence, Tuple

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2] if False else pathlib.Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.run_hand_mutants_r6 import (  # noqa: E402
    _make_scratch_repo,
    _run_pytest_targets,
    classify_mutated_run,
)


@dataclass(frozen=True)
class PRRRevertMutant:
    mutant_id: str
    finding_id: str
    rel_path: str
    old_text: str
    new_text: str
    test_targets: Tuple[str, ...]
    description: str


TEST_FILE = "tests/remediation/test_public_gaming_and_cross_must.py"

PR_R_REVERT_MUTANTS: Tuple[PRRRevertMutant, ...] = (
    PRRRevertMutant(
        mutant_id="PRR-RM01",
        finding_id="B6-03/F4",
        rel_path="src/sclass/product/f4_lane_selection.py",
        old_text='    computed = compute_lane(payload)',
        new_text='    computed = Lane(payload["recorded_lane"]) if "recorded_lane" in payload else compute_lane(payload)',
        test_targets=(f"{TEST_FILE}::test_f4_recorded_lane_and_caller_profile_revision_rejected",),
        description="Re-allow recorded_lane to substitute for compute_lane(payload)",
    ),
    PRRRevertMutant(
        mutant_id="PRR-RM02",
        finding_id="B6-03/CrossMUST",
        rel_path="src/sclass/product/lifecycle_p5.py",
        old_text='    if phase != "P5":\n        return GateOutput(\n            state=GateState.MISSING,\n            must_id="PD-CH2-036",\n            detail=f"PD-CH2-036 requires phase=\'P5\', got {phase!r}",\n        )',
        new_text='    if False:\n        return GateOutput(state=GateState.MISSING, must_id="PD-CH2-036")',
        test_targets=(f"{TEST_FILE}::test_cross_must_f_families_and_aliases_rejected",),
        description="Allow PD-CH2-042 (phase=P7) evidence to satisfy PD-CH2-036",
    ),
    PRRRevertMutant(
        mutant_id="PRR-RM03",
        finding_id="B6-04/EmptyList",
        rel_path="src/sclass/product/lifecycle_p3a.py",
        old_text='    if err := require_sequence_field("PD-CH2-015", "architecture_elements", architecture_elements, allow_empty=False):',
        new_text='    if err := require_sequence_field("PD-CH2-015", "architecture_elements", architecture_elements, allow_empty=True):',
        test_targets=(f"{TEST_FILE}::test_public_gaming_empty_collections_rejected",),
        description="Re-allow empty architecture_elements list in PD-CH2-015",
    ),
    PRRRevertMutant(
        mutant_id="PRR-RM04",
        finding_id="B6-04/NegInt+CustomCaps",
        rel_path="src/sclass/product/lifecycle_p1_p4.py",
        old_text='    if task_units <= 0 or task_count <= 0:\n        return GateOutput(\n            state=GateState.MISSING,\n            must_id="PD-CH2-029",\n            detail=f"task_units ({task_units}) and task_count ({task_count}) must be positive integers",\n        )',
        new_text='    if False:\n        return GateOutput(state=GateState.MISSING, must_id="PD-CH2-029")',
        test_targets=(f"{TEST_FILE}::test_public_gaming_numeric_and_cap_overrides_rejected",),
        description="Re-allow negative task_count/task_units in PD-CH2-029",
    ),
    PRRRevertMutant(
        mutant_id="PRR-RM05",
        finding_id="B6-04/UnknownTrigger",
        rel_path="src/sclass/product/lifecycle_p0b.py",
        old_text='    if norm_trigger not in valid_triggers:\n        return GateOutput(\n            state=GateState.MISSING,\n            must_id="PD-CH2-008",\n            detail=f"Unknown trigger_type for lifecycle reentry: {trigger_type!r}",\n        )',
        new_text='    if False:\n        return GateOutput(state=GateState.MISSING, must_id="PD-CH2-008")',
        test_targets=(f"{TEST_FILE}::test_public_gaming_extra_triage_vectors_rejected",),
        description="Re-allow unknown trigger_type in PD-CH2-008",
    ),
    PRRRevertMutant(
        mutant_id="PRR-RM06",
        finding_id="B6-04/BareZero",
        rel_path="src/sclass/product/adapter_qualification_contract.py",
        old_text='            if hex_part and set(hex_part) <= {"0"}:\n                return GateOutput(\n                    state=GateState.MISSING,\n                    must_id="PD-F10-003",\n                    detail=f"{dig_name} must not be zero or bare \'0\' placeholder digest",\n                )',
        new_text='            if False:\n                return GateOutput(state=GateState.MISSING, must_id="PD-F10-003")',
        test_targets=(f"{TEST_FILE}::test_public_gaming_extra_triage_vectors_rejected",),
        description="Re-allow bare '0' adapter digest in PD-F10-003",
    ),
    PRRRevertMutant(
        mutant_id="PRR-RM07",
        finding_id="B6-04/SingleDictExtraKey",
        rel_path="src/sclass/product/registry.py",
        old_text='            if allowed_sd is not None:\n                extra_keys = set(eval_evidence.keys()) - allowed_sd',
        new_text='            if False:\n                extra_keys = set(eval_evidence.keys()) - (allowed_sd or set())',
        test_targets=(f"{TEST_FILE}::test_single_dict_evaluators_reject_unknown_extra_keys",),
        description="Bypass single_dict extra-key rejection in registry.evaluate",
    ),
    PRRRevertMutant(
        mutant_id="PRR-RM08",
        finding_id="B6-04/NegativeElapsedMs",
        rel_path="src/sclass/product/registry_adapters.py",
        old_text='            or type(evidence.get("elapsed_ms")) is not int\n            or evidence["elapsed_ms"] < 0',
        new_text='            or type(evidence.get("elapsed_ms")) is not int\n            or False',
        test_targets=(f"{TEST_FILE}::test_public_gaming_numeric_and_cap_overrides_rejected",),
        description="Re-allow elapsed_ms < 0 in PD-F5-003",
    ),
    PRRRevertMutant(
        mutant_id="PRR-RM09",
        finding_id="B6-04/BoolBypass",
        rel_path="src/sclass/product/lifecycle_phase_admission.py",
        old_text='    if scope_changed is not True:\n        return GateOutput(\n            state=GateState.MISSING,\n            must_id="PD-CH3-003",\n            detail="PD-CH3-003 requires active clarification scope change (scope_changed=True); bypass rejected",\n        )',
        new_text='    if False:\n        return GateOutput(state=GateState.MISSING, must_id="PD-CH3-003")',
        test_targets=(f"{TEST_FILE}::test_public_gaming_boolean_and_threshold_overrides_rejected",),
        description="Re-allow scope_changed=False bypass in PD-CH3-003",
    ),
)


def main() -> int:
    print(f"EXPECTED_REVERT_MUTANTS={len(PR_R_REVERT_MUTANTS)}")
    with tempfile.TemporaryDirectory(prefix="pr_r_revert_mutants_") as td:
        scratch = _make_scratch_repo(pathlib.Path(td) / "repo")

        baselines: Dict[str, Tuple[int, int, int, int]] = {}
        for m in PR_R_REVERT_MUTANTS:
            for tgt in m.test_targets:
                if tgt not in baselines:
                    rc, passed, failed, errors, out = _run_pytest_targets(scratch, [tgt])
                    print(f"BASELINE {tgt}: rc={rc} passed={passed} failed={failed} errors={errors}")
                    if rc != 0 or passed <= 0 or failed != 0 or errors != 0:
                        print(out)
                        return 2
                    baselines[tgt] = (rc, passed, failed, errors)

        killed = 0
        survived = 0
        invalid = 0
        for m in PR_R_REVERT_MUTANTS:
            fpath = scratch / m.rel_path
            orig = fpath.read_text(encoding="utf-8")
            if m.old_text not in orig:
                print(f"{m.mutant_id} | {m.finding_id} | INVALID_PATCH (old_text missing)")
                invalid += 1
                continue
            fpath.write_text(orig.replace(m.old_text, m.new_text, 1), encoding="utf-8")
            try:
                rc, passed, failed, errors, _out = _run_pytest_targets(scratch, m.test_targets)
            finally:
                fpath.write_text(orig, encoding="utf-8")

            status = classify_mutated_run(rc, passed, failed, errors)
            if status == "KILLED":
                killed += 1
            elif status == "SURVIVED":
                survived += 1
            else:
                invalid += 1
            print(
                f"{m.mutant_id} | {m.finding_id} | {status} | "
                f"rc={rc} passed={passed} failed={failed} errors={errors}"
            )

        print(
            f"SUMMARY | Total={len(PR_R_REVERT_MUTANTS)} | Killed={killed} | "
            f"Survived={survived} | Invalid={invalid}"
        )
        return 0 if (killed == len(PR_R_REVERT_MUTANTS) and invalid == 0 and survived == 0) else 1


if __name__ == "__main__":
    raise SystemExit(main())
