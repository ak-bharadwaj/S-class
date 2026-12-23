"""X3 Session S3: Exact-outcome mutation-kill & branch-closure tests for sclass.qualification.record_generator."""
from __future__ import annotations

import copy
import importlib.util
import os
import pathlib
import subprocess
import sys

from sclass.qualification import record_generator as rg
from sclass.qualification.conformance_runner import ConformanceSuiteResult, ConformanceVerdict
from sclass.qualification.contract_constants import ADDITIONAL_PRODUCT_TESTS, FROZEN_ADAPTER_TESTS
from sclass.qualification.f10_validation import compute_sha256_json
from sclass.qualification.facts import FactsVerdict, FactsVerificationResult
from sclass.qualification.sandbox_runner import (
    AdvisoryLicenseResult,
    SandboxInstallResult,
    SandboxVerdict,
)

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
MOD_PATH = REPO_ROOT / "src" / "sclass" / "qualification" / "record_generator.py"
SHA_A = "a" * 64
SHA_B = "b" * 64
SHA_C = "c" * 64
EXPECTED_ORDERED_16 = (
    "upstream_repository",
    "immutable_ref",
    "license_obligations",
    "dependency_summary",
    "security_review",
    "test_ci_evidence",
    "install_digest",
    "os_runtime_assumptions",
    "consumed_api",
    "adapter_contract_version",
    "replacement_candidate",
    "fallback",
    "known_failure_modes",
    "qualification_status",
    "reviewer_reference",
    "record_digest",
)


def _facts_ok() -> FactsVerificationResult:
    return FactsVerificationResult(
        tool_id="demo",
        verdict=FactsVerdict.VERIFIED,
        reasons=(),
        tier_eligibility="L2",
        license_class="PERMISSIVE",
        obligations=("MIT",),
        immutable_commit="1" * 40,
        facts_digest=SHA_A,
    )


def _sandbox_ok(*, transcript_path: str = "tx.log", transcript_sha256: str = SHA_B) -> SandboxInstallResult:
    return SandboxInstallResult(
        verdict=SandboxVerdict.VERIFIED,
        install_succeeded=True,
        isolation_mode="BUBBLEWRAP",
        reasons=(),
        transcript_path=transcript_path,
        transcript_sha256=transcript_sha256,
        install_digest=SHA_A,
        installed_files_count=1,
        returncode=0,
    )


def _conf_ok(
    *,
    drop_frozen: str | None = None,
    drop_additional: str | None = None,
    fail_frozen: str | None = None,
    fail_additional: str | None = None,
) -> ConformanceSuiteResult:
    frozen = {k: {"result": "PASS"} for k in FROZEN_ADAPTER_TESTS}
    add = {k: {"result": "PASS"} for k in ADDITIONAL_PRODUCT_TESTS}
    if drop_frozen is not None:
        frozen.pop(drop_frozen)
    if drop_additional is not None:
        add.pop(drop_additional)
    if fail_frozen is not None:
        frozen[fail_frozen] = {"result": "FAIL"}
    if fail_additional is not None:
        add[fail_additional] = {"result": "FAIL"}
    return ConformanceSuiteResult(
        adapter_id="demo",
        adapter_version="1.0.0",
        adapter_digest=SHA_A,
        category="schema validators",
        verdict=ConformanceVerdict.QUALIFIED,
        frozen_results=frozen,
        additional_results=add,
        provenance_bindings=(),
        latency_breaches=(),
        failure_reasons=(),
        report_digest=SHA_C,
    )


def _all_field_vals_and_refs(include_reviewer: bool = True) -> tuple[dict[str, object], dict[str, dict[str, object]]]:
    vals: dict[str, object] = {}
    refs: dict[str, dict[str, object]] = {}
    for f in EXPECTED_ORDERED_16:
        if f in ("qualification_status", "record_digest"):
            continue
        if f == "reviewer_reference" and not include_reviewer:
            continue
        vals[f] = f"val-{f}"
        refs[f] = {"file_path": f"{f}.json", "sha256": SHA_A}
    return vals, refs


def _resign(rec: dict[str, object]) -> dict[str, object]:
    out = copy.deepcopy(rec)
    out.pop("record_digest", None)
    out["record_digest"] = compute_sha256_json(out)
    return out


def test_record_generator_import_time_constants_and_probe() -> None:
    env = dict(os.environ)
    src_path = str(REPO_ROOT / "src")
    env["PYTHONPATH"] = f"{src_path}{os.pathsep}{env['PYTHONPATH']}" if env.get("PYTHONPATH") else src_path
    code = (
        "import sclass.qualification.record_generator as rg\n"
        f"assert rg.ORDERED_16_FIELDS == {EXPECTED_ORDERED_16!r}\n"
    )
    proc = subprocess.run([sys.executable, "-B", "-c", code], cwd=str(REPO_ROOT), env=env, capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"{proc.stdout}\n{proc.stderr}"

    probe_name = "_sclass_record_generator_cov_probe"
    spec = importlib.util.spec_from_file_location(probe_name, MOD_PATH)
    assert spec is not None and spec.loader is not None
    probe = importlib.util.module_from_spec(spec)
    sys.modules[probe_name] = probe
    try:
        spec.loader.exec_module(probe)
        assert probe.ORDERED_16_FIELDS == EXPECTED_ORDERED_16
        # Exercise default dropped=False directly on probe so L98 mutant is killed via cov_map.
        rec_def = probe.generate_qualification_record(
            tool_id="demo",
            category="schema validators",
            as_of="2026-12-23",
        )
        assert rec_def["qualification_status"] == "UNVERIFIED"
        assert "DROPPED_BY_POLICY" not in rec_def["_header"]["reasons"]
    finally:
        sys.modules.pop(probe_name, None)


def test_is_valid_evidence_ref_all_branches() -> None:
    assert rg.is_valid_evidence_ref(None) is False
    assert rg.is_valid_evidence_ref({}) is False
    assert rg.is_valid_evidence_ref({"file_path": "a.json", "sha256": SHA_A}) is True
    assert rg.is_valid_evidence_ref({"file_path": "   ", "sha256": SHA_A}) is False
    assert rg.is_valid_evidence_ref({"runner_output_id": "run-1"}) is True
    assert rg.is_valid_evidence_ref({"runner_output_id": "run-1", "sha256": None}) is True
    assert rg.is_valid_evidence_ref({"runner_output_id": "run-1", "sha256": SHA_A}) is True
    assert rg.is_valid_evidence_ref({"runner_output_id": "run-1", "sha256": "0" * 64}) is False
    assert rg.is_valid_evidence_ref({"runner_output_id": "run-1", "sha256": "bad"}) is False
    assert rg.is_valid_evidence_ref({"runner_output_id": "   "}) is False


def test_generate_qualification_record_all_paths() -> None:
    vals_no_rev, refs_no_rev = _all_field_vals_and_refs(include_reviewer=False)
    adv_ok = AdvisoryLicenseResult(
        verdict=SandboxVerdict.VERIFIED,
        reasons=("ADV_OK",),
        vulnerabilities=(),
        license_classes={},
    )
    rec_missing_rev = rg.generate_qualification_record(
        tool_id="demo",
        category="schema validators",
        as_of="2026-12-23",
        facts_result=_facts_ok(),
        sandbox_result=_sandbox_ok(),
        advisory_result=adv_ok,
        conformance_result=_conf_ok(),
        field_values=vals_no_rev,
        field_evidence_refs=refs_no_rev,
    )
    assert rec_missing_rev["qualification_status"] == "UNVERIFIED"
    assert "PENDING_REVIEWER_REFERENCE" in rec_missing_rev["_header"]["reasons"]
    assert "ADV_OK" in rec_missing_rev["_header"]["reasons"]

    # Missing another field appends UNVERIFIED_FIELD:<field>
    vals_miss2 = {k: v for k, v in vals_no_rev.items() if k != "fallback"}
    refs_miss2 = {k: v for k, v in refs_no_rev.items() if k != "fallback"}
    rec_miss2 = rg.generate_qualification_record(
        tool_id="demo",
        category="schema validators",
        as_of="2026-12-23",
        facts_result=_facts_ok(),
        sandbox_result=_sandbox_ok(),
        conformance_result=_conf_ok(),
        field_values=vals_miss2,
        field_evidence_refs=refs_miss2,
    )
    assert rec_miss2["qualification_status"] == "UNVERIFIED"
    assert "PENDING_REVIEWER_REFERENCE" in rec_miss2["_header"]["reasons"]
    assert "UNVERIFIED_FIELD:fallback" in rec_miss2["_header"]["reasons"]
    assert "UNVERIFIED_FIELD:reviewer_reference" not in rec_miss2["_header"]["reasons"]

    # Reviewer verified while another field is missing (covers 219->221)
    vals_rev_only, refs_rev_only = _all_field_vals_and_refs(include_reviewer=True)
    vals_rev_only.pop("fallback")
    refs_rev_only.pop("fallback")
    rec_rev_only = rg.generate_qualification_record(
        tool_id="demo",
        category="schema validators",
        as_of="2026-12-23",
        facts_result=_facts_ok(),
        sandbox_result=_sandbox_ok(),
        conformance_result=_conf_ok(),
        field_values=vals_rev_only,
        field_evidence_refs=refs_rev_only,
    )
    assert rec_rev_only["qualification_status"] == "UNVERIFIED"
    assert "PENDING_REVIEWER_REFERENCE" not in rec_rev_only["_header"]["reasons"]
    assert "UNVERIFIED_FIELD:fallback" in rec_rev_only["_header"]["reasons"]

    # Full QUALIFIED
    vals_full, refs_full = _all_field_vals_and_refs(include_reviewer=True)
    rec_full = rg.generate_qualification_record(
        tool_id="demo",
        category="schema validators",
        as_of="2026-12-23",
        facts_result=_facts_ok(),
        sandbox_result=_sandbox_ok(),
        conformance_result=_conf_ok(),
        field_values=vals_full,
        field_evidence_refs=refs_full,
    )
    assert rec_full["qualification_status"] == "QUALIFIED"
    assert rg.verify_qualification_record(rec_full) == (True, "OK")

    # Sandbox without transcript sha does not auto-derive install_digest
    rec_no_tx = rg.generate_qualification_record(
        tool_id="demo",
        category="schema validators",
        as_of="2026-12-23",
        sandbox_result=_sandbox_ok(transcript_sha256=""),
    )
    assert rec_no_tx["install_digest"] == "UNVERIFIED"

    # Conformance failure cases (missing/non-PASS frozen and additional)
    for conf_bad in (
        _conf_ok(drop_frozen="timeout"),
        _conf_ok(drop_additional="A1_reference_fixture_conformance"),
        _conf_ok(fail_frozen="timeout"),
        _conf_ok(fail_additional="A1_reference_fixture_conformance"),
    ):
        r = rg.generate_qualification_record(
            tool_id="demo",
            category="schema validators",
            as_of="2026-12-23",
            facts_result=_facts_ok(),
            sandbox_result=_sandbox_ok(),
            conformance_result=conf_bad,
            field_values=vals_full,
            field_evidence_refs=refs_full,
        )
        assert r["qualification_status"] == "UNVERIFIED"


def test_verify_qualification_record_all_rejections() -> None:
    assert rg.verify_qualification_record("not-a-mapping") == (False, "Record is not a mapping")  # type: ignore[arg-type]

    vals_full, refs_full = _all_field_vals_and_refs(include_reviewer=True)
    good = rg.generate_qualification_record(
        tool_id="demo",
        category="schema validators",
        as_of="2026-12-23",
        facts_result=_facts_ok(),
        sandbox_result=_sandbox_ok(),
        conformance_result=_conf_ok(),
        field_values=vals_full,
        field_evidence_refs=refs_full,
    )
    assert rg.verify_qualification_record(good) == (True, "OK")

    # Bad digest format
    bad_dig = copy.deepcopy(good)
    bad_dig["record_digest"] = "0" * 64
    assert rg.verify_qualification_record(bad_dig) == (False, "Invalid or placeholder record_digest")

    # Digest mismatch (exact message kills M0285)
    bad_match = copy.deepcopy(good)
    bad_match["record_digest"] = SHA_B
    ok_m, msg_m = rg.verify_qualification_record(bad_match)
    assert ok_m is False
    assert msg_m == f"record_digest mismatch: {SHA_B} != {good['record_digest']}"

    # Bad header generator_sha256
    bad_hdr = copy.deepcopy(good)
    bad_hdr["_header"]["generator_sha256"] = "0" * 64
    assert rg.verify_qualification_record(_resign(bad_hdr)) == (False, "Missing or invalid _header.generator_sha256")

    # Field neither UNVERIFIED nor valid VERIFIED evidence_ref
    bad_field = copy.deepcopy(good)
    bad_field["fallback"] = {"status": "VERIFIED", "value": "x", "evidence_ref": {}}
    assert rg.verify_qualification_record(_resign(bad_field)) == (
        False,
        "Field fallback is neither UNVERIFIED nor supported by valid evidence_ref",
    )

    # QUALIFIED prerequisites checks
    pr_rec = copy.deepcopy(good)
    pr_rec["_header"]["tool_id"] = "PR-Agent"
    assert rg.verify_qualification_record(_resign(pr_rec)) == (False, "pr-agent can never reach QUALIFIED")

    t2_rec = copy.deepcopy(good)
    t2_rec["_header"]["t2_verdict"] = "UNVERIFIED"
    assert rg.verify_qualification_record(_resign(t2_rec)) == (False, "QUALIFIED requires T2 VERIFIED")

    t3_rec = copy.deepcopy(good)
    t3_rec["_header"]["t3_transcript_sha256"] = "0" * 64
    assert rg.verify_qualification_record(_resign(t3_rec)) == (False, "QUALIFIED requires valid T3 transcript sha256")

    t4_rec = copy.deepcopy(good)
    t4_rec["_header"]["t4_verdict"] = "UNVERIFIED"
    assert rg.verify_qualification_record(_resign(t4_rec)) == (False, "QUALIFIED requires T4 conformance QUALIFIED")

    cat_rec = copy.deepcopy(good)
    cat_rec["_header"]["category"] = "security/supply-chain"
    assert rg.verify_qualification_record(_resign(cat_rec)) == (False, "QUALIFIED requires canonical F10 category")

    unv_rec = copy.deepcopy(good)
    unv_rec["fallback"] = "UNVERIFIED"
    assert rg.verify_qualification_record(_resign(unv_rec)) == (
        False,
        "QUALIFIED record cannot contain UNVERIFIED fields: ['fallback']",
    )
