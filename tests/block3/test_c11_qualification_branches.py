"""Targeted unit tests closing C11 branch gaps in qualification modules (f10_validation, record_generator, trust_keys)."""
from __future__ import annotations

import json
import pathlib
import time

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

import sclass_semantics_v6_0_1 as S
from sclass.config.canonical import compute_sha256_json
from sclass.qualification.conformance_runner import (
    ADDITIONAL_PRODUCT_TESTS,
    FROZEN_ADAPTER_TESTS,
    ConformanceSuiteResult,
    ConformanceVerdict,
)
from sclass.qualification.f10_validation import (
    check_stale_evidence,
    detect_differential_disagreement,
    validate_resource_limits,
    verify_non_agent_approval_set,
)
from sclass.qualification.facts import FactsVerificationResult, FactsVerdict
from sclass.qualification.record_generator import (
    ORDERED_16_FIELDS,
    generate_qualification_record,
    is_valid_evidence_ref,
    verify_qualification_record,
)
from sclass.qualification.sandbox_runner import AdvisoryLicenseResult, SandboxInstallResult, SandboxVerdict
from sclass.qualification.trust_keys import (
    load_trusted_registry_keys,
    parse_detached_signature_block,
    verify_ed25519_with_runtime,
)


def _valid_limits() -> dict:
    return {
        "latency_soft_s": 5.0,
        "cpu_s": 10.0,
        "memory_bytes": 1024 * 1024,
        "tokens": 1000,
        "max_executions": 4,
        "hard_stop_s": 20.0,
    }


def test_f10_validation_resource_limits_diff_stale_and_approval_edges() -> None:
    """Cover type errors, ApprovalSet shapes, differential binding check, and stale evidence helpers."""
    base = _valid_limits()
    assert validate_resource_limits(dict(base, cpu_s=True)) == (False, ("INVALID_LIMIT_TYPE:cpu_s",))
    assert validate_resource_limits(dict(base, tokens=1.5)) == (False, ("INVALID_LIMIT_TYPE:tokens",))
    assert validate_resource_limits(dict(base, cpu_s="bad")) == (False, ("INVALID_LIMIT_TYPE:cpu_s",))

    ok_diff, msg_diff = detect_differential_disagreement({"a": 1}, {"a": 1}, {"b": 1}, {"b": 2})
    assert not ok_diff and "bindings" in msg_diff

    assert check_stale_evidence("", "abc") == (False, "MISSING_ADAPTER_DIGEST")
    assert check_stale_evidence("sha1", "sha1") == (True, "EVIDENCE_FRESH")

    ctx = {"valid_signature_ids": ["s1"], "principal_directory": {"h": "k"}, "at_epoch_ns": 100}
    kval = S.ApprovalKind.WAIVER.value
    assert verify_non_agent_approval_set({"requester_principal_id": "u", "kind": kval, "approvals": []}, ctx) == (False, "ApprovalSet has no ApprovalRecord entries")
    assert verify_non_agent_approval_set({"requester_principal_id": "u", "kind": kval, "approvals": ["bad"]}, ctx) == (False, "Malformed ApprovalRecord")
    assert verify_non_agent_approval_set({"requester_principal_id": "u", "kind": kval, "approvals": [{}]}, ctx) == (False, "Missing signature block in ApprovalRecord")
    assert "Malformed ApprovalSet" in verify_non_agent_approval_set({"requester_principal_id": "u", "kind": "BAD_KIND"}, ctx)[1]

    sig = S.SignatureBlock("ed25519", "k1", "root", "c1", b"\x02" * 64)
    rec = S.ApprovalRecord(
        approval_id="A1",
        kind=S.ApprovalKind.WAIVER,
        principal_id="human-1",
        principal_role="owner",
        workspace_id="ws",
        target_digest=S.Digest("sha256:" + "1" * 64),
        policy_version="1.0",
        scope_digest=S.Digest("sha256:" + "2" * 64),
        issued_at=S.UtcInstant(10),
        expires_at=S.UtcInstant(200),
        signature=sig,
    )
    aset_agent = S.ApprovalSet(
        set_id="S1",
        kind=S.ApprovalKind.WAIVER,
        workspace_id="ws",
        target_digest=S.Digest("sha256:" + "1" * 64),
        policy_version="1.0",
        scope_digest=S.Digest("sha256:" + "2" * 64),
        required_principals=1,
        approvals=(rec,),
        requester_principal_id="agent-1",
    )
    ok_ag, msg_ag = verify_non_agent_approval_set(aset_agent, ctx)
    assert not ok_ag and "Agent cannot act" in msg_ag


def test_record_generator_evidence_conformance_and_verify_branches() -> None:
    """Cover evidence ref variants, conformance failure modes, and verify_qualification_record error checks."""
    h64 = "a" * 64
    assert is_valid_evidence_ref({"runner_output_id": "run-1"}) is True
    assert is_valid_evidence_ref({"runner_output_id": "run-1", "sha256": "bad"}) is False
    assert is_valid_evidence_ref({}) is False

    ev_ref = {"file_path": "evidence/ev.txt", "sha256": h64}
    fields = {f: "val" for f in ORDERED_16_FIELDS if f not in ("qualification_status", "record_digest", "reviewer_reference", "known_failure_modes")}
    ev_refs = {k: ev_ref for k in fields}

    # Missing frozen keys / additional keys / FAIL frozen / FAIL additional
    def _mk_conf(frozen_res: dict, add_res: dict) -> ConformanceSuiteResult:
        return ConformanceSuiteResult(
            adapter_id="ad1",
            adapter_version="1.0",
            adapter_digest=h64,
            category="schema validators",
            verdict=ConformanceVerdict.QUALIFIED,
            frozen_results=frozen_res,
            additional_results=add_res,
            provenance_bindings=(),
            latency_breaches=(),
            failure_reasons=(),
            report_digest=h64,
        )

    conf_bad_frozen = _mk_conf({}, {k: {"result": "PASS"} for k in ADDITIONAL_PRODUCT_TESTS})
    conf_bad_add_keys = _mk_conf({k: {"result": "PASS"} for k in FROZEN_ADAPTER_TESTS}, {})
    conf_fail_frozen = _mk_conf(
        {k: {"result": "FAIL"} for k in FROZEN_ADAPTER_TESTS},
        {k: {"result": "PASS"} for k in ADDITIONAL_PRODUCT_TESTS},
    )
    conf_fail_add = _mk_conf(
        {k: {"result": "PASS"} for k in FROZEN_ADAPTER_TESTS},
        {k: {"result": "FAIL"} for k in ADDITIONAL_PRODUCT_TESTS},
    )
    from sclass.qualification.facts import verify_facts_row

    facts_ok = verify_facts_row(
        {
            "tool_id": "jsonschema",
            "source_url": "https://pypi.org/pypi/jsonschema/json",
            "retrieved_at": "2026-11-26",
            "repo": "python-jsonschema/jsonschema",
            "tag_or_commit": "v4.23.0@" + "b" * 40,
            "license_spdx": "MIT",
            "obligations": ["MIT licence attribution"],
            "publisher": "Julian Berman",
            "advisories": {"count": 0, "items": []},
            "archived": False,
            "first_release_date": "2013-02-01",
            "release_date": "2026-10-01",
            "version": "4.23.0",
            "lock_hashes": {"jsonschema==4.23.0": "c" * 64},
        },
        as_of="2026-11-26",
    )
    assert facts_ok.verdict == FactsVerdict.VERIFIED
    sbx_ok = SandboxInstallResult(SandboxVerdict.VERIFIED, True, "BUBBLEWRAP", (), "ev.txt", h64, "d" * 64, 1, 0)
    adv = AdvisoryLicenseResult(SandboxVerdict.UNVERIFIED, ("ADV_WARN",), (), {})

    for c_bad in (conf_bad_frozen, conf_bad_add_keys, conf_fail_frozen, conf_fail_add):
        rec_u = generate_qualification_record(
            tool_id="ad1",
            category="schema validators",
            as_of="2026-12-01",
            facts_result=facts_ok,
            sandbox_result=sbx_ok,
            advisory_result=adv,
            conformance_result=c_bad,
            field_values={"upstream_repository": "u/r"},
            field_evidence_refs={"upstream_repository": ev_ref},
        )
        assert rec_u["qualification_status"] == "UNVERIFIED"
        assert "ADV_WARN" in rec_u["_header"]["reasons"]

    # Complete all fields with PASS conformance reaches QUALIFIED branch
    conf_pass = _mk_conf(
        {k: {"result": "PASS"} for k in FROZEN_ADAPTER_TESTS},
        {k: {"result": "PASS"} for k in ADDITIONAL_PRODUCT_TESTS},
    )
    all_fields = dict(fields, reviewer_reference="rev-1", known_failure_modes="none")
    all_refs = dict(ev_refs, reviewer_reference=ev_ref, known_failure_modes=ev_ref)
    rec_q = generate_qualification_record(
        tool_id="ad1",
        category="schema validators",
        as_of="2026-12-01",
        facts_result=facts_ok,
        sandbox_result=sbx_ok,
        conformance_result=conf_pass,
        field_values=all_fields,
        field_evidence_refs=all_refs,
    )
    assert rec_q["qualification_status"] == "QUALIFIED"
    assert verify_qualification_record(rec_q)[0] is True

    rec_missing_fallback = generate_qualification_record(
        tool_id="ad1",
        category="schema validators",
        as_of="2026-12-01",
        facts_result=facts_ok,
        sandbox_result=sbx_ok,
        conformance_result=conf_pass,
        field_values={k: v for k, v in all_fields.items() if k != "fallback"},
        field_evidence_refs=all_refs,
    )
    assert "UNVERIFIED_FIELD:fallback" in rec_missing_fallback["_header"]["reasons"]

    assert verify_qualification_record("bad")[0] is False  # type: ignore[arg-type]

    def _resign(mut: dict) -> dict:
        no_dig = {k: v for k, v in mut.items() if k != "record_digest"}
        return dict(no_dig, record_digest=compute_sha256_json(no_dig))

    bad_dig = dict(rec_q, record_digest="0" * 64)
    assert "record_digest" in verify_qualification_record(bad_dig)[1]

    no_gen = dict(rec_q, _header=dict(rec_q["_header"], generator_sha256="bad"))
    assert "generator_sha256" in verify_qualification_record(_resign(no_gen))[1]

    bad_field = dict(rec_q, upstream_repository={"status": "VERIFIED", "evidence_ref": {}})
    assert "evidence_ref" in verify_qualification_record(_resign(bad_field))[1]

    for hdr_patch, err_sub in (
        ({"tool_id": "pr-agent"}, "pr-agent"),
        ({"t2_verdict": "UNVERIFIED"}, "T2"),
        ({"t3_transcript_sha256": "0" * 64}, "T3"),
        ({"t4_verdict": "UNVERIFIED"}, "T4"),
        ({"category": "unknown_cat"}, "F10 category"),
    ):
        patched = dict(rec_q, _header=dict(rec_q["_header"], **hdr_patch))
        ok_p, msg_p = verify_qualification_record(_resign(patched))
        assert not ok_p and err_sub in msg_p


def test_trust_keys_error_paths(tmp_path: pathlib.Path) -> None:
    """Cover load_trusted_registry_keys, parse_detached_signature_block, and verify_ed25519_with_runtime errors."""
    assert load_trusted_registry_keys(tmp_path / "missing.json") == ()

    bad_json = tmp_path / "bad.json"
    bad_json.write_text("{not-json", encoding="utf-8")
    assert load_trusted_registry_keys(bad_json) == ()

    bad_ver = tmp_path / "ver.json"
    bad_ver.write_text(json.dumps({"schema_version": "2.0", "trusted_keys": []}), encoding="utf-8")
    assert load_trusted_registry_keys(bad_ver) == ()

    bad_item = tmp_path / "item.json"
    bad_item.write_text(json.dumps({"schema_version": "1.0", "trusted_keys": ["str-item"]}), encoding="utf-8")
    assert load_trusted_registry_keys(bad_item) == ()

    bad_fields = tmp_path / "fields.json"
    bad_fields.write_text(
        json.dumps({"schema_version": "1.0", "trusted_keys": [{"key_id": "", "trust_root": "r", "principal_id": "p", "public_key_hex": "bad"}]}),
        encoding="utf-8",
    )
    assert load_trusted_registry_keys(bad_fields) == ()

    assert parse_detached_signature_block({"algorithm": "rsa"}) is None
    assert verify_ed25519_with_runtime("bad", b"msg") == (False, "INVALID_SIGNATURE_TYPES")  # type: ignore[arg-type]

    priv = Ed25519PrivateKey.generate()
    pub_hex = priv.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex()
    keys_file = tmp_path / "valid_keys.json"
    keys_file.write_text(
        json.dumps({
            "schema_version": "1.0",
            "trusted_keys": [
                {"key_id": "k1", "trust_root": "r1", "principal_id": "real-principal", "public_key_hex": pub_hex, "status": "ACTIVE"}
            ],
        }),
        encoding="utf-8",
    )
    sig = S.SignatureBlock("ed25519", "k1", "r1", "c1", priv.sign(b"hello"))
    assert verify_ed25519_with_runtime(sig, b"hello", principal_id="wrong-principal", trusted_keys_path=keys_file) == (
        False,
        "PRINCIPAL_KEY_MISMATCH",
    )
