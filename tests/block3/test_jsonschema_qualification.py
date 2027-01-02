"""W3 End-to-End Qualification of Real `jsonschema` Adapter (Protocol v1 + A1/A2/A3 + Mutants)."""
from __future__ import annotations
from tests.helpers.f10_approval_payload import build_approval_context_payload

import hashlib
import json
import pathlib
import sys

import pytest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))

from sclass.product.adapter_qualification_contract import (
    ADDITIONAL_PRODUCT_TESTS,
    FROZEN_ADAPTER_TESTS,
)
from sclass.product.gate import GateState
from sclass.product.registry import evaluate
from tests.helpers.qualification_helpers import (
    test_only_registry_authority,
    test_only_trusted_keys,
)
from sclass.qualification.adapter_registry import (
    has_qualified_adapter_for_must,
    load_qualified_adapters,
    register_qualified_adapter,
    write_empty_registry,
)
from sclass.qualification.adapters.jsonschema_adapter_v1 import (
    ADAPTER_CATEGORY,
    ADAPTER_ID,
    compute_jsonschema_adapter_digest,
    get_jsonschema_version,
    handle_request_text,
)
from sclass.qualification.adapters.jsonschema_reference import (
    INDEPENDENT_SECOND_REFERENCE_ID,
    JSONSCHEMA_A1_REFERENCE_FIXTURES,
    evaluate_jsonschema_independent_ref,
)
from sclass.qualification.conformance_runner import (
    ConformanceVerdict,
    run_conformance_suite,
)
from sclass.qualification.f10_validation import (
    detect_differential_disagreement,
)
from sclass.qualification.facts import FactsVerdict, verify_facts_row
from sclass.qualification.record_generator import (
    generate_qualification_record,
    verify_qualification_record,
)
from sclass.qualification.sandbox_runner import SandboxInstallResult, SandboxVerdict

ADAPTER_SCRIPT = REPO_ROOT / "src/sclass/qualification/adapters/jsonschema_adapter_v1.py"


def test_w3_real_jsonschema_adapter_passes_14_frozen_plus_a1_a2_a3_and_independent_ref() -> None:
    ver = get_jsonschema_version()
    dig = compute_jsonschema_adapter_digest()

    res = run_conformance_suite(
        command=[sys.executable, str(ADAPTER_SCRIPT)],
        adapter_id=ADAPTER_ID,
        adapter_version=ver,
        adapter_digest=dig,
        category=ADAPTER_CATEGORY,
        reference_fixtures=JSONSCHEMA_A1_REFERENCE_FIXTURES,
    )
    assert res.verdict == ConformanceVerdict.QUALIFIED, f"Conformance failures: {res.failure_reasons}"
    assert set(res.frozen_results.keys()) == FROZEN_ADAPTER_TESTS
    assert set(res.additional_results.keys()) == ADDITIONAL_PRODUCT_TESTS
    assert all(v["result"] == "PASS" for v in res.frozen_results.values())
    assert all(v["result"] == "PASS" for v in res.additional_results.values())

    # Verify independent second reference agrees with jsonschema_adapter_v1 on all A1 fixtures
    for fix in JSONSCHEMA_A1_REFERENCE_FIXTURES:
        req = {
            "protocol_version": "1.0",
            "request_id": f"indep-{fix.fixture_id}",
            "test_name": "A2_differential_result_detection",
            "adapter_id": ADAPTER_ID,
            "category": ADAPTER_CATEGORY,
            "input_digest": "a" * 64,
            "resource_limits": {
                "latency_soft_s": 5.0,
                "cpu_s": 5.0,
                "memory_bytes": 64 * 1024 * 1024,
                "tokens": 1000,
                "max_executions": 5,
                "hard_stop_s": 10.0,
            },
            "payload": dict(fix.payload),
        }
        adapter_resp = handle_request_text(json.dumps(req))
        indep_verdict, indep_out = evaluate_jsonschema_independent_ref(fix.payload)
        assert adapter_resp["verdict"] == indep_verdict == fix.expected_verdict
        shared_binding = {"fixture_id": fix.fixture_id, "input_digest": req["input_digest"]}
        ok_diff, msg_diff = detect_differential_disagreement(
            adapter_resp["canonical_output"],
            indep_out,
            shared_binding,
            shared_binding,
        )
        assert ok_diff is True, f"{fix.fixture_id}: {msg_diff}"


def test_w3_mutants_accept_all_and_stale_digest_caught_against_real_wrapper(tmp_path: pathlib.Path) -> None:
    ver = get_jsonschema_version()
    dig = compute_jsonschema_adapter_digest()

    # 1. Accept-all mutant wrapping the real jsonschema_adapter_v1
    accept_all_script = tmp_path / "mutant_accept_all.py"
    accept_all_script.write_text(
        f"""
import json, sys
sys.path.insert(0, {str(REPO_ROOT / "src")!r})
from sclass.qualification.adapters.jsonschema_adapter_v1 import handle_request_text

resp = handle_request_text(sys.stdin.read())
resp["verdict"] = "PASS"
resp["canonical_output"] = {{"valid": True, "error_count": 0}}
sys.stdout.write(json.dumps(resp) + "\\n")
""",
        encoding="utf-8",
    )
    m1 = run_conformance_suite(
        command=[sys.executable, str(accept_all_script)],
        adapter_id=ADAPTER_ID,
        adapter_version=ver,
        adapter_digest=dig,
        category=ADAPTER_CATEGORY,
        reference_fixtures=JSONSCHEMA_A1_REFERENCE_FIXTURES,
    )
    assert m1.verdict == ConformanceVerdict.UNQUALIFIED
    assert m1.additional_results["A1_reference_fixture_conformance"]["result"] == "FAIL"
    assert "ACCEPT_ALL_ON_EXPECTED_FAIL" in m1.additional_results["A1_reference_fixture_conformance"]["detail"]

    # 2. Stale-digest mutant: wrapper reports old/stale adapter digest + stale prior evidence digest
    stale_dig = ("e" if dig[0] != "e" else "f") + dig[1:]
    m2 = run_conformance_suite(
        command=[sys.executable, str(ADAPTER_SCRIPT)],
        adapter_id=ADAPTER_ID,
        adapter_version=ver,
        adapter_digest=dig,
        category=ADAPTER_CATEGORY,
        reference_fixtures=JSONSCHEMA_A1_REFERENCE_FIXTURES,
        prior_evidence_adapter_digest=stale_dig,
    )
    assert m2.verdict == ConformanceVerdict.UNQUALIFIED
    assert m2.additional_results["A3_stale_evidence_invalidation_after_adapter_change"]["result"] == "FAIL"

    # Also catch response adapter_digest mismatch inside identity_version_mismatch
    stale_wrapper = tmp_path / "mutant_stale_digest.py"
    stale_wrapper.write_text(
        f"""
import json, sys
sys.path.insert(0, {str(REPO_ROOT / "src")!r})
from sclass.qualification.adapters.jsonschema_adapter_v1 import handle_request_text

resp = handle_request_text(sys.stdin.read())
resp["adapter_digest"] = {stale_dig!r}
sys.stdout.write(json.dumps(resp) + "\\n")
""",
        encoding="utf-8",
    )
    m3 = run_conformance_suite(
        command=[sys.executable, str(stale_wrapper)],
        adapter_id=ADAPTER_ID,
        adapter_version=ver,
        adapter_digest=dig,
        category=ADAPTER_CATEGORY,
        reference_fixtures=JSONSCHEMA_A1_REFERENCE_FIXTURES,
    )
    assert m3.verdict == ConformanceVerdict.UNQUALIFIED
    assert m3.frozen_results["identity_version_mismatch"]["result"] == "FAIL"


def test_w3_end_to_end_temp_store_registration_with_labelled_test_approval_leaves_shipped_empty(
    tmp_path: pathlib.Path,
) -> None:
    # Run conformance on real wrapper
    ver = get_jsonschema_version()
    dig = compute_jsonschema_adapter_digest()
    conf = run_conformance_suite(
        command=[sys.executable, str(ADAPTER_SCRIPT)],
        adapter_id=ADAPTER_ID,
        adapter_version=ver,
        adapter_digest=dig,
        category=ADAPTER_CATEGORY,
        reference_fixtures=JSONSCHEMA_A1_REFERENCE_FIXTURES,
    )
    assert conf.verdict == ConformanceVerdict.QUALIFIED

    ev_file = tmp_path / "t3_transcript.txt"
    ev_file.write_text("[sclass-sandbox] BUBBLEWRAP verified jsonschema install\n", encoding="utf-8")
    t_sha = hashlib.sha256(ev_file.read_bytes()).hexdigest()

    facts = verify_facts_row(
        {
            "tool_id": "jsonschema",
            "source_url": "https://pypi.org/pypi/jsonschema/json",
            "retrieved_at": "2026-11-26",
            "repo": "python-jsonschema/jsonschema",
            "tag_or_commit": f"v{ver}@" + "a" * 40,
            "license_spdx": "MIT",
            "obligations": ["MIT licence attribution"],
            "publisher": "Julian Berman",
            "advisories": {"count": 0, "items": []},
            "archived": False,
            "first_release_date": "2013-02-01",
            "release_date": "2026-10-01",
            "version": ver,
            "lock_hashes": {f"jsonschema=={ver}": "1" * 64},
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
        transcript_sha256=t_sha,
        install_digest="2" * 64,
        installed_files_count=10,
        returncode=0,
    )
    ev_ref = {"file_path": str(ev_file), "sha256": t_sha}
    field_vals = {
        "upstream_repository": "python-jsonschema/jsonschema",
        "immutable_ref": f"v{ver}@" + "a" * 40,
        "license_obligations": {"spdx": "MIT", "class": "PERMISSIVE"},
        "dependency_summary": {"version": ver, "lock_hashes": {f"jsonschema=={ver}": "1" * 64}},
        "security_review": {"advisories": {"count": 0}, "security_boundary_failure": {"result": "PASS"}},
        "os_runtime_assumptions": "Linux / Python 3.13",
        "consumed_api": {"protocol": "adapter_protocol_v1", "adapter_id": ADAPTER_ID},
        "adapter_contract_version": "1.0",
        "replacement_candidate": "kernel-owned validator",
        "fallback": "kernel-owned validator",
    }
    rec = generate_qualification_record(
        tool_id=ADAPTER_ID,
        category=ADAPTER_CATEGORY,
        as_of="2026-11-26",
        facts_result=facts,
        sandbox_result=sbx,
        conformance_result=conf,
        field_values=field_vals,
        field_evidence_refs={k: ev_ref for k in field_vals},
    )
    assert rec["_header"]["t4_verdict"] == "QUALIFIED"
    assert rec["known_failure_modes"]["status"] == "VERIFIED"
    assert rec["reviewer_reference"] == "UNVERIFIED"
    assert rec["qualification_status"] == "UNVERIFIED"
    assert "PENDING_REVIEWER_REFERENCE" in rec["_header"]["reasons"]
    ok_rec, msg_rec = verify_qualification_record(rec)
    assert ok_rec, msg_rec

    # Register in an isolated TEMP store with a labelled TEST-ONLY ApprovalSet
    tmp_store = tmp_path / "temp_qualified_adapters.json"
    write_empty_registry(tmp_store)
    ctx = build_approval_context_payload(
        requester_principal_id="TEST-ONLY-requester",
        approver_principal_id="TEST-ONLY-human-approver",
        approver_role="human_owner",
        adapter_digest="sha256:" + dig,
    )
    with test_only_trusted_keys() as tk:
        reg_res = register_qualified_adapter(
            store_path=tmp_store,
            adapter_id=ADAPTER_ID,
            adapter_version=ver,
            adapter_digest=dig,
            category=ADAPTER_CATEGORY,
            qualification_record_ref="records/jsonschema.json",
            qualification_record=rec,
            approval_set=ctx["approval_set"],
            approval_context=ctx["approval_context"],
            **tk,
        )
        final_rec = reg_res["final_qualification_record"]
        assert final_rec["qualification_status"] == "QUALIFIED"
        assert final_rec["reviewer_reference"]["status"] == "VERIFIED"
        assert final_rec["reviewer_reference"]["value"]["approval_id"] == "APR-S2-1"
        assert final_rec["record_digest"] != rec["record_digest"]
        assert "PENDING_REVIEWER_REFERENCE" not in final_rec["_header"]["reasons"]
        ok_final, msg_final = verify_qualification_record(final_rec)
        assert ok_final, msg_final
        loaded = load_qualified_adapters(tmp_store, trusted_keys_path=tk["trusted_keys_path"])
        assert ADAPTER_ID in loaded
        assert loaded[ADAPTER_ID]["record_digest"] == final_rec["record_digest"]

        # Shipped default store MUST remain empty
        assert load_qualified_adapters() == {}
        out_default = evaluate("PD-F7-003", {"adapter_qualified": True}, authority=test_only_registry_authority())
        assert out_default.state == GateState.MISSING
        assert out_default.detail == "ENGINE_NOT_QUALIFIED"
        # Temp store still rejects wrong-category lookup (PD-F7-003 requires repo-intel, not schema validators)
        assert has_qualified_adapter_for_must(
            "PD-F7-003",
            adapter_ref={"adapter_id": ADAPTER_ID, "adapter_digest": dig, "category": ADAPTER_CATEGORY},
            store_path=tmp_store,
            trusted_keys_path=tk["trusted_keys_path"],
        ) == (False, "ENGINE_NOT_QUALIFIED")
