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
    assert ok_ag is False and msg_ag == "Agent cannot act as adapter registration authority"

    # Exhaustive f10_validation survivor killers: missing/exceeded limits, build_approval_context_payload fields, and exact verify errors
    from sclass.qualification.f10_validation import build_approval_context_payload

    ok_miss_lim, r_miss_lim = validate_resource_limits({"cpu_s": 1.0})
    assert ok_miss_lim is False and "MISSING_LIMIT:tokens" in r_miss_lim
    ok_ovr_lim, r_ovr_lim = validate_resource_limits(dict(base, tokens=999_999_999))
    assert ok_ovr_lim is False and "LIMIT_EXCEEDS_DEFAULT_WITHOUT_OVERRIDE:tokens" in r_ovr_lim

    p_prefixed = build_approval_context_payload(
        requester_principal_id="ci-bot",
        approver_principal_id="human-1",
        approver_role="owner",
        adapter_digest="sha256:" + "b" * 64,
        scope_digest="sha256:" + "d" * 64,
        set_id="set-custom",
    )
    p_bare = build_approval_context_payload(
        requester_principal_id="ci-bot",
        approver_principal_id="human-1",
        approver_role="owner",
        adapter_digest="bare-digest",
    )
    assert p_prefixed["approval_set"]["set_id"] == "set-custom"
    assert p_prefixed["approval_set"]["required_principals"] == 1
    assert p_prefixed["approval_set"]["target_digest"] == "sha256:" + "b" * 64
    assert p_prefixed["approval_set"]["scope_digest"] == "sha256:" + "d" * 64
    assert p_bare["approval_set"]["target_digest"] == "sha256:" + "a" * 64
    assert p_bare["approval_set"]["scope_digest"].startswith("sha256:")
    sig0 = p_bare["approval_set"]["approvals"][0]["signature"]
    assert sig0 == {
        "algorithm": "ed25519",
        "key_id": "key-human-1",
        "trust_root": "sclass-root",
        "canonicalization_version": "c1",
        "signature_hex": "ab" * 64,
    }

    assert verify_non_agent_approval_set({"requester_principal_id": "   ", "kind": kval, "approvals": []}, ctx) == (False, "Invalid requester_principal_id in approval_set")
    ok_mal, msg_mal = verify_non_agent_approval_set({"requester_principal_id": "u", "kind": "BAD_KIND"}, ctx)
    assert ok_mal is False and msg_mal == "Malformed ApprovalSet/ApprovalRecord: ValueError"

    rec_ag = S.ApprovalRecord("A2", S.ApprovalKind.WAIVER, "agent-2", "agent", "ws", S.Digest("sha256:" + "1" * 64), "1.0", S.Digest("sha256:" + "2" * 64), S.UtcInstant(10), S.UtcInstant(200), sig)
    aset_rec_ag = S.ApprovalSet("S2", S.ApprovalKind.WAIVER, "ws", S.Digest("sha256:" + "1" * 64), "1.0", S.Digest("sha256:" + "2" * 64), 1, (rec_ag,), "human-req")
    assert verify_non_agent_approval_set(aset_rec_ag, ctx) == (False, "Agent approval record rejected for adapter registration")
    assert verify_non_agent_approval_set(dict(p_bare["approval_set"], approvals=p_bare["approval_set"]["approvals"]), {"valid_signature_ids": "not-seq"}) == (False, "Invalid approval_context fields")
    ok_fail_val, msg_fail_val = verify_non_agent_approval_set(p_bare["approval_set"], {"valid_signature_ids": [], "principal_directory": {}, "at_epoch_ns": 100})
    assert ok_fail_val is False and msg_fail_val.startswith("ApprovalSet validation failed:")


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

    all_fields = dict(fields, reviewer_reference="rev-1", known_failure_modes="none")
    all_refs = dict(ev_refs, reviewer_reference=ev_ref, known_failure_modes=ev_ref)
    for c_bad in (conf_bad_frozen, conf_bad_add_keys, conf_fail_frozen, conf_fail_add):
        rec_u = generate_qualification_record(
            tool_id="ad1",
            category="schema validators",
            as_of="2026-12-01",
            facts_result=facts_ok,
            sandbox_result=sbx_ok,
            conformance_result=c_bad,
            field_values=all_fields,
            field_evidence_refs=all_refs,
        )
        assert rec_u["qualification_status"] == "UNVERIFIED"
        assert rec_u["_header"]["reasons"] == []

    # Complete all fields with PASS conformance reaches QUALIFIED branch
    conf_pass = _mk_conf(
        {k: {"result": "PASS"} for k in FROZEN_ADAPTER_TESTS},
        {k: {"result": "PASS"} for k in ADDITIONAL_PRODUCT_TESTS},
    )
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
    assert verify_qualification_record(rec_q) == (True, "OK")

    # Advisory warning alone also forces UNVERIFIED
    rec_adv = generate_qualification_record(
        tool_id="ad1",
        category="schema validators",
        as_of="2026-12-01",
        facts_result=facts_ok,
        sandbox_result=sbx_ok,
        advisory_result=adv,
        conformance_result=conf_pass,
        field_values={"upstream_repository": "u/r"},
        field_evidence_refs={"upstream_repository": ev_ref},
    )
    assert rec_adv["qualification_status"] == "UNVERIFIED"
    assert "ADV_WARN" in rec_adv["_header"]["reasons"]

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

    sbx_bad_sha = SandboxInstallResult(SandboxVerdict.VERIFIED, True, "BUBBLEWRAP", (), "", "0" * 64, "d" * 64, 1, 0)
    assert generate_qualification_record(
        tool_id="ad1",
        category="schema validators",
        as_of="2026-12-01",
        sandbox_result=sbx_bad_sha,
    )["qualification_status"] == "UNVERIFIED"

    ok_str, msg_str = verify_qualification_record("bad")  # type: ignore[arg-type]
    assert ok_str is False and msg_str == "Record is not a mapping"

    def _resign(mut: dict) -> dict:
        no_dig = {k: v for k, v in mut.items() if k != "record_digest"}
        return dict(no_dig, record_digest=compute_sha256_json(no_dig))

    bad_dig = dict(rec_q, record_digest="0" * 64)
    ok_d, msg_d = verify_qualification_record(bad_dig)
    assert ok_d is False and msg_d == "Invalid or placeholder record_digest"

    mismatch_dig = dict(rec_q, record_digest="f" * 64)
    ok_mm, msg_mm = verify_qualification_record(mismatch_dig)
    assert ok_mm is False and "record_digest mismatch:" in msg_mm and "!=" in msg_mm

    no_gen = dict(rec_q, _header=dict(rec_q["_header"], generator_sha256="bad"))
    ok_g, msg_g = verify_qualification_record(_resign(no_gen))
    assert ok_g is False and msg_g == "Missing or invalid _header.generator_sha256"

    bad_field = dict(rec_q, upstream_repository={"status": "VERIFIED", "evidence_ref": {}})
    ok_f, msg_f = verify_qualification_record(_resign(bad_field))
    assert ok_f is False and "Field upstream_repository is neither UNVERIFIED" in msg_f

    qual_with_unverified = dict(rec_q, fallback="UNVERIFIED")
    ok_qu, msg_qu = verify_qualification_record(_resign(qual_with_unverified))
    assert ok_qu is False and "QUALIFIED record cannot contain UNVERIFIED fields" in msg_qu and "fallback" in msg_qu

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
    priv2 = Ed25519PrivateKey.generate()
    pub_hex2 = priv2.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex()
    keys_file = tmp_path / "valid_keys.json"
    keys_file.write_text(
        json.dumps({
            "schema_version": "1.0",
            "trusted_keys": [
                {"key_id": "k1", "trust_root": "r1", "principal_id": "real-principal", "public_key_hex": pub_hex, "status": "ACTIVE"},
                {"key_id": "k2", "trust_root": "r1", "principal_id": "real-principal-2", "public_key_hex": pub_hex2, "status": "ACTIVE"},
            ],
        }),
        encoding="utf-8",
    )
    sig = S.SignatureBlock("ed25519", "k1", "r1", "c1", priv.sign(b"hello"))
    assert verify_ed25519_with_runtime(sig, b"hello", trusted_keys_path=keys_file) == (True, "VALID")
    assert verify_ed25519_with_runtime(sig, b"hello", principal_id="wrong-principal", trusted_keys_path=keys_file) == (
        False,
        "PRINCIPAL_KEY_MISMATCH",
    )

    # trust_keys L62: directory path passed as keys_path fails closed
    assert load_trusted_registry_keys(tmp_path) == ()

    # sandbox_runner helpers: validate_lock_file continuations/placeholders, verify_transcript_digest
    from sclass.qualification.sandbox_runner import (
        validate_lock_file,
        verify_transcript_digest,
    )

    assert validate_lock_file(tmp_path / "missing.lock").valid is False
    bad_utf8_lock = tmp_path / "bad_utf8.lock"
    bad_utf8_lock.write_bytes(b"\xff\xfe\xfa")
    assert validate_lock_file(bad_utf8_lock).reasons == ("LOCK_FILE_UNREADABLE",)
    empty_lock = tmp_path / "empty.lock"
    empty_lock.write_text("# comment only\n   \n", encoding="utf-8")
    assert validate_lock_file(empty_lock).reasons == ("EMPTY_LOCK_FILE",)

    bad_opts_lock = tmp_path / "bad_opts.lock"
    bad_opts_lock.write_text(
        "pkg-a==1.0.0 \\\n    --hash=sha256:" + "0" * 64 + "\n"
        "-e .\npkg-unpinned\n"
        "pkg-b==1.0.0 --bad-opt=1\n"
        "pkg-nohash==1.0.0\n"
        "trailing\\",
        encoding="utf-8",
    )
    res_l = validate_lock_file(bad_opts_lock)
    assert not res_l.valid and "INVALID_HASH_PLACEHOLDER" in res_l.reasons and "UNPINNED_REQUIREMENT" in res_l.reasons

    tr = tmp_path / "tr.txt"
    tr.write_bytes(b"hello-transcript")
    import hashlib as _hl
    tr_sha = _hl.sha256(b"hello-transcript").hexdigest()
    assert verify_transcript_digest(tr, "bad") is False
    assert verify_transcript_digest(tr, "0" * 64) is False
    assert verify_transcript_digest(tmp_path / "nope.txt", tr_sha) is False
    assert verify_transcript_digest(tr, tr_sha) is True

    # facts.py: parse_spdx_expression and verify_facts_row error/immutable_commit branches
    from sclass.qualification.facts import parse_spdx_expression, verify_facts_row

    assert parse_spdx_expression("") == ("UNKNOWN", ())
    assert parse_spdx_expression("()") == ("UNKNOWN", ())
    assert parse_spdx_expression("AND MIT") == ("UNKNOWN", ())
    assert parse_spdx_expression("MIT WITH GPL") == ("UNKNOWN", ())
    assert parse_spdx_expression("MIT AND") == ("UNKNOWN", ())
    assert parse_spdx_expression("MIT AND GPL-3.0-only") == ("STRONG_COPYLEFT", ("MIT", "GPL-3.0-only"))
    assert parse_spdx_expression("MIT OR LGPL-3.0-only") == ("PERMISSIVE", ("MIT", "LGPL-3.0-only"))
    assert verify_facts_row({"tag_or_commit": "tag@sha256:" + "f" * 64}, as_of="2026-12-01").immutable_commit == "sha256:" + "f" * 64
    assert verify_facts_row({"tag_or_commit": "no-hash"}, as_of="2026-12-01").immutable_commit is None

    # Close remaining 8 lines of facts.py: as_of=None, obligations invalid item, advisories bad count/items, future retrieved_at, bad first_release_date/release_date
    assert verify_facts_row({}, as_of=None).verdict == FactsVerdict.BLOCKED
    r_f_bad = verify_facts_row(
        {
            "tool_id": "t1",
            "source_url": "https://example.com",
            "retrieved_at": "2099-01-01",
            "repo": "o/r",
            "tag_or_commit": "v1",
            "license_spdx": "MIT",
            "obligations": [123],
            "publisher": "pub",
            "advisories": {"count": -1, "items": "not-list"},
            "archived": False,
            "first_release_date": "bad-date",
            "release_date": "bad-date",
            "version": "1.0.0",
            "lock_hashes": {"a==1.0": "b" * 64},
        },
        as_of="2026-12-01",
    )
    assert r_f_bad.verdict == FactsVerdict.BLOCKED
    assert "FUTURE_RETRIEVED_AT" in r_f_bad.reasons and "INVALID_ADVISORIES_SCHEMA" in r_f_bad.reasons

    assert verify_facts_row({}, freshness_days=0).verdict == FactsVerdict.BLOCKED
    assert verify_facts_row({}, as_of="not-a-date").verdict == FactsVerdict.BLOCKED
    assert verify_facts_row(
        {
            "tool_id": "t1",
            "isolated": "yes",
            "source_url": "   ",
            "obligations": "  ",
            "advisories": {"other": 1},
            "retrieved_at": "2026-13-45",
            "first_release_date": "9999-01-01",
            "release_date": "9999-01-01",
            "version": "not-semver",
        },
        as_of="2026-12-01",
    ).verdict == FactsVerdict.BLOCKED
    assert "ADVISORIES_PRESENT" in verify_facts_row(
        {
            "tool_id": "t1",
            "source_url": "https://example.com",
            "retrieved_at": "2026-11-30",
            "repo": "o/r",
            "tag_or_commit": "v1@" + "a" * 40,
            "license_spdx": "MIT",
            "obligations": "attr",
            "publisher": "pub",
            "advisories": {"count": 1, "items": ["CVE-1"]},
            "archived": False,
            "first_release_date": "2020-01-01",
            "release_date": "2026-10-01",
            "version": "1.0.0",
            "lock_hashes": {"a==1.0": "b" * 64},
        },
        as_of="2026-12-01",
    ).reasons

    # facts.py C3 survivor killers: SPDX catalogs, zero-digest commits, date/freshness boundaries, and L2 tier
    from sclass.qualification.facts import PERMISSIVE_SPDX_IDS, STRONG_COPYLEFT_SPDX_IDS, WEAK_COPYLEFT_SPDX_IDS

    for lic in sorted(PERMISSIVE_SPDX_IDS):
        assert parse_spdx_expression(lic) == ("PERMISSIVE", (lic,))
    for lic in sorted(WEAK_COPYLEFT_SPDX_IDS):
        assert parse_spdx_expression(lic) == ("WEAK_COPYLEFT", (lic,))
    for lic in sorted(STRONG_COPYLEFT_SPDX_IDS):
        assert parse_spdx_expression(lic) == ("STRONG_COPYLEFT", (lic,))

    assert verify_facts_row({"tag_or_commit": "v1@" + "0" * 40}, as_of="2026-12-01").immutable_commit is None
    assert verify_facts_row({"tag_or_commit": "v1@sha256:" + "0" * 64}, as_of="2026-12-01").immutable_commit is None
    assert verify_facts_row("not-mapping", as_of="2026-12-01").tool_id == "<invalid>"  # type: ignore[arg-type]
    assert verify_facts_row({"repo": "org/pkg"}, as_of="2026-12-01").tool_id == "org/pkg"

    r_fw = verify_facts_row({"tool_id": "x"}, as_of="2026-12-01", freshness_days=0)
    assert r_fw.reasons == ("INVALID_FRESHNESS_WINDOW",) and r_fw.tier_eligibility == "NONE" and r_fw.license_class == "UNKNOWN"
    r_bad_asof = verify_facts_row({"tool_id": "x"}, as_of="bad")
    assert r_bad_asof.reasons == ("INVALID_AS_OF_DATE",) and r_bad_asof.tier_eligibility == "NONE"

    base_fact = {
        "tool_id": "t1",
        "source_url": "https://example.com",
        "retrieved_at": "2026-11-30",
        "repo": "o/r",
        "tag_or_commit": "v1@" + "a" * 40,
        "license_spdx": "MIT",
        "obligations": ["attr"],
        "publisher": "pub",
        "advisories": {"gh": 0, "osv": 0, "items": []},
        "archived": False,
        "first_release_date": "2020-01-01",
        "release_date": "2026-10-01",
        "version": "1.0.0",
        "lock_hashes": {"a==1.0": "b" * 64},
    }
    r_l2 = verify_facts_row(base_fact, as_of="2026-12-01")
    assert r_l2.verdict == FactsVerdict.VERIFIED and r_l2.tier_eligibility == "L2"
    r_weak = verify_facts_row(dict(base_fact, license_spdx="LGPL-3.0-only"), as_of="2026-12-01")
    assert any("Weak-copyleft compliance review required" in o for o in r_weak.obligations)
    r_strong = verify_facts_row(dict(base_fact, license_spdx="GPL-3.0-only", isolated=True), as_of="2026-12-01")
    assert any("Isolated execution required" in o for o in r_strong.obligations)

    r_new_first = verify_facts_row(dict(base_fact, first_release_date="2026-01-01"), as_of="2026-12-01")
    assert r_new_first.tier_eligibility == "L1_ONLY"
    r_old_rel = verify_facts_row(dict(base_fact, release_date="2024-01-01"), as_of="2026-12-01")
    assert r_old_rel.tier_eligibility == "L1_ONLY"
    r_bad_locks = verify_facts_row(dict(base_fact, lock_hashes={"bad-pin": "0" * 64}, isolated="bad", archived="bad", obligations=[123]), as_of="2026-12-01")
    assert "INVALID_FIELD_TYPE:isolated" in r_bad_locks.reasons
    assert "INVALID_FIELD_TYPE:archived" in r_bad_locks.reasons
    assert "INVALID_FIELD_TYPE:obligations" in r_bad_locks.reasons
    assert verify_facts_row(dict(base_fact, advisories=[]), as_of="2026-12-01").verdict == FactsVerdict.BLOCKED  # type: ignore[arg-type]

    # adapter_registry validation branches (bad store JSON, bad fields, invalid category/status, pin mismatch)
    import pytest
    from sclass.qualification.adapter_registry import (
        is_adapter_qualified,
        load_qualified_adapters,
        register_qualified_adapter,
    )

    bad_store = tmp_path / "reg_bad.json"
    bad_store.write_text("{bad", encoding="utf-8")
    assert load_qualified_adapters(bad_store) == {}
    bad_store.write_text("[]", encoding="utf-8")
    assert load_qualified_adapters(bad_store) == {}
    bad_store.write_text(json.dumps({"schema_version": "2.0", "adapters": {}}), encoding="utf-8")
    assert load_qualified_adapters(bad_store) == {}

    adapters_payload = {
        "a1": "not-dict",
        "a2": {"adapter_id": "a2"},
        "mismatch": {"adapter_id": "other", "adapter_version": "1", "adapter_digest": "a" * 64, "category": "schema validators", "qualification_record_ref": "r", "record_digest": "b" * 64, "approval_set_digest": "c" * 64, "status": "QUALIFIED"},
        "badcat": {"adapter_id": "badcat", "adapter_version": "1", "adapter_digest": "a" * 64, "category": "bogus_cat", "qualification_record_ref": "r", "record_digest": "b" * 64, "approval_set_digest": "c" * 64, "status": "QUALIFIED"},
        "unqual": {"adapter_id": "unqual", "adapter_version": "1", "adapter_digest": "a" * 64, "category": "schema validators", "qualification_record_ref": "r", "record_digest": "b" * 64, "approval_set_digest": "c" * 64, "status": "UNVERIFIED"},
        "zdig": {"adapter_id": "zdig", "adapter_version": "1", "adapter_digest": "0" * 64, "category": "schema validators", "qualification_record_ref": "r", "record_digest": "b" * 64, "approval_set_digest": "c" * 64, "status": "QUALIFIED"},
    }
    reg_body = {"schema_version": "1.0", "adapters": adapters_payload}
    bad_store.write_text(json.dumps({**reg_body, "registry_digest": compute_sha256_json(reg_body)}), encoding="utf-8")
    assert load_qualified_adapters(bad_store) == {}

    assert is_adapter_qualified("missing", store_path=bad_store) is False
    for bad_kwargs, exc_t in (
        ({"adapter_id": ""}, ValueError),
        ({"adapter_version": ""}, ValueError),
        ({"category": "bogus_cat"}, ValueError),
        ({"signing_private_key": None}, PermissionError),
        ({"signer_key_id": "missing-k"}, PermissionError),
        ({"signer_principal_id": "other-principal"}, PermissionError),
    ):
        kw = {
            "store_path": tmp_path / "out_reg.json",
            "adapter_id": "ad1",
            "adapter_version": "1.0",
            "adapter_digest": "a" * 64,
            "category": "schema validators",
            "qualification_record_ref": "rec-1",
            "qualification_record": {},
            "approval_set": {},
            "approval_context": {},
            "signing_private_key": priv,
            "signer_key_id": "k1",
            "signer_trust_root": "r1",
            "signer_principal_id": "real-principal",
            "trusted_keys_path": keys_file,
        }
        kw.update(bad_kwargs)
        with pytest.raises(exc_t):
            register_qualified_adapter(**kw)


def test_trust_keys_c3_survivor_killers(tmp_path: pathlib.Path) -> None:
    """Kill remaining C3 survivors in sclass.qualification.trust_keys."""
    from sclass.qualification.trust_keys import verify_ed25519_with_runtime

    # Non-regular file (directory), bad schema_version, non-list trusted_keys -> ()
    assert load_trusted_registry_keys(tmp_path) == ()
    bad_ver = tmp_path / "bad_ver.json"
    bad_ver.write_text(json.dumps({"schema_version": "2.0", "trusted_keys": []}), encoding="utf-8")
    assert load_trusted_registry_keys(bad_ver) == ()
    empty_keys = tmp_path / "empty_keys.json"
    empty_keys.write_text(json.dumps({"schema_version": "1.0", "trusted_keys": []}), encoding="utf-8")
    assert load_trusted_registry_keys(empty_keys) == ()

    # Unknown/unpinned key exact reason string
    priv = Ed25519PrivateKey.generate()
    pub_hex = priv.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex()
    keys_file = tmp_path / "keys.json"
    keys_file.write_text(
        json.dumps({
            "schema_version": "1.0",
            "trusted_keys": [{
                "key_id": "k1",
                "trust_root": "r1",
                "principal_id": "p1",
                "public_key_hex": pub_hex,
                "status": "ACTIVE",
            }],
        }),
        encoding="utf-8",
    )
    blk = S.SignatureBlock("ed25519", "other-key", "r1", "c1", priv.sign(b"msg"))
    ok, reason = verify_ed25519_with_runtime(blk, b"msg", trusted_keys_path=keys_file)
    assert ok is False and reason == "UNKNOWN_OR_UNPINNED_KEY"

