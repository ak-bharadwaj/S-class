#!/usr/bin/env python3
from __future__ import annotations
import sys
from pathlib import Path
REPO = Path(__file__).resolve().parents[3]
for _p in reversed((REPO / "src", REPO / "10-CONFORMANCE", REPO / "20-RUNTIME", REPO, REPO / "tools", REPO / "tests/block2")):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from sclass.config.canonical import QUALIFIED_EVALUATOR_BOUNDARY
from sclass.product.architecture_governance import evaluate_pd_ch1_001_control_plane_thesis
from sclass.product.gate import GateState
from sclass.product.registry import evaluate

direct_out = evaluate_pd_ch1_001_control_plane_thesis({
    "component_role": "control_plane", "owns_ide_semantics": False,
    "owns_model_semantics": False, "owns_worker_semantics": False, "responsibilities": ["admit"],
}, authority=QUALIFIED_EVALUATOR_BOUNDARY)
pub_out = evaluate("PD-CH1-001", {"component_role": "control_plane"}, authority=QUALIFIED_EVALUATOR_BOUNDARY)
print(f"B6-05 direct_string_auth={direct_out.state.value} public_registry_with_string={pub_out.state.value}")
sys.exit(1 if (direct_out.state == GateState.SATISFIED and pub_out.state == GateState.MISSING) else 0)
