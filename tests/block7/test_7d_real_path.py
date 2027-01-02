"""PR 7d real-path tests: process-source normalization, external tool trust, egm-review (WI-302)."""
from __future__ import annotations

import hashlib
import json
import pathlib
import sys

import pytest

_REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(_REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT / "src"))

from sclass.knowledge.normalize import (
    ALLOWED_NON_AUTHORITATIVE_CLAIM_CLASSES,
    FORBIDDEN_LIFECYCLE_CONSTRUCTS,
    derive_external_tool_trust,
    inspect_advisory_egm_pack,
    normalize_process_source,
    verify_advisory_egm_manifest,
)
from sclass.lifecycle.run import _verify_egm_manifest
from sclass.product import registry
from sclass.product.check_registry import CHECK_REGISTRY
from tests.helpers.qualification_helpers import test_only_registry_authority

_KNOWN_CHECKS = frozenset(CHECK_REGISTRY.keys())
_EGM_MANIFEST_PINNED_SHA = "78494c0c5d7a2071b2de7c1d124eb4322e6f8d1d22d5d6dfc606c77cdbff6c91"


def test_7d_normalize_ch7_t22_and_t23_real_registry() -> None:
    auth = test_only_registry_authority()
    sample_check = sorted(_KNOWN_CHECKS)[0]

    # CH7-T23 style: clean external items normalized into S-Class checks
    good_doc = {
        "source_name": "openspec",
        "items": [
            {
                "id": "ext-1",
                "phase": "P4",
                "sclass_check_ref": sample_check,
                "required_adapter_family": "type checkers",
                "blocking": True,
            },
            {
                "id": "ext-2",
                "phase": "P5",
                "sclass_check_ref": "nonexistent.check",
                "blocking": False,
            },
        ],
    }
    good = normalize_process_source(good_doc, known_check_ids=_KNOWN_CHECKS)
    assert good.creates_alternate_lifecycle_or_loop is False
    assert good.normalized_into_sclass_owned_checks is False
    assert "dropped_items:1" in good.reasons
    assert good.forbidden_constructs_found == ()
    assert len(good.emitted_checks) == 1
    assert good.emitted_checks[0]["id"] == "ext-1"
    assert good.emitted_checks[0]["check_ref"] == sample_check
    assert good.emitted_checks[0]["blocking"] is True
    assert len(good.dropped_items) == 1
    assert good.dropped_items[0]["item_id"] == "ext-2"
    assert good.dropped_items[0]["reason"] == "unknown_or_missing_sclass_check_ref"

    ev_good = registry.evaluate(
        "PD-CH7-015",
        {
            "normalized_into_sclass_owned_checks": good.normalized_into_sclass_owned_checks,
            "creates_alternate_lifecycle_or_loop": good.creates_alternate_lifecycle_or_loop,
        },
        authority=auth,
    )
    # FO4 A2: dropped_items=1 => normalized_into_sclass_owned_checks is False => MISSING (not vacuous SATISFIED)
    assert ev_good.state.value == "MISSING"

    # CH7-T22 style: source defines its own phase loop -> forbidden construct detected
    bad_doc = {
        "source_name": "bmad",
        "phases": ["plan", "build", "ship"],
        "agent_loop": {"max_turns": 5},
        "items": [
            {"id": "ext-1", "phase": "P4", "sclass_check_ref": sample_check, "blocking": False},
        ],
    }
    bad = normalize_process_source(bad_doc, known_check_ids=_KNOWN_CHECKS)
    assert bad.creates_alternate_lifecycle_or_loop is True
    assert bad.normalized_into_sclass_owned_checks is False
    assert "phases" in bad.forbidden_constructs_found
    assert "agent_loop" in bad.forbidden_constructs_found
    assert any("forbidden_lifecycle_constructs" in r for r in bad.reasons)

    ev_bad = registry.evaluate(
        "PD-CH7-015",
        {
            "normalized_into_sclass_owned_checks": bad.normalized_into_sclass_owned_checks,
            "creates_alternate_lifecycle_or_loop": bad.creates_alternate_lifecycle_or_loop,
        },
        authority=auth,
    )
    assert ev_bad.state.value == "MISSING"


def test_7d_normalize_negative_and_boundary_cases() -> None:
    sample_check = sorted(_KNOWN_CHECKS)[0]

    # Non-mapping source
    r_nonmap = normalize_process_source(["not", "a", "dict"], known_check_ids=_KNOWN_CHECKS)  # type: ignore[arg-type]
    assert r_nonmap.creates_alternate_lifecycle_or_loop is True
    assert r_nonmap.normalized_into_sclass_owned_checks is False
    assert r_nonmap.reasons == ("source_not_mapping",)

    # Missing items list
    r_noitems = normalize_process_source({"source_name": "beads"}, known_check_ids=_KNOWN_CHECKS)
    assert r_noitems.normalized_into_sclass_owned_checks is False
    assert r_noitems.creates_alternate_lifecycle_or_loop is False
    assert r_noitems.reasons == ("items_missing_or_not_list",)

    # Nested forbidden construct inside list item
    r_nested = normalize_process_source(
        {"items": [{"id": "x", "phase": "P1", "sclass_check_ref": sample_check, "retry_rules": {"max": 3}}]},
        known_check_ids=_KNOWN_CHECKS,
    )
    assert r_nested.creates_alternate_lifecycle_or_loop is True
    assert r_nested.normalized_into_sclass_owned_checks is False
    assert "items.[0].retry_rules" in r_nested.forbidden_constructs_found

    # Non-dict item, missing phase, invalid blocking type, all dropped
    r_drops = normalize_process_source(
        {
            "items": [
                "bad-item",
                {"id": "no-phase", "phase": "   ", "sclass_check_ref": sample_check},
                {"id": "bad-block", "phase": "P2", "sclass_check_ref": sample_check, "blocking": "yes"},
                {"phase": "P3", "sclass_check_ref": "unknown.ref"},
            ]
        },
        known_check_ids=_KNOWN_CHECKS,
    )
    assert r_drops.normalized_into_sclass_owned_checks is False
    assert r_drops.emitted_checks == ()
    assert [d["reason"] for d in r_drops.dropped_items] == [
        "item_not_object",
        "missing_phase",
        "invalid_blocking_type",
        "unknown_or_missing_sclass_check_ref",
    ]
    assert "no_items_normalized_to_sclass_checks" in r_drops.reasons

    # Empty items list with no forbidden constructs is valid empty normalization
    r_empty = normalize_process_source({"items": []}, known_check_ids=_KNOWN_CHECKS)
    assert r_empty.normalized_into_sclass_owned_checks is False
    assert "no_items_supplied" in r_empty.reasons
    assert r_empty.creates_alternate_lifecycle_or_loop is False

    # Case-insensitive forbidden construct matching
    for tok in ("PHASES", "State_Machine", "workflow_state"):
        res = normalize_process_source({tok: [], "items": []}, known_check_ids=_KNOWN_CHECKS)
        assert res.creates_alternate_lifecycle_or_loop is True

    # Ensure vocab constants are non-empty and closed
    assert "alternatelifecycle" in FORBIDDEN_LIFECYCLE_CONSTRUCTS
    assert "L1_ADVISORY" in ALLOWED_NON_AUTHORITATIVE_CLAIM_CLASSES


def test_7d_external_tool_trust_ch3_t6_real_registry() -> None:
    auth = test_only_registry_authority()
    digest = "sha256:" + "a" * 64

    # Unqualified source claiming authority -> MISSING[PD-CH3-006]
    unq_claim = derive_external_tool_trust(
        tool="spec-kit",
        version="1.0.0",
        digest=digest,
        claim_class="AUTHORITATIVE",
        gate_admissible=False,
        qualified_identities=frozenset(),
    )
    assert unq_claim.qualification_recorded is False
    assert unq_claim.claimed_authoritative is True
    assert unq_claim.trusted_for_authority is False
    assert "qualification_not_recorded" in unq_claim.reasons
    assert "unqualified_source_claimed_authoritative" in unq_claim.reasons

    ev_bad = registry.evaluate(
        "PD-CH3-006",
        {
            "tool_identity": unq_claim.tool_identity_ref,
            "qualification_recorded": unq_claim.qualification_recorded,
            "claimed_authoritative": unq_claim.claimed_authoritative,
        },
        authority=auth,
    )
    assert ev_bad.state.value == "MISSING"

    # Unqualified source staying L1_ADVISORY + gate_admissible=False -> SATISFIED candidate
    adv = derive_external_tool_trust(
        tool="egm-review",
        version="0997679a",
        digest=digest,
        claim_class="l1_advisory",
        gate_admissible=False,
        qualified_identities=frozenset(),
    )
    assert adv.qualification_recorded is False
    assert adv.claimed_authoritative is False
    assert adv.trusted_for_authority is False
    assert "unqualified_source_claimed_authoritative" not in adv.reasons

    ev_adv = registry.evaluate(
        "PD-CH3-006",
        {
            "tool_identity": adv.tool_identity_ref,
            "qualification_recorded": adv.qualification_recorded,
            "claimed_authoritative": adv.claimed_authoritative,
        },
        authority=auth,
    )
    assert ev_adv.state.value == "SATISFIED"

    # Qualified exact identity -> trusted_for_authority=True
    qual = derive_external_tool_trust(
        tool="egm-review",
        version="0997679a",
        digest=digest,
        claim_class="AUTHORITATIVE",
        gate_admissible=True,
        qualified_identities=frozenset({("egm-review", "0997679a", digest)}),
    )
    assert qual.qualification_recorded is True
    assert qual.claimed_authoritative is True
    assert qual.trusted_for_authority is True
    assert qual.reasons == ()

    # Invalid identity / wrong gate_admissible type
    bad_id = derive_external_tool_trust(
        tool="  ",
        version="1.0",
        digest=digest,
        claim_class="L1",
        gate_admissible="no",  # type: ignore[arg-type]
        qualified_identities=frozenset({("", "1.0", digest)}),
    )
    assert bad_id.qualification_recorded is False
    assert bad_id.claimed_authoritative is True
    assert "invalid_tool_identity" in bad_id.reasons
    assert "invalid_gate_admissible_type" in bad_id.reasons


def test_7d_egm_review_manifest_byte_identical_and_provenance_verified() -> None:
    manifest_path = _REPO_ROOT / "packs" / "egm-review" / "MANIFEST.json"
    actual_sha = hashlib.sha256(manifest_path.read_bytes()).hexdigest()
    assert actual_sha == _EGM_MANIFEST_PINNED_SHA

    verdict = inspect_advisory_egm_pack(_REPO_ROOT)
    assert verdict.pack_name == "egm-review"
    assert verdict.manifest_digest == f"sha256:{_EGM_MANIFEST_PINNED_SHA}"
    assert verdict.manifest_valid is True
    assert verdict.verified_files == verdict.total_files == 7
    assert verdict.provenance_record_present is True
    assert verdict.licence_record_present is True
    assert verdict.license_id == "Apache-2.0"
    assert verdict.trust_level == "L1 advisory"
    assert verdict.qualification_status == "UNQUALIFIED"
    assert verdict.reasons == ()

    # Thin delegation in run.py must match single owner in knowledge.normalize
    assert _verify_egm_manifest(_REPO_ROOT) == verify_advisory_egm_manifest(_REPO_ROOT)
    assert _verify_egm_manifest(_REPO_ROOT) == (f"sha256:{_EGM_MANIFEST_PINNED_SHA}", True)

    # Licence doc exists and cites pinned commit & Apache-2.0
    doc_text = (_REPO_ROOT / "docs" / "block7" / "EGM-REVIEW-LICENCE-RECORD.md").read_text(encoding="utf-8")
    assert "0997679a1cc3cfe09206160a85f9379f47101053" in doc_text
    assert "Apache-2.0" in doc_text
    assert _EGM_MANIFEST_PINNED_SHA in doc_text


def test_7d_inspect_advisory_egm_pack_negatives(tmp_path: pathlib.Path) -> None:
    # Missing manifest
    v0 = inspect_advisory_egm_pack(tmp_path)
    assert v0.manifest_digest is None and v0.manifest_valid is False
    assert "manifest_missing" in v0.reasons

    pack = tmp_path / "packs" / "egm-review"
    pack.mkdir(parents=True)
    mf = pack / "MANIFEST.json"

    # Path traversal rejected
    mf.write_text(json.dumps({"files": {"../escape.txt": "0" * 64}}), encoding="utf-8")
    (tmp_path / "packs" / "escape.txt").write_bytes(b"secret")
    v_esc = inspect_advisory_egm_pack(tmp_path)
    assert v_esc.manifest_valid is False
    assert any(r.startswith("path_escape:") for r in v_esc.reasons)

    # Tampered provenance JSON
    good_bytes = b"advisory content"
    good_sha = hashlib.sha256(good_bytes).hexdigest()
    (pack / "a.md").write_bytes(good_bytes)
    mf.write_text(json.dumps({"files": {"a.md": good_sha}}), encoding="utf-8")
    (pack / "PROVENANCE.json").write_text("{broken", encoding="utf-8")
    v_prov_bad = inspect_advisory_egm_pack(tmp_path)
    assert v_prov_bad.manifest_valid is True
    assert v_prov_bad.provenance_record_present is False
    assert "provenance_invalid_json" in v_prov_bad.reasons

    # Incomplete licence record in PROVENANCE.json
    (pack / "PROVENANCE.json").write_text(json.dumps({"license": {"spdx_id": "Apache-2.0"}}), encoding="utf-8")
    v_lic_bad = inspect_advisory_egm_pack(tmp_path)
    assert v_lic_bad.provenance_record_present is True
    assert v_lic_bad.licence_record_present is False
    assert "licence_record_incomplete" in v_lic_bad.reasons

    # Missing PROVENANCE.json
    (pack / "PROVENANCE.json").unlink()
    v_noprov = inspect_advisory_egm_pack(tmp_path)
    assert v_noprov.manifest_valid is True
    assert v_noprov.provenance_record_present is False
    assert "provenance_json_missing" in v_noprov.reasons


def test_7d_survivor_kills_exact_contracts(tmp_path: pathlib.Path) -> None:
    import dataclasses
    from sclass.knowledge.normalize import AdvisoryPackVerdict, ExternalToolTrustOutcome, NormalizationOutcome

    # Exact closed vocab sets
    assert FORBIDDEN_LIFECYCLE_CONSTRUCTS == frozenset({
        "phases", "phaseorder", "phasetransitions", "statemachine",
        "agentloop", "loop", "retryrules", "retrypolicy", "stoprules",
        "agentroles", "alternatelifecycle", "workflowstate",
        "transitions", "stages", "workflow", "lifecycle",
        "next", "onfail", "maxiterations", "retries",
        "orchestration", "pipeline",
    })
    assert ALLOWED_NON_AUTHORITATIVE_CLAIM_CLASSES == frozenset({
        "L1", "L1_ADVISORY", "EVIDENCE_CANDIDATE",
    })

    # Frozen dataclasses cannot be mutated
    no = normalize_process_source({"items": []}, known_check_ids=_KNOWN_CHECKS)
    with pytest.raises(dataclasses.FrozenInstanceError):
        no.creates_alternate_lifecycle_or_loop = True  # type: ignore[misc]
    et = derive_external_tool_trust(
        tool="t", version="1", digest="sha256:" + "0" * 64,
        claim_class="L1", gate_admissible=False, qualified_identities=frozenset(),
    )
    assert et.tool_identity_ref == "t@1#sha256:" + "0" * 64
    with pytest.raises(dataclasses.FrozenInstanceError):
        et.trusted_for_authority = True  # type: ignore[misc]
    vp = inspect_advisory_egm_pack(tmp_path)
    with pytest.raises(dataclasses.FrozenInstanceError):
        vp.manifest_valid = True  # type: ignore[misc]

    # Exact missing-manifest fields
    assert vp.pack_name == "egm-review"
    assert vp.manifest_digest is None
    assert vp.manifest_valid is False
    assert vp.verified_files == 0
    assert vp.total_files == 0
    assert vp.provenance_record_present is False
    assert vp.licence_record_present is False
    assert vp.license_id is None
    assert vp.trust_level == "L1 advisory"
    assert vp.qualification_status == "UNQUALIFIED"
    assert vp.reasons == ("manifest_missing",)

    # Unreadable / invalid JSON manifest
    pack = tmp_path / "packs" / "egm-review"
    pack.mkdir(parents=True)
    mf = pack / "MANIFEST.json"
    mf.write_text("{bad json", encoding="utf-8")
    v_bad = inspect_advisory_egm_pack(tmp_path)
    assert v_bad.pack_name == "egm-review"
    assert v_bad.manifest_digest is None
    assert v_bad.manifest_valid is False
    assert v_bad.verified_files == 0
    assert v_bad.total_files == 0
    assert v_bad.provenance_record_present is False
    assert v_bad.licence_record_present is False
    assert v_bad.license_id is None
    assert v_bad.trust_level == "L1 advisory"
    assert v_bad.qualification_status == "UNQUALIFIED"
    assert v_bad.reasons == ("manifest_unreadable_or_invalid_json",)

    # Non-mapping manifest
    mf.write_text("[]", encoding="utf-8")
    v_nm = inspect_advisory_egm_pack(tmp_path)
    assert v_nm.pack_name == "egm-review"
    assert v_nm.manifest_digest is not None
    assert v_nm.manifest_valid is False
    assert v_nm.verified_files == 0
    assert v_nm.total_files == 0
    assert v_nm.provenance_record_present is False
    assert v_nm.licence_record_present is False
    assert v_nm.license_id is None
    assert v_nm.trust_level == "L1 advisory"
    assert v_nm.qualification_status == "UNQUALIFIED"
    assert v_nm.reasons == ("manifest_not_mapping",)

    # Empty files dict with license string vs non-string license
    mf.write_text(json.dumps({"files": {}, "license": "MIT"}), encoding="utf-8")
    v_ef = inspect_advisory_egm_pack(tmp_path)
    assert v_ef.pack_name == "egm-review"
    assert v_ef.manifest_valid is False
    assert v_ef.verified_files == 0
    assert v_ef.total_files == 0
    assert v_ef.provenance_record_present is False
    assert v_ef.licence_record_present is False
    assert v_ef.license_id == "MIT"
    assert v_ef.trust_level == "L1 advisory"
    assert v_ef.qualification_status == "UNQUALIFIED"
    assert v_ef.reasons == ("manifest_files_missing_or_empty",)

    mf.write_text(json.dumps({"files": {}, "license": 123}), encoding="utf-8")
    assert inspect_advisory_egm_pack(tmp_path).license_id is None

    # Bad entry type in files
    mf.write_text(json.dumps({"files": {"a.md": 999}}), encoding="utf-8")
    v_et = inspect_advisory_egm_pack(tmp_path)
    assert v_et.manifest_valid is False
    assert v_et.verified_files == 0
    assert v_et.total_files == 1
    assert v_et.reasons == ("manifest_entry_invalid_type", "provenance_json_missing")

    # Missing file
    mf.write_text(json.dumps({"files": {"gone.md": "0" * 64}}), encoding="utf-8")
    v_mf = inspect_advisory_egm_pack(tmp_path)
    assert v_mf.manifest_valid is False
    assert "file_missing:gone.md" in v_mf.reasons

    # Digest mismatch
    (pack / "a.md").write_bytes(b"real")
    mf.write_text(json.dumps({"files": {"a.md": "0" * 64}}), encoding="utf-8")
    v_dm = inspect_advisory_egm_pack(tmp_path)
    assert v_dm.manifest_valid is False
    assert "digest_mismatch:a.md" in v_dm.reasons

    # Prefixed sha256: digest works AND uppercase hex works; license filled from PROVENANCE.json when absent in MANIFEST
    good_hex = hashlib.sha256(b"real").hexdigest().upper()
    (pack / "LICENSE").write_bytes(b"Apache-2.0 test license")
    (pack / "NOTICE").write_bytes(b"test notice")
    mf.write_text(json.dumps({"files": {"a.md": f"sha256:{good_hex}"}}), encoding="utf-8")
    (pack / "PROVENANCE.json").write_text(
        json.dumps({
            "license": {
                "spdx_id": "Apache-2.0",
                "license_sha256": "sha256:" + hashlib.sha256(b"Apache-2.0 test license").hexdigest(),
                "notice_sha256": "sha256:" + hashlib.sha256(b"test notice").hexdigest(),
            }
        }),
        encoding="utf-8",
    )
    v_ok = inspect_advisory_egm_pack(tmp_path)
    assert v_ok.manifest_valid is True
    assert v_ok.verified_files == 1
    assert v_ok.total_files == 1
    assert v_ok.license_id == "Apache-2.0"
    assert v_ok.licence_record_present is True
    assert v_ok.reasons == ()

    # Normalize exact emitted fields & item_id fallback & empty id string & blocking default & nested string check
    sample_check = sorted(_KNOWN_CHECKS)[0]
    r_id = normalize_process_source(
        {
            "items": [
                {"id": "  ", "phase": " P1 ", "sclass_check_ref": sample_check, "required_adapter_family": "lint"},
                {"id": 123, "phase": "P2", "sclass_check_ref": sample_check},
            ]
        },
        known_check_ids=_KNOWN_CHECKS,
    )
    assert r_id.normalized_into_sclass_owned_checks is True
    assert r_id.emitted_checks == (
        {"id": "idx:0", "phase": "P1", "check_ref": sample_check, "required_adapter_family": "lint", "blocking": False},
        {"id": "idx:1", "phase": "P2", "check_ref": sample_check, "required_adapter_family": None, "blocking": False},
    )
    assert r_id.dropped_items == ()

    # Non-dict/non-list item with scalar value + forbidden key with leading/trailing spaces
    r_sp = normalize_process_source({"  loop ": None, "items": []}, known_check_ids=_KNOWN_CHECKS)
    assert r_sp.creates_alternate_lifecycle_or_loop is True
    assert r_sp.normalized_into_sclass_owned_checks is False
    assert r_sp.forbidden_constructs_found == ("  loop ",)
    assert r_sp.reasons == ("forbidden_lifecycle_constructs:  loop ", "no_items_supplied")

    # Non-string key inside mapping doesn't crash
    r_intk = normalize_process_source({1: "v", "items": []}, known_check_ids=_KNOWN_CHECKS)  # type: ignore[dict-item]
    assert r_intk.creates_alternate_lifecycle_or_loop is False
    assert r_intk.normalized_into_sclass_owned_checks is False
    assert r_intk.reasons == ("no_items_supplied",)

    # Non-list items drops cleanly with exact reason
    r_nl = normalize_process_source({"items": "nope"}, known_check_ids=_KNOWN_CHECKS)
    assert r_nl.normalized_into_sclass_owned_checks is False
    assert r_nl.reasons == ("items_missing_or_not_list",)

    # Tool identity with valid_id=False produces empty ref; verify_advisory_egm_manifest mirrors verdict
    bad_et = derive_external_tool_trust(
        tool="a", version="", digest="d", claim_class="L1", gate_admissible=False, qualified_identities=frozenset()
    )
    assert bad_et.tool_identity_ref == ""
    assert verify_advisory_egm_manifest(tmp_path) == (v_ok.manifest_digest, True)
    # Non-empty items where all are dropped sets exact reason & normalized=False
    r_drop_only = normalize_process_source({"items": [{"id": "x"}]}, known_check_ids=_KNOWN_CHECKS)
    assert r_drop_only.dropped_items == ({"item_id": "x", "reason": "unknown_or_missing_sclass_check_ref"},)
    assert r_drop_only.normalized_into_sclass_owned_checks is False
    assert r_drop_only.reasons == ("no_items_normalized_to_sclass_checks", "dropped_items:1")


def test_7d_kill_final_11_survivors(tmp_path: pathlib.Path) -> None:
    sample_check = sorted(_KNOWN_CHECKS)[0]

    # M0035 L104: exact forbidden_constructs_found on non-mapping source
    r_nonmap = normalize_process_source(["not", "a", "dict"], known_check_ids=_KNOWN_CHECKS)  # type: ignore[arg-type]
    assert r_nonmap.forbidden_constructs_found == ("source_not_mapping",)

    # M0041 L113: exact reason string on forbidden constructs (sorted, comma-joined)
    bad = normalize_process_source(
        {
            "phases": ["p"],
            "agent_loop": {},
            "items": [{"id": "e1", "phase": "P1", "sclass_check_ref": sample_check}],
        },
        known_check_ids=_KNOWN_CHECKS,
    )
    assert bad.reasons == ("forbidden_lifecycle_constructs:agent_loop,phases",)

    # M0051/M0053/M0066/M0082 L132/L140/L146: exact dropped_items dicts
    r_drops = normalize_process_source(
        {
            "items": [
                "bad-item",
                {"id": "no-phase", "phase": "   ", "sclass_check_ref": sample_check},
                {"id": "bad-block", "phase": "P2", "sclass_check_ref": sample_check, "blocking": "yes"},
                {"phase": "P3", "sclass_check_ref": "unknown.ref"},
            ]
        },
        known_check_ids=_KNOWN_CHECKS,
    )
    assert r_drops.dropped_items == (
        {"item_id": "idx:0", "reason": "item_not_object"},
        {"item_id": "no-phase", "reason": "missing_phase"},
        {"item_id": "bad-block", "reason": "invalid_blocking_type"},
        {"item_id": "idx:3", "reason": "unknown_or_missing_sclass_check_ref"},
    )

    # M0226 L325 & M0227/M0228/M0229 L326: valid files with no PROVENANCE.json
    pack = tmp_path / "packs" / "egm-review"
    pack.mkdir(parents=True)
    good_bytes = b"advisory content"
    good_sha = hashlib.sha256(good_bytes).hexdigest()
    (pack / "a.md").write_bytes(good_bytes)
    mf = pack / "MANIFEST.json"

    mf.write_text(json.dumps({"files": {"a.md": good_sha}, "license": "MIT"}), encoding="utf-8")
    v_mit = inspect_advisory_egm_pack(tmp_path)
    assert v_mit.manifest_valid is True
    assert v_mit.provenance_record_present is False
    assert v_mit.licence_record_present is False
    assert v_mit.license_id == "MIT"

    mf.write_text(json.dumps({"files": {"a.md": good_sha}, "license": 123}), encoding="utf-8")
    v_num = inspect_advisory_egm_pack(tmp_path)
    assert v_num.manifest_valid is True
    assert v_num.licence_record_present is False
    assert v_num.license_id is None

    # M0226 L325 with invalid PROVENANCE.json
    (pack / "PROVENANCE.json").write_text("{broken", encoding="utf-8")
    v_pbad = inspect_advisory_egm_pack(tmp_path)
    assert v_pbad.provenance_record_present is False
    assert v_pbad.licence_record_present is False

    # M0250 L345: MANIFEST license MUST NOT be overwritten by PROVENANCE.json spdx_id
    mf.write_text(json.dumps({"files": {"a.md": good_sha}, "license": "MIT"}), encoding="utf-8")
    (pack / "LICENSE").write_bytes(b"MIT test license")
    (pack / "NOTICE").write_bytes(b"MIT test notice")
    (pack / "PROVENANCE.json").write_text(
        json.dumps({
            "license": {
                "spdx_id": "Apache-2.0",
                "license_sha256": "sha256:" + hashlib.sha256(b"MIT test license").hexdigest(),
                "notice_sha256": "sha256:" + hashlib.sha256(b"MIT test notice").hexdigest(),
            }
        }),
        encoding="utf-8",
    )
    v_keep = inspect_advisory_egm_pack(tmp_path)
    assert v_keep.manifest_valid is True
    assert v_keep.licence_record_present is True
    assert v_keep.license_id == "MIT"
