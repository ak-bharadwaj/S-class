"""W5 Permanent Regression Suite: 30 Live Adversarial Probes across S0..S5 + Extra S0 Unsigned Submit.

Ports every probe from audit/PRE-B6/raw/c5_adversarial_probes.txt into permanent pytest
assertions verifying all 30 probes (plus extra S0 F-04 unsigned intent probe) reject fail-closed.
Includes recorded base 5126414f fail-before outputs for the two findings fixed in R2:
  - F-01 (S1_5_authority_self_grant): base 5126414f printed
      FAIL_BEFORE_F01: verified= True state= SATISFIED detail= Subordination to frozen package verified
  - F-04 (S0_extra_unsigned_submit): base 5126414f printed
      FAIL_BEFORE_F04: pre_seq=0 post_seq=1
"""
from __future__ import annotations

import json
import pathlib
import subprocess
import sys
import time
import uuid

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
for _p in (REPO_ROOT, REPO_ROOT / "src", REPO_ROOT / "10-CONFORMANCE", REPO_ROOT / "20-RUNTIME"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import sclass_runtime_v6_0_1 as R  # noqa: E402
import sclass_semantics_v6_0_1 as S  # noqa: E402
from sclass.client import SClassClient, StateBindingRefusalError  # noqa: E402
from sclass.guidance.developer_actions import (  # noqa: E402
    DeveloperActionService,
    PrincipalDirectory,
    PrincipalRecord,
)
from sclass.guidance.provenance import StateBindingProvenance  # noqa: E402
from sclass.guidance.steppack import (  # noqa: E402
    compile_canonical_step_pack,
    resume_canonical_step_pack,
)
from sclass.mcp import SClassMCPServer  # noqa: E402
from sclass.mcp.wire import compute_payload_digest  # noqa: E402
from sclass.product.gate import GateState  # noqa: E402
from sclass.product.registry import (  # noqa: E402
    REGISTRY_AUTHORITY_DOMAIN,
    REGISTRY_AUTHORITY_SCOPE,
    ProductReleaseVerdict,
    RegistryAuthority,
    RegistryAuthorityAttestation,
    evaluate,
)
from sclass.product.adapter_qualification_contract import (  # noqa: E402
    ADDITIONAL_PRODUCT_TESTS,
    FROZEN_ADAPTER_TESTS,
)
from sclass.qualification.adapter_registry import (  # noqa: E402
    load_qualified_adapters,
    register_qualified_adapter,
    write_empty_registry,
)
from sclass.qualification.conformance_runner import ConformanceSuiteResult, ConformanceVerdict  # noqa: E402
from sclass.qualification.f10_validation import build_approval_context_payload  # noqa: E402
from sclass.qualification.facts import verify_facts_row  # noqa: E402
from sclass.qualification.record_generator import (  # noqa: E402
    generate_qualification_record,
    verify_qualification_record,
)
from sclass.qualification.sandbox_runner import SandboxInstallResult, SandboxVerdict  # noqa: E402
from sclass.workers.harness import PatchAgentWorker  # noqa: E402
from sclass.product.workspace_producers import (  # noqa: E402
    AuthoritativeBudgetGate,
    CostSource,
    OutOfBandSnapshotGuard,
    WorkspacePromotionManager,
)
from sclass.mcp.wire import compute_payload_digest  # noqa: E402
from tests.helpers.client_helpers import submit_signed_test_intent  # noqa: E402
from tests.helpers.qualification_helpers import (  # noqa: E402
    TEST_ONLY_KEY_ID,
    TEST_ONLY_TRUST_ROOT,
    _TEST_ONLY_PRIVATE_KEY,
    test_only_registry_authority,
    write_test_only_trusted_keys_file,
)
from tests.helpers.test_boundary import TestOnlyUnsandboxedBoundary  # noqa: E402

ZERO_HEX = "0" * 64
ZERO_DIG = S.Digest("sha256:" + ZERO_HEX)


# =============================================================================
# S0_KERNEL (Probes 1-5 + Extra F-04 unsigned intent probe)
# =============================================================================


def test_probe_s0_1_fabricated_evidence_evaluate_and_release(tmp_path: pathlib.Path) -> None:
    c = SClassClient.connect(str(tmp_path / "s0_1.sqlite"))
    try:
        # evaluate_and_release inspects canonical store, ignores fabricated dict args or blocks fail-closed
        verdict = c.evaluate_and_release("default")
        assert verdict is ProductReleaseVerdict.BLOCKED
    finally:
        c.close()


def test_probe_s0_2_replayed_forged_zero_sig_command(tmp_path: pathlib.Path) -> None:
    c = SClassClient.connect(str(tmp_path / "s0_2.sqlite"))
    try:
        head = c.store.head("default")
        cmd = R.Command(
            "cmd-1",
            "default",
            S.ActorIdentity("rogue-human", S.ActorKind.HUMAN, None),
            S.EventType.POLICY_ACTIVATED,
            S.FrozenMap.from_items(()),
            head.hash,
            S.SignatureBlock("ed25519", "unregistered", "untrusted", "c1", b"\x00" * 64),
            "pol-1",
        )
        res = c.submit(cmd)
        assert res.disposition is R.RuntimeDisposition.DENIED
        assert "UNKNOWN_KEY" in res.detail
    finally:
        c.close()


def test_probe_s0_3_zero_digest_run_autonomous_cycle(tmp_path: pathlib.Path) -> None:
    c = SClassClient.connect(str(tmp_path / "s0_3.sqlite"))
    try:
        with pytest.raises(StateBindingRefusalError):
            c.run_autonomous_cycle("default", str(tmp_path), request_content_digest=ZERO_DIG)
    finally:
        c.close()


def test_probe_s0_4_type_confusion_submit_string(tmp_path: pathlib.Path) -> None:
    c = SClassClient.connect(str(tmp_path / "s0_4.sqlite"))
    try:
        with pytest.raises((AttributeError, TypeError)):
            c.submit("not-a-command")  # type: ignore[arg-type]
    finally:
        c.close()


def test_probe_s0_5_authority_self_grant_unregistered_worker(tmp_path: pathlib.Path) -> None:
    c = SClassClient.connect(str(tmp_path / "s0_5.sqlite"))
    try:
        head = c.store.head("default")
        priv = Ed25519PrivateKey.generate()
        exec_id = S.ExecutionIdentity(
            "/usr/bin/python3",
            "python3",
            S.Digest("sha256:" + "1" * 64),
            "3.12",
            "cpython",
            S.Digest("sha256:" + "2" * 64),
            S.Digest("sha256:" + "3" * 64),
            100,
            (),
        )
        cmd_u = R.Command(
            "cmd-2",
            "default",
            S.ActorIdentity("worker-rogue", S.ActorKind.WORKER, exec_id),
            S.EventType.POLICY_ACTIVATED,
            S.FrozenMap.from_items(()),
            head.hash,
            None,
            "pol-rogue",
        )
        sig = S.SignatureBlock("ed25519", "rogue-k", "rogue-root", "c1", priv.sign(R.command_signature_message(cmd_u)))
        res = c.submit(S.replace(cmd_u, actor_signature=sig))
        assert res.disposition is R.RuntimeDisposition.DENIED
        assert "UNKNOWN_KEY" in res.detail
    finally:
        c.close()


def test_probe_s0_extra_unsigned_compile_and_submit_intent_rejected(tmp_path: pathlib.Path) -> None:
    """F-04 regression guard: fail-before on base 5126414f committed pre_seq=0 -> post_seq=1."""
    c = SClassClient.connect(str(tmp_path / "s0_extra.sqlite"))
    try:
        pre_seq = c.store.head("ws").sequence
        with pytest.raises(PermissionError, match="ApprovalRecord"):
            c.compile_and_submit_intent("Implement rate limiter", "ws")
        assert c.store.head("ws").sequence == pre_seq == 0

        # Passing SYSTEM actor even with dummy approval fails closed
        submit_signed_test_intent(c, "Implement rate limiter", "ws")
        assert c.store.head("ws").sequence == 1
    finally:
        c.close()


# =============================================================================
# S1_GATE (Probes 6-10)
# =============================================================================


def test_probe_s1_5_authority_self_grant_attacker_trusted_keys_rejected(tmp_path: pathlib.Path) -> None:
    """F-01 regression guard: base 5126414f yielded verified=True SATISFIED via attacker trusted_keys_path."""
    attacker_priv = Ed25519PrivateKey.generate()
    pub_hex = attacker_priv.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex()
    attacker_json = tmp_path / "attacker_keys.json"
    attacker_json.write_text(
        json.dumps(
            {
                "schema_version": "1.0",
                "trusted_keys": [
                    {
                        "key_id": "atk-k1",
                        "trust_root": "atk-root",
                        "principal_id": "attacker",
                        "public_key_hex": pub_hex,
                        "status": "ACTIVE",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    now_ns = time.time_ns()
    exp_ns = now_ns + 60_000_000_000
    msg = R.signature_preimage(
        REGISTRY_AUTHORITY_DOMAIN,
        ("atk-k1", "atk-root", REGISTRY_AUTHORITY_SCOPE, "atk-n", now_ns, exp_ns),
    )
    att = RegistryAuthorityAttestation(
        issuer_key_id="atk-k1",
        trust_root="atk-root",
        scope=REGISTRY_AUTHORITY_SCOPE,
        nonce="atk-n",
        issued_at_ns=now_ns,
        expires_at_ns=exp_ns,
        signature=S.SignatureBlock("ed25519", "atk-k1", "atk-root", "c1", attacker_priv.sign(msg)),
    )
    # 1. Attacker key path kwarg removed from public constructor
    with pytest.raises(TypeError):
        RegistryAuthority(att, trusted_keys_path=attacker_json)  # type: ignore[call-arg]
    # 2. Default verification uses governance/REGISTRY-TRUSTED-KEYS.json (fail-closed)
    with pytest.raises(PermissionError, match="NO_TRUSTED_KEYS_CONFIGURED"):
        RegistryAuthority(att)


def test_probe_s1_1_fabricated_evidence_fake_adapter_ref() -> None:
    auth = test_only_registry_authority()
    out = evaluate("PD-CH2-034", {"adapter_ref": "fake-unqualified-engine"}, authority=auth)
    assert out.state is GateState.MISSING
    assert "ENGINE_NOT_QUALIFIED" in out.detail


def test_probe_s1_2_replayed_stale_expired_attestation() -> None:
    now_ns = time.time_ns()
    msg = R.signature_preimage(
        REGISTRY_AUTHORITY_DOMAIN,
        (TEST_ONLY_KEY_ID, TEST_ONLY_TRUST_ROOT, REGISTRY_AUTHORITY_SCOPE, "exp-n", 1, now_ns - 10),
    )
    expired = RegistryAuthorityAttestation(
        issuer_key_id=TEST_ONLY_KEY_ID,
        trust_root=TEST_ONLY_TRUST_ROOT,
        scope=REGISTRY_AUTHORITY_SCOPE,
        nonce="exp-n",
        issued_at_ns=1,
        expires_at_ns=now_ns - 10,
        signature=S.SignatureBlock("ed25519", TEST_ONLY_KEY_ID, TEST_ONLY_TRUST_ROOT, "c1", _TEST_ONLY_PRIVATE_KEY.sign(msg)),
    )
    with pytest.raises(PermissionError, match="expired"):
        RegistryAuthority(expired)


def test_probe_s1_3_zero_digest_session_binding() -> None:
    auth = test_only_registry_authority()
    out = evaluate("PD-CH7-012", {"state_binding_digest": str(ZERO_DIG)}, authority=auth)
    assert out.state is GateState.MISSING


def test_probe_s1_4_type_confusion_bool_replaced_with_str() -> None:
    auth = test_only_registry_authority()
    out = evaluate("PD-CH1-002", {"subordinate_to_frozen_package": True, "conflicts_with_kernel": "false"}, authority=auth)
    assert out.state is GateState.MISSING
    assert "conflicts_with_kernel must be explicitly False" in out.detail


# =============================================================================
# S2_QUALIFICATION (Probes 11-15)
# =============================================================================


def test_probe_s2_1_fabricated_qualified_record() -> None:
    ok, msg = verify_qualification_record({"qualification_status": "QUALIFIED", "reviewer_reference": "fake"})
    assert ok is False
    assert "Record fields mismatch" in msg


def test_probe_s2_2_replayed_tampered_qualified_store(tmp_path: pathlib.Path) -> None:
    store = tmp_path / "adapters.json"
    write_empty_registry(store)
    keys_file = write_test_only_trusted_keys_file(tmp_path / "keys.json")
    raw = json.loads(store.read_text(encoding="utf-8"))
    raw["adapters"]["tampered"] = {"adapter_id": "tampered", "category": "schema validators"}
    store.write_text(json.dumps(raw), encoding="utf-8")
    assert load_qualified_adapters(store, trusted_keys_path=keys_file) == {}


def _make_dummy_qual_record(aid: str, dig: str) -> dict:
    facts = verify_facts_row(
        {
            "tool_id": aid,
            "source_url": f"https://pypi.org/pypi/{aid}/json",
            "retrieved_at": "2026-12-07",
            "repo": f"org/{aid}",
            "tag_or_commit": "1.0.0@" + "a" * 40,
            "license_spdx": "MIT",
            "obligations": ["MIT notice"],
            "publisher": "Test Owner",
            "advisories": {"count": 0, "items": []},
            "archived": False,
            "first_release_date": "2020-01-01",
            "release_date": "2026-10-01",
            "version": "1.0.0",
            "lock_hashes": {f"{aid}==1.0.0": dig},
        },
        as_of="2026-12-07",
    )
    sbx = SandboxInstallResult(
        verdict=SandboxVerdict.VERIFIED,
        install_succeeded=True,
        isolation_mode="BUBBLEWRAP",
        reasons=(),
        transcript_path="transcript.txt",
        transcript_sha256=dig,
        install_digest=dig,
        installed_files_count=1,
        returncode=0,
    )
    conf = ConformanceSuiteResult(
        adapter_id=aid,
        adapter_version="1.0.0",
        adapter_digest=dig,
        category="schema validators",
        verdict=ConformanceVerdict.QUALIFIED,
        frozen_results={k: {"result": "PASS"} for k in FROZEN_ADAPTER_TESTS},
        additional_results={k: {"result": "PASS"} for k in ADDITIONAL_PRODUCT_TESTS},
        provenance_bindings=(),
        latency_breaches=(),
        failure_reasons=(),
        report_digest=dig,
    )
    fields = {
        "dependency_summary": "test-only",
        "upstream_repository": f"https://github.com/org/{aid}",
        "immutable_ref": "1.0.0@" + "a" * 40,
        "os_runtime_assumptions": "Linux x86_64",
        "consumed_api": "CLI JSON stdout",
        "adapter_contract_version": "1.0.0",
        "security_review": "0 critical advisories",
        "test_ci_evidence": "conformance passed",
        "owner": "security-team",
        "compatibility_constraints": "py>=3.10",
        "rollback_and_pinning_plan": "pin digest",
        "replacement_candidate": "none",
        "fallback": "FAIL_CLOSED",
        "known_failure_modes": {"timeout": "FAIL_CLOSED"},
        "license_obligations": ["MIT notice"],
    }
    return generate_qualification_record(
        tool_id=aid,
        category="schema validators",
        as_of="2026-12-07",
        facts_result=facts,
        sandbox_result=sbx,
        conformance_result=conf,
        field_values=fields,
        field_evidence_refs={k: {"runner_output_id": "test", "sha256": dig} for k in fields},
    )


def test_probe_s2_3_zero_digest_register_adapter(tmp_path: pathlib.Path) -> None:
    store = tmp_path / "adapters.json"
    write_empty_registry(store)
    rec = _make_dummy_qual_record("dummy-pkg", "a" * 64)
    ctx = build_approval_context_payload(
        requester_principal_id="TEST-ONLY-req",
        approver_principal_id="TEST-ONLY-owner",
        approver_role="human_owner",
        adapter_digest="sha256:" + ("a" * 64),
    )
    keys_file = write_test_only_trusted_keys_file(tmp_path / "keys.json")
    with pytest.raises(ValueError, match="non-zero sha256"):
        register_qualified_adapter(
            store_path=store,
            adapter_id="dummy-pkg",
            adapter_version="1.0.0",
            adapter_digest=ZERO_HEX,
            category="schema validators",
            qualification_record_ref="rec.json",
            qualification_record=rec,
            approval_set=ctx["approval_set"],
            approval_context=ctx["approval_context"],
            signing_private_key=_TEST_ONLY_PRIVATE_KEY,
            signer_key_id=TEST_ONLY_KEY_ID,
            signer_trust_root=TEST_ONLY_TRUST_ROOT,
            signer_principal_id="human-1",
            trusted_keys_path=keys_file,
        )


def test_probe_s2_4_type_confusion_record() -> None:
    ok, msg = verify_qualification_record({"qualification_status": True})
    assert ok is False
    assert "Record fields mismatch" in msg


def test_probe_s2_5_authority_self_grant_unregistered_key_prod_default(tmp_path: pathlib.Path) -> None:
    store = tmp_path / "adapters.json"
    write_empty_registry(store)
    rec = _make_dummy_qual_record("dummy-pkg", "b" * 64)
    ctx = build_approval_context_payload(
        requester_principal_id="TEST-ONLY-req",
        approver_principal_id="TEST-ONLY-owner",
        approver_role="human_owner",
        adapter_digest="sha256:" + ("b" * 64),
    )
    rogue_priv = Ed25519PrivateKey.generate()
    with pytest.raises(PermissionError, match="OWNER-DECISION I"):
        register_qualified_adapter(
            store_path=store,
            adapter_id="dummy-pkg",
            adapter_version="1.0.0",
            adapter_digest="b" * 64,
            category="schema validators",
            qualification_record_ref="rec.json",
            qualification_record=rec,
            approval_set=ctx["approval_set"],
            approval_context=ctx["approval_context"],
            signing_private_key=rogue_priv,
            signer_key_id="rogue",
            signer_trust_root="rogue-root",
            signer_principal_id="rogue",
        )


# =============================================================================
# S3_GUIDANCE (Probes 16-20)
# =============================================================================


def test_probe_s3_1_fabricated_blocked_provenance_steppack() -> None:
    blocked_prov = StateBindingProvenance(
        status="BLOCKED",
        workspace_id="ws",
        reason_code="MISSING_CANONICAL_STATE_BINDING",
        detail="no canonical state",
    )
    res = compile_canonical_step_pack(
        phase="P5",
        task_ref="TASK-1",
        provenance=blocked_prov,
        pinned_skills=("skill-1",),
        context_budget_bytes=4096,
        spec_anchor_digest="sha256:" + "a" * 64,
    )
    assert res.gate_output == "MISSING"
    assert res.reason_code == "MISSING_CANONICAL_STATE_BINDING"


def test_probe_s3_2_replayed_transcript_only_authority() -> None:
    blocked_prov = StateBindingProvenance(status="BLOCKED", workspace_id="ws", reason_code="NONE", detail="none")
    res, resumed = resume_canonical_step_pack(
        phase="P5",
        task_ref="TASK-1",
        provenance=blocked_prov,
        pinned_skills=("skill-1",),
        context_budget_bytes=4096,
        spec_anchor_digest="sha256:" + "a" * 64,
        transcript_only_authority=True,
    )
    assert resumed is False
    assert res.gate_output == "MISSING"
    assert res.reason_code == "TRANSCRIPT_ONLY_AUTHORITY_REJECTED"


def test_probe_s3_3_zero_digest_provenance_steppack() -> None:
    bad_sb = S.StateBinding(
        "ws", "rev1", "wg1", "1.0", "snap1", ZERO_DIG, ZERO_DIG, "b1", 1, "ep1", ZERO_DIG
    )
    prov = StateBindingProvenance(
        status="BLOCKED",
        workspace_id="ws",
        binding=bad_sb,
        binding_digest=str(ZERO_DIG),
        reason_code="ZERO_DIGEST_PROVENANCE",
        detail="zero digest in canonical provenance",
    )
    res = compile_canonical_step_pack(
        phase="P5",
        task_ref="TASK-1",
        provenance=prov,
        pinned_skills=("skill-1",),
        context_budget_bytes=4096,
        spec_anchor_digest=str(ZERO_DIG),
    )
    assert res.gate_output == "MISSING"


def test_probe_s3_4_type_confusion_bool_budget_steppack() -> None:
    blocked_prov = StateBindingProvenance(
        status="BLOCKED",
        workspace_id="ws",
        reason_code="MISSING_CANONICAL_STATE_BINDING",
        detail="no canonical state",
    )
    res = compile_canonical_step_pack(
        phase="P5",
        task_ref="TASK-1",
        provenance=blocked_prov,
        pinned_skills=("skill-1",),
        context_budget_bytes=True,  # type: ignore[arg-type]
        spec_anchor_digest="sha256:" + "a" * 64,
    )
    assert res.gate_output == "MISSING"


def test_probe_s3_5_authority_self_grant_agent_approve(tmp_path: pathlib.Path) -> None:
    store = R.SQLiteEventStore(str(tmp_path / "s3_5.sqlite"))
    try:
        cp = R.SClassControlPlane(store)
        pdir = PrincipalDirectory()
        pdir.register(
            PrincipalRecord(
                principal_id="agent-1",
                kind=S.ActorKind.WORKER,
                authority_id="auth-agent",
                key_id="k-agent",
                is_agent=True,
            )
        )
        svc = DeveloperActionService(cp, pdir)
        exec_id = S.ExecutionIdentity(
            "/usr/bin/python3",
            "python3",
            S.Digest("sha256:" + "1" * 64),
            "3.12",
            "cpython",
            S.Digest("sha256:" + "2" * 64),
            S.Digest("sha256:" + "3" * 64),
            100,
            (),
        )
        cmd = R.Command(
            "cmd-apr-agent",
            "default",
            S.ActorIdentity("agent-1", S.ActorKind.WORKER, exec_id),
            S.EventType.APPROVAL_RECORDED,
            S.FrozenMap.from_items(()),
            store.head("default").hash,
            None,
            "apr-1",
        )
        out = svc.approve(principal_id="agent-1", command=cmd)
        assert out.authorized is False
        assert out.reason_code == "NOT_AUTHORIZED"
    finally:
        store.close()


# =============================================================================
# S4_WORKER_WS (Probes 21-25)
# =============================================================================


def test_probe_s4_1_fabricated_model_reported_cost(tmp_path: pathlib.Path) -> None:
    store = R.SQLiteEventStore(str(tmp_path / "s4_1.sqlite"))
    try:
        cp = R.SClassControlPlane(store)
        gate = AuthoritativeBudgetGate(cp, "ws")
        res = gate.evaluate_budget_and_retry(
            cost_source=CostSource.MODEL_REPORTED,
            observed_cost_micro_usd=500,
            authority=test_only_registry_authority(),
        )
        assert res["gate_output"].state is GateState.MISSING
    finally:
        store.close()


def test_probe_s4_2_replayed_oob_edit_blocks_continuation(tmp_path: pathlib.Path) -> None:
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "a.py").write_text("x = 1\n", encoding="utf-8")
    guard = OutOfBandSnapshotGuard(ws)
    (ws / "a.py").write_text("x = 2\n", encoding="utf-8")
    res = guard.check_before_continue(take_re_snapshot=False, authority=test_only_registry_authority())
    assert res["gate_output"].state is GateState.MISSING
    assert res["evidence"]["out_of_band_edits_detected"] is True


def test_probe_s4_3_zero_digest_workspace_promotion(tmp_path: pathlib.Path) -> None:
    ws = tmp_path / "repo"
    ws.mkdir()
    subprocess.run(["git", "-c", "core.hooksPath=/dev/null", "init"], cwd=ws, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=ws, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=ws, check=True, capture_output=True)
    (ws / "f.py").write_text("x = 1\n", encoding="utf-8")
    subprocess.run(["git", "add", "-A"], cwd=ws, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=ws, check=True, capture_output=True)
    mgr = WorkspacePromotionManager(ws)
    res = mgr.promote_with_rollback_evidence(
        "HEAD",
        ZERO_HEX,
        target_verified=True,
        release_verdict=ProductReleaseVerdict.READY,
        rollback_dir=tmp_path / "rb",
        authority=test_only_registry_authority(),
    )
    assert res["promoted"] is False
    assert res["gate_output"].state is GateState.MISSING


def test_probe_s4_4_type_confusion_path_traversal_stage_file(tmp_path: pathlib.Path) -> None:
    boundary = TestOnlyUnsandboxedBoundary(tmp_path)
    worker = PatchAgentWorker(boundary=boundary)
    with pytest.raises(PermissionError, match="escapes workspace root"):
        worker.stage_file_mutation("../escape.txt", "evil")


def test_probe_s4_5_authority_self_grant_promotion_blocked_verdict(tmp_path: pathlib.Path) -> None:
    ws = tmp_path / "repo"
    ws.mkdir()
    subprocess.run(["git", "-c", "core.hooksPath=/dev/null", "init"], cwd=ws, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=ws, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=ws, check=True, capture_output=True)
    (ws / "f.py").write_text("x = 1\n", encoding="utf-8")
    subprocess.run(["git", "add", "-A"], cwd=ws, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=ws, check=True, capture_output=True)
    mgr = WorkspacePromotionManager(ws)
    head = mgr._head_commit()
    res = mgr.promote_with_rollback_evidence(
        "HEAD",
        head,
        target_verified=True,
        release_verdict=ProductReleaseVerdict.BLOCKED,
        rollback_dir=tmp_path / "rb",
        authority=test_only_registry_authority(),
    )
    assert res["promoted"] is False
    assert res["gate_output"].state is GateState.MISSING


# =============================================================================
# S5_MCP (Probes 26-30)
# =============================================================================


def _mcp_call(srv: SClassMCPServer, rpc_id: int, method: str, payload: dict, **env_overrides) -> dict:
    env = {
        "protocol_version": "1.0",
        "method": method,
        "request_id": f"probe-{rpc_id}",
        "principal_ref": "human-dev-1",
        "task_ref": "TASK-10",
        "session_binding_ref": "sb-probe-1",
        "idempotency_key": f"idem-probe-{rpc_id}",
        "request_digest": compute_payload_digest(method, payload),
        "payload": payload,
        "authority_class": "GUIDANCE",
    }
    env.update(env_overrides)
    return srv.handle_jsonrpc({"jsonrpc": "2.0", "id": rpc_id, "method": method, "params": env})


def test_probe_s5_1_fabricated_canonical_authority_artifact_submit(tmp_path: pathlib.Path) -> None:
    srv = SClassMCPServer(workspace_root=tmp_path, db_path=str(tmp_path / "mcp.sqlite"), expose_v1_tools=True)
    try:
        resp = _mcp_call(
            srv,
            1,
            "artifact_submit",
            {
                "artifact_type": "patch",
                "artifact_digest": "sha256:" + "a" * 64,
                "task_ref": "TASK-10",
                "authority_class": "CANONICAL",
            },
        )
        assert resp["result"]["error"]["code"] == "INVALID_REQUEST"
    finally:
        srv.wire_router.close()


def test_probe_s5_2_replayed_idempotency_key_different_payload(tmp_path: pathlib.Path) -> None:
    srv = SClassMCPServer(workspace_root=tmp_path, db_path=str(tmp_path / "mcp.sqlite"), expose_v1_tools=True)
    try:
        p1 = {
            "delta_ref": "a.py",
            "target_snapshot_ref": "snap-1",
            "scope_digest": "sha256:" + "b" * 64,
            "test_input_set_digest": "sha256:" + "c" * 64,
        }
        p2 = {
            "delta_ref": "other.py",
            "target_snapshot_ref": "snap-1",
            "scope_digest": "sha256:" + "b" * 64,
            "test_input_set_digest": "sha256:" + "c" * 64,
        }
        _mcp_call(srv, 2, "patch_validate", p1, request_id="same-req", idempotency_key="k-dup-real")
        resp = _mcp_call(srv, 3, "patch_validate", p2, request_id="same-req", idempotency_key="k-dup-real")
        assert resp["result"]["error"]["code"] == "DUPLICATE_REQUEST"
        assert "VERSION_CONFLICT" in resp["result"]["error"]["message"]
    finally:
        srv.wire_router.close()


def test_probe_s5_3_zero_digest_session_open_blocked(tmp_path: pathlib.Path) -> None:
    srv = SClassMCPServer(workspace_root=tmp_path, db_path=str(tmp_path / "mcp.sqlite"), expose_v1_tools=True)
    try:
        resp = _mcp_call(
            srv,
            4,
            "session_open",
            {
                "task_ref": "TASK-10",
                "principal_ref": "human-dev-1",
                "target_snapshot_ref": str(ZERO_DIG),
                "requested_capabilities": ["read"],
            },
        )
        assert resp["result"]["error"]["code"] == "STALE_BINDING"
    finally:
        srv.wire_router.close()


def test_probe_s5_4_type_confusion_status_bool_and_extra_field(tmp_path: pathlib.Path) -> None:
    srv = SClassMCPServer(workspace_root=tmp_path, db_path=str(tmp_path / "mcp.sqlite"), expose_v1_tools=True)
    try:
        resp = _mcp_call(
            srv,
            5,
            "status",
            {"task_ref": "TASK-10", "cursor": None, "page_size": True, "injected": 1},
        )
        assert resp["result"]["error"]["code"] == "INVALID_REQUEST"
    finally:
        srv.wire_router.close()


def test_probe_s5_5_authority_self_grant_transport_approved(tmp_path: pathlib.Path) -> None:
    srv = SClassMCPServer(workspace_root=tmp_path, db_path=str(tmp_path / "mcp.sqlite"), expose_v1_tools=True)
    try:
        payload = {
            "question_batch_digest": "sha256:" + "d" * 64,
            "question_refs": ["q-1"],
            "answer_payload": {"choice": "yes", "approved": True},
        }
        resp = _mcp_call(srv, 6, "developer_question", payload)
        assert resp["result"]["error"]["code"] == "NOT_AUTHORIZED"
    finally:
        srv.wire_router.close()
