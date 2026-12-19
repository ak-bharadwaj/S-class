#!/usr/bin/env python3
"""Block 5R Comprehensive Producer Mutant Runner (107 mutants: 92 Block 2/3 + 15 Block 5).

Extends tools/run_block5_mutants.py using the sound baseline and classification contract:
- Prints EXPECTED_MUTANTS upfront before execution.
- Runs unmutated baseline once per unique test module and requires rc == 0, passed > 0, failed == 0, errors == 0.
- Uses a single isolated scratch copy of the repository and restores each mutated file cleanly after running.
- KILLED only when mutated pytest exits with rc == 1, failed > 0, errors == 0.
"""
from __future__ import annotations

import pathlib
import sys
import tempfile
from dataclasses import dataclass
from typing import Dict, List, Sequence, Tuple

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.run_block5_mutants import BLOCK5_PRODUCER_MUTANTS  # noqa: E402
from tools.run_hand_mutants_r6 import (  # noqa: E402
    _make_scratch_repo,
    _run_pytest_targets,
    classify_mutated_run,
)


@dataclass(frozen=True)
class ProducerMutant:
    mutant_id: str
    must_id: str
    rel_path: str
    old_text: str
    new_text: str
    test_targets: Tuple[str, ...]
    description: str


def _b23_target(must_id: str) -> Tuple[str, ...]:
    return (f"tests/remediation/test_block2_3_producers.py::test_b2_b3_producer[{must_id}]",)


def _build_b23_mutants() -> Tuple[ProducerMutant, ...]:
    specs: List[Tuple[str, str, str, str, str]] = [
        # b2_ch1_ch10.py (12)
        ("PD-CH1-001", "src/sclass/product/producers/b2_ch1_ch10.py", 'return evaluate("PD-CH1-001", evidence, authority=authority)', 'return evaluate("PD-CH1-001", {}, authority=authority)', "Drop CH1-001 derived boundary evidence"),
        ("PD-CH1-002", "src/sclass/product/producers/b2_ch1_ch10.py", 'return evaluate("PD-CH1-002", evidence, authority=authority)', 'return evaluate("PD-CH1-002", {}, authority=authority)', "Drop CH1-002 package subordination evidence"),
        ("PD-CH1-004", "src/sclass/product/producers/b2_ch1_ch10.py", 'return evaluate("PD-CH1-004", evidence, authority=authority)', 'return evaluate("PD-CH1-004", {}, authority=authority)', "Drop CH1-004 concept classification evidence"),
        ("PD-CH1-005", "src/sclass/product/producers/b2_ch1_ch10.py", 'return evaluate("PD-CH1-005", {"authority_class": raw_cls}, authority=authority)', 'return evaluate("PD-CH1-005", {}, authority=authority)', "Drop CH1-005 authority_class declaration"),
        ("PD-CH1-006", "src/sclass/product/producers/b2_ch1_ch10.py", 'return evaluate("PD-CH1-006", evidence, authority=authority)', 'return evaluate("PD-CH1-006", {}, authority=authority)', "Drop CH1-006 namespace isolation evidence"),
        ("PD-CH1-007", "src/sclass/product/producers/b2_ch1_ch10.py", 'return evaluate("PD-CH1-007", evidence, authority=authority)', 'return evaluate("PD-CH1-007", {}, authority=authority)', "Drop CH1-007 V1 floor preservation evidence"),
        ("PD-CH10-007", "src/sclass/product/producers/b2_ch1_ch10.py", '    return evaluate(\n        "PD-CH10-007",\n        {\n            "cross_linked_to_master": cross_linked,\n            "unknown_references_present": unknown,\n        },\n        authority=authority,\n    )', '    return evaluate("PD-CH10-007", {}, authority=authority)', "Drop CH10-007 master cross-link evidence"),
        ("PD-CH10-009", "src/sclass/product/producers/b2_ch1_ch10.py", 'return evaluate("PD-CH10-009", evidence, authority=authority)', 'return evaluate("PD-CH10-009", {}, authority=authority)', "Drop CH10-009 audit export manifest evidence"),
        ("PD-CH10-010", "src/sclass/product/producers/b2_ch1_ch10.py", 'return evaluate("PD-CH10-010", {"capabilities": caps}, authority=authority)', 'return evaluate("PD-CH10-010", {}, authority=authority)', "Drop CH10-010 capability ledger evidence"),
        ("PD-CH10-011", "src/sclass/product/producers/b2_ch1_ch10.py", 'return evaluate("PD-CH10-011", {"facts": facts}, authority=authority)', 'return evaluate("PD-CH10-011", {}, authority=authority)', "Drop CH10-011 fact classification evidence"),
        ("PD-CH10-012", "src/sclass/product/producers/b2_ch1_ch10.py", 'return evaluate("PD-CH10-012", evidence, authority=authority)', 'return evaluate("PD-CH10-012", {}, authority=authority)', "Drop CH10-012 erratum candidate evidence"),
        ("PD-CH10-013", "src/sclass/product/producers/b2_ch1_ch10.py", '    return evaluate(\n        "PD-CH10-013",', '    return evaluate(\n        "PD-CH10-013", {}, authority=authority) or evaluate(\n        "PD-CH10-013",', "Drop CH10-013 open issue schema evidence"),
        # b2_ch2.py (14)
        ("PD-CH2-001", "src/sclass/product/producers/b2_ch2.py", 'return evaluate("PD-CH2-001", evidence, authority=authority)', 'return evaluate("PD-CH2-001", {}, authority=authority)', "Drop CH2-001 lifecycle projection evidence"),
        ("PD-CH2-002", "src/sclass/product/producers/b2_ch2.py", 'return evaluate("PD-CH2-002", evidence, authority=authority)', 'return evaluate("PD-CH2-002", {}, authority=authority)', "Drop CH2-002 eleven dimensions evidence"),
        ("PD-CH2-003", "src/sclass/product/producers/b2_ch2.py", 'return evaluate("PD-CH2-003", evidence, authority=authority)', 'return evaluate("PD-CH2-003", {}, authority=authority)', "Drop CH2-003 earlier phase validity evidence"),
        ("PD-CH2-005", "src/sclass/product/producers/b2_ch2.py", 'return evaluate("PD-CH2-005", evidence, authority=authority)', 'return evaluate("PD-CH2-005", {}, authority=authority)', "Drop CH2-005 skipped phase applicability evidence"),
        ("PD-CH2-006", "src/sclass/product/producers/b2_ch2.py", 'return evaluate("PD-CH2-006", evidence, authority=authority)', 'return evaluate("PD-CH2-006", {}, authority=authority)', "Drop CH2-006 earliest defect routing evidence"),
        ("PD-CH2-007", "src/sclass/product/producers/b2_ch2.py", 'return evaluate("PD-CH2-007", evidence, authority=authority)', 'return evaluate("PD-CH2-007", {}, authority=authority)', "Drop CH2-007 P8 retry budget evidence"),
        ("PD-CH2-008", "src/sclass/product/producers/b2_ch2.py", 'return evaluate("PD-CH2-008", evidence, authority=authority)', 'return evaluate("PD-CH2-008", {}, authority=authority)', "Drop CH2-008 non-terminal reentry evidence"),
        ("PD-CH2-009", "src/sclass/product/producers/b2_ch2.py", 'return evaluate("PD-CH2-009", evidence, authority=authority)', 'return evaluate("PD-CH2-009", {}, authority=authority)', "Drop CH2-009 done-claim closure evidence"),
        ("PD-CH2-010", "src/sclass/product/producers/b2_ch2.py", 'return evaluate("PD-CH2-010", evidence, authority=authority)', 'return evaluate("PD-CH2-010", {}, authority=authority)', "Drop CH2-010 green external run evidence"),
        ("PD-CH2-011", "src/sclass/product/producers/b2_ch2.py", 'return evaluate("PD-CH2-011", evidence, authority=authority)', 'return evaluate("PD-CH2-011", {}, authority=authority)', "Drop CH2-011 stack pack topology evidence"),
        ("PD-CH2-012", "src/sclass/product/producers/b2_ch2.py", 'return evaluate("PD-CH2-012", evidence, authority=authority)', 'return evaluate("PD-CH2-012", {}, authority=authority)', "Drop CH2-012 waiver path evidence"),
        ("PD-CH2-055", "src/sclass/product/producers/b2_ch2.py", 'return evaluate("PD-CH2-055", evidence, authority=authority)', 'return evaluate("PD-CH2-055", {}, authority=authority)', "Drop CH2-055 downstream invalidation evidence"),
        ("PD-CH2-058", "src/sclass/product/producers/b2_ch2.py", 'return evaluate("PD-CH2-058", evidence, authority=authority)', 'return evaluate("PD-CH2-058", {}, authority=authority)', "Drop CH2-058 applicability record evidence"),
        ("PD-CH2-064", "src/sclass/product/producers/b2_ch2.py", 'return evaluate("PD-CH2-064", evidence, authority=authority)', 'return evaluate("PD-CH2-064", {}, authority=authority)', "Drop CH2-064 replay invalidation evidence"),
        # b2_ch3_ch4.py (11)
        ("PD-CH3-001", "src/sclass/product/producers/b2_ch3_ch4.py", 'return evaluate("PD-CH3-001", evidence, authority=authority)', 'return evaluate("PD-CH3-001", {}, authority=authority)', "Drop CH3-001 phase anchor evidence"),
        ("PD-CH3-002", "src/sclass/product/producers/b2_ch3_ch4.py", 'return evaluate("PD-CH3-002", evidence, authority=authority)', 'return evaluate("PD-CH3-002", {}, authority=authority)', "Drop CH3-002 normative requirements evidence"),
        ("PD-CH3-015", "src/sclass/product/producers/b2_ch3_ch4.py", 'return evaluate("PD-CH3-015", evidence, authority=authority)', 'return evaluate("PD-CH3-015", {}, authority=authority)', "Drop CH3-015 artifact binding evidence"),
        ("PD-CH3-016", "src/sclass/product/producers/b2_ch3_ch4.py", 'return evaluate("PD-CH3-016", evidence, authority=authority)', 'return evaluate("PD-CH3-016", {}, authority=authority)', "Drop CH3-016 spec anchor resolution evidence"),
        ("PD-CH3-017", "src/sclass/product/producers/b2_ch3_ch4.py", 'return evaluate("PD-CH3-017", evidence, authority=authority)', 'return evaluate("PD-CH3-017", {}, authority=authority)', "Drop CH3-017 measurable predicate evidence"),
        ("PD-CH3-020", "src/sclass/product/producers/b2_ch3_ch4.py", 'return evaluate("PD-CH3-020", evidence, authority=authority)', 'return evaluate("PD-CH3-020", {}, authority=authority)', "Drop CH3-020 spec change replay evidence"),
        ("PD-CH4-005", "src/sclass/product/producers/b2_ch3_ch4.py", 'return evaluate("PD-CH4-005", evidence, authority=authority)', 'return evaluate("PD-CH4-005", {}, authority=authority)', "Drop CH4-005 evidence freshness evidence"),
        ("PD-CH4-006", "src/sclass/product/producers/b2_ch3_ch4.py", 'return evaluate("PD-CH4-006", evidence, authority=authority)', 'return evaluate("PD-CH4-006", {}, authority=authority)', "Drop CH4-006 prose vs kernel closure evidence"),
        ("PD-CH4-009", "src/sclass/product/producers/b2_ch3_ch4.py", 'return evaluate("PD-CH4-009", evidence, authority=authority)', 'return evaluate("PD-CH4-009", {}, authority=authority)', "Drop CH4-009 test input set binding evidence"),
        ("PD-CH4-012", "src/sclass/product/producers/b2_ch3_ch4.py", 'return evaluate("PD-CH4-012", evidence, authority=authority)', 'return evaluate("PD-CH4-012", {}, authority=authority)', "Drop CH4-012 exact reference resolution evidence"),
        ("PD-CH4-016", "src/sclass/product/producers/b2_ch3_ch4.py", 'return evaluate("PD-CH4-016", evidence, authority=authority)', 'return evaluate("PD-CH4-016", {}, authority=authority)', "Drop CH4-016 independent producer evidence"),
        # b2_cache_f1_f4.py (22)
        ("PD-CH5-003", "src/sclass/product/producers/b2_cache_f1_f4.py", 'return evaluate("PD-CH5-003", evidence, authority=authority)', 'return evaluate("PD-CH5-003", {}, authority=authority)', "Drop CH5-003 cache lookup tuple"),
        ("PD-CH5-006", "src/sclass/product/producers/b2_cache_f1_f4.py", 'return evaluate("PD-CH5-006", {"check_id": check_id}, authority=authority)', 'return evaluate("PD-CH5-006", {}, authority=authority)', "Drop CH5-006 check_id lookup"),
        ("PD-CH5-007", "src/sclass/product/producers/b2_cache_f1_f4.py", '    return evaluate(\n        "PD-CH5-007",\n        {\n            "evaluation_tuple": eval_tuple,\n            "cached_entry": cached,\n            "cache_tuple_completeness_checked": True,\n        },\n        authority=authority,\n    )', '    return evaluate("PD-CH5-007", {}, authority=authority)', "Drop CH5-007 cache reuse coherence"),
        ("PD-CH5-008", "src/sclass/product/producers/b2_cache_f1_f4.py", 'return evaluate("PD-CH5-008", evidence, authority=authority)', 'return evaluate("PD-CH5-008", {}, authority=authority)', "Drop CH5-008 cache invalidation digest"),
        ("PD-CH5-009", "src/sclass/product/producers/b2_cache_f1_f4.py", 'return evaluate("PD-CH5-009", evidence, authority=authority)', 'return evaluate("PD-CH5-009", {}, authority=authority)', "Drop CH5-009 dependency index completeness"),
        ("PD-F1-001", "src/sclass/product/producers/b2_cache_f1_f4.py", 'return _ensure_reason("PD-F1-001", evaluate("PD-F1-001", evidence, authority=authority))', 'return _ensure_reason("PD-F1-001", evaluate("PD-F1-001", {}, authority=authority))', "Drop F1-001 contract representation"),
        ("PD-F1-002", "src/sclass/product/producers/b2_cache_f1_f4.py", 'return _ensure_reason("PD-F1-002", evaluate("PD-F1-002", evidence, authority=authority))', 'return _ensure_reason("PD-F1-002", evaluate("PD-F1-002", {}, authority=authority))', "Drop F1-002 negative contract verification"),
        ("PD-F1-003", "src/sclass/product/producers/b2_cache_f1_f4.py", 'return _ensure_reason("PD-F1-003", evaluate("PD-F1-003", evidence, authority=authority))', 'return _ensure_reason("PD-F1-003", evaluate("PD-F1-003", {}, authority=authority))', "Drop F1-003 contract independence verification"),
        ("PD-F1-005", "src/sclass/product/producers/b2_cache_f1_f4.py", 'return _ensure_reason("PD-F1-005", evaluate("PD-F1-005", evidence, authority=authority))', 'return _ensure_reason("PD-F1-005", evaluate("PD-F1-005", {}, authority=authority))', "Drop F1-005 structural diff check"),
        ("PD-F2-001", "src/sclass/product/producers/b2_cache_f1_f4.py", 'evaluate("PD-F2-001", {"spec": dict(pred.spec), "consumer": pred.consumer, "grammar_checked": True}, authority=authority)', 'evaluate("PD-F2-001", {}, authority=authority)', "Drop F2-001 predicate grammar evidence"),
        ("PD-F2-002", "src/sclass/product/producers/b2_cache_f1_f4.py", 'evaluate("PD-F2-002", {"spec": dict(pred.spec), "consumer": pred.consumer, "finite_domain_checked": True}, authority=authority)', 'evaluate("PD-F2-002", {}, authority=authority)', "Drop F2-002 predicate operator evidence"),
        ("PD-F2-003", "src/sclass/product/producers/b2_cache_f1_f4.py", 'return evaluate("PD-F2-003", evidence, authority=authority)', 'return evaluate("PD-F2-003", {}, authority=authority)', "Drop F2-003 reference assignment evidence"),
        ("PD-F2-004", "src/sclass/product/producers/b2_cache_f1_f4.py", 'return evaluate("PD-F2-004", evidence, authority=authority)', 'return evaluate("PD-F2-004", {}, authority=authority)', "Drop F2-004 classification bounds evidence"),
        ("PD-F2-005", "src/sclass/product/producers/b2_cache_f1_f4.py", 'evaluate("PD-F2-005", {"spec": dict(pred.spec), "consumer": pred.consumer, "fragment_routing_checked": True}, authority=authority)', 'evaluate("PD-F2-005", {}, authority=authority)', "Drop F2-005 finite decidability evidence"),
        ("PD-F2-006", "src/sclass/product/producers/b2_cache_f1_f4.py", 'return evaluate("PD-F2-006", evidence, authority=authority)', 'return evaluate("PD-F2-006", {}, authority=authority)', "Drop F2-006 differential F4 budget evidence"),
        ("PD-F2-007", "src/sclass/product/producers/b2_cache_f1_f4.py", 'return evaluate("PD-F2-007", evidence, authority=authority)', 'return evaluate("PD-F2-007", {}, authority=authority)', "Drop F2-007 frozen resolver bindings"),
        ("PD-F3-001", "src/sclass/product/producers/b2_cache_f1_f4.py", 'return evaluate("PD-F3-001", evidence, authority=authority)', 'return evaluate("PD-F3-001", {}, authority=authority)', "Drop F3-001 check record provenance"),
        ("PD-F3-002", "src/sclass/product/producers/b2_cache_f1_f4.py", 'return evaluate("PD-F3-002", evidence, authority=authority)', 'return evaluate("PD-F3-002", {}, authority=authority)', "Drop F3-002 check record target digest"),
        ("PD-F3-003", "src/sclass/product/producers/b2_cache_f1_f4.py", 'return evaluate("PD-F3-003", evidence, authority=authority)', 'return evaluate("PD-F3-003", {}, authority=authority)', "Drop F3-003 prose invariance evidence"),
        ("PD-F3-004", "src/sclass/product/producers/b2_cache_f1_f4.py", 'return evaluate("PD-F3-004", evidence, authority=authority)', 'return evaluate("PD-F3-004", {}, authority=authority)', "Drop F3-004 confirmation event evidence"),
        ("PD-F3-005", "src/sclass/product/producers/b2_cache_f1_f4.py", 'return evaluate("PD-F3-005", evidence, authority=authority)', 'return evaluate("PD-F3-005", {}, authority=authority)', "Drop F3-005 artifact content digest"),
        ("PD-F3-006", "src/sclass/product/producers/b2_cache_f1_f4.py", 'return evaluate("PD-F3-006", evidence, authority=authority)', 'return evaluate("PD-F3-006", {}, authority=authority)', "Drop F3-006 confirmation surface isolation"),
        # b2_f4_f8.py (24)
        ("PD-F4-001", "src/sclass/product/producers/b2_f4_f8.py", 'return evaluate("PD-F4-001", _ceremony_evidence(inp, "PD-F4-001"), authority=authority)', 'return evaluate("PD-F4-001", {}, authority=authority)', "Drop F4-001 ceremony floor evidence"),
        ("PD-F4-002", "src/sclass/product/producers/b2_f4_f8.py", 'return evaluate("PD-F4-002", _ceremony_evidence(inp, "PD-F4-002"), authority=authority)', 'return evaluate("PD-F4-002", {}, authority=authority)', "Drop F4-002 ceremony lane selection"),
        ("PD-F4-003", "src/sclass/product/producers/b2_f4_f8.py", 'return evaluate("PD-F4-003", _ceremony_evidence(inp, "PD-F4-003"), authority=authority)', 'return evaluate("PD-F4-003", {}, authority=authority)', "Drop F4-003 ceremony floor non-downgrade"),
        ("PD-F4-004", "src/sclass/product/producers/b2_f4_f8.py", 'return evaluate("PD-F4-004", _ceremony_evidence(inp, "PD-F4-004"), authority=authority)', 'return evaluate("PD-F4-004", {}, authority=authority)', "Drop F4-004 lane monotonicity evidence"),
        ("PD-F4-005", "src/sclass/product/producers/b2_f4_f8.py", 'return evaluate("PD-F4-005", _ceremony_evidence(inp, "PD-F4-005"), authority=authority)', 'return evaluate("PD-F4-005", {}, authority=authority)', "Drop F4-005 risk-derived depth"),
        ("PD-F4-006", "src/sclass/product/producers/b2_f4_f8.py", 'return evaluate("PD-F4-006", evidence, authority=authority)', 'return evaluate("PD-F4-006", {}, authority=authority)', "Drop F4-006 policy floor depth check"),
        ("PD-F5-001", "src/sclass/product/producers/b2_f4_f8.py", 'return evaluate("PD-F5-001", _determinism_evidence(inp, "PD-F5-001"), authority=authority)', 'return evaluate("PD-F5-001", {}, authority=authority)', "Drop F5-001 evaluation tuple determinism"),
        ("PD-F5-002", "src/sclass/product/producers/b2_f4_f8.py", 'return evaluate("PD-F5-002", _determinism_evidence(inp, "PD-F5-002"), authority=authority)', 'return evaluate("PD-F5-002", {}, authority=authority)', "Drop F5-002 pure replay invariance"),
        ("PD-F5-003", "src/sclass/product/producers/b2_f4_f8.py", 'return evaluate("PD-F5-003", _determinism_evidence(inp, "PD-F5-003"), authority=authority)', 'return evaluate("PD-F5-003", {}, authority=authority)', "Drop F5-003 pinned guidance invariance"),
        ("PD-F5-004", "src/sclass/product/producers/b2_f4_f8.py", 'return evaluate("PD-F5-004", _determinism_evidence(inp, "PD-F5-004"), authority=authority)', 'return evaluate("PD-F5-004", {}, authority=authority)', "Drop F5-004 policy/evaluator version binding"),
        ("PD-F5-005", "src/sclass/product/producers/b2_f4_f8.py", 'return evaluate("PD-F5-005", _determinism_evidence(inp, "PD-F5-005"), authority=authority)', 'return evaluate("PD-F5-005", {}, authority=authority)', "Drop F5-005 canonical evaluation instant"),
        ("PD-F6-001", "src/sclass/product/producers/b2_f4_f8.py", 'return evaluate("PD-F6-001", _traceability_evidence(inp, "PD-F6-001"), authority=authority)', 'return evaluate("PD-F6-001", {}, authority=authority)', "Drop F6-001 traceability closure"),
        ("PD-F6-002", "src/sclass/product/producers/b2_f4_f8.py", 'return evaluate("PD-F6-002", _traceability_evidence(inp, "PD-F6-002"), authority=authority)', 'return evaluate("PD-F6-002", {}, authority=authority)', "Drop F6-002 orphan node check"),
        ("PD-F6-003", "src/sclass/product/producers/b2_f4_f8.py", 'return evaluate("PD-F6-003", _traceability_evidence(inp, "PD-F6-003"), authority=authority)', 'return evaluate("PD-F6-003", {}, authority=authority)', "Drop F6-003 source-ref resolution"),
        ("PD-F6-004", "src/sclass/product/producers/b2_f4_f8.py", 'return evaluate("PD-F6-004", _traceability_evidence(inp, "PD-F6-004"), authority=authority)', 'return evaluate("PD-F6-004", {}, authority=authority)', "Drop F6-004 staleness propagation"),
        ("PD-F6-005", "src/sclass/product/producers/b2_f4_f8.py", 'return evaluate("PD-F6-005", _traceability_evidence(inp, "PD-F6-005"), authority=authority)', 'return evaluate("PD-F6-005", {}, authority=authority)', "Drop F6-005 acyclic graph invariant"),
        ("PD-F6-006", "src/sclass/product/producers/b2_f4_f8.py", 'return evaluate("PD-F6-006", _traceability_evidence(inp, "PD-F6-006"), authority=authority)', 'return evaluate("PD-F6-006", {}, authority=authority)', "Drop F6-006 traceability mode check"),
        ("PD-F7-001", "src/sclass/product/producers/b2_f4_f8.py", 'return evaluate("PD-F7-001", ev, authority=authority)', 'return evaluate("PD-F7-001", {}, authority=authority)', "Drop F7-001 claim ledger binding"),
        ("PD-F7-002", "src/sclass/product/producers/b2_f4_f8.py", 'return evaluate("PD-F7-002", ev, authority=authority)', 'return evaluate("PD-F7-002", {}, authority=authority)', "Drop F7-002 evidence resolver provenance"),
        ("PD-F7-005", "src/sclass/product/producers/b2_f4_f8.py", 'return evaluate("PD-F7-005", ev, authority=authority)', 'return evaluate("PD-F7-005", {}, authority=authority)', "Drop F7-005 claim obligation closure"),
        ("PD-F8-001", "src/sclass/product/producers/b2_f4_f8.py", 'return evaluate("PD-F8-001", evidence, authority=authority)', 'return evaluate("PD-F8-001", {}, authority=authority)', "Drop F8-001 StepPack compilation evidence"),
        ("PD-F8-002", "src/sclass/product/producers/b2_f4_f8.py", 'return evaluate("PD-F8-002", evidence, authority=authority)', 'return evaluate("PD-F8-002", {}, authority=authority)', "Drop F8-002 deterministic truncation evidence"),
        ("PD-F8-003", "src/sclass/product/producers/b2_f4_f8.py", 'return evaluate("PD-F8-003", evidence, authority=authority)', 'return evaluate("PD-F8-003", {}, authority=authority)', "Drop F8-003 canonical resume evidence"),
        ("PD-F8-004", "src/sclass/product/producers/b2_f4_f8.py", 'return evaluate("PD-F8-004", evidence, authority=authority)', 'return evaluate("PD-F8-004", {}, authority=authority)', "Drop F8-004 golden StepPack digest evidence"),
        # b3_qualification.py (9)
        ("PD-CH2-062", "src/sclass/product/producers/b3_qualification.py", 'return evaluate("PD-CH2-062", evidence, authority=authority)', 'return evaluate("PD-CH2-062", {}, authority=authority)', "Drop CH2-062 project class fit digests"),
        ("PD-CH3-011", "src/sclass/product/producers/b3_qualification.py", 'return evaluate("PD-CH3-011", evidence, authority=authority)', 'return evaluate("PD-CH3-011", {}, authority=authority)', "Drop CH3-011 qualification disclosure"),
        ("PD-F10-001", "src/sclass/product/producers/b3_qualification.py", 'return evaluate("PD-F10-001", evidence, authority=authority)', 'return evaluate("PD-F10-001", {}, authority=authority)', "Drop F10-001 contract invocation"),
        ("PD-F10-002", "src/sclass/product/producers/b3_qualification.py", 'return evaluate("PD-F10-002", evidence, authority=authority)', 'return evaluate("PD-F10-002", {}, authority=authority)', "Drop F10-002 usable adapter binding"),
        ("PD-F10-003", "src/sclass/product/producers/b3_qualification.py", 'return evaluate("PD-F10-003", evidence, authority=authority)', 'return evaluate("PD-F10-003", {}, authority=authority)', "Drop F10-003 registration authority"),
        ("PD-F10-004", "src/sclass/product/producers/b3_qualification.py", 'return evaluate("PD-F10-004", evidence, authority=authority)', 'return evaluate("PD-F10-004", {}, authority=authority)', "Drop F10-004 execution gate enforcement"),
        ("PD-F10-005", "src/sclass/product/producers/b3_qualification.py", 'return evaluate("PD-F10-005", evidence, authority=authority)', 'return evaluate("PD-F10-005", {}, authority=authority)', "Drop F10-005 qualification matrix tests"),
        ("PD-F10-006", "src/sclass/product/producers/b3_qualification.py", 'return evaluate("PD-F10-006", evidence, authority=authority)', 'return evaluate("PD-F10-006", {}, authority=authority)', "Drop F10-006 independent verification"),
        ("PD-F10-007", "src/sclass/product/producers/b3_qualification.py", 'return evaluate("PD-F10-007", evidence, authority=authority)', 'return evaluate("PD-F10-007", {}, authority=authority)', "Drop F10-007 differential detection"),
    ]
    return tuple(
        ProducerMutant(
            mutant_id=f"R4-M{idx:03d}",
            must_id=mid,
            rel_path=rel_path,
            old_text=old_text,
            new_text=new_text,
            test_targets=_b23_target(mid),
            description=desc,
        )
        for idx, (mid, rel_path, old_text, new_text, desc) in enumerate(specs, 1)
    )


def all_block5r_mutants() -> Tuple[ProducerMutant, ...]:
    b23 = _build_b23_mutants()
    b5 = tuple(
        ProducerMutant(
            mutant_id=m.mutant_id,
            must_id=m.must_id,
            rel_path=m.rel_path,
            old_text=m.old_text,
            new_text=m.new_text,
            test_targets=m.test_targets,
            description=m.description,
        )
        for m in BLOCK5_PRODUCER_MUTANTS
    )
    return b23 + b5


def run_all_mutants(mutants: Sequence[ProducerMutant] | None = None) -> int:
    muts = list(mutants or all_block5r_mutants())
    print(f"EXPECTED_MUTANTS={len(muts)} (Block2_3=92, Block5=15)")

    # Validate unique pattern presence before copying
    for m in muts:
        src = REPO_ROOT / m.rel_path
        if not src.exists():
            print(f"{m.mutant_id} ({m.must_id}): MISSING_TARGET_FILE {m.rel_path}")
            return 1
        content = src.read_text(encoding="utf-8")
        cnt = content.count(m.old_text)
        if cnt != 1:
            print(f"{m.mutant_id} ({m.must_id}): PATTERN_COUNT_{cnt} in {m.rel_path}: {m.old_text!r}")
            return 1

    with tempfile.TemporaryDirectory(prefix="sclass_r4_mut_") as td:
        scratch = _make_scratch_repo(pathlib.Path(td))

        # Verify module-level baselines once per unique test module
        baseline_files = sorted({tgt.split("::", 1)[0] for m in muts for tgt in m.test_targets})
        for bf in baseline_files:
            if not (scratch / bf).exists():
                print(f"MISSING_TEST_TARGET: {bf}")
                return 1
            rc, passed, failed, errors, out = _run_pytest_targets(scratch, (bf,))
            print(f"BASELINE {bf}: rc={rc} passed={passed} failed={failed} errors={errors}")
            if rc != 0 or passed <= 0 or failed != 0 or errors != 0:
                print(f"INVALID_BASELINE on {bf}:\n{out}")
                return 1

        killed = 0
        survived = 0
        invalid = 0
        for m in muts:
            tfile = scratch / m.rel_path
            orig = tfile.read_text(encoding="utf-8")
            tfile.write_text(orig.replace(m.old_text, m.new_text, 1), encoding="utf-8")
            try:
                rc, passed, failed, errors, out = _run_pytest_targets(scratch, m.test_targets)
            finally:
                tfile.write_text(orig, encoding="utf-8")
            status = classify_mutated_run(rc=rc, passed=passed, failed=failed, errors=errors)
            if status == "KILLED":
                killed += 1
            elif status == "SURVIVED":
                survived += 1
            else:
                invalid += 1
            print(f"{m.mutant_id} | {m.must_id} | {status} | rc={rc} passed={passed} failed={failed} errors={errors}")
            if status != "KILLED":
                print(out)

    print(
        f"SUMMARY | Total={len(muts)} | Killed={killed} | Survived={survived} | Invalid={invalid} | InvalidBaseline=0"
    )
    return 0 if (killed == len(muts) and survived == 0 and invalid == 0) else 1


if __name__ == "__main__":
    raise SystemExit(run_all_mutants())
