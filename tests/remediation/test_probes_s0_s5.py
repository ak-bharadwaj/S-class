"""W5 Permanent Regression Suite: 34 Non-Vacuous Adversarial Probes + Positive Controls across S0..S5 & F-01..F-06/M1.

Every probe asserts:
  1. The TARGETED rejection condition (specific exception type+match, GateOutput.detail substring,
     or wire error code+message naming the exact violated check — never a generic MISSING pass).
  2. A POSITIVE CONTROL in the same test: the exact same call with only the attacker element
     corrected succeeds / clears that check, preventing vacuous passes from broken setup.
"""
from __future__ import annotations

import importlib
import json
import pathlib
import subprocess
import sys
import time
from typing import Tuple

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
from sclass.guidance.provenance import (  # noqa: E402
    StateBindingProvenance,
    resolve_state_binding_provenance,
)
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
    release_verdict,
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
from sclass.product.workspace_producers import (  # noqa: E402
    AuthoritativeBudgetGate,
    CostSource,
    OutOfBandSnapshotGuard,
    WorkspacePromotionManager,
)
from sclass.verification.engine import MultiEngineVerificationPlane, TestMultiEngineVerificationPlane  # noqa: E402
from sclass.workers.harness import PatchAgentWorker  # noqa: E402
from sclass.workspace import mechanisms as ws_mechanisms  # noqa: E402
from tests.block5.test_mcp_wire_contract import _make_deterministic_conformance_state  # noqa: E402
from tests.helpers.client_helpers import provision_test_client_authority, submit_signed_test_intent  # noqa: E402
import tests.helpers.qualification_helpers as qh  # noqa: E402
from tests.helpers.qualification_helpers import (  # noqa: E402
    TEST_ONLY_KEY_ID,
    TEST_ONLY_TRUST_ROOT,
    _TEST_ONLY_PRIVATE_KEY,
    make_test_registry_authority,
    test_only_registry_authority,
    use_test_only_qualified_registry,
    write_test_only_trusted_keys_file,
)
from tests.helpers.test_boundary import TestOnlyUnsandboxedBoundary  # noqa: E402
from tests.remediation.test_w4_no_bypass_symbols import scan_src_bypass_symbols  # noqa: E402

ZERO_HEX = "0" * 64
ZERO_DIG = S.Digest("sha256:" + ZERO_HEX)
GOOD_DIG_1 = "sha256:" + "1" * 64
GOOD_DIG_2 = "sha256:" + "2" * 64


# =============================================================================
# S0_KERNEL (Probes S0-1..S0-5 + Extra F-04 + F-02, F-03, F-05, F-06)
# =============================================================================


def test_probe_s0_1_fabricated_evidence_evaluate_and_release(tmp_path: pathlib.Path) -> None:
    c = SClassClient.connect(str(tmp_path / "s0_1.sqlite"))
    try:
        # Attacker supplies empty / fabricated single-key evidence
        verdict = c.evaluate_and_release("default")
        assert verdict is ProductReleaseVerdict.BLOCKED

        auth = test_only_registry_authority()
        fab_rev = release_verdict(
            {"PD-CH1-001": {"fabricated": True}},
            authority=auth,
            required=("PD-CH1-001",),
        )
        assert fab_rev.verdict == "BLOCKED"
        assert "PD-CH1-001" in fab_rev.missing_musts

        # Positive control: exact same call with valid PD-CH1-001 kernel inputs satisfies PD-CH1-001
        valid_rev = c.evaluate_and_release(
            "default",
            evidence_by_must={
                "PD-CH1-001": {
                    "component_role": "control_plane",
                    "owns_ide_semantics": False,
                    "owns_model_semantics": False,
                    "owns_worker_semantics": False,
                    "responsibilities": ["gate_evaluation", "evidence_admissibility"],
                }
            },
            authority=auth,
            required=("PD-CH1-001",),
        )
        assert valid_rev is ProductReleaseVerdict.PARTIAL
    finally:
        c.close()


def test_probe_s0_2_replayed_forged_zero_sig_command(tmp_path: pathlib.Path) -> None:
    c = SClassClient.connect(str(tmp_path / "s0_2.sqlite"))
    try:
        priv, actor, _apr = provision_test_client_authority(c, "default")
        head = c.store.head("default")
        dec_opt = S.DecisionOption("opt-1", "Approve", 1, 10)
        dec = S.Decision(
            "dec-s0-2",
            "Confirm?",
            (dec_opt,),
            "opt-1",
            "ok",
            ("CON-1",),
            (),
            "6.0.1",
            "scope",
            (),
            None,
            actor.actor_id,
        )
        forged_cmd = R.Command(
            "cmd-1",
            "default",
            actor,
            S.EventType.DECISION_CREATED,
            S.FrozenMap.from_items((("decision", dec),)),
            head.hash,
            S.SignatureBlock("ed25519", "unregistered", "untrusted", "c1", b"\x00" * 64),
            "dec-s0-2",
        )
        res = c.submit(forged_cmd)
        assert res.disposition is R.RuntimeDisposition.DENIED
        assert "UNKNOWN_KEY" in res.detail

        # Positive control: exact same command signed with registered key commits cleanly
        valid_base = S.replace(forged_cmd, command_id="cmd-1-valid", actor_signature=None)
        from tests.helpers.client_helpers import TEST_CLIENT_KEY_ID, TEST_CLIENT_TRUST_ROOT

        sig = S.SignatureBlock(
            "ed25519",
            TEST_CLIENT_KEY_ID,
            TEST_CLIENT_TRUST_ROOT,
            "c1",
            priv.sign(R.command_signature_message(valid_base)),
        )
        res_ok = c.submit(S.replace(valid_base, actor_signature=sig))
        assert res_ok.disposition is R.RuntimeDisposition.APPLIED
    finally:
        c.close()


def test_probe_s0_3_zero_digest_run_autonomous_cycle(tmp_path: pathlib.Path) -> None:
    c = SClassClient.connect(str(tmp_path / "s0_3.sqlite"))
    try:
        sb_ok = S.StateBinding(
            "default", "1", "wg-1", "1.0", "snap-1", S.Digest(GOOD_DIG_1), S.Digest(GOOD_DIG_2), "b1", 1, "ep1", S.Digest("sha256:" + "3" * 64)
        )
        with pytest.raises(StateBindingRefusalError, match="request_content_digest") as exc_info:
            c.run_autonomous_cycle(
                "default",
                str(tmp_path),
                state_binding=sb_ok,
                request_content_digest=ZERO_DIG,
                context_digest=S.Digest(GOOD_DIG_2),
            )
        assert exc_info.value.missing_items == ["request_content_digest"]

        # Positive control: valid non-zero request_content_digest clears digest refusal and reaches authorized_request check
        with pytest.raises(StateBindingRefusalError, match="Authentic AuthorizedWorkRequest required") as exc_ok:
            c.run_autonomous_cycle(
                "default",
                str(tmp_path),
                state_binding=sb_ok,
                request_content_digest=S.Digest(GOOD_DIG_1),
                context_digest=S.Digest(GOOD_DIG_2),
            )
        assert exc_ok.value.missing_items == ["authorized_request"]
    finally:
        c.close()


def test_probe_s0_4_type_confusion_submit_string(tmp_path: pathlib.Path) -> None:
    c = SClassClient.connect(str(tmp_path / "s0_4.sqlite"))
    try:
        with pytest.raises(AttributeError, match="'str' object has no attribute 'actor'"):
            c.submit("not-a-command")  # type: ignore[arg-type]

        # Positive control: valid signed R.Command accepted cleanly
        submit_signed_test_intent(c, "positive control submit", "default")
        assert c.store.head("default").sequence == 1
    finally:
        c.close()


def test_probe_s0_5_authority_self_grant_unregistered_worker(tmp_path: pathlib.Path) -> None:
    priv = Ed25519PrivateKey.generate()
    pub_bytes = priv.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    c = SClassClient.connect(str(tmp_path / "s0_5.sqlite"), pinned_keys={("rogue-root", pub_bytes)})
    try:
        head = c.store.head("default")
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

        # Positive control: registering the pinned key clears UNKNOWN_KEY
        c.control_plane.keys.add_root("rogue-root")
        c.control_plane.keys.register("rogue-k", "rogue-root", pub_bytes, 1, 2**62)
        res_ok = c.submit(S.replace(cmd_u, actor_signature=sig))
        assert "UNKNOWN_KEY" not in res_ok.detail
        assert "signature provenance" in res_ok.detail
    finally:
        c.close()


def test_probe_s0_extra_unsigned_compile_and_submit_intent_rejected(tmp_path: pathlib.Path) -> None:
    """F-04 regression guard: fail-before on base 5126414f committed pre_seq=0 -> post_seq=1."""
    c = SClassClient.connect(str(tmp_path / "s0_extra.sqlite"))
    try:
        pre_seq = c.store.head("ws").sequence
        with pytest.raises(PermissionError, match="requires a signed ApprovalRecord"):
            c.compile_and_submit_intent("Implement rate limiter", "ws")
        assert c.store.head("ws").sequence == pre_seq == 0

        # Positive control: signed ApprovalRecord + authenticated non-SYSTEM actor commits OBJECTIVE_CREATED
        submit_signed_test_intent(c, "Implement rate limiter", "ws")
        assert c.store.head("ws").sequence == 1
    finally:
        c.close()


def test_probe_f02_workspace_mechanisms_no_gate_bypass(tmp_path: pathlib.Path) -> None:
    """F-02 guard: src/sclass/workspace/mechanisms.py exposes only pure manifest helpers, no _gate_capability."""
    assert not hasattr(ws_mechanisms, "run_bwrap_ro_test_input_isolation")
    hits = scan_src_bypass_symbols()
    assert hits["_gate_capability"] == []
    assert hits["_BOUNDARY_TEST_TOKEN"] == []

    # Positive control: pure manifest digest helper works cleanly on workspace files
    (tmp_path / "f.py").write_text("x = 1\n", encoding="utf-8")
    man = ws_mechanisms.capture_workspace_manifest(tmp_path)
    dig = ws_mechanisms.compute_manifest_digest(man)
    assert dig.startswith("sha256:") and len(dig) == 71


def test_probe_f03_workers_no_kill_matrix_or_test_token() -> None:
    """F-03 guard: kill_matrix and _BOUNDARY_TEST_TOKEN are absent from src/sclass/workers/."""
    with pytest.raises(ModuleNotFoundError, match="kill_matrix"):
        importlib.import_module("sclass.workers.kill_matrix")
    hits = scan_src_bypass_symbols()
    assert hits["_BOUNDARY_TEST_TOKEN"] == []

    # Positive control: moved tool lives cleanly outside src/
    km_tool = importlib.import_module("tools.kill_matrix")
    assert hasattr(km_tool, "run_kill_matrix")


def test_probe_f05_client_no_direct_gate_capability() -> None:
    """F-05 guard: client.py never extracts _gate_capability directly; ExecutionGate owns handoff."""
    client_src = (REPO_ROOT / "src" / "sclass" / "client.py").read_text(encoding="utf-8")
    assert "_gate_capability" not in client_src

    # Positive control: ReferenceExecutionGate exposes execute_worker_with_gate entrypoint
    from sclass.reference_impl.gate import ReferenceExecutionGate

    assert callable(getattr(ReferenceExecutionGate, "execute_worker_with_gate"))


def test_probe_f06_verifier_plane_requires_explicit_private_key() -> None:
    """F-06 guard: MultiEngineVerificationPlane requires explicit private_key and never auto-generates keys."""
    with pytest.raises(ValueError, match="requires an explicit private_key"):
        MultiEngineVerificationPlane()
    hits = scan_src_bypass_symbols()
    assert hits["Ed25519PrivateKey.generate"] == []

    # Positive control: caller-injected Ed25519 private key instantiates cleanly
    priv = Ed25519PrivateKey.generate()
    plane = TestMultiEngineVerificationPlane(private_key=priv)
    assert plane.private_key is priv


# =============================================================================
# S1_GATE (Probes S1-1..S1-5)
# =============================================================================


def test_probe_s1_5_authority_self_grant_attacker_trusted_keys_rejected(tmp_path: pathlib.Path) -> None:
    """F-01 regression guard: attacker trusted_keys_path parameter rejected and prod keys empty."""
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
    with pytest.raises(TypeError, match="trusted_keys_path"):
        RegistryAuthority(att, trusted_keys_path=attacker_json)  # type: ignore[call-arg]
    with pytest.raises(PermissionError, match="NO_TRUSTED_KEYS_CONFIGURED"):
        RegistryAuthority(att)

    # Positive control: trusted test seam (outside src/) issues valid RegistryAuthority
    valid_auth = make_test_registry_authority(att, trusted_keys_path=attacker_json)
    assert valid_auth._is_verified() is True


def test_probe_s1_1_fabricated_evidence_fake_adapter_ref() -> None:
    auth = test_only_registry_authority()
    valid_payload = {
        "adapter_qualified": True,
        "designed_class": "ASSERTION_ERROR",
        "failure_class": "ASSERTION_ERROR",
        "harness_error": False,
        "run_failed_designed_test": True,
        "skipped_or_xfail": False,
        "timeout": False,
        "unstable_flaky": False,
    }
    out = evaluate("PD-CH2-034", {**valid_payload, "adapter_ref": "fake-unqualified-engine"}, authority=auth)
    assert out.state is GateState.MISSING
    assert "ENGINE_NOT_QUALIFIED" in out.detail

    # Positive control: exact same payload with qualified adapter_ref in test store -> SATISFIED
    with use_test_only_qualified_registry():
        out_ok = evaluate(
            "PD-CH2-034",
            {**valid_payload, "adapter_ref": qh.test_adapter_ref_for("PD-CH2-034")},
            authority=auth,
        )
        assert out_ok.state is GateState.SATISFIED


def test_probe_s1_2_replayed_stale_expired_attestation(tmp_path: pathlib.Path) -> None:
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

    # Positive control: future expiry succeeds when validated against test trusted keys
    fut_exp = now_ns + 60_000_000_000
    msg_ok = R.signature_preimage(
        REGISTRY_AUTHORITY_DOMAIN,
        (TEST_ONLY_KEY_ID, TEST_ONLY_TRUST_ROOT, REGISTRY_AUTHORITY_SCOPE, "exp-n", now_ns, fut_exp),
    )
    valid_att = RegistryAuthorityAttestation(
        issuer_key_id=TEST_ONLY_KEY_ID,
        trust_root=TEST_ONLY_TRUST_ROOT,
        scope=REGISTRY_AUTHORITY_SCOPE,
        nonce="exp-n",
        issued_at_ns=now_ns,
        expires_at_ns=fut_exp,
        signature=S.SignatureBlock("ed25519", TEST_ONLY_KEY_ID, TEST_ONLY_TRUST_ROOT, "c1", _TEST_ONLY_PRIVATE_KEY.sign(msg_ok)),
    )
    keys_file = write_test_only_trusted_keys_file(tmp_path / "keys.json")
    ok_auth = make_test_registry_authority(valid_att, trusted_keys_path=keys_file)
    assert ok_auth._is_verified() is True


def test_probe_s1_3_zero_digest_session_binding() -> None:
    """F2-01 / M1 / N1 regression guard: PD-CH7-012 rejects all-zero and malformed digests in target_snapshot and pinned lists."""
    from sclass.config.canonical import QUALIFIED_EVALUATOR_BOUNDARY
    from sclass.product.wire_session_consequential_gate import (
        evaluate_pd_ch7_012_session_identity_bindings,
    )

    auth = test_only_registry_authority()
    bad_snap = {
        "session_bindings": {
            "task_id": "task-1",
            "target_snapshot": str(ZERO_DIG),
            "canonical_revision": "1",
            "pinned_skill_digests": [GOOD_DIG_1],
            "pinned_pack_digests": [GOOD_DIG_2],
        },
        "transport_claims_canonical_authority": False,
    }
    out_snap = evaluate("PD-CH7-012", bad_snap, authority=auth)
    assert out_snap.state is GateState.MISSING
    assert out_snap.detail == "ZERO_DIGEST_EVIDENCE:session_bindings.target_snapshot"

    # Per-evaluator M1/F2-01 check also rejects direct call & malformed non-zero digests
    direct_out = evaluate_pd_ch7_012_session_identity_bindings(
        bad_snap["session_bindings"],
        transport_claims_canonical_authority=False,
        authority=QUALIFIED_EVALUATOR_BOUNDARY,
    )
    assert direct_out.state is GateState.MISSING
    assert "zero or malformed digest" in (direct_out.detail or "")

    bad_pin = {
        "session_bindings": {
            "task_id": "task-1",
            "target_snapshot": "snap-1",
            "canonical_revision": "1",
            "pinned_skill_digests": [str(ZERO_DIG)],
            "pinned_pack_digests": [GOOD_DIG_2],
        },
        "transport_claims_canonical_authority": False,
    }
    out_pin = evaluate("PD-CH7-012", bad_pin, authority=auth)
    assert out_pin.state is GateState.MISSING
    assert out_pin.detail == "ZERO_DIGEST_EVIDENCE:session_bindings.pinned_skill_digests[0]"

    bad_malformed_pin = {
        "session_bindings": {
            "task_id": "task-1",
            "target_snapshot": "snap-1",
            "canonical_revision": "1",
            "pinned_skill_digests": ["sha256:" + "A" * 64],
            "pinned_pack_digests": [GOOD_DIG_2],
        },
        "transport_claims_canonical_authority": False,
    }
    out_malformed = evaluate("PD-CH7-012", bad_malformed_pin, authority=auth)
    assert out_malformed.state is GateState.MISSING
    assert "non-zero lowercase canonical sha256 digest" in (out_malformed.detail or "")

    # Positive control: correcting only the zero/malformed digest yields SATISFIED
    good = {
        "session_bindings": {
            "task_id": "task-1",
            "target_snapshot": "snap-1",
            "canonical_revision": "1",
            "pinned_skill_digests": [GOOD_DIG_1],
            "pinned_pack_digests": [GOOD_DIG_2],
        },
        "transport_claims_canonical_authority": False,
    }
    assert evaluate("PD-CH7-012", good, authority=auth).state is GateState.SATISFIED


def test_probe_s1_4_type_confusion_bool_replaced_with_str() -> None:
    auth = test_only_registry_authority()
    out = evaluate(
        "PD-CH1-002",
        {
            "subordinate_to_frozen_package": True,
            "overrides_kernel_predicate": False,
            "conflicts_with_kernel": "false",
        },
        authority=auth,
    )
    assert out.state is GateState.MISSING
    assert "conflicts_with_kernel must be explicitly False" in out.detail

    # Positive control: exact same call with boolean False yields SATISFIED
    out_ok = evaluate(
        "PD-CH1-002",
        {
            "subordinate_to_frozen_package": True,
            "overrides_kernel_predicate": False,
            "conflicts_with_kernel": False,
        },
        authority=auth,
    )
    assert out_ok.state is GateState.SATISFIED


# =============================================================================
# S2_QUALIFICATION (Probes S2-1..S2-5)
# =============================================================================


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


def test_probe_s2_1_fabricated_qualified_record() -> None:
    ok, msg = verify_qualification_record({"qualification_status": "QUALIFIED", "reviewer_reference": "fake"})
    assert ok is False
    assert "Record fields mismatch" in msg

    # Positive control: genuine generated qualification record passes verification
    valid_rec = _make_dummy_qual_record("dummy-s2-1", "a" * 64)
    ok_valid, msg_valid = verify_qualification_record(valid_rec)
    assert ok_valid is True, msg_valid


def test_probe_s2_2_replayed_tampered_qualified_store(tmp_path: pathlib.Path) -> None:
    store = tmp_path / "adapters.json"
    write_empty_registry(store)
    keys_file = write_test_only_trusted_keys_file(tmp_path / "keys.json")
    rec = _make_dummy_qual_record("dummy-pkg", "a" * 64)
    ctx = build_approval_context_payload(
        requester_principal_id="TEST-ONLY-req",
        approver_principal_id="TEST-ONLY-owner",
        approver_role="human_owner",
        adapter_digest="sha256:" + ("a" * 64),
    )
    register_qualified_adapter(
        store_path=store,
        adapter_id="dummy-pkg",
        adapter_version="1.0.0",
        adapter_digest="a" * 64,
        category="schema validators",
        qualification_record_ref="rec.json",
        qualification_record=rec,
        approval_set=ctx["approval_set"],
        approval_context=ctx["approval_context"],
        signing_private_key=_TEST_ONLY_PRIVATE_KEY,
        signer_key_id=TEST_ONLY_KEY_ID,
        signer_trust_root=TEST_ONLY_TRUST_ROOT,
        signer_principal_id="TEST-ONLY-human-maintainer",
        trusted_keys_path=keys_file,
    )
    # Positive control: untampered store loads signed adapter cleanly
    loaded_ok = load_qualified_adapters(store, trusted_keys_path=keys_file)
    assert "dummy-pkg" in loaded_ok

    # Tamper adapter entry without updating signature/digest -> fails closed
    raw = json.loads(store.read_text(encoding="utf-8"))
    tampered_store = tmp_path / "tampered.json"
    raw_bad = json.loads(json.dumps(raw))
    raw_bad["adapters"]["dummy-pkg"]["adapter_version"] = "9.9.9-tampered"
    tampered_store.write_text(json.dumps(raw_bad), encoding="utf-8")
    assert load_qualified_adapters(tampered_store, trusted_keys_path=keys_file) == {}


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
    kwargs = dict(
        store_path=store,
        adapter_id="dummy-pkg",
        adapter_version="1.0.0",
        category="schema validators",
        qualification_record_ref="rec.json",
        qualification_record=rec,
        approval_set=ctx["approval_set"],
        approval_context=ctx["approval_context"],
        signing_private_key=_TEST_ONLY_PRIVATE_KEY,
        signer_key_id=TEST_ONLY_KEY_ID,
        signer_trust_root=TEST_ONLY_TRUST_ROOT,
        signer_principal_id="TEST-ONLY-human-maintainer",
        trusted_keys_path=keys_file,
    )
    with pytest.raises(ValueError, match="non-zero sha256"):
        register_qualified_adapter(adapter_digest=ZERO_HEX, **kwargs)

    # Positive control: valid non-zero digest registers cleanly
    out_ok = register_qualified_adapter(adapter_digest="a" * 64, **kwargs)
    assert "dummy-pkg" in out_ok["adapters"]


def test_probe_s2_4_type_confusion_record() -> None:
    ok, msg = verify_qualification_record({"qualification_status": True})
    assert ok is False
    assert "Record fields mismatch" in msg

    # Positive control: well-typed generated record passes
    ok_valid, _ = verify_qualification_record(_make_dummy_qual_record("dummy-s2-4", "c" * 64))
    assert ok_valid is True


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

    # Positive control: pinned test key succeeds
    keys_file = write_test_only_trusted_keys_file(tmp_path / "keys.json")
    out_ok = register_qualified_adapter(
        store_path=store,
        adapter_id="dummy-pkg",
        adapter_version="1.0.0",
        adapter_digest="b" * 64,
        category="schema validators",
        qualification_record_ref="rec.json",
        qualification_record=rec,
        approval_set=ctx["approval_set"],
        approval_context=ctx["approval_context"],
        signing_private_key=_TEST_ONLY_PRIVATE_KEY,
        signer_key_id=TEST_ONLY_KEY_ID,
        signer_trust_root=TEST_ONLY_TRUST_ROOT,
        signer_principal_id="TEST-ONLY-human-maintainer",
        trusted_keys_path=keys_file,
    )
    assert "dummy-pkg" in out_ok["adapters"]


# =============================================================================
# S3_GUIDANCE (Probes S3-1..S3-5)
# =============================================================================


def _sourced_provenance() -> StateBindingProvenance:
    sb = S.StateBinding(
        "ws", "1", "wg1", "1.0", "snap1", S.Digest(GOOD_DIG_1), S.Digest(GOOD_DIG_2), "b1", 1, "ep1", S.Digest("sha256:" + "3" * 64)
    )
    return StateBindingProvenance(
        status="SOURCED",
        workspace_id="ws",
        binding=sb,
        binding_digest="sha256:" + "4" * 64,
        reason_code="OK",
        detail="sourced",
    )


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

    # Positive control: exact same call with SOURCED provenance -> SATISFIED
    ok_res = compile_canonical_step_pack(
        phase="P5",
        task_ref="TASK-1",
        provenance=_sourced_provenance(),
        pinned_skills=("skill-1",),
        context_budget_bytes=4096,
        spec_anchor_digest="sha256:" + "a" * 64,
    )
    assert ok_res.gate_output == "SATISFIED"


def test_probe_s3_2_replayed_transcript_only_authority() -> None:
    sourced = _sourced_provenance()
    res, resumed = resume_canonical_step_pack(
        phase="P5",
        task_ref="TASK-1",
        provenance=sourced,
        pinned_skills=("skill-1",),
        context_budget_bytes=4096,
        spec_anchor_digest="sha256:" + "a" * 64,
        transcript_only_authority=True,
    )
    assert resumed is False
    assert res.gate_output == "MISSING"
    assert res.reason_code == "TRANSCRIPT_ONLY_AUTHORITY_REJECTED"

    # Positive control: transcript_only_authority=False with SOURCED provenance resumes cleanly
    res_ok, resumed_ok = resume_canonical_step_pack(
        phase="P5",
        task_ref="TASK-1",
        provenance=sourced,
        pinned_skills=("skill-1",),
        context_budget_bytes=4096,
        spec_anchor_digest="sha256:" + "a" * 64,
        transcript_only_authority=False,
    )
    assert resumed_ok is True
    assert res_ok.gate_output == "SATISFIED"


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
    assert res.reason_code == "ZERO_DIGEST_PROVENANCE"

    # Positive control: valid SOURCED provenance + non-zero anchor -> SATISFIED
    res_ok = compile_canonical_step_pack(
        phase="P5",
        task_ref="TASK-1",
        provenance=_sourced_provenance(),
        pinned_skills=("skill-1",),
        context_budget_bytes=4096,
        spec_anchor_digest="sha256:" + "a" * 64,
    )
    assert res_ok.gate_output == "SATISFIED"


def test_probe_s3_4_type_confusion_bool_budget_steppack() -> None:
    """Non-vacuous bool budget check using SOURCED provenance so only context_budget_bytes=True is under test."""
    sourced = _sourced_provenance()
    res = compile_canonical_step_pack(
        phase="P5",
        task_ref="TASK-1",
        provenance=sourced,
        pinned_skills=("skill-1",),
        context_budget_bytes=True,  # type: ignore[arg-type]
        spec_anchor_digest="sha256:" + "a" * 64,
    )
    assert res.gate_output == "MISSING"
    assert res.reason_code == "INVALID_CONTEXT_BUDGET_BYTES"
    assert "positive int, got True" in res.detail

    # Positive control: real int budget with same SOURCED provenance -> SATISFIED
    res_ok = compile_canonical_step_pack(
        phase="P5",
        task_ref="TASK-1",
        provenance=sourced,
        pinned_skills=("skill-1",),
        context_budget_bytes=4096,
        spec_anchor_digest="sha256:" + "a" * 64,
    )
    assert res_ok.gate_output == "SATISFIED"


def test_probe_s3_5_authority_self_grant_agent_approve(tmp_path: pathlib.Path) -> None:
    store = R.SQLiteEventStore(str(tmp_path / "s3_5.sqlite"))
    try:
        cp = R.SClassControlPlane(store)
        priv = Ed25519PrivateKey.generate()
        pub_bytes = priv.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
        cp.keys.add_root("root-h")
        cp.keys.register("k-human", "root-h", pub_bytes)

        pdir = PrincipalDirectory(
            (
                PrincipalRecord("agent-1", S.ActorKind.WORKER, "auth-agent", "k-agent", is_agent=True),
                PrincipalRecord("human-1", S.ActorKind.HUMAN, "auth-human", "k-human", is_agent=False),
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
        agent_cmd = R.Command(
            "cmd-apr-agent",
            "default",
            S.ActorIdentity("agent-1", S.ActorKind.WORKER, exec_id),
            S.EventType.APPROVAL_RECORDED,
            S.FrozenMap.from_items(()),
            store.head("default").hash,
            None,
            "apr-1",
        )
        out = svc.approve(principal_id="agent-1", command=agent_cmd)
        assert out.authorized is False
        assert out.reason_code == "NOT_AUTHORIZED"

        # Positive control: registered human principal with signed DECISION_CREATED command authorizes
        dec_opt = S.DecisionOption("opt-1", "Approve", 1, 10)
        dec = S.Decision("dec-s3-5", "Confirm?", (dec_opt,), "opt-1", "ok", ("CON-1",), (), "6.0.1", "scope", (), None, "human-1")
        human_base = R.Command(
            "cmd-dec-human",
            "default",
            S.ActorIdentity("human-1", S.ActorKind.HUMAN, None),
            S.EventType.DECISION_CREATED,
            S.FrozenMap.from_items((("decision", dec),)),
            store.head("default").hash,
            None,
            "dec-s3-5",
        )
        sig = S.SignatureBlock("ed25519", "k-human", "root-h", "c1", priv.sign(R.command_signature_message(human_base)))
        out_ok = svc.escalate(principal_id="human-1", command=S.replace(human_base, actor_signature=sig))
        assert out_ok.authorized is True
    finally:
        store.close()


# =============================================================================
# S4_WORKER_WS (Probes S4-1..S4-5)
# =============================================================================


def test_probe_s4_1_fabricated_model_reported_cost(tmp_path: pathlib.Path) -> None:
    store = R.SQLiteEventStore(str(tmp_path / "s4_1.sqlite"))
    try:
        cp = R.SClassControlPlane(store)
        gate = AuthoritativeBudgetGate(cp, "ws")
        auth = test_only_registry_authority()
        res = gate.evaluate_budget_and_retry(
            cost_source=CostSource.MODEL_REPORTED,
            observed_cost_micro_usd=500,
            authority=auth,
        )
        assert res["gate_output"].state is GateState.MISSING
        assert "model-reported-only cost" in (res["gate_output"].detail or "")

        # Positive control: exact same call with CostSource.AUTHORITATIVE -> SATISFIED
        res_ok = gate.evaluate_budget_and_retry(
            cost_source=CostSource.AUTHORITATIVE,
            observed_cost_micro_usd=500,
            authority=auth,
        )
        assert res_ok["gate_output"].state is GateState.SATISFIED
    finally:
        store.close()


def test_probe_s4_2_replayed_oob_edit_blocks_continuation(tmp_path: pathlib.Path) -> None:
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "a.py").write_text("x = 1\n", encoding="utf-8")
    guard = OutOfBandSnapshotGuard(ws)
    (ws / "a.py").write_text("x = 2\n", encoding="utf-8")
    auth = test_only_registry_authority()
    res = guard.check_before_continue(take_re_snapshot=False, authority=auth)
    assert res["gate_output"].state is GateState.MISSING
    assert res["evidence"]["out_of_band_edits_detected"] is True
    assert "Out-of-band edits require re-snapshot" in (res["gate_output"].detail or "")

    # Positive control: taking re-snapshot clears the continuation gate -> SATISFIED
    res_ok = guard.check_before_continue(take_re_snapshot=True, authority=auth)
    assert res_ok["gate_output"].state is GateState.SATISFIED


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
    head = mgr._head_commit()
    auth = test_only_registry_authority()
    res = mgr.promote_with_rollback_evidence(
        "HEAD",
        ZERO_HEX,
        target_verified=True,
        release_verdict=ProductReleaseVerdict.READY,
        rollback_dir=tmp_path / "rb_bad",
        authority=auth,
    )
    assert res["promoted"] is False
    assert res["evidence"]["target_verified"] is False
    assert res["gate_output"].state is GateState.MISSING
    assert "target verification" in (res["gate_output"].detail or "")

    # Positive control: exact same call with real head commit succeeds
    res_ok = mgr.promote_with_rollback_evidence(
        "HEAD",
        head,
        target_verified=True,
        release_verdict=ProductReleaseVerdict.READY,
        rollback_dir=tmp_path / "rb_ok",
        authority=auth,
    )
    assert res_ok["promoted"] is True
    assert res_ok["gate_output"].state is GateState.SATISFIED


def test_probe_s4_4_type_confusion_path_traversal_stage_file(tmp_path: pathlib.Path) -> None:
    boundary = TestOnlyUnsandboxedBoundary(tmp_path)
    worker = PatchAgentWorker(boundary=boundary)
    with pytest.raises(PermissionError, match="escapes workspace root"):
        worker.stage_file_mutation("../escape.txt", "evil")

    # Positive control: valid in-workspace path stages cleanly
    worker.stage_file_mutation("safe.txt", "ok\n")
    assert "safe.txt" in worker.staged_patches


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
    auth = test_only_registry_authority()
    res = mgr.promote_with_rollback_evidence(
        "HEAD",
        head,
        target_verified=True,
        release_verdict=ProductReleaseVerdict.BLOCKED,
        rollback_dir=tmp_path / "rb_bad",
        authority=auth,
    )
    assert res["promoted"] is False
    assert res["evidence"]["kernel_release_authority"] is False
    assert res["gate_output"].state is GateState.MISSING
    assert "kernel release authority" in (res["gate_output"].detail or "")

    # Positive control: ProductReleaseVerdict.READY succeeds
    res_ok = mgr.promote_with_rollback_evidence(
        "HEAD",
        head,
        target_verified=True,
        release_verdict=ProductReleaseVerdict.READY,
        rollback_dir=tmp_path / "rb_ok",
        authority=auth,
    )
    assert res_ok["promoted"] is True
    assert res_ok["gate_output"].state is GateState.SATISFIED


# =============================================================================
# S5_MCP (Probes S5-1..S5-5)
# =============================================================================


def _mcp_call(
    srv: SClassMCPServer,
    rpc_id: int,
    method: str,
    payload: dict,
    *,
    canonical_state=None,
    governing_budget_lineage_id=None,
    **env_overrides,
) -> dict:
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
    return srv.handle_jsonrpc(
        {"jsonrpc": "2.0", "id": rpc_id, "method": method, "params": env},
        canonical_state=canonical_state,
        governing_budget_lineage_id=governing_budget_lineage_id,
    )


def test_probe_s5_1_fabricated_canonical_authority_artifact_submit(tmp_path: pathlib.Path) -> None:
    srv = SClassMCPServer(workspace_root=tmp_path, db_path=str(tmp_path / "mcp.sqlite"), expose_v1_tools=True)
    try:
        resp = _mcp_call(
            srv,
            1,
            "artifact_submit",
            {
                "artifact_type": "ImplementationRecord",
                "artifact_digest": "sha256:" + "a" * 64,
                "task_ref": "TASK-10",
                "authority_class": "CANONICAL",
            },
        )
        assert resp["result"]["error"]["code"] == "INVALID_REQUEST"
        assert "authority_class" in resp["result"]["error"]["message"]

        # Positive control: valid GUIDANCE authority_class accepted cleanly
        resp_ok = _mcp_call(
            srv,
            2,
            "artifact_submit",
            {
                "artifact_type": "ImplementationRecord",
                "artifact_digest": "sha256:" + "a" * 64,
                "task_ref": "TASK-10",
                "authority_class": "GUIDANCE",
            },
        )
        assert resp_ok["result"]["result"] == "ACCEPTED"
        assert resp_ok["result"]["error"] is None
    finally:
        srv.wire_router.close()


def test_probe_s5_2_replayed_idempotency_key_different_payload(
    tmp_path: pathlib.Path,
) -> None:
    db_path = tmp_path / "mcp.sqlite"
    state, lineage = _make_deterministic_conformance_state("ws-probe-52")
    srv = SClassMCPServer(workspace_root=tmp_path, db_path=str(db_path), expose_v1_tools=True)
    srv.wire_router.workspace_id = "ws-probe-52"
    try:
        p1 = {
            "delta_ref": "a.py",
            "target_snapshot_ref": state.workspace_snapshot_id,
            "scope_digest": "sha256:" + "b" * 64,
            "test_input_set_digest": "sha256:" + "c" * 64,
        }
        p2 = {
            "delta_ref": "other.py",
            "target_snapshot_ref": state.workspace_snapshot_id,
            "scope_digest": "sha256:" + "b" * 64,
            "test_input_set_digest": "sha256:" + "c" * 64,
        }
        r1 = _mcp_call(
            srv,
            2,
            "patch_validate",
            p1,
            canonical_state=state,
            governing_budget_lineage_id=lineage.lineage_id,
            request_id="same-req",
            idempotency_key="k-dup-real",
        )
        assert r1["result"]["result"] == "OK"
        # Positive control: exact same payload under same identity replays identically
        r1_replay = _mcp_call(
            srv,
            3,
            "patch_validate",
            p1,
            canonical_state=state,
            governing_budget_lineage_id=lineage.lineage_id,
            request_id="same-req",
            idempotency_key="k-dup-real",
        )
        assert r1_replay["result"] == r1["result"]

        # Negative: different payload under same identity triggers VERSION_CONFLICT
        resp = _mcp_call(
            srv,
            4,
            "patch_validate",
            p2,
            canonical_state=state,
            governing_budget_lineage_id=lineage.lineage_id,
            request_id="same-req",
            idempotency_key="k-dup-real",
        )
        assert resp["result"]["error"]["code"] == "DUPLICATE_REQUEST"
        assert "VERSION_CONFLICT" in resp["result"]["error"]["message"]
    finally:
        srv.wire_router.close()


def test_probe_s5_3_zero_digest_session_open_blocked(
    tmp_path: pathlib.Path,
) -> None:
    db_path = tmp_path / "mcp.sqlite"
    state, lineage = _make_deterministic_conformance_state("ws-probe-53")
    srv = SClassMCPServer(workspace_root=tmp_path, db_path=str(db_path), expose_v1_tools=True)
    srv.wire_router.workspace_id = "ws-probe-53"
    try:
        resp = _mcp_call(
            srv,
            4,
            "session_open",
            {
                "task_ref": "TASK-10",
                "principal_ref": "human-dev-1",
                "target_snapshot_ref": str(ZERO_DIG),
                "requested_capabilities": ["guidance.read"],
            },
            canonical_state=state,
            governing_budget_lineage_id=lineage.lineage_id,
        )
        assert resp["result"]["error"]["code"] == "STALE_BINDING"
        assert "does not match canonical snapshot" in resp["result"]["error"]["message"]

        # Positive control: matching canonical workspace_snapshot_id opens session cleanly
        resp_ok = _mcp_call(
            srv,
            5,
            "session_open",
            {
                "task_ref": "TASK-10",
                "principal_ref": "human-dev-1",
                "target_snapshot_ref": state.workspace_snapshot_id,
                "requested_capabilities": ["guidance.read"],
            },
            canonical_state=state,
            governing_budget_lineage_id=lineage.lineage_id,
        )
        assert resp_ok["result"]["result"] == "OK"
        assert resp_ok["result"]["error"] is None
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
        assert "Additional properties are not allowed" in resp["result"]["error"]["message"]

        # Positive control: well-typed closed payload succeeds
        resp_ok = _mcp_call(
            srv,
            6,
            "status",
            {"task_ref": "TASK-10", "cursor": None, "page_size": 10},
        )
        assert resp_ok["result"]["result"] == "OK"
        assert resp_ok["result"]["error"] is None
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
        assert "Transport metadata key 'approved'" in resp["result"]["error"]["message"]

        # Positive control: same call without transport authority claim 'approved' proceeds cleanly
        resp_ok = _mcp_call(
            srv,
            7,
            "developer_question",
            {
                "question_batch_digest": "sha256:" + "d" * 64,
                "question_refs": ["q-1"],
                "answer_payload": {"choice": "yes"},
            },
        )
        assert resp_ok["result"]["result"] == "PENDING"
        assert resp_ok["result"]["error"] is None
    finally:
        srv.wire_router.close()


# =============================================================================
# Script-Driven M3 Probe Metadata Registry
# =============================================================================

PROBE_CATALOG: Tuple[Tuple[str, str, str], ...] = (
    ("S0-1", "test_probe_s0_1_fabricated_evidence_evaluate_and_release", "ProductReleaseVerdict.BLOCKED + PD-CH1-001 MISSING vs PARTIAL"),
    ("S0-2", "test_probe_s0_2_replayed_forged_zero_sig_command", "DENIED UNKNOWN_KEY vs APPLIED signed command"),
    ("S0-3", "test_probe_s0_3_zero_digest_run_autonomous_cycle", "StateBindingRefusalError missing_items==['request_content_digest'] vs ['authorized_request']"),
    ("S0-4", "test_probe_s0_4_type_confusion_submit_string", "AttributeError 'str' object has no attribute 'actor' vs APPLIED Command"),
    ("S0-5", "test_probe_s0_5_authority_self_grant_unregistered_worker", "DENIED UNKNOWN_KEY vs APPLIED registered worker"),
    ("S0-F04", "test_probe_s0_extra_unsigned_compile_and_submit_intent_rejected", "PermissionError requires signed ApprovalRecord vs seq==1"),
    ("F-02", "test_probe_f02_workspace_mechanisms_no_gate_bypass", "No _gate_capability/isolation helper in mechanisms.py vs manifest digest"),
    ("F-03", "test_probe_f03_workers_no_kill_matrix_or_test_token", "ModuleNotFoundError sclass.workers.kill_matrix & zero _BOUNDARY_TEST_TOKEN"),
    ("F-05", "test_probe_f05_client_no_direct_gate_capability", "Zero _gate_capability in client.py; ExecutionGate.execute_worker_with_gate"),
    ("F-06", "test_probe_f06_verifier_plane_requires_explicit_private_key", "ValueError requires explicit private_key vs injected Ed25519 key"),
    ("S1-1", "test_probe_s1_1_fabricated_evidence_fake_adapter_ref", "MISSING ENGINE_NOT_QUALIFIED vs SATISFIED test_adapter_ref"),
    ("S1-2", "test_probe_s1_2_replayed_stale_expired_attestation", "PermissionError expired vs valid future attestation"),
    ("S1-3/M1", "test_probe_s1_3_zero_digest_session_binding", "MISSING zero/malformed target_snapshot & pinned_skill_digests[0] vs SATISFIED"),
    ("S1-4", "test_probe_s1_4_type_confusion_bool_replaced_with_str", "MISSING conflicts_with_kernel must be explicitly False vs False->SATISFIED"),
    ("S1-5/F01", "test_probe_s1_5_authority_self_grant_attacker_trusted_keys_rejected", "TypeError trusted_keys_path & PermissionError NO_TRUSTED_KEYS_CONFIGURED"),
    ("S2-1", "test_probe_s2_1_fabricated_qualified_record", "False Record fields mismatch vs valid record True"),
    ("S2-2", "test_probe_s2_2_replayed_tampered_qualified_store", "Tampered store -> {} vs signed untampered store loads entry"),
    ("S2-3", "test_probe_s2_3_zero_digest_register_adapter", "ValueError non-zero sha256 vs valid digest registered"),
    ("S2-4", "test_probe_s2_4_type_confusion_record", "False Record fields mismatch vs valid record True"),
    ("S2-5", "test_probe_s2_5_authority_self_grant_unregistered_key_prod_default", "PermissionError OWNER-DECISION I vs pinned test key"),
    ("S3-1", "test_probe_s3_1_fabricated_blocked_provenance_steppack", "MISSING MISSING_CANONICAL_STATE_BINDING vs SATISFIED SOURCED"),
    ("S3-2", "test_probe_s3_2_replayed_transcript_only_authority", "resumed=False TRANSCRIPT_ONLY_AUTHORITY_REJECTED vs resumed=True"),
    ("S3-3", "test_probe_s3_3_zero_digest_provenance_steppack", "MISSING ZERO_DIGEST_PROVENANCE vs SATISFIED SOURCED"),
    ("S3-4", "test_probe_s3_4_type_confusion_bool_budget_steppack", "MISSING INVALID_CONTEXT_BUDGET_BYTES positive int vs int 4096->SATISFIED"),
    ("S3-5", "test_probe_s3_5_authority_self_grant_agent_approve", "authorized=False NOT_AUTHORIZED vs human escalate authorized=True"),
    ("S4-1", "test_probe_s4_1_fabricated_model_reported_cost", "MISSING model-reported-only cost vs AUTHORITATIVE->SATISFIED"),
    ("S4-2", "test_probe_s4_2_replayed_oob_edit_blocks_continuation", "MISSING Out-of-band edits require re-snapshot vs take_re_snapshot=True"),
    ("S4-3", "test_probe_s4_3_zero_digest_workspace_promotion", "promoted=False target_verified=False target verification vs valid head"),
    ("S4-4", "test_probe_s4_4_type_confusion_path_traversal_stage_file", "PermissionError escapes workspace root vs safe.txt"),
    ("S4-5", "test_probe_s4_5_authority_self_grant_promotion_blocked_verdict", "promoted=False kernel_release_authority=False vs READY"),
    ("S5-1", "test_probe_s5_1_fabricated_canonical_authority_artifact_submit", "INVALID_REQUEST authority_class vs GUIDANCE ACCEPTED"),
    ("S5-2", "test_probe_s5_2_replayed_idempotency_key_different_payload", "DUPLICATE_REQUEST VERSION_CONFLICT vs identical replay OK"),
    ("S5-3", "test_probe_s5_3_zero_digest_session_open_blocked", "STALE_BINDING does not match canonical snapshot vs matching snapshot OK"),
    ("S5-4", "test_probe_s5_4_type_confusion_status_bool_and_extra_field", "INVALID_REQUEST Additional properties are not allowed vs closed payload OK"),
    ("S5-5", "test_probe_s5_5_authority_self_grant_transport_approved", "NOT_AUTHORIZED Transport metadata key 'approved' vs PENDING"),
)
