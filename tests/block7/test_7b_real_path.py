"""PR 7b knowledge-plane core tests: all 19 negatives + positive + purity + pinning (zero mocks)."""
from __future__ import annotations

import json
import pathlib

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

    lint = lint_knowledge_pack(loaded, signature_outcome=sig, known_check_ids=_KNOWN_CHECKS, active_policy_floors={"min_independence": 2})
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
