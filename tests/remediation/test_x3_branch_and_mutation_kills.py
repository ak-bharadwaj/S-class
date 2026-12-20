"""X3 Batch 1: Branch-coverage and mutation-survivor closure tests for gate/guard/idempotency modules."""
from __future__ import annotations

import dataclasses
import hashlib
import pathlib

import pytest

from sclass.config.canonical import QUALIFIED_EVALUATOR_BOUNDARY
from sclass.guidance.zero_digest_guard import (
    ZERO_DIGEST_ALLOWLIST,
    scan_zero_digests,
    verify_zero_digest_guard,
)
from sclass.mcp.wire.idempotency import TransportIdempotencyStore
from sclass.product import gate_evaluator as ge
from sclass.product.gate import GateState
from sclass.product.gate_cache import compute_gate_cache_key
from sclass.product.registry import (
    REGISTRY_AUTHORITY_SCOPE,
    RegistryAuthority,
    RegistryAuthorityAttestation,
    evaluate_phase_aggregate_gate,
    load_zero_digest_exemptions_set,
    release_verdict,
)
from sclass.product.notification_skill_normalization import (
    evaluate_b7_b_gate,
    evaluate_pd_ch7_014_notification_projections,
    evaluate_pd_ch7_015_external_skill_normalization,
)


def test_gate_cache_key_accepts_binding_without_policy_version() -> None:
    """Covers gate_cache.py branch 52->56 (policy_version omitted from canonical_state_binding)."""
    key_without = compute_gate_cache_key(
        phase="P1",
        canonical_state_binding={"target": "t-1", "workspace_id": "ws-1"},
        task_ref="task-1",
        spec_anchor_digest="sha256:" + "a" * 64,
        input_digests=("sha256:" + "b" * 64,),
        pinned_guidance_digest="sha256:" + "c" * 64,
        policy_version="pol-v1",
        evaluator_version="eval-v1",
        evaluation_instant="2026-12-19T00:00:00Z",
    )
    key_with = compute_gate_cache_key(
        phase="P1",
        canonical_state_binding={"target": "t-1", "workspace_id": "ws-1", "policy_version": "pol-v1"},
        task_ref="task-1",
        spec_anchor_digest="sha256:" + "a" * 64,
        input_digests=("sha256:" + "b" * 64,),
        pinned_guidance_digest="sha256:" + "c" * 64,
        policy_version="pol-v1",
        evaluator_version="eval-v1",
        evaluation_instant="2026-12-19T00:00:00Z",
    )
    assert key_without != key_with
    assert len(key_without) == 64 or key_without.startswith("sha256:")


def test_zero_digest_guard_missing_root_and_allowlist_violations(
    tmp_path: pathlib.Path,
) -> None:
    """Covers zero_digest_guard.py branches 135->136 and 168->169 with zero mocking."""
    missing = tmp_path / "does_not_exist"
    assert scan_zero_digests(missing, repo_root=tmp_path) == []

    # 168->169: real allowlisted path whose file content hash differs from ZERO_DIGEST_ALLOWLIST
    assert len(ZERO_DIGEST_ALLOWLIST) >= 1
    entry = ZERO_DIGEST_ALLOWLIST[0]
    tampered = tmp_path / entry.rel_path
    tampered.parent.mkdir(parents=True, exist_ok=True)
    tampered.write_text(f"{entry.quoted_code}  # tampered\n", encoding="utf-8")
    ok_sha, findings_sha = verify_zero_digest_guard(tmp_path, repo_root=tmp_path)
    assert ok_sha is False
    assert len(findings_sha) >= 1
    assert any(f.status == "VIOLATION" and "SHA-256 mismatch" in f.reason for f in findings_sha) is True


def test_gate_evaluator_digest_helpers_and_skill_blocked_branch() -> None:
    """Covers gate_evaluator.py branches 461->462, 541-555, and 560-569."""
    assert ge._extract_state_binding_digest(None) == "SB_NONE"
    assert ge._extract_state_binding_digest("sb-str") == "sb-str"

    class _WithDigest:
        def digest(self) -> str:
            return "custom-dig"

    @dataclasses.dataclass
    class _BindingDC:
        target: str

    class _Opaque:
        def __str__(self) -> str:
            return "opaque-val"

    assert ge._extract_state_binding_digest(_WithDigest()) == "custom-dig"
    dc_dig = ge._extract_state_binding_digest(_BindingDC("t-1"))
    assert len(dc_dig) == 64
    opaque_dig = ge._extract_state_binding_digest(_Opaque())
    assert opaque_dig == hashlib.sha256(b"opaque-val").hexdigest()

    assert ge._extract_guidance_digest(None) == "G_NONE"
    assert ge._extract_guidance_digest("g-str") == "g-str"
    assert ge._extract_guidance_digest(_WithDigest()) == "custom-dig"
    assert len(ge._extract_guidance_digest(_Opaque())) == 64

    res = ge.evaluate_f5_gate(
        phase="P1",
        canonical_state_binding={"target": "t-1", "policy_version": "p1"},
        pinned_guidance={"skill": "s1"},
        policy_version="p1",
        evaluator_version="1.0",
        evaluation_instant="2026-12-19T00:00:00Z",
        kernel_decision="ALLOW",
        caller_authority=QUALIFIED_EVALUATOR_BOUNDARY,
        skill_added_checks=[
            {"check_id": "sk-blk", "status": "BLOCKED_ON_HUMAN", "must_id": "PD-F5-005"},
        ],
    )
    assert res.product_gate.state is GateState.BLOCKED_ON_HUMAN
    assert res.explain["blocked"] == ["sk-blk"]
    assert res.action_result == "BLOCKED"


def test_idempotency_store_task_ref_none_and_count(tmp_path: pathlib.Path) -> None:
    """Kills idempotency.py survivors on task_ref=None normalization and count()."""
    store = TransportIdempotencyStore(tmp_path / "idem.sqlite")
    try:
        assert store.count() == 0
        d_none = store.compute_identity_digest(
            principal_ref="u1",
            method="tools/call",
            task_ref=None,
            session_binding_ref="s1",
            idempotency_key="k1",
        )
        d_empty = store.compute_identity_digest(
            principal_ref="u1",
            method="tools/call",
            task_ref="",
            session_binding_ref="s1",
            idempotency_key="k1",
        )
        d_task = store.compute_identity_digest(
            principal_ref="u1",
            method="tools/call",
            task_ref="t1",
            session_binding_ref="s1",
            idempotency_key="k1",
        )
        assert d_none == d_empty
        assert d_none != d_task

        store.record(
            principal_ref="u1",
            method="tools/call",
            task_ref=None,
            session_binding_ref="s1",
            idempotency_key="k1",
            request_digest="sha256:" + "1" * 64,
            response={"ok": True},
        )
        assert store.count() == 1
        hit = store.lookup(
            principal_ref="u1",
            method="tools/call",
            task_ref=None,
            session_binding_ref="s1",
            idempotency_key="k1",
            request_digest="sha256:" + "1" * 64,
        )
        assert hit.status == "REPLAY"
    finally:
        store.close()


def test_notification_skill_normalization_authority_and_negative_paths() -> None:
    """Kills notification_skill_normalization.py survivors on authority checks and False flags."""
    bad_auth_14 = evaluate_pd_ch7_014_notification_projections(
        True, implies_approval_on_model_message=False, authority=None
    )
    assert bad_auth_14.state is GateState.MISSING
    assert bad_auth_14.must_id == "PD-CH7-014"
    assert bad_auth_14.detail == "Caller lacks qualified evaluator authority"

    bad_auth_15 = evaluate_pd_ch7_015_external_skill_normalization(
        True, creates_alternate_lifecycle_or_loop=False, authority="forged"
    )
    assert bad_auth_15.state is GateState.MISSING
    assert bad_auth_15.must_id == "PD-CH7-015"
    assert bad_auth_15.detail == "Caller lacks qualified evaluator authority"

    neg_15 = evaluate_pd_ch7_015_external_skill_normalization(
        False,
        creates_alternate_lifecycle_or_loop=False,
        authority=QUALIFIED_EVALUATOR_BOUNDARY,
    )
    assert neg_15.state is GateState.MISSING
    assert neg_15.must_id == "PD-CH7-015"
    assert "not normalized" in (neg_15.detail or "")

    agg_empty = evaluate_b7_b_gate({}, authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert agg_empty["PD-CH7-014"].state is GateState.MISSING
    assert agg_empty["PD-CH7-015"].state is GateState.MISSING


def test_registry_authority_and_release_verdict_negative_branches(
    tmp_path: pathlib.Path,
) -> None:
    """Covers registry.py negative branches 82-102, 198-211, 411-431, and 467-472."""
    import time
    from sclass_semantics_v6_0_1 import SignatureBlock
    from tests.helpers.qualification_helpers import test_only_registry_authority

    # 82->83: wrong attestation type
    with pytest.raises(PermissionError, match="RegistryAuthorityAttestation instance"):
        RegistryAuthority("not-an-attestation")  # type: ignore[arg-type]

    sig = SignatureBlock("ed25519", "k1", "root-1", "c1", b"\x00" * 64)
    now = time.time_ns()

    # 84->85: invalid scope
    bad_scope = RegistryAuthorityAttestation("k1", "root-1", "WRONG_SCOPE", "n1", now - 10, now + 10**10, sig)
    with pytest.raises(PermissionError, match="Invalid RegistryAuthority scope"):
        RegistryAuthority(bad_scope)

    # 86->92: blank nonce
    blank_nonce = RegistryAuthorityAttestation("k1", "root-1", REGISTRY_AUTHORITY_SCOPE, "   ", now - 10, now + 10**10, sig)
    with pytest.raises(PermissionError, match="Malformed RegistryAuthority attestation fields"):
        RegistryAuthority(blank_nonce)

    # 96->97: wrong signature type
    bad_sig_type = RegistryAuthorityAttestation("k1", "root-1", REGISTRY_AUTHORITY_SCOPE, "n2", now - 10, now + 10**10, "bad")  # type: ignore[arg-type]
    with pytest.raises(PermissionError, match="canonical SignatureBlock"):
        RegistryAuthority(bad_sig_type)

    # 98->102: key identity mismatch
    mismatch_sig = SignatureBlock("ed25519", "other-key", "root-1", "c1", b"\x00" * 64)
    mismatch_att = RegistryAuthorityAttestation("k1", "root-1", REGISTRY_AUTHORITY_SCOPE, "n3", now - 10, now + 10**10, mismatch_sig)
    with pytest.raises(PermissionError, match="key identity mismatch"):
        RegistryAuthority(mismatch_att)

    # 198->199: missing exemptions CSV returns empty frozenset
    assert load_zero_digest_exemptions_set(tmp_path / "missing.csv") == frozenset()

    # 207->211: valid exemptions CSV with blank row skipped
    ex_csv = tmp_path / "exempt.csv"
    ex_csv.write_text("must_id,path\nPD-CH1-001,a.b\n,missing_id\n", encoding="utf-8")
    loaded = load_zero_digest_exemptions_set(ex_csv)
    assert loaded == frozenset({("PD-CH1-001", "a.b")})

    # 411->412: non-mapping evidence_by_must fails closed BLOCKED
    auth = test_only_registry_authority()
    rv = release_verdict(None, authority=auth, required=("PD-CH1-001",))
    assert rv.verdict == "BLOCKED"
    assert rv.complete is False
    assert rv.missing_musts == ("PD-CH1-001",)

    # 467->468, 471->472: invalid phase group and non-mapping payload
    bad_pg = evaluate_phase_aggregate_gate("NO_SUCH_PHASE", {}, authority=auth)
    assert bad_pg.state is GateState.MISSING
    assert bad_pg.detail == "unknown_phase_aggregate"

    bad_pl = evaluate_phase_aggregate_gate("P0A", "not-a-mapping", authority=auth)  # type: ignore[arg-type]
    assert bad_pl.state is GateState.MISSING
    assert bad_pl.detail == "payload_not_mapping"


def test_reference_gate_evaluate_verification_verdict_branches() -> None:
    """Covers src/sclass/reference_impl/gate.py branches 90-131."""
    from types import SimpleNamespace as N
    from sclass.reference_impl.gate import ReferenceExecutionGate
    from sclass_semantics_v6_0_1 import ActionType, AssessmentVerdict, DeltaMatchVerdict

    gate = ReferenceExecutionGate.__new__(ReferenceExecutionGate)
    ok_res = N(returncode=0, timed_out=False)
    bad_res = N(returncode=1, timed_out=False)
    obs_empty = N(mutations=(), requirement_results=(), receipts=())
    obs_ok = N(mutations=("m1",), requirement_results=(), receipts=())

    # 90->91: failed process exit
    assert gate._evaluate_verification_verdict(N(requested_effect=None), N(), bad_res, obs_empty) is AssessmentVerdict.REJECT

    # 95->96: APPLY_DELTA missing delta_digest
    req_ad_none = N(action_type=ActionType.APPLY_DELTA, requested_effect=N(delta_digest=None))
    assert gate._evaluate_verification_verdict(req_ad_none, N(verified_deltas={}), ok_res, obs_empty) is AssessmentVerdict.REJECT

    # 98->100: APPLY_DELTA unknown delta
    req_ad = N(action_type=ActionType.APPLY_DELTA, requested_effect=N(delta_digest="sha256:" + "1" * 64))
    assert gate._evaluate_verification_verdict(req_ad, N(verified_deltas={}), ok_res, obs_empty) is AssessmentVerdict.REJECT

    # 104->107: non-APPLY_DELTA with unknown delta_digest
    req_non_ad_delta = N(action_type=ActionType.CODE_EDIT, requested_effect=N(delta_digest="sha256:" + "2" * 64))
    assert gate._evaluate_verification_verdict(req_non_ad_delta, N(verified_deltas={}), ok_res, obs_empty) is AssessmentVerdict.REJECT

    # 113->115: missing primary_obligation_id
    req_no_obl = N(action_type=ActionType.CODE_EDIT, requested_effect=None, proposal=N(primary_obligation_id=None))
    assert gate._evaluate_verification_verdict(req_no_obl, N(), ok_res, obs_empty) is AssessmentVerdict.REJECT

    # 118->120: obligation missing from state
    req_obl = N(action_type=ActionType.CODE_EDIT, requested_effect=None, proposal=N(primary_obligation_id="o1"))
    assert gate._evaluate_verification_verdict(req_obl, N(obligations=N(_obligations={})), ok_res, obs_empty) is AssessmentVerdict.REJECT

    # 122->123: obligation missing contract/plan id
    st_no_plan = N(obligations=N(_obligations={"o1": N(acceptance_contract_id="ac", verification_plan_id=None)}))
    assert gate._evaluate_verification_verdict(req_obl, st_no_plan, ok_res, obs_empty) is AssessmentVerdict.REJECT

    # 128->129 & 131: empty vs non-empty observation
    st_ok = N(obligations=N(_obligations={"o1": N(acceptance_contract_id="ac", verification_plan_id="vp")}))
    assert gate._evaluate_verification_verdict(req_obl, st_ok, ok_res, obs_empty) is AssessmentVerdict.REJECT
    assert gate._evaluate_verification_verdict(req_obl, st_ok, ok_res, obs_ok) is AssessmentVerdict.ACCEPT
    assert DeltaMatchVerdict.MATCH.value == "MATCH"
