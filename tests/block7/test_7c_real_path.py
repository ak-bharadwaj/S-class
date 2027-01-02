"""PR 7c real-path tests for packs/python-backend/ (WI-301, B7-R11/R12, PD-CH6-006/013)."""
from __future__ import annotations

import copy
import json
import pathlib
import shutil
import subprocess
import sys

import pytest
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat

from sclass.knowledge.digest import compute_manifest_signing_bytes, compute_pack_content_digest
from sclass.knowledge.lint import lint_knowledge_pack
from sclass.knowledge.manifest import load_pack_manifest
from sclass.knowledge.playbook import (
    ALL_LIFECYCLE_PHASES,
    FAMILY_TO_ADAPTER_IDS,
    FORBIDDEN_BRAND_NAMES,
    KNOWN_CAPABILITY_FAMILIES,
    load_checks_document,
    verify_playbook_content,
    verify_stack_pack_adapters,
)
from sclass.knowledge.provenance import verify_pack_provenance_and_license
from sclass.knowledge.trust import verify_pack_signature
from sclass.product.check_registry import CHECK_REGISTRY
from sclass.qualification.adapter_registry import is_adapter_qualified
from tests.helpers.block7_packs import generate_rehearsal_publisher

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
PACK_DIR = REPO_ROOT / "packs" / "python-backend"


def _known_check_ids() -> frozenset[str]:
    out: set[str] = set()
    for k, rec in CHECK_REGISTRY.items():
        out.add(k)
        out.add(rec.check_id)
        out.add(rec.check_name)
    return frozenset(out)


def _qualified_adapter_ids_from_registry() -> frozenset[str]:
    found: set[str] = set()
    for fams in FAMILY_TO_ADAPTER_IDS.values():
        for aid in fams:
            if is_adapter_qualified(aid):
                found.add(aid)
    return frozenset(found)


def test_7c_tracked_pack_production_mode_honest_candidate_unsigned() -> None:
    """L32/B7-R11/B7-R12: tracked pack is CANDIDATE, unsigned (signature absent), lint quarantined."""
    loaded = load_pack_manifest(PACK_DIR)
    assert loaded.ok_schema is True, loaded.errors
    assert loaded.pack_id == "python-backend"
    assert loaded.manifest["trust_tier"] == "CANDIDATE"
    assert loaded.signature_present is False
    assert "signature" not in loaded.manifest
    assert loaded.content_digest_matches is True

    # Production mode (default empty TRUSTED-PUBLISHERS.json) reports signature_missing
    sig = verify_pack_signature(loaded)
    assert sig.valid is False and sig.verdict == "signature_missing"

    prov = verify_pack_provenance_and_license(loaded)
    assert prov.license_verified is True, prov.reasons
    assert prov.provenance_verified is True, prov.reasons
    assert prov.public_url_only is False

    lint = lint_knowledge_pack(loaded, signature_outcome=sig, known_check_ids=_known_check_ids())
    assert lint.quarantined is True
    assert lint.invalid_signature is True
    assert lint.unknown_checks == ()
    assert lint.unsupported_compatibility is False
    assert (PACK_DIR / "PACK-SIGNATURE-PENDING.md").is_file()


def test_7c_rehearsal_signed_copy_end_to_end_and_build_tool(tmp_path: pathlib.Path) -> None:
    """7c-4/7c-5: sign a temp COPY via tools/b7_build_pack.py with ephemeral key; full checks pass."""
    priv, tp = generate_rehearsal_publisher(tmp_path / "keys", publisher_key_ref="sclass-owner-pending")
    copy_dir = tmp_path / "python-backend"
    shutil.copytree(PACK_DIR, copy_dir)

    key_pem = tmp_path / "ephemeral_ed25519.pem"
    key_pem.write_bytes(priv.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption()))
    proc = subprocess.run(
        [sys.executable, str(REPO_ROOT / "tools" / "b7_build_pack.py"), str(copy_dir), "--key-pem", str(key_pem), "--write"],
        capture_output=True, text=True, check=False,
    )
    assert proc.returncode == 0, proc.stderr
    summary = json.loads(proc.stdout)
    assert summary["pack_id"] == "python-backend" and summary["signed"] is True

    loaded = load_pack_manifest(copy_dir)
    assert loaded.ok_schema is True, loaded.errors
    assert loaded.content_digest_matches is True
    sig = verify_pack_signature(loaded, trusted_publishers_path=tp)
    assert sig.valid is True and sig.verdict == "valid"

    # Production trusted-publishers file STILL rejects the rehearsal-signed copy
    assert verify_pack_signature(loaded).verdict == "untrusted_publisher"

    lint = lint_knowledge_pack(loaded, signature_outcome=sig, known_check_ids=_known_check_ids())
    assert lint.quarantined is False and lint.reasons == ()

    # Playbook content (PD-CH6-006) covers all 12 phases P0..P11 with zero brands & zero unknown check_refs
    pb_res = verify_playbook_content(
        loaded, known_check_ids=_known_check_ids(), qualified_adapter_ids=_qualified_adapter_ids_from_registry()
    )
    assert pb_res.valid is True, pb_res.reasons
    assert pb_res.phases_covered == ALL_LIFECYCLE_PHASES
    assert pb_res.missing_phases == ()
    assert pb_res.brand_violations == ()
    assert pb_res.unknown_check_refs == ()
    assert pb_res.unqualified_claimed_usable == ()

    # Stack pack (PD-CH6-013) explicitly blocks ALL unqualified families including property & mutation-calibration
    sp_res = verify_stack_pack_adapters(loaded, qualified_adapter_ids=_qualified_adapter_ids_from_registry())
    assert sp_res.valid is True, sp_res.reasons
    assert sp_res.explicitly_blocks_applicable_checks is True
    assert "property" in sp_res.blocked_families
    assert "mutation-calibration" in sp_res.blocked_families
    assert sp_res.qualified_families == ()
    assert sp_res.unblocked_unqualified_families == ()

    # Unknown check_ref in mutated copy -> quarantined by lint & rejected by playbook check
    mut_dir = tmp_path / "mut_pack"
    shutil.copytree(copy_dir, mut_dir)
    mp = json.loads((mut_dir / "pack.json").read_text(encoding="utf-8"))
    mp["check_refs"] = ["NO-SUCH-CHECK-7C"]
    mp["content_digest"] = compute_pack_content_digest(mut_dir)
    mp["signature"] = "ed25519:" + priv.sign(compute_manifest_signing_bytes(mp)).hex()
    (mut_dir / "pack.json").write_text(json.dumps(mp), encoding="utf-8")
    l_mut = load_pack_manifest(mut_dir)
    lint_mut = lint_knowledge_pack(l_mut, signature_outcome=verify_pack_signature(l_mut, trusted_publishers_path=tp), known_check_ids=_known_check_ids())
    assert lint_mut.quarantined is True and lint_mut.unknown_checks == ("NO-SUCH-CHECK-7C",)


def test_7c_fail_before_playbook_and_stack_pack_negatives(tmp_path: pathlib.Path) -> None:
    """7c-2/7c-3: remove a phase, use a brand name, claim unqualified usable, drop blocked family -> MISSING."""
    loaded = load_pack_manifest(PACK_DIR)
    doc = load_checks_document(PACK_DIR)
    known = _known_check_ids()
    qual = frozenset()

    # 1. Remove phase P11 -> missing_phases includes P11
    d_noph = copy.deepcopy(doc)
    d_noph["feature_checks"] = [x for x in d_noph["feature_checks"] if x["phase"] != "P11"]  # type: ignore[index]
    r_noph = verify_playbook_content(loaded, known_check_ids=known, qualified_adapter_ids=qual, checks_doc=d_noph)
    assert r_noph.valid is False and r_noph.missing_phases == ("P11",)
    assert "missing_phases:P11" in r_noph.reasons

    # 2. Brand name in required_adapter_family -> brand_violations
    d_brand = copy.deepcopy(doc)
    d_brand["feature_checks"][5]["required_adapter_family"] = "pytest"  # type: ignore[index]
    r_brand = verify_playbook_content(loaded, known_check_ids=known, qualified_adapter_ids=qual, checks_doc=d_brand)
    assert r_brand.valid is False and "pytest" in r_brand.brand_violations
    assert "brand_names_forbidden:pytest" in r_brand.reasons

    # 3. Brand name inside blocked_checks
    d_bbrand = copy.deepcopy(doc)
    d_bbrand["blocked_checks"][0]["required_adapter_family"] = "mypy"  # type: ignore[index]
    r_bbrand = verify_playbook_content(loaded, known_check_ids=known, qualified_adapter_ids=qual, checks_doc=d_bbrand)
    assert r_bbrand.valid is False and "mypy" in r_bbrand.brand_violations

    # 4. Unqualified adapter claimed usable -> unqualified_claimed_usable
    d_claim = copy.deepcopy(doc)
    d_claim["feature_checks"][1]["claimed_usable"] = True  # type: ignore[index]
    r_claim = verify_playbook_content(loaded, known_check_ids=known, qualified_adapter_ids=qual, checks_doc=d_claim)
    assert r_claim.valid is False and "PY-B1-P1:repository-intelligence" in r_claim.unqualified_claimed_usable
    assert r_claim.playbook_content["claims_unqualified_usable"] is True

    # 5. Unknown check_ref inside checks.json
    d_unk = copy.deepcopy(doc)
    d_unk["feature_checks"][0]["check_ref"] = "UNKNOWN-REF-X"  # type: ignore[index]
    r_unk = verify_playbook_content(loaded, known_check_ids=known, qualified_adapter_ids=qual, checks_doc=d_unk)
    assert r_unk.valid is False and "UNKNOWN-REF-X" in r_unk.unknown_check_refs

    # 6. Missing feature_checks & malformed non-object check item
    r_mfc = verify_playbook_content(loaded, known_check_ids=known, qualified_adapter_ids=qual, checks_doc={"feature_checks": "bad", "bugfix_checks": "bad", "blocked_checks": "bad"})
    assert r_mfc.valid is False and "feature_checks_missing" in r_mfc.reasons
    d_nonobj = copy.deepcopy(doc)
    d_nonobj["bugfix_checks"].append("not-a-dict")  # type: ignore[attr-defined]
    assert "check_item_not_object" in verify_playbook_content(loaded, known_check_ids=known, qualified_adapter_ids=qual, checks_doc=d_nonobj).reasons

    # 7. Qualified adapter claimed usable is ALLOWED
    r_qual_ok = verify_playbook_content(loaded, known_check_ids=known, qualified_adapter_ids=frozenset({"ripgrep"}), checks_doc=d_claim)
    assert r_qual_ok.valid is True and r_qual_ok.playbook_content["qualified_adapter_families"] == ["repository-intelligence"]

    # 8. Stack pack drops a blocked family -> unblocked_unqualified_families
    d_drop = copy.deepcopy(doc)
    d_drop["blocked_checks"] = [x for x in d_drop["blocked_checks"] if x["required_adapter_family"] != "property"]  # type: ignore[index]
    s_drop = verify_stack_pack_adapters(loaded, qualified_adapter_ids=qual, checks_doc=d_drop)
    assert s_drop.valid is False and s_drop.explicitly_blocks_applicable_checks is False
    assert s_drop.unblocked_unqualified_families == ("property",)
    assert "unblocked_unqualified_families:property" in s_drop.reasons

    # 9. Stack pack missing section & empty families & qualified family recognized
    s_miss = verify_stack_pack_adapters(loaded, qualified_adapter_ids=qual, checks_doc={})
    assert s_miss.valid is False and s_miss.reasons == ("stack_pack_section_missing",)
    s_emp = verify_stack_pack_adapters(loaded, qualified_adapter_ids=qual, checks_doc={"stack_pack": {"adapter_capability_families": []}})
    assert s_emp.valid is False and "declared_capability_families_empty" in s_emp.reasons
    s_q = verify_stack_pack_adapters(loaded, qualified_adapter_ids=frozenset({"mypy"}), checks_doc=doc)
    assert s_q.valid is True and s_q.qualified_families == ("type",)

    # 10. load_checks_document errors
    empty_p = tmp_path / "empty_c"
    (empty_p / "content").mkdir(parents=True)
    with pytest.raises(ValueError, match="missing"):
        load_checks_document(empty_p)
    (empty_p / "content" / "checks.json").write_text("[]", encoding="utf-8")
    with pytest.raises(ValueError, match="JSON object"):
        load_checks_document(empty_p)

    # Constants sanity
    assert "property" in KNOWN_CAPABILITY_FAMILIES
    assert "pytest" in FORBIDDEN_BRAND_NAMES


def test_7c_mutation_kill_assertions() -> None:
    """Kill behavioural survivors in sclass.knowledge.playbook (exact constants, payloads, reasons)."""
    import dataclasses
    from sclass.knowledge.manifest import load_pack_manifest
    from sclass.knowledge.playbook import (
        ALL_LIFECYCLE_PHASES,
        FAMILY_TO_ADAPTER_IDS,
        FORBIDDEN_BRAND_NAMES,
        verify_playbook_content,
        verify_stack_pack_adapters,
    )

    assert FORBIDDEN_BRAND_NAMES == frozenset({
        "pytest", "mypy", "ruff", "bandit", "jsonschema", "ripgrep",
        "gitleaks", "pip-audit", "pip_audit", "cyclonedx", "coverage.py",
        "hypothesis", "mutmut", "semgrep",
    })
    assert dict(FAMILY_TO_ADAPTER_IDS) == {
        "schema": ("jsonschema",),
        "type": ("mypy",),
        "contract": ("pytest", "coverage.py"),
        "property": (),
        "mutation-calibration": (),
        "repository-intelligence": ("ripgrep",),
        "test-runner": ("pytest",),
        "lint": ("ruff",),
        "coverage": ("coverage.py",),
        "security": ("bandit", "gitleaks", "pip-audit", "cyclonedx-bom"),
    }

    loaded = load_pack_manifest(PACK_DIR)
    doc = load_checks_document(PACK_DIR)
    known = _known_check_ids()
    pb = verify_playbook_content(loaded, known_check_ids=known, qualified_adapter_ids=frozenset(), checks_doc=doc)
    sp = verify_stack_pack_adapters(loaded, qualified_adapter_ids=frozenset(), checks_doc=doc)
    with pytest.raises(dataclasses.FrozenInstanceError):
        pb.valid = False  # type: ignore[misc]
    with pytest.raises(dataclasses.FrozenInstanceError):
        sp.valid = False  # type: ignore[misc]

    # Exact payload keys & values
    assert set(pb.playbook_content.keys()) == {
        "phase_checklists", "adapter_families", "qualified_adapter_families", "claims_unqualified_usable",
    }
    assert set(pb.playbook_content["phase_checklists"].keys()) == set(ALL_LIFECYCLE_PHASES)  # type: ignore[union-attr]
    assert "PY-B1-P0" in pb.playbook_content["phase_checklists"]["P0"]  # type: ignore[index]
    assert pb.reasons == ()
    assert set(sp.stack_pack.keys()) == {
        "adapter_capability_families", "qualified_adapter_families", "blocked_adapter_families", "explicitly_blocks_applicable_checks",
    }
    assert sp.stack_pack["explicitly_blocks_applicable_checks"] is True
    assert sp.stack_pack["qualified_adapter_families"] == []
    assert "property" in sp.stack_pack["blocked_adapter_families"]  # type: ignore[operator]
    assert "property" in sp.stack_pack["adapter_capability_families"]  # type: ignore[operator]
    assert sp.reasons == ()

    # Missing section explicitly sets explicitly_blocks_applicable_checks=False
    sp_miss = verify_stack_pack_adapters(loaded, qualified_adapter_ids=frozenset(), checks_doc={})
    assert sp_miss.explicitly_blocks_applicable_checks is False and sp_miss.reasons == ("stack_pack_section_missing",)

    # Non-mapping blocked_check item ignored; non-str id / non-str phase / non-list raw_fams / wrong policy ignored
    d_edge = copy.deepcopy(doc)
    d_edge["blocked_checks"] = [
        "not-a-dict",
        {"id": 123, "phase": 999, "required_adapter_family": "property", "policy": "OTHER_POLICY"},
        {"id": "B-OK", "phase": "P99", "required_adapter_family": "", "policy": "BLOCK_APPLICABLE_CHECKS"},
        {"id": "B-GOOD", "phase": "P1", "required_adapter_family": "property", "policy": "BLOCK_APPLICABLE_CHECKS"},
    ]
    d_edge["feature_checks"].append({"id": 456, "phase": "P0", "check_ref": "Work-type resolution", "required_adapter_family": 789})  # type: ignore[attr-defined]
    r_edge = verify_playbook_content(loaded, known_check_ids=known, qualified_adapter_ids=frozenset(), checks_doc=d_edge)
    assert "P99" not in r_edge.phases_covered
    assert 456 not in r_edge.playbook_content["phase_checklists"]["P0"]  # type: ignore[index]
    assert 123 not in r_edge.playbook_content["phase_checklists"]["P1"]  # type: ignore[index]
    assert "B-GOOD" not in r_edge.playbook_content["phase_checklists"]["P1"]  # type: ignore[index]

    # Exact reason formatting on unknown_check_refs, unqualified_claimed_usable, brand_names_forbidden, unblocked_unqualified_families
    d_u = copy.deepcopy(doc)
    d_u["feature_checks"][0]["check_ref"] = "BAD-1"  # type: ignore[index]
    d_u["feature_checks"][1]["claimed_usable"] = True  # type: ignore[index]
    d_u["feature_checks"][2]["required_adapter_family"] = "unknown-fam"  # type: ignore[index]
    r_u = verify_playbook_content(loaded, known_check_ids=known, qualified_adapter_ids=frozenset(), checks_doc=d_u)
    assert "unknown_check_refs:BAD-1" in r_u.reasons
    assert "unqualified_claimed_usable:PY-B1-P1:repository-intelligence" in r_u.reasons
    assert "brand_names_forbidden:unknown-fam" in r_u.reasons

    # Non-list raw_fams & non-str family element in stack_pack
    assert verify_stack_pack_adapters(loaded, qualified_adapter_ids=frozenset(), checks_doc={"stack_pack": {"adapter_capability_families": "bad"}}).declared_families == ()
    sp_mix = verify_stack_pack_adapters(
        loaded, qualified_adapter_ids=frozenset(),
        checks_doc={"stack_pack": {"adapter_capability_families": [123, "", "property"]}, "blocked_checks": [{"required_adapter_family": "property", "policy": "BLOCK_APPLICABLE_CHECKS"}]},
    )
    assert sp_mix.declared_families == ("property",) and sp_mix.valid is True


def test_7c_sd3_and_sd4_verify_and_checks_robustness(tmp_path: pathlib.Path) -> None:
    """SD-3 (B7-R17) & SD-4: shared verifier statuses + graceful missing/malformed/oversize/10k checks.json."""
    import shutil
    from sclass.knowledge.decisions import append_decision_record, default_decision_log_path
    from sclass.knowledge.digest import MAX_ARTIFACT_BYTES, MAX_REFERENCE_COUNT, compute_manifest_signing_bytes, compute_pack_content_digest, compute_pack_evidence_digest
    from sclass.knowledge.verify import verify_and_resolve_pack
    from tests.helpers.block7_packs import generate_rehearsal_publisher

    known = _known_check_ids()
    # Unsigned tracked pack -> UNSIGNED_CANDIDATE (trusted=False)
    v_uns = verify_and_resolve_pack(PACK_DIR, workspace_root=tmp_path / "w_uns", known_check_ids=known)
    assert v_uns.resolution_status == "UNSIGNED_CANDIDATE"
    assert v_uns.trusted is False
    assert v_uns.projection_state == "QUARANTINED"

    # Tampered content byte -> INVALID, no digests pinned
    w_tamp = tmp_path / "w_tamp"
    pd_tamp = w_tamp / "packs" / "python-backend"
    shutil.copytree(PACK_DIR, pd_tamp)
    (pd_tamp / "content" / "checks.json").write_bytes((pd_tamp / "content" / "checks.json").read_bytes() + b" ")
    v_tamp = verify_and_resolve_pack(pd_tamp, workspace_root=w_tamp, known_check_ids=known)
    assert v_tamp.resolution_status == "INVALID" and v_tamp.skill_digests == () and v_tamp.trusted is False

    # Deleted LICENSE -> INVALID
    w_lic = tmp_path / "w_lic"
    pd_lic = w_lic / "packs" / "python-backend"
    shutil.copytree(PACK_DIR, pd_lic)
    (pd_lic / "LICENSE").unlink()
    v_lic = verify_and_resolve_pack(pd_lic, workspace_root=w_lic, known_check_ids=known)
    assert v_lic.resolution_status == "INVALID" and v_lic.skill_digests == () and v_lic.trusted is False

    # Signed pack with valid publisher -> RESOLVED (trusted=True)
    priv, tp_path = generate_rehearsal_publisher(tmp_path / "k_ok")
    w_ok = tmp_path / "w_ok"
    pd_ok = w_ok / "packs" / "python-backend"
    shutil.copytree(PACK_DIR, pd_ok)
    (pd_ok / "PACK-SIGNATURE-PENDING.md").unlink(missing_ok=True)
    m = json.loads((pd_ok / "pack.json").read_text(encoding="utf-8"))
    m.pop("signature", None)
    m["publisher_key_ref"] = "rehearsal-pub-1"
    m["content_digest"] = compute_pack_content_digest(pd_ok)
    m["evidence_digest"] = compute_pack_evidence_digest(pd_ok)
    m["signature"] = "ed25519:" + priv.sign(compute_manifest_signing_bytes(m)).hex()
    (pd_ok / "pack.json").write_text(json.dumps(m, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    v_ok = verify_and_resolve_pack(pd_ok, workspace_root=w_ok, trusted_publishers_path=tp_path, known_check_ids=known)
    assert v_ok.resolution_status == "RESOLVED" and v_ok.trusted is True and len(v_ok.skill_digests) == 1

    # Appended REVOKE record -> REVOKED, no digests pinned
    append_decision_record(
        default_decision_log_path(w_ok),
        action="REVOKE", pack_id="python-backend", version="1.0.0",
        manifest_bytes_digest=v_ok.pack.manifest_bytes_digest,
        content_digest=m["content_digest"], evidence_digest=m["evidence_digest"],
        kernel_version="6.0.1", stack_id="python-backend",
        authority_bundle_digest="sha256:" + "9" * 64,
    )
    v_rev = verify_and_resolve_pack(pd_ok, workspace_root=w_ok, trusted_publishers_path=tp_path, known_check_ids=known)
    assert v_rev.resolution_status == "REVOKED" and v_rev.revoked is True and v_rev.skill_digests == ()

    # SD-4: missing, malformed JSON, wrong type, oversize (>2 MiB), >10,000 refs NEVER raise
    cases = {
        "missing": None,
        "malformed": b"{bad",
        "wrong_type": b"[]",
        "oversize": b" " * (MAX_ARTIFACT_BYTES + 1),
        "too_many_refs": json.dumps({"feature_checks": [{}] * (MAX_REFERENCE_COUNT + 1)}).encode("utf-8"),
    }
    for name, raw in cases.items():
        d = tmp_path / f"sd4_{name}"
        (d / "content").mkdir(parents=True)
        if raw is not None:
            (d / "content" / "checks.json").write_bytes(raw)
        fake_lp = load_pack_manifest(d)
        r_pb = verify_playbook_content(fake_lp, known_check_ids=known, qualified_adapter_ids=frozenset())
        r_sp = verify_stack_pack_adapters(fake_lp, qualified_adapter_ids=frozenset())
        assert r_pb.valid is False and r_pb.reasons
        assert r_sp.valid is False and r_sp.reasons
