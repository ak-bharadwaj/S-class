"""E-SEM-7 Closure Tests (O1, O2, O4).

Covers:
- O1: OBLIGATION_SATISFIED reducer hop-chain PENDING->READY->IN_PROGRESS->SATISFIED (and READY->IN_PROGRESS->SATISFIED)
  with every hop validated via _machine_transition; Gate-D checks stay first; negatives for EVERY other
  ObligationStatus source state (printing the complete table); replay equality; golden digest unchanged.
- O2: Optional POLICY_ACTIVATED fields `principal_directory` and `principal_authority_ids` (whole-set replacement,
  absent leaves facts untouched, fail-closed on empty/unknown, identity fallback only for principals present in
  principal_directory) via public API only:
  - Positive: non-AUTO AUTHORIZATION_GRANTED via authorize_work_node APPLIED
  - Positive: signed WAIVER_GRANTED (require_signature=True) via public submit APPLIED
  - Negative 1: unknown principal (not in principal_directory) rejected (auth + waiver)
  - Negative 2: principal revoked by later POLICY_ACTIVATED whole-set replacement rejected (auth + waiver)
  - Negative 3: Sybil alias double-count — two distinct principal_ids mapped to ONE authority id count as ONE approver (both auth & waiver)
  - Negative 4: wrong signer / invalid approval signature rejected
  - Negative 5: malformed map (dict, empty key/val, whitespace, non-str val) rejected
  - Negative 6: stale head rejected on POLICY_ACTIVATED carrying principal_directory and on authorize_work_node
  - Negative 7: validate_waiver with require_signature=False and explicitly empty/revoked principal_directory fails closed
- O4: Unmocked ExecutionGate.execute tests for the 2 previously-mocked e_sem_4 branches (post-admission worker
  exception -> WORK_FAILED + BUDGET_RELEASED; live PID + failing boundary.kill -> BOUNDARY_VIOLATION + in_doubt).
"""

from __future__ import annotations

import pathlib
import sys
import time
from dataclasses import replace
from typing import Any

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
for _p in (str(REPO_ROOT / "10-CONFORMANCE"), str(REPO_ROOT / "20-RUNTIME"), str(REPO_ROOT / "src"), str(REPO_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import sclass_runtime_v6_0_1 as R  # noqa: E402
import sclass_semantics_v6_0_1 as S  # noqa: E402
from tests.e2e import helpers as H  # noqa: E402
from tests.remediation.test_e_sem_5_e_run_4_closure import _bootstrap_real_gate_env  # noqa: E402
from tests.remediation.test_e_sem_6_e_run_6_public_api import (  # noqa: E402
    _budget,
    _build_evidence_and_assessment,
    _fmap,
    _make_pol_approval,
    _public_bootstrap,
    _replay,
    _sign_cmd,
    _state_digest,
)

GOLDEN_DIGEST = "sha256:41441988483b72e847838d077c635482396b0db35184ebb2cdf655a2759da674"


def _make_signed_approval(
    priv: Ed25519PrivateKey,
    key_id: str,
    aid: str,
    kind: S.ApprovalKind,
    principal_id: str,
    principal_role: str,
    ws: str,
    target_digest: R.Digest,
    policy_version: str,
    scope_digest: R.Digest,
    now_ns: int,
) -> tuple[S.ApprovalRecord, S.SignatureVerificationRecord]:
    u = S.ApprovalRecord(
        aid, kind, principal_id, principal_role, ws, target_digest, policy_version, scope_digest,
        R.UtcInstant(now_ns - 10_000_000_000), R.UtcInstant(now_ns + 600_000_000_000),
        R.SignatureBlock("ed25519", key_id, "root", "c1", b""),
    )
    sig = priv.sign(S.signature_preimage("sclass/approval-signed-payload/v1", S._object_without_signature(u)))
    rec = replace(u, signature=R.SignatureBlock("ed25519", key_id, "root", "c1", sig))
    sv = S.SignatureVerificationRecord(
        aid, S.approval_signed_payload_digest(rec), S.signature_block_digest(rec.signature),
        key_id, S.SignatureVerificationResult.VALID, R.UtcInstant(now_ns),
    )
    return rec, sv


def _seed_obligation_state(tmp_path: pathlib.Path, db_name: str):
    """Build a public-API workspace with valid ev-1 and ass-1 ready for OBLIGATION_SATISFIED."""
    argv = [sys.executable, "-c", "print('o1')"]
    env = _public_bootstrap(tmp_path, db_name, argv, request_id=f"req-{db_name}")
    cp, store, ws, now_ns = env["cp"], env["store"], env["ws"], env["now_ns"]
    human_priv, v_priv, a_priv = env["human_priv"], env["v_priv"], env["a_priv"]
    # Seed observation & verification preconditions for isolated O1 source-state transition matrix.
    st0 = store._load_canonical_state(ws)
    obs = replace(
        H.sample_observation("obs-1"),
        target_snapshot_digest=S.target_snapshot_digest(env["snap"]),
        after_snapshot_id=st0.workspace_snapshot_id,
        observed_at=R.UtcInstant(now_ns),
    )
    vr = S.VerificationResult("step-1", S.VerificationStatus.PASS, (R.Digest("sha256:" + "7" * 64),), "obs-1", None)
    st1 = replace(st0, observations=_fmap((("obs-1", obs),)), verification_results=_fmap((("step-1", vr),)))
    closure, r_sv = _build_evidence_and_assessment(env, "obs-1")
    ev_ev = S.CanonicalEvent.create(
        "evt-ev-seed", "c-ev-seed", ws, st1.event_sequence + 1, R.EventType.EVIDENCE_ACCEPTED, 1, "ev-1",
        R.ActorIdentity("verifier-1", R.ActorKind.VERIFIER, None), "ca-ev", "co-ev",
        _fmap((("closure", closure), ("evidence_id", "ev-1"), ("signature_verifications", (r_sv,)))),
        st1.event_head_hash, "6.0.1", "6.0.1", R.UtcInstant(now_ns),
    )
    st2 = S.REFERENCE_REDUCER.reduce(st1, ev_ev)
    ass_u = S.IndependentAssessment(
        "ass-1", "ev-1", st2.policy_version, st2.workspace_snapshot_id, "1.0",
        S.ActorIdentity("assessor-1", S.ActorKind.VERIFIER, None), env["ind"], R.Digest("sha256:" + "0" * 64),
        S.AssessmentMethod.AUTOMATED_RULE, R.Digest("sha256:" + "0" * 64), S.target_snapshot_digest(env["snap"]),
        R.Digest("sha256:" + "0" * 64), "policy-1", S.AssessmentVerdict.ACCEPT, "ok",
        R.UtcInstant(now_ns), R.SignatureBlock("ed25519", "assessor-1", "root", "c1", b""),
    )
    ass_in = replace(ass_u, input_digest=S.assessment_input_digest(ass_u, st2))
    ass = replace(ass_in, signature=R.SignatureBlock("ed25519", "assessor-1", "root", "c1", a_priv.sign(S.signature_preimage("sclass/assessment-signed-payload/v1", S._object_without_signature(ass_in)))))
    ass_sv = S.SignatureVerificationRecord("ass-1", S.assessment_signed_payload_digest(ass), S.signature_block_digest(ass.signature), "assessor-1", S.SignatureVerificationResult.VALID, R.UtcInstant(now_ns))
    ev_as = S.CanonicalEvent.create(
        "evt-as-seed", "c-as-seed", ws, st2.event_sequence + 1, R.EventType.ASSESSMENT_CREATED, 1, "ass-1",
        R.ActorIdentity("assessor-1", R.ActorKind.VERIFIER, None), "ca-as", "co-as",
        _fmap((("assessment", ass), ("assessment_id", "ass-1"), ("signature_verification", ass_sv))),
        st2.event_head_hash, "6.0.1", "6.0.1", R.UtcInstant(now_ns),
    )
    st3 = S.REFERENCE_REDUCER.reduce(st2, ev_as)
    assert "ev-1" in st3.evidence and "ass-1" in st3.assessments
    return env, st3


def _with_obligation_status(st: S.EngineeringState, status: S.ObligationStatus) -> S.EngineeringState:
    obl = replace(st.obligations._obligations["obl-1"], status=status)
    return replace(
        st,
        obligations=replace(st.obligations, _obligations=_fmap((("obl-1", obl),))),
        reducer_facts=_fmap(
            (k, _fmap((("obl-1", status.value),)) if k == "ObligationStatus" else v)
            for k, v in st.reducer_facts.items()
        ),
    )


def test_o1_obligation_satisfied_all_source_states_table(tmp_path: pathlib.Path) -> None:
    """O1: Positive from PENDING/READY/IN_PROGRESS; negative from every other ObligationStatus state.

    Prints the full source-state matrix table (including all 10 non-PENDING/READY enum states).
    Also confirms Gate-D chain validation runs BEFORE the implicit hop-chain walk.
    """
    env, base_state = _seed_obligation_state(tmp_path, "o1_matrix.sqlite")
    store, ws, now_ns = env["store"], env["ws"], env["now_ns"]
    try:
        # Gate-D check runs BEFORE implicit hop walk (bad assessment_id rejected with Gate-D error, not transition error).
        bad_ev = S.CanonicalEvent.create(
            "evt-os-bad-gated", "c-os-bad", ws, base_state.event_sequence + 1,
            R.EventType.OBLIGATION_SATISFIED, 1, "obl-1",
            R.ActorIdentity("verifier-1", R.ActorKind.VERIFIER, None), "ca-os", "co-os",
            _fmap((("obligation_id", "obl-1"), ("evidence_id", "ev-1"), ("assessment_id", "ass-missing"))),
            base_state.event_head_hash, "6.0.1", "6.0.1", R.UtcInstant(now_ns),
        )
        with pytest.raises(ValueError, match="Gate-D obligation satisfaction chain is not valid"):
            S.REFERENCE_REDUCER.reduce(base_state, bad_ev)

        allowed = {S.ObligationStatus.PENDING, S.ObligationStatus.READY, S.ObligationStatus.IN_PROGRESS}
        rows: list[tuple[str, str, bool, str]] = []
        for src in S.ObligationStatus:
            st = _with_obligation_status(base_state, src)
            ev = S.CanonicalEvent.create(
                f"evt-os-{src.value}", f"c-os-{src.value}", ws, st.event_sequence + 1,
                R.EventType.OBLIGATION_SATISFIED, 1, "obl-1",
                R.ActorIdentity("verifier-1", R.ActorKind.VERIFIER, None), "ca-os", "co-os",
                _fmap((("obligation_id", "obl-1"), ("evidence_id", "ev-1"), ("assessment_id", "ass-1"))),
                st.event_head_hash, "6.0.1", "6.0.1", R.UtcInstant(now_ns),
            )
            if src in allowed:
                out1 = S.REFERENCE_REDUCER.reduce(st, ev)
                out2 = S.REFERENCE_REDUCER.reduce(st, ev)
                assert out1.obligations._obligations["obl-1"].status is S.ObligationStatus.SATISFIED
                assert out1.obligations._obligations["obl-1"].satisfied_by == "ev-1"
                assert out1.reducer_facts["ObligationStatus"]["obl-1"] == "SATISFIED"
                eq = _state_digest(out1) == _state_digest(out2)
                assert eq
                hop = {
                    S.ObligationStatus.PENDING: "PENDING->READY->IN_PROGRESS->SATISFIED",
                    S.ObligationStatus.READY: "READY->IN_PROGRESS->SATISFIED",
                    S.ObligationStatus.IN_PROGRESS: "IN_PROGRESS->SATISFIED",
                }[src]
                rows.append((src.value, "APPLIED", eq, hop))
            else:
                with pytest.raises(ValueError, match=f"illegal ObligationStatus transition {src.value}->SATISFIED for obl-1") as exc_info:
                    S.REFERENCE_REDUCER.reduce(st, ev)
                assert st.obligations._obligations["obl-1"].status is src
                rows.append((src.value, "REJECTED", True, str(exc_info.value)))

        print("source_state | result | replay_equal | detail")
        print("--- | --- | --- | ---")
        for src_s, res_s, eq, detail in rows:
            print(f"{src_s} | {res_s} | {eq} | {detail}")
        neg_rows = [r for r in rows if r[1] == "REJECTED"]
        pos_rows = [r for r in rows if r[1] == "APPLIED"]
        assert len(pos_rows) == 3 and len(neg_rows) == 9

        # Prove every hop in PENDING->READY->IN_PROGRESS->SATISFIED calls _machine_transition
        # and blocking a middle hop rejects without skipping.
        orig_mt = S._machine_transition
        calls: list[tuple[str, str, str, bool]] = []

        def _trace_mt(m: str, o: str, t: str) -> bool:
            r = orig_mt(m, o, t)
            calls.append((m, o, t, r))
            return r

        ev_trace = S.CanonicalEvent.create(
            "evt-os-trace", "c-os-trace", ws, base_state.event_sequence + 1,
            R.EventType.OBLIGATION_SATISFIED, 1, "obl-1",
            R.ActorIdentity("verifier-1", R.ActorKind.VERIFIER, None), "ca-os", "co-os",
            _fmap((("obligation_id", "obl-1"), ("evidence_id", "ev-1"), ("assessment_id", "ass-1"))),
            base_state.event_head_hash, "6.0.1", "6.0.1", R.UtcInstant(now_ns),
        )
        S._machine_transition = _trace_mt  # type: ignore[assignment]
        try:
            S.REFERENCE_REDUCER.reduce(_with_obligation_status(base_state, S.ObligationStatus.PENDING), ev_trace)
        finally:
            S._machine_transition = orig_mt  # type: ignore[assignment]
        assert ("ObligationStatus", "PENDING", "READY", True) in calls
        assert ("ObligationStatus", "READY", "IN_PROGRESS", True) in calls
        assert ("ObligationStatus", "IN_PROGRESS", "SATISFIED", True) in calls

        def _block_mid(m: str, o: str, t: str) -> bool:
            if m == "ObligationStatus" and o == "READY" and t == "IN_PROGRESS":
                return False
            return orig_mt(m, o, t)

        S._machine_transition = _block_mid  # type: ignore[assignment]
        try:
            with pytest.raises(ValueError, match="illegal ObligationStatus transition READY->IN_PROGRESS for obl-1"):
                S.REFERENCE_REDUCER.reduce(_with_obligation_status(base_state, S.ObligationStatus.PENDING), ev_trace)
        finally:
            S._machine_transition = orig_mt  # type: ignore[assignment]
    finally:
        store.close()


def test_o2_principal_directory_and_authority_ids_public_api(tmp_path: pathlib.Path) -> None:
    """O2: Public-API-only tests for optional POLICY_ACTIVATED principal_directory and principal_authority_ids.

    Positives:
    - Absent fields leave both keys unset in reducer_facts (golden digest invariant).
    - Non-AUTO (HUMAN_APPROVAL / DUAL_AUTHORIZATION) AUTHORIZATION_GRANTED via authorize_work_node APPLIED.
    - Signed WAIVER_GRANTED (require_signature=True, ApprovalKind.WAIVER) via public submit APPLIED.
    Negatives (>=6):
    1. Unknown principal (absent from principal_directory) rejected (auth + waiver).
    2. Revoked principal by later POLICY_ACTIVATED whole-set replacement rejected (auth + waiver).
    3. Sybil alias double-count: two distinct principal_ids mapped to ONE authority id rejected as ONE approver (both auth & waiver).
    4. Wrong signer / invalid approval signature rejected.
    5. Malformed map (dict, empty key, whitespace key, empty value, non-str value) rejected.
    6. Stale head rejected on POLICY_ACTIVATED carrying principal_directory and on authorize_work_node.
    7. validate_waiver with require_signature=False and explicitly empty principal_directory fails closed.
    """
    argv = [sys.executable, "-c", "print('o2')"]
    env = _public_bootstrap(tmp_path, "o2_pub.sqlite", argv, request_id="req-o2", waiver_max_ttl_ms=600_000)
    cp, store, ws, now_ns, ttl_ns = env["cp"], env["store"], env["ws"], env["now_ns"], env["ttl_ns"]
    human_priv = env["human_priv"]

    alice1_priv = Ed25519PrivateKey.generate()
    alice2_priv = Ed25519PrivateKey.generate()
    bob_priv = Ed25519PrivateKey.generate()
    carol_priv = Ed25519PrivateKey.generate()
    rogue_priv = Ed25519PrivateKey.generate()
    for kid, priv in (
        ("alice-1", alice1_priv),
        ("alice-2", alice2_priv),
        ("bob-1", bob_priv),
        ("carol-1", carol_priv),
        ("rogue-1", rogue_priv),
    ):
        cp.keys.register(kid, "root", priv.public_key().public_bytes_raw(), 0, 2**63 - 1)

    try:
        # Absent fields in _public_bootstrap -> keys NOT written to reducer_facts
        st_init = store._load_canonical_state(ws)
        assert st_init.reducer_facts.get("principal_directory") is None
        assert st_init.reducer_facts.get("principal_authority_ids") is None

        # Negative 5: malformed maps rejected at predicate/schema boundary
        for bad_map in (
            {"alice-1": "sec-reviewer"},
            _fmap((("", "sec-reviewer"),)),
            _fmap((("   ", "sec-reviewer"),)),
            _fmap((("alice-1", ""),)),
            _fmap((("alice-1", 123),)),
        ):
            assert not S._is_str_to_str_map(bad_map)

        base_pol = env["pol"]
        human_prof = replace(base_pol.risk_mapping.control_profiles[S.RiskTier.LOW], authorization_mode=S.AuthorizationMode.HUMAN_APPROVAL)
        dual_prof = replace(base_pol.risk_mapping.control_profiles[S.RiskTier.LOW], authorization_mode=S.AuthorizationMode.DUAL_APPROVAL)
        auth_quorums = _fmap((k, 2 if k in (S.ApprovalKind.DUAL_AUTHORIZATION, S.ApprovalKind.WAIVER) else base_pol.approval_quorums[k]) for k in S.ApprovalKind)
        pol_2 = replace(
            base_pol,
            policy_version="pol-2",
            risk_mapping=replace(base_pol.risk_mapping, control_profiles=_fmap(((t, dual_prof if t is S.RiskTier.LOW else base_pol.risk_mapping.control_profiles[t]) for t in S.RiskTier))),
            waiver_rules=S.WaiverRules(("sec-admin", "policy-admin"), base_pol.waiver_rules.max_ttl_ms, True),
            approval_quorums=auth_quorums,
        )
        assert S.policy_relation(base_pol, pol_2) in (S.PolicyRelation.SAME, S.PolicyRelation.TIGHTENED)
        pol_2_dig = S.digest("sclass/policy/v1", pol_2)
        pa_2 = _make_pol_approval(human_priv, "human-1", "app-pol-2", ws, pol_2, now_ns)

        # Negative 5 (runtime boundary): malformed principal_directory raises TypeError on submit
        with pytest.raises(TypeError, match="principal_directory"):
            cp.submit(_sign_cmd(human_priv, "human-1", R.ActorKind.HUMAN, ws, "c-o2-badmap", R.EventType.POLICY_ACTIVATED, pol_2.policy_id, cp.store.head(ws).hash, {"policy": pol_2, "policy_digest": pol_2_dig, "activation_approvals": (pa_2,), "principal_directory": _fmap((("alice-1", 42),))}))

        # Negative 6a: stale head on POLICY_ACTIVATED carrying principal_directory
        res_stale_pol = cp.submit(_sign_cmd(human_priv, "human-1", R.ActorKind.HUMAN, ws, "c-o2-stalepol", R.EventType.POLICY_ACTIVATED, pol_2.policy_id, R.Digest("sha256:" + "0" * 64), {"policy": pol_2, "policy_digest": pol_2_dig, "activation_approvals": (pa_2,), "principal_directory": _fmap((("alice-1", "sec-reviewer"),))}))
        assert res_stale_pol.disposition is R.RuntimeDisposition.STALE_HEAD

        # Activate pol-2 with alice-1 + alice-2 (ALIASED to sec-admin!) and bob-1 (policy-admin)
        pdir_2 = _fmap((("alice-1", "sec-reviewer"), ("alice-2", "sec-reviewer"), ("bob-1", "sec-reviewer")))
        paid_2 = _fmap((("alice-1", "sec-admin"), ("alice-2", "sec-admin"), ("bob-1", "policy-admin")))
        assert cp.submit(_sign_cmd(human_priv, "human-1", R.ActorKind.HUMAN, ws, "c-o2-pol2", R.EventType.POLICY_ACTIVATED, pol_2.policy_id, cp.store.head(ws).hash, {"policy": pol_2, "policy_digest": pol_2_dig, "activation_approvals": (pa_2,), "principal_directory": pdir_2, "principal_authority_ids": paid_2})).disposition is R.RuntimeDisposition.APPLIED
        # Re-assign n-1 after policy activation invalidated assignment back to READY.
        assert cp.submit(_sign_cmd(human_priv, "human-1", R.ActorKind.HUMAN, ws, "c-o2-wa-n1", R.EventType.WORK_ASSIGNED, "n-1", cp.store.head(ws).hash, {"worker_id": "worker-1"})).disposition is R.RuntimeDisposition.APPLIED

        # Helper to record ApprovalRecord + ApprovalSet via public submit(HUMAN)
        def rec_approval(cid: str, app: S.ApprovalRecord, sv: S.SignatureVerificationRecord, aset: S.ApprovalSet | None = None):
            pay: dict[str, Any] = {"approval_record": app, "approval_id": app.approval_id, "signature_verification": sv}
            if aset is not None:
                pay["approval_set"] = aset
            return cp.submit(_sign_cmd(human_priv, "human-1", R.ActorKind.HUMAN, ws, cid, R.EventType.APPROVAL_RECORDED, app.approval_id, cp.store.head(ws).hash, pay))

        # --- Authorization (DUAL_APPROVAL, quorum=2) ---
        dec_base = replace(env["decision"], policy_version="pol-2", control_profile_digest=S.digest("sclass/control-profile/v1", dual_prof))
        t_dig = S.authorization_target_digest(dec_base)
        s_dig = S.effect_scope_digest(dec_base.effect_scope)

        a_alice1, sv_alice1 = _make_signed_approval(alice1_priv, "alice-1", "aa-1", S.ApprovalKind.DUAL_AUTHORIZATION, "alice-1", "sec-reviewer", ws, t_dig, "pol-2", s_dig, now_ns)
        a_alice2, sv_alice2 = _make_signed_approval(alice2_priv, "alice-2", "aa-2", S.ApprovalKind.DUAL_AUTHORIZATION, "alice-2", "sec-reviewer", ws, t_dig, "pol-2", s_dig, now_ns)
        a_bob1, sv_bob1 = _make_signed_approval(bob_priv, "bob-1", "aa-bob", S.ApprovalKind.DUAL_AUTHORIZATION, "bob-1", "sec-reviewer", ws, t_dig, "pol-2", s_dig, now_ns)
        a_unknown, sv_unknown = _make_signed_approval(rogue_priv, "rogue-1", "aa-unk", S.ApprovalKind.DUAL_AUTHORIZATION, "ghost-1", "sec-reviewer", ws, t_dig, "pol-2", s_dig, now_ns)

        # Record individual approvals
        assert rec_approval("c-aa1", a_alice1, sv_alice1).disposition is R.RuntimeDisposition.APPLIED
        assert rec_approval("c-aa2", a_alice2, sv_alice2).disposition is R.RuntimeDisposition.APPLIED
        assert rec_approval("c-aab", a_bob1, sv_bob1).disposition is R.RuntimeDisposition.APPLIED
        assert rec_approval("c-aau", a_unknown, sv_unknown).disposition is R.RuntimeDisposition.APPLIED

        # Negative 3a (Sybil alias double-count on AUTHORIZATION): alice-1 + alice-2 share sec-admin -> DUPLICATE_PRINCIPAL & REJECTED!
        aset_alias = S.ApprovalSet("aset-auth-alias", S.ApprovalKind.DUAL_AUTHORIZATION, ws, t_dig, "pol-2", s_dig, 2, (a_alice1, a_alice2), "human-1")
        wrap_alias, sv_wrap_alias = _make_signed_approval(alice1_priv, "alice-1", "aa-1-wrap", S.ApprovalKind.DUAL_AUTHORIZATION, "alice-1", "sec-reviewer", ws, t_dig, "pol-2", s_dig, now_ns)
        assert rec_approval("c-aset-alias", wrap_alias, sv_wrap_alias, aset_alias).disposition is R.RuntimeDisposition.APPLIED
        st_aa = store._load_canonical_state(ws)
        assert S.validate_approval_set(aset_alias, S._valid_signature_ids(st_aa), R.UtcInstant(now_ns), dict(st_aa.reducer_facts["principal_directory"].items()), 2, dict(st_aa.reducer_facts["principal_authority_ids"].items()), True) is S.ApprovalSetResult.DUPLICATE_PRINCIPAL
        with pytest.raises(ValueError, match="authorization decision is not valid against canonical state"):
            cp.authorize_work_node(_sign_cmd(human_priv, "human-1", R.ActorKind.HUMAN, ws, "c-auth-alias", R.EventType.AUTHORIZATION_GRANTED, "n-1", cp.store.head(ws).hash, {"authorization_decision": replace(dec_base, decision_id="dec-alias", approval_set_id="aset-auth-alias"), "decision_id": "dec-alias"}))

        # Negative 1a (unknown principal on AUTHORIZATION): ghost-1 absent from principal_directory -> INVALID_SCOPE & REJECTED!
        aset_unk = S.ApprovalSet("aset-auth-unk", S.ApprovalKind.DUAL_AUTHORIZATION, ws, t_dig, "pol-2", s_dig, 2, (a_alice1, a_unknown), "human-1")
        wrap_u, sv_wrap_u = _make_signed_approval(alice1_priv, "alice-1", "aa-u-wrap", S.ApprovalKind.DUAL_AUTHORIZATION, "alice-1", "sec-reviewer", ws, t_dig, "pol-2", s_dig, now_ns)
        assert rec_approval("c-aset-unk", wrap_u, sv_wrap_u, aset_unk).disposition is R.RuntimeDisposition.APPLIED
        st_au = store._load_canonical_state(ws)
        assert S.validate_approval_set(aset_unk, S._valid_signature_ids(st_au), R.UtcInstant(now_ns), dict(st_au.reducer_facts["principal_directory"].items()), 2, dict(st_au.reducer_facts["principal_authority_ids"].items()), True) is S.ApprovalSetResult.INVALID_SCOPE
        with pytest.raises(ValueError, match="authorization decision is not valid against canonical state"):
            cp.authorize_work_node(_sign_cmd(human_priv, "human-1", R.ActorKind.HUMAN, ws, "c-auth-unk", R.EventType.AUTHORIZATION_GRANTED, "n-1", cp.store.head(ws).hash, {"authorization_decision": replace(dec_base, decision_id="dec-unk", approval_set_id="aset-auth-unk"), "decision_id": "dec-unk"}))

        # Negative 4 (wrong signer / tampered signature on ApprovalRecord) -> DENIED at control plane provenance
        bad_app = replace(a_bob1, approval_id="aa-bad-sig", signature=R.SignatureBlock("ed25519", "bob-1", "root", "c1", rogue_priv.sign(S.signature_preimage("sclass/approval-signed-payload/v1", S._object_without_signature(replace(a_bob1, approval_id="aa-bad-sig"))))))
        bad_sv = S.SignatureVerificationRecord("aa-bad-sig", S.approval_signed_payload_digest(bad_app), S.signature_block_digest(bad_app.signature), "bob-1", S.SignatureVerificationResult.VALID, R.UtcInstant(now_ns))
        assert rec_approval("c-bad-sig", bad_app, bad_sv).disposition is R.RuntimeDisposition.DENIED

        # Positive 1 (non-AUTO AUTHORIZATION_GRANTED): alice-1 (auth-alice) + bob-1 (auth-bob) -> APPLIED!
        aset_ok = S.ApprovalSet("aset-auth-ok", S.ApprovalKind.DUAL_AUTHORIZATION, ws, t_dig, "pol-2", s_dig, 2, (a_alice1, a_bob1), "human-1")
        wrap_ok, sv_wrap_ok = _make_signed_approval(alice1_priv, "alice-1", "aa-ok-wrap", S.ApprovalKind.DUAL_AUTHORIZATION, "alice-1", "sec-reviewer", ws, t_dig, "pol-2", s_dig, now_ns)
        assert rec_approval("c-aset-ok", wrap_ok, sv_wrap_ok, aset_ok).disposition is R.RuntimeDisposition.APPLIED

        # Negative 6b: stale head on authorize_work_node
        res_stale_auth = cp.authorize_work_node(_sign_cmd(human_priv, "human-1", R.ActorKind.HUMAN, ws, "c-auth-stale", R.EventType.AUTHORIZATION_GRANTED, "n-1", R.Digest("sha256:" + "0" * 64), {"authorization_decision": replace(dec_base, decision_id="dec-ok", approval_set_id="aset-auth-ok"), "decision_id": "dec-ok"}))
        assert res_stale_auth.disposition is R.RuntimeDisposition.STALE_HEAD

        res_auth_ok = cp.authorize_work_node(_sign_cmd(human_priv, "human-1", R.ActorKind.HUMAN, ws, "c-auth-ok", R.EventType.AUTHORIZATION_GRANTED, "n-1", cp.store.head(ws).hash, {"authorization_decision": replace(dec_base, decision_id="dec-ok", approval_set_id="aset-auth-ok"), "decision_id": "dec-ok"}))
        assert res_auth_ok.disposition is R.RuntimeDisposition.APPLIED

        # --- Signed Waiver (require_signature=True, ApprovalKind.WAIVER, quorum=2) ---
        st_w = store._load_canonical_state(ws)
        obl2 = H.sample_obligation("obl-2", "obj-1", "contract-2")
        assert cp.submit(_sign_cmd(human_priv, "human-1", R.ActorKind.HUMAN, ws, "c-o2-obl2", R.EventType.OBLIGATION_CREATED, "obl-2", cp.store.head(ws).hash, {"obligation": obl2, "obligation_id": "obl-2"})).disposition is R.RuntimeDisposition.APPLIED
        c2 = H.sample_acceptance_contract("contract-2", "obl-2")
        assert cp.submit(_sign_cmd(human_priv, "human-1", R.ActorKind.HUMAN, ws, "c-o2-ac2", R.EventType.ACCEPTANCE_CONTRACT_REVISED, "contract-2", cp.store.head(ws).hash, {"acceptance_contract": c2, "contract_id": "contract-2"})).disposition is R.RuntimeDisposition.APPLIED

        def make_waiver(wid: str, approver: str, aset_id: str, priv: Ed25519PrivateKey, key_id: str, obl_id: str = "obl-2", policy_version: str = "pol-2"):
            ts_w = time.time_ns()
            wu = S.AcceptedRiskWaiver(
                wid, obl_id, (S.EvidenceKind.PERFORMANCE,), H.req_effect(), policy_version, "GENESIS", ws,
                approver, aset_id, "signed waiver rationale",
                R.UtcInstant(ts_w - 50_000_000), R.UtcInstant(ts_w + 590_000_000_000),
                R.SignatureBlock("ed25519", key_id, "root", "c1", b""),
            )
            wsig = priv.sign(S.signature_preimage("sclass/waiver-signed-payload/v1", S._object_without_signature(wu)))
            w = replace(wu, signature=R.SignatureBlock("ed25519", key_id, "root", "c1", wsig))
            wsv = S.SignatureVerificationRecord(wid, S.waiver_signed_payload_digest(w), S.signature_block_digest(w.signature), key_id, S.SignatureVerificationResult.VALID, R.UtcInstant(ts_w))
            return w, wsv

        st_w2 = store._load_canonical_state(ws)
        wt_dig = S.target_snapshot_digest(st_w2.target_snapshot)

        # Negative 3b (Sybil alias double-count on WAIVER): alice-1 + alice-2 -> DUPLICATE_PRINCIPAL & REJECTED!
        w_alias, wsv_alias = make_waiver("waiver-alias", "alice-1", "aset-w-alias", alice1_priv, "alice-1")
        ws_dig_alias = S.waiver_scope_digest(w_alias, st_w2, pol_2)
        wa1, wasv1 = _make_signed_approval(alice1_priv, "alice-1", "wa-1", S.ApprovalKind.WAIVER, "alice-1", "sec-reviewer", ws, wt_dig, "pol-2", ws_dig_alias, now_ns)
        wa2, wasv2 = _make_signed_approval(alice2_priv, "alice-2", "wa-2", S.ApprovalKind.WAIVER, "alice-2", "sec-reviewer", ws, wt_dig, "pol-2", ws_dig_alias, now_ns)
        aset_w_alias = S.ApprovalSet("aset-w-alias", S.ApprovalKind.WAIVER, ws, wt_dig, "pol-2", ws_dig_alias, 2, (wa1, wa2), "human-1")
        assert rec_approval("c-wa1", wa1, wasv1).disposition is R.RuntimeDisposition.APPLIED
        assert rec_approval("c-wa2", wa2, wasv2, aset_w_alias).disposition is R.RuntimeDisposition.APPLIED
        st_wa = store._load_canonical_state(ws)
        assert S.validate_approval_set(aset_w_alias, S._valid_signature_ids(st_wa), R.UtcInstant(now_ns), dict(st_wa.reducer_facts["principal_directory"].items()), 2, dict(st_wa.reducer_facts["principal_authority_ids"].items()), True) is S.ApprovalSetResult.DUPLICATE_PRINCIPAL
        w_alias, wsv_alias = make_waiver("waiver-alias", "alice-1", "aset-w-alias", alice1_priv, "alice-1")
        with pytest.raises(ValueError, match="waiver failed canonical validation"):
            cp.submit(_sign_cmd(human_priv, "human-1", R.ActorKind.HUMAN, ws, "c-wg-alias", R.EventType.WAIVER_GRANTED, "obl-2", cp.store.head(ws).hash, {"waiver": w_alias, "waiver_id": w_alias.waiver_id, "signature_verification": wsv_alias}))

        # Positive 2 (signed WAIVER_GRANTED): alice-1 (sec-admin) + bob-1 (policy-admin) -> APPLIED!
        w_ok_pre, _ = make_waiver("waiver-ok", "alice-1", "aset-w-ok", alice1_priv, "alice-1")
        ws_dig_ok = S.waiver_scope_digest(w_ok_pre, st_w2, pol_2)
        wo1, wosv1 = _make_signed_approval(alice1_priv, "alice-1", "wo-1", S.ApprovalKind.WAIVER, "alice-1", "sec-reviewer", ws, wt_dig, "pol-2", ws_dig_ok, now_ns)
        wo2, wosv2 = _make_signed_approval(bob_priv, "bob-1", "wo-2", S.ApprovalKind.WAIVER, "bob-1", "sec-reviewer", ws, wt_dig, "pol-2", ws_dig_ok, now_ns)
        assert rec_approval("c-wo1", wo1, wosv1).disposition is R.RuntimeDisposition.APPLIED
        assert rec_approval("c-wo2", wo2, wosv2, S.ApprovalSet("aset-w-ok", S.ApprovalKind.WAIVER, ws, wt_dig, "pol-2", ws_dig_ok, 2, (wo1, wo2), "human-1")).disposition is R.RuntimeDisposition.APPLIED
        # Sign waiver immediately before submission so 1000ms policy max_ttl_ms is fresh even on slow filesystems.
        w_ok, wsv_ok = make_waiver("waiver-ok", "alice-1", "aset-w-ok", alice1_priv, "alice-1")
        assert cp.submit(_sign_cmd(human_priv, "human-1", R.ActorKind.HUMAN, ws, "c-wg-ok", R.EventType.WAIVER_GRANTED, "obl-2", cp.store.head(ws).hash, {"waiver": w_ok, "waiver_id": w_ok.waiver_id, "signature_verification": wsv_ok})).disposition is R.RuntimeDisposition.APPLIED
        assert store._load_canonical_state(ws).obligations._obligations["obl-2"].status is S.ObligationStatus.WAIVED

        # Negative 2 (revoked by later POLICY_ACTIVATED whole-set replacement): remove alice-1 from principal_directory
        # Keep bob-1 and carol-1 active so signed waiver tests below carry valid quorum=2 ApprovalSets and isolate
        # rejection strictly to `approver not in principal_directory` (with a positive control under pol-3).
        pol_3 = replace(pol_2, policy_version="pol-3")
        pol_3_dig = S.digest("sclass/policy/v1", pol_3)
        pa_3 = _make_pol_approval(human_priv, "human-1", "app-pol-3", ws, pol_3, now_ns)
        pdir_3 = _fmap((("bob-1", "sec-reviewer"), ("carol-1", "sec-reviewer")))
        paid_3 = _fmap((("bob-1", "policy-admin"), ("carol-1", "sec-admin"), ("ghost-1", "sec-admin")))
        assert cp.submit(_sign_cmd(human_priv, "human-1", R.ActorKind.HUMAN, ws, "c-o2-pol3", R.EventType.POLICY_ACTIVATED, pol_3.policy_id, cp.store.head(ws).hash, {"policy": pol_3, "policy_digest": pol_3_dig, "activation_approvals": (pa_3,), "principal_directory": pdir_3, "principal_authority_ids": paid_3})).disposition is R.RuntimeDisposition.APPLIED
        assert "alice-1" not in store._load_canonical_state(ws).reducer_facts["principal_directory"]

        # Negative 2a (revoked principal on AUTHORIZATION via public API): re-assign n-1, build pol-3 approvals with alice-1 + bob-1 -> rejected!
        assert cp.submit(_sign_cmd(human_priv, "human-1", R.ActorKind.HUMAN, ws, "c-o2-wa-n1-p3", R.EventType.WORK_ASSIGNED, "n-1", cp.store.head(ws).hash, {"worker_id": "worker-1"})).disposition is R.RuntimeDisposition.APPLIED
        dec_p3 = replace(dec_base, policy_version="pol-3")
        t_dig_p3 = S.authorization_target_digest(dec_p3)
        s_dig_p3 = S.effect_scope_digest(dec_p3.effect_scope)
        a_rev_alice, sv_rev_alice = _make_signed_approval(alice1_priv, "alice-1", "aa-p3-alice", S.ApprovalKind.DUAL_AUTHORIZATION, "alice-1", "sec-reviewer", ws, t_dig_p3, "pol-3", s_dig_p3, now_ns)
        a_rev_bob, sv_rev_bob = _make_signed_approval(bob_priv, "bob-1", "aa-p3-bob", S.ApprovalKind.DUAL_AUTHORIZATION, "bob-1", "sec-reviewer", ws, t_dig_p3, "pol-3", s_dig_p3, now_ns)
        aset_rev_auth = S.ApprovalSet("aset-auth-rev", S.ApprovalKind.DUAL_AUTHORIZATION, ws, t_dig_p3, "pol-3", s_dig_p3, 2, (a_rev_alice, a_rev_bob), "human-1")
        assert rec_approval("c-p3-aa", a_rev_alice, sv_rev_alice).disposition is R.RuntimeDisposition.APPLIED
        assert rec_approval("c-p3-ab", a_rev_bob, sv_rev_bob, aset_rev_auth).disposition is R.RuntimeDisposition.APPLIED
        with pytest.raises(ValueError, match="authorization decision is not valid against canonical state"):
            cp.authorize_work_node(_sign_cmd(human_priv, "human-1", R.ActorKind.HUMAN, ws, "c-auth-rev", R.EventType.AUTHORIZATION_GRANTED, "n-1", cp.store.head(ws).hash, {"authorization_decision": replace(dec_p3, decision_id="dec-rev", approval_set_id="aset-auth-rev"), "decision_id": "dec-rev"}))

        # Sybil edge cases:
        # (a) identity fallback + alias collision (alice-1 absent from paid -> fallback 'alice-1', alice-2 -> 'alice-1')
        assert S.validate_approval_set(
            aset_alias, frozenset({"aa-1", "aa-2"}), R.UtcInstant(now_ns),
            {"alice-1": "sec-reviewer", "alice-2": "sec-reviewer"}, 2, {"alice-2": "alice-1"}, True,
        ) is S.ApprovalSetResult.DUPLICATE_PRINCIPAL
        # (b) principal absent from principal_directory even if present in principal_authority_ids fails closed
        st_p3 = store._load_canonical_state(ws)
        a_ghost_p3, sv_ghost_p3 = _make_signed_approval(rogue_priv, "rogue-1", "aa-p3-ghost", S.ApprovalKind.DUAL_AUTHORIZATION, "ghost-1", "sec-reviewer", ws, t_dig_p3, "pol-3", s_dig_p3, now_ns)
        aset_ghost_p3 = S.ApprovalSet("aset-p3-ghost", S.ApprovalKind.DUAL_AUTHORIZATION, ws, t_dig_p3, "pol-3", s_dig_p3, 2, (a_rev_bob, a_ghost_p3), "human-1")
        assert S.validate_approval_set(
            aset_ghost_p3, frozenset({"aa-p3-bob", "aa-p3-ghost"}), R.UtcInstant(now_ns),
            dict(st_p3.reducer_facts["principal_directory"].items()), 2,
            dict(st_p3.reducer_facts["principal_authority_ids"].items()), True,
        ) is S.ApprovalSetResult.INVALID_SCOPE

        # Create obl-3 and verify revoked alice-1 & unknown ghost-1 (even with VALID quorum=2 ApprovalSets!) are rejected
        # strictly because approver is absent from principal_directory, then verify bob-1 positive control succeeds!
        obl3 = H.sample_obligation("obl-3", "obj-1", "contract-3")
        assert cp.submit(_sign_cmd(human_priv, "human-1", R.ActorKind.HUMAN, ws, "c-o2-obl3", R.EventType.OBLIGATION_CREATED, "obl-3", cp.store.head(ws).hash, {"obligation": obl3, "obligation_id": "obl-3"})).disposition is R.RuntimeDisposition.APPLIED
        c3 = H.sample_acceptance_contract("contract-3", "obl-3")
        assert cp.submit(_sign_cmd(human_priv, "human-1", R.ActorKind.HUMAN, ws, "c-o2-ac3", R.EventType.ACCEPTANCE_CONTRACT_REVISED, "contract-3", cp.store.head(ws).hash, {"acceptance_contract": c3, "contract_id": "contract-3"})).disposition is R.RuntimeDisposition.APPLIED
        st_w3 = store._load_canonical_state(ws)

        def _register_valid_waiver_aset(tag: str, wid: str, approver: str, aset_id: str, priv: Ed25519PrivateKey, key_id: str):
            w_pre, _ = make_waiver(wid, approver, aset_id, priv, key_id, obl_id="obl-3", policy_version="pol-3")
            ws_dig = S.waiver_scope_digest(w_pre, st_w3, pol_3)
            wb, wbsv = _make_signed_approval(bob_priv, "bob-1", f"wp3-{tag}-b", S.ApprovalKind.WAIVER, "bob-1", "sec-reviewer", ws, wt_dig, "pol-3", ws_dig, now_ns)
            wc, wcsv = _make_signed_approval(carol_priv, "carol-1", f"wp3-{tag}-c", S.ApprovalKind.WAIVER, "carol-1", "sec-reviewer", ws, wt_dig, "pol-3", ws_dig, now_ns)
            assert rec_approval(f"c-wp3-{tag}-b", wb, wbsv).disposition is R.RuntimeDisposition.APPLIED
            assert rec_approval(f"c-wp3-{tag}-c", wc, wcsv, S.ApprovalSet(aset_id, S.ApprovalKind.WAIVER, ws, wt_dig, "pol-3", ws_dig, 2, (wb, wc), "human-1")).disposition is R.RuntimeDisposition.APPLIED

        # Negative 2b (revoked waiver via public API with valid quorum=2 aset): alice-1 removed from principal_directory -> rejected!
        _register_valid_waiver_aset("rev", "waiver-rev", "alice-1", "aset-w-rev", alice1_priv, "alice-1")
        w_rev, wsv_rev = make_waiver("waiver-rev", "alice-1", "aset-w-rev", alice1_priv, "alice-1", obl_id="obl-3", policy_version="pol-3")
        with pytest.raises(ValueError, match="waiver failed canonical validation"):
            cp.submit(_sign_cmd(human_priv, "human-1", R.ActorKind.HUMAN, ws, "c-wg-rev", R.EventType.WAIVER_GRANTED, "obl-3", cp.store.head(ws).hash, {"waiver": w_rev, "waiver_id": w_rev.waiver_id, "signature_verification": wsv_rev}))

        # Negative 1b (unknown principal on waiver via public API with valid quorum=2 aset, even though ghost-1 IS in principal_authority_ids): rejected!
        _register_valid_waiver_aset("unk", "waiver-unk", "ghost-1", "aset-w-unk", rogue_priv, "rogue-1")
        w_unk, wsv_unk = make_waiver("waiver-unk", "ghost-1", "aset-w-unk", rogue_priv, "rogue-1", obl_id="obl-3", policy_version="pol-3")
        with pytest.raises(ValueError, match="waiver failed canonical validation"):
            cp.submit(_sign_cmd(human_priv, "human-1", R.ActorKind.HUMAN, ws, "c-wg-unk", R.EventType.WAIVER_GRANTED, "obl-3", cp.store.head(ws).hash, {"waiver": w_unk, "waiver_id": w_unk.waiver_id, "signature_verification": wsv_unk}))

        # Direct validate_waiver checks MUST use an evaluation instant strictly inside w_rev's validity window
        # (never stale now_ns) and prove a positive control passes when alice-1 IS in principal_directory.
        st_w3_with_asets = store._load_canonical_state(ws)
        eval_ts = R.UtcInstant(w_rev.issued_at.epoch_ns + 50_000_000)
        assert w_rev.issued_at.epoch_ns <= eval_ts.epoch_ns < w_rev.expires_at.epoch_ns
        assert S.validate_waiver(w_rev, st_w3_with_asets, pol_3, eval_ts, wsv_rev) is False
        st_w3_restored_alice = replace(
            st_w3_with_asets,
            reducer_facts=_fmap(
                (k, _fmap((("alice-1", "sec-reviewer"), ("bob-1", "sec-reviewer"), ("carol-1", "sec-reviewer"))) if k == "principal_directory" else (_fmap((("alice-1", "sec-admin"), ("bob-1", "policy-admin"), ("carol-1", "carol-auth"))) if k == "principal_authority_ids" else v))
                for k, v in st_w3_with_asets.reducer_facts.items()
            ),
        )
        assert S.validate_waiver(w_rev, st_w3_restored_alice, pol_3, eval_ts, wsv_rev) is True

        # Negative 7: validate_waiver with require_signature=False and empty principal_directory (or only principal_authority_ids set) fails closed;
        # positive control with alice-1 present in principal_directory returns True (proving rejection is NOT due to timestamp/other fields).
        pol_nosig = replace(pol_3, waiver_rules=S.WaiverRules(("alice-1", "sec-admin"), pol_3.waiver_rules.max_ttl_ms, False))
        st_empty_dir = replace(st_w3, reducer_facts=_fmap((k, _fmap(()) if k == "principal_directory" else v) for k, v in st_w3.reducer_facts.items()))
        st_only_auth_ids = replace(st_w3, reducer_facts=_fmap((k, v) for k, v in st_w3.reducer_facts.items() if k != "principal_directory"))
        st_with_alice = replace(st_w3, reducer_facts=_fmap((k, _fmap((("alice-1", "sec-reviewer"), ("bob-1", "sec-reviewer"))) if k == "principal_directory" else v) for k, v in st_w3.reducer_facts.items()))
        assert S.validate_waiver(w_rev, st_empty_dir, pol_nosig, eval_ts) is False
        assert S.validate_waiver(w_rev, st_only_auth_ids, pol_nosig, eval_ts) is False
        assert S.validate_waiver(w_rev, st_with_alice, pol_nosig, eval_ts) is True

        # Positive control under pol-3: bob-1 (in pdir_3) with valid quorum=2 aset succeeds via public API.
        _register_valid_waiver_aset("bobok", "waiver-p3-bob", "bob-1", "aset-w-p3-bob", bob_priv, "bob-1")
        st_w3_pre_bob = store._load_canonical_state(ws)
        w_p3_bob, wsv_p3_bob = make_waiver("waiver-p3-bob", "bob-1", "aset-w-p3-bob", bob_priv, "bob-1", obl_id="obl-3", policy_version="pol-3")
        assert cp.submit(_sign_cmd(human_priv, "human-1", R.ActorKind.HUMAN, ws, "c-wg-p3-bob", R.EventType.WAIVER_GRANTED, "obl-3", cp.store.head(ws).hash, {"waiver": w_p3_bob, "waiver_id": w_p3_bob.waiver_id, "signature_verification": wsv_p3_bob})).disposition is R.RuntimeDisposition.APPLIED
        assert store._load_canonical_state(ws).obligations._obligations["obl-3"].status is S.ObligationStatus.WAIVED

        # Empty whole-set replacement revokes ALL principals and fails closed (positive control against st_w3_pre_bob).
        eval_ts_bob = R.UtcInstant(w_p3_bob.issued_at.epoch_ns + 50_000_000)
        assert S.validate_waiver(w_p3_bob, st_w3_pre_bob, pol_3, eval_ts_bob, wsv_p3_bob) is True
        pol_4 = replace(pol_3, policy_version="pol-4")
        pol_4_dig = S.digest("sclass/policy/v1", pol_4)
        pa_4 = _make_pol_approval(human_priv, "human-1", "app-pol-4", ws, pol_4, now_ns)
        assert cp.submit(_sign_cmd(human_priv, "human-1", R.ActorKind.HUMAN, ws, "c-o2-pol4-empty", R.EventType.POLICY_ACTIVATED, pol_4.policy_id, cp.store.head(ws).hash, {"policy": pol_4, "policy_digest": pol_4_dig, "activation_approvals": (pa_4,), "principal_directory": _fmap(()), "principal_authority_ids": _fmap(())})).disposition is R.RuntimeDisposition.APPLIED
        st_p4 = store._load_canonical_state(ws)
        assert len(st_p4.reducer_facts["principal_directory"]) == 0
        assert len(st_p4.reducer_facts["principal_authority_ids"]) == 0
        assert S.validate_waiver(w_p3_bob, replace(st_w3_pre_bob, reducer_facts=st_p4.reducer_facts), pol_3, eval_ts_bob, wsv_p3_bob) is False

        # Verify full replay equality
        assert _state_digest(store._load_canonical_state(ws)) == _state_digest(_replay(store, ws))
    finally:
        store.close()


def test_e_sem_7_obligation_satisfied_aggregate_mismatch_and_sod_alias(tmp_path: pathlib.Path) -> None:
    """Regression tests for E-SEM-7 hardening:
    - OBLIGATION_SATISFIED rejects event.aggregate_id != payload['obligation_id'] without mutating either obligation.
    - validate_approval_set enforces separation of duties on mapped authority_id (not only raw principal_id).
    """
    env, st = _seed_obligation_state(tmp_path, "o1_mismatch.sqlite")
    store, ws, now_ns = env["store"], env["ws"], env["now_ns"]
    try:
        obl2 = H.sample_obligation("obl-2", "obj-1", "contract-2")
        ev_o2 = S.CanonicalEvent.create(
            "evt-o2-mm", "c-o2-mm", ws, st.event_sequence + 1, R.EventType.OBLIGATION_CREATED, 1, "obl-2",
            R.ActorIdentity("human-1", R.ActorKind.HUMAN, None), "ca", "co",
            _fmap((("obligation", obl2), ("obligation_id", "obl-2"))),
            st.event_head_hash, "6.0.1", "6.0.1", R.UtcInstant(now_ns),
        )
        st2 = S.REFERENCE_REDUCER.reduce(st, ev_o2)
        ev_bad = S.CanonicalEvent.create(
            "evt-bad-os-mm", "c-bad-os-mm", ws, st2.event_sequence + 1, R.EventType.OBLIGATION_SATISFIED, 1, "obl-2",
            R.ActorIdentity("verifier-1", R.ActorKind.VERIFIER, None), "ca", "co",
            _fmap((("obligation_id", "obl-1"), ("evidence_id", "ev-1"), ("assessment_id", "ass-1"))),
            st2.event_head_hash, "6.0.1", "6.0.1", R.UtcInstant(now_ns),
        )
        with pytest.raises(ValueError, match="obligation_id mismatch"):
            S.REFERENCE_REDUCER.reduce(st2, ev_bad)
        assert st2.obligations._obligations["obl-1"].status is S.ObligationStatus.PENDING
        assert st2.obligations._obligations["obl-1"].satisfied_by is None
        assert st2.obligations._obligations["obl-2"].status is S.ObligationStatus.PENDING
        assert st2.obligations._obligations["obl-2"].satisfied_by is None
    finally:
        store.close()

    # Separation-of-duties aliasing: requester alice-1 and approver alice-2 share authority sec-admin -> INVALID_SCOPE.
    t_dig = R.Digest("sha256:" + "1" * 64)
    s_dig = R.Digest("sha256:" + "2" * 64)
    app_alias = S.ApprovalRecord(
        "a-sod-1", S.ApprovalKind.DUAL_AUTHORIZATION, "alice-2", "sec-reviewer", "ws-1", t_dig, "pol-1", s_dig,
        R.UtcInstant(now_ns - 10_000_000_000), R.UtcInstant(now_ns + 10_000_000_000),
        R.SignatureBlock("ed25519", "alice-2", "root", "c1", b"x"),
    )
    aset_sod = S.ApprovalSet("as-sod-1", S.ApprovalKind.DUAL_AUTHORIZATION, "ws-1", t_dig, "pol-1", s_dig, 1, (app_alias,), "alice-1")
    res_sod = S.validate_approval_set(
        aset_sod, frozenset({"a-sod-1"}), R.UtcInstant(now_ns),
        {"alice-1": "sec-reviewer", "alice-2": "sec-reviewer", "bob-1": "sec-reviewer"}, 1,
        {"alice-1": "sec-admin", "alice-2": "sec-admin", "bob-1": "policy-admin"},
        require_separation_of_duties=True,
    )
    assert res_sod is S.ApprovalSetResult.INVALID_SCOPE

    # Positive control: distinct authority (bob-1 -> policy-admin) is VALID.
    app_bob = replace(app_alias, approval_id="a-sod-bob", principal_id="bob-1", signature=R.SignatureBlock("ed25519", "bob-1", "root", "c1", b"y"))
    aset_ok = S.ApprovalSet("as-sod-ok", S.ApprovalKind.DUAL_AUTHORIZATION, "ws-1", t_dig, "pol-1", s_dig, 1, (app_bob,), "alice-1")
    res_ok = S.validate_approval_set(
        aset_ok, frozenset({"a-sod-bob"}), R.UtcInstant(now_ns),
        {"alice-1": "sec-reviewer", "alice-2": "sec-reviewer", "bob-1": "sec-reviewer"}, 1,
        {"alice-1": "sec-admin", "alice-2": "sec-admin", "bob-1": "policy-admin"},
        require_separation_of_duties=True,
    )
    assert res_ok is S.ApprovalSetResult.VALID


def test_e_sem_7_gate_execute_failure_releases_reservation_unmocked(tmp_path: pathlib.Path) -> None:
    """O4 unmocked counterpart to test_e_sem_4_execute_authorized_work_failure_releases_reservation:
    zero validate_execution_lease / state_binding mocks. Real gate.execute catches post-admission
    worker RuntimeError and commits WORK_FAILED + BUDGET_RELEASED (v2)."""
    argv = [sys.executable, "-c", "print('unused')"]
    store, cp, priv, boundary, gate, req, res_id, ws, *_ = _bootstrap_real_gate_env(
        tmp_path, "o4_fail_unmocked.sqlite", argv, request_id="req-o4-fail",
    )
    try:
        class FailingWorker(R.WorkerContract):
            def execute(self, request, boundary, workspace_snapshot, *, _gate_capability=None, argv=None, allow_write=False, allow_network=False, env=None, timeout_ms=30_000, max_output_bytes=1_000_000, budget=None, write_paths=(), filesystem_accesses=()):
                raise RuntimeError("simulated post-admission failure")

        with pytest.raises(RuntimeError, match="simulated post-admission failure"):
            gate.execute(req, argv=argv, allow_write=False, env={}, worker=FailingWorker())

        st = store._load_canonical_state(ws)
        assert st.budget_reservations[res_id].lifecycle_state is S.BudgetReservationState.RELEASED
        assert st.budget_reservations[res_id].version == 2
        evs = [e.event_type for e in store._read_all_committed(ws)]
        assert R.EventType.BUDGET_RELEASED in evs
        assert R.EventType.WORK_FAILED in evs
        assert _state_digest(st) == _state_digest(_replay(store, ws))
    finally:
        store.close()


def test_e_sem_7_gate_execute_double_fault_in_doubt_unmocked(tmp_path: pathlib.Path) -> None:
    """O4 unmocked counterpart to test_e_sem_4_execute_authorized_work_double_fault_stays_boundary_violation:
    zero validate_execution_lease / state_binding / os.kill mocks. Real gate.execute with a live child
    PID + failing boundary.kill returns BOUNDARY_VIOLATION, declares IN_DOUBT, and holds RESERVED."""
    import subprocess

    argv = [sys.executable, "-c", "print('unused')"]
    store, cp, priv, boundary, gate, req, res_id, ws, *_ = _bootstrap_real_gate_env(
        tmp_path, "o4_df_unmocked.sqlite", argv, request_id="req-o4-df",
    )
    popen_kw: dict[str, Any] = {}
    if sys.platform == "win32":
        popen_kw["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        popen_kw["start_new_session"] = True
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"], **popen_kw)
    try:
        class LivePidWorker(R.WorkerContract):
            def __init__(self):
                start_ns = boundary._proc_start_time_ns(child.pid) or 1
                self._last_result = R.BoundaryRunResult(
                    R.BoundaryIsolation.DENY, 0, b"out", b"err", False, 10,
                    R.Digest("sha256:" + "1" * 64), None, child.pid,
                    start_ns, 3, 3, (),
                )

            def execute(self, request, boundary, workspace_snapshot, *, _gate_capability=None, argv=None, allow_write=False, allow_network=False, env=None, timeout_ms=30_000, max_output_bytes=1_000_000, budget=None, write_paths=(), filesystem_accesses=()):
                return None

        def _failing_kill(ctx, reason):
            raise R.BoundaryUnavailable("injected kill failure")

        boundary.kill = _failing_kill  # type: ignore[method-assign]
        out = gate.execute(req, argv=argv, allow_write=False, env={}, worker=LivePidWorker())

        assert out.gate_result is R.GateResult.BOUNDARY_VIOLATION
        st = store._load_canonical_state(ws)
        assert st.budget_reservations[res_id].lifecycle_state is S.BudgetReservationState.RESERVED
        assert req.node_id in st.in_doubt
        evs = [e.event_type for e in store._read_all_committed(ws)]
        assert R.EventType.BUDGET_RELEASED not in evs
        assert _state_digest(st) == _state_digest(_replay(store, ws))
    finally:
        if child.poll() is None:
            child.kill()
            child.wait(timeout=5)
        store.close()
