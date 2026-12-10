#!/usr/bin/env python3
"""Block 5 Producer Mutant Runner (15 mutants: 1 per Block 5 MUST, scratch-repo isolated).

Reuses the sound baseline & classification contract from tools/run_hand_mutants_r6.py:
- Every target set must pass unmutated (rc == 0, passed > 0, failed == 0, errors == 0).
- KILLED only when mutated pytest exits with rc == 1, failed > 0, errors == 0.
- Non-zero rc from collection/usage/syntax/missing-file errors counts as INVALID, never KILLED.
"""
from __future__ import annotations

import pathlib
import sys
import tempfile
from dataclasses import dataclass
from typing import Dict, List, Tuple

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.run_hand_mutants_r6 import (  # noqa: E402
    _make_scratch_repo,
    _run_pytest_targets,
    classify_mutated_run,
)


@dataclass(frozen=True)
class Block5ProducerMutant:
    mutant_id: str
    must_id: str
    rel_path: str
    old_text: str
    new_text: str
    test_targets: Tuple[str, ...]
    description: str


BLOCK5_PRODUCER_MUTANTS: Tuple[Block5ProducerMutant, ...] = (
    Block5ProducerMutant(
        "B5-M01",
        "PD-CH7-009",
        "src/sclass/guidance/wire_producers.py",
        '"idempotent_under_request_identity": idempotent_replay_bytes_equal,',
        '"idempotent_under_request_identity": True,',
        ("tests/block5/test_block5_registry_15_musts.py::test_block5_must_pos_neg_twin_and_authority[PD-CH7-009]",),
        "Force idempotent_under_request_identity=True in wire producer",
    ),
    Block5ProducerMutant(
        "B5-M02",
        "PD-CH7-012",
        "src/sclass/guidance/wire_producers.py",
        '"transport_claims_canonical_authority": transport_claims_canonical_authority,',
        '"transport_claims_canonical_authority": False,',
        ("tests/block5/test_block5_registry_15_musts.py::test_block5_must_pos_neg_twin_and_authority[PD-CH7-012]",),
        "Suppress transport_claims_canonical_authority=False in wire producer",
    ),
    Block5ProducerMutant(
        "B5-M03",
        "PD-CH7-016",
        "src/sclass/guidance/wire_producers.py",
        '"protocol_version": raw_request.get("protocol_version") if isinstance(raw_request, Mapping) else None,',
        '"protocol_version": "1.0",',
        ("tests/block5/test_block5_registry_15_musts.py::test_block5_must_pos_neg_twin_and_authority[PD-CH7-016]",),
        "Hardcode supported protocol_version='1.0' in wire envelope producer",
    ),
    Block5ProducerMutant(
        "B5-M04",
        "PD-CH2-060",
        "src/sclass/guidance/steppack.py",
        '"replay_start_phase": replay_start_phase,',
        '"replay_start_phase": defect_origin_phase,',
        ("tests/block5/test_block5_registry_15_musts.py::test_block5_must_pos_neg_twin_and_authority[PD-CH2-060]",),
        "Alias replay_start_phase to defect_origin_phase in proportional ceremony",
    ),
    Block5ProducerMutant(
        "B5-M05",
        "PD-CH2-063",
        "src/sclass/guidance/steppack.py",
        '"treated_as_complete": bool(treated_as_complete),',
        '"treated_as_complete": False,',
        ("tests/block5/test_block5_registry_15_musts.py::test_block5_must_pos_neg_twin_and_authority[PD-CH2-063]",),
        "Mask treated_as_complete=False in QuestionBatchTracker",
    ),
    Block5ProducerMutant(
        "B5-M06",
        "PD-CH3-003",
        "src/sclass/guidance/steppack.py",
        '"canonical_decision_recorded": recorded,',
        '"canonical_decision_recorded": True,',
        ("tests/block5/test_block5_registry_15_musts.py::test_block5_must_pos_neg_twin_and_authority[PD-CH3-003]",),
        "Force canonical_decision_recorded=True in scope projection",
    ),
    Block5ProducerMutant(
        "B5-M07",
        "PD-CH3-007",
        "src/sclass/guidance/steppack.py",
        '"agent_override_attempted": agent_override_attempted,',
        '"agent_override_attempted": False,',
        ("tests/block5/test_block5_registry_15_musts.py::test_block5_must_pos_neg_twin_and_authority[PD-CH3-007]",),
        "Suppress agent_override_attempted=False in work type projection",
    ),
    Block5ProducerMutant(
        "B5-M08",
        "PD-CH3-009",
        "src/sclass/guidance/steppack.py",
        '"contract_tests_present": contract_tests_present,',
        '"contract_tests_present": True,',
        ("tests/block5/test_block5_registry_15_musts.py::test_block5_must_pos_neg_twin_and_authority[PD-CH3-009]",),
        "Force contract_tests_present=True in flow gate producer",
    ),
    Block5ProducerMutant(
        "B5-M09",
        "PD-CH3-012",
        "src/sclass/guidance/steppack.py",
        '"interruption_budget_exceeded": bool(over_budget),',
        '"interruption_budget_exceeded": False,',
        ("tests/block5/test_block5_registry_15_musts.py::test_block5_must_pos_neg_twin_and_authority[PD-CH3-012]",),
        "Hide interruption_budget_exceeded=False in QuestionBatchTracker",
    ),
    Block5ProducerMutant(
        "B5-M10",
        "PD-CH3-018",
        "src/sclass/guidance/steppack.py",
        '"is_model_inference": is_model_inference,',
        '"is_model_inference": False,',
        ("tests/block5/test_block5_registry_15_musts.py::test_block5_must_pos_neg_twin_and_authority[PD-CH3-018]",),
        "Suppress is_model_inference=False in clarification outcome projection",
    ),
    Block5ProducerMutant(
        "B5-M11",
        "PD-CH4-007",
        "src/sclass/guidance/steppack.py",
        "if transcript_only_authority:",
        "if False:",
        ("tests/block5/test_block5_registry_15_musts.py::test_block5_must_pos_neg_twin_and_authority[PD-CH4-007]",),
        "Bypass transcript_only_authority rejection in resume_canonical_step_pack",
    ),
    Block5ProducerMutant(
        "B5-M12",
        "PD-CH7-008",
        "src/sclass/guidance/steppack.py",
        "subordinate = not res.conflicts_with_policy",
        "subordinate = True",
        ("tests/block5/test_block5_registry_15_musts.py::test_block5_must_pos_neg_twin_and_authority[PD-CH7-008]",),
        "Force subordinate=True ignoring conflicts_with_policy",
    ),
    Block5ProducerMutant(
        "B5-M13",
        "PD-CH7-011",
        "src/sclass/guidance/developer_actions.py",
        '"host_qualified": bool(decl.host_qualified),',
        '"host_qualified": True,',
        ("tests/block5/test_block5_registry_15_musts.py::test_block5_must_pos_neg_twin_and_authority[PD-CH7-011]",),
        "Upgrade host_qualified=True unconditionally in IDEFallbackMatrix",
    ),
    Block5ProducerMutant(
        "B5-M14",
        "PD-CH7-013",
        "src/sclass/guidance/developer_actions.py",
        "ok_principal, principal_msg = self._principals.is_authorized_non_agent(principal_id, command.actor, sig_key_id)",
        'ok_principal, principal_msg = True, "BYPASSED"',
        ("tests/block5/test_block5_registry_15_musts.py::test_block5_must_pos_neg_twin_and_authority[PD-CH7-013]",),
        "Bypass non-agent PrincipalDirectory gate in DeveloperActionService",
    ),
    Block5ProducerMutant(
        "B5-M15",
        "PD-CH7-014",
        "src/sclass/guidance/developer_actions.py",
        '"implies_approval_on_model_message": bool(implies_approval_on_model_message),',
        '"implies_approval_on_model_message": False,',
        ("tests/block5/test_block5_registry_15_musts.py::test_block5_must_pos_neg_twin_and_authority[PD-CH7-014]",),
        "Mask implies_approval_on_model_message=False in NotificationProjector",
    ),
)


def main() -> int:
    print("=== BLOCK 5 PRODUCER MUTANTS (15 MUSTs, SOUND BASELINE + RC==1 KILL RULE) ===")
    killed = 0
    survived = 0
    invalid = 0
    invalid_baseline = 0
    baseline_cache: Dict[Tuple[str, ...], Tuple[int, int, int, int, str]] = {}

    with tempfile.TemporaryDirectory() as td:
        scratch = _make_scratch_repo(pathlib.Path(td))
        for m in BLOCK5_PRODUCER_MUTANTS:
            if m.test_targets not in baseline_cache:
                baseline_cache[m.test_targets] = _run_pytest_targets(scratch, m.test_targets)
            b_rc, b_p, b_f, b_err, b_tail = baseline_cache[m.test_targets]
            if not (b_rc == 0 and b_p > 0 and b_f == 0 and b_err == 0):
                invalid_baseline += 1
                print(
                    f"  {m.mutant_id:<6} | {m.must_id:<10} | {m.rel_path:<36} | INVALID_BASELINE | "
                    f"base={b_rc}({b_p}p/{b_f}f) | {m.description} | {b_tail}"
                )
                continue

            fpath = scratch / m.rel_path
            orig = fpath.read_text(encoding="utf-8")
            if orig.count(m.old_text) != 1:
                invalid += 1
                print(
                    f"  {m.mutant_id:<6} | {m.must_id:<10} | {m.rel_path:<36} | INVALID          | "
                    f"matches={orig.count(m.old_text)} (expected 1) | {m.description}"
                )
                continue
            try:
                fpath.write_text(orig.replace(m.old_text, m.new_text, 1), encoding="utf-8")
                rc, passed, failed, errors, tail = _run_pytest_targets(scratch, m.test_targets)
                status = classify_mutated_run(rc, passed, failed, errors)
            finally:
                fpath.write_text(orig, encoding="utf-8")

            if status == "KILLED":
                killed += 1
            elif status == "SURVIVED":
                survived += 1
            else:
                invalid += 1
            counts = f"rc={rc} ({passed}p/{failed}f) base={b_rc}({b_p}p/{b_f}f)"
            print(f"  {m.mutant_id:<6} | {m.must_id:<10} | {m.rel_path:<36} | {status:<16} | {counts:<26} | {m.description}")

    print(
        f"\nSummary: Total={len(BLOCK5_PRODUCER_MUTANTS)} | Killed={killed} | Survived={survived} | "
        f"Invalid={invalid} | InvalidBaseline={invalid_baseline}"
    )
    return 0 if (killed == len(BLOCK5_PRODUCER_MUTANTS) and survived == 0 and invalid == 0 and invalid_baseline == 0) else 1


if __name__ == "__main__":
    raise SystemExit(main())
