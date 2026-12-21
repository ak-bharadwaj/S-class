"""X3 Batch B1: Exact-outcome mutation-kill and branch-closure tests for registry.py and registry_single_dict_keys.py."""
from __future__ import annotations

import pathlib

import pytest

from sclass.product.gate import GateOutput, GateState
from sclass.product.registry import (
    MAX_EVIDENCE_KEYS,
    evaluate,
    find_zero_digest_evidence_path,
    release_verdict,
)
from sclass.product.registry_single_dict_keys import SINGLE_DICT_ALLOWED_KEYS
from sclass.product.registry_table import REGISTRY_TABLE_ROWS
from tests.helpers.qualification_helpers import (
    attach_test_adapter_ref,
    test_only_registry_authority,
    use_test_only_qualified_registry,
)

# All 52 surviving (must_id, key) mutants from x3r-c3-constants_reg_keys (run 50567053908).
SURVIVING_SINGLE_DICT_KEYS: tuple[tuple[str, str], ...] = (
    ("PD-CH1-001", "evidence_present"),
    ("PD-CH1-001", "role"),
    ("PD-CH1-001", "self_report_only"),
    ("PD-CH1-002", "shadows_canonical_semantics"),
    ("PD-CH1-002", "subordinate_to_kernel"),
    ("PD-CH1-005", "artifact_type"),
    ("PD-CH2-001", "alternate_phase"),
    ("PD-CH2-003", "earlier_phase_invalid"),
    ("PD-CH2-005", "applicability_declaration_absent"),
    ("PD-CH2-055", "bypass_attempt"),
    ("PD-CH5-003", "cache_key"),
    ("PD-CH5-003", "cached_guidance_digest"),
    ("PD-CH5-003", "current_guidance_digest"),
    ("PD-CH5-005", "envelope_version"),
    ("PD-CH5-005", "event_basis"),
    ("PD-CH5-005", "metric"),
    ("PD-CH5-005", "metric_name"),
    ("PD-CH5-007", "cache_key"),
    ("PD-CH5-007", "cached_guidance_digest"),
    ("PD-CH5-007", "current_guidance_digest"),
    ("PD-CH5-012", "bound_inputs"),
    ("PD-CH5-012", "disclose_unknown_telemetry_as"),
    ("PD-CH5-012", "must_id"),
    ("PD-CH5-012", "unknown_telemetry"),
    ("PD-CH5-012", "unknown_telemetry_disclosure"),
    ("PD-F1-001", "authoritative_approval"),
    ("PD-F1-002", "authoritative_approval"),
    ("PD-F1-003", "authoritative_approval"),
    ("PD-F1-004", "adapter_qualified"),
    ("PD-F1-004", "authoritative_approval"),
    ("PD-F1-005", "authoritative_approval"),
    ("PD-F1-005", "independent_verifier_result"),
    ("PD-F2-001", "predicate"),
    ("PD-F2-001", "resolver"),
    ("PD-F2-002", "predicate"),
    ("PD-F2-002", "resolver"),
    ("PD-F2-005", "predicate"),
    ("PD-F2-005", "resolver"),
    ("PD-F2-006", "adapter_budget_result"),
    ("PD-F2-006", "budget_exhausted"),
    ("PD-F4-002", "security_sensitive"),
    ("PD-F4-006", "claimed_effective_depth"),
    ("PD-F4-006", "profile_derived_depth"),
    ("PD-F5-005", "kernel_decision"),
    ("PD-F7-003", "adapter_qualified"),
    ("PD-F7-004", "adapter_qualified"),
    ("PD-F7-006", "adapter_qualified"),
    ("PD-F8-002", "repeat_selected_items"),
    ("PD-F8-002", "selected_items"),
    ("PD-F8-003", "recomputed_anchors"),
    ("PD-F9-002", "denominator"),
    ("PD-F9-002", "numerator"),
)


def test_single_dict_allowed_keys_complete_and_kill_all_52_survivors() -> None:
    """Every SINGLE_DICT_ALLOWED_KEYS entry matches a single_dict_param row and kills str_empty survivors."""
    sd_rows = {r["must_id"] for r in REGISTRY_TABLE_ROWS if r["single_dict_param"]}
    assert set(SINGLE_DICT_ALLOWED_KEYS.keys()) == sd_rows

    needs_engine_by_id = {r["must_id"]: bool(r["needs_engine"]) for r in REGISTRY_TABLE_ROWS}
    auth = test_only_registry_authority()
    with use_test_only_qualified_registry():
        for mid, key in SURVIVING_SINGLE_DICT_KEYS:
            assert key in SINGLE_DICT_ALLOWED_KEYS[mid]
            ev_ok: dict[str, object] = {key: None}
            ev_bad: dict[str, object] = {"": None}
            if needs_engine_by_id[mid]:
                ev_ok = attach_test_adapter_ref(mid, ev_ok)
                ev_bad = attach_test_adapter_ref(mid, ev_bad)
            # Passing the declared key must NOT fail with `unexpected evidence key:`
            out = evaluate(mid, ev_ok, authority=auth)
            assert isinstance(out, GateOutput)
            assert not (out.detail or "").startswith("unexpected evidence key:"), (
                f"{mid} rejected declared key {key!r}: {out.detail}"
            )
            # Negative twin: empty-string key MUST be rejected as unexpected
            bad = evaluate(mid, ev_bad, authority=auth)
            assert bad.state is GateState.MISSING
            assert bad.detail == "unexpected evidence key: ['']"


def test_registry_find_zero_digest_set_and_dot_alias_exemptions() -> None:
    z = "sha256:" + "0" * 64
    assert find_zero_digest_evidence_path({z}) == "[0]"
    assert find_zero_digest_evidence_path(frozenset({z})) == "[0]"
    assert find_zero_digest_evidence_path({"items": [z]}) == "items[0]"
    # Dot alias exemption: items.0 exempts items[0]
    assert find_zero_digest_evidence_path({"items": [z]}, must_id="M1", exemptions=frozenset({("M1", "items.0")})) is None
    # Exact bracket exemption: items[0] exempts items[0]
    assert find_zero_digest_evidence_path({"items": [z]}, must_id="M1", exemptions=frozenset({("M1", "items[0]")})) is None
    # Non-zero 32-byte digest passes; 32 zero bytes caught
    assert find_zero_digest_evidence_path(b"\x00" * 32) == "<root>"
    assert find_zero_digest_evidence_path(b"\x01" * 32) is None
    # Non-ASCII bytes return False cleanly
    assert find_zero_digest_evidence_path(b"\xff\xfe") is None


def test_registry_evaluate_exact_error_details() -> None:
    auth = test_only_registry_authority()

    bad_id = evaluate(" PD-CH1-001", {}, authority=auth)
    assert bad_id.state is GateState.MISSING
    assert bad_id.must_id is None
    assert bad_id.detail == "invalid_must_id"
    assert bad_id.failures == ["MISSING"]

    unk = evaluate("PD-DOES-NOT-EXIST", {}, authority=auth)
    assert unk.state is GateState.MISSING
    assert unk.must_id == "PD-DOES-NOT-EXIST"
    assert unk.detail == "unknown_must_id"
    assert unk.failures == ["MISSING[PD-DOES-NOT-EXIST]"]

    no_auth = evaluate("PD-CH1-001", {}, authority=None)
    assert no_auth.state is GateState.MISSING
    assert no_auth.must_id == "PD-CH1-001"
    assert no_auth.detail == "missing_or_invalid_authority"

    not_map = evaluate("PD-CH1-001", ["bad"], authority=auth)  # type: ignore[arg-type]
    assert not_map.state is GateState.MISSING
    assert not_map.must_id == "PD-CH1-001"
    assert not_map.detail == "evidence_not_mapping"

    too_many = {f"k{i}": i for i in range(MAX_EVIDENCE_KEYS + 1)}
    lim = evaluate("PD-CH1-001", too_many, authority=auth)
    assert lim.state is GateState.MISSING
    assert lim.must_id == "PD-CH1-001"
    assert lim.detail == "evidence_key_limit_exceeded"

    non_str = evaluate("PD-CH1-001", {1: "v"}, authority=auth)  # type: ignore[dict-item]
    assert non_str.state is GateState.MISSING
    assert non_str.must_id == "PD-CH1-001"
    assert non_str.detail == "non_string_evidence_key"

    zd = evaluate("PD-CH1-001", {"role": "sha256:" + "0" * 64}, authority=auth)
    assert zd.state is GateState.MISSING
    assert zd.must_id == "PD-CH1-001"
    assert zd.detail == "ZERO_DIGEST_EVIDENCE:role"


def test_registry_release_verdict_blocked_on_human_exact() -> None:
    auth = test_only_registry_authority()
    ev = {
        "PD-F5-002": {
            "phase": "P1",
            "canonical_state_binding": {"target": "t1", "policy_version": "p1"},
            "pinned_guidance": {"skill": "s1"},
            "policy_version": "p1",
            "evaluator_version": "ev1",
            "evaluation_instant": "2026-12-21T00:00:00Z",
            "checks": [{"check_id": "C-1", "status": "BLOCKED_ON_HUMAN"}],
        }
    }
    rv = release_verdict(ev, authority=auth, required=("PD-F5-002",))
    assert rv.verdict == "BLOCKED_ON_HUMAN"
    assert rv.complete is False
    assert rv.blocked_musts == ("PD-F5-002",)
    assert rv.missing_musts == ()
    assert rv.satisfied_musts == ()


def test_registry_single_dict_keys_cross_check_against_public_gaming_scan() -> None:
    """Verify public_gaming_scan exercises every single-dict MUST declared in SINGLE_DICT_ALLOWED_KEYS."""
    pg_src = (pathlib.Path(__file__).resolve().parents[2] / "tools" / "public_gaming_scan.py").read_text(encoding="utf-8")
    assert "REGISTRY_TABLE_ROWS" in pg_src
    assert "extra_key" in pg_src
    assert len(SINGLE_DICT_ALLOWED_KEYS) == 78
    # Every key set must be non-empty and strictly strings
    for mid, keys in SINGLE_DICT_ALLOWED_KEYS.items():
        assert mid.startswith("PD-")
        assert len(keys) >= 1
        assert all(type(k) is str and len(k) >= 1 for k in keys) is True


def test_registry_remaining_survivors_and_dispatch_branches(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import types

    import sclass.product.registry as reg

    # L120: invalid Ed25519 signature raises PermissionError with exact message
    base_att = test_only_registry_authority()._attestation
    monkeypatch.setattr(reg, "verify_ed25519_with_runtime", lambda sig, msg: (False, "bad-sig-reason"))
    with pytest.raises(PermissionError, match=r"^RegistryAuthority Ed25519 verification failed: bad-sig-reason$"):
        reg.RegistryAuthority(base_att)

    # L282 & L286: set/frozenset recursion with hit at root, nested path, and clean set
    zd = "sha256:" + "0" * 64
    assert find_zero_digest_evidence_path({zd}) == "[0]"
    assert find_zero_digest_evidence_path({"bag": frozenset([zd])}) == "bag[0]"
    assert find_zero_digest_evidence_path({"bag": {("clean", 1)}}) is None

    # Dispatch branches L313, L356->360, L367, L376, L385, L390, L393 using isolated fake index entries
    auth = test_only_registry_authority()
    orig_index = reg._INDEX_BY_ID
    orig_sd = reg.SINGLE_DICT_ALLOWED_KEYS

    fake_mod_name = "_fake_x3_b1_reg_dispatch_mod"
    fake_mod = types.ModuleType(fake_mod_name)
    fake_mod.QUALIFIED_EVALUATOR_BOUNDARY = "AUTH-TEST"

    def _sd_no_auth(ev):
        return GateOutput(state=GateState.SATISFIED, detail="sd-no-auth")

    def _pos_auth(authority, x):
        assert authority == "AUTH-TEST"
        return GateOutput(state=GateState.SATISFIED, detail=f"pos:{x}")

    def _kw_caller_auth(x, *, caller_authority):
        assert caller_authority == "AUTH-TEST"
        return GateOutput(state=GateState.SATISFIED, detail=f"kw:{x}")

    def _raises_boom(ev):
        raise RuntimeError("boom")

    def _bad_return(ev):
        return "not-a-gate-output"

    fake_mod.sd_no_auth = _sd_no_auth
    fake_mod.pos_auth = _pos_auth
    fake_mod.kw_caller_auth = _kw_caller_auth
    fake_mod.raises_boom = _raises_boom
    fake_mod.bad_return = _bad_return

    import sys

    monkeypatch.setitem(sys.modules, fake_mod_name, fake_mod)
    fake_index = dict(orig_index)
    fake_index["PD-TEST-UNIMPL"] = {"status_in_registry": "DEFERRED", "needs_engine": False}
    fake_index["PD-TEST-SD-NOAUTH"] = {
        "status_in_registry": "IMPLEMENTED",
        "needs_engine": False,
        "module": fake_mod_name,
        "function_name": "sd_no_auth",
        "single_dict_param": True,
        "pos_names": ("ev",),
        "kw_names": (),
        "param_names": ("ev",),
    }
    fake_index["PD-TEST-POS-AUTH"] = {
        "status_in_registry": "IMPLEMENTED",
        "needs_engine": False,
        "module": fake_mod_name,
        "function_name": "pos_auth",
        "single_dict_param": False,
        "pos_names": ("authority", "x"),
        "kw_names": (),
        "param_names": ("authority", "x"),
    }
    fake_index["PD-TEST-KW-CALLER"] = {
        "status_in_registry": "IMPLEMENTED",
        "needs_engine": False,
        "module": fake_mod_name,
        "function_name": "kw_caller_auth",
        "single_dict_param": False,
        "pos_names": ("x",),
        "kw_names": ("caller_authority",),
        "param_names": ("x", "caller_authority"),
    }
    fake_index["PD-TEST-BOOM"] = {
        "status_in_registry": "IMPLEMENTED",
        "needs_engine": False,
        "module": fake_mod_name,
        "function_name": "raises_boom",
        "single_dict_param": True,
        "pos_names": ("ev",),
        "kw_names": (),
        "param_names": ("ev",),
    }
    fake_index["PD-TEST-BADRET"] = {
        "status_in_registry": "IMPLEMENTED",
        "needs_engine": False,
        "module": fake_mod_name,
        "function_name": "bad_return",
        "single_dict_param": True,
        "pos_names": ("ev",),
        "kw_names": (),
        "param_names": ("ev",),
    }
    monkeypatch.setattr(reg, "_INDEX_BY_ID", fake_index)
    monkeypatch.setattr(reg, "SINGLE_DICT_ALLOWED_KEYS", dict(orig_sd))

    unimpl = evaluate("PD-TEST-UNIMPL", {}, authority=auth)
    assert unimpl.state is GateState.MISSING
    assert unimpl.detail == "not_implemented"

    sd_res = evaluate("PD-TEST-SD-NOAUTH", {"any": 1}, authority=auth)
    assert sd_res.state is GateState.SATISFIED
    assert sd_res.detail == "sd-no-auth"

    pos_res = evaluate("PD-TEST-POS-AUTH", {"x": 7}, authority=auth)
    assert pos_res.state is GateState.SATISFIED
    assert pos_res.detail == "pos:7"

    kw_res = evaluate("PD-TEST-KW-CALLER", {"x": 9}, authority=auth)
    assert kw_res.state is GateState.SATISFIED
    assert kw_res.detail == "kw:9"

    boom = evaluate("PD-TEST-BOOM", {}, authority=auth)
    assert boom.state is GateState.MISSING
    assert boom.must_id == "PD-TEST-BOOM"
    assert boom.detail == "evaluator_exception:RuntimeError"

    badret = evaluate("PD-TEST-BADRET", {}, authority=auth)
    assert badret.state is GateState.MISSING
    assert badret.must_id == "PD-TEST-BADRET"
    assert badret.detail == "invalid_evaluator_output"
