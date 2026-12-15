"""WI-113 Record Generator + Qualified-Adapter Registry + S1 Integration tests."""
from __future__ import annotations

import pathlib
from typing import Any, Dict

import pytest

from sclass.product.gate import GateState
from sclass.product.lifecycle_p5 import evaluate_pd_ch2_036_adapter_qualification
from sclass.product.lifecycle_p7 import evaluate_pd_ch2_042_adapter_qualification
from sclass.product.oss_qualification_playbook import (
    OSS_QUALIFICATION_FIELDS,
    evaluate_pd_ch6_014_oss_qualification_record,
)
from sclass.product.registry import evaluate
from sclass.product.registry_table import REGISTRY_TABLE_ROWS
from sclass.qualification.adapter_registry import (
    has_qualified_adapter_for_must,
    is_adapter_qualified,
    load_qualified_adapters,
    register_qualified_adapter,
    write_empty_registry,
)
from tests.helpers.qualification_helpers import (
    test_only_registry_authority,
    test_only_trusted_keys,
    use_test_only_qualified_registry,
)
from sclass.qualification.f10_validation import build_approval_context_payload
from sclass.qualification.facts import FactsVerdict, verify_facts_row
from sclass.qualification.record_generator import (
    compute_record_generator_sha256,
    generate_qualification_record,
    verify_qualification_record,
)
from sclass.qualification.sandbox_runner import SandboxInstallResult, SandboxVerdict


def _sample_verified_facts() -> Any:
    return verify_facts_row(
        {
            "tool_id": "jsonschema",
            "source_url": "https://pypi.org/pypi/jsonschema/json",
            "retrieved_at": "2026-11-25",
            "repo": "python-jsonschema/jsonschema",
            "tag_or_commit": "v4.23.0@" + "a" * 40,
            "license_spdx": "MIT",
            "obligations": ["MIT copyright notice"],
            "publisher": "Julian Berman",
            "advisories": {"count": 0, "items": []},
            "archived": False,
            "first_release_date": "2013-02-01",
            "release_date": "2026-10-01",
            "version": "4.23.0",
            "lock_hashes": {"jsonschema==4.23.0": "1" * 64},
        },
        as_of="2026-11-25",
    )


def test_unverified_default_for_all_unevidenced_fields() -> None:
    facts = _sample_verified_facts()
    rec = generate_qualification_record(
        tool_id="jsonschema",
        category="schema validators",
        as_of="2026-11-25",
        facts_result=facts,
        # Pass claimed values WITHOUT evidence_ref -> generator MUST force UNVERIFIED
        field_values={
            "upstream_repository": "python-jsonschema/jsonschema",
            "security_review": "looks good",
        },
    )
    assert set(rec.keys()) - {"_header"} == OSS_QUALIFICATION_FIELDS
    assert rec["upstream_repository"] == "UNVERIFIED"
    assert rec["security_review"] == "UNVERIFIED"
    assert rec["qualification_status"] == "UNVERIFIED"
    assert rec["_header"]["generator_sha256"] == compute_record_generator_sha256()

    ok, msg = verify_qualification_record(rec)
    assert ok is True, msg

    # Tampering record_digest or field must fail verification
    tampered = dict(rec)
    tampered["fallback"] = "tampered-value"
    ok_t, _ = verify_qualification_record(tampered)
    assert ok_t is False

    # Passes PD-CH6-014 evaluator
    g14 = evaluate_pd_ch6_014_oss_qualification_record(rec, authority="QUALIFIED_EVALUATOR")
    assert g14.state == GateState.SATISFIED


def test_evidenced_fields_verified_when_backed_by_hash_or_runner_id(tmp_path: pathlib.Path) -> None:
    facts = _sample_verified_facts()
    ev_file = tmp_path / "facts.json"
    ev_file.write_text('{"ok": true}\n', encoding="utf-8")
    import hashlib

    f_sha = hashlib.sha256(ev_file.read_bytes()).hexdigest()

    rec = generate_qualification_record(
        tool_id="jsonschema",
        category="schema validators",
        as_of="2026-11-25",
        facts_result=facts,
        sandbox_result=SandboxInstallResult(
            verdict=SandboxVerdict.UNVERIFIED,
            install_succeeded=True,
            isolation_mode="UNISOLATED",
            reasons=("UNISOLATED_NO_BWRAP",),
            transcript_path=str(tmp_path / "t.log"),
            transcript_sha256="2" * 64,
            install_digest="3" * 64,
            installed_files_count=5,
            returncode=0,
        ),
        field_values={"upstream_repository": "python-jsonschema/jsonschema"},
        field_evidence_refs={"upstream_repository": {"file_path": str(ev_file), "sha256": f_sha}},
    )
    assert isinstance(rec["upstream_repository"], dict)
    assert rec["upstream_repository"]["status"] == "VERIFIED"
    assert isinstance(rec["install_digest"], dict)
    assert rec["install_digest"]["status"] == "VERIFIED"
    # Without T4 conformance, qualification_status CANNOT be QUALIFIED
    assert rec["qualification_status"] == "UNVERIFIED"


def test_tampered_or_missing_adapter_registry_yields_zero_qualified(tmp_path: pathlib.Path) -> None:
    missing_path = tmp_path / "nonexistent.json"
    assert load_qualified_adapters(missing_path) == {}

    tampered_path = tmp_path / "tampered.json"
    tampered_path.write_text(
        '{"schema_version":"1.0","adapters":{"fake":{"adapter_id":"fake","adapter_digest":"'
        + "a" * 64
        + '","category":"schema validators","status":"QUALIFIED","record_digest":"'
        + "b" * 64
        + '"}},"registry_digest":"'
        + "f" * 64
        + '"}\n',
        encoding="utf-8",
    )
    assert load_qualified_adapters(tampered_path) == {}


def test_agent_cannot_write_adapter_registry(tmp_path: pathlib.Path) -> None:
    store_path = tmp_path / "reg.json"
    agent_ctx = build_approval_context_payload(
        requester_principal_id="ci-bot",
        approver_principal_id="agent",
        approver_role="agent",
        adapter_digest="sha256:" + "a" * 64,
    )
    rec = generate_qualification_record(
        tool_id="x",
        category="schema validators",
        as_of="2026-11-25",
    )
    with test_only_trusted_keys() as tk:
        with pytest.raises(ValueError):
            register_qualified_adapter(
                store_path=store_path,
                adapter_id="x",
                adapter_version="1.0.0",
                adapter_digest="a" * 64,
                category="schema validators",
                qualification_record_ref="records/x.json",
                qualification_record=rec,
                approval_set=agent_ctx["approval_set"],
                approval_context=agent_ctx["approval_context"],
                **tk,
            )


def test_11_needs_engine_musts_missing_by_default_even_with_caller_boolean() -> None:
    test_auth = test_only_registry_authority()
    needs_engine_rows = [r for r in REGISTRY_TABLE_ROWS if r["needs_engine"]]
    assert len(needs_engine_rows) == 11
    for r in needs_engine_rows:
        out = evaluate(r["must_id"], {"adapter_qualified": True}, authority=test_auth)
        assert out.state == GateState.MISSING
        assert out.detail == "ENGINE_NOT_QUALIFIED"


def test_lifecycle_p5_p7_reject_unregistered_and_allow_test_only_registry() -> None:
    out5 = evaluate_pd_ch2_036_adapter_qualification("pytest-sclass", is_f10_qualified=True, authority="QUALIFIED_EVALUATOR")
    assert out5.state == GateState.MISSING
    assert out5.must_id == "PD-CH2-036"

    out7 = evaluate_pd_ch2_042_adapter_qualification("pytest-sclass", is_f10_qualified=True, authority="QUALIFIED_EVALUATOR")
    assert out7.state == GateState.MISSING
    assert out7.must_id == "PD-CH2-042"

    with use_test_only_qualified_registry():
        ok5 = evaluate_pd_ch2_036_adapter_qualification("pytest-sclass", is_f10_qualified=True, authority="QUALIFIED_EVALUATOR")
        assert ok5.state == GateState.SATISFIED
        ok7 = evaluate_pd_ch2_042_adapter_qualification("pytest-sclass", is_f10_qualified=True, authority="QUALIFIED_EVALUATOR")
        assert ok7.state == GateState.SATISFIED


def test_m1_verify_rejects_qualified_record_with_any_unverified_field(tmp_path: pathlib.Path) -> None:
    """M-1: Factory never emits QUALIFIED with UNVERIFIED fields; verify rejects forged QUALIFIED + UNVERIFIED."""
    from sclass.product.adapter_qualification_contract import (
        ADDITIONAL_PRODUCT_TESTS,
        FROZEN_ADAPTER_TESTS,
    )
    from sclass.qualification.conformance_runner import ConformanceSuiteResult, ConformanceVerdict
    from sclass.qualification.f10_validation import compute_sha256_json
    import hashlib

    ev_file = tmp_path / "ev.json"
    ev_file.write_text('{"ok": true}\n', encoding="utf-8")
    fsha = hashlib.sha256(ev_file.read_bytes()).hexdigest()
    facts = _sample_verified_facts()
    sbx = SandboxInstallResult(
        verdict=SandboxVerdict.VERIFIED,
        install_succeeded=True,
        isolation_mode="BUBBLEWRAP",
        reasons=(),
        transcript_path=str(ev_file),
        transcript_sha256=fsha,
        install_digest="2" * 64,
        installed_files_count=5,
        returncode=0,
    )
    conf = ConformanceSuiteResult(
        adapter_id="jsonschema",
        adapter_version="4.23.0",
        adapter_digest="3" * 64,
        category="schema validators",
        verdict=ConformanceVerdict.QUALIFIED,
        frozen_results={k: {"result": "PASS"} for k in FROZEN_ADAPTER_TESTS},
        additional_results={k: {"result": "PASS"} for k in ADDITIONAL_PRODUCT_TESTS},
        provenance_bindings=(),
        latency_breaches=(),
        failure_reasons=(),
        report_digest=fsha,
    )
    ev_ref = {"file_path": str(ev_file), "sha256": fsha}
    field_vals = {
        "upstream_repository": "python-jsonschema/jsonschema",
        "immutable_ref": "v4.23.0@" + "a" * 40,
        "license_obligations": {"spdx": "MIT"},
        "dependency_summary": {"version": "4.23.0"},
        "security_review": {"advisories": {"count": 0}},
        "os_runtime_assumptions": "Linux / Python 3.13",
        "consumed_api": {"protocol": "adapter_protocol_v1"},
        "adapter_contract_version": "1.0",
        "replacement_candidate": "kernel",
        "fallback": "kernel",
    }
    rec = generate_qualification_record(
        tool_id="jsonschema",
        category="schema validators",
        as_of="2026-11-26",
        facts_result=facts,
        sandbox_result=sbx,
        conformance_result=conf,
        field_values=field_vals,
        field_evidence_refs={k: ev_ref for k in field_vals},
    )
    assert rec["known_failure_modes"]["status"] == "VERIFIED"
    assert rec["reviewer_reference"] == "UNVERIFIED"
    assert rec["qualification_status"] == "UNVERIFIED"
    assert "PENDING_REVIEWER_REFERENCE" in rec["_header"]["reasons"]

    # Forge qualification_status="QUALIFIED" while reviewer_reference remains UNVERIFIED -> MUST fail verification
    forged = dict(rec)
    forged.pop("record_digest", None)
    forged["qualification_status"] = "QUALIFIED"
    forged["record_digest"] = compute_sha256_json(forged)
    ok_forged, msg_forged = verify_qualification_record(forged)
    assert ok_forged is False
    assert "UNVERIFIED" in msg_forged and "reviewer_reference" in msg_forged


def test_w4_identity_bound_adapter_ref_required_and_unspecified_blocked(tmp_path: pathlib.Path) -> None:
    """W4: Missing/mismatched adapter_ref and UNSPECIFIED_IN_MASTER category fail closed."""
    from sclass.product.adapter_qualification_contract import (
        ADDITIONAL_PRODUCT_TESTS,
        FROZEN_ADAPTER_TESTS,
    )
    from sclass.qualification.conformance_runner import ConformanceSuiteResult, ConformanceVerdict
    from sclass.qualification.f10_validation import ApprovalSet  # type: ignore  # imported cleanly below if needed
    import hashlib

    ev_file = tmp_path / "ev.json"
    ev_file.write_text('{"ok": true}\n', encoding="utf-8")
    fsha = hashlib.sha256(ev_file.read_bytes()).hexdigest()
    store = tmp_path / "qualified_adapters.json"
    write_empty_registry(store)

    facts = verify_facts_row(
        {
            "tool_id": "ripgrep",
            "source_url": "https://api.github.com/repos/BurntSushi/ripgrep/releases",
            "retrieved_at": "2026-11-26",
            "repo": "BurntSushi/ripgrep",
            "tag_or_commit": "14.1.1@" + "a" * 40,
            "license_spdx": "MIT OR Unlicense",
            "obligations": ["MIT notice"],
            "publisher": "Andrew Gallant",
            "advisories": {"count": 0, "items": []},
            "archived": False,
            "first_release_date": "2016-09-23",
            "release_date": "2026-10-01",
            "version": "14.1.1",
            "lock_hashes": {"ripgrep==14.1.1": "1" * 64},
        },
        as_of="2026-11-26",
    )
    assert facts.verdict == FactsVerdict.VERIFIED
    sbx = SandboxInstallResult(
        verdict=SandboxVerdict.VERIFIED,
        install_succeeded=True,
        isolation_mode="BUBBLEWRAP",
        reasons=(),
        transcript_path=str(ev_file),
        transcript_sha256=fsha,
        install_digest="2" * 64,
        installed_files_count=1,
        returncode=0,
    )
    adapter_dig = "3" * 64
    conf = ConformanceSuiteResult(
        adapter_id="ripgrep",
        adapter_version="14.1.1",
        adapter_digest=adapter_dig,
        category="repository-intelligence / symbol resolution",
        verdict=ConformanceVerdict.QUALIFIED,
        frozen_results={k: {"result": "PASS"} for k in FROZEN_ADAPTER_TESTS},
        additional_results={k: {"result": "PASS"} for k in ADDITIONAL_PRODUCT_TESTS},
        provenance_bindings=(),
        latency_breaches=(),
        failure_reasons=(),
        report_digest=fsha,
    )
    ev_ref = {"file_path": str(ev_file), "sha256": fsha}
    field_vals = {
        "upstream_repository": "BurntSushi/ripgrep",
        "immutable_ref": "14.1.1@" + "a" * 40,
        "license_obligations": {"spdx": "MIT OR Unlicense"},
        "dependency_summary": {"version": "14.1.1"},
        "security_review": {"advisories": {"count": 0}},
        "os_runtime_assumptions": "Linux / Python 3.13",
        "consumed_api": {"protocol": "adapter_protocol_v1"},
        "adapter_contract_version": "1.0",
        "replacement_candidate": "kernel",
        "fallback": "kernel",
    }
    rec = generate_qualification_record(
        tool_id="ripgrep",
        category="repository-intelligence / symbol resolution",
        as_of="2026-11-26",
        facts_result=facts,
        sandbox_result=sbx,
        conformance_result=conf,
        field_values=field_vals,
        field_evidence_refs={k: ev_ref for k in field_vals},
    )
    assert rec["qualification_status"] == "UNVERIFIED"
    assert "PENDING_REVIEWER_REFERENCE" in rec["_header"]["reasons"]
    ctx = build_approval_context_payload(
        requester_principal_id="human-req",
        approver_principal_id="human-owner",
        approver_role="human_owner",
        adapter_digest="sha256:" + adapter_dig,
    )
    with test_only_trusted_keys() as tk:
        reg_out = register_qualified_adapter(
            store_path=store,
            adapter_id="ripgrep",
            adapter_version="14.1.1",
            adapter_digest=adapter_dig,
            category="repository-intelligence / symbol resolution",
            qualification_record_ref="records/ripgrep.json",
            qualification_record=rec,
            approval_set=ctx["approval_set"],
            approval_context=ctx["approval_context"],
            **tk,
        )
        assert reg_out["final_qualification_record"]["qualification_status"] == "QUALIFIED"
        assert reg_out["final_qualification_record"]["reviewer_reference"]["status"] == "VERIFIED"

        # 1. Missing adapter_ref -> ENGINE_NOT_QUALIFIED (no category-only fallback)
        assert has_qualified_adapter_for_must("PD-F7-003", adapter_ref=None, store_path=store, trusted_keys_path=tk["trusted_keys_path"]) == (False, "ENGINE_NOT_QUALIFIED")
        # 2. Wrong digest -> ENGINE_NOT_QUALIFIED
        assert has_qualified_adapter_for_must(
            "PD-F7-003",
            adapter_ref={"adapter_id": "ripgrep", "adapter_digest": "4" * 64, "category": "repository-intelligence / symbol resolution"},
            store_path=store,
            trusted_keys_path=tk["trusted_keys_path"],
        ) == (False, "ENGINE_NOT_QUALIFIED")
        # 3. Wrong category -> ENGINE_NOT_QUALIFIED
        assert has_qualified_adapter_for_must(
            "PD-F7-003",
            adapter_ref={"adapter_id": "ripgrep", "adapter_digest": adapter_dig, "category": "schema validators"},
            store_path=store,
            trusted_keys_path=tk["trusted_keys_path"],
        ) == (False, "ENGINE_NOT_QUALIFIED")
        # 4. Extension category -> ENGINE_NOT_QUALIFIED
        assert has_qualified_adapter_for_must(
            "PD-F7-003",
            adapter_ref={"adapter_id": "ripgrep", "adapter_digest": adapter_dig, "category": "security/supply-chain"},
            store_path=store,
            trusted_keys_path=tk["trusted_keys_path"],
        ) == (False, "ENGINE_NOT_QUALIFIED")
        # 5. Non-derivable category (UNSPECIFIED_IN_MASTER) -> real entry MUST NOT qualify
        assert has_qualified_adapter_for_must(
            "PD-CH2-006",
            adapter_ref={"adapter_id": "ripgrep", "adapter_digest": adapter_dig, "category": "repository-intelligence / symbol resolution"},
            store_path=store,
            trusted_keys_path=tk["trusted_keys_path"],
        ) == (False, "ENGINE_NOT_QUALIFIED")
        # 6. Exact matching adapter_ref for matching F10 category -> QUALIFIED
        assert has_qualified_adapter_for_must(
            "PD-F7-003",
            adapter_ref={"adapter_id": "ripgrep", "adapter_digest": adapter_dig, "category": "repository-intelligence / symbol resolution"},
            store_path=store,
            trusted_keys_path=tk["trusted_keys_path"],
        ) == (True, "QUALIFIED")
        assert has_qualified_adapter_for_must(
            "PD-CH9-007",
            adapter_ref={"adapter_id": "ripgrep", "adapter_digest": adapter_dig, "category": "repository-intelligence / symbol resolution"},
            store_path=store,
            trusted_keys_path=tk["trusted_keys_path"],
        ) == (False, "ENGINE_NOT_QUALIFIED")

        # 7. is_adapter_qualified mismatch branches + bad registry_digest type + DROPPED/invalid registration errors
        assert is_adapter_qualified("ripgrep", adapter_digest="4" * 64, store_path=store) is False
        assert is_adapter_qualified("ripgrep", category="schema validators", store_path=store) is False
        bad_reg = tmp_path / "bad_digest_type.json"
        bad_reg.write_text('{"schema_version": "1.0", "adapters": {}, "registry_digest": 123}', encoding="utf-8")
        assert load_qualified_adapters(bad_reg) == {}

        with pytest.raises(ValueError, match="Invalid qualification record"):
            register_qualified_adapter(
                store_path=store,
                adapter_id="bad-rec",
                adapter_version="1.0.0",
                adapter_digest=adapter_dig,
                category="schema validators",
                qualification_record_ref="records/bad.json",
                qualification_record={"broken": True},
                approval_set=ctx["approval_set"],
                approval_context=ctx["approval_context"],
                **tk,
            )

        dropped_rec = generate_qualification_record(
            tool_id="ripgrep",
            category="repository-intelligence / symbol resolution",
            as_of="2026-11-26",
            facts_result=facts,
            sandbox_result=sbx,
            conformance_result=conf,
            field_values=field_vals,
            field_evidence_refs={k: ev_ref for k in field_vals},
            dropped=True,
        )
        with pytest.raises(ValueError, match="DROPPED"):
            register_qualified_adapter(
                store_path=store,
                adapter_id="ripgrep-dropped",
                adapter_version="1.4.1",
                adapter_digest=adapter_dig,
                category="repository-intelligence / symbol resolution",
                qualification_record_ref="records/dropped.json",
                qualification_record=dropped_rec,
                approval_set=ctx["approval_set"],
                approval_context=ctx["approval_context"],
                **tk,
            )

        # 8. Exact serialization checks for write_empty_registry & register_qualified_adapter (parents mkdir, sort_keys, indent=2, newline)
        import json
        from sclass.config.canonical import compute_sha256_json
        nested_store = tmp_path / "deep" / "sub" / "qualified.json"
        ew_out = write_empty_registry(nested_store)
        raw_ew = nested_store.read_text(encoding="utf-8")
        assert json.loads(raw_ew) == {"schema_version": "1.0", "adapters": {}, "registry_digest": ew_out}
        assert raw_ew.endswith("\n") and '\n  "adapters": {}' in raw_ew

        # Missing file / non-dict adapters with valid digest -> {}
        assert load_qualified_adapters(tmp_path / "missing_reg_file.json") == {}
        bad_adap_list = {"schema_version": "1.0", "adapters": []}
        bad_adap_path = tmp_path / "bad_adap_list.json"
        bad_adap_path.write_text(json.dumps({**bad_adap_list, "registry_digest": compute_sha256_json(bad_adap_list)}), encoding="utf-8")
        assert load_qualified_adapters(bad_adap_path) == {}

        # Invalid arguments & reviewer_reference exact metadata + unpromoteable UNVERIFIED record (L268)
        rev = reg_out["final_qualification_record"]["reviewer_reference"]
        assert rev["value"]["principal_id"] == "human-owner" and rev["value"]["principal_role"] == "human_owner"
        assert rev["value"]["set_id"] == ctx["approval_set"]["set_id"]
        assert rev["evidence_ref"]["runner_output_id"].startswith("approval_record:")
        assert rev["evidence_ref"]["sha256"] == reg_out["adapters"]["ripgrep"]["approval_set_digest"]

        # Unhashable / invalid types in has_qualified_adapter_for_must & invalid inputs in register_qualified_adapter
        assert has_qualified_adapter_for_must("PD-F7-003", adapter_ref={"adapter_id": ["bad"], "adapter_digest": adapter_dig, "category": "repository-intelligence / symbol resolution"}, store_path=store, trusted_keys_path=tk["trusted_keys_path"]) == (False, "ENGINE_NOT_QUALIFIED")
        assert has_qualified_adapter_for_must("PD-F7-003", adapter_ref={"adapter_id": "ripgrep", "adapter_digest": 123, "category": "repository-intelligence / symbol resolution"}, store_path=store, trusted_keys_path=tk["trusted_keys_path"]) == (False, "ENGINE_NOT_QUALIFIED")

        for bad_kw, exc_t, pat in (
            ({"adapter_id": 123}, ValueError, "adapter_id"),
            ({"adapter_version": "   "}, ValueError, "adapter_version"),
            ({"category": "security/supply-chain"}, ValueError, "normative F10 category"),
        ):
            kw = dict(store_path=tmp_path / "err_reg.json", adapter_id="adx", adapter_version="1.0", adapter_digest=adapter_dig, category="schema validators", qualification_record_ref="r.json", qualification_record=rec, approval_set=ctx["approval_set"], approval_context=ctx["approval_context"], **tk)
            kw.update(bad_kw)
            with pytest.raises(exc_t, match=pat):
                register_qualified_adapter(**kw)  # type: ignore[arg-type]

        # Record with UNRUN T2/T3/T4 passes initial verify_qualification_record as UNVERIFIED, then fails L268 promotion!
        unrun_rec = generate_qualification_record(tool_id="adx", category="schema validators", as_of="2026-11-26")
        with pytest.raises(ValueError, match="Cannot promote qualification record to QUALIFIED"):
            register_qualified_adapter(
                store_path=tmp_path / "p_fail.json",
                adapter_id="adx",
                adapter_version="1.0",
                adapter_digest=adapter_dig,
                category="schema validators",
                qualification_record_ref="r.json",
                qualification_record=unrun_rec,
                approval_set=ctx["approval_set"],
                approval_context=ctx["approval_context"],
                **tk,
            )
