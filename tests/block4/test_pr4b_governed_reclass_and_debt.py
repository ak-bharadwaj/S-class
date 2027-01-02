"""PR 4b tests: T2 reclassification (11 Y), ANY_DECLARED/EXTENSION, TD-15, TD-20, client ReleaseVerdict, TD-2, TD-9."""
from __future__ import annotations

import csv
import json
import pathlib
import sys
import time
import uuid

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
for _p in (REPO_ROOT, REPO_ROOT / "src", REPO_ROOT / "10-CONFORMANCE", REPO_ROOT / "20-RUNTIME"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import sclass.cli
import sclass.product as product_pkg
import sclass_semantics_v6_0_1 as S
from sclass.client import SClassClient, StateBindingRefusalError
from sclass.product.adapter_qualification_contract import DECLARED_ADAPTER_CATEGORIES
from sclass.product.gate import GateState
from sclass.product.registry import (
    REGISTRY_AUTHORITY_DOMAIN,
    REGISTRY_AUTHORITY_SCOPE,
    ProductReleaseVerdict,
    RegistryAuthority,
    RegistryAuthorityAttestation,
    evaluate,
    list_musts,
    to_kernel_release_verdict,
)
from sclass.product.registry_table import REGISTRY_TABLE_ROWS
from sclass.qualification.adapter_registry import (
    has_qualified_adapter_for_must,
    load_qualified_adapters,
    register_qualified_adapter,
    write_empty_registry,
)
from sclass.qualification.f10_validation import compute_sha256_json
from tests.helpers.f10_approval_payload import build_approval_context_payload
from sclass.qualification.trust_keys import load_trusted_registry_keys
from sclass_runtime_v6_0_1 import SClassControlPlane, SignatureBlock, signature_preimage
from tests.helpers.qualification_helpers import (
    TEST_ONLY_KEY_ID,
    TEST_ONLY_PRINCIPAL_ID,
    TEST_ONLY_TRUST_ROOT,
    _TEST_ONLY_PRIVATE_KEY,
    attach_test_adapter_ref,
    make_test_registry_authority,
    test_only_registry_authority,
    test_only_trusted_keys,
    use_test_only_qualified_registry,
    write_test_only_trusted_keys_file,
)


def _register_signed_dummy(store_path: pathlib.Path, aid: str, category: str, dig: str, tk: dict) -> dict:
    from sclass.qualification.conformance_runner import ConformanceSuiteResult, ConformanceVerdict
    from sclass.qualification.facts import verify_facts_row
    from sclass.qualification.record_generator import generate_qualification_record
    from sclass.qualification.sandbox_runner import SandboxInstallResult, SandboxVerdict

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
    from sclass.product.adapter_qualification_contract import ADDITIONAL_PRODUCT_TESTS, FROZEN_ADAPTER_TESTS

    conf = ConformanceSuiteResult(
        adapter_id=aid,
        adapter_version="1.0.0",
        adapter_digest=dig,
        category=category,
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
    rec = generate_qualification_record(
        tool_id=aid,
        category=category,
        as_of="2026-12-07",
        facts_result=facts,
        sandbox_result=sbx,
        conformance_result=conf,
        field_values=fields,
        field_evidence_refs={k: {"runner_output_id": "test", "sha256": dig} for k in fields},
    )
    ctx = build_approval_context_payload(
        requester_principal_id="TEST-ONLY-req",
        approver_principal_id="TEST-ONLY-owner",
        approver_role="human_owner",
        adapter_digest="sha256:" + dig,
    )
    return register_qualified_adapter(
        store_path=store_path,
        adapter_id=aid,
        adapter_version="1.0.0",
        adapter_digest=dig,
        category=category,
        qualification_record_ref=f"records/{aid}.json",
        qualification_record=rec,
        approval_set=ctx["approval_set"],
        approval_context=ctx["approval_context"],
        **tk,
    )


def test_t2a_needs_engine_count_is_11_and_matches_csv():
    with (REPO_ROOT / "product/MUST-ALLOCATION-V3.csv").open(encoding="utf-8") as f:
        csv_rows = [r for r in csv.DictReader(f) if r["class"] != "RETIRED"]
    csv_y = sorted(r["must_id"] for r in csv_rows if r["needs_engine"].startswith("Y"))
    reg_y = sorted(r["must_id"] for r in REGISTRY_TABLE_ROWS if r["needs_engine"])
    assert len(csv_y) == 11
    assert csv_y == reg_y
    assert csv_y == [
        "PD-CH2-034",
        "PD-CH2-036",
        "PD-CH2-039",
        "PD-CH2-042",
        "PD-CH2-047",
        "PD-CH4-002",
        "PD-CH9-007",
        "PD-F1-004",
        "PD-F7-003",
        "PD-F7-004",
        "PD-F7-006",
    ]


def test_t2b_any_declared_matches_six_categories_and_extension_never_qualifies(tmp_path):
    store = tmp_path / "adapters.json"
    write_empty_registry(store)
    with test_only_trusted_keys() as tk:
        cat_adapters = {}
        for idx, cat in enumerate(sorted(DECLARED_ADAPTER_CATEGORIES), 1):
            aid = f"tool-{idx}"
            dig = f"{idx:064x}"
            _register_signed_dummy(store, aid, cat, dig, tk)
            cat_adapters[cat] = (aid, dig)

        # ANY_DECLARED MUSTs accept ANY of the 6 declared F10 categories when id+digest+category are qualified
        for mid in ("PD-CH2-042", "PD-CH4-002", "PD-F1-004"):
            for cat, (aid, dig) in cat_adapters.items():
                ok, reason = has_qualified_adapter_for_must(
                    mid,
                    adapter_ref={"adapter_id": aid, "adapter_digest": dig, "category": cat},
                    store_path=store,
                    trusted_keys_path=tk["trusted_keys_path"],
                )
                assert ok is True and reason == "QUALIFIED", f"{mid} failed for {cat}: {reason}"

            # Wrong category / wrong digest / bool rejected
            assert has_qualified_adapter_for_must(
                mid,
                adapter_ref={"adapter_id": "tool-1", "adapter_digest": "f" * 64, "category": "schema validators"},
                store_path=store,
                trusted_keys_path=tk["trusted_keys_path"],
            ) == (False, "ENGINE_NOT_QUALIFIED")
            assert has_qualified_adapter_for_must(
                mid,
                adapter_ref={"adapter_id": "tool-1", "adapter_digest": "1" * 64, "category": "security/supply-chain"},
                store_path=store,
                trusted_keys_path=tk["trusted_keys_path"],
            ) == (False, "ENGINE_NOT_QUALIFIED")

        # EXTENSION kind (PD-CH9-007) NEVER qualifies until Item H even with qualified adapters
        for cat, (aid, dig) in cat_adapters.items():
            assert has_qualified_adapter_for_must(
                "PD-CH9-007",
                adapter_ref={"adapter_id": aid, "adapter_digest": dig, "category": cat},
                store_path=store,
                trusted_keys_path=tk["trusted_keys_path"],
            ) == (False, "ENGINE_NOT_QUALIFIED")
        assert has_qualified_adapter_for_must(
            "PD-CH9-007",
            adapter_ref={"adapter_id": "tool-sec", "adapter_digest": "1" * 64, "category": "security/supply-chain"},
            store_path=store,
            trusted_keys_path=tk["trusted_keys_path"],
        ) == (False, "ENGINE_NOT_QUALIFIED")


def test_td15_registry_authority_capability_rejects_strings_forgeries_and_empty_prod_keys(tmp_path):
    assert not hasattr(product_pkg, "REGISTRY_AUTHORITY")
    assert load_trusted_registry_keys() == ()

    # Production key file is EMPTY -> issuing authority MUST fail closed (OWNER-DECISION I)
    now_ns = time.time_ns()
    exp_ns = now_ns + 60_000_000_000
    msg = signature_preimage(
        REGISTRY_AUTHORITY_DOMAIN,
        (TEST_ONLY_KEY_ID, TEST_ONLY_TRUST_ROOT, REGISTRY_AUTHORITY_SCOPE, "n1", now_ns, exp_ns),
    )
    att = RegistryAuthorityAttestation(
        issuer_key_id=TEST_ONLY_KEY_ID,
        trust_root=TEST_ONLY_TRUST_ROOT,
        scope=REGISTRY_AUTHORITY_SCOPE,
        nonce="n1",
        issued_at_ns=now_ns,
        expires_at_ns=exp_ns,
        signature=SignatureBlock(
            "ed25519", TEST_ONLY_KEY_ID, TEST_ONLY_TRUST_ROOT, "c1", _TEST_ONLY_PRIVATE_KEY.sign(msg)
        ),
    )
    with pytest.raises(PermissionError, match="NO_TRUSTED_KEYS_CONFIGURED"):
        RegistryAuthority(att)

    # Strings and uninitialized / subclassed / forged capabilities rejected by evaluate()
    assert evaluate("PD-CH1-001", {}, authority="sclass.product.registry").detail == "missing_or_invalid_authority"
    assert evaluate("PD-CH1-001", {}, authority="QUALIFIED_EVALUATOR").detail == "missing_or_invalid_authority"
    assert evaluate("PD-CH1-001", {}, authority=object.__new__(RegistryAuthority)).detail == "missing_or_invalid_authority"

    class SpoofedAuthority(RegistryAuthority):
        pass

    assert evaluate("PD-CH1-001", {}, authority=object.__new__(SpoofedAuthority)).detail == "missing_or_invalid_authority"

    # Wrong private key rejected at construction
    keys_file = write_test_only_trusted_keys_file(tmp_path / "keys.json")
    rogue = Ed25519PrivateKey.generate()
    bad_att = RegistryAuthorityAttestation(
        issuer_key_id=TEST_ONLY_KEY_ID,
        trust_root=TEST_ONLY_TRUST_ROOT,
        scope=REGISTRY_AUTHORITY_SCOPE,
        nonce="n2",
        issued_at_ns=now_ns,
        expires_at_ns=exp_ns,
        signature=SignatureBlock("ed25519", TEST_ONLY_KEY_ID, TEST_ONLY_TRUST_ROOT, "c1", rogue.sign(msg)),
    )
    # Public constructor rejects trusted_keys_path and fails closed against empty prod keys
    with pytest.raises(TypeError):
        RegistryAuthority(bad_att, trusted_keys_path=keys_file)
    with pytest.raises(PermissionError, match="NO_TRUSTED_KEYS_CONFIGURED"):
        RegistryAuthority(bad_att)
    with pytest.raises(PermissionError, match="RUNTIME_VERIFY_INVALID"):
        make_test_registry_authority(bad_att, trusted_keys_path=keys_file)

    # Valid TEST-ONLY key passes constructor & evaluate() checks domain (not authority error)
    good = test_only_registry_authority()
    out = evaluate("PD-CH1-001", {}, authority=good)
    assert out.detail != "missing_or_invalid_authority"


def test_td20_detached_ed25519_signatures_and_tamper_resistance(tmp_path):
    # Shipped default store stays empty
    assert load_qualified_adapters() == {}

    store = tmp_path / "adapters.json"
    write_empty_registry(store)
    dig = "5" * 64
    with test_only_trusted_keys() as tk:
        res = _register_signed_dummy(store, "signed-tool", "schema validators", dig, tk)
        assert "entry_signature" in res["adapters"]["signed-tool"]

        # Valid against trusted keys
        assert "signed-tool" in load_qualified_adapters(store, trusted_keys_path=tk["trusted_keys_path"])

        # Empty production key list ignores signed entry fail-closed
        assert load_qualified_adapters(store, trusted_keys_path=REPO_ROOT / "governance/REGISTRY-TRUSTED-KEYS.json") == {}

        # Unsigned entry rejected even with recomputed registry_digest
        raw = json.loads(store.read_text(encoding="utf-8"))
        unsigned = dict(raw)
        unsigned["adapters"] = {"signed-tool": {k: v for k, v in raw["adapters"]["signed-tool"].items() if k != "entry_signature"}}
        unsigned["registry_digest"] = compute_sha256_json({"schema_version": "1.0", "adapters": unsigned["adapters"]})
        u_path = tmp_path / "unsigned.json"
        u_path.write_text(json.dumps(unsigned), encoding="utf-8")
        assert load_qualified_adapters(u_path, trusted_keys_path=tk["trusted_keys_path"]) == {}

        # 1-byte tamper in entry body even WITH recomputed registry_digest => ignored
        body_tampered = json.loads(store.read_text(encoding="utf-8"))
        body_tampered["adapters"]["signed-tool"]["adapter_version"] = "1.0.1"
        body_tampered["registry_digest"] = compute_sha256_json({"schema_version": "1.0", "adapters": body_tampered["adapters"]})
        bt_path = tmp_path / "body_tamper.json"
        bt_path.write_text(json.dumps(body_tampered), encoding="utf-8")
        assert load_qualified_adapters(bt_path, trusted_keys_path=tk["trusted_keys_path"]) == {}

        # 1-byte tamper in signature => ignored
        sig_tampered = json.loads(store.read_text(encoding="utf-8"))
        old_hex = sig_tampered["adapters"]["signed-tool"]["entry_signature"]["signature_hex"]
        sig_tampered["adapters"]["signed-tool"]["entry_signature"]["signature_hex"] = ("f" if old_hex[0] != "f" else "0") + old_hex[1:]
        sig_tampered["registry_digest"] = compute_sha256_json({"schema_version": "1.0", "adapters": sig_tampered["adapters"]})
        st_path = tmp_path / "sig_tamper.json"
        st_path.write_text(json.dumps(sig_tampered), encoding="utf-8")
        assert load_qualified_adapters(st_path, trusted_keys_path=tk["trusted_keys_path"]) == {}

        # Unknown key => ignored
        rogue_priv = Ed25519PrivateKey.generate()
        other_keys = tmp_path / "other_keys.json"
        other_keys.write_text(
            json.dumps(
                {
                    "schema_version": "1.0",
                    "trusted_keys": [
                        {
                            "key_id": "other-key",
                            "trust_root": TEST_ONLY_TRUST_ROOT,
                            "principal_id": "other-principal",
                            "public_key_hex": rogue_priv.public_key()
                            .public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
                            .hex(),
                            "status": "ACTIVE",
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )
        assert load_qualified_adapters(store, trusted_keys_path=other_keys) == {}

        # 1-byte tamper of registry_digest => entire store rejected {}
        dig_tampered = bytearray(store.read_bytes())
        idx = dig_tampered.index(b"registry_digest") + 22
        dig_tampered[idx] = ord("f") if dig_tampered[idx] != ord("f") else ord("0")
        dt_path = tmp_path / "dig_tamper.json"
        dt_path.write_bytes(bytes(dig_tampered))
        assert load_qualified_adapters(dt_path, trusted_keys_path=tk["trusted_keys_path"]) == {}


def test_t2ef_client_release_verdict_partial_cli_exit_and_td2_no_zero_dig(tmp_path):
    # TD-2 client.py: no S.Digest("sha256:" + "0"*64) literal and all-zero digests rejected fail-closed
    client_src = (REPO_ROOT / "src/sclass/client.py").read_text(encoding="utf-8")
    assert 'S.Digest("sha256:" + "0" * 64)' not in client_src

    db_path = tmp_path / "cli.sqlite"
    cli = SClassClient.connect(str(db_path))
    with pytest.raises(StateBindingRefusalError):
        cli.run_autonomous_cycle(
            "ws-1",
            str(tmp_path),
            request_content_digest=S.Digest("sha256:" + "0" * 64),
            context_digest=S.Digest("sha256:" + "0" * 64),
        )

    # T2(e): partial _current_closure NEVER yields READY (yields PARTIAL); empty yields BLOCKED
    assert cli.evaluate_and_release() is ProductReleaseVerdict.BLOCKED
    cli._current_closure = type("C", (), {"verdict": S.ClosureVerdict.SATISFIED})()
    partial_verdict = cli.evaluate_and_release()
    assert partial_verdict is ProductReleaseVerdict.PARTIAL
    assert to_kernel_release_verdict(partial_verdict) is S.ReleaseVerdict.BLOCKED

    # Subset through evaluate_and_release returns PARTIAL (never READY)
    auth = test_only_registry_authority()
    subset_verdict = cli.evaluate_and_release(
        evidence_by_must={
            "PD-CH1-001": {
                "component_role": "control_plane",
                "responsibilities": ["gate_evaluation"],
                "owns_ide_semantics": False,
                "owns_model_semantics": False,
                "owns_worker_semantics": False,
            }
        },
        authority=auth,
        required=["PD-CH1-001"],
    )
    assert subset_verdict is ProductReleaseVerdict.PARTIAL
    assert subset_verdict is not ProductReleaseVerdict.READY

    # CLI exits non-zero when non-READY
    with pytest.raises(SystemExit) as exc_info:
        sclass.cli.main(["--db", str(db_path), "release"])
    assert exc_info.value.code != 0

    # Complete all 195 active MUSTs SATISFIED -> READY (using all registered happy payloads)
    sys.path.insert(0, str(REPO_ROOT / "tools"))
    sys.path.insert(0, str(REPO_ROOT / "tests/block2"))
    import omission_matrix as om  # type: ignore

    all_happy = om.load_all_happy_inputs()
    with use_test_only_qualified_registry():
        complete_ev = {
            m.must_id: attach_test_adapter_ref(m.must_id, all_happy[m.must_id])
            for m in list_musts()
        }
        full_verdict = cli.evaluate_and_release(evidence_by_must=complete_ev, authority=auth)
    assert full_verdict is ProductReleaseVerdict.READY
    assert to_kernel_release_verdict(full_verdict) is S.ReleaseVerdict.READY
    cli.close()


def test_td9_calibrated_perf_contract_still_fails_on_10x_slowdown(tmp_path):
    import tests.benchmarks.test_perf_contracts as tpc
    from sclass_semantics_v6_0_1 import digest

    # Baseline deterministic complexity contract passes cleanly
    ok_dir = tmp_path / "ok"
    ok_dir.mkdir(parents=True, exist_ok=True)
    tpc.test_perf_event_append_and_commit_complexity_contract(ok_dir)

    # Inject O(k^2) per-commit quadratic work regression (making batch O(N^3))
    class QuadraticSlowSubmitControlPlane(SClassControlPlane):
        def _submit_internal(self, cmd):
            res = super()._submit_internal(cmd)
            if res.new_head is not None:
                seq = res.new_head.sequence
                for i in range(seq * seq * 250):
                    digest("sclass/td9-regression/v1", i)
            return res

    slow_dir = tmp_path / "slow"
    slow_dir.mkdir(parents=True, exist_ok=True)
    with pytest.raises(AssertionError, match="exceeded complexity contract"):
        tpc.test_perf_event_append_and_commit_complexity_contract(
            slow_dir, plane_cls=QuadraticSlowSubmitControlPlane
        )
