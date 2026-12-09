"""Tests for Block 5 Final Order OSS qualification & provenance (N6, N7, N8, N10)."""
from __future__ import annotations

import hashlib
import json
import pathlib
import shutil
import sys

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
for _p in (REPO_ROOT, REPO_ROOT / "src", REPO_ROOT / "tools"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from qualify_mcp_sdk import check_lock_not_referenced  # type: ignore  # noqa: E402
from verify_egm_provenance import verify_provenance  # type: ignore  # noqa: E402
from verify_s3_oss_decisions import EXPECTED_IDS, verify_s3_decisions_file  # type: ignore  # noqa: E402

from sclass.guidance.producers import produce_pd_ch4_007  # noqa: E402
from sclass.guidance.provenance import resolve_state_binding_provenance  # noqa: E402
from sclass.product.gate import GateState  # noqa: E402
from sclass.qualification.adapter_registry import load_qualified_adapters  # noqa: E402
from sclass.qualification.record_generator import verify_qualification_record  # noqa: E402
from sclass.qualification.sandbox_runner import validate_lock_file  # noqa: E402
from tests.block5.test_mcp_wire_contract import _make_deterministic_conformance_state  # noqa: E402
from tests.guards.test_no_personal_paths_guard import FORBIDDEN_PATTERNS  # noqa: E402
from tests.helpers.qualification_helpers import test_only_registry_authority  # noqa: E402


def test_n6_mcp_sdk_advisory_qualification_and_isolated_lock() -> None:
    """N6: 16-field mcp_sdk record stays UNVERIFIED without CI, candidate lock valid & isolated, 0 unfixed H/C."""
    rec_path = REPO_ROOT / "product/qualification/records/mcp_sdk.json"
    lock_path = REPO_ROOT / "product/qualification/locks/mcp-sdk.lock"
    facts_path = REPO_ROOT / "product/qualification/evidence/mcp_sdk_facts_and_advisories.json"
    conf_json_path = REPO_ROOT / "product/qualification/evidence/mcp_sdk_conformance.json"
    inst_tr = REPO_ROOT / "product/qualification/transcripts/mcp_sdk_install_transcript.txt"
    conf_tr = REPO_ROOT / "product/qualification/transcripts/mcp_sdk_conformance_transcript.txt"

    for p in (rec_path, lock_path, facts_path, conf_json_path, inst_tr, conf_tr):
        assert p.is_file(), f"Missing N6 artifact: {p}"
        assert b"\r\n" not in p.read_bytes(), f"CRLF forbidden in {p}"

    rec = json.loads(rec_path.read_text(encoding="utf-8"))
    ok, msg = verify_qualification_record(rec)
    assert ok, msg
    assert rec["qualification_status"] == "UNVERIFIED"
    assert rec["test_ci_evidence"] == "UNVERIFIED"
    assert rec["reviewer_reference"] == "UNVERIFIED"
    assert rec["_header"]["reviewer_reference"] == ""

    facts = json.loads(facts_path.read_text(encoding="utf-8"))
    assert facts["version"] == "2.3.0"
    assert facts["license_spdx"] == "MIT"
    assert facts["advisory_count_total"] == 12
    assert facts["advisories_affecting_chosen_count"] == 0
    assert facts["unfixed_high_critical_affecting_chosen"] == []

    lval = validate_lock_file(lock_path)
    assert lval.valid, lval.reasons
    assert len(lval.requirements) >= 10
    assert check_lock_not_referenced() == []

    for tp in (inst_tr, conf_tr):
        txt = tp.read_text(encoding="utf-8")
        assert txt.startswith("Linux ")
        for pat in FORBIDDEN_PATTERNS:
            assert not pat.search(txt), f"Personal path pattern {pat.pattern!r} matched in {tp}"

    conf = json.loads(conf_json_path.read_text(encoding="utf-8"))
    assert conf["cases_stdlib_golden_matched"] == conf["cases_total"] == 17
    assert len(conf["divergences_from_stdlib"]) >= 3
    assert load_qualified_adapters() == {}


def test_n7_s3_oss_decisions_11_rows_and_fail_closed(tmp_path: pathlib.Path) -> None:
    """N7: S3 decision JSON covers exact 11 IDs R9-257..R9-267 with non-QUALIFIED status & fail-closed checks."""
    dec_path = REPO_ROOT / "product/oss-evidence/s3-decisions.json"
    ok, summary = verify_s3_decisions_file(dec_path)
    assert ok, summary
    assert summary["count"] == 11
    assert set(summary["ids"]) == set(EXPECTED_IDS)
    assert summary["qualified_count"] == 0

    # Tamper negative: claiming QUALIFIED must fail closed
    tampered = json.loads(dec_path.read_text(encoding="utf-8"))
    tampered["rows"][0]["qualification_status"] = "QUALIFIED"
    bad_path = tmp_path / "bad_s3.json"
    bad_path.write_text(json.dumps(tampered) + "\n", encoding="utf-8", newline="\n")
    ok_bad, summary_bad = verify_s3_decisions_file(bad_path)
    assert not ok_bad
    assert any("QUALIFIED forbidden" in err for err in summary_bad["errors"])


def test_n8_egm_provenance_10_vs_11_and_tamper_detection(tmp_path: pathlib.Path) -> None:
    """N8: EGM provenance hashes all 11 PR #23 files, reconciles 10 pack files vs 11 total, fails on tamper."""
    prov_path = REPO_ROOT / "product/oss-evidence/egm-review-provenance.json"
    ok, summary = verify_provenance(prov_path, repo_root=REPO_ROOT, check_git_tree=True)
    assert ok, summary
    assert summary["packs_egm_review_count"] == 10
    assert summary["wi014_pr23_total_count"] == 11
    assert summary["verified_files_count"] == 11
    assert summary["license_spdx"] == "Apache-2.0"

    # Tamper test in isolated tree copy: 1-byte change in one pack file must FAIL verification
    tree = tmp_path / "repo"
    shutil.copytree(REPO_ROOT / "packs", tree / "packs")
    (tree / "tests").mkdir(parents=True)
    shutil.copy2(REPO_ROOT / "tests/test_egm_review_pack.py", tree / "tests/test_egm_review_pack.py")
    prov_copy = tree / "egm-prov.json"
    shutil.copy2(prov_path, prov_copy)
    ok_clean, _ = verify_provenance(prov_copy, repo_root=tree, check_git_tree=False)
    assert ok_clean

    readme = tree / "packs/egm-review/README.md"
    readme.write_bytes(readme.read_bytes() + b" ")
    ok_tampered, bad_sum = verify_provenance(prov_copy, repo_root=tree, check_git_tree=False)
    assert not ok_tampered
    assert any("SHA-256 mismatch" in e for e in bad_sum["errors"])


def test_n10_pd_ch4_007_specific_failure_reasons() -> None:
    """N10 regression: transcript_only_authority & empty pinned_guidance_digests emit specific conditions."""
    reg_auth = test_only_registry_authority()
    state, lineage = _make_deterministic_conformance_state("ws-n10-reg")
    prov = resolve_state_binding_provenance(
        state, execution_generation=1, governing_budget_lineage_id=lineage.lineage_id
    )
    assert prov.status == "SOURCED" and prov.binding is not None

    out_tr = produce_pd_ch4_007(
        phase="P5",
        task_ref="TASK-10",
        provenance=prov,
        pinned_skills=("SK-1",),
        context_budget_bytes=4096,
        spec_anchor_digest=str(prov.binding.target_snapshot_digest),
        transcript_only_authority=True,
        pinned_guidance_digests=("SK-1",),
        registry_authority=reg_auth,
    )
    assert out_tr.state == GateState.MISSING
    assert "TRANSCRIPT_ONLY_AUTHORITY_REJECTED" in out_tr.detail
    assert "step_pack_digest" not in out_tr.detail

    out_empty = produce_pd_ch4_007(
        phase="P5",
        task_ref="TASK-10",
        provenance=prov,
        pinned_skills=("SK-1",),
        context_budget_bytes=4096,
        spec_anchor_digest=str(prov.binding.target_snapshot_digest),
        pinned_guidance_digests=(),
        registry_authority=reg_auth,
    )
    assert out_empty.state == GateState.MISSING
    assert "EMPTY_PINNED_GUIDANCE_DIGESTS" in out_empty.detail
    assert out_tr.detail != out_empty.detail
