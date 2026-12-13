import dataclasses
import sys
from dataclasses import replace
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

sys.path.insert(0, str(Path(__file__).parents[2] / "20-RUNTIME"))
sys.path.insert(0, str(Path(__file__).parents[2] / "10-CONFORMANCE"))

import sclass_semantics_v6_0_1 as S
from test_sclass_v6_0_1_conformance import _assessment_release_fixture


def _real_release_fixture():
    """Upgrade _assessment_release_fixture with authentic kernel contracts, receipts, and assessments."""
    state, rel, policy = _assessment_release_fixture(1, 1)
    priv = Ed25519PrivateKey.generate()
    ts = state.target_snapshot
    ts_digest = S.target_snapshot_digest(ts)
    indep = S.IndependenceProfile(
        S.IndependenceLevel.STRONG,
        S.IndependenceLevel.STRONG,
        S.IndependenceLevel.STRONG,
        S.IndependenceLevel.STRONG,
        S.IndependenceLevel.STRONG,
    )
    req_ev = S.RequiredEvidence(
        requirement_key="req-0",
        evidence_kind=S.EvidenceKind.BEHAVIORAL,
        verifier_id="pytest-v1",
        min_independence=indep,
        freshness=(),
        mandatory=True,
        min_receipts=1,
    )
    contract = S.AcceptanceContract(
        contract_id="ac",
        obligation_id="o0",
        revision=1,
        required_evidence=(req_ev,),
        composition=S.EvidenceComposition(S.CompositionMode.ALL_OF, 0),
        waiver_rules=S.WaiverRules(("approver",), 1000, False),
        authored_by=S.Authority.USER,
    )
    state.acceptance_contracts = S.FrozenMap.from_items((("ac", contract),))
    dep_set_dig = S.dependency_map_digest(ts.dependency_digests)
    ev_payload = S.SignedEvidencePayload(
        serialization_version="1.0",
        signer_identity="pytest-v1",
        verification_step_id="step-0",
        evidence_kind=S.EvidenceKind.BEHAVIORAL,
        obligation_id="o0",
        requirement_key="req-0",
        observation_id="obs-0",
        target_snapshot_digest=ts_digest,
        objective_revision="o",
        acceptance_contract_revision=1,
        verification_plan_revision=1,
        dependency_set_digest=dep_set_dig,
        result_status=S.VerificationStatus.PASS,
        input_digest=S.Digest("sha256:" + "4" * 64),
        policy_digest=S.Digest("sha256:" + "5" * 64),
        artifact_digest=rel.artifact_digest,
        environment_digest=ts.environment_digest,
        tool_identity="pytest",
        tool_version="9.0.0",
        issued_at=S.UtcInstant(10),
        dependency_entries=(),
    )
    ev_sig_msg = S.signature_preimage("sclass/evidence-signed-payload/v1", (ev_payload,))
    ev_sig = S.SignatureBlock("ed25519", "verif-key-1", "root-1", "c1", priv.sign(ev_sig_msg))
    tmp_rec = S.EvidenceReceipt("", S.EvidenceKind.BEHAVIORAL, ev_payload, ev_sig)
    receipt = replace(tmp_rec, receipt_id=str(S.evidence_receipt_identity(tmp_rec)))
    old_ev = state.evidence["e0"]
    real_closure = S.EvidenceClosure(
        evidence_id=old_ev.evidence_id,
        obligation_id=old_ev.obligation_id,
        observation_ids=("obs-0",),
        workspace_snapshot_id=old_ev.workspace_snapshot_id,
        target_snapshot_digest=old_ev.target_snapshot_digest,
        workspace_hash=ts.workspace_state_digest,
        event_sequence=1,
        policy_version=old_ev.policy_version,
        objective_revision=old_ev.objective_revision,
        world_model_revision=old_ev.world_model_revision,
        verification_plan_revision=old_ev.verification_plan_revision,
        acceptance_contract_revision=old_ev.acceptance_contract_revision,
        verifier_config_digest=old_ev.verifier_config_digest,
        environment_digest=old_ev.environment_digest,
        dependency_set=old_ev.dependency_set,
        evidence_receipts=(receipt,),
        requirement_results=(),
        composition=contract.composition,
        verdict=S.ClosureVerdict.SATISFIED,
    )
    state.evidence = S.FrozenMap.from_items((("e0", real_closure),))
    state.reducer_facts = S.FrozenMap.from_items(
        (("verifier_profiles", S.FrozenMap.from_items((("pytest-v1", indep),))),)
    )

    dummy_sig = S.SignatureBlock("ed25519", "ass-key-1", "root-1", "c1", b"\x00" * 64)
    ass_stub = S.IndependentAssessment(
        assessment_id="a0",
        evidence_id="e0",
        policy_version="p",
        workspace_snapshot_id="s",
        assessment_version="1.0",
        assessor=S.ActorIdentity("assessor-1", S.ActorKind.HUMAN, None),
        independence_profile=indep,
        assessor_attestation_digest=S.Digest("sha256:" + "7" * 64),
        assessment_method=S.AssessmentMethod.AUTOMATED_RULE,
        input_digest=S.Digest("sha256:" + "0" * 64),
        target_snapshot_digest=ts_digest,
        artifact_digest=rel.artifact_digest,
        decision_policy_id="pol-dec-1",
        verdict=S.AssessmentVerdict.ACCEPT,
        rationale="Real release readiness verification",
        created_at=S.UtcInstant(50),
        signature=dummy_sig,
    )
    real_input_dig = S.assessment_input_digest(ass_stub, state)
    ass_with_input = replace(ass_stub, input_digest=real_input_dig)
    fields_no_sig = tuple(
        getattr(ass_with_input, f.name)
        for f in dataclasses.fields(type(ass_with_input))
        if f.name != "signature"
    )
    ass_sig = S.SignatureBlock(
        "ed25519",
        "ass-key-1",
        "root-1",
        "c1",
        priv.sign(S.signature_preimage("sclass/assessment-signed-payload/v1", fields_no_sig)),
    )
    assessment = replace(ass_with_input, signature=ass_sig)
    state.assessments = S.FrozenMap.from_items((("a0", assessment),))

    rec_verif = S.SignatureVerificationRecord(
        receipt.receipt_id,
        S.evidence_signed_payload_digest(receipt),
        S.signature_block_digest(receipt.signature),
        "verif-key-1",
        S.SignatureVerificationResult.VALID,
        S.UtcInstant(100),
    )
    ass_verif = S.SignatureVerificationRecord(
        "a0",
        S.assessment_signed_payload_digest(assessment),
        S.signature_block_digest(ass_sig),
        "ass-key-1",
        S.SignatureVerificationResult.VALID,
        S.UtcInstant(100),
    )
    state.signature_verification_records = S.FrozenMap.from_items(
        ((receipt.receipt_id, rec_verif), ("a0", ass_verif))
    )
    return state, rel, policy


def test_release_evaluation_produces_signed_ready_certificate():
    """Release Evaluation gate: verifies evaluate_release generates signed READY release certificate."""
    state, rel, policy = _real_release_fixture()

    # Evaluate release through authentic composition and digest verification
    eval_result = S.evaluate_release(state, rel, policy, S.UtcInstant(100))

    # Assert formal READY certificate
    assert eval_result.verdict is S.ReleaseVerdict.READY
    assert eval_result.release_id == rel.release_id
    assert eval_result.evaluation_digest is not None
    assert str(eval_result.evaluation_digest).startswith("sha256:")
    assert eval_result.evaluated_at == S.UtcInstant(100)
    assert "o0" in eval_result.derived_obligation_results
    assert eval_result.derived_obligation_results["o0"] == "SATISFIED"
    assert "a0" in eval_result.derived_assessment_results


def test_release_evaluation_blocks_unsatisfied_obligation():
    """Release Evaluation gate: blocks release when an obligation is not SATISFIED."""
    state, rel, policy = _real_release_fixture()

    # Set obligation to PENDING
    state.obligations._obligations["o0"].status = S.ObligationStatus.PENDING

    eval_result = S.evaluate_release(state, rel, policy, S.UtcInstant(100))
    assert eval_result.verdict is S.ReleaseVerdict.BLOCKED


def test_release_evaluation_blocks_unsatisfied_evidence():
    """Release Evaluation gate: blocks release when evidence closure verdict is not SATISFIED."""
    state, rel, policy = _real_release_fixture()

    # Set evidence verdict to UNSATISFIED
    state.evidence = S.FrozenMap.from_items(
        (("e0", replace(state.evidence["e0"], verdict=S.ClosureVerdict.UNSATISFIED)),)
    )

    eval_result = S.evaluate_release(state, rel, policy, S.UtcInstant(100))
    assert eval_result.verdict is S.ReleaseVerdict.BLOCKED


def test_release_evaluation_rejects_snapshot_mismatch_as_not_evaluable():
    """Release Evaluation gate: rejects mismatched acceptance snapshot as NOT_EVALUABLE."""
    state, rel, policy = _assessment_release_fixture(1, 1)
    bad_rel = replace(rel, acceptance_snapshot_digest=S.Digest("sha256:" + "0" * 64))

    eval_result = S.evaluate_release(state, bad_rel, policy, S.UtcInstant(100))
    assert eval_result.verdict is S.ReleaseVerdict.NOT_EVALUABLE


def test_release_evaluation_rejects_policy_version_mismatch():
    """Release Evaluation gate: rejects policy version mismatch as NOT_EVALUABLE."""
    state, rel, policy = _assessment_release_fixture(1, 1)
    bad_rel = replace(rel, release_policy_version="mismatched-policy-v999")

    eval_result = S.evaluate_release(state, bad_rel, policy, S.UtcInstant(100))
    assert eval_result.verdict is S.ReleaseVerdict.NOT_EVALUABLE
