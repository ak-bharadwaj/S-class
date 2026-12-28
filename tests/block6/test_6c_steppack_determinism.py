"""PR 6c PK4 & schema validation tests: deterministic StepPacks, overflow -> MISSING, strict schemas."""
from __future__ import annotations

import pathlib
import pytest

import sclass_semantics_v6_0_1 as S
from sclass.guidance.provenance import resolve_state_binding_provenance
from sclass.lifecycle.phases.p0 import run_p0
from sclass.lifecycle.schemas_b6 import (
    SchemaValidationError,
    validate_discovery_bundle,
    validate_intake_profile,
)
from sclass.lifecycle.steppacks_b6 import PHASE_PACK_IDS, build_phase_step_pack
from sclass.product.gate import GateState
from sclass.lifecycle.collectors.authorization import submit_authorization
from tests.block6.test_6a_authorization import _build_dec, _setup_auth_env

DIG = "sha256:" + "a" * 64
ZERO_DIG = "sha256:" + "0" * 64


def test_6c_schemas_and_p0_gate() -> None:
    good_p0 = {
        "workspace_id": "ws-1",
        "work_type": "BUGFIX",
        "lane": "STANDARD",
        "risk_tier": "LOW",
        "target_snapshot_digest": DIG,
        "human_gate_required": True,
    }
    assert validate_intake_profile(good_p0) == good_p0
    r_block = run_p0(**good_p0, human_approved=False)
    assert r_block.state is GateState.BLOCKED_ON_HUMAN
    r_ok = run_p0(**good_p0, human_approved=True)
    assert r_ok.state is GateState.SATISFIED
    assert r_ok.artifacts["profile_digest"].startswith("sha256:")
    with pytest.raises(ValueError, match="human_approved"):
        run_p0(**good_p0, human_approved="yes")  # type: ignore[arg-type]

    # Negative schema checks: non-mapping, omitted, wrong-type, invalid-enum, zero-digest
    with pytest.raises(SchemaValidationError, match="profile must be a mapping"):
        validate_intake_profile("bad")
    for field in ("workspace_id", "work_type", "lane", "risk_tier", "target_snapshot_digest", "human_gate_required"):
        bad = dict(good_p0)
        bad.pop(field)
        with pytest.raises(SchemaValidationError):
            validate_intake_profile(bad)
    with pytest.raises(SchemaValidationError, match="invalid enum"):
        validate_intake_profile({**good_p0, "work_type": "UNKNOWN"})
    with pytest.raises(SchemaValidationError, match="exact bool"):
        validate_intake_profile({**good_p0, "human_gate_required": 1})
    with pytest.raises(SchemaValidationError, match="canonical non-zero"):
        validate_intake_profile({**good_p0, "target_snapshot_digest": ZERO_DIG})

    good_disc = {
        "target_snapshot_digest": DIG,
        "index_coverage_ratio": 1,
        "high_impact_unknowns_resolved": True,
        "policy_floor_respected": True,
    }
    assert validate_discovery_bundle(good_disc)["index_coverage_ratio"] == 1.0
    with pytest.raises(SchemaValidationError, match="discovery bundle"):
        validate_discovery_bundle([])
    for bad_ratio in (True, -0.1, 1.1, "1.0"):
        with pytest.raises(SchemaValidationError, match="index_coverage_ratio"):
            validate_discovery_bundle({**good_disc, "index_coverage_ratio": bad_ratio})


def test_6c_steppack_determinism_and_budget_overflow(tmp_path: pathlib.Path) -> None:
    ring, store, cp, ws, bundle, _pol, _snap = _setup_auth_env(tmp_path)
    try:
        dec = _build_dec(ring, store, ws, nid='n-1', did='dec-sp')
        submit_authorization(cp, ws, command_id='c-auth-sp', actor_id='human-1', sign_command=bundle.sign_command, decision=dec)
        st = store._load_canonical_state(ws)
        prov = resolve_state_binding_provenance(st, execution_generation=1, governing_budget_lineage_id="lin-1")
        assert prov.status == "SOURCED"

        for ph in ("P0", "P1", "P2", "P3", "P4"):
            p1 = build_phase_step_pack(
                phase=ph, task_ref="task-6c", provenance=prov,
                pinned_skill_digests=(DIG,), context_budget_bytes=8192,
            )
            p2 = build_phase_step_pack(
                phase=ph, task_ref="task-6c", provenance=prov,
                pinned_skill_digests=(DIG,), context_budget_bytes=8192,
            )
            assert p1.gate_output == "SATISFIED"
            assert p1.canonical_bytes == p2.canonical_bytes
            assert p1.step_pack_digest == p2.step_pack_digest
            assert ph in PHASE_PACK_IDS

        # Budget overflow -> MISSING
        over = build_phase_step_pack(
            phase="P1", task_ref="task-6c", provenance=prov,
            pinned_skill_digests=(DIG,), context_budget_bytes=10,
        )
        assert over.gate_output == "MISSING"

        # Invalid args fail closed
        with pytest.raises(ValueError, match="invalid phase"):
            build_phase_step_pack(phase="P99", task_ref="t", provenance=prov, pinned_skill_digests=(DIG,))
        with pytest.raises(ValueError, match="context_budget_bytes"):
            build_phase_step_pack(phase="P0", task_ref="t", provenance=prov, pinned_skill_digests=(DIG,), context_budget_bytes=0)
        with pytest.raises(ValueError, match="invalid pinned skill digest"):
            build_phase_step_pack(phase="P0", task_ref="t", provenance=prov, pinned_skill_digests=(ZERO_DIG,))
    finally:
        store.close()


def test_6c_survivor_kills(tmp_path: pathlib.Path) -> None:
    import dataclasses
    import inspect
    from sclass.lifecycle.collectors.digests import digest_canonical_json
    from sclass.lifecycle.phases.base import PhaseResult, collect_python_symbols
    from sclass.lifecycle.phases.p1 import run_p1
    from sclass.lifecycle.phases.p2 import run_p2
    from sclass.lifecycle.phases.p3 import run_p3
    from sclass.lifecycle.phases.p4 import run_p4
    from sclass.lifecycle.schemas_b6 import LANES, RISK_TIERS, WORK_TYPES
    from sclass.product.gate import GateOutput
    from tests.block6.test_6c_p0_p4_musts import _happy_23
    from tests.helpers.qualification_helpers import test_only_qualified_registry, test_only_registry_authority

    # base.py: frozen dataclass, all_satisfied checks both state and outputs, .py filter, .git skip, ast.Assign target types
    pr_ok = PhaseResult(phase="P0", state=GateState.SATISFIED, gate_outputs=(("X", GateOutput(state=GateState.MISSING, detail="m")),), artifacts={})
    assert pr_ok.all_satisfied() is False
    with pytest.raises(dataclasses.FrozenInstanceError):
        pr_ok.phase = "P1"  # type: ignore[misc]
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git" / "ignored.py").write_text("SECRET_GIT_SYM = 1\n", encoding="utf-8")
    (tmp_path / "real.py").write_text("import os\nA = 1\nB, C = 2, 3\n", encoding="utf-8")
    (tmp_path / "notes.txt").write_text("NOT_PY = 1\n", encoding="utf-8")
    syms_all = collect_python_symbols(tmp_path)
    assert "A" in syms_all and "SECRET_GIT_SYM" not in syms_all
    assert collect_python_symbols(tmp_path, rel_paths=["real.py", "notes.txt"]) == {"A"}

    # schemas_b6.py exact closed enum sets & discovery target_snapshot_digest key & exact str error
    assert WORK_TYPES == frozenset({"BUGFIX", "FEATURE", "REFACTOR", "MAINTENANCE", "SECURITY"})
    assert LANES == frozenset({"MICRO", "STANDARD", "EXPANDED"})
    assert RISK_TIERS == frozenset({"LOW", "MEDIUM", "HIGH", "CRITICAL"})
    with pytest.raises(SchemaValidationError, match="workspace_id must be a non-empty exact str"):
        validate_intake_profile({"workspace_id": 1})
    disc = validate_discovery_bundle({
        "target_snapshot_digest": DIG, "index_coverage_ratio": 1.0,
        "high_impact_unknowns_resolved": True, "policy_floor_respected": True,
    })
    assert disc["target_snapshot_digest"] == DIG

    # p0..p4 exact phase labels, artifact keys, defaults
    assert inspect.signature(run_p0).parameters["human_approved"].default is False
    r0 = run_p0(workspace_id="w", work_type="BUGFIX", lane="STANDARD", risk_tier="LOW", target_snapshot_digest=DIG, human_gate_required=False)
    assert r0.phase == "P0" and r0.artifacts["profile"]["workspace_id"] == "w"

    assert inspect.signature(run_p3).parameters["human_waiver_attempted"].default is False
    auth = test_only_registry_authority()
    h = _happy_23()
    with test_only_qualified_registry():
        r1 = run_p1(
            discovery={"target_snapshot_digest": DIG, "index_coverage_ratio": 1.0, "high_impact_unknowns_resolved": True, "policy_floor_respected": True},
            target_snapshot_resolved=True, skills_resolved=True, pinned_skill_digests=[DIG], authority=auth,
        )
        assert r1.phase == "P1" and r1.artifacts["discovery"]["target_snapshot_digest"] == DIG and r1.artifacts["pinned_skill_digests"] == [DIG]

        r2 = run_p2(requirements=[{"id": "R1"}], f1_004_evidence=h["PD-F1-004"], question_budget_remaining=0, open_high_impact_questions=0, authority=auth)
        assert r2.phase == "P2" and "PD-F1-004" in r2.by_must()
        assert r2.artifacts["requirements"] == [{"id": "R1"}] and r2.artifacts["open_high_impact_questions"] == 0

        r3 = run_p3(
            requirements=h["PD-CH2-013"]["requirements"], domain_entities=h["PD-CH2-014"]["domain_entities"],
            architecture_elements=h["PD-CH2-015"]["architecture_elements"], material_dependencies=h["PD-CH2-016"]["material_dependencies"],
            represented_edges=h["PD-CH2-016"]["represented_edges"], domain_model=h["PD-CH2-017"]["domain_model"],
            architecture_record=h["PD-CH2-018"]["architecture_record"], invariants=h["PD-CH2-020"]["invariants"],
            constraints=h["PD-CH2-021"]["constraints"], change_surface_boundaries=h["PD-CH2-022"]["change_surface_boundaries"],
            dependency_edges=h["PD-CH2-022"]["dependency_edges"], data_flows=h["PD-CH2-023"]["data_flows"],
            interfaces=h["PD-CH2-024"]["interfaces"], has_unknown_contradiction=False,
            adr_sources=h["PD-CH2-026"]["adr_sources"], must_ids=h["PD-CH2-028"]["must_ids"], authority=auth,
        )
        assert r3.phase == "P3"

        r4 = run_p4(lane_type="STANDARD", task_units=4, task_count=2, graph_edges={"A": ["B"], "B": []}, tasks=h["PD-CH2-032"]["tasks"], authority=auth)
        assert r4.phase == "P4" and r4.artifacts["task_count"] == 2

    # steppacks_b6.py exact PHASE_PACK_IDS, defaults, budget=1 allowed, exact spec_anchor digest
    expected_ids = {
        "P0": "python-v1-p0-intake", "P1": "python-v1-p1-discovery", "P2": "python-v1-p2-requirements",
        "P3": "python-v1-p3-architecture", "P4": "python-v1-p4-decomposition", "P5": "python-v1-p5-tests",
        "P6": "python-v1-p6-implementation", "P7": "python-v1-p7-verification", "P8": "python-v1-p8-diagnosis",
        "P9": "python-v1-p9-review", "P10": "python-v1-p10-delivery", "P11": "python-v1-p11-continuous",
    }
    assert PHASE_PACK_IDS == expected_ids
    assert inspect.signature(build_phase_step_pack).parameters["context_budget_bytes"].default == 8192

    ring, store, cp, ws, bundle, _pol, _snap = _setup_auth_env(tmp_path)
    try:
        dec = _build_dec(ring, store, ws, nid="n-1", did="dec-sp2")
        submit_authorization(cp, ws, command_id="c-auth-sp2", actor_id="human-1", sign_command=bundle.sign_command, decision=dec)
        prov = resolve_state_binding_provenance(store._load_canonical_state(ws), execution_generation=1, governing_budget_lineage_id="lin-1")
        sp_1 = build_phase_step_pack(phase="P0", task_ref="t", provenance=prov, pinned_skill_digests=(DIG,), context_budget_bytes=1)
        assert sp_1.gate_output == "MISSING"  # allowed arg, overflows budget
        sp_ok = build_phase_step_pack(phase="P0", task_ref="t", provenance=prov, pinned_skill_digests=(DIG,), context_budget_bytes=8192)
        exp_anchor = digest_canonical_json({"pack_id": "python-v1-p0-intake", "phase": "P0", "skills": [DIG]})
        assert exp_anchor.encode("utf-8") in sp_ok.canonical_bytes
    finally:
        store.close()
