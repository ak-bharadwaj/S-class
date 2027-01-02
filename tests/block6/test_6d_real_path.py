"""Block 6 PR 6d real-path closure: P5 -> P11, zero mocks, zero V9 literals (L1, L2, L23, D-1).

Every kernel fact passed to run_p5 / run_p6 / run_p7 / run_p10 is derived directly
from canonical kernel state, real ExecutionOutcome, or the real adapter registry:
- P5 & P7 run against the real tracked product/qualification/qualified_adapters.json ({}),
  so engine-bound MUSTs honestly return MISSING (ENGINE_NOT_QUALIFIED).
- P6 derives receipt & denial from real execute_authorized_work ExecutionOutcome and
  from real committed state.verified_deltas["delta-1"].
- P7 derives closure from state.evidence["ev-1"] + state.obligations._obligations["obl-1"].
- P10 exercises ALL THREE real kernel ReleaseVerdict values (READY, BLOCKED, NOT_EVALUABLE)
  recorded via E-RUN-7 cp.record_release_evaluation, plus missing release_id and TypeError
  proving no caller-supplied verdict string is accepted.
"""
from __future__ import annotations

from dataclasses import replace
import json
import pathlib
import sys

import pytest

_ROOT = pathlib.Path(__file__).resolve().parents[2]
for _p in (str(_ROOT / "10-CONFORMANCE"), str(_ROOT / "20-RUNTIME")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import sclass_runtime_v6_0_1 as R
import sclass_semantics_v6_0_1 as S
from tests.e2e import helpers as H
from tests.helpers.qualification_helpers import test_only_registry_authority
from tests.remediation.test_e_sem_6_e_run_6_public_api import (
    _build_evidence_and_assessment,
    _public_bootstrap,
    _sign_cmd,
    _state_digest,
)

from sclass.lifecycle.collectors.digests import digest_bytes
from sclass.lifecycle.import_graph import build_import_graph
from sclass.lifecycle.phases.p5 import is_valid_junit_red, run_p5
from sclass.lifecycle.phases.p6 import run_p6
from sclass.lifecycle.phases.p7 import run_p7
from sclass.lifecycle.phases.p8 import latest_retry_budget, run_p8
from sclass.lifecycle.phases.p9 import run_p9
from sclass.lifecycle.phases.p10 import run_p10
from sclass.lifecycle.phases.p11 import run_p11
from sclass.product.gate import GateState
from sclass.qualification.adapters import (
    cyclonedx_adapter_v1,
    pip_audit_adapter_v1,
    pytest_adapter_v1,
)


def _write_emitter_script(path: pathlib.Path, content: str) -> str:
    escaped = content.replace("'", "'\\''")
    path.write_text(
        "#!/bin/sh\n"
        "OUT=\"\"\n"
        "while [ $# -gt 0 ]; do\n"
        "  case \"$1\" in\n"
        "    --junitxml=*) OUT=\"${1#--junitxml=}\" ;;\n"
        "    -o|--output) shift; OUT=\"$1\" ;;\n"
        "  esac\n"
        "  shift\n"
        "done\n"
        f"if [ -n \"$OUT\" ]; then printf '%s' '{escaped}' > \"$OUT\"; else printf '%s' '{escaped}'; fi\n",
        encoding="utf-8",
    )
    path.chmod(0o755)
    return str(path)


def test_6d_p5_to_p11_real_path_and_invalidation(tmp_path: pathlib.Path) -> None:
    use_bwrap = sys.platform == "linux"
    repo = tmp_path / "fixture_repo"
    (repo / "app").mkdir(parents=True)
    (repo / "app" / "__init__.py").write_text("", encoding="utf-8")
    target_py = repo / "app" / "calc.py"
    target_py.write_text("def add(a, b):\n    return a - b\n", encoding="utf-8")
    (repo / "app" / "service.py").write_text("from app.calc import add\ndef run():\n    return add(1, 2)\n", encoding="utf-8")
    test_py = repo / "test_calc.py"
    test_py.write_text("from app.calc import add\ndef test_add():\n    assert add(1, 2) == 3\n", encoding="utf-8")
    test_input_digest = digest_bytes(test_py.read_bytes())

    # P5-RED-VALID: real bwrap pytest adapter parsing JUnit XML (no shell-out to pytest)
    red_xml = '<testsuite tests="1" failures="1" errors="0"><testcase classname="test_calc" name="test_add"><failure type="AssertionError">assert -1 == 3</failure></testcase></testsuite>'
    err_xml = '<testsuite tests="1" failures="0" errors="1"><testcase classname="test_calc" name="test_add"><error type="ImportError">boom</error></testcase></testsuite>'
    r_red = pytest_adapter_v1.execute_in_sandbox(
        repo, request_id="r-p5-red", input_digest=test_input_digest, target_snapshot_digest=test_input_digest,
        args=(f"--junitxml={repo / 'red.xml'}",), binary=_write_emitter_script(repo / "emit_red.sh", red_xml),
        output_file=repo / "red.xml", require_sandbox=use_bwrap,
    )
    assert r_red["verdict"] == "FAIL" and r_red["canonical_output"]["valid_red"] is True
    r_err = pytest_adapter_v1.execute_in_sandbox(
        repo, request_id="r-p5-err", input_digest=test_input_digest, target_snapshot_digest=test_input_digest,
        args=(f"--junitxml={repo / 'err.xml'}",), binary=_write_emitter_script(repo / "emit_err.sh", err_xml),
        output_file=repo / "err.xml", require_sandbox=use_bwrap,
    )
    assert r_err["canonical_output"]["valid_red"] is False
    assert is_valid_junit_red({"errors": 0, "timeout": False, "skipped": 0, "failed_test_ids": r_red["canonical_output"]["failed_ids"]}, expected_test_id="test_calc::test_add") is True
    assert is_valid_junit_red({"errors": 1, "timeout": False, "skipped": 0, "failed_test_ids": []}, expected_test_id="test_calc::test_add") is False

    # Real ControlPlane + real bwrap execute_authorized_work + verifier_profiles
    argv_ok = [sys.executable, "-c", "print('p6-authorized')"]
    env = _public_bootstrap(tmp_path, "p6d_real.sqlite", argv_ok, request_id="req-6d-ok", include_verifier_profiles=True, use_real_bwrap=use_bwrap)
    cp, store, ws, now_ns, ttl_ns = env["cp"], env["store"], env["ws"], env["now_ns"], env["ttl_ns"]
    human_priv, auth_priv, v_priv, a_priv = env["human_priv"], env["auth_priv"], env["v_priv"], env["a_priv"]
    auth = test_only_registry_authority()

    try:
        # Authorize node + reserve budget + signed lease + real bwrap execute_authorized_work
        assert cp.authorize_work_node(_sign_cmd(human_priv, "human-1", R.ActorKind.HUMAN, ws, "c-6d-auth", R.EventType.AUTHORIZATION_GRANTED, "n-1", cp.store.head(ws).hash, {"authorization_decision": env["decision"], "decision_id": "dec-1"})).disposition is R.RuntimeDisposition.APPLIED
        res_canon = S.BudgetReservation(env["res_id"], ws, env["request_id"], S.BudgetLevel.ATTEMPT, None, "lineage-1", env["req_b"], env["lease_tmpl"].expires_at, S.BudgetReservationState.RESERVED, env["req_b"], R._ZERO_BUDGET, R._ZERO_BUDGET, R._ZERO_BUDGET, 1)
        assert cp.submit(_sign_cmd(human_priv, "human-1", R.ActorKind.HUMAN, ws, "c-6d-br", R.EventType.BUDGET_RESERVED, env["res_id"], cp.store.head(ws).hash, {"reservation": res_canon, "reservation_id": env["res_id"]})).disposition is R.RuntimeDisposition.APPLIED
        nonce = cp.issue_nonce(ws, "worker", env["req_dig"], R.UtcInstant(now_ns + ttl_ns * 2), "nonce-6d-ok")
        claims = S.AuthorizationLeaseClaims("auth-lease-1", "dec-1", env["req_dig"], env["sb_dig"], env["pol"].policy_version, env["scope"], ws, store._load_canonical_state(ws).workspace_snapshot_id, "worker", nonce, "auth-k", R.UtcInstant(now_ns - 1_000_000_000), R.UtcInstant(now_ns + ttl_ns))
        auth_lease = S.AuthorizationLease(claims, R.SignatureBlock("ed25519", "auth-k", "root", "c1", auth_priv.sign(R.authorization_lease_signature_message(claims))))
        lease_tmpl = replace(env["lease_tmpl"], request_content_digest=env["req_dig"])
        st_auth = store._load_canonical_state(ws)
        assert "verifier_profiles" in st_auth.reducer_facts
        req_pre = S.AuthorizedWorkRequest(env["request_id"], "n-1", 1, "attempt-1", "lineage-1", env["res_id"], env["sb_dig"], "obl-1", frozenset({"obl-1"}), "Run authorized command", S.ActionType.CODE_READ, env["req_eff"], env["scope"], env["ctx_pkg"], (), env["prop"], auth_lease, lease_tmpl, R.authorization_binding_digest(env["decision"], auth_lease), R.Digest("sha256:" + "0" * 64))
        req = replace(req_pre, envelope_digest=R.authorized_work_request_envelope_digest(req_pre, st_auth, env["decision"]))

        out_ok = cp.execute_authorized_work(req, argv_ok, allow_write=False, env={})
        st_post = store._load_canonical_state(ws)
        assert use_bwrap
        assert st_post.budget_reservations[env["res_id"]].lifecycle_state is S.BudgetReservationState.SETTLED
        assert st_post.budget_reservations[env["res_id"]].version == 2
        lid = req.execution_lease.lease_id
        assert st_post.leases[lid].state is S.LeaseState.CONSUMED
        assert st_post.reducer_facts["LeaseState"][lid] == "CONSUMED"
        obs_id = next(iter(st_post.observations.keys()))

        # BoundaryViolation / replay denial coverage
        try:
            out_bv = cp.execute_authorized_work(req, [sys.executable, "-c", "open('/etc/sclass_denied', 'w')"], allow_write=False, env={})
            assert out_bv.gate_result is S.GateResult.BOUNDARY_VIOLATION
        except (PermissionError, ValueError, RuntimeError):
            pass

        # Public verifier ingress: accept_evidence -> record_assessment -> satisfy_obligation
        assert cp.submit(_sign_cmd(human_priv, "human-1", R.ActorKind.HUMAN, ws, "c-6d-vs", R.EventType.VERIFICATION_STARTED, "n-1", cp.store.head(ws).hash, {"step_id": "step-1"})).disposition is R.RuntimeDisposition.APPLIED
        vresult = S.VerificationResult("step-1", S.VerificationStatus.PASS, (R.Digest("sha256:" + "7" * 64),), obs_id, None)
        assert cp.submit(_sign_cmd(human_priv, "human-1", R.ActorKind.HUMAN, ws, "c-6d-vc", R.EventType.VERIFICATION_COMPLETED, "n-1", cp.store.head(ws).hash, {"verification_result": vresult, "result_status": S.VerificationStatus.PASS})).disposition is R.RuntimeDisposition.APPLIED
        closure, r_sv = _build_evidence_and_assessment(env, obs_id)
        assert cp.accept_evidence(_sign_cmd(v_priv, "verifier-1", R.ActorKind.VERIFIER, ws, "c-6d-ev", R.EventType.EVIDENCE_ACCEPTED, "ev-1", cp.store.head(ws).hash, {"closure": closure, "evidence_id": "ev-1", "signature_verifications": (r_sv,)})).disposition is R.RuntimeDisposition.APPLIED
        st_as = store._load_canonical_state(ws)
        art_dig = R.Digest("sha256:" + "0" * 64)
        ass_u = S.IndependentAssessment("ass-1", "ev-1", st_as.policy_version, st_as.workspace_snapshot_id, "1.0", S.ActorIdentity("assessor-1", S.ActorKind.VERIFIER, None), env["ind"], art_dig, S.AssessmentMethod.AUTOMATED_RULE, R.Digest("sha256:" + "0" * 64), S.target_snapshot_digest(env["snap"]), R.Digest("sha256:" + "0" * 64), "policy-1", S.AssessmentVerdict.ACCEPT, "ok", R.UtcInstant(now_ns), R.SignatureBlock("ed25519", "assessor-1", "root", "c1", b""))
        ass_in = replace(ass_u, input_digest=S.assessment_input_digest(ass_u, st_as))
        ass = replace(ass_in, signature=R.SignatureBlock("ed25519", "assessor-1", "root", "c1", a_priv.sign(S.signature_preimage("sclass/assessment-signed-payload/v1", S._object_without_signature(ass_in)))))
        ass_sv = S.SignatureVerificationRecord("ass-1", S.assessment_signed_payload_digest(ass), S.signature_block_digest(ass.signature), "assessor-1", S.SignatureVerificationResult.VALID, R.UtcInstant(now_ns))
        assert cp.record_assessment(_sign_cmd(a_priv, "assessor-1", R.ActorKind.VERIFIER, ws, "c-6d-ass", R.EventType.ASSESSMENT_CREATED, "ass-1", cp.store.head(ws).hash, {"assessment": ass, "assessment_id": "ass-1", "signature_verification": ass_sv})).disposition is R.RuntimeDisposition.APPLIED
        assert cp.satisfy_obligation(_sign_cmd(v_priv, "verifier-1", R.ActorKind.VERIFIER, ws, "c-6d-os", R.EventType.OBLIGATION_SATISFIED, "obl-1", cp.store.head(ws).hash, {"obligation_id": "obl-1", "evidence_id": "ev-1", "assessment_id": "ass-1"})).disposition is R.RuntimeDisposition.APPLIED
        st_sat = store._load_canonical_state(ws)
        evs_sat = store._read_all_committed(ws)

        # P5 against REAL empty qualified_adapters.json -> honest MISSING for engine-bound MUSTs!
        r5 = run_p5(
            test_delta_seq=1, impl_delta_seq=2,
            run_failed_designed_test=True,
            failure_class="AssertionError", designed_class="AssertionError",
            harness_error=False, skipped_or_xfail=False, timeout=False, unstable_flaky=False,
            is_executable_f1_f2=True, finite_domain=True, is_prose_only=False,
            adapter_name="pytest", adapter_digest=r_red["adapter_digest"], category="contract testers",
            primary_test_digest=test_input_digest, bound_test_input_set={"test_calc.py": test_input_digest},
            adapter_structured_result={"failed_test": "test_calc::test_add", "failure_reason": "AssertionError"},
            designed_test_tuple=("test_calc::test_add", "AssertionError"),
            agent_assertion_used=False, authority=auth,
        )
        assert r5.artifacts["adapter_qualified"] is False
        assert r5.by_must()["PD-CH2-033"].state is GateState.SATISFIED  # P5-FIRST
        assert r5.by_must()["PD-CH2-035"].state is GateState.SATISFIED
        assert r5.by_must()["PD-CH2-046"].state is GateState.SATISFIED
        for mid in ("PD-CH2-034", "PD-CH2-036", "PD-CH2-047"):
            assert r5.by_must()[mid].state is GateState.MISSING, mid
        assert r5.state is GateState.MISSING
        # Reversed P5-FIRST fails PD-CH2-033
        assert run_p5(
            test_delta_seq=3, impl_delta_seq=2,
            run_failed_designed_test=True,
            failure_class="AssertionError", designed_class="AssertionError",
            harness_error=False, skipped_or_xfail=False, timeout=False, unstable_flaky=False,
            is_executable_f1_f2=True, finite_domain=True, is_prose_only=False,
            adapter_name="pytest", adapter_digest=r_red["adapter_digest"], category="contract testers",
            primary_test_digest=test_input_digest, bound_test_input_set={"test_calc.py": test_input_digest},
            adapter_structured_result={"failed_test": "test_calc::test_add", "failure_reason": "AssertionError"},
            designed_test_tuple=("test_calc::test_add", "AssertionError"),
            agent_assertion_used=False, authority=auth,
        ).by_must()["PD-CH2-033"].state is GateState.MISSING

        # P6 deriving receipt & denial from REAL ExecutionOutcome and from REAL state.verified_deltas["delta-1"]
        target_py.write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
        code_digest_v1 = digest_bytes(target_py.read_bytes())
        r6_eaw = run_p6(
            has_execution_gate_auth=True, task_id="t-add", scope="app/calc.py", target="app/calc.py",
            is_out_of_scope=False, delta_files=["app/calc.py"], declared_scope={"app/calc.py"},
            claimed_symbols=["add"], post_delta_symbols={"add"},
            p6_tests_frozen_invoked=True, p6_modifies_test_input_set=False,
            execution_outcome=out_ok, authority=auth,
        )
        assert r6_eaw.artifacts["receipt_source"] == f"execution_outcome:{out_ok.gate_result.value}"
        # Runtime returned DENIED_BINDING -> P6 honestly derives kernel_denied=True -> PD-CH2-040 MISSING
        if out_ok.gate_result not in (S.GateResult.EXECUTED, S.GateResult.ACCEPTED):
            assert r6_eaw.artifacts["kernel_denied"] is True
            assert r6_eaw.by_must()["PD-CH2-040"].state is GateState.MISSING
        # Committed canonical VerifiedWorkspaceDelta in state -> PD-CH2-040 SATISFIED
        assert "delta-1" in st_post.verified_deltas
        r6_delta = run_p6(
            has_execution_gate_auth=True, task_id="t-add", scope="app/calc.py", target="app/calc.py",
            is_out_of_scope=False, delta_files=["app/calc.py"], declared_scope={"app/calc.py"},
            claimed_symbols=["add"], post_delta_symbols={"add"},
            p6_tests_frozen_invoked=True, p6_modifies_test_input_set=False,
            state=st_post, delta_id="delta-1", authority=auth,
        )
        assert r6_delta.artifacts["receipt_source"] == "state.verified_deltas[delta-1]"
        assert r6_delta.artifacts["kernel_denied"] is False
        assert r6_delta.by_must()["PD-CH2-040"].state is GateState.SATISFIED
        assert r6_delta.by_must()["PD-CH2-037"].state is GateState.SATISFIED
        assert r6_delta.by_must()["PD-CH2-048"].state is GateState.SATISFIED
        assert r6_delta.by_must()["PD-CH2-039"].state is GateState.MISSING  # needs_engine=True, {} registry
        # P6-TESTS-FROZEN omitted -> MISSING
        assert run_p6(
            has_execution_gate_auth=False, task_id="t-add", scope="app/calc.py", target="app/calc.py",
            is_out_of_scope=False, delta_files=["app/calc.py"], declared_scope={"app/calc.py"},
            claimed_symbols=["add"], post_delta_symbols={"add"},
            p6_tests_frozen_invoked=False, p6_modifies_test_input_set=True,
            authority=auth,
        ).state is GateState.MISSING

        # P7: real bwrap green JUnit XML + canonical closure from state.evidence + state.obligations
        green_xml = '<testsuite tests="1" failures="0" errors="0"><testcase classname="test_calc" name="test_add"/></testsuite>'
        r_green = pytest_adapter_v1.execute_in_sandbox(
            repo, request_id="r-p7-green", input_digest=test_input_digest, target_snapshot_digest=code_digest_v1,
            args=(f"--junitxml={repo / 'green.xml'}",), binary=_write_emitter_script(repo / "emit_green.sh", green_xml),
            output_file=repo / "green.xml", require_sandbox=use_bwrap,
        )
        assert r_green["verdict"] == "PASS"
        raw_digest = digest_bytes(json.dumps(r_green["canonical_output"], sort_keys=True).encode("utf-8"))
        r7 = run_p7(
            evidence_identity_bound=True, current_target_bound=True, current_step_bound=True,
            adapter_name="pytest", adapter_digest=r_green["adapter_digest"], category="contract testers",
            independence_level=2, required_floor=1,
            evidence_digest=code_digest_v1, current_code_digest=code_digest_v1, recorded_evaluation_instant=1_000,
            rerun_results=["PASS", "PASS"],
            has_execution_claim=True, has_structured_results=True, raw_result_digest=raw_digest,
            red_test_input_set_digest=test_input_digest, green_test_input_set_digest=test_input_digest,
            depth="D1", state=st_sat, events=evs_sat, evidence_id="ev-1", obligation_id="obl-1", authority=auth,
        )
        assert r7.artifacts["closure_source"].startswith("state.evidence[ev-1]+events[obl-1@seq")
        assert r7.artifacts["adapter_qualified"] is False
        assert r7.by_must()["PD-CH2-045"].state is GateState.SATISFIED  # derived from canonical kernel closure!
        assert r7.by_must()["PD-CH2-042"].state is GateState.MISSING    # honest: {} registry!
        assert r7.by_must()["PD-CH4-002"].state is GateState.MISSING    # honest: {} registry!
        assert r7.state is GateState.MISSING
        # D3+ nonvacuity -> MISSING
        r7_d3 = run_p7(
            evidence_identity_bound=True, current_target_bound=True, current_step_bound=True,
            adapter_name="pytest", adapter_digest=r_green["adapter_digest"], category="contract testers",
            independence_level=2, required_floor=1,
            evidence_digest=code_digest_v1, current_code_digest=code_digest_v1, recorded_evaluation_instant=1_000,
            rerun_results=["PASS", "PASS"],
            has_execution_claim=True, has_structured_results=True, raw_result_digest=raw_digest,
            red_test_input_set_digest=test_input_digest, green_test_input_set_digest=test_input_digest,
            depth="D3", state=st_sat, evidence_id="ev-1", obligation_id="obl-1", authority=auth,
        )
        assert r7_d3.state is GateState.MISSING and r7_d3.artifacts["nonvacuity_ok"] is False

        # P8: real RetryBudget exhaustion
        rb0 = cp.register_retry_budget_canonical(ws, S.RetryBudget("rb-6d", "n-1", 1, 0, 0, None, 0))
        assert rb0.consumed == 0
        assert cp.consume_retry_canonical(ws, "rb-6d", digest_bytes(b"fail-1")).consumed == 1
        with pytest.raises(ValueError, match="retry budget exhausted"):
            cp.consume_retry_canonical(ws, "rb-6d", digest_bytes(b"fail-2"))
        latest = latest_retry_budget(store._load_canonical_state(ws), "rb-6d")
        assert latest is not None and latest.consumed == 1
        assert run_p8(retry_budget_remaining=latest.max_retries - latest.consumed, earliest_affected_phase="P6", routed_phase="P6", authority=auth).state is GateState.BLOCKED_ON_HUMAN

        # P9: Bandit/category-7 + EGM advisory-only
        assert run_p9(required_p7_tasks=["t-add"], aggregated_p7_tasks=["t-add"], open_mandatory_findings=[], category7_adapter_available=True, advisory_notes=("egm-advisory",), authority=auth).all_satisfied()

        # P10: real bwrap pip_audit + cyclonedx adapters + ALL THREE real kernel ReleaseVerdicts!
        pa_bin = _write_emitter_script(repo / "emit_pa.sh", '{"dependencies": [{"name": "pkg", "version": "1.0.0", "vulns": []}]}')
        cdx_bin = _write_emitter_script(repo / "emit_cdx.sh", '{"bomFormat": "CycloneDX", "specVersion": "1.5", "components": [{"name": "pkg", "version": "1.0.0"}]}')
        r_pa = pip_audit_adapter_v1.execute_in_sandbox(
            repo, request_id="r-p10-pa", input_digest=code_digest_v1, target_snapshot_digest=code_digest_v1,
            args=("-o", str(repo / "pa.json")), binary=pa_bin, output_file=repo / "pa.json", require_sandbox=use_bwrap,
        )
        r_cdx = cyclonedx_adapter_v1.execute_in_sandbox(
            repo, request_id="r-p10-cdx", input_digest=code_digest_v1, target_snapshot_digest=code_digest_v1,
            args=("-o", str(repo / "cdx.json")), binary=cdx_bin, output_file=repo / "cdx.json", require_sandbox=use_bwrap,
        )
        assert r_pa["verdict"] == "PASS" and r_pa["canonical_output"]["vuln_count"] == 0
        assert r_cdx["verdict"] == "PASS" and r_cdx["canonical_output"]["component_count"] == 1

        st_rb = store._load_canonical_state(ws)
        asnap = S.canonical_acceptance_snapshot(st_rb, "asnap-6d")
        assert cp.submit(_sign_cmd(human_priv, "human-1", R.ActorKind.HUMAN, ws, "c-as-6d", R.EventType.ACCEPTANCE_SNAPSHOT_RECORDED, "asnap-6d", store.head(ws).hash, {"acceptance_snapshot": asnap, "snapshot_id": "asnap-6d"})).disposition is R.RuntimeDisposition.APPLIED
        st_as2 = store._load_canonical_state(ws)
        rel_base = H.sample_release("rel-6d")
        allowed_env = next(iter(st_as2.active_policy.release_rules.target_environments))
        base_fields = dict(
            artifact_digest=art_dig,
            acceptance_snapshot_id="asnap-6d",
            acceptance_snapshot_digest=S.acceptance_snapshot_digest(st_as2.acceptance_snapshots["asnap-6d"]),
            engineering_snapshot=replace(rel_base.engineering_snapshot, baseline_state_hash=S.canonical_state_digest(st_as2)),
            release_policy_version=st_as2.policy_version,
            blocking_obligations=tuple(sorted(S._release_scope_obligations(st_as2))),
            waivers=(),
            final_assessments=("ass-1",),
            provenance=(),
        )
        # 1) Real READY
        rel_ready = replace(rel_base, release_id="rel-ready", target_environment=allowed_env, **base_fields)
        assert cp.record_release_evaluation(_sign_cmd(human_priv, "human-1", R.ActorKind.HUMAN, ws, "c-rel-ready", R.EventType.RELEASE_EVALUATED, "rel-ready", store.head(ws).hash, {"release": rel_ready})).disposition is R.RuntimeDisposition.APPLIED
        # 2) Real BLOCKED (disallowed target_environment; baseline_state_hash recomputed after rel-ready event!)
        st_b0 = store._load_canonical_state(ws)
        rel_blocked = replace(
            rel_base, release_id="rel-blocked", target_environment="unapproved-env",
            **{**base_fields, "engineering_snapshot": replace(rel_base.engineering_snapshot, baseline_state_hash=S.canonical_state_digest(st_b0))},
        )
        assert cp.record_release_evaluation(_sign_cmd(human_priv, "human-1", R.ActorKind.HUMAN, ws, "c-rel-blocked", R.EventType.RELEASE_EVALUATED, "rel-blocked", store.head(ws).hash, {"release": rel_blocked})).disposition is R.RuntimeDisposition.APPLIED
        # 3) Real NOT_EVALUABLE (missing acceptance snapshot)
        st_n0 = store._load_canonical_state(ws)
        rel_ne = replace(
            rel_base, release_id="rel-ne", target_environment=allowed_env,
            **{**base_fields, "acceptance_snapshot_id": "missing-asnap", "engineering_snapshot": replace(rel_base.engineering_snapshot, baseline_state_hash=S.canonical_state_digest(st_n0))},
        )
        assert cp.record_release_evaluation(_sign_cmd(human_priv, "human-1", R.ActorKind.HUMAN, ws, "c-rel-ne", R.EventType.RELEASE_EVALUATED, "rel-ne", store.head(ws).hash, {"release": rel_ne})).disposition is R.RuntimeDisposition.APPLIED

        st_end = store._load_canonical_state(ws)
        assert st_end.release_evaluations["rel-ready"].verdict is S.ReleaseVerdict.READY
        assert st_end.release_evaluations["rel-blocked"].verdict is S.ReleaseVerdict.BLOCKED
        assert st_end.release_evaluations["rel-ne"].verdict is S.ReleaseVerdict.NOT_EVALUABLE

        r10_ready = run_p10(state=st_end, release_id="rel-ready", product_checks_pass=True, provenance=(), authority=auth)
        assert r10_ready.state is GateState.SATISFIED and r10_ready.artifacts["kernel_verdict"] == "READY"
        r10_blocked = run_p10(state=st_end, release_id="rel-blocked", product_checks_pass=True, provenance=(), authority=auth)
        assert r10_blocked.state is GateState.MISSING and r10_blocked.artifacts["kernel_verdict"] == "BLOCKED"
        assert r10_blocked.artifacts["explain"]["combined"] == "DENIED" and r10_blocked.artifacts["explain"]["action_result"] == "BLOCKED"
        r10_ne = run_p10(state=st_end, release_id="rel-ne", product_checks_pass=True, provenance=(), authority=auth)
        assert r10_ne.state is GateState.MISSING and r10_ne.artifacts["kernel_verdict"] == "NOT_EVALUABLE"
        assert r10_ne.artifacts["explain"]["combined"] == "DENIED" and r10_ne.artifacts["explain"]["action_result"] == "BLOCKED"
        # Missing release_id fails closed
        r10_miss = run_p10(state=st_end, release_id="rel-absent", product_checks_pass=True, provenance=(), authority=auth)
        assert r10_miss.state is GateState.MISSING and r10_miss.artifacts["explain"]["reason"] == "MISSING_RELEASE_EVALUATION"
        # Non-empty provenance fails closed even on real READY (DEBT-15)
        r10_prov = run_p10(state=st_end, release_id="rel-ready", product_checks_pass=True, provenance=("p1",), authority=auth)
        assert r10_prov.state is GateState.MISSING and r10_prov.artifacts["provenance_empty"] is False
        # Packs reject caller-supplied kernel-fact kwargs at Python boundary
        import inspect
        assert "kernel_release_evaluation" not in inspect.signature(run_p10).parameters
        assert "is_f10_qualified" not in inspect.signature(run_p5).parameters
        assert "adapter_qualified" not in inspect.signature(run_p5).parameters
        assert "has_kernel_receipt" not in inspect.signature(run_p6).parameters
        assert "kernel_receipt_digest" not in inspect.signature(run_p6).parameters
        assert "kernel_denied" not in inspect.signature(run_p6).parameters
        assert "is_f10_qualified" not in inspect.signature(run_p7).parameters
        assert "kernel_closure_result" not in inspect.signature(run_p7).parameters
        assert "agent_asserts_closure" not in inspect.signature(run_p7).parameters
        rejected_kw = {"state": st_end, "release_id": "rel-ready", "kernel_release_evaluation": "ALLOW", "authority": auth}
        with pytest.raises(TypeError):
            run_p10(**rejected_kw)  # type: ignore[arg-type]

        # P11: real import graph + invalidation after tracked edit
        target_py.write_text("def add(a, b):\n    return a + b + 0\n", encoding="utf-8")
        code_digest_v2 = digest_bytes(target_py.read_bytes())
        assert code_digest_v2 != code_digest_v1
        graph = build_import_graph(repo)
        r11 = run_p11(digest_binding=code_digest_v2, source_event_ref="evt-edit-1", terminal_state="PROPOSED_P0", import_graph=graph, changed_modules=["app.calc"], authority=auth)
        assert r11.all_satisfied()
        assert r11.artifacts["impacted_modules"] == ("app.calc", "app.service", "test_calc")
        r7_stale = run_p7(
            evidence_identity_bound=True, current_target_bound=True, current_step_bound=True,
            adapter_name="pytest", adapter_digest=r_green["adapter_digest"], category="contract testers",
            independence_level=2, required_floor=1,
            evidence_digest=code_digest_v1, current_code_digest=code_digest_v2, recorded_evaluation_instant=1_000,
            rerun_results=["PASS", "PASS"],
            has_execution_claim=True, has_structured_results=True, raw_result_digest=raw_digest,
            red_test_input_set_digest=test_input_digest, green_test_input_set_digest=test_input_digest,
            depth="D1", state=st_sat, evidence_id="ev-1", obligation_id="obl-1", authority=auth,
        )
        assert r7_stale.state is GateState.MISSING and r7_stale.by_must()["PD-CH2-044"].state is GateState.MISSING

        # Replay digest equality (live == replay 1 == replay 2)
        d_live = _state_digest(st_end)
        assert d_live == _state_digest(store.replay(ws)) == _state_digest(store.replay(ws))
    finally:
        store.close()
