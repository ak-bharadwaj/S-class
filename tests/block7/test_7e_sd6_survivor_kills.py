"""Behavioural killer tests for SD-6 survivors in Block 7 Fix Order 1 modules (L14)."""
from __future__ import annotations

import json
import pathlib
import shutil

import pytest

from sclass.config.canonical import sha256_prefixed
from sclass.knowledge.decisions import (
    GENESIS_DECISION_DIGEST,
    DecisionLogState,
    append_decision_record,
    default_decision_log_path,
    derive_pack_decision_state,
    load_decision_log,
)
from sclass.knowledge.digest import (
    compute_manifest_signing_bytes,
    compute_pack_content_digest,
    compute_pack_evidence_digest,
    compute_pack_evidence_entries,
)
from sclass.knowledge.lint import lint_knowledge_pack
from sclass.knowledge.manifest import load_pack_manifest
from sclass.knowledge.provenance import verify_pack_provenance_and_license
from sclass.knowledge.trust import verify_pack_signature
from sclass.knowledge.verify import verify_and_resolve_pack
from sclass.lifecycle.knowledge_gates import KNOWN_CHECK_IDS
from tests.helpers.block7_packs import generate_rehearsal_publisher

_REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]


def _signed_copy(tmp_path: pathlib.Path, name: str = "pack"):
    priv, tp = generate_rehearsal_publisher(tmp_path / f"k_{name}")
    pd = tmp_path / name
    shutil.copytree(_REPO_ROOT / "packs" / "python-backend", pd)
    (pd / "PACK-SIGNATURE-PENDING.md").unlink(missing_ok=True)
    m = json.loads((pd / "pack.json").read_text(encoding="utf-8"))
    m.pop("signature", None)
    m["publisher_key_ref"] = "rehearsal-pub-1"
    m["evidence_digest"] = compute_pack_evidence_digest(pd)
    m["signature"] = "ed25519:" + priv.sign(compute_manifest_signing_bytes(m)).hex()
    (pd / "pack.json").write_text(json.dumps(m, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return pd, tp, m


def test_sd6_decisions_full_branch_kills(tmp_path: pathlib.Path) -> None:
    log = default_decision_log_path(tmp_path)
    assert log == tmp_path / ".sclass" / "knowledge" / "decisions.jsonl"

    # Absent log -> valid empty genesis
    st0 = load_decision_log(log)
    assert st0.valid is True
    assert st0.records == ()
    assert st0.head_digest == GENESIS_DECISION_DIGEST
    assert st0.reasons == ()

    # Directory instead of regular file -> fail closed
    dir_log = tmp_path / "dir_log"
    dir_log.mkdir()
    st_dir = load_decision_log(dir_log)
    assert st_dir.valid is False
    assert st_dir.records == ()
    assert st_dir.head_digest == GENESIS_DECISION_DIGEST
    assert st_dir.reasons == ("decision_log_invalid:not_regular_file",)

    # Invalid UTF-8 bytes -> read_error
    bad_utf = tmp_path / "bad_utf.jsonl"
    bad_utf.write_bytes(b"\xff\xfe\xfd")
    st_utf = load_decision_log(bad_utf)
    assert st_utf.valid is False
    assert st_utf.head_digest == GENESIS_DECISION_DIGEST
    assert "decision_log_invalid:read_error:" in st_utf.reasons[0]

    # Bad JSON line
    bad_json = tmp_path / "bad_json.jsonl"
    bad_json.write_text("{not json\n", encoding="utf-8")
    st_json = load_decision_log(bad_json)
    assert st_json.valid is False
    assert st_json.reasons[0].startswith("decision_log_invalid:line_0_json:")

    # Non-object JSON line
    arr_json = tmp_path / "arr.jsonl"
    arr_json.write_text("[1,2,3]\n", encoding="utf-8")
    st_arr = load_decision_log(arr_json)
    assert st_arr.valid is False
    assert st_arr.reasons == ("decision_log_invalid:line_0_not_object",)

    # Keys mismatch
    km = tmp_path / "km.jsonl"
    km.write_text(json.dumps({"action": "REVOKE"}) + "\n", encoding="utf-8")
    st_km = load_decision_log(km)
    assert st_km.valid is False
    assert st_km.reasons == ("decision_log_invalid:line_0_keys_mismatch",)

    # Empty/non-str field value
    base_kwargs = dict(
        pack_id="python-backend",
        version="1.0.0",
        manifest_bytes_digest="sha256:" + "1" * 64,
        content_digest="sha256:" + "2" * 64,
        evidence_digest="sha256:" + "3" * 64,
        kernel_version="6.0.1",
        stack_id="python-backend",
        authority_bundle_digest="sha256:" + "4" * 64,
    )
    r1 = append_decision_record(log, action="REVOKE", **base_kwargs)
    assert r1["prev_record_digest"] == GENESIS_DECISION_DIGEST
    assert r1["record_digest"].startswith("sha256:")

    # Bad field type
    bad_type = tmp_path / "bad_type.jsonl"
    rec_bt = dict(r1, version=123)
    bad_type.write_text(json.dumps(rec_bt) + "\n", encoding="utf-8")
    st_bt = load_decision_log(bad_type)
    assert st_bt.valid is False
    assert st_bt.reasons == ("decision_log_invalid:line_0_invalid_field_type",)

    # Empty field value
    bad_empty = tmp_path / "bad_empty.jsonl"
    rec_em = dict(r1, version="")
    bad_empty.write_text(json.dumps(rec_em) + "\n", encoding="utf-8")
    assert load_decision_log(bad_empty).reasons == ("decision_log_invalid:line_0_invalid_field_type",)

    # Invalid action
    bad_act = tmp_path / "bad_act.jsonl"
    rec_act = dict(r1, action="MAYBE")
    bad_act.write_text(json.dumps(rec_act) + "\n", encoding="utf-8")
    assert load_decision_log(bad_act).reasons == ("decision_log_invalid:line_0_invalid_action",)

    # Chain break
    bad_chain = tmp_path / "bad_chain.jsonl"
    rec_ch = dict(r1, prev_record_digest="sha256:" + "f" * 64)
    bad_chain.write_text(json.dumps(rec_ch) + "\n", encoding="utf-8")
    assert load_decision_log(bad_chain).reasons == ("decision_log_invalid:line_0_chain_break",)

    # Digest mismatch
    bad_dig = tmp_path / "bad_dig.jsonl"
    rec_dg = dict(r1, record_digest="sha256:" + "e" * 64)
    bad_dig.write_text(json.dumps(rec_dg) + "\n", encoding="utf-8")
    assert load_decision_log(bad_dig).reasons == ("decision_log_invalid:line_0_digest_mismatch",)

    # Append rejects invalid action, empty fields, and corrupt log
    with pytest.raises(ValueError, match="invalid decision action"):
        append_decision_record(log, action="NOPE", **base_kwargs)
    with pytest.raises(ValueError, match="non-empty strings"):
        append_decision_record(log, action="ACTIVATE", **{**base_kwargs, "stack_id": ""})
    with pytest.raises(ValueError, match="decision_log_invalid"):
        append_decision_record(bad_json, action="REVOKE", **base_kwargs)

    # Derive state: blank lines tolerated; REVOKE -> ACTIVATE -> REVOKE; pack_id and version filtering
    log_ws = tmp_path / "ws_dec.jsonl"
    append_decision_record(log_ws, action="REVOKE", **base_kwargs)
    with log_ws.open("a", encoding="utf-8") as fh:
        fh.write("\n   \n")
    # SD-9: later valid-chain ACTIVATE cannot undo a sticky REVOKE for same (pack_id, version)
    append_decision_record(log_ws, action="ACTIVATE", **base_kwargs)
    append_decision_record(log_ws, action="REVOKE", **{**base_kwargs, "pack_id": "other-pack"})
    append_decision_record(log_ws, action="REVOKE", **{**base_kwargs, "version": "2.0.0"})
    st_ws = load_decision_log(log_ws)
    assert st_ws.valid is True
    assert len(st_ws.records) == 4
    act, rev, rrecs, reasons = derive_pack_decision_state(
        st_ws,
        pack_id="python-backend",
        version="1.0.0",
        manifest_bytes_digest=base_kwargs["manifest_bytes_digest"],
        content_digest=base_kwargs["content_digest"],
        evidence_digest=base_kwargs["evidence_digest"],
    )
    assert act is False and rev is True and len(rrecs) == 1 and reasons == ("pack_revoked_by_decision_log",)
    # Separate ACTIVATE-only log: requires exact match on all 3 digests (same version, changed content -> not activated)
    log_act = tmp_path / "ws_act_only.jsonl"
    append_decision_record(log_act, action="ACTIVATE", **base_kwargs)
    st_act = load_decision_log(log_act)
    assert derive_pack_decision_state(st_act, pack_id="python-backend", version="1.0.0") == (False, False, (), ())
    assert derive_pack_decision_state(
        st_act,
        pack_id="python-backend",
        version="1.0.0",
        manifest_bytes_digest=base_kwargs["manifest_bytes_digest"],
        content_digest=base_kwargs["content_digest"],
        evidence_digest=base_kwargs["evidence_digest"],
    ) == (True, False, (), ())
    assert derive_pack_decision_state(
        st_act,
        pack_id="python-backend",
        version="1.0.0",
        manifest_bytes_digest=base_kwargs["manifest_bytes_digest"],
        content_digest="sha256:" + "9" * 64,
        evidence_digest=base_kwargs["evidence_digest"],
    ) == (False, False, (), ())
    assert derive_pack_decision_state(
        st_act,
        pack_id="python-backend",
        version="1.0.0",
        manifest_bytes_digest="sha256:" + "9" * 64,
        content_digest=base_kwargs["content_digest"],
        evidence_digest=base_kwargs["evidence_digest"],
    ) == (False, False, (), ())
    assert derive_pack_decision_state(
        st_act,
        pack_id="python-backend",
        version="1.0.0",
        manifest_bytes_digest=base_kwargs["manifest_bytes_digest"],
        content_digest=base_kwargs["content_digest"],
        evidence_digest="sha256:" + "9" * 64,
    ) == (False, False, (), ())
    # Different version sees its own REVOKE
    act2, rev2, rrecs2, reasons2 = derive_pack_decision_state(st_ws, pack_id="python-backend", version="2.0.0")
    assert act2 is False and rev2 is True
    assert len(rrecs2) == 1 and rrecs2[0]["pack_id"] == "python-backend"
    assert rrecs2[0]["version"] == "2.0.0" and rrecs2[0]["effective"] is True
    assert rrecs2[0]["record_digest"].startswith("sha256:")
    assert rrecs2[0]["authority_bundle_digest"] == base_kwargs["authority_bundle_digest"]
    assert reasons2 == ("pack_revoked_by_decision_log",)
    # Corrupt log fails closed with wildcard version when omitted
    corrupt_st = DecisionLogState(log_path=bad_json, records=(), valid=False, head_digest=GENESIS_DECISION_DIGEST, reasons=("decision_log_invalid:x",))
    ac, rv, rr, rs = derive_pack_decision_state(corrupt_st, pack_id="python-backend", version=None)
    assert ac is False and rv is True and rr[0]["pack_id"] == "python-backend"
    assert rr[0]["version"] == "*" and rr[0]["effective"] is True and rr[0]["reason"] == "decision_log_invalid"
    assert rs == ("decision_log_invalid:x",)
    _, _, rr_v, _ = derive_pack_decision_state(corrupt_st, pack_id="python-backend", version="1.2.3")
    assert rr_v[0]["version"] == "1.2.3"


def test_sd6_verify_full_branch_kills(tmp_path: pathlib.Path) -> None:
    pd, tp, _ = _signed_copy(tmp_path, "clean")
    v = verify_and_resolve_pack(
        pd,
        workspace_root=tmp_path,
        trusted_publishers_path=tp,
        known_check_ids=KNOWN_CHECK_IDS,
    )
    assert v.resolution_status == "RESOLVED"
    assert v.trusted is True
    assert v.revoked is False
    assert v.skill_digests and v.pack_digests
    pin = v.to_pin_dict()
    assert set(pin.keys()) == {
        "skill_digests", "pack_digests", "resolution_status", "projection_state",
        "trusted", "revoked", "decision_log_valid", "decision_log_head", "reasons",
    }
    assert pin["skill_digests"] == v.skill_digests
    assert pin["pack_digests"] == v.pack_digests
    assert pin["resolution_status"] == "RESOLVED"
    assert pin["projection_state"] == v.projection_state
    assert pin["trusted"] is True
    assert pin["revoked"] is False
    assert pin["decision_log_valid"] is True
    assert pin["decision_log_head"] == GENESIS_DECISION_DIGEST
    assert pin["reasons"] == ()

    # Unsigned tracked pack -> UNSIGNED_CANDIDATE, trusted=False, pins present
    v_un = verify_and_resolve_pack(
        _REPO_ROOT / "packs" / "python-backend",
        workspace_root=tmp_path,
        known_check_ids=KNOWN_CHECK_IDS,
    )
    assert v_un.resolution_status == "UNSIGNED_CANDIDATE"
    assert v_un.trusted is False
    assert v_un.skill_digests and v_un.pack_digests
    assert "signature_missing" in v_un.reasons

    # Bad signature (untrusted publisher) -> QUARANTINED, trusted=False
    empty_tp = tmp_path / "empty_tp.json"
    empty_tp.write_text('{"publishers": {}}\n', encoding="utf-8")
    v_q = verify_and_resolve_pack(
        pd,
        workspace_root=tmp_path,
        trusted_publishers_path=empty_tp,
        known_check_ids=KNOWN_CHECK_IDS,
    )
    assert v_q.resolution_status == "QUARANTINED"
    assert v_q.trusted is False
    assert v_q.skill_digests and v_q.pack_digests

    # Invalid evidence_digest -> INVALID, empty pins
    pd_bad_ev = tmp_path / "bad_ev"
    shutil.copytree(pd, pd_bad_ev)
    (pd_bad_ev / "provenance" / "smuggled.json").write_text("{}\n", encoding="utf-8")
    v_inv = verify_and_resolve_pack(
        pd_bad_ev,
        workspace_root=tmp_path,
        trusted_publishers_path=tp,
        known_check_ids=KNOWN_CHECK_IDS,
    )
    assert v_inv.resolution_status == "INVALID"
    assert v_inv.trusted is False
    assert v_inv.skill_digests == () and v_inv.pack_digests == ()

    # Revoked via real decision log (also using default log fallback when workspace_root=None)
    ws_rev = tmp_path / "ws_rev"
    pd_rev = ws_rev / "packs" / "python-backend"
    shutil.copytree(pd, pd_rev)
    append_decision_record(
        default_decision_log_path(ws_rev),
        action="REVOKE",
        pack_id="python-backend",
        version="1.0.0",
        manifest_bytes_digest="sha256:" + "1" * 64,
        content_digest=compute_pack_content_digest(pd_rev),
        evidence_digest=compute_pack_evidence_digest(pd_rev),
        kernel_version="6.0.1",
        stack_id="python-backend",
        authority_bundle_digest="sha256:" + "2" * 64,
    )
    v_rev = verify_and_resolve_pack(
        pd_rev,
        trusted_publishers_path=tp,
        known_check_ids=KNOWN_CHECK_IDS,
    )
    assert v_rev.resolution_status == "REVOKED"
    assert v_rev.revoked is True
    assert v_rev.trusted is False
    assert v_rev.skill_digests == () and v_rev.pack_digests == ()
    assert "pack_revoked_by_decision_log" in v_rev.reasons

    # Explicit decision_log_path overrides workspace_root
    other_log = tmp_path / "other.jsonl"
    v_ovr = verify_and_resolve_pack(
        pd_rev,
        workspace_root=ws_rev,
        decision_log_path=other_log,
        trusted_publishers_path=tp,
        known_check_ids=KNOWN_CHECK_IDS,
    )
    assert v_ovr.resolution_status == "RESOLVED"
    assert v_ovr.revoked is False


def test_sd6_digest_manifest_provenance_lint_kills(tmp_path: pathlib.Path) -> None:
    pd, tp, _ = _signed_copy(tmp_path, "dpack")

    # digest.py: evidence entries exclude content/**, pack.json, PACK-SIGNATURE-PENDING.md
    (pd / "PACK-SIGNATURE-PENDING.md").write_text("pending\n", encoding="utf-8")
    ev_entries = compute_pack_evidence_entries(pd)
    rels = [e[0] for e in ev_entries]
    assert "LICENSE" in rels
    assert "provenance/license.json" in rels
    assert "pack.json" not in rels
    assert "PACK-SIGNATURE-PENDING.md" not in rels
    assert not any(r.startswith("content/") for r in rels)
    assert ev_entries == sorted(ev_entries, key=lambda x: x[0])

    # Missing dir / symlink root / symlink subdir
    with pytest.raises(ValueError, match="pack directory missing"):
        compute_pack_evidence_entries(tmp_path / "missing_dir")
    sym_root = tmp_path / "sym_root"
    sym_root.symlink_to(pd)
    with pytest.raises(ValueError, match="must not be a symlink"):
        compute_pack_evidence_entries(sym_root)
    sym_sub = pd / "sym_sub"
    sym_sub.symlink_to(tmp_path)
    with pytest.raises(ValueError, match="symlink directory forbidden"):
        compute_pack_evidence_entries(pd)
    sym_sub.unlink()

    # provenance.py: invalid policy JSON / wrong schema_version / non-list allowed_spdx
    bad_pol = tmp_path / "bad_pol.json"
    bad_pol.write_text("{not json", encoding="utf-8")
    loaded = load_pack_manifest(pd)
    assert verify_pack_provenance_and_license(loaded, license_policy_path=bad_pol).license_verified is False
    bad_pol.write_text('{"schema_version": "2.0", "allowed_spdx": ["Apache-2.0"]}\n', encoding="utf-8")
    assert verify_pack_provenance_and_license(loaded, license_policy_path=bad_pol).license_verified is False
    bad_pol.write_text('{"schema_version": "1.0", "allowed_spdx": "Apache-2.0"}\n', encoding="utf-8")
    assert verify_pack_provenance_and_license(loaded, license_policy_path=bad_pol).license_verified is False
    bad_pol.write_text('{"schema_version": "1.0", "allowed_spdx": ["Apache-2.0"]}\n', encoding="utf-8")
    assert verify_pack_provenance_and_license(loaded, license_policy_path=bad_pol).license_verified is True

    # provenance.py: symlink file & path traversal rejected
    pd_sym = tmp_path / "psym"
    shutil.copytree(pd, pd_sym)
    (pd_sym / "content" / "extra_sym.md").symlink_to(pd_sym / "LICENSE")
    l_sym = load_pack_manifest(pd_sym)
    p_sym = verify_pack_provenance_and_license(l_sym)
    assert p_sym.provenance_verified is False

    # provenance.py: forged path outside pack in file_sha256
    pd_trav = tmp_path / "ptrav"
    shutil.copytree(pd, pd_trav)
    src_doc = json.loads((pd_trav / "provenance" / "source.json").read_text(encoding="utf-8"))
    src_doc["file_sha256"]["../outside.txt"] = sha256_prefixed(b"x")
    (pd_trav / "provenance" / "source.json").write_text(json.dumps(src_doc) + "\n", encoding="utf-8")
    p_trav = verify_pack_provenance_and_license(load_pack_manifest(pd_trav))
    assert p_trav.provenance_verified is False
    assert any("provenance_incomplete:../outside.txt" in r for r in p_trav.reasons)

    # provenance.py: invalid JSON in provenance record
    pd_pj = tmp_path / "ppj"
    shutil.copytree(pd, pd_pj)
    (pd_pj / "provenance" / "source.json").write_text("{bad", encoding="utf-8")
    p_pj = verify_pack_provenance_and_license(load_pack_manifest(pd_pj))
    assert p_pj.provenance_verified is False
    assert any("provenance_record_invalid" in r for r in p_pj.reasons)

    # manifest.py: invalid evidence_digest format & mismatch
    pd_mf = tmp_path / "pmf"
    shutil.copytree(pd, pd_mf)
    mm = json.loads((pd_mf / "pack.json").read_text(encoding="utf-8"))
    mm["evidence_digest"] = "sha256:" + "0" * 64
    (pd_mf / "pack.json").write_text(json.dumps(mm) + "\n", encoding="utf-8")
    lmf = load_pack_manifest(pd_mf)
    assert "invalid_evidence_digest_format" in lmf.errors
    assert "evidence_digest_mismatch" in lmf.errors
    assert lmf.evidence_digest_matches is False
    sig_mf = verify_pack_signature(lmf, trusted_publishers_path=tp)
    lint_mf = lint_knowledge_pack(lmf, signature_outcome=sig_mf, known_check_ids=KNOWN_CHECK_IDS)
    assert lint_mf.quarantined is True
    assert "evidence_digest_mismatch" in lint_mf.reasons


def test_sd6_playbook_checks_json_robustness_kills(tmp_path: pathlib.Path) -> None:
    from sclass.knowledge.playbook import (
        MAX_ARTIFACT_BYTES,
        MAX_REFERENCE_COUNT,
        _try_load_checks_document,
        load_checks_document,
        verify_playbook_content,
        verify_stack_pack_adapters,
    )

    # Missing checks.json
    empty = tmp_path / "empty_pb"
    empty.mkdir()
    doc, errs = _try_load_checks_document(empty)
    assert doc is None and errs == ("checks_json_missing",)
    with pytest.raises(ValueError, match="checks_json_missing"):
        load_checks_document(empty)

    # Symlink checks.json
    sym = tmp_path / "sym_pb"
    (sym / "content").mkdir(parents=True)
    target = tmp_path / "real.json"
    target.write_text("{}", encoding="utf-8")
    (sym / "content" / "checks.json").symlink_to(target)
    doc, errs = _try_load_checks_document(sym)
    assert doc is None and errs == ("checks_json_not_regular_file",)

    # Directory instead of file
    dirp = tmp_path / "dir_pb"
    (dirp / "content" / "checks.json").mkdir(parents=True)
    doc, errs = _try_load_checks_document(dirp)
    assert doc is None and errs == ("checks_json_not_regular_file",)

    # Oversize > 2 MiB
    big = tmp_path / "big_pb"
    (big / "content").mkdir(parents=True)
    (big / "content" / "checks.json").write_bytes(b" " * (MAX_ARTIFACT_BYTES + 1))
    doc, errs = _try_load_checks_document(big)
    assert doc is None and errs[0].startswith("checks_json_size_bound_exceeded:")

    # Invalid JSON / non-UTF-8
    inv = tmp_path / "inv_pb"
    (inv / "content").mkdir(parents=True)
    (inv / "content" / "checks.json").write_text("{bad", encoding="utf-8")
    doc, errs = _try_load_checks_document(inv)
    assert doc is None and errs[0].startswith("checks_json_invalid:")

    # Non-object JSON
    arr = tmp_path / "arr_pb"
    (arr / "content").mkdir(parents=True)
    (arr / "content" / "checks.json").write_text("[]", encoding="utf-8")
    doc, errs = _try_load_checks_document(arr)
    assert doc is None and errs == ("checks_json_not_object",)
    with pytest.raises(ValueError, match="checks.json must be a JSON object"):
        load_checks_document(arr)

    # Too many refs across feature_checks / bugfix_checks / blocked_checks
    many = tmp_path / "many_pb"
    (many / "content").mkdir(parents=True)
    (many / "content" / "checks.json").write_text(
        json.dumps({"feature_checks": [{}] * (MAX_REFERENCE_COUNT + 1)}),
        encoding="utf-8",
    )
    doc, errs = _try_load_checks_document(many)
    assert doc is None and errs[0].startswith("checks_json_reference_bound_exceeded:")

    # verify_playbook_content and verify_stack_pack_adapters return invalid outcomes without raising
    pd, _, _ = _signed_copy(tmp_path, "pb_missing")
    (pd / "content" / "checks.json").unlink()
    lp = load_pack_manifest(pd)
    pr = verify_playbook_content(lp, known_check_ids=KNOWN_CHECK_IDS, qualified_adapter_ids=frozenset())
    assert pr.valid is False and "checks_json_missing" in pr.reasons
    sr = verify_stack_pack_adapters(lp, qualified_adapter_ids=frozenset())
    assert sr.valid is False and "checks_json_missing" in sr.reasons


def test_sd6_round3_decisions_verify_kg_kills(tmp_path: pathlib.Path) -> None:
    from dataclasses import FrozenInstanceError
    from sclass.lifecycle.knowledge_gates import evaluate_all_knowledge_gates
    from tests.helpers.qualification_helpers import test_only_registry_authority

    # decisions.py frozen dataclass + valid=False checks + sorted JSON + LF + exact error message
    st0 = DecisionLogState(log_path=tmp_path / "x", records=(), valid=True, head_digest=GENESIS_DECISION_DIGEST, reasons=())
    with pytest.raises(FrozenInstanceError):
        st0.valid = False  # type: ignore[misc]

    log = tmp_path / "dec_r3.jsonl"
    kw = dict(
        pack_id="python-backend", version="1.0.0",
        manifest_bytes_digest="sha256:" + "1" * 64,
        content_digest="sha256:" + "2" * 64,
        evidence_digest="sha256:" + "3" * 64,
        kernel_version="6.0.1", stack_id="python-backend",
        authority_bundle_digest="sha256:" + "4" * 64,
    )
    r1 = append_decision_record(log, action="REVOKE", **kw)
    raw = log.read_bytes()
    assert b"\r" not in raw
    line_txt = raw.decode("utf-8").splitlines()[0]
    parsed_keys = list(json.loads(line_txt).keys())
    assert parsed_keys == sorted(parsed_keys)

    bad_act = tmp_path / "ba.jsonl"
    bad_act.write_text(json.dumps(dict(r1, action="INVALID")) + "\n", encoding="utf-8")
    st_ba = load_decision_log(bad_act)
    assert st_ba.valid is False and st_ba.reasons == ("decision_log_invalid:line_0_invalid_action",)

    bad_ch = tmp_path / "bc.jsonl"
    bad_ch.write_text(json.dumps(dict(r1, prev_record_digest="sha256:" + "a" * 64)) + "\n", encoding="utf-8")
    st_bc = load_decision_log(bad_ch)
    assert st_bc.valid is False and st_bc.reasons == ("decision_log_invalid:line_0_chain_break",)

    with pytest.raises(ValueError, match="decision_log_invalid:line_0_chain_break"):
        append_decision_record(bad_ch, action="ACTIVATE", **kw)

    # verify.py frozen + kernel_version + public_url_only -> INVALID + empty pins
    pd, tp, _ = _signed_copy(tmp_path, "v_r3")
    v_ok = verify_and_resolve_pack(pd, workspace_root=tmp_path, trusted_publishers_path=tp, known_check_ids=KNOWN_CHECK_IDS, kernel_version="6.0.1")
    with pytest.raises(FrozenInstanceError):
        v_ok.trusted = False  # type: ignore[misc]
    assert v_ok.projection_state != "REPLACED"
    v_kv = verify_and_resolve_pack(pd, workspace_root=tmp_path, trusted_publishers_path=tp, known_check_ids=KNOWN_CHECK_IDS, kernel_version="9.9.9")
    assert v_kv.resolution_status == "QUARANTINED"

    # public_url_only provenance -> INVALID with empty pins
    pd_url = tmp_path / "v_url"
    shutil.copytree(pd, pd_url)
    (pd_url / "provenance" / "source.json").write_text(json.dumps({"source_url": "https://example.invalid/repo"}) + "\n", encoding="utf-8")
    v_url = verify_and_resolve_pack(pd_url, workspace_root=tmp_path, trusted_publishers_path=tp, known_check_ids=KNOWN_CHECK_IDS)
    assert v_url.resolution_status == "INVALID"
    assert v_url.skill_digests == () and v_url.pack_digests == ()

    # knowledge_gates.py: evidence_digest mismatch makes PD-CH6-007 MISSING; decision_log section keys exact
    ws = tmp_path / "ws_kg"
    ws.mkdir()
    pd_ev = ws / "packs" / "python-backend"
    shutil.copytree(pd, pd_ev)
    (pd_ev / "provenance" / "extra.json").write_text("{}\n", encoding="utf-8")
    outs, _, sec = evaluate_all_knowledge_gates(
        workspace_root=ws, pack_dir=pd_ev, trusted_publishers_path=tp,
        known_check_ids=KNOWN_CHECK_IDS, authority=test_only_registry_authority(),
    )
    assert outs["PD-CH6-007"].state.value == "MISSING"
    assert set(sec["decision_log"].keys()) == {"valid", "head_digest", "record_count", "records", "reasons"}
    assert sec["decision_log"]["valid"] is True
    assert sec["decision_log"]["head_digest"] == GENESIS_DECISION_DIGEST
    assert sec["decision_log"]["record_count"] == 0
    assert sec["decision_log"]["records"] == []
    assert sec["decision_log"]["reasons"] == []
    assert outs["PD-CH3-006"].state.value in ("MISSING", "SATISFIED")

    # Missing / malformed / blank egm-review PROVENANCE.json -> PD-CH3-006 handles cleanly
    egm_prov = ws / "packs" / "egm-review" / "PROVENANCE.json"
    egm_prov.parent.mkdir(parents=True)
    for body in ("{bad", "[]", '{"pack_name": " ", "commit_sha": " "}'):
        egm_prov.write_text(body, encoding="utf-8")
        outs_e, _, _ = evaluate_all_knowledge_gates(
            workspace_root=ws, pack_dir=pd_ev, trusted_publishers_path=tp,
            known_check_ids=KNOWN_CHECK_IDS, authority=test_only_registry_authority(),
        )
        assert outs_e["PD-CH3-006"].state.value == "MISSING"


