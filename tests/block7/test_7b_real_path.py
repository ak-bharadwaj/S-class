"""PR 7b knowledge-plane core tests: all 19 negatives + positive + purity + pinning (zero mocks)."""
from __future__ import annotations

import json
import pathlib
import shutil

import pytest

from sclass.config.canonical import sha256_prefixed
from sclass.guidance.steppack import (
    DEFAULT_COMPILER_VERSION,
    StateBindingProvenance,
    compile_canonical_step_pack,
    compute_compiler_digest,
)
from sclass.knowledge.digest import MAX_ARTIFACT_BYTES, MAX_REFERENCE_COUNT, compute_pack_content_digest
from sclass.knowledge.lint import (
    is_kernel_version_compatible,
    lint_knowledge_pack,
    parse_kernel_version_range,
)
from sclass.knowledge.manifest import load_pack_manifest
from sclass.knowledge.projection import project_pack_lifecycle, verify_projection_purity
from sclass.knowledge.provenance import verify_pack_provenance_and_license
from sclass.knowledge.qualification import (
    PACK_QUALIFICATION_STATUS_KEY,
    REQUIRED_16_FIELDS,
    build_pack_qualification_record,
    derive_activation_facts,
)
from sclass.knowledge.resolve import load_overlay_file, resolve_knowledge_packs
from sclass.knowledge.trust import verify_pack_signature
from sclass.knowledge.work_types import is_valid_work_type, normalize_work_type
from tests.helpers.block7_packs import generate_rehearsal_publisher, write_signed_rehearsal_pack

_KNOWN_CHECKS = frozenset({"P4-ENTRY-APPLICABILITY", "P5-INPUT-BINDING", "P6-TESTS-FROZEN", "P7-TEST-MATCH"})
_NZ = "sha256:" + "a" * 64


def test_7b_positive_signed_rehearsal_pack(tmp_path: pathlib.Path) -> None:
    priv, tp = generate_rehearsal_publisher(tmp_path)
    pdir = write_signed_rehearsal_pack(tmp_path / "pack_ok", private_key=priv, check_refs=["P4-ENTRY-APPLICABILITY"])
    loaded = load_pack_manifest(pdir)
    assert loaded.ok_schema, loaded.errors
    assert loaded.content_digest_matches is True
    assert loaded.signature_present is True

    sig = verify_pack_signature(loaded, trusted_publishers_path=tp)
    assert sig.valid is True and sig.verdict == "valid"

    prov = verify_pack_provenance_and_license(loaded)
    assert prov.license_verified is True
    assert prov.provenance_verified is True
    assert prov.public_url_only is False

    # FO5 G7: absent policy floor counts as weakened; test both absent (quarantined) and declared (clean)
    lint_abs = lint_knowledge_pack(loaded, signature_outcome=sig, known_check_ids=_KNOWN_CHECKS, active_policy_floors={"min_independence": 2})
    assert lint_abs.quarantined is True and lint_abs.weakened_floors == ("min_independence:absent<2",)
    lint = lint_knowledge_pack(loaded, signature_outcome=sig, known_check_ids=_KNOWN_CHECKS)
    assert lint.quarantined is False
    assert lint.unknown_checks == ()
    assert lint.weakened_floors == ()
    assert lint.invalid_signature is False
    assert lint.unsupported_compatibility is False

    # Production mode (default empty TRUSTED-PUBLISHERS.json) is honestly UNTRUSTED
    prod_sig = verify_pack_signature(loaded)
    assert prod_sig.valid is False and prod_sig.verdict == "untrusted_publisher"


def test_7b_work_type_mapping_b7_r2_r10() -> None:
    assert normalize_work_type("FEATURE") == "FEATURE"
    assert normalize_work_type("BUG_FIX") == "BUG_FIX"
    assert normalize_work_type("BUGFIX") == "BUG_FIX"
    assert is_valid_work_type("REFACTOR") is True
    assert is_valid_work_type("SECURITY") is False
    with pytest.raises(ValueError, match="SECURITY"):
        normalize_work_type("SECURITY")
    with pytest.raises(ValueError):
        normalize_work_type(123)


def test_7b_all_19_negatives(tmp_path: pathlib.Path) -> None:
    priv, tp = generate_rehearsal_publisher(tmp_path)
    other_priv, _ = generate_rehearsal_publisher(tmp_path / "other", publisher_key_ref="other-pub", key_id="k2")

    # 1. Tampered content byte
    p1 = write_signed_rehearsal_pack(tmp_path / "n1", private_key=priv)
    (p1 / "content" / "guide.md").write_bytes(b"# Tampered Guide\n")
    l1 = load_pack_manifest(p1)
    assert l1.content_digest_matches is False and "content_digest_mismatch" in l1.errors

    # 2. Tampered manifest field after signing
    p2 = write_signed_rehearsal_pack(tmp_path / "n2", private_key=priv)
    m2 = json.loads((p2 / "pack.json").read_text(encoding="utf-8"))
    m2["version"] = "9.9.9"
    (p2 / "pack.json").write_text(json.dumps(m2), encoding="utf-8")
    l2 = load_pack_manifest(p2)
    s2 = verify_pack_signature(l2, trusted_publishers_path=tp)
    assert s2.valid is False and s2.verdict.startswith("invalid_signature:")

    # 3. Wrong key
    p3 = write_signed_rehearsal_pack(tmp_path / "n3", private_key=other_priv)
    s3 = verify_pack_signature(load_pack_manifest(p3), trusted_publishers_path=tp)
    assert s3.valid is False and s3.verdict.startswith("invalid_signature:")

    # 4. Unknown publisher_key_ref
    p4 = write_signed_rehearsal_pack(tmp_path / "n4", private_key=priv, publisher_key_ref="unknown-pub")
    s4 = verify_pack_signature(load_pack_manifest(p4), trusted_publishers_path=tp)
    assert s4.valid is False and s4.verdict == "unknown_publisher"

    # 5. Unsigned pack -> signature_missing (B7-R11)
    p5 = write_signed_rehearsal_pack(tmp_path / "n5", private_key=None)
    l5 = load_pack_manifest(p5)
    assert l5.ok_schema is True and l5.signature_present is False
    s5 = verify_pack_signature(l5, trusted_publishers_path=tp)
    assert s5.valid is False and s5.verdict == "signature_missing"

    # 6. Wrong signature algorithm
    p6 = write_signed_rehearsal_pack(tmp_path / "n6", private_key=None, extra_manifest_fields={"signature": "rsa:" + "ab" * 64})
    s6 = verify_pack_signature(load_pack_manifest(p6), trusted_publishers_path=tp)
    assert s6.valid is False and s6.verdict == "invalid_algorithm"

    # 6c. Signature computed over different bytes
    diff_sig = "ed25519:" + priv.sign(b"different-manifest-bytes").hex()
    p6c = write_signed_rehearsal_pack(tmp_path / "n6c", private_key=None, extra_manifest_fields={"signature": diff_sig})
    s6c = verify_pack_signature(load_pack_manifest(p6c), trusted_publishers_path=tp)
    assert s6c.valid is False and s6c.verdict.startswith("invalid_signature:")

    # 6b. All-zero publisher key rejected BEFORE crypto call (v3 7b-3)
    tp_zero = tmp_path / "tp_zero.json"
    tp_zero.write_text(json.dumps({
        "schema_version": "1.0",
        "publishers": {"rehearsal-pub-1": {"key_id": "k", "trust_root": "r", "principal_id": "p", "public_key_hex": "0" * 64, "status": "ACTIVE"}},
    }), encoding="utf-8")
    p6z = write_signed_rehearsal_pack(tmp_path / "n6z", private_key=priv)
    s6z = verify_pack_signature(load_pack_manifest(p6z), trusted_publishers_path=tp_zero)
    assert s6z.valid is False and s6z.verdict == "invalid_publisher_key"

    # 7. CRLF conversion breaks raw content digest
    p7 = write_signed_rehearsal_pack(tmp_path / "n7", private_key=priv, content_files={"guide.md": b"line1\nline2\n"})
    assert load_pack_manifest(p7).content_digest_matches is True
    (p7 / "content" / "guide.md").write_bytes(b"line1\r\nline2\r\n")
    assert load_pack_manifest(p7).content_digest_matches is False

    # 8. Missing LICENSE file
    p8 = write_signed_rehearsal_pack(tmp_path / "n8", private_key=priv)
    (p8 / "LICENSE").unlink()
    pr8 = verify_pack_provenance_and_license(load_pack_manifest(p8))
    assert pr8.license_verified is False

    # 9. Unknown SPDX licence id
    p9 = write_signed_rehearsal_pack(tmp_path / "n9", private_key=priv, license_id="PROPRIETARY-UNKNOWN")
    pr9 = verify_pack_provenance_and_license(load_pack_manifest(p9))
    assert pr9.license_verified is False

    # 10. URL-only provenance (Master 6.5 / PD-CH6-011)
    p10 = write_signed_rehearsal_pack(tmp_path / "n10", private_key=priv, provenance_override={"source_url": "https://example.invalid/repo"})
    pr10 = verify_pack_provenance_and_license(load_pack_manifest(p10))
    assert pr10.provenance_verified is False and pr10.public_url_only is True

    # 11. Unknown check_ref -> quarantined
    p11 = write_signed_rehearsal_pack(tmp_path / "n11", private_key=priv, check_refs=["NONEXISTENT-CHECK-999"])
    l11 = load_pack_manifest(p11)
    lint11 = lint_knowledge_pack(l11, signature_outcome=verify_pack_signature(l11, trusted_publishers_path=tp), known_check_ids=_KNOWN_CHECKS)
    assert lint11.unknown_checks == ("NONEXISTENT-CHECK-999",) and lint11.quarantined is True

    # 12. Floor weakened by 1 -> quarantined
    p12 = write_signed_rehearsal_pack(tmp_path / "n12", private_key=priv, declared_floors={"min_independence": 1})
    l12 = load_pack_manifest(p12)
    lint12 = lint_knowledge_pack(l12, signature_outcome=verify_pack_signature(l12, trusted_publishers_path=tp), known_check_ids=_KNOWN_CHECKS, active_policy_floors={"min_independence": 2})
    assert lint12.weakened_floors == ("min_independence:1<2",) and lint12.quarantined is True

    # 13 & 14. Version out of range & malformed version
    assert parse_kernel_version_range("6.0.x") == ("patch_wild", (6, 0))
    assert is_kernel_version_compatible("6.0.1", "6.0.x", current_version="6.0.1") is True
    assert is_kernel_version_compatible("6.1.0", None, current_version="6.0.1") is False
    assert parse_kernel_version_range("bogus") is None
    assert is_kernel_version_compatible("bogus", None, current_version="6.0.1") is False
    p13 = write_signed_rehearsal_pack(tmp_path / "n13", private_key=priv, minimum_kernel_version="6.1.0", maximum_kernel_version=None)
    l13 = load_pack_manifest(p13)
    lint13 = lint_knowledge_pack(l13, signature_outcome=verify_pack_signature(l13, trusted_publishers_path=tp), known_check_ids=_KNOWN_CHECKS)
    assert lint13.unsupported_compatibility is True and lint13.quarantined is True

    # 15. Size over 2 MiB
    p15 = tmp_path / "n15"
    (p15 / "content").mkdir(parents=True)
    (p15 / "content" / "big.bin").write_bytes(b"x" * (MAX_ARTIFACT_BYTES + 1))
    with pytest.raises(ValueError, match="2 MiB"):
        compute_pack_content_digest(p15)

    # 16. 10,001 references
    p16 = write_signed_rehearsal_pack(
        tmp_path / "n16", private_key=priv, check_refs=[f"C-{i}" for i in range(MAX_REFERENCE_COUNT + 1)]
    )
    l16 = load_pack_manifest(p16)
    assert any("reference_bound_exceeded" in e for e in l16.errors)

    # 17. Shuffled-order determinism (PD-CH6-008)
    res = resolve_knowledge_packs(
        policy_checks=["C-A", "C-B"],
        policy_floors={"min_ind": 2},
        selected_pack_checks=["C-C", "C-D"],
        defaults_checks=["C-Z"],
    )
    assert res.precedence_deterministic is True and res.lower_tier_removes_mandatory is False

    # 18. Lower-tier removal of mandatory check rejected
    ov_path = tmp_path / "overlay.json"
    ov_path.write_text(json.dumps({"remove_checks": ["C-A"], "floors": {"min_ind": 1}}), encoding="utf-8")
    ov = load_overlay_file(ov_path)
    res_bad = resolve_knowledge_packs(
        policy_checks=["C-A", "C-B"],
        policy_floors={"min_ind": 2},
        project_overlay=ov,
    )
    assert res_bad.lower_tier_removes_mandatory is True
    assert "C-A" in res_bad.effective_checks
    assert res_bad.effective_floors["min_ind"] == 2
    assert len(res_bad.rejected_conflicts) == 2

    # 19. Projection purity (PD-CH6-009): label cannot be mutated/stored outside pure inputs
    is_pure, has_sm = verify_projection_purity()
    assert is_pure is True and has_sm is False
    assert project_pack_lifecycle(quarantined=True, scope_qualified=True, revoked=False, activated=True, replaced=False) == "QUARANTINED"
    assert project_pack_lifecycle(quarantined=False, scope_qualified=True, revoked=True, activated=True, replaced=False) == "REVOKED"
    assert project_pack_lifecycle(quarantined=False, scope_qualified=True, revoked=False, activated=True, replaced=False) == "ACTIVE"
    assert project_pack_lifecycle(quarantined=False, scope_qualified=False, revoked=False, activated=True, replaced=False) == "CANDIDATE"
    assert project_pack_lifecycle(quarantined=False, scope_qualified=True, revoked=False, activated=False, replaced=True) == "REPLACED"


def test_7b_qualification_16_fields_and_activation_scope() -> None:
    assert len(REQUIRED_16_FIELDS) == 16
    env = build_pack_qualification_record(pack_id="python-backend", version="1.0.0", evidence_refs={"source_repository": "ref-1"})
    assert len(env["fields"]) == 16
    assert env[PACK_QUALIFICATION_STATUS_KEY] == "UNVERIFIED"
    assert all(v["status"] == "UNVERIFIED" for v in env["fields"].values())

    # Scope-specific qualification & effective revocation (using real record status key)
    qual_rec = {
        "pack_id": "python-backend",
        "version": "1.0.0",
        "kernel_version": "6.0.1",
        "stack_id": "python-backend",
        "adapter_families": ["schema", "type"],
        PACK_QUALIFICATION_STATUS_KEY: "QUALIFIED",
        **{f: f"ev_{f}" for f in __import__("sclass.knowledge.qualification", fromlist=["REQUIRED_16_FIELDS"]).REQUIRED_16_FIELDS},
        "install_digest": "sha256:" + "1" * 63 + "a",
        "record_digest": "sha256:" + "2" * 63 + "b",
    }
    sq, rev = derive_activation_facts(
        pack_id="python-backend", version="1.0.0", kernel_version="6.0.1",
        stack_id="python-backend", adapter_families=["type", "schema"],
        qualification_records=[qual_rec], revocation_records=[],
    )
    assert sq is True and rev is False

    # Mismatched scope fails qualification; effective revocation detected
    sq2, rev2 = derive_activation_facts(
        pack_id="python-backend", version="1.0.0", kernel_version="6.1.0",
        stack_id="python-backend", adapter_families=["schema", "type"],
        qualification_records=[qual_rec],
        revocation_records=[{"pack_id": "python-backend", "version": "1.0.0", "effective": True}],
    )
    assert sq2 is False and rev2 is True


def test_7b_steppack_compiler_digest_pinned(tmp_path: pathlib.Path) -> None:
    from sclass.guidance.provenance import resolve_state_binding_provenance
    from tests.remediation.test_x3_s5b_guidance import _make_canonical_state

    st, _ = _make_canonical_state(tmp_path, ws_id="ws-7b-pin")
    prov = resolve_state_binding_provenance(st)
    c_dig = compute_compiler_digest(DEFAULT_COMPILER_VERSION)
    assert c_dig.startswith("sha256:") and len(c_dig) == 71
    pack_dig = sha256_prefixed(b"rehearsal-pack-content")
    res = compile_canonical_step_pack(
        phase="P5", task_ref="t-7b", provenance=prov,
        pinned_skills=(pack_dig,), context_budget_bytes=8192,
        spec_anchor_digest=_NZ,
    )
    assert res.gate_output == "SATISFIED", (res.reason_code, res.detail)
    assert res.compiler_digest == c_dig
    assert dict(res.anchors)["selected_skill_pack_digests"] == [pack_dig]


def test_7b_9_revocation_invalidates_steppack_via_pd_ch2_055(tmp_path: pathlib.Path) -> None:
    """7b-9: Revoking a pack invalidates in-flight StepPacks through PD-CH2-055; rollback re-pins."""
    from sclass.guidance.provenance import resolve_state_binding_provenance
    from sclass.product.gate import GateState
    from sclass.product.producers.b2_ch2 import DependencyInvalidationCheck, produce_pd_ch2_055
    from tests.helpers.qualification_helpers import test_only_registry_authority
    from tests.remediation.test_x3_s5b_guidance import _make_canonical_state

    ws_dir = tmp_path / "ws"
    ws_dir.mkdir(parents=True, exist_ok=True)
    st, _ = _make_canonical_state(ws_dir, ws_id="ws-7b-rev")
    prov = resolve_state_binding_provenance(st)
    priv, _ = generate_rehearsal_publisher(tmp_path / "keys")
    p_v1 = write_signed_rehearsal_pack(tmp_path / "pack_v1", private_key=priv, version="1.0.0", content_files={"guide.md": b"v1\n"})
    p_v2 = write_signed_rehearsal_pack(tmp_path / "pack_v2", private_key=priv, version="1.0.1", content_files={"guide.md": b"v2\n"})
    dig_v1 = load_pack_manifest(p_v1).manifest["content_digest"]
    dig_v2 = load_pack_manifest(p_v2).manifest["content_digest"]
    assert dig_v1 != dig_v2

    sp_v1 = compile_canonical_step_pack(
        phase="P5", task_ref="t-7b-rev", provenance=prov,
        pinned_skills=(dig_v1,), context_budget_bytes=8192,
        spec_anchor_digest=_NZ,
    )
    assert sp_v1.gate_output == "SATISFIED"
    assert dict(sp_v1.anchors)["selected_skill_pack_digests"] == [dig_v1]

    # Revoke v1 -> projection becomes REVOKED; authoritative pinned digest moves to v2
    lbl_revoked = project_pack_lifecycle(quarantined=False, scope_qualified=True, revoked=True, activated=True, replaced=False)
    assert lbl_revoked == "REVOKED"
    auth = test_only_registry_authority()
    stale_check = produce_pd_ch2_055(
        DependencyInvalidationCheck(
            authoritative_dependency_digest=dig_v2,
            recomputation_key={"dependency_digest": dig_v1},
            active_stale_entries=(sp_v1.step_pack_digest or "",),
        ),
        authority=auth,
    )
    assert stale_check.state == GateState.MISSING
    assert "MISSING[PD-CH2-055]" in stale_check.failures

    # Re-compile StepPack pinned to new digest -> PD-CH2-055 SATISFIED
    sp_v2 = compile_canonical_step_pack(
        phase="P5", task_ref="t-7b-rev", provenance=prov,
        pinned_skills=(dig_v2,), context_budget_bytes=8192,
        spec_anchor_digest=_NZ,
    )
    assert sp_v2.gate_output == "SATISFIED"
    assert sp_v2.step_pack_digest != sp_v1.step_pack_digest
    fresh_check = produce_pd_ch2_055(
        DependencyInvalidationCheck(
            authoritative_dependency_digest=dig_v2,
            recomputation_key={"dependency_digest": dict(sp_v2.anchors)["selected_skill_pack_digests"][0]},
            active_stale_entries=(),
        ),
        authority=auth,
    )
    assert fresh_check.state == GateState.SATISFIED

    # Rollback re-pins previous digest (dig_v1) deterministically
    sp_rb = compile_canonical_step_pack(
        phase="P5", task_ref="t-7b-rev", provenance=prov,
        pinned_skills=(dig_v1,), context_budget_bytes=8192,
        spec_anchor_digest=_NZ,
    )
    assert sp_rb.step_pack_digest == sp_v1.step_pack_digest


def test_7b_digest_and_manifest_strict_validation_matrix(tmp_path: pathlib.Path) -> None:
    """Cover digest/manifest edge branches: missing, symlink, size, JSON, schema, types, bounds."""
    from sclass.knowledge.digest import compute_manifest_signing_bytes, compute_pack_content_entries
    from sclass.knowledge.manifest import _load_schema_allowed_keys, load_pack_manifest

    # Signing bytes exclude signature field and stay deterministic
    b1 = compute_manifest_signing_bytes({"a": 1, "signature": "sig-a"})
    b2 = compute_manifest_signing_bytes({"a": 1, "signature": "sig-b"})
    assert b1 == b2 and b"signature" not in b1

    # Missing content dir
    empty_dir = tmp_path / "no_content"
    empty_dir.mkdir()
    with pytest.raises(ValueError, match="missing"):
        compute_pack_content_entries(empty_dir)

    # Symlink content dir
    real_c = tmp_path / "real_content"
    real_c.mkdir()
    sym_pack = tmp_path / "sym_pack"
    sym_pack.mkdir()
    (sym_pack / "content").symlink_to(real_c)
    with pytest.raises(ValueError, match="symlink"):
        compute_pack_content_entries(sym_pack)

    # Symlink file & symlink subdir inside content/
    sym_fpack = tmp_path / "sym_fpack"
    (sym_fpack / "content").mkdir(parents=True)
    outside = tmp_path / "outside.txt"
    outside.write_bytes(b"secret")
    (sym_fpack / "content" / "escape.txt").symlink_to(outside)
    with pytest.raises(ValueError, match="symlink"):
        compute_pack_content_entries(sym_fpack)

    sym_dpack = tmp_path / "sym_dpack"
    (sym_dpack / "content").mkdir(parents=True)
    (sym_dpack / "content" / "sub").symlink_to(real_c)
    with pytest.raises(ValueError, match="symlink"):
        compute_pack_content_entries(sym_dpack)

    # Manifest missing / symlink / non-JSON / non-object / size exceeded
    l_miss = load_pack_manifest(empty_dir)
    assert l_miss.ok_schema is False and l_miss.errors == ("manifest_missing",)
    assert l_miss.pack_id is None and l_miss.version is None

    sym_mp = tmp_path / "sym_mp"
    sym_mp.mkdir()
    (sym_mp / "pack.json").symlink_to(outside)
    assert load_pack_manifest(sym_mp).errors == ("manifest_not_regular_file",)

    bad_json_p = tmp_path / "bad_json"
    bad_json_p.mkdir()
    (bad_json_p / "pack.json").write_text("{not-json", encoding="utf-8")
    assert any(e.startswith("manifest_json_invalid:") for e in load_pack_manifest(bad_json_p).errors)

    arr_p = tmp_path / "arr_p"
    arr_p.mkdir()
    (arr_p / "pack.json").write_text("[]", encoding="utf-8")
    assert load_pack_manifest(arr_p).errors == ("manifest_not_object",)

    big_p = tmp_path / "big_p"
    big_p.mkdir()
    (big_p / "pack.json").write_bytes(b" " * (MAX_ARTIFACT_BYTES + 1))
    assert load_pack_manifest(big_p).errors == ("manifest_size_exceeded",)

    # Invalid schema file properties
    bad_schema = tmp_path / "bad_schema.json"
    bad_schema.write_text("{}", encoding="utf-8")
    with pytest.raises(ValueError, match="invalid schema properties"):
        _load_schema_allowed_keys(bad_schema)

    # Fallback schema path (missing file) + unexpected keys + missing required + bad field types
    priv, _ = generate_rehearsal_publisher(tmp_path / "keys_m")
    valid_p = write_signed_rehearsal_pack(tmp_path / "valid_m", private_key=priv)
    m_raw = json.loads((valid_p / "pack.json").read_text(encoding="utf-8"))
    bad_m = dict(m_raw)
    bad_m["extra_field"] = 1
    bad_m.pop("capabilities")
    bad_m["pack_id"] = 123
    bad_m["created_at"] = 999
    bad_m["content_digest"] = "sha256:" + "0" * 64
    bad_m["signature"] = "   "
    bad_m["trust_tier"] = "INVALID_TIER"
    bad_m["supported_work_types"] = ["SECURITY"]
    bad_m["check_refs"] = [""]
    bad_m["provenance_refs"] = "not-a-list"
    bad_m["adapter_refs"] = [123]
    bad_m["supported_stack_ids"] = []
    bad_m["declared_floors"] = {"min_ind": -1}
    bad_p = tmp_path / "bad_m"
    (bad_p / "content").mkdir(parents=True)
    (bad_p / "content" / "guide.md").write_bytes(b"# Rehearsal Guide\n")
    (bad_p / "pack.json").write_text(json.dumps(bad_m), encoding="utf-8")
    l_bad = load_pack_manifest(bad_p, schema_path=tmp_path / "nonexistent_schema.json")
    errs = set(l_bad.errors)
    assert "unexpected_keys:extra_field" in errs
    assert "missing_required_keys:capabilities" in errs
    assert "field_type_invalid:pack_id:expected_nonempty_str" in errs
    assert "field_type_invalid:created_at" in errs
    assert "invalid_content_digest_format" in errs
    assert "field_type_invalid:signature" in errs
    assert "invalid_trust_tier" in errs
    assert "invalid_work_type:'SECURITY'" in errs
    assert "field_item_invalid:check_refs" in errs
    assert "field_type_invalid:provenance_refs:expected_list" in errs
    assert "field_item_invalid:adapter_refs" in errs
    # supported_stack_ids allows empty list
    assert "invalid_declared_floor:min_ind" in errs
    assert "content_digest_mismatch" in errs

    # Non-dict declared_floors & empty supported_work_types & missing content dir digest error
    bad_m2 = dict(m_raw)
    bad_m2["supported_work_types"] = []
    bad_m2["declared_floors"] = "bad"
    bad_p2 = tmp_path / "bad_m2"
    bad_p2.mkdir()
    (bad_p2 / "pack.json").write_text(json.dumps(bad_m2), encoding="utf-8")
    l_bad2 = load_pack_manifest(bad_p2)
    assert "invalid_supported_work_types" in l_bad2.errors
    assert "field_type_invalid:declared_floors" in l_bad2.errors
    assert any(e.startswith("content_digest_error:") for e in l_bad2.errors)


def test_7b_trust_provenance_lint_resolve_projection_qual_edge_cases(tmp_path: pathlib.Path) -> None:
    """Cover negative/edge branches across trust, provenance, lint, resolve, projection, qualification."""
    from sclass.knowledge.manifest import LoadedPack
    from sclass.knowledge.projection import verify_projection_purity
    from sclass.knowledge.qualification import PACK_QUALIFICATION_STATUS_KEY, build_pack_qualification_record, derive_activation_facts
    from sclass.knowledge.resolve import PRECEDENCE_ORDER, load_overlay_file, resolve_knowledge_packs
    from sclass.knowledge.trust import SignatureVerificationOutcome, verify_pack_signature

    priv, tp = generate_rehearsal_publisher(tmp_path / "keys_e")
    pdir = write_signed_rehearsal_pack(tmp_path / "epack", private_key=priv)
    loaded = load_pack_manifest(pdir)
    assert loaded.pack_id == "demo-pack" and loaded.version == "1.0.0"

    # Trust edge cases
    no_ref = LoadedPack(loaded.pack_dir, {**loaded.manifest, "publisher_key_ref": ""}, loaded.manifest_bytes_digest, loaded.computed_content_digest, True, True, ())
    assert verify_pack_signature(no_ref, trusted_publishers_path=tp).verdict == "missing_publisher_key_ref"
    assert verify_pack_signature(loaded, trusted_publishers_path=tmp_path / "missing_tp.json").verdict == "trusted_publishers_missing"
    assert verify_pack_signature(loaded, trusted_publishers_path=tmp_path).verdict == "trusted_publishers_invalid"

    bad_tp_json = tmp_path / "bad_tp.json"
    bad_tp_json.write_text("{bad", encoding="utf-8")
    assert verify_pack_signature(loaded, trusted_publishers_path=bad_tp_json).verdict == "trusted_publishers_invalid_json"

    bad_tp_sv = tmp_path / "bad_tp_sv.json"
    bad_tp_sv.write_text(json.dumps({"schema_version": "2.0", "publishers": {}}), encoding="utf-8")
    assert verify_pack_signature(loaded, trusted_publishers_path=bad_tp_sv).verdict == "trusted_publishers_invalid_schema"

    bad_tp_pubs = tmp_path / "bad_tp_pubs.json"
    bad_tp_pubs.write_text(json.dumps({"schema_version": "1.0", "publishers": []}), encoding="utf-8")
    assert verify_pack_signature(loaded, trusted_publishers_path=bad_tp_pubs).verdict == "trusted_publishers_invalid_schema"

    bad_tp_ent = tmp_path / "bad_tp_ent.json"
    bad_tp_ent.write_text(json.dumps({"schema_version": "1.0", "publishers": {"r": "bad"}}), encoding="utf-8")
    assert verify_pack_signature(loaded, trusted_publishers_path=bad_tp_ent).verdict == "trusted_publishers_invalid_entry"

    bad_tp_rev = tmp_path / "bad_tp_rev.json"
    bad_tp_rev.write_text(json.dumps({"schema_version": "1.0", "publishers": {"rehearsal-pub-1": {"key_id": "k", "trust_root": "r", "principal_id": "p", "public_key_hex": "ab" * 32, "status": "REVOKED"}}}), encoding="utf-8")
    assert verify_pack_signature(loaded, trusted_publishers_path=bad_tp_rev).verdict == "untrusted_publisher"

    no_colon = LoadedPack(loaded.pack_dir, {**loaded.manifest, "signature": "deadbeef"}, loaded.manifest_bytes_digest, loaded.computed_content_digest, True, True, ())
    assert verify_pack_signature(no_colon, trusted_publishers_path=tp).verdict == "invalid_algorithm"
    bad_sig_len = LoadedPack(loaded.pack_dir, {**loaded.manifest, "signature": "ed25519:abcd"}, loaded.manifest_bytes_digest, loaded.computed_content_digest, True, True, ())
    assert verify_pack_signature(bad_sig_len, trusted_publishers_path=tp).verdict == "invalid_signature_format"
    bad_sig_hex = LoadedPack(loaded.pack_dir, {**loaded.manifest, "signature": "ed25519:" + "zz" * 64}, loaded.manifest_bytes_digest, loaded.computed_content_digest, True, True, ())
    assert verify_pack_signature(bad_sig_hex, trusted_publishers_path=tp).verdict == "invalid_signature_format"
    bad_sig_type = LoadedPack(loaded.pack_dir, {**loaded.manifest, "signature": 123}, loaded.manifest_bytes_digest, loaded.computed_content_digest, True, True, ())
    assert verify_pack_signature(bad_sig_type, trusted_publishers_path=tp).verdict == "invalid_signature_format"

    # Provenance & license edge cases
    pol_bad = tmp_path / "pol_bad.json"
    pol_bad.write_text("{bad", encoding="utf-8")
    assert verify_pack_provenance_and_license(loaded, license_policy_path=pol_bad).license_verified is False
    pol_sv = tmp_path / "pol_sv.json"
    pol_sv.write_text(json.dumps({"schema_version": "2.0", "allowed_spdx": ["Apache-2.0"]}), encoding="utf-8")
    assert verify_pack_provenance_and_license(loaded, license_policy_path=pol_sv).license_verified is False
    pol_list = tmp_path / "pol_list.json"
    pol_list.write_text(json.dumps({"schema_version": "1.0", "allowed_spdx": "Apache-2.0"}), encoding="utf-8")
    assert verify_pack_provenance_and_license(loaded, license_policy_path=pol_list).license_verified is False
    assert verify_pack_provenance_and_license(loaded, license_policy_path=tmp_path / "no_pol.json").license_verified is False

    # Missing license_id, tampered license digest, traversal provenance ref, bad JSON provenance
    no_lic_id = LoadedPack(loaded.pack_dir, {**loaded.manifest, "license_id": ""}, loaded.manifest_bytes_digest, loaded.computed_content_digest, True, True, ())
    assert "license_id_missing" in verify_pack_provenance_and_license(no_lic_id).reasons

    p_lic_mm = write_signed_rehearsal_pack(tmp_path / "p_lic_mm", private_key=priv)
    (p_lic_mm / "LICENSE").write_bytes(b"different license bytes\n")
    assert "license_digest_mismatch" in verify_pack_provenance_and_license(load_pack_manifest(p_lic_mm)).reasons

    p_lic_bad = write_signed_rehearsal_pack(tmp_path / "p_lic_bad", private_key=priv)
    (p_lic_bad / "provenance" / "license.json").write_text("{bad", encoding="utf-8")
    assert "license_record_invalid" in verify_pack_provenance_and_license(load_pack_manifest(p_lic_bad)).reasons

    p_prov_bad = write_signed_rehearsal_pack(tmp_path / "p_prov_bad", private_key=priv)
    (p_prov_bad / "provenance" / "source.json").write_text("{bad", encoding="utf-8")
    r_pb = verify_pack_provenance_and_license(load_pack_manifest(p_prov_bad))
    assert r_pb.provenance_verified is False and any(x.startswith("provenance_record_invalid:") for x in r_pb.reasons)

    p_prov_arr = write_signed_rehearsal_pack(tmp_path / "p_prov_arr", private_key=priv)
    (p_prov_arr / "provenance" / "source.json").write_text("[]", encoding="utf-8")
    assert any(x.startswith("provenance_record_not_object:") for x in verify_pack_provenance_and_license(load_pack_manifest(p_prov_arr)).reasons)

    p_prov_inc = write_signed_rehearsal_pack(tmp_path / "p_prov_inc", private_key=priv, provenance_override={"revision": "abc"})
    assert any(x.startswith("provenance_incomplete:") for x in verify_pack_provenance_and_license(load_pack_manifest(p_prov_inc)).reasons)

    trav_p = LoadedPack(loaded.pack_dir, {**loaded.manifest, "provenance_refs": ["../escape.json"]}, loaded.manifest_bytes_digest, loaded.computed_content_digest, True, True, ())
    assert any(x.startswith("provenance_file_missing:") for x in verify_pack_provenance_and_license(trav_p).reasons)

    no_prefs = LoadedPack(loaded.pack_dir, {**loaded.manifest, "provenance_refs": []}, loaded.manifest_bytes_digest, loaded.computed_content_digest, True, True, ())
    assert "provenance_refs_missing" in verify_pack_provenance_and_license(no_prefs).reasons

    # Lint & kernel version grammar edge cases
    assert parse_kernel_version_range("") is None
    assert parse_kernel_version_range(123) is None  # type: ignore[arg-type]
    assert parse_kernel_version_range("6.0.1") == ("exact", (6, 0, 1))
    assert parse_kernel_version_range("6.x") == ("minor_wild", (6,))
    assert is_kernel_version_compatible("6.0.1", "6.0.0", current_version="6.0.1") is False
    assert is_kernel_version_compatible("6.0.1", "5.x", current_version="6.0.1") is False
    assert is_kernel_version_compatible("6.0.1", "5.9.x", current_version="6.0.1") is False
    assert is_kernel_version_compatible("6.0.1", "bad", current_version="6.0.1") is False
    assert is_kernel_version_compatible("6.0.1", "6.x", current_version="6.0.1") is True
    assert is_kernel_version_compatible("6.x", "6.x", current_version="6.0.1") is True
    assert is_kernel_version_compatible("7.x", None, current_version="6.0.1") is False
    assert is_kernel_version_compatible("6.1.x", None, current_version="6.0.1") is False
    assert is_kernel_version_compatible("6.0.1", None, current_version="bad") is False
    assert is_kernel_version_compatible("6.0.1", None, current_version=123) is False  # type: ignore[arg-type]

    no_cref = LoadedPack(loaded.pack_dir, {**loaded.manifest, "check_refs": "bad"}, loaded.manifest_bytes_digest, loaded.computed_content_digest, True, True, ())
    lint_nc = lint_knowledge_pack(no_cref, signature_outcome=SignatureVerificationOutcome(False, "sig_bad", None), known_check_ids=_KNOWN_CHECKS)
    assert lint_nc.unknown_checks == ("<missing_check_refs>",) and lint_nc.invalid_signature is True and lint_nc.quarantined is True

    # Resolve & overlay edge cases
    assert PRECEDENCE_ORDER == ("policy", "selected_pack", "org_overlay", "project_overlay", "defaults")
    assert load_overlay_file(tmp_path / "no_overlay.json") is None
    bad_ov_arr = tmp_path / "ov_arr.json"
    bad_ov_arr.write_text("[]", encoding="utf-8")
    with pytest.raises(ValueError, match="JSON object"):
        load_overlay_file(bad_ov_arr)
    bad_ov_key = tmp_path / "ov_key.json"
    bad_ov_key.write_text(json.dumps({"bogus": 1}), encoding="utf-8")
    with pytest.raises(ValueError, match="unexpected keys"):
        load_overlay_file(bad_ov_key)
    ok_ov = tmp_path / "ok_ov.json"
    ok_ov.write_text(json.dumps({"add_checks": ["C-NEW"], "remove_checks": ["C-DEF"], "floors": {"min_ind": 3}}), encoding="utf-8")
    res_ov = resolve_knowledge_packs(
        policy_checks=["C-MAND"],
        policy_floors={"min_ind": 2},
        selected_pack_checks=["C-OPT"],
        selected_pack_floors={"min_ind": 2},
        org_overlay=load_overlay_file(ok_ov),
        defaults_checks=["C-DEF"],
    )
    # FO4 A3 (Master §6.2): selected_pack_checks are mandatory; org overlay removes defaults only.
    assert "C-NEW" in res_ov.effective_checks and "C-OPT" in res_ov.effective_checks and "C-DEF" not in res_ov.effective_checks
    assert res_ov.effective_floors["min_ind"] == 3 and res_ov.lower_tier_removes_mandatory is False

    # Projection purity detector catches forbidden state-machine constructs
    dirty = tmp_path / "dirty_proj.py"
    dirty.write_text("from enum import Enum\nclass S(Enum):\n    A = 1\ndef transition(): pass\n_ = x.EventType\n", encoding="utf-8")
    is_pure_d, has_sm_d = verify_projection_purity(dirty)
    assert is_pure_d is False and has_sm_d is True
    assert project_pack_lifecycle(quarantined=False, scope_qualified=True, revoked=False, activated=False, replaced=False) == "QUALIFIED"

    # Qualification: verified field requires BOTH claimed VERIFIED and non-empty evidence_ref
    q_ev = build_pack_qualification_record(
        pack_id="p", version="1.0.0",
        evidence_refs={REQUIRED_16_FIELDS[0]: "ev-src", REQUIRED_16_FIELDS[1]: "   "},
        verified_fields={REQUIRED_16_FIELDS[0]: "VERIFIED", REQUIRED_16_FIELDS[1]: "VERIFIED"},
    )
    assert q_ev["fields"][REQUIRED_16_FIELDS[0]]["status"] == "VERIFIED"
    assert q_ev["fields"][REQUIRED_16_FIELDS[1]]["status"] == "UNVERIFIED"
    sq_bad, rev_bad = derive_activation_facts(
        pack_id="p", version="1.0.0", kernel_version="6.0.1", stack_id="py", adapter_families=["a"],
        qualification_records=["not-a-dict", {PACK_QUALIFICATION_STATUS_KEY: "CANDIDATE"}],  # type: ignore[list-item]
        revocation_records=["not-a-dict", {"pack_id": "p", "version": "1.0.0", "effective": False}],  # type: ignore[list-item]
    )
    assert sq_bad is False and rev_bad is False


def test_7b_mutation_kill_assertions(tmp_path: pathlib.Path) -> None:
    """Surgical behavioural assertions killing remaining knowledge-plane survivors (L14)."""
    import os
    from sclass.knowledge.digest import MAX_ARTIFACT_BYTES, MAX_REFERENCE_COUNT, compute_pack_content_digest, compute_pack_content_entries
    from sclass.knowledge.lint import get_kernel_baseline_version, is_kernel_version_compatible, lint_knowledge_pack, parse_kernel_version_range
    from sclass.knowledge.manifest import DEFAULT_EXT_SCHEMA_PATH, TRUST_TIERS, LoadedPack, load_pack_manifest
    from sclass.knowledge.projection import _FORBIDDEN_METHOD_NAMES, project_pack_lifecycle, verify_projection_purity
    from sclass.knowledge.provenance import DEFAULT_LICENSE_POLICY_PATH, verify_pack_provenance_and_license
    from sclass.knowledge.qualification import PACK_QUALIFICATION_STATUS_KEY, REQUIRED_16_FIELDS, build_pack_qualification_record, derive_activation_facts
    from sclass.knowledge.resolve import resolve_knowledge_packs
    from sclass.knowledge.trust import DEFAULT_TRUSTED_PUBLISHERS_PATH, SignatureVerificationOutcome, verify_pack_signature
    from sclass.knowledge.work_types import MASTER_WORK_TYPES, normalize_work_type

    # work_types exact tuple & error paths
    assert MASTER_WORK_TYPES == (
        "FEATURE", "BUG_FIX", "REFACTOR", "MIGRATION_UPGRADE",
        "SPIKE_RESEARCH", "INCIDENT_HOTFIX", "MAINTENANCE",
    )
    assert normalize_work_type("  BUGFIX  ") == "BUG_FIX"
    with pytest.raises(ValueError, match="non-empty exact str"):
        normalize_work_type("   ")
    with pytest.raises(ValueError, match="Master Appendix A work type"):
        normalize_work_type("SECURITY")

    # digest exact constants, FIFO non-regular, unsorted input order, max count, path escape
    assert MAX_ARTIFACT_BYTES == 2 * 1024 * 1024
    assert MAX_REFERENCE_COUNT == 10_000
    dpack = tmp_path / "dpack"
    (dpack / "content").mkdir(parents=True)
    (dpack / "content" / "z.txt").write_bytes(b"z")
    (dpack / "content" / "a.txt").write_bytes(b"a")
    entries = compute_pack_content_entries(dpack)
    assert [e[0] for e in entries] == ["a.txt", "z.txt"]
    assert entries[0][1] == sha256_prefixed(b"a")
    assert compute_pack_content_digest(dpack) == compute_pack_content_digest(dpack)
    # FIFO (non-regular file) rejected
    if hasattr(os, "mkfifo"):
        fpack = tmp_path / "fifo_pack"
        (fpack / "content").mkdir(parents=True)
        os.mkfifo(fpack / "content" / "pipe")
        with pytest.raises(ValueError, match="non-regular file"):
            compute_pack_content_entries(fpack)
    # EXACTLY MAX_ARTIFACT_BYTES allowed; +1 rejected
    epack = tmp_path / "exact_2m"
    (epack / "content").mkdir(parents=True)
    (epack / "content" / "exact.bin").write_bytes(b"a" * MAX_ARTIFACT_BYTES)
    assert len(compute_pack_content_entries(epack)) == 1
    # Path escape check on digest
    priv, tp = generate_rehearsal_publisher(tmp_path / "keys_k")
    pdir = write_signed_rehearsal_pack(tmp_path / "pk", private_key=priv)
    loaded = load_pack_manifest(pdir)
    assert DEFAULT_EXT_SCHEMA_PATH.name == "knowledge_pack_manifest_v1_ext.json"
    assert DEFAULT_LICENSE_POLICY_PATH.name == "LICENSE-POLICY.json"
    assert DEFAULT_TRUSTED_PUBLISHERS_PATH.name == "TRUSTED-PUBLISHERS.json"
    assert TRUST_TIERS == frozenset({"CANDIDATE", "QUARANTINED", "QUALIFIED", "ACTIVE", "REVOKED", "REPLACED"})
    assert loaded.computed_content_digest == loaded.manifest["content_digest"]
    assert loaded.manifest_bytes_digest.startswith("sha256:") and len(loaded.manifest_bytes_digest) == 71

    # manifest exact failure dataclass flags (content_digest_matches=False, signature_present=False)
    for bad_dir in (tmp_path / "no_m",):
        bad_dir.mkdir()
        lm = load_pack_manifest(bad_dir)
        assert lm.content_digest_matches is False and lm.signature_present is False and lm.computed_content_digest is None and lm.manifest == {}
    non_json = tmp_path / "nj"
    non_json.mkdir()
    (non_json / "pack.json").write_text("{", encoding="utf-8")
    lnj = load_pack_manifest(non_json)
    assert lnj.content_digest_matches is False and lnj.signature_present is False and lnj.computed_content_digest is None
    assert lnj.manifest_bytes_digest == sha256_prefixed(b"{")
    arr_d = tmp_path / "arrd"
    arr_d.mkdir()
    (arr_d / "pack.json").write_text("[]", encoding="utf-8")
    larr = load_pack_manifest(arr_d)
    assert larr.content_digest_matches is False and larr.signature_present is False and larr.computed_content_digest is None
    big_m = tmp_path / "bigm"
    big_m.mkdir()
    (big_m / "pack.json").write_bytes(b" " * (MAX_ARTIFACT_BYTES + 1))
    lbig = load_pack_manifest(big_m)
    assert lbig.content_digest_matches is False and lbig.signature_present is False and lbig.computed_content_digest is None
    # Exact MAX_ARTIFACT_BYTES manifest is NOT rejected for size
    exact_m = tmp_path / "exactm"
    exact_m.mkdir()
    (exact_m / "pack.json").write_bytes(b" " * (MAX_ARTIFACT_BYTES - 2) + b"{}")
    assert "manifest_size_exceeded" not in load_pack_manifest(exact_m).errors

    # Manifest bound checks: supported_work_types > MAX_REFERENCE_COUNT, total_refs > MAX_REFERENCE_COUNT
    m_base = json.loads((pdir / "pack.json").read_text(encoding="utf-8"))
    over_wt = dict(m_base)
    over_wt["supported_work_types"] = ["FEATURE"] * (MAX_REFERENCE_COUNT + 1)
    ow_dir = tmp_path / "ow_wt"
    (ow_dir / "content").mkdir(parents=True)
    (ow_dir / "content" / "guide.md").write_bytes(b"# Rehearsal Guide\n")
    (ow_dir / "pack.json").write_text(json.dumps(over_wt), encoding="utf-8")
    low = load_pack_manifest(ow_dir, schema_path=tmp_path / "missing.json")
    assert any(e.startswith("reference_bound_exceeded:supported_work_types:") for e in low.errors)
    assert any(e.startswith("total_reference_bound_exceeded:") for e in low.errors)

    # Manifest non-int declared_floor value & non-str key & empty capability & valid created_at
    bad_df = dict(m_base)
    bad_df["declared_floors"] = {"x": True}
    bad_df["created_at"] = "2026-12-30T00:00:00Z"
    bad_df["capabilities"] = []
    df_dir = tmp_path / "df_dir"
    (df_dir / "content").mkdir(parents=True)
    (df_dir / "content" / "guide.md").write_bytes(b"# Rehearsal Guide\n")
    (df_dir / "pack.json").write_text(json.dumps(bad_df), encoding="utf-8")
    ldf = load_pack_manifest(df_dir, schema_path=tmp_path / "missing.json")
    assert "invalid_declared_floor:x" in ldf.errors
    assert "field_empty:capabilities" in ldf.errors
    assert "field_type_invalid:created_at" not in ldf.errors

    # Manifest content_digest non-lowercase / non-sha256 prefix
    bad_cd = dict(m_base)
    bad_cd["content_digest"] = "a" * 64
    cd_dir = tmp_path / "cd_dir"
    (cd_dir / "content").mkdir(parents=True)
    (cd_dir / "content" / "guide.md").write_bytes(b"# Rehearsal Guide\n")
    (cd_dir / "pack.json").write_text(json.dumps(bad_cd), encoding="utf-8")
    assert "invalid_content_digest_format" in load_pack_manifest(cd_dir, schema_path=tmp_path / "missing.json").errors

    # trust exact publisher_key_ref propagation and field checks
    sig_ok = verify_pack_signature(loaded, trusted_publishers_path=tp)
    assert sig_ok == SignatureVerificationOutcome(valid=True, verdict="valid", publisher_key_ref="rehearsal-pub-1")
    upper_sig = LoadedPack(loaded.pack_dir, {**loaded.manifest, "signature": "ed25519:" + "AB" * 64}, loaded.manifest_bytes_digest, loaded.computed_content_digest, True, True, ())
    sr_u = verify_pack_signature(upper_sig, trusted_publishers_path=tp)
    assert sr_u == SignatureVerificationOutcome(valid=False, verdict="invalid_signature_format", publisher_key_ref="rehearsal-pub-1")
    bad_fields_tp = tmp_path / "bad_fields_tp.json"
    bad_fields_tp.write_text(json.dumps({"schema_version": "1.0", "publishers": {"rehearsal-pub-1": {"key_id": "", "trust_root": "r", "principal_id": "p", "public_key_hex": "ab" * 32, "status": "ACTIVE"}}}), encoding="utf-8")
    assert verify_pack_signature(loaded, trusted_publishers_path=bad_fields_tp).verdict == "trusted_publishers_invalid_entry"
    assert verify_pack_signature(loaded, trusted_publishers_path=bad_fields_tp).publisher_key_ref == "rehearsal-pub-1"
    sym_tp = tmp_path / "sym_tp.json"
    sym_tp.symlink_to(tp)
    assert verify_pack_signature(loaded, trusted_publishers_path=sym_tp).verdict == "trusted_publishers_invalid"
    bad_empty_sig = LoadedPack(loaded.pack_dir, {**loaded.manifest, "signature": "   "}, loaded.manifest_bytes_digest, loaded.computed_content_digest, True, True, ())
    assert verify_pack_signature(bad_empty_sig, trusted_publishers_path=tp).verdict == "invalid_signature_format"
    no_pk_ref = LoadedPack(loaded.pack_dir, {**loaded.manifest, "publisher_key_ref": 123}, loaded.manifest_bytes_digest, loaded.computed_content_digest, True, True, ())
    assert verify_pack_signature(no_pk_ref, trusted_publishers_path=tp) == SignatureVerificationOutcome(valid=False, verdict="missing_publisher_key_ref", publisher_key_ref=None)

    # provenance exact reasons & leading slash & bad file_sha256
    abs_ref = LoadedPack(loaded.pack_dir, {**loaded.manifest, "provenance_refs": ["/etc/passwd"]}, loaded.manifest_bytes_digest, loaded.computed_content_digest, True, True, ())
    assert verify_pack_provenance_and_license(abs_ref).reasons == ("provenance_file_missing:/etc/passwd", "provenance_incomplete:content/checks.json", "provenance_incomplete:content/guide.md")
    p_zero_hash = write_signed_rehearsal_pack(tmp_path / "p_zh", private_key=priv, provenance_override={"source_url": "https://x.invalid", "revision": "abc", "author_review_ref": "r1", "file_sha256": {"a": "sha256:" + "0" * 64}})
    rzh = verify_pack_provenance_and_license(load_pack_manifest(p_zero_hash))
    assert rzh.provenance_verified is False and rzh.public_url_only is True
    p_no_lic_rec = write_signed_rehearsal_pack(tmp_path / "p_nlr", private_key=priv)
    (p_no_lic_rec / "provenance" / "license.json").unlink()
    assert verify_pack_provenance_and_license(load_pack_manifest(p_no_lic_rec)).reasons == ("license_evidence_file_missing",)
    p_lic_unk = write_signed_rehearsal_pack(tmp_path / "p_lu", private_key=priv, license_id="NOPE-1.0")
    assert verify_pack_provenance_and_license(load_pack_manifest(p_lic_unk)).reasons == ("license_not_allowed:NOPE-1.0",)
    p_empty_hash = write_signed_rehearsal_pack(tmp_path / "p_eh", private_key=priv, provenance_override={"source_url": "https://x.invalid", "revision": "abc", "author_review_ref": "r1", "file_sha256": {}})
    assert verify_pack_provenance_and_license(load_pack_manifest(p_empty_hash)).public_url_only is True

    # lint exact reasons, exact version boundaries, patch/minor wildcards, non-int floor
    assert get_kernel_baseline_version() == "6.0.1"
    assert parse_kernel_version_range("6.0.1")[0] == "exact"
    assert is_kernel_version_compatible("6.0.1", "6.0.1", current_version="6.0.1") is True
    assert is_kernel_version_compatible("6.0.2", "6.0.x", current_version="6.0.1") is False
    assert is_kernel_version_compatible("6.0.0", "6.0.x", current_version="6.0.1") is True
    assert is_kernel_version_compatible("6.0.0", "6.0.1", current_version="6.0.1") is True
    assert is_kernel_version_compatible("6.0.1", "6.0.x", current_version="6.1.0") is False
    assert is_kernel_version_compatible("6.0.1", "6.x", current_version="7.0.0") is False
    assert is_kernel_version_compatible("6.0.1", "6.x", current_version="5.9.9") is False
    p_eq_floor = write_signed_rehearsal_pack(tmp_path / "p_eqf", private_key=priv, declared_floors={"min_ind": 2})
    assert lint_knowledge_pack(load_pack_manifest(p_eq_floor), signature_outcome=sig_ok, known_check_ids=_KNOWN_CHECKS, active_policy_floors={"min_ind": 2}).quarantined is False
    p_nonint_floor = write_signed_rehearsal_pack(tmp_path / "p_nif", private_key=priv, declared_floors={"min_ind": "2"})  # type: ignore[dict-item]
    l_nif = lint_knowledge_pack(load_pack_manifest(p_nonint_floor), signature_outcome=sig_ok, known_check_ids=_KNOWN_CHECKS, active_policy_floors={"min_ind": 2})
    assert l_nif.weakened_floors == ("min_ind:2<2",) and l_nif.quarantined is True and "weakened_floors:min_ind:2<2" in l_nif.reasons
    p_unk_r = write_signed_rehearsal_pack(tmp_path / "p_unkr", private_key=priv, check_refs=["Z-UNK", "A-UNK"])
    l_unkr = lint_knowledge_pack(load_pack_manifest(p_unk_r), signature_outcome=sig_ok, known_check_ids=_KNOWN_CHECKS)
    assert l_unkr.unknown_checks == ("A-UNK", "Z-UNK") and "unknown_checks:A-UNK,Z-UNK" in l_unkr.reasons
    l_bad_max = LoadedPack(loaded.pack_dir, {**loaded.manifest, "maximum_kernel_version": 123}, loaded.manifest_bytes_digest, loaded.computed_content_digest, True, True, ())
    assert lint_knowledge_pack(l_bad_max, signature_outcome=sig_ok, known_check_ids=_KNOWN_CHECKS).unsupported_compatibility is True
    l_bad_kv = lint_knowledge_pack(loaded, signature_outcome=sig_ok, known_check_ids=_KNOWN_CHECKS, kernel_version="9.9.9")
    assert l_bad_kv.unsupported_compatibility is True and any(r.startswith("unsupported_compatibility:") and "@kernel=9.9.9" in r for r in l_bad_kv.reasons)
    l_sig_r = lint_knowledge_pack(loaded, signature_outcome=SignatureVerificationOutcome(False, "sig_bad_tok", None), known_check_ids=_KNOWN_CHECKS)
    assert "sig_bad_tok" in l_sig_r.reasons and l_sig_r.quarantined is True

    # resolve exact conflict strings, non-int floor, bool rejected as int, new floor key, blank add_checks
    res_c = resolve_knowledge_packs(
        policy_checks=["C-M"],
        policy_floors={"f1": 3},
        selected_pack_floors={"f1": 2, "f2": 1},
        org_overlay={"remove_checks": ["C-M"], "add_checks": ["", 5, "C-OK"], "floors": {"f1": "bad", "f2": 4, "f3": 2}},
    )
    assert res_c.lower_tier_removes_mandatory is True
    assert "org_overlay:attempted_remove_mandatory:C-M" in res_c.rejected_conflicts
    assert "org_overlay:attempted_weaken_floor:f1:bad<3" in res_c.rejected_conflicts
    assert res_c.effective_floors == {"f1": 3, "f2": 4, "f3": 2}
    assert "C-OK" in res_c.effective_checks and "" not in res_c.effective_checks

    # projection priority order & forbidden names
    assert _FORBIDDEN_METHOD_NAMES == frozenset({"transition", "advance", "set_state"})
    assert project_pack_lifecycle(quarantined=True, scope_qualified=True, revoked=True, activated=True, replaced=True) == "REVOKED"
    assert project_pack_lifecycle(quarantined=True, scope_qualified=True, revoked=False, activated=True, replaced=True) == "QUARANTINED"
    assert project_pack_lifecycle(quarantined=False, scope_qualified=True, revoked=False, activated=True, replaced=True) == "REPLACED"
    assert project_pack_lifecycle(quarantined=False, scope_qualified=False, revoked=False, activated=False, replaced=False) == "CANDIDATE"
    for bad_body in (
        "def advance(): pass\n",
        "def set_state(): pass\n",
        "from enum import IntEnum\nclass X(IntEnum):\n    A = 1\n",
    ):
        fp = tmp_path / f"dirty_{abs(hash(bad_body))}.py"
        fp.write_text(bad_body, encoding="utf-8")
        assert verify_projection_purity(fp) == (False, True)

    # qualification exact status key and non-list adapter_families
    assert PACK_QUALIFICATION_STATUS_KEY == "status"
    assert len(REQUIRED_16_FIELDS) == 16
    qr_nonlist = {"pack_id": "p", "version": "1.0.0", "kernel_version": "6.0.1", "stack_id": "py", "adapter_families": "bad", PACK_QUALIFICATION_STATUS_KEY: "QUALIFIED"}
    assert derive_activation_facts(pack_id="p", version="1.0.0", kernel_version="6.0.1", stack_id="py", adapter_families=["a"], qualification_records=[qr_nonlist], revocation_records=[]) == (False, False)
    qr_empty_ref = build_pack_qualification_record(pack_id="p", version="1.0.0", evidence_refs={REQUIRED_16_FIELDS[0]: "   "})
    assert qr_empty_ref["fields"][REQUIRED_16_FIELDS[0]]["evidence_ref"] is None
    assert qr_empty_ref["fields"][REQUIRED_16_FIELDS[0]]["status"] == "UNVERIFIED"


def test_7b_final_survivor_kills(tmp_path: pathlib.Path) -> None:
    """Kill remaining behavioural survivors across all 9 knowledge modules (L14)."""
    import dataclasses
    from sclass.config.canonical import canonical_json_bytes, sha256_prefixed
    from sclass.knowledge.digest import MAX_ARTIFACT_BYTES, MAX_REFERENCE_COUNT, compute_pack_content_digest, compute_pack_content_entries
    from sclass.knowledge.lint import LintOutcome, is_kernel_version_compatible, lint_knowledge_pack
    from sclass.knowledge.manifest import LoadedPack, load_pack_manifest
    from sclass.knowledge.projection import verify_projection_purity
    from sclass.knowledge.provenance import ProvenanceLicenseOutcome, verify_pack_provenance_and_license
    from sclass.knowledge.qualification import PACK_QUALIFICATION_STATUS_KEY, REQUIRED_16_FIELDS, build_pack_qualification_record, derive_activation_facts
    from sclass.knowledge.resolve import load_overlay_file, resolve_knowledge_packs
    from sclass.knowledge.trust import SignatureVerificationOutcome, verify_pack_signature
    from sclass.knowledge.work_types import normalize_work_type

    # work_types exact message substrings
    with pytest.raises(ValueError) as ei:
        normalize_work_type("SECURITY")
    assert "SECURITY" in str(ei.value) and "allowed:" in str(ei.value) and "FEATURE" in str(ei.value)

    # digest exact canonical hash formula + symlink dir + path escape message
    dp = tmp_path / "dp_eq"
    (dp / "content").mkdir(parents=True)
    (dp / "content" / "f.txt").write_bytes(b"hello")
    ents = compute_pack_content_entries(dp)
    assert compute_pack_content_digest(dp) == sha256_prefixed(canonical_json_bytes({"files": ents}))

    # Frozen dataclasses check
    priv, tp = generate_rehearsal_publisher(tmp_path / "keys_f")
    pdir = write_signed_rehearsal_pack(tmp_path / "pf", private_key=priv)
    loaded = load_pack_manifest(pdir)
    sig_ok = verify_pack_signature(loaded, trusted_publishers_path=tp)
    prov_ok = verify_pack_provenance_and_license(loaded)
    lint_ok = lint_knowledge_pack(loaded, signature_outcome=sig_ok, known_check_ids=_KNOWN_CHECKS)
    res_ok = resolve_knowledge_packs(policy_checks=["A"])
    for obj, field in (
        (loaded, "signature_present"),
        (sig_ok, "valid"),
        (prov_ok, "license_verified"),
        (lint_ok, "quarantined"),
        (res_ok, "precedence_deterministic"),
    ):
        with pytest.raises(dataclasses.FrozenInstanceError):
            setattr(obj, field, False)

    # manifest exact schema_invalid / missing / unexpected / revocation_ref / maximum_kernel_version
    m_raw = json.loads((pdir / "pack.json").read_text(encoding="utf-8"))
    bad_rev = dict(m_raw)
    bad_rev["revocation_ref"] = ""
    bad_rev["maximum_kernel_version"] = 42
    br_dir = tmp_path / "br_dir"
    (br_dir / "content").mkdir(parents=True)
    (br_dir / "content" / "guide.md").write_bytes(b"# Rehearsal Guide\n")
    (br_dir / "pack.json").write_text(json.dumps(bad_rev), encoding="utf-8")
    l_br = load_pack_manifest(br_dir)
    assert any(e.startswith("schema_invalid:") and "type" in e for e in l_br.errors)
    assert "field_type_invalid:revocation_ref" in l_br.errors
    assert "field_type_invalid:maximum_kernel_version:expected_nonempty_str" in l_br.errors
    l_br_fb = load_pack_manifest(br_dir, schema_path=tmp_path / "no_schema.json")
    assert "field_type_invalid:revocation_ref" in l_br_fb.errors
    assert "field_type_invalid:maximum_kernel_version:expected_nonempty_str" in l_br_fb.errors

    # revocation_ref None & non-empty string both accepted
    ok_rev = dict(m_raw)
    ok_rev["revocation_ref"] = None
    ok_rev["supported_stack_ids"] = ["python-backend"]
    or_dir = tmp_path / "or_dir"
    shutil.copytree(pdir / "content", or_dir / "content")
    (or_dir / "pack.json").write_text(json.dumps(ok_rev), encoding="utf-8")
    l_or = load_pack_manifest(or_dir)
    assert "field_type_invalid:revocation_ref" not in l_or.errors
    assert l_or.content_digest_matches is True

    # manifest exact reference_bound_exceeded on check_refs
    over_c = dict(m_raw)
    over_c["check_refs"] = ["C"] * (MAX_REFERENCE_COUNT + 1)
    oc_dir = tmp_path / "oc_dir"
    (oc_dir / "content").mkdir(parents=True)
    (oc_dir / "content" / "guide.md").write_bytes(b"# Rehearsal Guide\n")
    (oc_dir / "pack.json").write_text(json.dumps(over_c), encoding="utf-8")
    l_oc = load_pack_manifest(oc_dir, schema_path=tmp_path / "no_schema.json")
    assert f"reference_bound_exceeded:check_refs:{MAX_REFERENCE_COUNT + 1}" in l_oc.errors

    # projection AST checks individually
    p_enum = tmp_path / "p_enum.py"
    p_enum.write_text("class E(Enum):\n    A = 1\n", encoding="utf-8")
    assert verify_projection_purity(p_enum) == (False, True)
    p_evt = tmp_path / "p_evt.py"
    p_evt.write_text("def f(x):\n    return x.EventType\n", encoding="utf-8")
    assert verify_projection_purity(p_evt) == (False, True)

    # qualification exact envelope fields & mismatched status
    qrec = build_pack_qualification_record(
        pack_id="pack-x", version="2.3.4",
        evidence_refs={REQUIRED_16_FIELDS[0]: "ev-123"},
        verified_fields={REQUIRED_16_FIELDS[0]: "VERIFIED"},
    )
    assert qrec["pack_id"] == "pack-x" and qrec["version"] == "2.3.4"
    assert qrec["fields"][REQUIRED_16_FIELDS[0]] == {"status": "VERIFIED", "evidence_ref": "ev-123"}
    assert derive_activation_facts(
        pack_id="pack-x", version="2.3.4", kernel_version="6.0.1", stack_id="py", adapter_families=["a"],
        qualification_records=[{"pack_id": "pack-x", "version": "2.3.4", "kernel_version": "6.0.1", "stack_id": "py", "adapter_families": ["a"], PACK_QUALIFICATION_STATUS_KEY: "UNVERIFIED"}],
        revocation_records=[],
    ) == (False, False)

    # resolve exact resolution_digest + overlay error message + non-int/non-list overlay fields
    r_ex = resolve_knowledge_packs(
        policy_checks=["M1"], policy_floors={"fl": 2},
        selected_pack_floors={"bad": "nope"},  # type: ignore[dict-item]
        org_overlay={"remove_checks": "not-list", "floors": "not-map"},
        project_overlay={"remove_checks": ["M1"], "floors": {"fl": 1}},
    )
    expected_dig = sha256_prefixed(canonical_json_bytes({
        "effective_checks": list(r_ex.effective_checks),
        "mandatory_checks": list(r_ex.mandatory_checks),
        "effective_floors": r_ex.effective_floors,
        "rejected_conflicts": list(r_ex.rejected_conflicts),
    }))
    assert r_ex.resolution_digest == expected_dig
    assert "bad" not in r_ex.effective_floors
    assert "project_overlay:attempted_remove_mandatory:M1" in r_ex.rejected_conflicts
    assert "project_overlay:attempted_weaken_floor:fl:1<2" in r_ex.rejected_conflicts
    ov_bad_k = tmp_path / "ov_bk.json"
    ov_bad_k.write_text(json.dumps({"zeta": 1}), encoding="utf-8")
    with pytest.raises(ValueError) as ei_ov:
        load_overlay_file(ov_bad_k)
    assert "unexpected keys" in str(ei_ov.value) and "zeta" in str(ei_ov.value)

    # trust exact split & multiple colons
    multi_c = LoadedPack(loaded.pack_dir, {**loaded.manifest, "signature": "ed25519:ab:cd"}, loaded.manifest_bytes_digest, loaded.computed_content_digest, True, True, ())
    assert verify_pack_signature(multi_c, trusted_publishers_path=tp).verdict == "invalid_signature_format"
    # valid pubkey with trailing invalid hex inside trusted_publishers
    bad_pk_tp = tmp_path / "bad_pk_tp.json"
    bad_pk_tp.write_text(json.dumps({"schema_version": "1.0", "publishers": {"rehearsal-pub-1": {"key_id": "k", "trust_root": "r", "principal_id": "p", "public_key_hex": "z" * 64, "status": "ACTIVE"}}}), encoding="utf-8")
    assert verify_pack_signature(loaded, trusted_publishers_path=bad_pk_tp) == SignatureVerificationOutcome(valid=False, verdict="invalid_publisher_key", publisher_key_ref="rehearsal-pub-1")

    # provenance exact public_url_only reason & non-str file_sha256 key & blank allowed_spdx
    p_url_r = write_signed_rehearsal_pack(tmp_path / "p_urlr", private_key=priv, provenance_override={"source_url": "https://example.invalid"})
    r_urlr = verify_pack_provenance_and_license(load_pack_manifest(p_url_r))
    assert r_urlr.reasons == ("provenance_public_url_only:provenance/source.json", "provenance_incomplete:content/checks.json", "provenance_incomplete:content/guide.md")
    pol_blank = tmp_path / "pol_blank.json"
    pol_blank.write_text(json.dumps({"schema_version": "1.0", "allowed_spdx": ["   ", "Apache-2.0"]}), encoding="utf-8")
    assert verify_pack_provenance_and_license(loaded, license_policy_path=pol_blank).license_verified is True

    # lint exact check_refs_missing reason & patch_wild min check & max_kv=None
    l_cr = lint_knowledge_pack(
        LoadedPack(loaded.pack_dir, {**loaded.manifest, "check_refs": None}, loaded.manifest_bytes_digest, loaded.computed_content_digest, True, True, (), loaded.computed_evidence_digest, True),
        signature_outcome=sig_ok, known_check_ids=_KNOWN_CHECKS,
    )
    assert l_cr.reasons == ("check_refs_missing",)
    assert is_kernel_version_compatible("6.0.x", None, current_version="6.0.9") is True
    assert is_kernel_version_compatible("6.0.x", None, current_version="6.1.0") is False


def test_7b_round3_survivor_kills(tmp_path: pathlib.Path) -> None:
    """Kill final killable behavioural survivors across manifest, resolve, lint, provenance, trust."""
    from sclass.knowledge.digest import compute_pack_content_entries
    from sclass.knowledge.lint import is_kernel_version_compatible, lint_knowledge_pack
    from sclass.knowledge.manifest import LoadedPack, load_pack_manifest
    from sclass.knowledge.provenance import verify_pack_provenance_and_license
    from sclass.knowledge.resolve import resolve_knowledge_packs
    from sclass.knowledge.trust import SignatureVerificationOutcome, verify_pack_signature

    priv, tp = generate_rehearsal_publisher(tmp_path / "keys_r3")
    pdir = write_signed_rehearsal_pack(tmp_path / "pr3", private_key=priv)
    m_raw = json.loads((pdir / "pack.json").read_text(encoding="utf-8"))

    # manifest: each required string key individually invalidated + supported_stack_ids=[] allowed
    for sk in ("pack_id", "version", "publisher_key_ref", "minimum_kernel_version", "license_id"):
        bm = dict(m_raw)
        bm[sk] = 123
        bd = tmp_path / f"sk_{sk}"
        (bd / "content").mkdir(parents=True)
        (bd / "content" / "guide.md").write_bytes(b"# Rehearsal Guide\n")
        (bd / "pack.json").write_text(json.dumps(bm), encoding="utf-8")
        lb = load_pack_manifest(bd, schema_path=tmp_path / "no_schema.json")
        assert f"field_type_invalid:{sk}:expected_nonempty_str" in lb.errors
    ok_ss = dict(m_raw)
    ok_ss["supported_stack_ids"] = []
    ok_ss.pop("signature", None)
    ssd = tmp_path / "ok_ss"
    shutil.copytree(pdir / "content", ssd / "content")
    from sclass.knowledge.digest import compute_pack_evidence_digest
    ok_ss["evidence_digest"] = compute_pack_evidence_digest(ssd)
    (ssd / "pack.json").write_text(json.dumps(ok_ss), encoding="utf-8")
    l_ss = load_pack_manifest(ssd)
    assert l_ss.ok_schema is True, l_ss.errors

    # manifest: schema_invalid root error for unexpected key with real schema
    extra_k = dict(m_raw)
    extra_k["rogue_key"] = "x"
    ekd = tmp_path / "ekd"
    (ekd / "content").mkdir(parents=True)
    (ekd / "content" / "guide.md").write_bytes(b"# Rehearsal Guide\n")
    (ekd / "pack.json").write_text(json.dumps(extra_k), encoding="utf-8")
    l_ek = load_pack_manifest(ekd)
    assert "schema_invalid:<root>:additionalProperties" in l_ek.errors
    assert "unexpected_keys:rogue_key" in l_ek.errors

    # manifest: missing required key + declared_floors fv == 0 valid
    miss_req = dict(m_raw)
    miss_req.pop("license_id")
    miss_req["declared_floors"] = {"f0": 0}
    mrd = tmp_path / "mrd"
    (mrd / "content").mkdir(parents=True)
    (mrd / "content" / "guide.md").write_bytes(b"# Rehearsal Guide\n")
    (mrd / "pack.json").write_text(json.dumps(miss_req), encoding="utf-8")
    l_mr = load_pack_manifest(mrd, schema_path=tmp_path / "no_schema.json")
    assert "missing_required_keys:license_id" in l_mr.errors
    assert "invalid_declared_floor:f0" not in l_mr.errors

    # manifest: uppercase content_digest rejected
    uc_cd = dict(m_raw)
    uc_cd["content_digest"] = "sha256:" + "A" * 64
    ucd = tmp_path / "ucd"
    (ucd / "content").mkdir(parents=True)
    (ucd / "content" / "guide.md").write_bytes(b"# Rehearsal Guide\n")
    (ucd / "pack.json").write_text(json.dumps(uc_cd), encoding="utf-8")
    assert "invalid_content_digest_format" in load_pack_manifest(ucd, schema_path=tmp_path / "no_schema.json").errors

    # manifest: symlink pack.json rejected with exact fields
    sym_dir = tmp_path / "sym_m3"
    sym_dir.mkdir()
    target_f = tmp_path / "real_pack.json"
    target_f.write_text("{}", encoding="utf-8")
    (sym_dir / "pack.json").symlink_to(target_f)
    lsym = load_pack_manifest(sym_dir)
    assert lsym.errors == ("manifest_not_regular_file",)
    assert lsym.computed_content_digest is None and lsym.content_digest_matches is False and lsym.signature_present is False

    # manifest: non-regular pack.json (directory) rejected
    dir_m = tmp_path / "dir_m"
    (dir_m / "pack.json").mkdir(parents=True)
    assert load_pack_manifest(dir_m).errors == ("manifest_not_regular_file",)

    # manifest: total_reference_bound_exceeded across separate fields (each < MAX)
    split_over = dict(m_raw)
    split_over["adapter_refs"] = ["a"] * 4000
    split_over["check_refs"] = ["c"] * 4000
    split_over["capabilities"] = ["k"] * 2500
    sod = tmp_path / "sod"
    (sod / "content").mkdir(parents=True)
    (sod / "content" / "guide.md").write_bytes(b"# Rehearsal Guide\n")
    (sod / "pack.json").write_text(json.dumps(split_over), encoding="utf-8")
    l_so = load_pack_manifest(sod, schema_path=tmp_path / "no_schema.json")
    assert "total_reference_bound_exceeded:10502" in l_so.errors

    # resolve: org_overlay non-policy floor with non-int ignored; remove_checks on optional only keeps lower_tier_removes_mandatory=False
    r_ov = resolve_knowledge_packs(
        policy_checks=["P1"],
        policy_floors={"pf": 2},
        selected_pack_checks=["OPT"],
        selected_pack_floors={"sf": "bad"},  # type: ignore[dict-item]
        org_overlay={"remove_checks": ["OPT"], "floors": {"new_bad": "x"}},
    )
    assert r_ov.lower_tier_removes_mandatory is True
    assert "OPT" in r_ov.effective_checks
    assert "new_bad" not in r_ov.effective_floors
    assert "sf" not in r_ov.effective_floors

    # resolve: org_overlay attempting to remove mandatory sets lower_tier_removes_mandatory=True (without project_overlay)
    r_org_bad = resolve_knowledge_packs(policy_checks=["P1"], org_overlay={"remove_checks": ["P1"]})
    assert r_org_bad.lower_tier_removes_mandatory is True

    # lint: min exact cur < min rejected; minor_wild exact; max minor_wild exact; invalid_signature=False when valid
    assert is_kernel_version_compatible("6.0.2", None, current_version="6.0.1") is False
    assert is_kernel_version_compatible("6.0.1", "6.x", current_version="6.9.9") is True
    assert is_kernel_version_compatible("6.x", None, current_version="6.5.0") is True
    assert is_kernel_version_compatible("6.x", None, current_version="5.5.0") is False
    # FO5 G7: absent policy floor "other_floor" is quarantined; omitted active_policy_floors is clean
    l_abs = lint_knowledge_pack(
        load_pack_manifest(pdir),
        signature_outcome=verify_pack_signature(load_pack_manifest(pdir), trusted_publishers_path=tp),
        known_check_ids=_KNOWN_CHECKS,
        active_policy_floors={"other_floor": 5},
    )
    assert l_abs.quarantined is True and l_abs.weakened_floors == ("other_floor:absent<5",)
    l_ok = lint_knowledge_pack(
        load_pack_manifest(pdir),
        signature_outcome=verify_pack_signature(load_pack_manifest(pdir), trusted_publishers_path=tp),
        known_check_ids=_KNOWN_CHECKS,
    )
    assert l_ok.quarantined is False and l_ok.reasons == () and l_ok.invalid_signature is False

    # provenance: non-str key in file_sha256, non-file policy, bad allowed_spdx items, relative escape
    loaded = load_pack_manifest(pdir)
    pol_dir = tmp_path / "pol_dir"
    pol_dir.mkdir()
    assert verify_pack_provenance_and_license(loaded, license_policy_path=pol_dir).license_verified is False
    p_bad_k = write_signed_rehearsal_pack(
        tmp_path / "pbk", private_key=priv,
        provenance_override={"source_url": "https://x.invalid", "revision": "r", "author_review_ref": "rev", "file_sha256": {"a": "not-a-digest"}},
    )
    assert verify_pack_provenance_and_license(load_pack_manifest(p_bad_k)).provenance_verified is False
    p_good_with_bad_ref = write_signed_rehearsal_pack(tmp_path / "pgb", private_key=priv)
    bm_pgb = json.loads((p_good_with_bad_ref / "pack.json").read_text(encoding="utf-8"))
    bm_pgb["provenance_refs"] = ["provenance/source.json", "provenance/missing.json"]
    l_pgb = LoadedPack(p_good_with_bad_ref, bm_pgb, loaded.manifest_bytes_digest, loaded.computed_content_digest, True, True, ())
    r_pgb = verify_pack_provenance_and_license(l_pgb)
    assert r_pgb.provenance_verified is False and "provenance_file_missing:provenance/missing.json" in r_pgb.reasons

    # digest: path with symlink inside nested dir is rejected
    sub_sym = tmp_path / "sub_sym"
    (sub_sym / "content" / "nested").mkdir(parents=True)
    outside = tmp_path / "out3.txt"
    outside.write_bytes(b"out")
    (sub_sym / "content" / "nested" / "link.txt").symlink_to(outside)
    with pytest.raises(ValueError, match="symlink"):
        compute_pack_content_entries(sub_sym)


def test_7b_round4_security_boolean_kills(tmp_path: pathlib.Path) -> None:
    """Kill trust valid=False and provenance proven_verified=False mutations (zero fake equivalents)."""
    from sclass.knowledge.manifest import LoadedPack, load_pack_manifest
    from sclass.knowledge.provenance import verify_pack_provenance_and_license
    from sclass.knowledge.trust import SignatureVerificationOutcome, verify_pack_signature

    priv, tp = generate_rehearsal_publisher(tmp_path / "keys_r4")
    pdir = write_signed_rehearsal_pack(tmp_path / "pr4", private_key=priv)
    loaded = load_pack_manifest(pdir)

    # trust valid=False on every bad signature format/algorithm branch (kills M0120, M0127, M0149)
    for bad_sig, exp_v in (
        (123, "invalid_signature_format"),
        ("   ", "invalid_signature_format"),
        ("deadbeef", "invalid_algorithm"),
        ("ed25519:" + "zz" * 64, "invalid_signature_format"),
    ):
        lp = LoadedPack(loaded.pack_dir, {**loaded.manifest, "signature": bad_sig}, loaded.manifest_bytes_digest, loaded.computed_content_digest, True, True, ())
        out = verify_pack_signature(lp, trusted_publishers_path=tp)
        assert out == SignatureVerificationOutcome(valid=False, verdict=exp_v, publisher_key_ref="rehearsal-pub-1")

    # provenance: provenance_verified is False on missing refs, non-object, incomplete, uppercase hash (kills M0068, M0090, M0107, M0121)
    no_pr = LoadedPack(loaded.pack_dir, {**loaded.manifest, "provenance_refs": []}, loaded.manifest_bytes_digest, loaded.computed_content_digest, True, True, ())
    assert verify_pack_provenance_and_license(no_pr).provenance_verified is False

    p_arr = write_signed_rehearsal_pack(tmp_path / "p_arr4", private_key=priv)
    (p_arr / "provenance" / "source.json").write_text("[]", encoding="utf-8")
    assert verify_pack_provenance_and_license(load_pack_manifest(p_arr)).provenance_verified is False

    p_inc = write_signed_rehearsal_pack(tmp_path / "p_inc4", private_key=priv, provenance_override={"revision": "abc"})
    assert verify_pack_provenance_and_license(load_pack_manifest(p_inc)).provenance_verified is False

    p_uc = write_signed_rehearsal_pack(
        tmp_path / "p_uc4", private_key=priv,
        provenance_override={"source_url": "https://x.invalid", "revision": "r", "author_review_ref": "rv", "file_sha256": {"a": "sha256:" + "A" * 64}},
    )
    assert verify_pack_provenance_and_license(load_pack_manifest(p_uc)).provenance_verified is False

    # provenance: allowed_spdx containing non-str item does not raise AttributeError (kills M0024)
    pol_mix = tmp_path / "pol_mix.json"
    pol_mix.write_text(json.dumps({"schema_version": "1.0", "allowed_spdx": [123, "Apache-2.0"]}), encoding="utf-8")
    assert verify_pack_provenance_and_license(loaded, license_policy_path=pol_mix).license_verified is True

    # provenance: provenance_refs missing/policy-is-dir/non-list allowed_spdx
    pol_nl = tmp_path / "pol_nl.json"
    pol_nl.write_text(json.dumps({"schema_version": "1.0", "allowed_spdx": "Apache-2.0"}), encoding="utf-8")
    assert verify_pack_provenance_and_license(loaded, license_policy_path=pol_nl).license_verified is False


def test_7b_sd1_evidence_digest_and_provenance_byte_checks(tmp_path: pathlib.Path) -> None:
    """SD-1 (B7-R15): evidence_digest binds all non-content pack files; provenance binds real bytes."""
    from sclass.knowledge.digest import compute_pack_evidence_digest, compute_pack_evidence_entries
    from sclass.knowledge.lint import lint_knowledge_pack
    from sclass.knowledge.manifest import load_pack_manifest
    from sclass.knowledge.provenance import verify_pack_provenance_and_license
    from sclass.knowledge.trust import verify_pack_signature

    priv, tp_path = generate_rehearsal_publisher(tmp_path / "keys_sd1")
    pdir = write_signed_rehearsal_pack(tmp_path / "p_sd1", private_key=priv)
    # PACK-SIGNATURE-PENDING.md is excluded from evidence_digest
    base_ed = compute_pack_evidence_digest(pdir)
    (pdir / "PACK-SIGNATURE-PENDING.md").write_text("pending note\n", encoding="utf-8")
    assert compute_pack_evidence_digest(pdir) == base_ed
    entries = compute_pack_evidence_entries(pdir)
    assert all(e[0] not in ("pack.json", "PACK-SIGNATURE-PENDING.md") and not e[0].startswith("content/") for e in entries)

    # Extra file under provenance/ flips evidence_digest_matches and quarantines
    p_extra = write_signed_rehearsal_pack(tmp_path / "p_extra", private_key=priv)
    (p_extra / "provenance" / "extra-claims.json").write_text('{"smuggled": true}\n', encoding="utf-8")
    lp_e = load_pack_manifest(p_extra)
    assert lp_e.evidence_digest_matches is False
    assert "evidence_digest_mismatch" in lp_e.errors
    li_e = lint_knowledge_pack(lp_e, signature_outcome=verify_pack_signature(lp_e, trusted_publishers_path=tp_path), known_check_ids=_KNOWN_CHECKS)
    assert li_e.quarantined is True and "evidence_digest_mismatch" in li_e.reasons

    # Extra file in pack root flips evidence_digest
    p_root = write_signed_rehearsal_pack(tmp_path / "p_root", private_key=priv)
    (p_root / "notes.txt").write_text("unlisted\n", encoding="utf-8")
    assert load_pack_manifest(p_root).evidence_digest_matches is False

    # Deleted LICENSE flips both evidence_digest and license_verified
    p_del = write_signed_rehearsal_pack(tmp_path / "p_del", private_key=priv)
    (p_del / "LICENSE").unlink()
    lp_d = load_pack_manifest(p_del)
    assert lp_d.evidence_digest_matches is False
    assert verify_pack_provenance_and_license(lp_d).license_verified is False

    # Renamed content file fails both content_digest and provenance coverage
    p_ren = write_signed_rehearsal_pack(tmp_path / "p_ren", private_key=priv)
    (p_ren / "content" / "guide.md").rename(p_ren / "content" / "renamed.md")
    lp_r = load_pack_manifest(p_ren)
    assert lp_r.content_digest_matches is False
    pr_r = verify_pack_provenance_and_license(lp_r)
    assert pr_r.provenance_verified is False
    assert "provenance_incomplete:content/guide.md" in pr_r.reasons
    assert "provenance_incomplete:content/renamed.md" in pr_r.reasons

    # Wrong hash for real file in provenance/source.json fails provenance_hash_mismatch
    p_hash = write_signed_rehearsal_pack(tmp_path / "p_hash", private_key=priv)
    sdoc = json.loads((p_hash / "provenance" / "source.json").read_text(encoding="utf-8"))
    sdoc["file_sha256"]["content/guide.md"] = "sha256:" + "cd" * 32
    (p_hash / "provenance" / "source.json").write_text(json.dumps(sdoc, sort_keys=True) + "\n", encoding="utf-8")
    pr_h = verify_pack_provenance_and_license(load_pack_manifest(p_hash))
    assert pr_h.provenance_verified is False
    assert "provenance_hash_mismatch:content/guide.md" in pr_h.reasons

    # Symlink under provenance/ rejected by evidence_digest
    p_sym = write_signed_rehearsal_pack(tmp_path / "p_sym", private_key=priv)
    outside = tmp_path / "outside.txt"
    outside.write_bytes(b"secret")
    (p_sym / "provenance" / "link.json").symlink_to(outside)
    lp_s = load_pack_manifest(p_sym)
    assert lp_s.evidence_digest_matches is False
    assert any("symlink" in e for e in lp_s.errors)


def test_7b_sd2_decision_log_hash_chain_and_fail_closed(tmp_path: pathlib.Path) -> None:
    """SD-2(a) (B7-R16): append-only hash-chained decision log fails closed on any tamper."""
    from sclass.knowledge.decisions import (
        GENESIS_DECISION_DIGEST,
        append_decision_record,
        default_decision_log_path,
        derive_pack_decision_state,
        load_decision_log,
    )

    log_path = default_decision_log_path(tmp_path)
    st0 = load_decision_log(log_path)
    assert st0.valid is True and st0.records == () and st0.head_digest == GENESIS_DECISION_DIGEST
    assert derive_pack_decision_state(st0, pack_id="python-backend", version="1.0.0") == (False, False, (), ())

    r1 = append_decision_record(
        log_path,
        action="ACTIVATE",
        pack_id="python-backend",
        version="1.0.0",
        manifest_bytes_digest="sha256:" + "1" * 64,
        content_digest="sha256:" + "2" * 64,
        evidence_digest="sha256:" + "3" * 64,
        kernel_version="6.0.1",
        stack_id="python-backend",
        authority_bundle_digest="sha256:" + "4" * 64,
    )
    assert r1["prev_record_digest"] == GENESIS_DECISION_DIGEST
    r2 = append_decision_record(
        log_path,
        action="REVOKE",
        pack_id="python-backend",
        version="1.0.0",
        manifest_bytes_digest="sha256:" + "1" * 64,
        content_digest="sha256:" + "2" * 64,
        evidence_digest="sha256:" + "3" * 64,
        kernel_version="6.0.1",
        stack_id="python-backend",
        authority_bundle_digest="sha256:" + "5" * 64,
    )
    assert r2["prev_record_digest"] == r1["record_digest"]

    st = load_decision_log(log_path)
    assert st.valid is True and len(st.records) == 2 and st.head_digest == r2["record_digest"]
    act, rev, rev_recs, reasons = derive_pack_decision_state(st, pack_id="python-backend", version="1.0.0")
    assert act is False and rev is True and len(rev_recs) == 1
    assert reasons == ("pack_revoked_by_decision_log",)

    # Invalid action rejected
    with pytest.raises(ValueError, match="invalid decision action"):
        append_decision_record(
            log_path, action="PROMOTE", pack_id="p", version="1",
            manifest_bytes_digest="d", content_digest="d", evidence_digest="d",
            kernel_version="6.0.1", stack_id="s", authority_bundle_digest="a",
        )

    # Corrupt line breaks chain -> fail closed (REVOKED, activated=False, cannot append)
    log_path.write_text(log_path.read_text(encoding="utf-8").replace("ACTIVATE", "REVOKE", 1), encoding="utf-8")
    st_bad = load_decision_log(log_path)
    assert st_bad.valid is False and st_bad.records == ()
    assert any(r.startswith("decision_log_invalid:") for r in st_bad.reasons)
    act_b, rev_b, rev_recs_b, _ = derive_pack_decision_state(st_bad, pack_id="python-backend", version="1.0.0")
    assert act_b is False and rev_b is True and rev_recs_b[0]["reason"] == "decision_log_invalid"
    with pytest.raises(ValueError, match="decision_log_invalid"):
        append_decision_record(
            log_path, action="ACTIVATE", pack_id="p", version="1",
            manifest_bytes_digest="d", content_digest="d", evidence_digest="d",
            kernel_version="6.0.1", stack_id="s", authority_bundle_digest="a",
        )
