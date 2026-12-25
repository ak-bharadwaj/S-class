"""Multi-PYTHONHASHSEED determinism tests for all sorted set/frozenset iterations in src/."""
from __future__ import annotations

import json
import os
import pathlib
import subprocess
import sys

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
HASH_SEEDS = ("1", "12", "42", "999", "1337")

_PROBE_SCRIPT = r'''
import json
import sys
from unittest.mock import patch

from sclass.product.gate import GateOutput, GateState
from sclass.product.adapter_qualification_contract import (
    ADDITIONAL_PRODUCT_TESTS,
    FROZEN_ADAPTER_TESTS,
    QUALIFIED_EVALUATOR_BOUNDARY,
    evaluate_pd_f10_005_qualification_matrix,
)
from sclass.product.architecture_governance import (
    FORBIDDEN_CONTROL_PLANE_RESPONSIBILITIES,
    evaluate_pd_ch1_001_control_plane_thesis,
)
from sclass.product.context_resume_threats import (
    evaluate_pd_ch4_008_threat_matrix_containment,
)
from sclass.product.erratum_issue_registry import (
    evaluate_pd_ch10_013_open_issue_schema,
)
from sclass.product.knowledge_package_quarantine import (
    evaluate_pd_ch6_007_package_metadata,
)
from sclass.product.lifecycle_p1_p4 import (
    evaluate_pd_ch2_031_work_graph_acyclic,
)
from sclass.product.oss_qualification_playbook import (
    evaluate_pd_ch6_014_oss_qualification_record,
)
from sclass.product.predicate_evaluator import (
    PredicateEvaluator,
)
from sclass.product.stratum_sampling_compatibility import (
    evaluate_pd_ch10_008_explicit_compatibility,
    evaluate_pd_ch10_009_audit_export_bindings,
)
from sclass.product.threat_eval_regression_gate import (
    evaluate_pd_ch9_004_metric_reporting_integrity,
    evaluate_pd_ch9_008_threat_coverage,
    evaluate_pd_ch9_009_eval_run_bindings,
)
from sclass.product.wire_session_consequential_gate import (
    evaluate_pd_ch7_012_session_identity_bindings,
)
from sclass.guidance import wire_producers
from sclass.qualification.adapter_registry import (
    DECLARED_ADAPTER_CATEGORIES,
    _extract_f10_category_for_must,
)

AUTH = QUALIFIED_EVALUATOR_BOUNDARY
D_VALID = "sha256:" + "a" * 64
D_BAD1 = "sha256:" + "0" * 64
D_BAD2 = "not-a-digest"

def _fmt(out):
    if hasattr(out, "state"):
        return [out.state.value, out.must_id, out.detail]
    if hasattr(out, "classification"):
        return [out.classification.value, out.reason]
    return out

results = {}

# 1. adapter_qualification_contract (FROZEN_ADAPTER_TESTS + ADDITIONAL_PRODUCT_TESTS)
results["aqc_frozen"] = _fmt(evaluate_pd_f10_005_qualification_matrix(
    {k: {"result": "FAIL"} for k in FROZEN_ADAPTER_TESTS},
    {k: {"result": "PASS"} for k in ADDITIONAL_PRODUCT_TESTS},
    authority=AUTH,
))
results["aqc_additional"] = _fmt(evaluate_pd_f10_005_qualification_matrix(
    {k: {"result": "PASS"} for k in FROZEN_ADAPTER_TESTS},
    {k: {"result": "FAIL"} for k in ADDITIONAL_PRODUCT_TESTS},
    authority=AUTH,
))

# 2. architecture_governance (responsibilities set)
results["arch_gov_resp"] = _fmt(evaluate_pd_ch1_001_control_plane_thesis(
    {
        "owns_ide_semantics": False,
        "owns_model_semantics": False,
        "owns_worker_semantics": False,
        "responsibilities": set(FORBIDDEN_CONTROL_PLANE_RESPONSIBILITIES),
    },
    authority=AUTH,
))

# 3. context_resume_threats
results["context_resume_threats"] = _fmt(evaluate_pd_ch4_008_threat_matrix_containment(
    [{"threat_id": "T-1"}],
    authority=AUTH,
))

# 4. erratum_issue_registry
results["erratum_issue_registry"] = _fmt(evaluate_pd_ch10_013_open_issue_schema(
    {},
    authority=AUTH,
))

# 5. knowledge_package_quarantine
results["knowledge_package_quarantine"] = _fmt(evaluate_pd_ch6_007_package_metadata(
    {},
    authority=AUTH,
))

# 6. lifecycle_p1_p4 (multiple disjoint cycles)
results["lifecycle_p1_p4"] = _fmt(evaluate_pd_ch2_031_work_graph_acyclic(
    {"z": ["z"], "a": ["b"], "b": ["a"], "m": ["m"]},
    authority=AUTH,
))

# 7. oss_qualification_playbook
results["oss_qualification_playbook"] = _fmt(evaluate_pd_ch6_014_oss_qualification_record(
    {},
    authority=AUTH,
))

# 8. predicate_evaluator (multiple retyped vars)
results["predicate_evaluator"] = _fmt(PredicateEvaluator.classify(
    None,
    "true",
    old_schema={"z": {"type": "Bool"}, "a": {"type": "Bool"}, "m": {"type": "Bool"}},
    new_schema={"z": {"type": "Int", "domain": [0, 1]}, "a": {"type": "Int", "domain": [0, 1]}, "m": {"type": "Int", "domain": [0, 1]}},
))

# 9. stratum_sampling_compatibility
results["stratum_compat"] = _fmt(evaluate_pd_ch10_008_explicit_compatibility({}, authority=AUTH))
results["stratum_audit"] = _fmt(evaluate_pd_ch10_009_audit_export_bindings({}, authority=AUTH))

# 10. threat_eval_regression_gate
results["threat_cov"] = _fmt(evaluate_pd_ch9_008_threat_coverage({}, authority=AUTH))
results["threat_eval"] = _fmt(evaluate_pd_ch9_009_eval_run_bindings({}, authority=AUTH))
results["threat_metric"] = _fmt(evaluate_pd_ch9_004_metric_reporting_integrity({}, authority=AUTH))

# 11. adapter_registry (_extract_f10_category_for_must with multiple categories in map value)
import sclass.qualification.adapter_registry as _ar
cats_joined = " ".join(sorted(DECLARED_ADAPTER_CATEGORIES))
with patch.object(_ar, "_get_must_engine_raw_map", lambda: {"M-MULTI": cats_joined}):
    results["adapter_registry_cat"] = _extract_f10_category_for_must("M-MULTI")

# 12. wire_session_consequential_gate (set of invalid digests)
results["wire_session_gate"] = _fmt(evaluate_pd_ch7_012_session_identity_bindings(
    {
        "task_id": "t1",
        "target_snapshot": "snap-1",
        "canonical_revision": "r1",
        "pinned_skill_digests": {D_BAD1, D_BAD2, "BAD-3"},
        "pinned_pack_digests": {D_VALID},
    },
    transport_claims_canonical_authority=False,
    authority=AUTH,
))

# 13. guidance.wire_producers (set of invalid digests with stubbed central evaluate)
with patch.object(
    wire_producers,
    "evaluate",
    lambda *a, **kw: GateOutput(state=GateState.SATISFIED, must_id="PD-CH7-012", detail="stub"),
):
    results["wire_producers"] = _fmt(wire_producers.evaluate_wire_session_bindings_must(
        session_bindings={
            "task_id": "t1",
            "target_snapshot": "snap-1",
            "canonical_revision": "r1",
            "pinned_skill_digests": {D_BAD1, D_BAD2, "BAD-3"},
            "pinned_pack_digests": {D_VALID},
        },
        transport_claims_canonical_authority=False,
        registry_authority=None,
    ))

# 14. registry_adapters (PD-F9-004 multiple invalid numeric fields)
from sclass.product.registry_adapters import _eval_f9_must
results["registry_adapters_f9_004"] = _fmt(_eval_f9_must(
    "PD-F9-004",
    {
        "canonical_cost": -1,
        "canonical_time_seconds": -2,
        "agent_reported_cost": "bad",
        "agent_reported_time_seconds": True,
        "expected_metric_cost": -5,
        "expected_metric_time_seconds": None,
    },
    authority=AUTH,
))

print(json.dumps(results, sort_keys=True))
'''


def test_src_set_iteration_deterministic_across_hash_seeds() -> None:
    outputs: dict[str, str] = {}
    src_dir = str(REPO_ROOT / "src")
    for seed in HASH_SEEDS:
        env = dict(os.environ, PYTHONHASHSEED=seed, PYTHONPATH=src_dir)
        proc = subprocess.run(
            [sys.executable, "-c", _PROBE_SCRIPT],
            env=env,
            capture_output=True,
            text=True,
            check=True,
        )
        outputs[seed] = proc.stdout.strip()
    baseline_seed = HASH_SEEDS[0]
    baseline = outputs[baseline_seed]
    parsed = json.loads(baseline)
    assert len(parsed) == 18
    assert parsed["adapter_registry_cat"] is not None
    for seed, out in outputs.items():
        assert out == baseline, f"Output diverged for PYTHONHASHSEED={seed}: {out} != {baseline}"
