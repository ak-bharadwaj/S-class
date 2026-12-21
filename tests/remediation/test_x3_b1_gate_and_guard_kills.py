"""X3 Batch B1: Exact-outcome mutation-kill and branch-closure tests for gate, gate_cache, gate_evaluator, zero_digest_guard, and reference_impl/gate."""
from __future__ import annotations

import hashlib
import os
import pathlib
from types import SimpleNamespace as N

import pytest

from sclass.config.canonical import QUALIFIED_EVALUATOR_BOUNDARY
from sclass.guidance.zero_digest_guard import (
    ZERO_DIGEST_ALLOWLIST,
    scan_zero_digests,
    verify_zero_digest_guard,
)
from sclass.product import gate_evaluator as ge
from sclass.product.gate import (
    GateOutput,
    GateState,
    require_bool_field,
    require_num_field,
    require_sequence_field,
    require_str_field,
)
from sclass.product.gate_cache import GateCache, compute_gate_cache_key


# ---------------------------------------------------------------------------
# src/sclass/product/gate.py
# ---------------------------------------------------------------------------


def test_gate_output_str_eq_and_to_dict_exact() -> None:
    out_missing = GateOutput(state=GateState.MISSING, must_id=None, detail="no id")
    assert str(out_missing) == "MISSING"
    assert out_missing.to_dict() == {
        "state": "MISSING",
        "failures": [],
        "explain": {"detail": "no id"},
    }

    out_with_id = GateOutput(state=GateState.MISSING, must_id="PD-X-1", detail="bad")
    assert str(out_with_id) == "MISSING[PD-X-1]"
    assert out_with_id.to_dict() == {
        "state": "MISSING",
        "failures": ["MISSING[PD-X-1]"],
        "explain": {"detail": "bad"},
    }

    # Explicit explain['detail'] must not be overwritten
    out_keep = GateOutput(
        state=GateState.MISSING,
        must_id="PD-X-1",
        detail="outer",
        explain={"detail": "inner"},
    )
    assert out_keep.to_dict()["explain"] == {"detail": "inner"}

    # Equality: string vs GateOutput with same state/different must_id vs non-GateOutput
    sat_a = GateOutput(state=GateState.SATISFIED, must_id="A")
    sat_b = GateOutput(state=GateState.SATISFIED, must_id="B")
    assert str(sat_a) == "SATISFIED"
    assert (sat_a == sat_b) is False
    assert (sat_a == "SATISFIED") is True
    assert (sat_a == 123) is False


def test_gate_require_field_helpers_exact_messages() -> None:
    # require_bool_field
    assert require_bool_field("M1", "flag", True) is None
    assert require_bool_field("M1", "flag", False) is None
    bad_bool = require_bool_field("M1", "flag", 1)
    assert bad_bool is not None
    assert bad_bool.state is GateState.MISSING
    assert bad_bool.must_id == "M1"
    assert bad_bool.detail == "Invalid type for boolean key 'flag': expected bool, got int"

    # require_str_field
    assert require_str_field("M2", "name", "ok") is None
    for bad in (123, "", "   "):
        out = require_str_field("M2", "name", bad)
        assert out is not None
        assert out.state is GateState.MISSING
        assert out.must_id == "M2"
        assert out.detail == f"Invalid type or empty value for key 'name': expected str, got {type(bad).__name__}"

    # require_num_field (kills L89 or->and, if False, L90 early return)
    assert require_num_field("M3", "thr", 0) is None
    assert require_num_field("M3", "thr", 1.5) is None
    bad_num_bool = require_num_field("M3", "thr", True)
    assert bad_num_bool is not None
    assert bad_num_bool.state is GateState.MISSING
    assert bad_num_bool.must_id == "M3"
    assert bad_num_bool.detail == "Invalid type for numeric key 'thr': expected int/float, got bool"

    bad_num_str = require_num_field("M3", "thr", "3.14")
    assert bad_num_str is not None
    assert bad_num_str.state is GateState.MISSING
    assert bad_num_str.must_id == "M3"
    assert bad_num_str.detail == "Invalid type for numeric key 'thr': expected int/float, got str"

    # require_sequence_field
    assert require_sequence_field("M4", "items", ["a"]) is None
    assert require_sequence_field("M4", "items", [], allow_empty=True) is None
    for bad in ("abc", b"abc", {"k": "v"}, 42):
        out = require_sequence_field("M4", "items", bad)
        assert out is not None
        assert out.state is GateState.MISSING
        assert out.must_id == "M4"
        assert out.detail == f"Invalid type for sequence key 'items': expected Sequence, got {type(bad).__name__}"
    empty_out = require_sequence_field("M4", "items", [])
    assert empty_out is not None
    assert empty_out.state is GateState.MISSING
    assert empty_out.must_id == "M4"
    assert empty_out.detail == "Empty sequence not allowed for key 'items'"


# ---------------------------------------------------------------------------
# src/sclass/product/gate_cache.py
# ---------------------------------------------------------------------------


def _valid_eval_tuple() -> dict[str, object]:
    return {
        "phase": "P1",
        "canonical_state_binding": {"target": "t1", "policy_version": "v1"},
        "pinned_guidance": "sha256:" + "c" * 64,
        "policy_version": "v1",
        "evaluator_version": "e1",
        "evaluation_instant": "2026-12-21T00:00:00Z",
    }


def test_gate_cache_key_validation_and_put_auth() -> None:
    d_a = "sha256:" + "a" * 64
    d_b = "sha256:" + "b" * 64
    d_c = "sha256:" + "c" * 64

    with pytest.raises(ValueError, match="Missing required cache key fields"):
        compute_gate_cache_key("", {"policy_version": "v1"}, "t", d_a, (d_b,), d_c, "v1", "e1", "2026-12-21T00:00:00Z")
    with pytest.raises(ValueError, match="Missing required cache key fields"):
        compute_gate_cache_key("P1", {"policy_version": "v1"}, "t", d_a, (d_b,), "", "v1", "e1", "2026-12-21T00:00:00Z")
    with pytest.raises(ValueError, match="Policy version mismatch"):
        compute_gate_cache_key("P1", {"policy_version": "v2"}, "t", d_a, (d_b,), d_c, "v1", "e1", "2026-12-21T00:00:00Z")

    cache = GateCache()
    with pytest.raises(PermissionError, match="Unauthorized caller authority"):
        cache.put("k1", GateOutput(state=GateState.SATISFIED), {"x": 1}, caller_authority="forged")

    cache.put("k1", GateOutput(state=GateState.SATISFIED), {"x": 1}, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert cache._store["k1"]["replay"] == {"x": 1}


def test_gate_cache_lookup_all_outcomes_exact() -> None:
    cache = GateCache()
    tpl = _valid_eval_tuple()

    # Unauthorized
    unauth = cache.evaluate_cache_lookup("k1", tpl, caller_authority="bad")
    assert unauth.state is GateState.MISSING
    assert unauth.must_id == "PD-CH5-007"
    assert unauth.failures == ["MISSING[PD-CH5-007]"]
    assert unauth.explain == {"error": "unauthorized caller authority"}

    # Each required element missing/empty
    for elem in (
        "phase",
        "canonical_state_binding",
        "pinned_guidance",
        "policy_version",
        "evaluator_version",
        "evaluation_instant",
    ):
        bad_tpl = dict(tpl)
        bad_tpl[elem] = ""
        out = cache.evaluate_cache_lookup("k1", bad_tpl, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY)
        assert out.state is GateState.MISSING
        assert out.must_id == "PD-CH5-007"
        assert out.failures == ["MISSING[PD-CH5-007]"]
        assert out.explain == {"missing_element": elem, "error": f"cache key omits {elem}"}

    # Guidance digest mismatch
    gm = cache.evaluate_cache_lookup(
        "k1",
        tpl,
        cached_guidance_digest="g-old",
        current_guidance_digest="g-new",
        caller_authority=QUALIFIED_EVALUATOR_BOUNDARY,
    )
    assert gm.state is GateState.MISSING
    assert gm.must_id == "PD-CH5-003"
    assert gm.failures == ["MISSING[PD-CH5-003]"]
    assert gm.explain == {"error": "guidance mismatch", "cached": "g-old", "current": "g-new"}

    # Cache miss
    miss = cache.evaluate_cache_lookup(
        "absent",
        tpl,
        cached_guidance_digest="g-same",
        current_guidance_digest="g-same",
        caller_authority=QUALIFIED_EVALUATOR_BOUNDARY,
    )
    assert miss.state is GateState.MISSING
    assert miss.must_id == "PD-CH5-003"
    assert miss.failures == ["MISSING[PD-CH5-003]"]
    assert miss.explain == {"error": "cache miss"}

    # Only cached_guidance_digest provided (not both) -> must NOT falsely mismatch
    cache.put("hit", GateOutput(state=GateState.SATISFIED), {"ok": True}, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY)
    hit = cache.evaluate_cache_lookup(
        "hit",
        tpl,
        cached_guidance_digest="g-only",
        current_guidance_digest=None,
        caller_authority=QUALIFIED_EVALUATOR_BOUNDARY,
    )
    assert hit.state is GateState.SATISFIED


def test_gate_cache_blocker_invalidation_exact() -> None:
    cache = GateCache()
    unauth = cache.evaluate_blocker_invalidation("b1", [], caller_authority="bad")
    assert unauth.state is GateState.MISSING
    assert unauth.must_id == "PD-CH5-008"
    assert unauth.failures == ["MISSING[PD-CH5-008]"]
    assert unauth.explain == {"error": "unauthorized caller authority"}

    blocked = cache.evaluate_blocker_invalidation(
        "bd-1",
        ["BLK-1"],
        additive_evidence_digest="ev-1",
        authoritative_invalidation=True,
        caller_authority=QUALIFIED_EVALUATOR_BOUNDARY,
    )
    assert blocked.state is GateState.MISSING
    assert blocked.must_id == "PD-CH5-008"
    assert blocked.failures == ["MISSING[PD-CH5-008]"]
    assert blocked.explain == {
        "binding_digest": "bd-1",
        "blocker_ids": ["BLK-1"],
        "additive_evidence_digest": "ev-1",
        "error": "additive evidence cannot bypass existing blockers",
    }

    not_inv = cache.evaluate_blocker_invalidation(
        "bd-1",
        [],
        authoritative_invalidation=False,
        caller_authority=QUALIFIED_EVALUATOR_BOUNDARY,
    )
    assert not_inv.state is GateState.MISSING
    assert not_inv.must_id == "PD-CH5-008"
    assert not_inv.failures == ["MISSING[PD-CH5-008]"]
    assert not_inv.explain == {"error": "binding changed but projection not invalidated"}

    ok = cache.evaluate_blocker_invalidation(
        "bd-1",
        [],
        authoritative_invalidation=True,
        caller_authority=QUALIFIED_EVALUATOR_BOUNDARY,
    )
    assert ok.state is GateState.SATISFIED


def test_gate_cache_key_digests_and_dependency_exact() -> None:
    cache = GateCache()
    d1 = "sha256:" + "1" * 64
    d2 = "sha256:" + "2" * 64

    unauth = cache.evaluate_key_digests_and_dependency([d1], [d1], "complete", d2, "ev-ref", caller_authority="bad")
    assert unauth.state is GateState.MISSING
    assert unauth.must_id == "PD-CH5-009"
    assert unauth.failures == ["MISSING[PD-CH5-009]"]
    assert unauth.explain == {"error": "unauthorized caller authority"}

    mismatch = cache.evaluate_key_digests_and_dependency(
        [d1], [d2], "complete", d2, "ev-ref", caller_authority=QUALIFIED_EVALUATOR_BOUNDARY
    )
    assert mismatch.state is GateState.MISSING
    assert mismatch.must_id == "PD-CH5-009"
    assert mismatch.failures == ["MISSING[PD-CH5-009]"]
    assert mismatch.explain == {"error": "one declared cache_key_digest missing from lookup"}

    for comp in ("unknown", "uncertain", "incomplete"):
        unc = cache.evaluate_key_digests_and_dependency(
            [d1], [d1], comp, d2, "ev-ref", caller_authority=QUALIFIED_EVALUATOR_BOUNDARY
        )
        assert unc.state is GateState.MISSING
        assert unc.must_id == "PD-CH5-009"
        assert unc.failures == ["MISSING[PD-CH5-009]"]
        assert unc.explain == {"error": "dependency_index_completeness is uncertain or unknown"}

    for bad_dig, bad_ref in ((None, "ev-ref"), ("   ", "ev-ref"), (d2, None), (d2, "   ")):
        bad = cache.evaluate_key_digests_and_dependency(
            [d1], [d1], "complete", bad_dig, bad_ref, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY
        )
        assert bad.state is GateState.MISSING
        assert bad.must_id == "PD-CH5-009"
        assert bad.failures == ["MISSING[PD-CH5-009]"]
        assert bad.explain == {"error": "missing or non-str cached_result_digest or evaluator_record_ref"}

    ok = cache.evaluate_key_digests_and_dependency(
        [d1], [d1], "complete", d2, "ev-ref", caller_authority=QUALIFIED_EVALUATOR_BOUNDARY
    )
    assert ok.state is GateState.SATISFIED


def test_gate_cache_adapter_outcome_exact() -> None:
    cache = GateCache()
    dig = "sha256:" + "3" * 64

    unauth = cache.evaluate_adapter_outcome("PASSED", adapter_result_digest=dig, caller_authority="bad")
    assert unauth.state is GateState.MISSING
    assert unauth.must_id == "PD-CH5-010"
    assert unauth.failures == ["MISSING[PD-CH5-010]"]
    assert unauth.explain == {"error": "unauthorized caller authority"}

    to_out = cache.evaluate_adapter_outcome(
        "TIMEOUT", adapter_result_digest=dig, elapsed_ms=500, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY
    )
    assert to_out.state is GateState.MISSING
    assert to_out.must_id == "PD-CH5-010"
    assert to_out.failures == ["MISSING[PD-CH5-010]"]
    assert to_out.explain == {"error": "test_run_status=TIMEOUT counted as pass bypass", "elapsed_ms": 500}

    flaky_flag = cache.evaluate_adapter_outcome(
        "PASSED", retry_count=2, adapter_result_digest=dig, flaky_disagreement=True, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY
    )
    assert flaky_flag.state is GateState.MISSING
    assert flaky_flag.must_id == "PD-CH5-010"
    assert flaky_flag.failures == ["MISSING[PD-CH5-010]"]
    assert flaky_flag.explain == {"error": "two runs disagree (flaky) and green run kept", "retry_count": 2}

    flaky_status = cache.evaluate_adapter_outcome(
        "FLAKY_DISAGREEMENT", retry_count=3, adapter_result_digest=dig, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY
    )
    assert flaky_status.explain == {"error": "two runs disagree (flaky) and green run kept", "retry_count": 3}

    for st, ad in (("PENDING", dig), ("PASSED", ""), ("PASSED", "   "), ("PASSED", None)):
        pend = cache.evaluate_adapter_outcome(
            st, adapter_result_digest=ad, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY
        )
        assert pend.state is GateState.MISSING
        assert pend.must_id == "PD-CH5-010"
        assert pend.failures == ["MISSING[PD-CH5-010]"]
        assert pend.explain == {"error": "adapter result pending or invalid digest reported green by agent"}

    failed = cache.evaluate_adapter_outcome(
        "FAILED", adapter_result_digest=dig, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY
    )
    assert failed.state is GateState.MISSING
    assert failed.must_id == "PD-CH5-010"
    assert failed.failures == ["MISSING[PD-CH5-010]"]
    assert failed.explain == {"error": "unsuccessful test run status: FAILED"}

    for ok_st in ("PASSED", "GREEN"):
        ok = cache.evaluate_adapter_outcome(
            ok_st, adapter_result_digest=dig, caller_authority=QUALIFIED_EVALUATOR_BOUNDARY
        )
        assert ok.state is GateState.SATISFIED


# ---------------------------------------------------------------------------
# src/sclass/product/gate_evaluator.py
# ---------------------------------------------------------------------------


def _eval_f5(**overrides: object) -> ge.F5Result:
    kwargs: dict[str, object] = {
        "phase": "P1",
        "canonical_state_binding": {"target": "t1", "policy_version": "p1"},
        "pinned_guidance": {"skill": "s1"},
        "policy_version": "p1",
        "evaluator_version": "ev1",
        "evaluation_instant": "2026-12-21T00:00:00Z",
        "kernel_decision": "ALLOW",
        "caller_authority": QUALIFIED_EVALUATOR_BOUNDARY,
    }
    kwargs.update(overrides)
    return ge.evaluate_f5_gate(**kwargs)  # type: ignore[arg-type]


def test_gate_evaluator_all_fail_closed_payloads_exact() -> None:
    # Non-interned equal string kills L220 `and -> or`
    copied_auth = "".join(ch for ch in QUALIFIED_EVALUATOR_BOUNDARY)
    assert copied_auth == QUALIFIED_EVALUATOR_BOUNDARY
    ok_copy = _eval_f5(caller_authority=copied_auth)
    assert ok_copy.state is GateState.SATISFIED
    assert ok_copy.combined == "SATISFIED"
    assert ok_copy.action_result == "ALLOWED"

    # Helper to assert exact fail-closed F5Result shape (kills L231/239/255/263/294/302/317/325/339/340/348/370/371/379/385/398/399/407/430/431/439)
    def _assert_f5_fail(
        res: ge.F5Result,
        must_id: str,
        check_id: str,
        inputs_digest: str,
        detail: str,
        *,
        expect_empty_cache_key: bool,
    ) -> None:
        fe = ge.FailureEntry(must_id, check_id, inputs_digest)
        assert res.product_gate.state is GateState.MISSING
        assert res.product_gate.must_id == must_id
        assert res.product_gate.detail == detail
        assert res.product_gate.failures == [must_id]
        assert res.product_gate.explain == {"failure_entries": [fe.to_dict()]}
        assert res.combined == f"MISSING[{must_id}]"
        assert res.action_result == "BLOCKED"
        assert res.failures == (fe,)
        assert res.explain == {"blocked": []}
        if expect_empty_cache_key:
            assert res.cache_key == ""
        else:
            assert len(res.cache_key) == 64

    # Bad authority
    _assert_f5_fail(
        _eval_f5(caller_authority="forged"),
        "PD-F5-001",
        "CALLER_AUTHORITY_CHECK",
        "NO_AUTHORITY",
        "Missing or unauthorized caller_authority; actual trust boundary is caller wiring",
        expect_empty_cache_key=True,
    )

    # Missing instant
    _assert_f5_fail(
        _eval_f5(evaluation_instant="   "),
        "PD-F5-001",
        "EVAL_INSTANT_CHECK",
        "MISSING_INSTANT",
        "Evaluation instant is absent from triggering record; live clock reads are forbidden",
        expect_empty_cache_key=True,
    )

    # Version mismatch
    _assert_f5_fail(
        _eval_f5(pinned_evaluator_version="ev2"),
        "PD-F5-003",
        "VERSION_PIN_CHECK",
        "executing:ev1_pinned:ev2",
        "Evaluator version mismatch: pinned ev2 vs executing ev1",
        expect_empty_cache_key=False,
    )

    # Timeout
    _assert_f5_fail(
        _eval_f5(timeout_ms=100, elapsed_ms=101),
        "PD-F5-003",
        "TIMEOUT_CHECK",
        "elapsed_ms:101_timeout_ms:100",
        "Evaluator execution timed out: elapsed 101ms exceeded budget 100ms",
        expect_empty_cache_key=False,
    )

    # Budget exhausted
    _assert_f5_fail(
        _eval_f5(budget_exhausted=True),
        "PD-F5-003",
        "BUDGET_CHECK",
        "BUDGET_EXHAUSTED",
        "Evaluator computational budget exhausted",
        expect_empty_cache_key=False,
    )

    # Non-dict check
    _assert_f5_fail(
        _eval_f5(checks=["not-a-dict"]),  # type: ignore[list-item]
        "PD-F5-003",
        "MALFORMED_CHECK_INPUT",
        "NON_DICT_CHECK",
        "Malformed check specification input: check must be a dictionary",
        expect_empty_cache_key=False,
    )

    # Invalid check id
    _assert_f5_fail(
        _eval_f5(checks=[{"check_id": "", "status": "MISSING"}]),
        "PD-F5-003",
        "INVALID_CHECK_ID",
        "MISSING_ID",
        "Malformed check entry: missing or non-string check_id",
        expect_empty_cache_key=False,
    )

    # Malformed failure entry (empty must_id raises ValueError inside FailureEntry)
    _assert_f5_fail(
        _eval_f5(checks=[{"check_id": "C-1", "status": "MISSING", "must_id": "   "}]),
        "PD-F5-003",
        "C-1",
        "MALFORMED_ENTRY",
        "Malformed failure entry: FailureEntry.must_id must be a non-empty string",
        expect_empty_cache_key=False,
    )

    # Default check must_id/inputs_digest when omitted on MISSING check (kills L385/L386)
    def_chk = _eval_f5(checks=[{"check_id": "C-DEF", "status": "MISSING"}])
    assert def_chk.product_gate.must_id == "PD-F5-002"
    assert def_chk.failures == (ge.FailureEntry("PD-F5-002", "C-DEF", "D_DEFAULT"),)

    # Duplicate must_id dedup in failures + MISSING overrides BLOCKED
    dup = _eval_f5(
        checks=[
            {"check_id": "C-1", "status": "MISSING", "must_id": "PD-X-1", "inputs_digest": "d1"},
            {"check_id": "C-2", "status": "MISSING", "must_id": "PD-X-1", "inputs_digest": "d2"},
            {"check_id": "C-3", "status": "BLOCKED"},
        ]
    )
    assert dup.product_gate.state is GateState.MISSING
    assert dup.product_gate.must_id == "PD-X-1"
    assert dup.product_gate.failures == ["PD-X-1"]
    assert dup.combined == "MISSING[PD-X-1]"
    assert dup.action_result == "BLOCKED"

    # Skill-added checks: BLOCKED & MISSING default keys & SATISFIED cannot clear prior block (kills L450/451/452)
    sk = _eval_f5(
        skill_added_checks=[
            {"status": "BLOCKED"},
            {"status": "SATISFIED", "check_id": "CLEAR"},
        ]
    )
    assert sk.product_gate.state is GateState.BLOCKED_ON_HUMAN
    assert sk.product_gate.must_id == "PD-F5-005"
    assert sk.product_gate.failures == ["BLOCKED_ON_HUMAN[PD-F5-005]"]
    assert sk.explain["blocked"] == ["SKILL_CHECK"]
    assert sk.combined == "BLOCKED_ON_HUMAN[PD-F5-005]"
    assert sk.action_result == "BLOCKED"

    sk_miss = _eval_f5(skill_added_checks=[{"status": "MISSING"}])
    assert sk_miss.product_gate.state is GateState.MISSING
    assert sk_miss.product_gate.must_id == "PD-F5-005"
    assert sk_miss.failures == (ge.FailureEntry("PD-F5-005", "SKILL_CHECK", "D_SKILL"),)
    assert sk_miss.combined == "MISSING[PD-F5-005]"
    assert sk_miss.action_result == "BLOCKED"

    # Kernel DENY overrides product SATISFIED
    deny = _eval_f5(kernel_decision="DENIED")
    assert deny.combined == "DENIED"
    assert deny.action_result == "BLOCKED"

    deny2 = _eval_f5(kernel_decision="DENY")
    assert deny2.combined == "DENIED"
    assert deny2.action_result == "BLOCKED"

    allow2 = _eval_f5(kernel_decision="ALLOWED")
    assert allow2.combined == "SATISFIED"
    assert allow2.action_result == "ALLOWED"


def test_gate_evaluator_extract_helpers_exact() -> None:
    import dataclasses

    from sclass_semantics_v6_0_1 import canonical_c1
    from sclass.product.artifacts import freeze_to_c1_compatible

    class _HasNonCallableStr:
        digest = "not-callable"

        def __str__(self) -> str:
            return "opaque-exact"

    class _Opaque:
        def __str__(self) -> str:
            return "opaque-exact"

    @dataclasses.dataclass(frozen=True)
    class _BindingDC:
        target: str
        rev: int

    sample_dict = {"b": 2, "a": 1}
    expected_dict = hashlib.sha256(canonical_c1(freeze_to_c1_compatible(sample_dict))).hexdigest()
    sample_dc = _BindingDC(target="t1", rev=3)
    expected_dc = hashlib.sha256(
        canonical_c1(freeze_to_c1_compatible({"target": "t1", "rev": 3}))
    ).hexdigest()

    expected = hashlib.sha256(b"opaque-exact").hexdigest()
    assert ge._extract_state_binding_digest(None) == "SB_NONE"
    assert ge._extract_state_binding_digest("sb-1") == "sb-1"
    assert ge._extract_state_binding_digest(sample_dict) == expected_dict
    assert ge._extract_state_binding_digest(sample_dc) == expected_dc
    assert ge._extract_state_binding_digest(_HasNonCallableStr()) == expected
    assert ge._extract_guidance_digest(None) == "G_NONE"
    assert ge._extract_guidance_digest("g-1") == "g-1"
    assert ge._extract_guidance_digest(sample_dict) == expected_dict
    assert ge._extract_guidance_digest(_HasNonCallableStr()) == expected
    assert ge._extract_guidance_digest(_Opaque()) == expected


# ---------------------------------------------------------------------------
# src/sclass/guidance/zero_digest_guard.py
# ---------------------------------------------------------------------------


def test_zero_digest_guard_line_numbers_and_exact_violation_reason(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import sclass.guidance.zero_digest_guard as zdg

    # Missing root returns empty list (kills L135/136)
    missing_root = tmp_path / "does_not_exist"
    assert zdg.scan_zero_digests(missing_root, repo_root=tmp_path) == []

    bad = tmp_path / "src" / "sclass" / "sample.py"
    bad.parent.mkdir(parents=True, exist_ok=True)
    bad.write_text('ok = 1\nbad = "0" * 64\n', encoding="utf-8")

    ok, findings = verify_zero_digest_guard(tmp_path / "src" / "sclass", repo_root=tmp_path)
    assert ok is False
    assert len(findings) == 1
    f = findings[0]
    assert f.line_number == 2
    assert f.status == "VIOLATION"
    assert f.pattern_name == "hex_zero_repeat"
    assert f.reason == "Unallowlisted zero-digest / zero-signature placeholder pattern"

    # Allowlisted path with non-matching line triggers VIOLATION (kills L154 `if True`)
    entry = ZERO_DIGEST_ALLOWLIST[0]
    p = tmp_path / entry.rel_path
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text('unrelated = "0" * 64\n', encoding="utf-8")
    unmatched = [x for x in scan_zero_digests(tmp_path / "src" / "sclass", repo_root=tmp_path) if x.rel_path == entry.rel_path]
    assert len(unmatched) == 1
    assert unmatched[0].status == "VIOLATION"
    assert unmatched[0].reason == "Unallowlisted zero-digest / zero-signature placeholder pattern"

    # Allowlisted entry SHA-256 mismatch & missing justification (kills L177, L180, covers L181)
    sample_code = 'bad = "0" * 64\n'
    sample_sha = hashlib.sha256(sample_code.encode("utf-8")).hexdigest()
    target = tmp_path / "src" / "sclass" / "allow_case.py"
    target.write_text(sample_code, encoding="utf-8")

    monkeypatch.setattr(
        zdg,
        "ZERO_DIGEST_ALLOWLIST",
        (
            zdg.AllowlistEntry(
                rel_path="src/sclass/allow_case.py",
                quoted_code='bad = "0" * 64',
                classification="TEST_FIXTURE",
                file_sha256="a" * 64,
                justification="valid justification",
            ),
        ),
    )
    mm = [x for x in zdg.scan_zero_digests(tmp_path / "src" / "sclass", repo_root=tmp_path) if x.rel_path == "src/sclass/allow_case.py"]
    assert len(mm) == 1
    assert mm[0].status == "VIOLATION"
    assert mm[0].reason == f"Allowlisted file SHA-256 mismatch: expected {'a' * 64}, got {sample_sha}"

    monkeypatch.setattr(
        zdg,
        "ZERO_DIGEST_ALLOWLIST",
        (
            zdg.AllowlistEntry(
                rel_path="src/sclass/allow_case.py",
                quoted_code='bad = "0" * 64',
                classification="TEST_FIXTURE",
                file_sha256=sample_sha,
                justification="   ",
            ),
        ),
    )
    no_just = [x for x in zdg.scan_zero_digests(tmp_path / "src" / "sclass", repo_root=tmp_path) if x.rel_path == "src/sclass/allow_case.py"]
    assert len(no_just) == 1
    assert no_just[0].status == "VIOLATION"
    assert no_just[0].reason == "Allowlist entry missing justification"


# ---------------------------------------------------------------------------
# src/sclass/reference_impl/gate.py
# ---------------------------------------------------------------------------


def test_reference_gate_remaining_branches(monkeypatch: pytest.MonkeyPatch) -> None:
    from sclass.reference_impl.gate import ReferenceExecutionGate
    from sclass_semantics_v6_0_1 import ActionType, AssessmentVerdict, DeltaMatchVerdict

    gate = ReferenceExecutionGate.__new__(ReferenceExecutionGate)
    ok_res = N(returncode=0, timed_out=False)
    obs_empty = N(mutations=(), requirement_results=(), receipts=())

    # L101-103 and L108-110: APPLY_DELTA and non-APPLY_DELTA with delta_digest (MATCH & MISMATCH)
    real_delta = N(
        delta_digest="sha256:" + "4" * 64,
        expected_post_workspace_digest="sha256:" + "5" * 64,
    )
    obs_match = N(
        after_workspace_digest="sha256:" + "5" * 64,
        quiescence_proof="proof-1",
        post_expiry=False,
    )
    obs_mismatch = N(
        after_workspace_digest="sha256:" + "6" * 64,
        quiescence_proof="proof-1",
        post_expiry=False,
    )
    req_ad = N(action_type=ActionType.APPLY_DELTA, requested_effect=N(delta_digest=real_delta.delta_digest))
    req_other = N(action_type=ActionType.CODE_EDIT, requested_effect=N(delta_digest=real_delta.delta_digest))
    st_with_delta = N(verified_deltas={"d1": real_delta})

    assert gate._evaluate_verification_verdict(req_ad, N(verified_deltas={}), ok_res, obs_empty) is AssessmentVerdict.REJECT
    assert gate._evaluate_verification_verdict(req_ad, st_with_delta, ok_res, obs_mismatch) is AssessmentVerdict.REJECT
    assert gate._evaluate_verification_verdict(req_ad, st_with_delta, ok_res, obs_match) is AssessmentVerdict.ACCEPT
    assert gate._evaluate_verification_verdict(req_other, N(verified_deltas={}), ok_res, obs_empty) is AssessmentVerdict.REJECT
    assert gate._evaluate_verification_verdict(req_other, st_with_delta, ok_res, obs_mismatch) is AssessmentVerdict.REJECT
    assert gate._evaluate_verification_verdict(req_other, st_with_delta, ok_res, obs_match) is AssessmentVerdict.ACCEPT

    # L139-150: verify_quiescence fail-closed for None, live pgid, and absent pgid
    assert gate.verify_quiescence(None, 1) is False
    assert gate.verify_quiescence(os.getpid(), None) is False
    # Never invoke os.kill(pid, 0) on Windows (0 == CTRL_C_EVENT).
    if hasattr(os, "killpg") and hasattr(os, "getpgrp"):
        import subprocess
        import sys
        import time

        # Use an isolated child session so mutating signal 0 -> 1 (SIGHUP) never kills the runner process group
        child = subprocess.Popen(
            [sys.executable, "-c", "import time; time.sleep(30)"],
            start_new_session=True,
        )
        try:
            assert gate.verify_quiescence(child.pid, 1) is False
            time.sleep(0.1)
            assert child.poll() is None, "verify_quiescence must send signal 0 only, not terminate the process group"
        finally:
            if child.poll() is None:
                child.kill()
            child.wait(timeout=5)
        # Non-existent high PID -> True (ProcessLookupError)
        assert gate.verify_quiescence(2_000_000_001, 1) is True

    # L145: fallback os.kill branch when os.killpg is absent (pure fake os module, never invokes real os.kill)
    import sclass.reference_impl.gate as rg_mod

    fake_calls: list[tuple[int, int]] = []

    class _FakeOS:
        @staticmethod
        def kill(pid: int, sig: int) -> None:
            fake_calls.append((pid, sig))
            raise ProcessLookupError()

    monkeypatch.setattr(rg_mod, "os", _FakeOS)
    assert gate.verify_quiescence(42, 100) is True
    assert fake_calls == [(42, 0)]

    # L175->178: execute_worker_without_retry with worker lacking **kwargs and mandatory contract params
    seen_calls: list[tuple[object, object, object]] = []

    class _MinimalWorker:
        def execute(self, request, ctx, handle):
            seen_calls.append((request, ctx, handle))
            return "executed-no-kwargs"

    out = gate.execute_worker_without_retry(_MinimalWorker(), "req", "ctx", "hdl", extra="ignored")
    assert out == "executed-no-kwargs"
    assert seen_calls == [("req", "ctx", "hdl")]
    assert DeltaMatchVerdict.MATCH.value == "MATCH"
