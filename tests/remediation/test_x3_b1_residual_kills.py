"""Targeted residual mutation/branch kills for X3 Batch B1 (all 9 core gate/registry modules)."""
from __future__ import annotations

import pathlib
from unittest import mock

import pytest

from sclass.config.canonical import QUALIFIED_EVALUATOR_BOUNDARY as AUTH
from sclass.guidance import zero_digest_guard as zdg
from sclass.product import f4_lane_selection as f4
from sclass.product import gate_evaluator as ge
from sclass.product import registry as reg
from sclass.product import registry_adapters as ra
from sclass.product.gate import GateOutput, GateState
from tests.helpers import qualification_helpers as qh
from tests.helpers.qualification_helpers import (
    test_only_registry_authority,
    use_test_only_qualified_registry,
)


# --- gate_evaluator.py residual kills (L179-180, L451-452, L517, L520) ---

def test_gate_evaluator_schema_validation_failure_raises_value_error() -> None:
    bad = ge.ValidationResult(is_valid=False, errors=["forced schema failure"]) if hasattr(ge, "ValidationResult") else mock.MagicMock(is_valid=False, errors=["forced schema failure"])
    with mock.patch.object(ge, "validate_gate_output_payload", return_value=bad):
        with pytest.raises(ValueError, match="F5Result failed gate_output schema validation"):
            ge.evaluate_f5_gate(
                phase="P5",
                canonical_state_binding={"target": "t1"},
                pinned_guidance={"skill": "s1"},
                policy_version="v1",
                evaluator_version="1.0",
                evaluation_instant="2026-11-22T00:00:00Z",
                caller_authority=AUTH,
            )


def test_gate_evaluator_skill_check_defaults_for_missing_digest_and_must_id() -> None:
    res = ge.evaluate_f5_gate(
        phase="P5",
        canonical_state_binding={"target": "t1"},
        pinned_guidance={"skill": "s1"},
        policy_version="v1",
        evaluator_version="1.0",
        evaluation_instant="2026-11-22T00:00:00Z",
        skill_added_checks=[{"check_id": "SK-DEF", "status": "MISSING"}],
        caller_authority=AUTH,
    )
    assert res.product_gate.state is GateState.MISSING
    assert len(res.failures) == 1
    assert res.failures[0].check_id == "SK-DEF"
    assert res.failures[0].inputs_digest == "D_SKILL"
    assert res.failures[0].must_id == "PD-F5-005"


# --- registry.py residual kills (L203-204 cache, L274-286 list/set, L318 key limit, L349, L362-369) ---

def test_registry_exemptions_cache_reuses_and_invalidates_on_change(tmp_path: pathlib.Path) -> None:
    csv_path = tmp_path / "exemptions.csv"
    csv_path.write_text("must_id,path\nPD-CH1-001,a\n", encoding="utf-8")
    orig_cache = dict(reg._EXEMPTIONS_CACHE)
    try:
        reg._EXEMPTIONS_CACHE.pop(csv_path, None)
        first = reg.load_zero_digest_exemptions_set(csv_path)
        assert first == frozenset({("PD-CH1-001", "a")})
        # Cache hit returns exact cached frozenset object without re-reading
        second = reg.load_zero_digest_exemptions_set(csv_path)
        assert second is first
        # Modify file size so signature changes -> cache invalidates and reloads
        csv_path.write_text("must_id,path\nPD-CH1-001,a\nPD-CH1-002,b\n", encoding="utf-8")
        third = reg.load_zero_digest_exemptions_set(csv_path)
        assert third == frozenset({("PD-CH1-001", "a"), ("PD-CH1-002", "b")})
        assert third is not first
    finally:
        reg._EXEMPTIONS_CACHE.clear()
        reg._EXEMPTIONS_CACHE.update(orig_cache)


def test_registry_zero_digest_path_formats_nested_list_and_set() -> None:
    z = "0" * 64
    assert reg.find_zero_digest_evidence_path([{"d": z}], must_id="PD-CH1-001", exemptions=frozenset()) == "[0].d"
    assert reg.find_zero_digest_evidence_path({z}, must_id="PD-CH1-001", exemptions=frozenset()) == "[0]"
    assert reg.find_zero_digest_evidence_path(frozenset({z}), must_id="PD-CH1-001", exemptions=frozenset()) == "[0]"
    assert reg.find_zero_digest_evidence_path({"ok": [1, 2]}, must_id="PD-CH1-001", exemptions=frozenset()) is None
    assert reg.find_zero_digest_evidence_path({"ok": {"a", "b"}}, must_id="PD-CH1-001", exemptions=frozenset()) is None


def test_registry_evidence_key_limit_exact_boundary() -> None:
    auth = test_only_registry_authority()
    at_limit = {f"k{i}": i for i in range(reg.MAX_EVIDENCE_KEYS)}
    over_limit = {f"k{i}": i for i in range(reg.MAX_EVIDENCE_KEYS + 1)}
    r_at = reg.evaluate("PD-CH1-001", at_limit, authority=auth)
    r_over = reg.evaluate("PD-CH1-001", over_limit, authority=auth)
    assert r_at.detail != "evidence_key_limit_exceeded"
    assert r_over.state is GateState.MISSING
    assert r_over.detail == "evidence_key_limit_exceeded"


# --- f4_lane_selection.py residual kills (Lane comparisons, get_depth_budget, compute_lane, PD-F4-003/004/005) ---

def test_f4_lane_ordering_all_operators_and_not_implemented() -> None:
    assert (f4.Lane.MICRO < f4.Lane.STANDARD) is True
    assert (f4.Lane.STANDARD < f4.Lane.MICRO) is False
    assert (f4.Lane.MICRO < "STANDARD") is True
    assert f4.Lane.MICRO.__lt__(123) is NotImplemented

    assert (f4.Lane.STANDARD <= f4.Lane.STANDARD) is True
    assert (f4.Lane.CRITICAL <= f4.Lane.STANDARD) is False
    assert (f4.Lane.STANDARD <= "STANDARD") is True
    assert f4.Lane.MICRO.__le__(123) is NotImplemented

    assert (f4.Lane.CRITICAL > f4.Lane.STANDARD) is True
    assert (f4.Lane.STANDARD > f4.Lane.CRITICAL) is False
    assert (f4.Lane.CRITICAL > "STANDARD") is True
    assert f4.Lane.MICRO.__gt__(123) is NotImplemented

    assert (f4.Lane.STANDARD >= f4.Lane.STANDARD) is True
    assert (f4.Lane.MICRO >= f4.Lane.STANDARD) is False
    assert (f4.Lane.STANDARD >= "STANDARD") is True
    assert f4.Lane.MICRO.__ge__(123) is NotImplemented


def test_f4_depth_and_lane_boundary_conditions() -> None:
    # _parse_depth_value bool & int rejected explicitly
    with pytest.raises(ValueError, match="bool not allowed"):
        f4._parse_depth_value(True)
    with pytest.raises(ValueError, match="int not allowed"):
        f4._parse_depth_value(2)
    # get_depth_budget handles digit string '3' via _parse_depth_value fallback
    assert f4.get_depth_budget(" 3 ") == f4.BUDGET_TABLE["D3"]
    assert f4.get_depth_budget("d2") == f4.BUDGET_TABLE["D2"]
    assert f4.get_depth_budget(f4.DepthLevel.D4) == f4.BUDGET_TABLE["D4"]
    # compute_lane exact boundary for estimated_files=2/3 and modules=1/2
    base_micro = {
        "risk_tier": "LOW",
        "failure_impact": "LOW",
        "regulatory_sensitivity": "NONE",
        "required_independence": "NONE",
        "irreversibility": False,
        "rollback_capability": True,
        "estimated_files": 2,
        "modules": 1,
        "security_sensitivity": "NONE",
        "change_surface": {},
    }
    assert f4.compute_lane(base_micro) is f4.Lane.MICRO
    assert f4.compute_lane({**base_micro, "estimated_files": 3}) is f4.Lane.STANDARD
    assert f4.compute_lane({**base_micro, "modules": 2}) is f4.Lane.STANDARD
    # D0 dimension + D4 profile/floor override
    assert f4.compute_lane({"depth_dimensions": {"a": "D0"}, "profile_derived_depth": "D4"}) is f4.Lane.CRITICAL
    assert f4.compute_lane({"depth_dimensions": {"a": "D0"}}, policy_floor="D4") is f4.Lane.CRITICAL
    assert f4.compute_lane({"depth_dimensions": {"a": "D0"}, "policy_floor": "D4"}) is f4.Lane.CRITICAL


def test_f4_evaluate_recorded_lane_absent_and_f1_required_representation() -> None:
    # Covers L356->388 (canonical_profile_revision present without recorded_lane)
    res_no_rec = f4.evaluate_f4_lane_selection(
        {
            "depth": "D1",
            "requested_lane": "STANDARD",
            "canonical_profile_revision": 1,
            "replayed_profile_revision": 1,
        },
        caller_authority=AUTH,
        canonical_profile_revision=1,
    )
    assert res_no_rec.state is GateState.SATISFIED

    # Covers L424-437 (f1_required_representation='DDL' without f1_artifact_class)
    res_ddl = f4.evaluate_f4_lane_selection(
        {
            "depth": "D2",
            "requested_lane": "STANDARD",
            "f1_required_representation": "DDL",
            "ddl_present": False,
        },
        caller_authority=AUTH,
    )
    assert res_ddl.state is GateState.MISSING
    assert res_ddl.must_id == "PD-F1-003"

    # Covers L358 (Enum recorded_lane) and L424 (f1_artifact_class without f1_required_representation)
    res_enum_rec = f4.evaluate_f4_lane_selection(
        {
            "depth": "D1",
            "requested_lane": "STANDARD",
            "canonical_profile_revision": 1,
            "replayed_profile_revision": 1,
            "recorded_lane": f4.Lane.STANDARD,
            "f1_artifact_class": "schema",
        },
        caller_authority=AUTH,
        canonical_profile_revision=1,
    )
    assert res_enum_rec.state is GateState.SATISFIED

    # Covers L437 (artifact_class key forwarded to evaluate_f1_representation)
    captured_f1: list[dict[str, object]] = []
    orig_eval_f1 = f4.evaluate_f1_representation

    def _spy_eval_f1(art: dict[str, object], **kw: object) -> GateOutput:
        captured_f1.append(dict(art))
        return orig_eval_f1(art, **kw)

    with mock.patch.object(f4, "evaluate_f1_representation", side_effect=_spy_eval_f1):
        res_ddl_cls = f4.evaluate_f4_lane_selection(
            {
                "depth": "D2",
                "requested_lane": "STANDARD",
                "f1_artifact_class": "database_schema",
                "f1_required_representation": "DDL",
                "ddl_present": False,
            },
            caller_authority=AUTH,
        )
    assert res_ddl_cls.state is GateState.MISSING
    assert res_ddl_cls.must_id == "PD-F1-003"
    assert captured_f1 == [{"artifact_class": "database_schema"}]

    # Covers L455 (failures list exact code for budget exhaustion)
    res_budget = f4.evaluate_f4_lane_selection(
        {"depth": "D2", "requested_lane": "STANDARD", "budget_exhausted": True},
        caller_authority=AUTH,
    )
    assert res_budget.state is GateState.MISSING
    assert res_budget.must_id == "PD-F4-004"
    assert res_budget.failures == ["MISSING[PD-F4-004]"]

    # Covers L427-432 (invalid type / empty f1_required_representation)
    res_bad_rep = f4.evaluate_f4_lane_selection(
        {
            "depth": "D2",
            "requested_lane": "STANDARD",
            "f1_artifact_class": "data",
            "f1_required_representation": "   ",
        },
        caller_authority=AUTH,
    )
    assert res_bad_rep.state is GateState.MISSING
    assert res_bad_rep.must_id == "PD-F4-003"


def test_registry_dispatch_authority_and_extra_key_guards() -> None:
    auth = test_only_registry_authority()
    # Non-single-dict MUST (PD-CH10-009) rejects unknown extra keys and rejects caller passing authority
    r_extra = reg.evaluate("PD-CH10-009", {"audit_export": {}, "bogus": 1}, authority=auth)
    assert r_extra.state is GateState.MISSING and "unexpected evidence key" in (r_extra.detail or "")
    r_auth_inj = reg.evaluate("PD-CH10-009", {"audit_export": {}, "authority": "spoof"}, authority=auth)
    assert r_auth_inj.state is GateState.MISSING and "unexpected evidence key" in (r_auth_inj.detail or "")
    # single_dict_param with caller_authority (PD-CH2-001) invokes target with caller_authority
    r_ch2 = reg.evaluate("PD-CH2-001", {}, authority=auth)
    assert r_ch2.state is GateState.MISSING and "authority" not in (r_ch2.detail or "").lower()
    # needs_engine MUST without adapter_ref param strips adapter_ref before calling real target (PD-CH2-034)
    # If adapter_ref were NOT stripped, lifecycle_p5.evaluate_pd_ch2_034_red_run_validity would raise TypeError
    # or return unexpected evidence key; instead it executes and returns its own MISSING detail.
    with use_test_only_qualified_registry():
        r_eng = reg.evaluate(
            "PD-CH2-034",
            {"adapter_ref": qh.test_adapter_ref_for("PD-CH2-034")},
            authority=auth,
        )
    assert r_eng.state is GateState.MISSING
    assert r_eng.must_id == "PD-CH2-034"
    assert "unexpected evidence key" not in (r_eng.detail or "")
    assert "evaluator_exception" not in (r_eng.detail or "")


# --- zero_digest_guard.py residual kills (L135-136, L180-189) ---

def test_zero_digest_guard_missing_root_and_empty_justification(tmp_path: pathlib.Path) -> None:
    assert zdg.scan_zero_digests(tmp_path / "does_not_exist", repo_root=tmp_path) == []

    target = tmp_path / "sample.py"
    target.write_text('X = "0" * 64\n', encoding="utf-8")
    fhash = zdg._lf_sha256(target)
    blank_entry = zdg.AllowlistEntry(
        rel_path="sample.py",
        quoted_code='X = "0" * 64',
        file_sha256=fhash,
        classification="JUSTIFIED-WITH-QUOTE",
        justification="   ",
    )
    with mock.patch.object(zdg, "ZERO_DIGEST_ALLOWLIST", (blank_entry,)):
        findings = zdg.scan_zero_digests(tmp_path, repo_root=tmp_path)
    assert len(findings) == 1
    assert findings[0].status == "VIOLATION"
    assert findings[0].reason == "Allowlist entry missing justification"


# --- registry_adapters.py residual branch kills ---

def test_registry_adapters_residual_missing_branches() -> None:
    # L956: budget_exhausted non-bool in PD-F5-004
    r_f5_b = ra.evaluate_pd_f5_004(
        {
            "phase": "P5",
            "canonical_state_binding": {"t": "1"},
            "pinned_guidance": {"s": "1"},
            "policy_version": "v1",
            "evaluator_version": "1.0",
            "evaluation_instant": "2026-11-22T00:00:00Z",
            "pinned_evaluator_version": "1.0",
            "budget_exhausted": "no",
        },
        authority=AUTH,
    )
    assert r_f5_b.state is GateState.MISSING and "budget_exhausted" in (r_f5_b.detail or "")

    # PD-F9-002 empty dict is rejected by _require_mapping (making L1335 unreachable via public API)
    r_f9_2 = ra.evaluate_pd_f9_002({}, authority=AUTH)
    assert r_f9_2.state is GateState.MISSING and "non-empty Mapping" in (r_f9_2.detail or "")

    # L1382: evaluate_f9_metric returns non-SATISFIED with must_id=None
    with mock.patch.object(ra, "evaluate_f9_metric", return_value=GateOutput(state=GateState.MISSING, must_id=None, detail="forced f9 fail")):
        r_f9_none = ra.evaluate_pd_f9_002({"envelope": {"event_basis": "ev", "report": {"numerator": 1, "denominator": 2}}}, authority=AUTH)
    assert r_f9_none.state is GateState.MISSING and r_f9_none.must_id == "PD-F9-002"

    # L835-836: resolve_effective_depth raises inside evaluate_pd_f4_006
    with mock.patch.object(ra, "resolve_effective_depth", side_effect=ValueError("forced depth boom")):
        r_f4_6 = ra.evaluate_pd_f4_006({"policy_floor": "D1", "profile_depth": "D2"}, authority=AUTH)
    assert r_f4_6.state is GateState.MISSING and "forced depth boom" in (r_f4_6.detail or "")

    # L1228: truncate_context_items exceeds byte budget
    with mock.patch.object(ra, "truncate_context_items", return_value=["a", "b"]):
        r_f8_2 = ra.evaluate_pd_f8_002(
            {"items": ["a", "b"], "item_bytes": {"a": 10, "b": 10}, "precedence": ["a", "b"], "byte_budget": 10},
            authority=AUTH,
        )
    assert r_f8_2.state is GateState.MISSING and "exceeded byte budget" in (r_f8_2.detail or "")

    # L1253: resume_step_pack returns altered anchors
    with mock.patch.object(ra, "resume_step_pack", return_value=(["OTHER"], "sha256:" + "a" * 64)):
        r_f8_3 = ra.evaluate_pd_f8_003(
            {"canonical_state_binding": "SB-1", "anchors": ["REQ-1"], "transcript_present": False},
            authority=AUTH,
        )
    assert r_f8_3.state is GateState.MISSING and "resumed anchors differ" in (r_f8_3.detail or "")
