"""PR 7a real-path and real-record tests (zero kernel mocks, L1/L2/L35)."""
from __future__ import annotations

import dataclasses
import hashlib
import json
import pathlib
import subprocess
import sys
from types import SimpleNamespace

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

_REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
for _p in (_REPO_ROOT / "10-CONFORMANCE", _REPO_ROOT / "20-RUNTIME"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import sclass_semantics_v6_0_1 as S  # noqa: E402

from sclass.config.canonical import QUALIFIED_EVALUATOR_BOUNDARY, sha256_prefixed  # noqa: E402
from sclass.lifecycle.kernel_view import (  # noqa: E402
    derive_canonical_closure,
    derive_kernel_receipt,
    derive_obligation_status_from_events,
    derive_release_bindings,
    derive_release_verdict,
)
from sclass.lifecycle.run import _are_replays_equal  # noqa: E402
from sclass.lifecycle.t0_inputs import derive_independence_and_floor  # noqa: E402
from sclass.product.audit_export import (  # noqa: E402
    export_audit_bundle,
    rerun_bundle_gates,
    write_audit_bundle,
)
from sclass.product.f4_lane_selection import required_independence_dimensions  # noqa: E402
from sclass.product.gate import GateState  # noqa: E402
from sclass.product.gate_evaluator import evaluate_f5_gate  # noqa: E402
from sclass.product.producers.b2_f4_f8 import (  # noqa: E402
    CeremonyComputationInputs,
    DeterminismInputs,
    produce_pd_f4_001,
    produce_pd_f4_002,
    produce_pd_f4_003,
    produce_pd_f4_004,
    produce_pd_f4_005,
    produce_pd_f5_002,
    produce_pd_f5_003,
    produce_pd_f5_004,
    produce_pd_f5_005,
)
from sclass.product.producers.b3_qualification import (  # noqa: E402
    AdapterQualificationDisclosureInput,
    produce_pd_ch3_011,
)
from sclass.product.registry import evaluate  # noqa: E402
from sclass.qualification.adapter_registry import (  # noqa: E402
    REGISTRY_ENTRY_STATUS_KEY,
    is_adapter_qualified,
    load_qualified_adapters,
    register_qualified_adapter,
)
from sclass.qualification.adapters import bandit_adapter_v1  # noqa: E402
from sclass.qualification.contract_constants import OSS_QUALIFICATION_FIELDS  # noqa: E402
from sclass.qualification.f10_validation import compute_sha256_json
from tests.helpers.f10_approval_payload import build_approval_context_payload  # noqa: E402
from sclass.qualification.trust_keys import load_trusted_registry_keys  # noqa: E402
from tests.helpers.qualification_helpers import test_only_registry_authority  # noqa: E402

_H_A = "sha256:" + hashlib.sha256(b"7a-a").hexdigest()
_H_B = "sha256:" + hashlib.sha256(b"7a-b").hexdigest()


def _write_temp_trusted_key(tmp_path: pathlib.Path, key_id: str = "key-alice", principal_id: str = "alice"):
    priv = Ed25519PrivateKey.generate()
    pub_hex = priv.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex()
    kf = tmp_path / "trusted_keys.json"
    kf.write_text(
        json.dumps(
            {
                "schema_version": "1.0",
                "trusted_keys": [
                    {
                        "key_id": key_id,
                        "trust_root": "sclass-root",
                        "principal_id": principal_id,
                        "public_key_hex": pub_hex,
                        "status": "ACTIVE",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    return priv, kf


def test_7a1_kernel_view_typed_and_rejects_fakes() -> None:
    # Duck-typed SimpleNamespace objects are rejected fail-closed
    fake_state = SimpleNamespace(
        evidence={"ev-1": SimpleNamespace(verdict="SATISFIED")},
        obligations=SimpleNamespace(_obligations={"obl-1": SimpleNamespace(status="SATISFIED", satisfied_by="ev-1")}),
        verified_deltas={"d1": SimpleNamespace(delta_digest=_H_A)},
        release_evaluations={"r1": SimpleNamespace(verdict="READY")},
        releases={"r1": SimpleNamespace(release_policy_version="1", acceptance_snapshot_id=None, engineering_snapshot=None)},
    )
    assert derive_kernel_receipt(execution_outcome=None, state=fake_state, delta_id="d1") == (False, None, True, "NONE")
    assert derive_canonical_closure(state=fake_state, events=(), evidence_id="ev-1", obligation_id="obl-1") == (None, "NONE")
    assert derive_release_verdict(fake_state, "r1") == ("DENIED", "MISSING")
    assert derive_release_bindings(fake_state, "r1") == {}

    # Real typed state + committed CanonicalEvent stream
    st = S.genesis_engineering_state("ws-7a")
    delta = S.VerifiedWorkspaceDelta(
        delta_id="d1", source_snapshot_id="s0", source_workspace_digest=S.Digest(_H_A),
        target_snapshot_digest=S.Digest(_H_A), expected_post_workspace_digest=S.Digest(_H_B),
        mutations=(), verification_evidence_id="ev-1", verifier_identity="v1",
        verifier_attestation_digest=S.Digest(_H_A), delta_digest=S.Digest(_H_B),
    )
    st_delta = dataclasses.replace(st, verified_deltas=S.FrozenMap.from_items([("d1", delta)]))
    assert derive_kernel_receipt(execution_outcome=None, state=st_delta, delta_id="d1") == (
        True, _H_B, False, "state.verified_deltas[d1]"
    )

    obl = S.Obligation(
        obligation_id="obl-1", objective_id="obj-1", revision=1, description="d",
        kind=S.ObligationKind.FUNCTIONAL, risk_tier=S.RiskTier.LOW, status=S.ObligationStatus.PENDING,
        depends_on=frozenset(), acceptance_contract_id="ac-1", satisfied_by=None,
    )
    actor = S.ActorIdentity("v1", S.ActorKind.VERIFIER, None)
    e1 = S.CanonicalEvent.create(
        "e-1", "c-1", "ws-7a", 1, S.EventType.OBLIGATION_CREATED, 1, "obl-1", actor,
        "", "cor-1", S.FrozenMap.from_items([("obligation", obl), ("obligation_id", "obl-1")]),
        S.GENESIS_EVENT_HASH, "1", "6.0.1", S.UtcInstant(1),
    )
    e2 = S.CanonicalEvent.create(
        "e-2", "c-2", "ws-7a", 2, S.EventType.OBLIGATION_SATISFIED, 1, "obl-1", actor,
        "e-1", "cor-1", S.FrozenMap.from_items([("obligation_id", "obl-1"), ("evidence_id", "ev-1"), ("assessment_id", "ass-1")]),
        e1.event_hash, "1", "6.0.1", S.UtcInstant(2),
    )
    assert derive_obligation_status_from_events(None, "obl-1") == (None, None, "events:MISSING")
    assert derive_obligation_status_from_events((e1, e2), "obl-1")[0:2] == ("SATISFIED", "ev-1")


def test_7a2_cli_audit_export_subprocess_modes(tmp_path: pathlib.Path) -> None:
    db = tmp_path / "cli.sqlite"
    out = tmp_path / "exported.json"
    # 1. Missing --source-bundle refused (rc 2)
    p_miss = subprocess.run(
        [sys.executable, "-m", "sclass.cli", "--db", str(db), "audit", "export", "--out", str(out)],
        capture_output=True, text=True, cwd=_REPO_ROOT,
    )
    assert p_miss.returncode == 2
    assert "source-bundle" in p_miss.stderr
    assert not out.exists()

    # 2. Valid recorded bundle re-exported and replayed cleanly
    src_bundle = tmp_path / "recorded.json"
    inp = {"independence_level": 2, "required_floor": 2}
    rec_out = evaluate("PD-CH2-043", inp, authority=None)
    bundle = export_audit_bundle([{"must_id": "PD-CH2-043", "inputs": inp, "output": rec_out}], workspace_id="ws-7a")
    write_audit_bundle(bundle, src_bundle)

    p_ok = subprocess.run(
        [sys.executable, "-m", "sclass.cli", "--db", str(db), "audit", "export", "--source-bundle", str(src_bundle), "--out", str(out)],
        capture_output=True, text=True, cwd=_REPO_ROOT,
    )
    assert p_ok.returncode == 0, p_ok.stderr
    exported = json.loads(out.read_text(encoding="utf-8"))
    assert exported["gates"][0]["inputs"] == inp
    replayed = rerun_bundle_gates(exported, authority=None)
    assert replayed[0].state == rec_out.state

    # 3. Tampered bundle rejected (rc 1)
    tampered = json.loads(src_bundle.read_text(encoding="utf-8"))
    tampered["gates"][0]["inputs"]["independence_level"] = 99
    tampered_path = tmp_path / "tampered.json"
    tampered_path.write_text(json.dumps(tampered), encoding="utf-8")
    p_bad = subprocess.run(
        [sys.executable, "-m", "sclass.cli", "--db", str(db), "audit", "export", "--source-bundle", str(tampered_path), "--out", str(out)],
        capture_output=True, text=True, cwd=_REPO_ROOT,
    )
    assert p_bad.returncode == 1


def test_7a3_pd_ch2_043_independence_floor_table() -> None:
    expected = {"D0": 0, "D1": 0, "D2": 2, "D3": 3, "D4": 4, "D5": 5}
    auth = test_only_registry_authority()
    for depth, floor in expected.items():
        assert required_independence_dimensions(depth) == floor
        _, got_floor, src = derive_independence_and_floor(depth, None, S.RiskTier.LOW)
        assert got_floor == floor
        assert "INDEPENDENCE_FLOOR_TABLE" in src
        assert evaluate("PD-CH2-043", {"independence_level": floor, "required_floor": floor, "depth": depth}, authority=auth).state is GateState.SATISFIED
        if floor > 0:
            assert evaluate("PD-CH2-043", {"independence_level": floor - 1, "required_floor": floor, "depth": depth}, authority=auth).state is GateState.MISSING
            assert evaluate("PD-CH2-043", {"independence_level": floor, "required_floor": floor - 1, "depth": depth}, authority=auth).state is GateState.MISSING
    assert evaluate("PD-CH2-043", {"independence_level": 0, "required_floor": 0}, authority=auth).state is GateState.MISSING
    assert evaluate("PD-CH2-043", {"independence_level": 0, "required_floor": 0, "depth": "D2"}, authority=auth).state is GateState.MISSING
    assert evaluate("PD-CH2-043", {"independence_level": -1, "required_floor": 0, "depth": "D0"}, authority=auth).state is GateState.MISSING
    assert evaluate("PD-CH2-043", {"independence_level": 0, "required_floor": -1, "depth": "D0"}, authority=auth).state is GateState.MISSING


def test_7a4_pd_ch2_014_required_invariants_subset_check() -> None:
    auth = test_only_registry_authority()
    # Unrelated invariant rejected when required_invariants supplied
    r_bad = evaluate(
        "PD-CH2-014",
        {"domain_entities": [{"name": "Order", "invariants": ["unrelated_inv"]}], "required_invariants": ["total >= 0"]},
        authority=auth,
    )
    assert r_bad.state is GateState.MISSING
    assert "total >= 0" in r_bad.detail
    # Covered subset satisfied
    r_ok = evaluate(
        "PD-CH2-014",
        {"domain_entities": [{"name": "Order", "invariants": ["total >= 0", "extra"]}], "required_invariants": ["total >= 0"]},
        authority=auth,
    )
    assert r_ok.state is GateState.SATISFIED
    # Empty / wrong-type required_invariants rejected
    assert evaluate(
        "PD-CH2-014",
        {"domain_entities": [{"name": "Order", "invariants": ["a"]}], "required_invariants": []},
        authority=auth,
    ).state is GateState.MISSING
    assert evaluate(
        "PD-CH2-014",
        {"domain_entities": [{"name": "Order", "invariants": ["a"]}], "required_invariants": "a"},
        authority=auth,
    ).state is GateState.MISSING


def test_7a7_are_replays_equal_rejects_empty_and_mismatch() -> None:
    assert _are_replays_equal([], _H_A, _H_A, _H_A) is False
    assert _are_replays_equal([object()], _H_A, _H_A, _H_B) is False
    assert _are_replays_equal([object()], _H_A, _H_A, _H_A) is True


def test_7a8_bandit_uses_own_adapter_category() -> None:
    assert bandit_adapter_v1.ADAPTER_CATEGORY == "security/supply-chain"
    assert is_adapter_qualified("bandit", category=bandit_adapter_v1.ADAPTER_CATEGORY) is False


def test_7a10a_pd_ch3_011_real_registry_writer_round_trip(tmp_path: pathlib.Path) -> None:
    from sclass.qualification.conformance_runner import ConformanceSuiteResult, ConformanceVerdict
    from sclass.qualification.contract_constants import ADDITIONAL_PRODUCT_TESTS, FROZEN_ADAPTER_TESTS
    from sclass.qualification.facts import FactsVerdict, FactsVerificationResult
    from sclass.qualification.record_generator import ORDERED_16_FIELDS, generate_qualification_record
    from sclass.qualification.sandbox_runner import SandboxInstallResult, SandboxVerdict

    auth = test_only_registry_authority()
    priv, kf = _write_temp_trusted_key(tmp_path)
    store_file = tmp_path / "qualified_adapters.json"
    hex_a = _H_A.removeprefix("sha256:")
    facts = FactsVerificationResult("jsonschema", FactsVerdict.VERIFIED, (), "L2", "PERMISSIVE", ("MIT",), "1" * 40, hex_a)
    sandbox = SandboxInstallResult(SandboxVerdict.VERIFIED, True, "BUBBLEWRAP", (), "tx.log", hex_a, hex_a, 1, 0)
    conf = ConformanceSuiteResult(
        adapter_id="jsonschema", adapter_version="1.0.0", adapter_digest=hex_a,
        category="schema validators", verdict=ConformanceVerdict.QUALIFIED,
        frozen_results={k: {"result": "PASS"} for k in FROZEN_ADAPTER_TESTS},
        additional_results={k: {"result": "PASS"} for k in ADDITIONAL_PRODUCT_TESTS},
        provenance_bindings=(), latency_breaches=(), failure_reasons=(), report_digest=hex_a,
    )
    vals = {f: f"v-{f}" for f in ORDERED_16_FIELDS if f not in ("qualification_status", "record_digest")}
    refs = {f: {"file_path": f"{f}.json", "sha256": hex_a} for f in vals}
    qual_rec = generate_qualification_record(
        tool_id="jsonschema", category="schema validators", as_of="2026-12-30",
        facts_result=facts, sandbox_result=sandbox, conformance_result=conf,
        field_values=vals, field_evidence_refs=refs,
    )
    ap = build_approval_context_payload(
        requester_principal_id="bob", approver_principal_id="alice", adapter_digest=_H_A
    )
    out = register_qualified_adapter(
        store_path=store_file,
        adapter_id="jsonschema",
        adapter_version="1.0.0",
        adapter_digest=_H_A,
        category="schema validators",
        qualification_record_ref="rec-1",
        qualification_record=qual_rec,
        approval_set=ap["approval_set"],
        approval_context=ap["approval_context"],
        signing_private_key=priv,
        signer_key_id="key-alice",
        signer_trust_root="sclass-root",
        signer_principal_id="alice",
        trusted_keys_path=kf,
    )
    entry = out["adapters"]["jsonschema"]
    assert entry[REGISTRY_ENTRY_STATUS_KEY] == "QUALIFIED"
    loaded = load_qualified_adapters(store_file, trusted_keys_path=kf)
    assert "jsonschema" in loaded

    # Real writer -> real loader -> real producer (NO override dict!)
    out_ok = produce_pd_ch3_011(
        AdapterQualificationDisclosureInput(
            "jsonschema", True, qualified_store_dir=store_file, trusted_keys_path=kf
        ),
        authority=auth,
    )
    assert out_ok.state is GateState.SATISFIED

    # Wrong status / stale wrong key / wrong type give not-qualified
    for bad_rec in (
        {REGISTRY_ENTRY_STATUS_KEY: "REVOKED"},
        {"qualification_status": "QUALIFIED"},
        {REGISTRY_ENTRY_STATUS_KEY: True},
    ):
        out_bad = produce_pd_ch3_011(
            AdapterQualificationDisclosureInput("jsonschema", True, qualified_adapters_override={"jsonschema": bad_rec}),
            authority=auth,
        )
        assert out_bad.state is GateState.MISSING


def test_7a10b_b2_f4_f8_omitted_inputs_fail_closed() -> None:
    auth = test_only_registry_authority()
    cer = CeremonyComputationInputs("FEATURE", "STANDARD", "STANDARD", "D1")
    for fn in (produce_pd_f4_001, produce_pd_f4_002, produce_pd_f4_003, produce_pd_f4_004, produce_pd_f4_005):
        assert fn(cer, authority=auth).state is GateState.MISSING

    det = DeterminismInputs("P5", {"target": "t1"}, {"skill": "s1"}, "v1", "1.0", "2026-11-22T00:00:00Z")
    for fn in (produce_pd_f5_002, produce_pd_f5_003, produce_pd_f5_004, produce_pd_f5_005):
        assert fn(det, authority=auth).state is GateState.MISSING


@pytest.mark.parametrize(
    "label,digests",
    [
        ("omitted", None),
        ("empty", []),
        ("zero_prefixed", ["sha256:" + "0" * 64]),
        ("zero_bare", ["0" * 64]),
        ("bad_type", "not-a-seq"),
    ],
)
def test_7a10c_pd_f5_004_r34_01_with_pinned_evaluator_version(label: str, digests: object) -> None:
    auth = test_only_registry_authority()
    ev: dict[str, object] = {
        "phase": "P5",
        "canonical_state_binding": {"target": "t1"},
        "pinned_guidance": {"skill": "s1"},
        "policy_version": "v1",
        "evaluator_version": "1.0",
        "evaluation_instant": "2026-11-22T00:00:00Z",
        "pinned_evaluator_version": "1.0",
    }
    if digests is not None:
        ev["relevant_input_digests"] = digests
    out = evaluate("PD-F5-004", ev, authority=auth)
    assert out.state is GateState.MISSING, f"{label}: {out}"
    assert out.must_id == "PD-F5-004"

    # Also direct gate_evaluator check
    f5_res = evaluate_f5_gate(
        phase="P5", canonical_state_binding={"target": "t1"}, pinned_guidance={"skill": "s1"},
        policy_version="v1", evaluator_version="1.0", evaluation_instant="2026-11-22T00:00:00Z",
        pinned_evaluator_version="1.0", relevant_input_digests=(None if digests is None else digests),  # type: ignore[arg-type]
        caller_authority=QUALIFIED_EVALUATOR_BOUNDARY, require_relevant_input_digests=True,
    ) if not isinstance(digests, str) else None
    if f5_res is not None:
        assert f5_res.state is GateState.MISSING
        assert f5_res.product_gate.must_id == "PD-F5-004"


def test_7a10d_trust_keys_rejects_all_zero_public_key(tmp_path: pathlib.Path) -> None:
    kf = tmp_path / "zero_key.json"
    kf.write_text(
        json.dumps(
            {
                "schema_version": "1.0",
                "trusted_keys": [
                    {
                        "key_id": "k0",
                        "trust_root": "sclass-root",
                        "principal_id": "p",
                        "public_key_hex": "0" * 64,
                        "status": "ACTIVE",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    assert load_trusted_registry_keys(kf) == ()


def test_7a1_kernel_view_all_branches() -> None:
    import sclass_runtime_v6_0_1 as R
    from sclass.lifecycle.kernel_view import _digest_str, _enum_value

    assert _enum_value(S.EventType.OBLIGATION_CREATED) == "ObligationCreated"
    assert _enum_value("PLAIN") == "PLAIN"
    assert _digest_str(_H_A) == _H_A
    assert _digest_str("   ") is None
    assert _digest_str(123) is None

    # ExecutionOutcome branches
    wr = SimpleNamespace(output_digest=_H_B)
    eo_ok = R.ExecutionOutcome(request_id="req-1", gate_result=S.GateResult.EXECUTED, work_result=wr, observation_id="obs-1")
    assert derive_kernel_receipt(execution_outcome=eo_ok, state=None, delta_id=None) == (True, _H_B, False, "execution_outcome:EXECUTED")
    eo_obs = R.ExecutionOutcome(request_id="req-2", gate_result=S.GateResult.ACCEPTED, work_result=None, observation_id="obs-only")
    assert derive_kernel_receipt(execution_outcome=eo_obs, state=None, delta_id=None) == (True, "obs-only", False, "execution_outcome:ACCEPTED")
    eo_empty = R.ExecutionOutcome(request_id="req-3", gate_result=S.GateResult.DENIED_BINDING, work_result=None, observation_id="")
    assert derive_kernel_receipt(execution_outcome=eo_empty, state=None, delta_id=None) == (False, None, True, "execution_outcome:DENIED_BINDING")
    eo_bad_obs = R.ExecutionOutcome(request_id="req-4", gate_result=S.GateResult.ACCEPTED, work_result=None, observation_id=123)  # type: ignore[arg-type]
    assert derive_kernel_receipt(execution_outcome=eo_bad_obs, state=None, delta_id=None) == (False, None, False, "execution_outcome:ACCEPTED")

    st = S.genesis_engineering_state("ws-kv")
    assert derive_kernel_receipt(execution_outcome=None, state=st, delta_id="missing") == (False, None, True, "state.verified_deltas[missing]:MISSING")
    assert derive_kernel_receipt(execution_outcome=None, state=st, delta_id="") == (False, None, True, "NONE")
    delta_bad = SimpleNamespace(delta_digest=_H_A)
    st_bad_delta = dataclasses.replace(st, verified_deltas=S.FrozenMap.from_items([("d-bad", delta_bad)]))
    assert derive_kernel_receipt(execution_outcome=None, state=st_bad_delta, delta_id="d-bad") == (False, None, True, "state.verified_deltas[d-bad]:MISSING")

    # CanonicalEvent branches: CREATED, SATISFIED, EVIDENCE_INVALIDATED, WAIVER_GRANTED
    obl = S.Obligation(
        obligation_id="o-1", objective_id="obj-1", revision=1, description="d",
        kind=S.ObligationKind.FUNCTIONAL, risk_tier=S.RiskTier.LOW, status=S.ObligationStatus.PENDING,
        depends_on=frozenset(), acceptance_contract_id="ac-1", satisfied_by=None,
    )
    actor = S.ActorIdentity("v1", S.ActorKind.VERIFIER, None)
    e1 = S.CanonicalEvent.create(
        "ev1", "c1", "ws-kv", 1, S.EventType.OBLIGATION_CREATED, 1, "o-1", actor,
        "", "cor", S.FrozenMap.from_items([("obligation", obl), ("obligation_id", "o-1")]),
        S.GENESIS_EVENT_HASH, "1", "6.0.1", S.UtcInstant(1),
    )
    e2 = S.CanonicalEvent.create(
        "ev2", "c2", "ws-kv", 2, S.EventType.OBLIGATION_SATISFIED, 1, "o-1", actor,
        "ev1", "cor", S.FrozenMap.from_items([("obligation_id", "o-1"), ("evidence_id", "e-ok"), ("assessment_id", "a-1")]),
        e1.event_hash, "1", "6.0.1", S.UtcInstant(2),
    )
    e3 = S.CanonicalEvent.create(
        "ev3", "c3", "ws-kv", 3, S.EventType.EVIDENCE_INVALIDATED, 1, "inv-1", actor,
        "ev2", "cor", S.FrozenMap.from_items([("invalidation_set", S.InvalidationSet(frozenset({"e-ok"}), frozenset({"o-1"}), frozenset()))]),
        e2.event_hash, "1", "6.0.1", S.UtcInstant(3),
    )
    e4_waiver = S.AcceptedRiskWaiver(
        waiver_id="w-1", obligation_id="o-1", waived_evidence_kinds=frozenset(),
        scoped_effects=frozenset(), policy_version="1", objective_revision=1, workspace_id="ws-kv",
        approver=S.ActorIdentity("ak", S.ActorKind.HUMAN, None), approval_set_id="as-1",
        rationale="r", issued_at=S.UtcInstant(4), expires_at=S.UtcInstant(999),
        signature=R.SignatureBlock("ed25519", "ak", "root", "c1", b"x" * 64),
    )
    e4 = S.CanonicalEvent.create(
        "ev4", "c4", "ws-kv", 4, S.EventType.WAIVER_GRANTED, 1, "w-1", actor,
        "ev3", "cor", S.FrozenMap.from_items([("waiver", e4_waiver), ("waiver_id", "w-1")]),
        e3.event_hash, "1", "6.0.1", S.UtcInstant(4),
    )
    assert derive_obligation_status_from_events(("not-an-ev", e1, e2), "o-other") == (None, None, "events[o-other]:MISSING")  # type: ignore[arg-type]
    assert derive_obligation_status_from_events((e1,), "o-1") == ("PENDING", None, "events[o-1@seq1]:PENDING")
    assert derive_obligation_status_from_events((e1, e2), "o-1") == ("SATISFIED", "e-ok", "events[o-1@seq2]:SATISFIED")
    assert derive_obligation_status_from_events((e1, e2, e3), "o-1") == ("INVALIDATED", None, "events[o-1@seq3]:INVALIDATED")
    assert derive_obligation_status_from_events((e1, e2, e3, e4), "o-1") == ("WAIVED", None, "events[o-1@seq4]:WAIVED")
    # Non-matching invalidation & waiver leave SATISFIED untouched
    e3_other = S.CanonicalEvent.create(
        "ev3o", "c3o", "ws-kv", 3, S.EventType.EVIDENCE_INVALIDATED, 1, "inv-o", actor,
        "ev2", "cor", S.FrozenMap.from_items([("invalidation_set", S.InvalidationSet(frozenset(), frozenset({"o-other"}), frozenset()))]),
        e2.event_hash, "1", "6.0.1", S.UtcInstant(3),
    )
    assert derive_obligation_status_from_events((e1, e2, e3_other), "o-1")[0] == "SATISFIED"
    e4_other = S.CanonicalEvent.create(
        "ev4o", "c4o", "ws-kv", 4, S.EventType.WAIVER_GRANTED, 1, "w-o", actor,
        "ev2", "cor", S.FrozenMap.from_items([("waiver", dataclasses.replace(e4_waiver, obligation_id="o-other")), ("waiver_id", "w-o")]),
        e2.event_hash, "1", "6.0.1", S.UtcInstant(4),
    )
    assert derive_obligation_status_from_events((e1, e2, e4_other), "o-1")[0] == "SATISFIED"

    # derive_canonical_closure branches
    st_ev_ok = dataclasses.replace(st, evidence=S.FrozenMap.from_items([("e-ok", SimpleNamespace(verdict="SATISFIED"))]))
    st_ev_bad = dataclasses.replace(st, evidence=S.FrozenMap.from_items([("e-ok", SimpleNamespace(verdict="MISSING"))]))
    assert derive_canonical_closure(state=st_ev_ok, events=(e1, e2), evidence_id="e-ok", obligation_id=None) == ("CLOSED", "state.evidence[e-ok]")
    assert derive_canonical_closure(state=st_ev_ok, events=(e1, e2), evidence_id="e-ok", obligation_id="o-1") == ("CLOSED", "state.evidence[e-ok]+events[o-1@seq2]:SATISFIED")
    assert derive_canonical_closure(state=st_ev_ok, events=(e1,), evidence_id="e-ok", obligation_id="o-1") == (None, "events[o-1]:PENDING")
    assert derive_canonical_closure(state=st_ev_ok, events=(e1, e2), evidence_id="e-ok", obligation_id="") == (None, "events.obligations:INVALID_ID")
    assert derive_canonical_closure(state=st_ev_ok, events=None, evidence_id="e-ok", obligation_id="o-1") == (None, "events:MISSING")
    assert derive_canonical_closure(state=st_ev_bad, events=(e1, e2), evidence_id="e-ok", obligation_id="o-1") == (None, "state.evidence[e-ok]:MISSING")
    assert derive_canonical_closure(state=st, events=(e1, e2), evidence_id="e-ok", obligation_id="o-1") == (None, "state.evidence[e-ok]:MISSING")
    assert derive_canonical_closure(state=st, events=(e1, e2), evidence_id="", obligation_id="o-1") == (None, "NONE")

    # derive_release_verdict & derive_release_bindings branches
    assert derive_release_verdict(st, "") == ("DENIED", "MISSING")
    assert derive_release_verdict(st, "r-missing") == ("DENIED", "MISSING")
    assert derive_release_verdict(dataclasses.replace(st, release_evaluations=S.FrozenMap.from_items([("r1", SimpleNamespace(verdict="READY"))])), "r1") == ("ALLOW", "READY")
    assert derive_release_verdict(dataclasses.replace(st, release_evaluations=S.FrozenMap.from_items([("r1", SimpleNamespace(verdict="BLOCKED"))])), "r1") == ("DENIED", "BLOCKED")
    assert derive_release_verdict(dataclasses.replace(st, release_evaluations=S.FrozenMap.from_items([("r1", SimpleNamespace(verdict="NOT_EVALUABLE"))])), "r1") == ("DENIED", "NOT_EVALUABLE")
    assert derive_release_verdict(dataclasses.replace(st, release_evaluations=S.FrozenMap.from_items([("r1", SimpleNamespace(verdict="WEIRD"))])), "r1") == ("DENIED", "UNKNOWN:WEIRD")

    ts = S.TargetSnapshot(
        snapshot_id="snap-1", workspace_id="ws-kv",
        repository_identity_digest=S.Digest(_H_A), workspace_state_digest=S.Digest(_H_A),
        dependency_lock_digest=S.Digest(_H_A), generated_state_digest=None,
        untracked_manifest_digest=S.Digest(_H_A), environment_digest=S.Digest(_H_A),
        toolchain_digest=S.Digest(_H_A), external_state_reference_digests=(),
        dependency_digests=S.FrozenMap(()), target_policy_version="1", created_at=S.UtcInstant(0),
    )
    ts_b = dataclasses.replace(ts, snapshot_id="snap-2")
    asnap = SimpleNamespace(target_snapshot_digest=S.Digest(_H_B))
    rel = SimpleNamespace(release_policy_version="2", acceptance_snapshot_id="as-1", engineering_snapshot=ts)
    st_rel = dataclasses.replace(
        st, policy_version="2", target_snapshot=ts,
        acceptance_snapshots=S.FrozenMap.from_items([("as-1", asnap)]),
        releases=S.FrozenMap.from_items([("r1", rel)]),
    )
    got_rb = derive_release_bindings(st_rel, "r1")
    assert got_rb["expected_policy_version"] == "2"
    assert got_rb["release_policy_version"] == "2"
    assert got_rb["release_target_snapshot"] == _H_B
    assert got_rb["expected_target_snapshot"] == S.target_snapshot_digest(ts)
    # Fallback to engineering_snapshot.snapshot_id when no acceptance snapshot
    rel_fb = SimpleNamespace(release_policy_version="2", acceptance_snapshot_id=None, engineering_snapshot=ts_b)
    st_fb = dataclasses.replace(st, policy_version="2", target_snapshot=ts, releases=S.FrozenMap.from_items([("r1", rel_fb)]))
    assert derive_release_bindings(st_fb, "r1") == {
        "expected_policy_version": "2",
        "release_policy_version": "2",
        "expected_target_snapshot": "snap-1",
        "release_target_snapshot": "snap-2",
    }
    # Non-str policy_version omitted
    st_np = dataclasses.replace(st_fb, policy_version=2)  # type: ignore[arg-type]
    assert "expected_policy_version" not in derive_release_bindings(st_np, "r1")
    assert derive_release_bindings(st_rel, "missing") == {}
    assert derive_release_bindings(st_rel, "") == {}

    # Kill remaining 11 kernel_view mutants
    # M0026 (empty delta_digest)
    d_empty = S.VerifiedWorkspaceDelta(
        delta_id="d-empty", source_snapshot_id="s0", source_workspace_digest=S.Digest(_H_A),
        target_snapshot_digest=S.Digest(_H_A), expected_post_workspace_digest=S.Digest(_H_A),
        mutations=(), verification_evidence_id="ev-1", verifier_identity="v1",
        verifier_attestation_digest=S.Digest(_H_A), delta_digest=S.Digest("   "),
    )
    assert derive_kernel_receipt(
        execution_outcome=None,
        state=dataclasses.replace(st, verified_deltas=S.FrozenMap.from_items([("d-empty", d_empty)])),
        delta_id="d-empty",
    ) == (False, None, True, "state.verified_deltas[d-empty]:MISSING")

    # M0130 (SATISFIED status with mismatched evidence_id)
    e2_wrong = S.CanonicalEvent.create(
        "ev2w", "c2w", "ws-kv", 2, S.EventType.OBLIGATION_SATISFIED, 1, "o-1", actor,
        "ev1", "cor", S.FrozenMap.from_items([("obligation_id", "o-1"), ("evidence_id", "e-other"), ("assessment_id", "a-1")]),
        e1.event_hash, "1", "6.0.1", S.UtcInstant(2),
    )
    assert derive_canonical_closure(state=st_ev_ok, events=(e1, e2_wrong), evidence_id="e-ok", obligation_id="o-1") == (None, "events[o-1]:SATISFIED")

    # M0068/M0071/M0078 (non-matching ev_oid/aggregate_id, WAIVER_GRANTED with wrong type, non-obligation event)
    assert derive_obligation_status_from_events((e1,), "o-not-present") == (None, None, "events[o-not-present]:MISSING")
    assert derive_obligation_status_from_events((e1, e2, e4), "o-1")[0] == "WAIVED"
    e_bad_w = S.CanonicalEvent.create(
        "ev4b", "c4b", "ws-kv", 4, S.EventType.WAIVER_GRANTED, 1, "o-1", actor,
        "ev2", "cor", S.FrozenMap.from_items([("waiver", dataclasses.replace(e4_waiver, obligation_id="o-other")), ("waiver_id", "w-b")]),
        e2.event_hash, "1", "6.0.1", S.UtcInstant(4),
    )
    assert derive_obligation_status_from_events((e1, e2, e_bad_w), "o-1")[0] == "SATISFIED"
    e_other_oid = S.CanonicalEvent.create(
        "ev1o", "c1o", "ws-kv", 1, S.EventType.OBLIGATION_CREATED, 1, "o-diff", actor,
        "", "cor", S.FrozenMap.from_items([("obligation", dataclasses.replace(obl, obligation_id="o-diff")), ("obligation_id", "o-diff")]),
        S.GENESIS_EVENT_HASH, "1", "6.0.1", S.UtcInstant(1),
    )
    assert derive_obligation_status_from_events((e_other_oid,), "o-1") == (None, None, "events[o-1]:MISSING")

    # M0193/M0196/M0199/M0201/M0207/M0209 (derive_release_bindings edge cases)
    rel_miss_as = SimpleNamespace(release_policy_version="2", acceptance_snapshot_id="missing-as", engineering_snapshot=ts_b)
    assert derive_release_bindings(dataclasses.replace(st, policy_version="2", target_snapshot=ts, releases=S.FrozenMap.from_items([("r1", rel_miss_as)])), "r1")["release_target_snapshot"] == "snap-2"
    rel_none_dig = SimpleNamespace(release_policy_version="2", acceptance_snapshot_id="as-n", engineering_snapshot=ts_b)
    st_none_dig = dataclasses.replace(
        st, policy_version="2", target_snapshot=ts,
        acceptance_snapshots=S.FrozenMap.from_items([("as-n", SimpleNamespace(target_snapshot_digest=None))]),
        releases=S.FrozenMap.from_items([("r1", rel_none_dig)]),
    )
    assert derive_release_bindings(st_none_dig, "r1")["release_target_snapshot"] == "snap-2"
    ts_bad_id = SimpleNamespace(snapshot_id=123)
    rel_bad_id = SimpleNamespace(release_policy_version="2", acceptance_snapshot_id=None, engineering_snapshot=ts_bad_id)
    assert "release_target_snapshot" not in derive_release_bindings(
        dataclasses.replace(st, policy_version="2", target_snapshot=ts, releases=S.FrozenMap.from_items([("r1", rel_bad_id)])), "r1"
    )
    rel_ok_id = SimpleNamespace(release_policy_version="2", acceptance_snapshot_id=None, engineering_snapshot=ts_b)
    assert "expected_target_snapshot" not in derive_release_bindings(
        dataclasses.replace(st, policy_version="2", target_snapshot=ts_bad_id, releases=S.FrozenMap.from_items([("r1", rel_ok_id)])), "r1"
    )

    # Kill final 4 kernel_view mutants (M0068, M0071, M0078, M0193)
    e_agg_diff = S.CanonicalEvent.create(
        "ev1a", "c1a", "ws-kv", 1, S.EventType.OBLIGATION_CREATED, 1, "agg-other", actor,
        "", "cor", S.FrozenMap.from_items([("obligation", obl), ("obligation_id", "o-1")]),
        S.GENESIS_EVENT_HASH, "1", "6.0.1", S.UtcInstant(1),
    )
    assert derive_obligation_status_from_events((e_agg_diff,), "o-1") == ("PENDING", None, "events[o-1@seq1]:PENDING")
    e_unrelated = S.CanonicalEvent.create(
        "ev9u", "c9u", "ws-kv", 9, S.EventType.OBJECTIVE_CREATED, 1, "o-1", actor,
        "ev2", "cor", S.FrozenMap.from_items([("objective", S.CanonicalObjective("o-1", "ws-kv", ()))]),
        e2.event_hash, "1", "6.0.1", S.UtcInstant(9),
    )
    assert derive_obligation_status_from_events((e1, e2, e_unrelated), "o-1") == ("SATISFIED", "e-ok", "events[o-1@seq2]:SATISFIED")
    st_nonstr_as = dataclasses.replace(
        st, policy_version="2", target_snapshot=ts,
        acceptance_snapshots=S.FrozenMap.from_items([(123, asnap)]),  # type: ignore[list-item]
        releases=S.FrozenMap.from_items([("r1", SimpleNamespace(release_policy_version="2", acceptance_snapshot_id=123, engineering_snapshot=ts_b))]),
    )
    assert derive_release_bindings(st_nonstr_as, "r1")["release_target_snapshot"] == "snap-2"
