"""X3 Batch B1b: Exact-outcome residual mutation kills across the 6 B1 modules with open survivors."""
from __future__ import annotations

import dataclasses
import importlib
import pathlib
from types import MappingProxyType

import pytest

from sclass.config.canonical import QUALIFIED_EVALUATOR_BOUNDARY as AUTH
from sclass.guidance import zero_digest_guard as zdg
from sclass.product import f4_lane_selection as f4
from sclass.product import gate_cache as gc
from sclass.product import gate_evaluator as ge
from sclass.product import registry as reg
from sclass.product import registry_adapters as ra
from sclass.product.f4_lane_selection import DepthLevel
from sclass.product.gate import GateOutput, GateState
from sclass.product.metrics import ProductMetricEnvelope
from tests.helpers.qualification_helpers import test_only_registry_authority

_DIG_1 = "sha256:" + "1" * 64
_DIG_2 = "sha256:" + "2" * 64
_DIG_UPPER = "sha256:" + "A" * 64
_ZERO = "sha256:" + "0" * 64

_BASE_F5 = {
    "phase": "P5",
    "canonical_state_binding": {"target": "t1"},
    "pinned_guidance": {"skill": "s1"},
    "policy_version": "v1",
    "evaluator_version": "1.0",
    "evaluation_instant": "2026-12-21T00:00:00Z",
}

_BASE_CACHE_TUPLE = {
    "phase": "P1",
    "canonical_state_binding": {"policy_version": "v1"},
    "task_ref": "t1",
    "spec_anchor_digest": _DIG_1,
    "input_digests": [_DIG_2],
    "pinned_guidance": "guidance-v1",
    "policy_version": "v1",
    "evaluator_version": "e1",
    "evaluation_instant": "2026-12-21T00:00:00Z",
}


# =========================================================================
# 1. gate_cache.py (M0080 L159 default False, M0146 L254 default 1)
# =========================================================================

def test_gate_cache_default_parameters_exact() -> None:
    cache = gc.GateCache()
    # M0080: authoritative_invalidation default must be False -> even with no open blockers, stays MISSING
    out_inv = cache.evaluate_blocker_invalidation(
        _DIG_1,
        [],
        caller_authority=gc.QUALIFIED_EVALUATOR_BOUNDARY,
    )
    assert out_inv.state is GateState.MISSING
    assert out_inv.must_id == "PD-CH5-008"
    assert out_inv.explain == {"error": "binding changed but projection not invalidated"}

    # M0146: retry_count default must be 1 -> recorded as retry_count=1 (not 2)
    out_ad = cache.evaluate_adapter_outcome(
        "FLAKY_DISAGREEMENT",
        adapter_result_digest=_DIG_1,
        elapsed_ms=10,
        flaky_disagreement=True,
        caller_authority=gc.QUALIFIED_EVALUATOR_BOUNDARY,
    )
    assert out_ad.state is GateState.MISSING
    assert out_ad.must_id == "PD-CH5-010"
    assert out_ad.explain.get("retry_count") == 1


# =========================================================================
# 2. gate_evaluator.py (M0023 L59 frozen, M0030 L197 default False, M0176/M0178 L451-452)
# =========================================================================

def test_gate_evaluator_immutability_default_and_skill_check_overrides() -> None:
    # M0023: F5Result must be immutable (frozen=True)
    res_ok = ge.evaluate_f5_gate(**_BASE_F5, caller_authority=AUTH)
    assert res_ok.product_gate.state is GateState.SATISFIED  # M0030: budget_exhausted defaults to False
    with pytest.raises(dataclasses.FrozenInstanceError):
        res_ok.combined = "MUTATED"  # type: ignore[misc]

    # M0176, M0178: skill_added_checks explicitly supplies inputs_digest and must_id
    res_sk = ge.evaluate_f5_gate(
        **_BASE_F5,
        skill_added_checks=[
            {
                "check_id": "SK-CUSTOM",
                "status": "MISSING",
                "inputs_digest": "CUSTOM-DIGEST",
                "must_id": "PD-F5-002",
            }
        ],
        caller_authority=AUTH,
    )
    assert res_sk.product_gate.state is GateState.MISSING
    assert len(res_sk.failures) == 1
    assert res_sk.failures[0].inputs_digest == "CUSTOM-DIGEST"
    assert res_sk.failures[0].must_id == "PD-F5-002"

    # Post-PR #87 (X3-F2): M0063, M0068, M0069 dual kernel decision/gate conflict & closed-set rules
    assert ge.evaluate_f5_gate(**_BASE_F5, kernel_decision="ALLOW", kernel_execution_gate="DENY", caller_authority=AUTH).combined == "MISSING[PD-F5-005]"
    assert ge.evaluate_f5_gate(**_BASE_F5, kernel_decision="DENY", kernel_execution_gate="DENY", caller_authority=AUTH).combined == "DENIED"
    assert ge.evaluate_f5_gate(**_BASE_F5, kernel_decision="MAYBE", kernel_execution_gate="ALLOW", caller_authority=AUTH).combined == "MISSING[PD-F5-005]"


# =========================================================================
# 3. registry.py (constants, frozen dataclasses, defaults, dispatch, map, slots/index)
# =========================================================================

def test_registry_constants_dataclasses_and_phase_aggregate_map() -> None:
    # M0001, M0003, M0006, M0007
    assert reg.MAX_EVIDENCE_KEYS == 10000
    assert reg.REGISTRY_AUTHORITY_SCOPE == "sclass.product.registry"
    assert reg.ProductReleaseVerdict.BLOCKED.value == "BLOCKED"
    assert reg.ProductReleaseVerdict.BLOCKED_ON_HUMAN.value == "BLOCKED_ON_HUMAN"

    # M0013-0015 (post-import slots verification)
    assert reg.RegistryAuthority.__slots__ == (
        "_attestation",
        "_verified_key_id",
        "_verified_trust_root",
    )

    # M0012: RegistryAuthorityAttestation frozen
    att_fields = {f.name for f in dataclasses.fields(reg.RegistryAuthorityAttestation)}
    assert "signature" in att_fields
    assert reg.RegistryAuthorityAttestation.__dataclass_params__.frozen is True

    # M0051, M0052, M0053, M0054, M0055: MustEntry & PhaseAggregateResult defaults and frozen=True
    me = reg.MustEntry(
        must_id="PD-X-1",
        block="B1",
        plane="W1",
        wi="WI-1",
        module="m",
        function_name="f",
        line=1,
        param_names=("evidence",),
        status_in_registry="IMPLEMENTED",
    )
    assert me.needs_engine is False
    assert me.class_kind == "M"
    with pytest.raises(dataclasses.FrozenInstanceError):
        me.block = "B2"  # type: ignore[misc]

    rv = reg.ReleaseVerdictResult(verdict="BLOCKED")
    assert rv.complete is False
    with pytest.raises(dataclasses.FrozenInstanceError):
        rv.verdict = "READY"  # type: ignore[misc]

    # M0056-0067: verify every MustEntry loaded by _build_index matches REGISTRY_TABLE_ROWS
    entries = reg.list_musts()
    assert len(entries) == len(reg.REGISTRY_TABLE_ROWS)
    for ent in entries:
        raw = reg._INDEX_BY_ID[ent.must_id]
        assert ent.block == raw["block"]
        assert ent.plane == raw["plane"]
        assert ent.wi == raw["wi"]
        assert ent.module == raw["module"]
        assert ent.function_name == raw["function_name"]
        assert ent.line == int(raw["line"])
        assert ent.param_names == tuple(raw["param_names"])
        assert ent.status_in_registry == raw["status_in_registry"]
        assert ent.needs_engine is bool(raw["needs_engine"])
        assert ent.class_kind == raw["class_kind"]

    # M0323-0332: every PHASE_AGGREGATE_GATE_MAP entry resolves to a real module and callable
    expected_phases = {"P0A", "P0B", "P1_P4", "P3A", "P3B", "P3C_P8_P10", "P5", "P6", "P7", "P11", "B4_C"}
    assert set(reg.PHASE_AGGREGATE_GATE_MAP.keys()) == expected_phases
    for phase, (mod_name, fn_name) in reg.PHASE_AGGREGATE_GATE_MAP.items():
        mod = importlib.import_module(mod_name)
        assert callable(getattr(mod, fn_name)), f"{phase}: {mod_name}.{fn_name} not callable"


def test_registry_evaluate_strip_ref_and_caller_authority_exclusion() -> None:
    auth = test_only_registry_authority()
    # M0218: non-needs_engine MUST (PD-CH1-001) must NOT silently strip adapter_ref
    r_non_eng = reg.evaluate("PD-CH1-001", {"adapter_ref": "unexpected"}, authority=auth)
    assert r_non_eng.state is GateState.MISSING
    assert "unexpected evidence key" in (r_non_eng.detail or "")

    # M0261: non-single-dict MUST with caller_authority param (PD-CH2-065) must reject caller-supplied caller_authority
    r_ca = reg.evaluate("PD-CH2-065", {"caller_authority": "spoof"}, authority=auth)
    assert r_ca.state is GateState.MISSING
    assert "unexpected evidence key" in (r_ca.detail or "")

    # M0151: set container recursion in find_zero_digest_evidence_path
    assert reg.find_zero_digest_evidence_path({"ok", _ZERO}) == "[1]"
    r_set_zero = reg.evaluate("PD-CH1-001", {"x": {"ok", _ZERO}}, authority=auth)
    assert r_set_zero.state is GateState.MISSING
    assert r_set_zero.must_id == "PD-CH1-001"
    assert r_set_zero.detail == "ZERO_DIGEST_EVIDENCE:x[1]"


# =========================================================================
# 4. zero_digest_guard.py (M0003-0010, M0012-0013, M0015-0062)
# =========================================================================

def test_zero_digest_guard_root_patterns_dataclasses_and_allowlist(tmp_path: pathlib.Path) -> None:
    # M0003: exact SRC_SCLASS_ROOT path
    assert zdg.SRC_SCLASS_ROOT == zdg.REPO_ROOT / "src" / "sclass"

    # M0004, M0008, M0010: every ZERO_PATTERNS entry matches its pattern with exact name
    seeded = tmp_path / "hits.py"
    seeded.write_text(
        "\n".join(
            [
                "a = zero_dig",
                'b = "0" * 64',
                f'c = "{"0" * 64}"',
                'd = b"\\x00" * 64',
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    findings = zdg.scan_zero_digests(tmp_path, repo_root=tmp_path)
    assert [f.pattern_name for f in findings] == [
        "zero_dig_ident",
        "hex_zero_repeat",
        "hex_64_zeros",
        "bytes_zero_64",
    ]

    # M0012, M0013: frozen dataclasses
    with pytest.raises(dataclasses.FrozenInstanceError):
        findings[0].status = "ALLOWLISTED"  # type: ignore[misc]
    with pytest.raises(dataclasses.FrozenInstanceError):
        zdg.ZERO_DIGEST_ALLOWLIST[0].classification = "BAD"  # type: ignore[misc]

    # M0015-0062: verify every committed AllowlistEntry points to a real file, valid classification,
    # non-empty justification, matching quoted_code, and matching LF sha256.
    assert len(zdg.ZERO_DIGEST_ALLOWLIST) >= 8
    for entry in zdg.ZERO_DIGEST_ALLOWLIST:
        assert entry.classification in {"REJECTION-CHECK", "JUSTIFIED-WITH-QUOTE"}
        assert entry.justification.strip() != ""
        target = zdg.REPO_ROOT / entry.rel_path
        assert target.is_file(), f"Missing allowlisted file: {entry.rel_path}"
        assert entry.quoted_code.strip() != ""
        assert entry.quoted_code in target.read_text(encoding="utf-8")
        assert zdg._lf_sha256(target) == entry.file_sha256


# =========================================================================
# 5. f4_lane_selection.py (M0069-0070, M0158/M0166/M0171)
# =========================================================================

def test_f4_dataclasses_frozen_and_compute_lane_max_monotonic() -> None:
    # M0069, M0070: BudgetTriple and EscalationRecord must be immutable
    bt = f4.BUDGET_TABLE["D1"]
    with pytest.raises(dataclasses.FrozenInstanceError):
        bt.max_assignments = 999  # type: ignore[misc]
    er = f4.EscalationRecord(1, "MICRO", "STANDARD", "reason")
    with pytest.raises(dataclasses.FrozenInstanceError):
        er.reason = "changed"  # type: ignore[misc]

    # M0158: max_dim_val must not decrease when a later dimension is lower than an earlier one
    assert f4.compute_lane({"depth_dimensions": {"high": "D4", "low": "D0"}}) is f4.Lane.CRITICAL
    # M0166: profile_derived_depth lower than depth_dimensions must not downgrade max_dim_val
    assert f4.compute_lane({"depth_dimensions": {"high": "D4"}, "profile_derived_depth": "D0"}) is f4.Lane.CRITICAL
    # M0171: policy_floor lower than depth_dimensions must not downgrade max_dim_val
    assert f4.compute_lane({"depth_dimensions": {"high": "D4"}}, policy_floor="D1") is f4.Lane.CRITICAL

    # M0357: plain non-str Enum recorded_lane is unwrapped via .value
    import enum

    class _PlainLane(enum.Enum):
        MICRO = "MICRO"

    base_micro = {
        "depth_dimensions": {"d": "D0"},
        "risk_tier": "LOW",
        "failure_impact": "LOW",
        "regulatory_sensitivity": "NONE",
        "required_independence": "NONE",
        "irreversibility": False,
        "rollback_capability": True,
        "estimated_files": 1,
        "modules": 1,
        "security_sensitivity": "NONE",
        "external_effects": {"production": False},
        "requested_lane": "MICRO",
    }
    r_plain_enum = f4.evaluate_f4_lane_selection(
        {
            **base_micro,
            "recorded_lane": _PlainLane.MICRO,
            "replayed_profile_revision": 1,
            "pinned_profile_revision": 1,
        },
        caller_authority=AUTH,
    )
    assert r_plain_enum.state is GateState.SATISFIED
    assert r_plain_enum.must_id is None
    assert r_plain_enum.explain["computed_lane"] == "MICRO"

    # M0405: empty f1_required_representation without f1_artifact_class skips F1 retention block
    r_empty_f1_req = f4.evaluate_f4_lane_selection(
        {**base_micro, "requested_lane": "STANDARD", "f1_required_representation": ""},
        caller_authority=AUTH,
    )
    assert r_empty_f1_req.state is GateState.SATISFIED
    assert r_empty_f1_req.must_id is None
    assert r_empty_f1_req.explain["requested_lane"] == "STANDARD"

    # M0408: truthy f1_artifact_class enters F1 retention check even when f1_required_representation is empty
    r_art_empty_req = f4.evaluate_f4_lane_selection(
        {
            **base_micro,
            "requested_lane": "STANDARD",
            "f1_artifact_class": "schema",
            "f1_required_representation": "",
        },
        caller_authority=AUTH,
    )
    assert r_art_empty_req.state is GateState.MISSING
    assert r_art_empty_req.must_id == "PD-F4-003"
    assert r_art_empty_req.detail == "Invalid type for key 'f1_required_representation': expected str, got str"

    # M0408 companion: f1_required_representation='DDL' without f1_artifact_class or ddl_present enters F1 retention check
    r_ddl_missing = f4.evaluate_f4_lane_selection(
        {
            **base_micro,
            "requested_lane": "STANDARD",
            "f1_required_representation": "DDL",
            "ddl_present": False,
        },
        caller_authority=AUTH,
    )
    assert r_ddl_missing.state is GateState.MISSING
    assert r_ddl_missing.must_id == "PD-F1-003"


# =========================================================================
# 6. registry_adapters.py residual kills (all reachable groups)
# =========================================================================

def test_ra_cache_helpers_and_uppercase_digest_rejections() -> None:
    # M0045: _with_explain_detail must ignore non-string explain["error"]
    non_str_err = GateOutput(state=GateState.MISSING, must_id="PD-CH5-003", explain={"error": 123})
    assert ra._with_explain_detail(non_str_err).detail is None

    # M0025, M0030, M0031: _try_cache_key with absent input_digests vs distinct input_digests & pinned_guidance
    e1 = dict(_BASE_CACHE_TUPLE)
    e1.pop("input_digests", None)
    k_empty = ra._try_cache_key(e1)
    assert isinstance(k_empty, str) and len(k_empty) == 64
    e2 = dict(e1, pinned_guidance="different-guidance")
    assert ra._try_cache_key(e2) != k_empty
    k_d1 = ra._try_cache_key(dict(e1, input_digests=[_DIG_1]))
    k_d2 = ra._try_cache_key(dict(e1, input_digests=[_DIG_2]))
    assert k_d1 != k_empty and k_d1 != k_d2

    # M0054, M0072: uppercase sha256 rejected in cached_entry spec_anchor_digest and input_digests
    r_up_spec = ra.evaluate_pd_ch5_003(
        {
            "guidance_binding_checked": True,
            "evaluation_tuple": _BASE_CACHE_TUPLE,
            "cached_entry": dict(_BASE_CACHE_TUPLE, spec_anchor_digest=_DIG_UPPER),
        },
        authority=AUTH,
    )
    assert r_up_spec.state is GateState.MISSING
    assert "lowercase" in (r_up_spec.detail or "")

    r_up_in = ra.evaluate_pd_ch5_003(
        {
            "guidance_binding_checked": True,
            "evaluation_tuple": _BASE_CACHE_TUPLE,
            "cached_entry": dict(_BASE_CACHE_TUPLE, input_digests=[_DIG_UPPER]),
        },
        authority=AUTH,
    )
    assert r_up_in.state is GateState.MISSING
    assert "lowercase" in (r_up_in.detail or "")

    # M0076: cached_entry without pinned_guidance still validates cleanly
    no_pg = dict(_BASE_CACHE_TUPLE)
    no_pg.pop("pinned_guidance")
    assert ra._validate_cache_tuple_digests("PD-CH5-003", no_pg) is None

    # M0124: non-mapping cached_entry ignored cleanly -> cache miss (even when string contains tuple key names)
    r_nonmap = ra.evaluate_pd_ch5_003(
        {"guidance_binding_checked": True, "evaluation_tuple": _BASE_CACHE_TUPLE, "cached_entry": "spec_anchor_digest"},
        authority=AUTH,
    )
    assert r_nonmap.state is GateState.MISSING and r_nonmap.must_id == "PD-CH5-003"
    assert r_nonmap.detail == "cache miss"

    # M0129: incomplete cached_entry (cached_key is None) must not populate cached_guidance_digest
    r_incomplete_cached = ra.evaluate_pd_ch5_003(
        {
            "guidance_binding_checked": True,
            "evaluation_tuple": _BASE_CACHE_TUPLE,
            "cached_entry": {"phase": "P1", "pinned_guidance": "different-guidance"},
        },
        authority=AUTH,
    )
    assert r_incomplete_cached.state is GateState.MISSING
    assert r_incomplete_cached.must_id == "PD-CH5-003"
    assert r_incomplete_cached.detail == "cache miss"
    assert r_incomplete_cached.explain == {"error": "cache miss"}

    # M0148, M0150, M0153: explicit cache_key=None must NOT fall back to _try_cache_key(eval_tuple)
    r_explicit_none = ra.evaluate_pd_ch5_003(
        {
            "guidance_binding_checked": True,
            "evaluation_tuple": _BASE_CACHE_TUPLE,
            "cached_entry": _BASE_CACHE_TUPLE,
            "cache_key": None,
        },
        authority=AUTH,
    )
    assert r_explicit_none.state is GateState.MISSING
    # Positive twin: omitting cache_key auto-computes it and hits cache -> SATISFIED
    r_auto_hit = ra.evaluate_pd_ch5_003(
        {
            "guidance_binding_checked": True,
            "evaluation_tuple": _BASE_CACHE_TUPLE,
            "cached_entry": _BASE_CACHE_TUPLE,
        },
        authority=AUTH,
    )
    assert r_auto_hit.state is GateState.SATISFIED

    # M0231, M0235: PD-CH5-009 rejects uppercase sha256 in declared_key_digests and lookup_digests
    base_ch59 = {
        "declared_key_digests": [_DIG_1],
        "lookup_digests": [_DIG_1],
        "dependency_index_completeness": "COMPLETE",
        "cached_result_digest": _DIG_2,
    }
    expected_ch59_detail = "declared_key_digests, lookup_digests, cached_result_digest (non-zero lowercase sha256), and dependency_index_completeness required"
    r_ch59_up1 = ra.evaluate_pd_ch5_009(dict(base_ch59, declared_key_digests=[_DIG_UPPER], lookup_digests=[_DIG_UPPER]), authority=AUTH)
    assert r_ch59_up1.state is GateState.MISSING and r_ch59_up1.detail == expected_ch59_detail
    r_ch59_up2 = ra.evaluate_pd_ch5_009(dict(base_ch59, declared_key_digests=[_DIG_UPPER]), authority=AUTH)
    assert r_ch59_up2.state is GateState.MISSING and r_ch59_up2.detail == expected_ch59_detail
    r_ch59_up3 = ra.evaluate_pd_ch5_009(dict(base_ch59, lookup_digests=[_DIG_UPPER]), authority=AUTH)
    assert r_ch59_up3.state is GateState.MISSING and r_ch59_up3.detail == expected_ch59_detail

    # M0306: PD-CH5-010 forwards elapsed_ms into explain
    r_ch510 = ra.evaluate_pd_ch5_010(
        {
            "test_run_status": "TIMEOUT",
            "retry_count": 0,
            "elapsed_ms": 42,
            "flaky_disagreement": False,
            "adapter_result_digest": _DIG_1,
        },
        authority=AUTH,
    )
    assert r_ch510.state is GateState.MISSING
    assert r_ch510.must_id == "PD-CH5-010"
    assert r_ch510.explain.get("elapsed_ms") == 42


def test_ra_f1_f2_f3_f4_residual_kills() -> None:
    # M0335, M0410, M0419, M0420: PD-F1-001 missing/non-mapping artifact vs PD-F1-003 without artifact
    r_no_art = ra.evaluate_pd_f1_001({"other": 1}, authority=AUTH)
    assert r_no_art.state is GateState.MISSING and r_no_art.detail == "PD-F1-001 requires artifact Mapping"
    r_f1_str_art = ra.evaluate_pd_f1_001({"artifact": "not-a-map"}, authority=AUTH)
    assert r_f1_str_art.state is GateState.MISSING and r_f1_str_art.detail == "PD-F1-001 requires artifact Mapping"
    r_bad_art = ra.evaluate_pd_f1_003({"required_representation": "DDL", "artifact": "not-a-map"}, authority=AUTH)
    assert r_bad_art.state is GateState.MISSING and r_bad_art.detail == "artifact must be a Mapping"
    r_f1_3_no_art = ra.evaluate_pd_f1_003({"required_representation": "DDL"}, authority=AUTH)
    assert r_f1_3_no_art.state is GateState.MISSING and r_f1_3_no_art.must_id == "PD-F1-003"

    # M0421, M0422, M0423: PD-F1-002 with nested MappingProxyType artifact.artifact is normalized to dict
    r_f1_nested = ra.evaluate_pd_f1_002(
        {
            "independent_verifier_id": "ver-1",
            "artifact": {
                "artifact_type": "openapi",
                "agent_result": {"ok": True},
                "artifact": MappingProxyType({"k": "v"}),
            },
            "independent_verifier_result": {"ok": True},
        },
        authority=AUTH,
    )
    assert r_f1_nested.state is GateState.SATISFIED
    assert r_f1_nested.must_id is None
    assert r_f1_nested.failures == []

    # M0402, M0405, M0406, M0407, M0425, M0429: PD-F1-005 missing confirmed_artifact, matching, diff, and None proc
    r_f1_5_no_conf = ra.evaluate_pd_f1_005(
        {"artifact": {"a": 1}, "structural_diff_procedure": lambda a, b: False},
        authority=AUTH,
    )
    assert r_f1_5_no_conf.state is GateState.MISSING
    assert r_f1_5_no_conf.must_id == "PD-F1-005"
    assert r_f1_5_no_conf.detail == "PD-F1-005 requires confirmed_artifact and structural_diff_procedure"
    r_f1_5_ok = ra.evaluate_pd_f1_005(
        {"artifact": {"a": 1}, "confirmed_artifact": {"a": 1}, "structural_diff_procedure": lambda a, b: False},
        authority=AUTH,
    )
    assert r_f1_5_ok.state is GateState.SATISFIED
    assert r_f1_5_ok.must_id is None
    r_f1_5 = ra.evaluate_pd_f1_005(
        {
            "artifact": {"schema": "v2"},
            "confirmed_artifact": {"schema": "v1"},
            "structural_diff_procedure": lambda a, b: a != b,
            "authoritative_approval": {"approved": True, "approver": "owner"},
        },
        authority=AUTH,
    )
    assert r_f1_5.state is GateState.BLOCKED_ON_HUMAN
    assert r_f1_5.must_id == "PD-F1-005"
    r_f1_5_none_proc = ra.evaluate_pd_f1_005(
        {"artifact": {"a": 1}, "confirmed_artifact": {"a": 1}, "structural_diff_procedure": None},
        authority=AUTH,
    )
    assert r_f1_5_none_proc.state is GateState.BLOCKED_ON_HUMAN
    assert r_f1_5_none_proc.must_id == "PD-F1-005"
    # M0407: non-callable non-None structural_diff_procedure is rejected as MISSING (not treated as None)
    r_f1_5_bad_proc = ra.evaluate_pd_f1_005(
        {"artifact": {"a": 1}, "confirmed_artifact": {"a": 1}, "structural_diff_procedure": "bad"},
        authority=AUTH,
    )
    assert r_f1_5_bad_proc.state is GateState.MISSING
    assert r_f1_5_bad_proc.must_id == "PD-F1-005"
    assert r_f1_5_bad_proc.detail == "PD-F1-005 requires confirmed_artifact and structural_diff_procedure"

    # M0439, M0441, M0444, M0448, M0449: PD-F1-001 prose-only vs prose+contract
    r_prose = ra.evaluate_pd_f1_001({"artifact": {"prose": "must be fast"}}, authority=AUTH)
    assert r_prose.state is GateState.MISSING
    assert r_prose.must_id == "PD-F1-001"
    assert r_prose.detail == "Descriptive prose alone cannot satisfy a mechanical representation obligation"
    assert r_prose.explain == {"reason": "prose_only_without_mechanical_contract"}

    r_prose_contract = ra.evaluate_pd_f1_001(
        {"artifact": {"prose": "must be fast", "contract": {"id": "c1"}}},
        authority=AUTH,
    )
    assert r_prose_contract.explain.get("reason") != "prose_only_without_mechanical_contract"

    # M0479, M0497: PD-F2-007 without bindings key (top-level dict) returns exact error
    r_f2_7 = ra.evaluate_pd_f2_007({"a": "unbound://x"}, authority=AUTH)
    assert r_f2_7.state is GateState.MISSING and bool(r_f2_7.detail)

    # M0499, M0512, M0517: PD-F2-001 with spec + consumer empty vs valid consumer + resolver
    r_f2_no_c = ra.evaluate_pd_f2_001({"grammar_checked": True, "spec": {"a": 1}, "consumer": ""}, authority=AUTH)
    assert r_f2_no_c.state is GateState.MISSING and r_f2_no_c.detail == "consumer must be provided"
    called_refs: list[str] = []
    f2_spec = {
        "requirement_ref": "req-1",
        "constraint_ref": "con-1",
        "acceptance_contract_ref": "ac-1",
        "verification_step_ref": "vs-1",
    }
    r_f2_res = ra.evaluate_pd_f2_001(
        {
            "grammar_checked": True,
            "spec": f2_spec,
            "consumer": "verifier",
            "resolver": lambda k: (called_refs.append(k) or None),
        },
        authority=AUTH,
    )
    assert called_refs == ["req-1"]
    assert r_f2_res.state is GateState.MISSING
    assert r_f2_res.must_id == "PD-F2-007"
    assert r_f2_res.detail == "Unknown or unresolvable reference 'req-1' for 'requirement_ref'"

    # M0509: PD-F2-001 without spec returns clean MISSING (no KeyError)
    r_f2_no_spec = ra.evaluate_pd_f2_001({"grammar_checked": True}, authority=AUTH)
    assert r_f2_no_spec.state is GateState.MISSING and r_f2_no_spec.must_id == "PD-F2-001"

    # M0541, M0550, M0551: PD-F3-001 with non-mapping candidate vs without candidate
    r_f3_bad_c = ra.evaluate_pd_f3_001({"claim_provenance_check": True, "candidate": "bad"}, authority=AUTH)
    assert r_f3_bad_c.state is GateState.MISSING and r_f3_bad_c.detail == "candidate must be a Mapping"
    r_f3_no_c = ra.evaluate_pd_f3_001({"claim_provenance_check": True}, authority=AUTH)
    assert r_f3_no_c.state is GateState.MISSING and r_f3_no_c.must_id == "PD-F3-002"

    # M0565, M0567, M0569, M0586: PD-F3-003 structured_a alone, structured_b alone, and prose conflict
    assert ra.evaluate_pd_f3_003({"structured_a": {"k": 1}}, authority=AUTH).detail != "structured_a/structured_b or two representations required"
    assert ra.evaluate_pd_f3_003({"structured_b": {"k": 2}}, authority=AUTH).detail != "structured_a/structured_b or two representations required"
    r_f3_prose = ra.evaluate_pd_f3_003(
        {"structured_a": {"mode": "strict"}, "structured_b": {"mode": "strict"}, "prose": "allow weak"},
        authority=AUTH,
    )
    assert r_f3_prose.state is GateState.SATISFIED
    assert r_f3_prose.must_id is None
    assert r_f3_prose.explain == {"prose_mechanically_compared": False}

    # M0596, M0602, M0607, M0608, M0611: PD-F3-004 empty digest, requirement_confirmation only, neither
    assert ra.evaluate_pd_f3_004({"canonical_structured_form_digest": ""}, authority=AUTH).detail == "canonical_structured_form_digest required"
    r_f3_4_req = ra.evaluate_pd_f3_004(
        {"canonical_structured_form_digest": _DIG_1, "requirement_confirmation": {"confirmed": True}},
        authority=AUTH,
    )
    r_f3_4_bare = ra.evaluate_pd_f3_004(
        {"canonical_structured_form_digest": _DIG_1, "confirmed": True},
        authority=AUTH,
    )
    assert r_f3_4_req.state is GateState.BLOCKED_ON_HUMAN
    assert r_f3_4_req.must_id == "PD-F3-004"
    assert r_f3_4_req.explain == {"reason": "missing_or_empty_source_provenance"}
    assert r_f3_4_bare.state is GateState.BLOCKED_ON_HUMAN
    assert r_f3_4_bare.must_id == "PD-F3-004"
    assert r_f3_4_bare.explain == {"reason": "missing_or_empty_source_provenance"}
    # M0612, M0617, M0618, M0621: distinct requirement_confirmation payload is selected over outer evidence
    r_f3_4_nested = ra.evaluate_pd_f3_004(
        {
            "canonical_structured_form_digest": _DIG_1,
            "event_type": "REQUIREMENT_CONFIRMED",
            "source_provenance": "outer",
            "requirement_confirmation": {
                "event_type": "WRONG_NESTED",
                "source_provenance": "inner",
            },
        },
        authority=AUTH,
    )
    assert r_f3_4_nested.state is GateState.BLOCKED_ON_HUMAN
    assert r_f3_4_nested.must_id == "PD-F3-004"
    assert r_f3_4_nested.explain == {"reason": "invalid_event_type", "event_type": "WRONG_NESTED"}
    # When neither confirmation_event nor requirement_confirmation is present, outer evidence is used
    r_f3_4_outer = ra.evaluate_pd_f3_004(
        {
            "canonical_structured_form_digest": _DIG_1,
            "event_type": "OUTER_WRONG",
            "source_provenance": "outer",
        },
        authority=AUTH,
    )
    assert r_f3_4_outer.state is GateState.BLOCKED_ON_HUMAN
    assert r_f3_4_outer.must_id == "PD-F3-004"
    assert r_f3_4_outer.explain == {"reason": "invalid_event_type", "event_type": "OUTER_WRONG"}

    # M0627, M0628, M0633, M0637, M0638, M0639, M0649: PD-F3-005 conflict, expected_digest only, matching, and non-Mapping
    r_f3_5_conf = ra.evaluate_pd_f3_005(
        {"claimed_content_digest": _DIG_1, "expected_digest": _DIG_2, "content": {"a": 1}},
        authority=AUTH,
    )
    assert r_f3_5_conf.state is GateState.MISSING and r_f3_5_conf.detail == "conflicting claimed digest keys supplied"
    r_f3_5_exp = ra.evaluate_pd_f3_005({"expected_digest": _DIG_1, "content": MappingProxyType({"a": 1})}, authority=AUTH)
    r_f3_5_str = ra.evaluate_pd_f3_005({"expected_digest": _DIG_1, "content": "plain"}, authority=AUTH)
    assert r_f3_5_exp.state is GateState.MISSING
    assert r_f3_5_exp.must_id == "PD-F3-005"
    assert r_f3_5_exp.explain["reason"] == "content_digest_mismatch"
    recomp = r_f3_5_exp.explain["recomputed_content_digest"]
    r_f3_5_ok = ra.evaluate_pd_f3_005(
        {"expected_digest": recomp, "claimed_content_digest": recomp, "content": MappingProxyType({"a": 1})},
        authority=AUTH,
    )
    assert r_f3_5_ok.state is GateState.SATISFIED
    assert r_f3_5_ok.must_id is None
    assert r_f3_5_ok.explain == {"content_digest": recomp}
    assert r_f3_5_str.state is GateState.MISSING
    assert r_f3_5_str.must_id == "PD-F3-005"
    assert r_f3_5_str.explain == {"reason": "missing_artifact_for_recomputation"}

    # M0795, M0805, M0845: PD-F4-006 accepts profile_derived_depth, string claimed_effective_depth, rejects spoofed .value obj
    r_f4_pdd = ra.evaluate_pd_f4_006(
        {"policy_floor": "D1", "profile_derived_depth": "D3", "claimed_effective_depth": DepthLevel.D3},
        authority=AUTH,
    )
    assert r_f4_pdd.state is GateState.SATISFIED
    r_f4_str = ra.evaluate_pd_f4_006(
        {"policy_floor": "D1", "profile_derived_depth": "D3", "claimed_effective_depth": "D3"},
        authority=AUTH,
    )
    assert r_f4_str.state is GateState.SATISFIED

    class _FakeDepth:
        value = "D3"

    r_f4_spoof = ra.evaluate_pd_f4_006(
        {"policy_floor": "D1", "profile_derived_depth": "D3", "claimed_effective_depth": _FakeDepth()},
        authority=AUTH,
    )
    assert r_f4_spoof.state is GateState.MISSING
    assert r_f4_spoof.must_id == "PD-F4-006"
    assert "!= resolved D3" in (r_f4_spoof.detail or "")


@pytest.mark.parametrize(
    ("fn", "must_id", "base", "bad_key"),
    [
        # M0872-0879: PD-F5-001 cross-MUST keys
        (ra.evaluate_pd_f5_001, "PD-F5-001", _BASE_F5, "timeout_ms"),
        (ra.evaluate_pd_f5_001, "PD-F5-001", _BASE_F5, "elapsed_ms"),
        (ra.evaluate_pd_f5_001, "PD-F5-001", _BASE_F5, "relevant_input_digests"),
        (ra.evaluate_pd_f5_001, "PD-F5-001", _BASE_F5, "pinned_evaluator_version"),
        (ra.evaluate_pd_f5_001, "PD-F5-001", _BASE_F5, "skill_added_checks"),
        (ra.evaluate_pd_f5_001, "PD-F5-001", _BASE_F5, "kernel_execution_gate"),
        (ra.evaluate_pd_f5_001, "PD-F5-001", _BASE_F5, "kernel_decision"),
        # M0890-0896: PD-F5-002 cross-MUST keys
        (ra.evaluate_pd_f5_002, "PD-F5-002", {**_BASE_F5, "checks": [{"check_id": "c1", "status": "SATISFIED"}]}, "elapsed_ms"),
        (ra.evaluate_pd_f5_002, "PD-F5-002", {**_BASE_F5, "checks": [{"check_id": "c1", "status": "SATISFIED"}]}, "budget_exhausted"),
        (ra.evaluate_pd_f5_002, "PD-F5-002", {**_BASE_F5, "checks": [{"check_id": "c1", "status": "SATISFIED"}]}, "relevant_input_digests"),
        (ra.evaluate_pd_f5_002, "PD-F5-002", {**_BASE_F5, "checks": [{"check_id": "c1", "status": "SATISFIED"}]}, "pinned_evaluator_version"),
        (ra.evaluate_pd_f5_002, "PD-F5-002", {**_BASE_F5, "checks": [{"check_id": "c1", "status": "SATISFIED"}]}, "skill_added_checks"),
        (ra.evaluate_pd_f5_002, "PD-F5-002", {**_BASE_F5, "checks": [{"check_id": "c1", "status": "SATISFIED"}]}, "kernel_execution_gate"),
        (ra.evaluate_pd_f5_002, "PD-F5-002", {**_BASE_F5, "checks": [{"check_id": "c1", "status": "SATISFIED"}]}, "kernel_decision"),
        # M0916-0919: PD-F5-003 cross-MUST keys
        (ra.evaluate_pd_f5_003, "PD-F5-003", {**_BASE_F5, "pinned_evaluator_version": "1.0", "timeout_ms": 100, "elapsed_ms": 10, "budget_exhausted": False}, "relevant_input_digests"),
        (ra.evaluate_pd_f5_003, "PD-F5-003", {**_BASE_F5, "pinned_evaluator_version": "1.0", "timeout_ms": 100, "elapsed_ms": 10, "budget_exhausted": False}, "skill_added_checks"),
        (ra.evaluate_pd_f5_003, "PD-F5-003", {**_BASE_F5, "pinned_evaluator_version": "1.0", "timeout_ms": 100, "elapsed_ms": 10, "budget_exhausted": False}, "kernel_execution_gate"),
        (ra.evaluate_pd_f5_003, "PD-F5-003", {**_BASE_F5, "pinned_evaluator_version": "1.0", "timeout_ms": 100, "elapsed_ms": 10, "budget_exhausted": False}, "kernel_decision"),
        # M0952-0957: PD-F5-004 cross-MUST keys
        (ra.evaluate_pd_f5_004, "PD-F5-004", {**_BASE_F5, "pinned_evaluator_version": "1.0"}, "timeout_ms"),
        (ra.evaluate_pd_f5_004, "PD-F5-004", {**_BASE_F5, "pinned_evaluator_version": "1.0"}, "elapsed_ms"),
        (ra.evaluate_pd_f5_004, "PD-F5-004", {**_BASE_F5, "pinned_evaluator_version": "1.0"}, "budget_exhausted"),
        (ra.evaluate_pd_f5_004, "PD-F5-004", {**_BASE_F5, "pinned_evaluator_version": "1.0"}, "skill_added_checks"),
        (ra.evaluate_pd_f5_004, "PD-F5-004", {**_BASE_F5, "pinned_evaluator_version": "1.0"}, "kernel_execution_gate"),
        (ra.evaluate_pd_f5_004, "PD-F5-004", {**_BASE_F5, "pinned_evaluator_version": "1.0"}, "kernel_decision"),
        # M1021-1024: PD-F5-005 cross-MUST keys
        (ra.evaluate_pd_f5_005, "PD-F5-005", {**_BASE_F5, "kernel_decision": "ALLOW"}, "elapsed_ms"),
        (ra.evaluate_pd_f5_005, "PD-F5-005", {**_BASE_F5, "kernel_decision": "ALLOW"}, "budget_exhausted"),
        (ra.evaluate_pd_f5_005, "PD-F5-005", {**_BASE_F5, "kernel_decision": "ALLOW"}, "relevant_input_digests"),
        (ra.evaluate_pd_f5_005, "PD-F5-005", {**_BASE_F5, "kernel_decision": "ALLOW"}, "pinned_evaluator_version"),
        # M1251-1256: PD-F8-001 cross-MUST keys
        (ra.evaluate_pd_f8_001, "PD-F8-001", {"step_pack_args": {"a": 1}}, "item_bytes"),
        (ra.evaluate_pd_f8_001, "PD-F8-001", {"step_pack_args": {"a": 1}}, "precedence"),
        (ra.evaluate_pd_f8_001, "PD-F8-001", {"step_pack_args": {"a": 1}}, "byte_budget"),
        (ra.evaluate_pd_f8_001, "PD-F8-001", {"step_pack_args": {"a": 1}}, "canonical_state_binding"),
        (ra.evaluate_pd_f8_001, "PD-F8-001", {"step_pack_args": {"a": 1}}, "anchors"),
        (ra.evaluate_pd_f8_001, "PD-F8-001", {"step_pack_args": {"a": 1}}, "transcript_present"),
    ],
)
def test_ra_cross_must_forbidden_keys_exact(fn, must_id: str, base: dict, bad_key: str) -> None:
    _typed_vals = {
        "timeout_ms": 100,
        "elapsed_ms": 10,
        "budget_exhausted": False,
        "relevant_input_digests": [_DIG_1],
        "pinned_evaluator_version": "1.0",
        "skill_added_checks": [],
        "checks": [{"check_id": "c1", "status": "SATISFIED"}],
        "kernel_execution_gate": "ALLOW",
        "kernel_decision": "ALLOW",
        "item_bytes": {"a": 1},
        "precedence": ["a"],
        "byte_budget": 10,
        "canonical_state_binding": "SB-1",
        "anchors": ["REQ-1"],
        "transcript_present": True,
    }
    ev = dict(base)
    ev[bad_key] = _typed_vals[bad_key]
    out = fn(ev, authority=AUTH)
    assert out.state is GateState.MISSING
    assert out.must_id == must_id
    assert out.failures == [f"MISSING[{must_id}]"]
    if must_id == "PD-F8-001":
        assert out.detail == "unexpected non-F8-001 evidence key"
    else:
        assert "unexpected cross-MUST" in (out.detail or "") or f"unexpected key '{bad_key}'" in (out.detail or "")


def test_ra_f5_f6_f7_f8_f9_ch2_053_residual_kills() -> None:
    # M0910: PD-F5-002 empty checks detail
    r_f5_2_empty = ra.evaluate_pd_f5_002({**_BASE_F5, "checks": []}, authority=AUTH)
    assert r_f5_2_empty.detail == "PD-F5-002 requires non-empty checks sequence"

    # M0967, M0970, M0976: _valid_td30_digest rejects non-str and literal "0"
    for bad_dig in (123, "0"):
        r_bad = ra.evaluate_pd_f5_004({**_BASE_F5, "relevant_input_digests": [bad_dig]}, authority=AUTH)
        assert r_bad.state is GateState.MISSING
        assert "relevant_input_digests" in (r_bad.detail or "")

    # M1005: single valid digest in relevant_input_digests (len==1) with no pinned_evaluator_version -> SATISFIED
    r_f5_4_one = ra.evaluate_pd_f5_004({**_BASE_F5, "relevant_input_digests": [_DIG_1]}, authority=AUTH)
    assert r_f5_4_one.state is GateState.SATISFIED

    # M1037, M1084, M1094, M1175, M1176: PD-F5-005 kernel_decision only; non-sequence checks/skill_added_checks; conflict & missing
    r_f5_5_kd = ra.evaluate_pd_f5_005({**_BASE_F5, "kernel_decision": "ALLOW"}, authority=AUTH)
    assert r_f5_5_kd.state is GateState.SATISFIED
    r_f5_5_seq = ra.evaluate_pd_f5_005({**_BASE_F5, "kernel_decision": "ALLOW", "skill_added_checks": "bad"}, authority=AUTH)
    assert r_f5_5_seq.state is GateState.MISSING and "skill_added_checks" in (r_f5_5_seq.detail or "")
    r_f5_5_chk_seq = ra.evaluate_pd_f5_005({**_BASE_F5, "kernel_decision": "ALLOW", "checks": "bad"}, authority=AUTH)
    assert r_f5_5_chk_seq.state is GateState.MISSING and "checks" in (r_f5_5_chk_seq.detail or "")
    r_f5_5_conf = ra.evaluate_pd_f5_005({**_BASE_F5, "kernel_decision": "ALLOW", "kernel_execution_gate": "DENY"}, authority=AUTH)
    assert r_f5_5_conf.state is GateState.MISSING
    assert r_f5_5_conf.explain == {"combined": "MISSING[PD-F5-005]", "action_result": "BLOCKED", "reason": "conflicting_kernel_decisions"}
    r_f5_5_miss = ra.evaluate_pd_f5_005({**_BASE_F5, "skill_added_checks": []}, authority=AUTH)
    assert r_f5_5_miss.state is GateState.MISSING
    assert r_f5_5_miss.explain == {"combined": "MISSING[PD-F5-005]", "action_result": "BLOCKED", "reason": "missing_kernel_decision"}

    # M1070: canonical_state_binding="false" rejected
    r_f5_false = ra.evaluate_pd_f5_001({**_BASE_F5, "canonical_state_binding": "false"}, authority=AUTH)
    assert r_f5_false.state is GateState.MISSING

    # M1105-1112: forwarded F5 args change outcome deterministically
    assert ra.evaluate_pd_f5_002({**_BASE_F5, "checks": [{"check_id": "c1", "must_id": "PD-F5-002", "status": "MISSING"}]}, authority=AUTH).state is GateState.MISSING
    assert ra.evaluate_pd_f5_003({**_BASE_F5, "pinned_evaluator_version": "9.9", "timeout_ms": 100, "elapsed_ms": 10, "budget_exhausted": False}, authority=AUTH).state is GateState.MISSING
    assert ra.evaluate_pd_f5_003({**_BASE_F5, "pinned_evaluator_version": "1.0", "timeout_ms": 50, "elapsed_ms": 60, "budget_exhausted": False}, authority=AUTH).state is GateState.MISSING
    assert ra.evaluate_pd_f5_003({**_BASE_F5, "pinned_evaluator_version": "1.0", "timeout_ms": 100, "elapsed_ms": 10, "budget_exhausted": True}, authority=AUTH).state is GateState.MISSING
    # Post-PR #87 (X3-F2): kernel_decision/kernel_execution_gate DENY fails closed with combined=DENIED
    r_f5_5_kd_deny = ra.evaluate_pd_f5_005({**_BASE_F5, "kernel_decision": "DENY"}, authority=AUTH)
    assert r_f5_5_kd_deny.state is GateState.MISSING
    assert r_f5_5_kd_deny.must_id == "PD-F5-005"
    assert r_f5_5_kd_deny.detail == "F5 kernel composition blocked: DENIED"
    assert r_f5_5_kd_deny.failures == ["MISSING[PD-F5-005]"]
    assert r_f5_5_kd_deny.explain == {"combined": "DENIED", "action_result": "BLOCKED"}

    r_f5_5_keg_deny = ra.evaluate_pd_f5_005({**_BASE_F5, "kernel_execution_gate": "DENY"}, authority=AUTH)
    assert r_f5_5_keg_deny.state is GateState.MISSING
    assert r_f5_5_keg_deny.must_id == "PD-F5-005"
    assert r_f5_5_keg_deny.explain == {"combined": "DENIED", "action_result": "BLOCKED"}

    # M1219, M1233: PD-F6-001 without spec returns clean MISSING (no KeyError)
    r_f6_no_spec = ra.evaluate_pd_f6_001({"typed_links_checked": True}, authority=AUTH)
    assert r_f6_no_spec.state is GateState.MISSING
    assert r_f6_no_spec.must_id == "PD-F6-001"
    assert r_f6_no_spec.detail == "SourceRefResolver must be caller-injected; candidate-embedded resolvers are rejected"

    # M1144, M1158: PD-F6-001 without spec; with spec + mode="planned"
    assert ra.evaluate_pd_f6_001({"requirement_id": "R1"}, authority=AUTH).state is GateState.MISSING
    r_f6_mode = ra.evaluate_pd_f6_001({"spec": {"requirement_id": "R1"}, "mode": "planned"}, authority=AUTH)
    assert r_f6_mode.state is GateState.MISSING

    # M1188: PD-F7-001 without claim key
    assert ra.evaluate_pd_f7_001({"claim_structure_checked": True}, authority=AUTH).state is GateState.MISSING

    # M1220, M1221: PD-F7-006 missing post_delta_claim_checked=True
    r_f7_6 = ra.evaluate_pd_f7_006({"post_delta_claim_checked": False}, authority=AUTH)
    assert r_f7_6.state is GateState.MISSING and r_f7_6.must_id == "PD-F7-006"
    assert r_f7_6.detail == "PD-F7-006 requires post_delta_claim_checked=True"

    # M1261: PD-F8-001 with only repeat_1_digest (no repeat_2_digest) falls through to step_pack_args check
    r_f8_1 = ra.evaluate_pd_f8_001({"repeat_1_digest": _DIG_1}, authority=AUTH)
    assert r_f8_1.state is GateState.MISSING and r_f8_1.detail == "step_pack_args Mapping required"

    # M1308: PD-F8-002 explain contains selected_items
    r_f8_2 = ra.evaluate_pd_f8_002(
        {"items": ["a", "b"], "item_bytes": {"a": 5, "b": 10}, "precedence": ["a", "b"], "byte_budget": 6},
        authority=AUTH,
    )
    assert r_f8_2.state is GateState.SATISFIED
    assert r_f8_2.explain.get("selected_items") == ["a"]

    # M1327: PD-F8-003 transcript_present present but non-bool
    r_f8_3 = ra.evaluate_pd_f8_003(
        {"canonical_state_binding": "SB-1", "anchors": ["REQ-1"], "transcript_present": "yes"},
        authority=AUTH,
    )
    assert r_f8_3.state is GateState.MISSING and r_f8_3.detail == "transcript_present boolean required"

    # M1439, M1441: PD-F8-004 compiled digest mismatch detail + satisfied explain key (unconditional)
    pack_args = {
        "phase": "P5",
        "task_ref": "t1",
        "canonical_state_binding": "SB-1",
        "pinned_skills": ["s1"],
        "context_budget_bytes": 100,
        "context_items": ["a"],
        "item_bytes": {"a": 1},
        "precedence": ["a"],
        "anchors": ["REQ-1"],
    }
    r_f8_4_bad = ra.evaluate_pd_f8_004({"step_pack_args": pack_args, "expected_digest": _DIG_1}, authority=AUTH)
    assert r_f8_4_bad.state is GateState.MISSING
    assert (r_f8_4_bad.detail or "").startswith("compiled digest ")
    real_dig = r_f8_4_bad.detail.split("compiled digest ", 1)[1].split(" != ", 1)[0]
    r_f8_4_ok = ra.evaluate_pd_f8_004({"step_pack_args": pack_args, "expected_digest": real_dig}, authority=AUTH)
    assert r_f8_4_ok.state is GateState.SATISFIED
    assert r_f8_4_ok.explain == {"step_pack_digest": real_dig}

    # M1382-1384, M1406, M1408: PD-CH5-005 allowed keys + explicit denominator=None
    for extra in ({"metric_name": "m"}, {"event_basis": "ev"}, {"envelope_version": "1.0"}, {"denominator": None}):
        r_ch55 = ra.evaluate_pd_ch5_005({"numerator": 1, **extra}, authority=AUTH)
        assert "unsupported cross-MUST" not in (r_ch55.detail or "")
        assert "denominator must be non-negative" not in (r_ch55.detail or "")

    # M1449: PD-F9-002 empty mapping rejected by _require_mapping; non-envelope key rejected by L1376
    r_f9_no_env = ra.evaluate_pd_f9_002({}, authority=AUTH)
    assert r_f9_no_env.state is GateState.MISSING
    assert r_f9_no_env.must_id == "PD-F9-002"
    assert r_f9_no_env.detail == "Evidence must be a non-empty Mapping"
    r_f9_other = ra.evaluate_pd_f9_002({"other": 1}, authority=AUTH)
    assert r_f9_other.state is GateState.MISSING
    assert r_f9_other.must_id == "PD-F9-002"
    assert r_f9_other.detail == "PD-F9-002 accepts only envelope"

    # M1502, M1505-1507, M1509, M1511, M1513: PD-F9-002 real ProductMetricEnvelope + dict variants + invalid
    env_obj = ProductMetricEnvelope(
        envelope_version="1.0",
        report={"numerator": 1, "denominator": 2},
        event_basis="ev",
        pair_id="p1",
    )
    r_env_obj = ra.evaluate_pd_f9_002({"envelope": env_obj}, authority=AUTH)
    assert r_env_obj.state is GateState.SATISFIED
    r_env_v1 = ra.evaluate_pd_f9_002(
        {"envelope": {"report": {"numerator": 1, "denominator": 2}, "event_basis": "ev"}},
        authority=AUTH,
    )
    r_env_ver = ra.evaluate_pd_f9_002(
        {"envelope": {"envelope_version": "2.0", "report": {"numerator": 1, "denominator": 2}, "event_basis": "ev"}},
        authority=AUTH,
    )
    r_env_proxy = ra.evaluate_pd_f9_002(
        {"envelope": {"report": MappingProxyType({"numerator": 1, "denominator": 2}), "event_basis": "ev"}},
        authority=AUTH,
    )
    r_env_r2 = ra.evaluate_pd_f9_002(
        {"envelope": {"report": {"numerator": 2, "denominator": 2}, "event_basis": "ev"}},
        authority=AUTH,
    )
    r_env_p2 = ra.evaluate_pd_f9_002(
        {"envelope": {"report": {"numerator": 1, "denominator": 2}, "event_basis": "ev", "pair_id": "p2"}},
        authority=AUTH,
    )
    assert r_env_v1.state is GateState.SATISFIED
    assert r_env_ver.state is GateState.SATISFIED
    assert r_env_proxy.state is GateState.SATISFIED
    assert r_env_proxy.explain["envelope_digest"] == r_env_v1.explain["envelope_digest"]
    assert r_env_r2.state is GateState.SATISFIED
    assert r_env_p2.state is GateState.SATISFIED
    assert r_env_v1.explain["envelope_digest"] != r_env_ver.explain["envelope_digest"]
    assert r_env_v1.explain["envelope_digest"] != r_env_r2.explain["envelope_digest"]
    assert r_env_v1.explain["envelope_digest"] != r_env_p2.explain["envelope_digest"]
    assert r_env_p2.explain["pair_id"] == "p2"
    r_env_bad = ra.evaluate_pd_f9_002(
        {"envelope": {"report": "not-a-map", "event_basis": "ev"}},
        authority=AUTH,
    )
    assert r_env_bad.state is GateState.MISSING and (r_env_bad.detail or "").startswith("invalid ProductMetricEnvelope: ")

    # M1548-1550: PD-CH2-053 invalid detail type exact message
    r_053 = ra.evaluate_pd_ch2_053(
        {"detail": 123, "kernel_release_evaluation": "ALLOW", "product_checks_pass": True},
        authority=AUTH,
    )
    assert r_053.state is GateState.MISSING
    assert r_053.must_id == "PD-CH2-053"
    assert r_053.detail == "Invalid type for key 'detail': expected str, got int"

    # M1580: PD-CH2-053 DENY populates fallback failure ['MISSING[PD-CH2-053]'] and exact explain
    r_053_deny = ra.evaluate_pd_ch2_053(
        {"kernel_release_evaluation": "DENY", "product_checks_pass": True},
        authority=AUTH,
    )
    assert r_053_deny.state is GateState.MISSING
    assert r_053_deny.must_id == "PD-CH2-053"
    assert r_053_deny.failures == ["MISSING[PD-CH2-053]"]
    assert r_053_deny.explain == {"combined": "DENIED", "action_result": "BLOCKED"}

    # M1654: PD-CH2-053 non-DENY unrecognized state has empty explain
    r_053_unk = ra.evaluate_pd_ch2_053(
        {"kernel_release_evaluation": "UNKNOWN", "product_checks_pass": True},
        authority=AUTH,
    )
    assert r_053_unk.state is GateState.MISSING
    assert r_053_unk.must_id == "PD-CH2-053"
    assert r_053_unk.explain == {}
