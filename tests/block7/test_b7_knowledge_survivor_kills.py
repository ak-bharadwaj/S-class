"""Targeted behavioural survivor-kill tests for knowledge/guidance/knowledge_gates (SD-8, zero kernel mocks)."""
from __future__ import annotations

import hashlib
import json
import os
import pathlib
import shutil
import tempfile

import pytest

from sclass.config.canonical import canonical_json_bytes, sha256_prefixed
from sclass.guidance.steppack import DEFAULT_COMPILER_VERSION, compute_compiler_digest
from sclass.knowledge import digest as kdigest
from sclass.knowledge.digest import (
    compute_manifest_signing_bytes,
    compute_pack_content_digest,
    compute_pack_evidence_digest,
    compute_pack_evidence_entries,
)
from sclass.knowledge.lint import lint_knowledge_pack
from sclass.knowledge.manifest import LoadedPack, load_pack_manifest
from sclass.knowledge.playbook import verify_playbook_content, verify_stack_pack_adapters
from sclass.knowledge.provenance import verify_pack_provenance_and_license
from sclass.knowledge.trust import SignatureVerificationOutcome, verify_pack_signature
from sclass.knowledge.verify import verify_and_resolve_pack
from sclass.knowledge.decisions import append_decision_record, default_decision_log_path
from sclass.lifecycle.knowledge_gates import (
    KNOWN_CHECK_IDS,
    evaluate_all_knowledge_gates,
    produce_pd_ch6_007_package_metadata,
)
from sclass.product.gate import GateState
from tests.helpers.block7_packs import generate_rehearsal_publisher
from tests.helpers.qualification_helpers import test_only_registry_authority

_REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
_TRACKED_PACK = _REPO_ROOT / "packs" / "python-backend"


def _copy_pack(dst: pathlib.Path) -> pathlib.Path:
    shutil.copytree(_TRACKED_PACK, dst)
    return dst


def _resign_pack(pack_dir: pathlib.Path, priv, *, publisher_ref: str = "rehearsal-pub-1") -> None:
    (pack_dir / "PACK-SIGNATURE-PENDING.md").unlink(missing_ok=True)
    m = json.loads((pack_dir / "pack.json").read_text(encoding="utf-8"))
    m["content_digest"] = compute_pack_content_digest(pack_dir)
    m["evidence_digest"] = compute_pack_evidence_digest(pack_dir)
    m.pop("signature", None)
    m["publisher_key_ref"] = publisher_ref
    m["signature"] = "ed25519:" + priv.sign(compute_manifest_signing_bytes(m)).hex()
    (pack_dir / "pack.json").write_text(json.dumps(m, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def test_steppack_compiler_digest_exact_formula() -> None:
    import sclass.guidance.steppack as sp_mod

    src_bytes = pathlib.Path(sp_mod.__file__).read_bytes()
    src_sha = "sha256:" + hashlib.sha256(src_bytes).hexdigest()
    expected_payload = canonical_json_bytes({"compiler_version": DEFAULT_COMPILER_VERSION, "source_sha256": src_sha})
    expected = "sha256:" + hashlib.sha256(expected_payload).hexdigest()
    assert compute_compiler_digest() == expected
    assert compute_compiler_digest("9.9.9") != expected


def test_knowledge_digest_evidence_walk_nested_content_and_sort(tmp_path: pathlib.Path) -> None:
    pack = tmp_path / "p"
    (pack / "content").mkdir(parents=True)
    (pack / "content" / "x.txt").write_bytes(b"root-content")
    # Nested directory named 'content' under provenance/ MUST be included in evidence entries.
    nested = pack / "provenance" / "content"
    nested.mkdir(parents=True)
    (nested / "inside.txt").write_bytes(b"keep-me")
    # Choose two filenames where sort-by-path != sort-by-hash.
    raw_a = b"alpha-0"
    raw_z = b"zeta-0"
    n = 0
    while sha256_prefixed(raw_a) <= sha256_prefixed(raw_z):
        n += 1
        raw_a = f"alpha-{n}".encode()
        raw_z = f"zeta-{n}".encode()
    (pack / "a.txt").write_bytes(raw_a)
    (pack / "z.txt").write_bytes(raw_z)
    entries = compute_pack_evidence_entries(pack)
    rels = [e[0] for e in entries]
    assert "provenance/content/inside.txt" in rels
    assert rels == sorted(rels)
    assert rels.index("a.txt") < rels.index("z.txt")


def test_knowledge_digest_symlink_dir_and_count_bound(tmp_path: pathlib.Path) -> None:
    # Symlink directory under pack root must raise even with followlinks check.
    pack = tmp_path / "p_sym"
    (pack / "content").mkdir(parents=True)
    ext = tmp_path / "ext"
    ext.mkdir()
    (ext / "f.txt").write_bytes(b"outside")
    os.symlink(ext, pack / "linkdir")
    with pytest.raises(ValueError, match="symlink directory"):
        compute_pack_evidence_entries(pack)

    # Bound check with a small module-level threshold override on our own pure helper (not kernel/runtime).
    # Create exact MAX_REFERENCE_COUNT+1 not via 10k files on disk: check error message contract when exceeded
    # is covered by testing the real >MAX check directly on a temp pack using the real function? No monkeypatch
    # of globals needed if fast — create 10,001 0-byte files only? Check runtime: ~0.2s on Linux tmpfs.
    pack_ev = tmp_path / "p_many_ev"
    (pack_ev / "content").mkdir(parents=True)
    pack_ct = tmp_path / "p_many_ct"
    (pack_ct / "content").mkdir(parents=True)
    # Only create files in one dir and hardlink/symlink? Symlinks forbidden. Touch 10,001 tiny files.
    for i in range(kdigest.MAX_REFERENCE_COUNT + 1):
        (pack_ev / f"e{i}").write_bytes(b"")
    with pytest.raises(ValueError, match=f"pack evidence file count exceeds {kdigest.MAX_REFERENCE_COUNT}"):
        compute_pack_evidence_entries(pack_ev)


def test_knowledge_lint_content_digest_mismatch_reason(tmp_path: pathlib.Path) -> None:
    pdir = _copy_pack(tmp_path / "p")
    (pdir / "content" / "checks.json").write_bytes((pdir / "content" / "checks.json").read_bytes() + b" ")
    pack = load_pack_manifest(pdir)
    assert not pack.content_digest_matches
    sig = SignatureVerificationOutcome(valid=False, verdict="signature_missing", publisher_key_ref=None)
    lo = lint_knowledge_pack(pack, signature_outcome=sig, known_check_ids=KNOWN_CHECK_IDS)
    assert lo.quarantined is True
    assert "content_digest_mismatch" in lo.reasons


def test_knowledge_manifest_evidence_digest_and_stack_ids_errors(tmp_path: pathlib.Path) -> None:
    pdir = _copy_pack(tmp_path / "p")
    m = json.loads((pdir / "pack.json").read_text(encoding="utf-8"))
    # Invalid evidence_digest prefix (not sha256:) and invalid supported_stack_ids element type.
    m["evidence_digest"] = "md5:" + "ab" * 32
    m["supported_stack_ids"] = [123]
    (pdir / "pack.json").write_text(json.dumps(m, sort_keys=True), encoding="utf-8")
    loaded = load_pack_manifest(pdir)
    assert "invalid_evidence_digest_format" in loaded.errors
    assert any("supported_stack_ids" in e for e in loaded.errors)
    assert loaded.evidence_digest_matches is False

    # Missing pack root -> evidence_digest_error:<msg>
    pdir2 = _copy_pack(tmp_path / "p2")
    # Put a symlink in root so compute_pack_evidence_digest raises ValueError.
    ext = tmp_path / "ext_f"
    ext.write_bytes(b"x")
    os.symlink(ext, pdir2 / "sym_ev")
    loaded2 = load_pack_manifest(pdir2)
    assert any(e.startswith("evidence_digest_error:") and len(e) > len("evidence_digest_error:") for e in loaded2.errors)
    assert loaded2.evidence_digest_matches is False


def test_knowledge_playbook_error_messages_and_unblocked_families(tmp_path: pathlib.Path) -> None:
    pdir = _copy_pack(tmp_path / "p")
    # Symlink content/checks.json escaping pack root -> checks_json_not_regular_file / path_escape
    outside = tmp_path / "outside_checks.json"
    outside.write_text("{}", encoding="utf-8")
    cpath = pdir / "content" / "checks.json"
    orig_checks = json.loads(cpath.read_text(encoding="utf-8"))
    cpath.unlink()
    os.symlink(outside, cpath)
    pack_sym = LoadedPack(
        pack_dir=pdir, manifest={}, manifest_bytes_digest="sha256:" + "ab" * 32,
        computed_content_digest="sha256:" + "cd" * 32, content_digest_matches=True,
        signature_present=False, errors=(),
    )
    sp_sym = verify_stack_pack_adapters(pack_sym, qualified_adapter_ids=frozenset())
    assert sp_sym.valid is False
    assert sp_sym.explicitly_blocks_applicable_checks is False
    assert len(sp_sym.reasons) == 1 and sp_sym.reasons[0]

    # Restore checks.json and test unknown_check_refs, unqualified_claimed_usable, unblocked_unqualified_families.
    cpath.unlink()
    bad_doc = json.loads(json.dumps(orig_checks))
    bad_doc["feature_checks"][0]["check_ref"] = "UNKNOWN-CHECK-999"
    bad_doc["feature_checks"][0]["requires_qualified_adapter"] = True
    bad_doc["feature_checks"][0]["required_adapter_family"] = "security"
    bad_doc["feature_checks"][0]["claimed_usable"] = True
    bad_doc["blocked_checks"] = [
        item for item in bad_doc.get("blocked_checks", [])
        if isinstance(item, dict) and item.get("required_adapter_family") != "security"
    ]
    bad_doc["blocked_checks"].append("not-a-mapping")
    cpath.write_text(json.dumps(bad_doc), encoding="utf-8")

    pb = verify_playbook_content(pack_sym, known_check_ids=KNOWN_CHECK_IDS, qualified_adapter_ids=frozenset())
    assert pb.valid is False
    assert any(r.startswith("unknown_check_refs:") and "UNKNOWN-CHECK-999" in r for r in pb.reasons)
    assert any(r.startswith("unqualified_claimed_usable:") for r in pb.reasons)

    # Without feature_checks -> valid must be False
    no_fc = dict(orig_checks)
    no_fc.pop("feature_checks", None)
    pb_nofc = verify_playbook_content(
        pack_sym, known_check_ids=KNOWN_CHECK_IDS, qualified_adapter_ids=frozenset(), checks_doc=no_fc
    )
    assert pb_nofc.valid is False
    assert "feature_checks_missing" in pb_nofc.reasons

    sp_bad = verify_stack_pack_adapters(pack_sym, qualified_adapter_ids=frozenset(), checks_doc=bad_doc)
    assert sp_bad.valid is False
    assert any(r.startswith("unblocked_unqualified_families:") for r in sp_bad.reasons)


def test_knowledge_provenance_symlinks_invalid_records_and_missing_content(tmp_path: pathlib.Path) -> None:
    # 1. Symlink provenance file -> license/provenance rejected
    p1 = _copy_pack(tmp_path / "p1")
    ext_src = tmp_path / "ext_source.json"
    ext_src.write_bytes((p1 / "provenance" / "source.json").read_bytes())
    (p1 / "provenance" / "source.json").unlink()
    os.symlink(ext_src, p1 / "provenance" / "source.json")
    o1 = verify_pack_provenance_and_license(load_pack_manifest(p1))
    assert o1.provenance_verified is False
    assert any("provenance_file_missing:" in r for r in o1.reasons)

    # 2. Invalid JSON provenance record
    p2 = _copy_pack(tmp_path / "p2")
    (p2 / "provenance" / "source.json").write_text("{bad json", encoding="utf-8")
    o2 = verify_pack_provenance_and_license(load_pack_manifest(p2))
    assert o2.provenance_verified is False
    assert any("provenance_record_invalid:" in r for r in o2.reasons)

    # 3. Non-object JSON provenance record
    p3 = _copy_pack(tmp_path / "p3")
    (p3 / "provenance" / "source.json").write_text("[]", encoding="utf-8")
    o3 = verify_pack_provenance_and_license(load_pack_manifest(p3))
    assert o3.provenance_verified is False
    assert any("provenance_record_not_object:" in r for r in o3.reasons)

    # 4. Non-canonical key/digest shape in file_sha256
    p4 = _copy_pack(tmp_path / "p4")
    src_doc = json.loads((p4 / "provenance" / "source.json").read_text(encoding="utf-8"))
    src_doc["file_sha256"]["content/x.md"] = "SHA256:" + "AB" * 32  # uppercase invalid
    (p4 / "provenance" / "source.json").write_text(json.dumps(src_doc), encoding="utf-8")
    o4 = verify_pack_provenance_and_license(load_pack_manifest(p4))
    assert o4.provenance_verified is False
    assert o4.public_url_only is True

    # 5. Uncovered file under content/
    p5 = _copy_pack(tmp_path / "p5")
    (p5 / "content" / "extra_uncovered.md").write_text("uncovered", encoding="utf-8")
    o5 = verify_pack_provenance_and_license(load_pack_manifest(p5))
    assert o5.provenance_verified is False
    assert any(r == "provenance_incomplete:content/extra_uncovered.md" for r in o5.reasons)

    # 6. Missing content/ directory
    p6 = _copy_pack(tmp_path / "p6")
    shutil.rmtree(p6 / "content")
    o6 = verify_pack_provenance_and_license(load_pack_manifest(p6))
    assert o6.provenance_verified is False
    assert any(r.startswith("provenance_incomplete:") and len(r) > len("provenance_incomplete:") for r in o6.reasons)


def test_knowledge_verify_and_resolve_all_status_branches(tmp_path: pathlib.Path) -> None:
    priv, tp = generate_rehearsal_publisher(tmp_path / "keys")

    # 1. workspace_root default decision log path with REVOKE
    ws = tmp_path / "ws"
    p_rev = _copy_pack(ws / "packs" / "python-backend")
    _resign_pack(p_rev, priv)
    loaded_rev = load_pack_manifest(p_rev)
    lg = default_decision_log_path(ws)
    append_decision_record(
        lg, action="REVOKE", pack_id=loaded_rev.pack_id, version=loaded_rev.version,
        manifest_bytes_digest=loaded_rev.manifest_bytes_digest,
        content_digest=loaded_rev.computed_content_digest,
        evidence_digest=loaded_rev.computed_evidence_digest,
        kernel_version="1.0.0", stack_id="python-backend",
        authority_bundle_digest="sha256:" + "11" * 32,
    )
    v_rev = verify_and_resolve_pack(p_rev, workspace_root=ws, trusted_publishers_path=tp, known_check_ids=KNOWN_CHECK_IDS)
    assert v_rev.resolution_status == "REVOKED"
    assert v_rev.revoked is True
    assert v_rev.trusted is False

    # 2. Missing pack.json (no pack_id/version/manifest)
    p_empty = tmp_path / "empty_pack"
    (p_empty / "content").mkdir(parents=True)
    v_empty = verify_and_resolve_pack(p_empty, trusted_publishers_path=tp, known_check_ids=KNOWN_CHECK_IDS)
    assert v_empty.resolution_status == "INVALID"
    assert v_empty.projection_state == "QUARANTINED"

    # 3. Signed pack with custom supported_stack_ids and bad signature -> QUARANTINED
    p_badsig = _copy_pack(tmp_path / "p_badsig")
    _resign_pack(p_badsig, priv)
    m = json.loads((p_badsig / "pack.json").read_text(encoding="utf-8"))
    m["supported_stack_ids"] = ["custom-stack"]
    m["signature"] = "ed25519:" + "00" * 64
    (p_badsig / "pack.json").write_text(json.dumps(m, sort_keys=True), encoding="utf-8")
    v_badsig = verify_and_resolve_pack(p_badsig, trusted_publishers_path=tp, known_check_ids=KNOWN_CHECK_IDS)
    assert v_badsig.resolution_status == "QUARANTINED"
    assert v_badsig.trusted is False
    assert v_badsig.signature.verdict in v_badsig.reasons

    # 4. Pack with missing LICENSE -> INVALID (not UNSIGNED_CANDIDATE)
    p_nolic = _copy_pack(tmp_path / "p_nolic")
    (p_nolic / "LICENSE").unlink()
    v_nolic = verify_and_resolve_pack(p_nolic, trusted_publishers_path=tp, known_check_ids=KNOWN_CHECK_IDS)
    assert v_nolic.resolution_status == "INVALID"

    # 5. Clean signed pack -> RESOLVED and trusted=True
    p_ok = _copy_pack(tmp_path / "p_ok")
    _resign_pack(p_ok, priv)
    v_ok = verify_and_resolve_pack(p_ok, trusted_publishers_path=tp, known_check_ids=KNOWN_CHECK_IDS)
    assert v_ok.resolution_status == "RESOLVED"
    assert v_ok.trusted is True

    # 6. Signed pack with lint quarantine (unknown check refs) -> QUARANTINED
    v_q = verify_and_resolve_pack(
        p_ok, trusted_publishers_path=tp, known_check_ids=frozenset(),
    )
    assert v_q.resolution_status == "QUARANTINED"
    assert v_q.trusted is False


def test_knowledge_gates_corrupt_log_and_missing_egm_provenance(tmp_path: pathlib.Path) -> None:
    # produce_pd_ch6_007_package_metadata: has_prov=True, has_evidence=False -> provenance/license_reference is None
    p_noev = _copy_pack(tmp_path / "p_noev")
    m = json.loads((p_noev / "pack.json").read_text(encoding="utf-8"))
    m["evidence_digest"] = "sha256:" + "11" * 32  # mismatch -> evidence_digest_matches=False
    (p_noev / "pack.json").write_text(json.dumps(m, sort_keys=True), encoding="utf-8")
    loaded_noev = load_pack_manifest(p_noev)
    assert loaded_noev.evidence_digest_matches is False
    sig_miss = verify_pack_signature(loaded_noev)
    prov_ok = verify_pack_provenance_and_license(loaded_noev)
    out_007, rec_007 = produce_pd_ch6_007_package_metadata(
        loaded_noev, sig_miss, prov_ok, authority=test_only_registry_authority()
    )
    assert out_007.state is not GateState.SATISFIED
    assert rec_007["inputs"]["package_metadata"]["provenance"] is None
    assert rec_007["inputs"]["package_metadata"]["license_reference"] is None

    # Corrupt decision log must force revocation_present=True (PD-CH6-003 not SATISFIED, projection REVOKED)
    ws = tmp_path / "ws_badlog"
    p_good = _copy_pack(ws / "packs" / "python-backend")
    priv, tp = generate_rehearsal_publisher(tmp_path / "keys2")
    _resign_pack(p_good, priv)
    lg = default_decision_log_path(ws)
    lg.parent.mkdir(parents=True, exist_ok=True)
    lg.write_text("{corrupt json line\n", encoding="utf-8")
    outs, _, sec = evaluate_all_knowledge_gates(
        workspace_root=ws, pack_dir=p_good, trusted_publishers_path=tp,
        known_check_ids=KNOWN_CHECK_IDS, authority=test_only_registry_authority(),
    )
    assert sec["packs"][0]["projection_state"] == "REVOKED"
    assert outs["PD-CH6-003"].state is not GateState.SATISFIED

    # Missing/whitespace packs/egm-review/PROVENANCE.json -> PD-CH6-015/016 MISSING
    ws_egm = tmp_path / "ws_egm"
    shutil.copytree(_REPO_ROOT / "packs" / "egm-review", ws_egm / "packs" / "egm-review")
    egm_prov = ws_egm / "packs" / "egm-review" / "PROVENANCE.json"
    egm_prov.write_text(json.dumps({"pack_name": "   ", "commit_sha": "   "}), encoding="utf-8")
    outs_ws, _, _ = evaluate_all_knowledge_gates(
        workspace_root=ws_egm, pack_dir=p_good, trusted_publishers_path=tp,
        known_check_ids=KNOWN_CHECK_IDS, authority=test_only_registry_authority(),
    )
    assert outs_ws["PD-CH3-006"].state is GateState.MISSING
    egm_prov.unlink()
    outs_no_egm, _, _ = evaluate_all_knowledge_gates(
        workspace_root=ws_egm, pack_dir=p_good, trusted_publishers_path=tp,
        known_check_ids=KNOWN_CHECK_IDS, authority=test_only_registry_authority(),
    )
    assert outs_no_egm["PD-CH3-006"].state is GateState.MISSING


def test_decisions_rejects_str_subclass_manifest_digest(tmp_path: pathlib.Path) -> None:
    from sclass.knowledge.decisions import derive_pack_decision_state, load_decision_log

    class _SpoofStr(str):
        def __eq__(self, other: object) -> bool:
            return True

        def __ne__(self, other: object) -> bool:
            return False

    lg = tmp_path / "decisions.jsonl"
    d = "sha256:" + "a" * 64
    append_decision_record(
        lg, action="ACTIVATE", pack_id="p1", version="1.0.0",
        manifest_bytes_digest=d, content_digest=d, evidence_digest=d,
        kernel_version="1.0.0", stack_id="python-backend",
        authority_bundle_digest="sha256:" + "b" * 64,
    )
    st = load_decision_log(lg)
    activated, revoked, _, _ = derive_pack_decision_state(
        st, pack_id="p1", version="1.0.0",
        manifest_bytes_digest=_SpoofStr(d), content_digest=d, evidence_digest=d,
    )
    assert activated is False
    assert revoked is False
