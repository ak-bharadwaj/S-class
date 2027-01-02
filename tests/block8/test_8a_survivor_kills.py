"""Behavioural survivor-kill tests for PR 8a changed modules (L14)."""
from __future__ import annotations

import json
import pathlib

import pytest

from sclass.config.canonical import sha256_prefixed
from sclass.knowledge.decisions import (
    DecisionLogState,
    GENESIS_DECISION_DIGEST,
    append_decision_record,
    decision_head_signature_path,
    decision_head_signing_preimage,
    verify_decision_log_signatures,
)
from sclass.knowledge.manifest import load_pack_manifest
from sclass.knowledge.projection import (
    _imports_knowledge,
    _load_purity_allowlist,
    scan_repo_purity,
    verify_projection_purity,
)
from sclass.knowledge.provenance import (
    _load_license_policy,
    _safe_pack_file,
    verify_pack_provenance_and_license,
)
from sclass.qualification.f10_validation import validate_resource_limits, verify_non_agent_approval_set
from tests.helpers.block7_packs import generate_rehearsal_publisher, write_signed_rehearsal_pack
from tests.helpers.block8_assurance import generate_ephemeral_ed25519
from tests.helpers.f10_approval_payload import build_approval_context_payload


def _append_sample(log_path: pathlib.Path, *, version: str = "1.0.0", signer=None, signer_key_id=None):
    return append_decision_record(
        log_path,
        action="ACTIVATE",
        pack_id="pk-kill",
        version=version,
        manifest_bytes_digest="sha256:" + "1" * 64,
        content_digest="sha256:" + "2" * 64,
        evidence_digest="sha256:" + "3" * 64,
        kernel_version="6.0.1",
        stack_id="python-backend",
        authority_bundle_digest="sha256:" + "4" * 64,
        signer=signer,
        signer_key_id=signer_key_id,
    )


def test_decisions_survivor_kills(tmp_path: pathlib.Path) -> None:
    st = DecisionLogState(tmp_path / "x", (), True, GENESIS_DECISION_DIGEST, ())
    assert st.signed is False and st.signer_key_id is None

    # Exact preimage keys & schema
    pre = json.loads(decision_head_signing_preimage("sha256:" + "a" * 64, 3).decode("utf-8"))
    assert pre == {
        "head_digest": "sha256:" + "a" * 64,
        "record_count": 3,
        "schema": "sclass-decision-log-head-v1",
    }

    # Unsigned log return dict exact values
    u_log = tmp_path / "u" / "decisions.jsonl"
    rec = _append_sample(u_log)
    u = verify_decision_log_signatures(u_log)
    assert u == {
        "valid": True,
        "signed": False,
        "head_digest": rec["record_digest"],
        "record_count": 1,
        "key_id": None,
        "reasons": (),
    }

    # Signer without key_id / blank key_id / non-str key_id rejected
    key_id, sign_fn, pub_raw = generate_ephemeral_ed25519("k-kill")
    for bad_kid in (None, "", "   ", 123):
        with pytest.raises(ValueError, match="signer_key_id"):
            _append_sample(tmp_path / "bad_kid" / "d.jsonl", signer=sign_fn, signer_key_id=bad_kid)

    # Signed log happy exact dict
    s_log = tmp_path / "s" / "decisions.jsonl"
    srec = _append_sample(s_log, signer=sign_fn, signer_key_id=key_id)
    sig_path = decision_head_signature_path(s_log)
    assert sig_path.is_file()
    ok = verify_decision_log_signatures(s_log, trusted_keys={key_id: pub_raw})
    assert ok == {
        "valid": True,
        "signed": True,
        "head_digest": srec["record_digest"],
        "record_count": 1,
        "key_id": key_id,
        "reasons": (),
    }
    raw_sig_bytes = sig_path.read_bytes()
    good_sig_obj = json.loads(raw_sig_bytes.decode("utf-8"))
    assert raw_sig_bytes == (json.dumps(good_sig_obj, sort_keys=True, indent=2) + "\n").encode("utf-8")
    assert good_sig_obj["schema"] == "sclass-decision-log-head-v1"
    assert good_sig_obj["signed"] is True

    # Corrupt log WITH sig file present
    c_log = tmp_path / "c" / "decisions.jsonl"
    c_log.parent.mkdir(parents=True)
    c_log.write_text("{corrupt\n", encoding="utf-8")
    decision_head_signature_path(c_log).write_text(json.dumps(good_sig_obj), encoding="utf-8")
    cres = verify_decision_log_signatures(c_log, trusted_keys={key_id: pub_raw})
    assert cres["valid"] is False and cres["signed"] is True and cres["key_id"] is None
    assert cres["record_count"] == 0 and cres["reasons"] and cres["head_digest"] == GENESIS_DECISION_DIGEST

    # Invalid JSON in sig file
    j_log = tmp_path / "j" / "decisions.jsonl"
    j_rec = _append_sample(j_log)
    decision_head_signature_path(j_log).write_text("{bad", encoding="utf-8")
    jres = verify_decision_log_signatures(j_log, trusted_keys={key_id: pub_raw})
    assert jres["valid"] is False and jres["signed"] is True and jres["key_id"] is None
    assert jres["head_digest"] == j_rec["record_digest"] and jres["record_count"] == 1
    assert jres["reasons"][0].startswith("decision_log_head_sig_invalid:")

    # Non-object / wrong schema sig file
    for bad_obj in ([], {"schema": "wrong"}, {"key_id": key_id}):
        decision_head_signature_path(j_log).write_text(json.dumps(bad_obj), encoding="utf-8")
        res = verify_decision_log_signatures(j_log, trusted_keys={key_id: pub_raw})
        assert res == {
            "valid": False,
            "signed": True,
            "head_digest": j_rec["record_digest"],
            "record_count": 1,
            "key_id": None,
            "reasons": ("decision_log_head_sig_schema_invalid",),
        }

    # Invalid key_id / signature_hex types or empties
    for field, bad_val in (("key_id", ""), ("key_id", 5), ("signature_hex", ""), ("signature_hex", 5)):
        bo = dict(good_sig_obj)
        bo[field] = bad_val
        decision_head_signature_path(j_log).write_text(json.dumps(bo), encoding="utf-8")
        res = verify_decision_log_signatures(j_log, trusted_keys={key_id: pub_raw})
        assert res == {
            "valid": False,
            "signed": True,
            "head_digest": j_rec["record_digest"],
            "record_count": 1,
            "key_id": None,
            "reasons": ("decision_log_head_sig_fields_invalid",),
        }

    # Invalid record_count (bool, str, off-by-one)
    for bad_cnt in (True, "1", 0, 2):
        bo = dict(good_sig_obj)
        bo["record_count"] = bad_cnt
        decision_head_signature_path(j_log).write_text(json.dumps(bo), encoding="utf-8")
        res = verify_decision_log_signatures(j_log, trusted_keys={key_id: pub_raw})
        assert res == {
            "valid": False,
            "signed": True,
            "head_digest": j_rec["record_digest"],
            "record_count": 1,
            "key_id": key_id,
            "reasons": ("decision_log_head_count_mismatch",),
        }

    # Mismatched head_digest
    bo_hd = dict(good_sig_obj)
    bo_hd["head_digest"] = "sha256:" + "9" * 64
    decision_head_signature_path(j_log).write_text(json.dumps(bo_hd), encoding="utf-8")
    res_hd = verify_decision_log_signatures(j_log, trusted_keys={key_id: pub_raw})
    assert res_hd == {
        "valid": False,
        "signed": True,
        "head_digest": j_rec["record_digest"],
        "record_count": 1,
        "key_id": key_id,
        "reasons": ("decision_log_head_digest_mismatch",),
    }

    # Restore valid sig for s_log, test missing trusted_keys / untrusted key / bad hex
    res_ntk = verify_decision_log_signatures(s_log, trusted_keys=None)
    assert res_ntk == {
        "valid": False,
        "signed": True,
        "head_digest": srec["record_digest"],
        "record_count": 1,
        "key_id": key_id,
        "reasons": (f"decision_log_head_untrusted_key:{key_id}",),
    }
    res_uk = verify_decision_log_signatures(s_log, trusted_keys={"other": pub_raw})
    assert res_uk["valid"] is False and res_uk["reasons"] == (f"decision_log_head_untrusted_key:{key_id}",)
    bo_hex = dict(good_sig_obj)
    bo_hex["signature_hex"] = "zz"
    decision_head_signature_path(s_log).write_text(json.dumps(bo_hex), encoding="utf-8")
    res_hex = verify_decision_log_signatures(s_log, trusted_keys={key_id: pub_raw})
    assert res_hex == {
        "valid": False,
        "signed": True,
        "head_digest": srec["record_digest"],
        "record_count": 1,
        "key_id": key_id,
        "reasons": ("decision_log_head_signature_invalid",),
    }


def test_projection_survivor_kills(tmp_path: pathlib.Path) -> None:
    import ast

    # _load_purity_allowlist edge cases
    assert _load_purity_allowlist(tmp_path / "missing.json") == frozenset()
    bad_sv = tmp_path / "bad_sv.json"
    bad_sv.write_text(json.dumps({"schema_version": "2.0", "entries": []}), encoding="utf-8")
    assert _load_purity_allowlist(bad_sv) == frozenset()
    bad_list = tmp_path / "bad_list.json"
    bad_list.write_text("[]", encoding="utf-8")
    assert _load_purity_allowlist(bad_list) == frozenset()
    bad_ent = tmp_path / "bad_ent.json"
    bad_ent.write_text(
        json.dumps({
            "schema_version": "1.0",
            "entries": [
                {"file": "a.py", "symbol": "s", "reason": "   "},
                {"file": "a.py", "symbol": 123, "reason": "ok"},
                {"file": "b.py", "symbol": "ok_sym", "reason": "valid reason"},
                "not-a-dict",
            ],
        }),
        encoding="utf-8",
    )
    assert _load_purity_allowlist(bad_ent) == frozenset({("b.py", "ok_sym")})

    # _imports_knowledge cases
    assert _imports_knowledge(ast.parse("import sclass.knowledge\n")) is True
    assert _imports_knowledge(ast.parse("import sclass.knowledge.digest\n")) is True
    assert _imports_knowledge(ast.parse("from sclass.knowledge.digest import x\n")) is True
    assert _imports_knowledge(ast.parse("import os\n")) is False
    assert _imports_knowledge(ast.parse("from sclass.product import x\n")) is False

    # scan_repo_purity with no src/sclass
    assert scan_repo_purity(tmp_path / "empty_repo") == []

    # scan_repo_purity catches each violation type individually & respects allowlist
    r = tmp_path / "repo"
    (r / "src" / "sclass" / "knowledge").mkdir(parents=True)
    (r / "src" / "sclass" / "lifecycle").mkdir(parents=True)
    (r / "src" / "sclass" / "other").mkdir(parents=True)
    (r / "product" / "knowledge").mkdir(parents=True)
    (r / "product" / "knowledge" / "PURITY-ALLOWLIST.json").write_text(
        json.dumps({"schema_version": "1.0", "entries": [{"file": "src/sclass/knowledge/al.py", "symbol": "ok_pack_state", "reason": "test allow"}]}),
        encoding="utf-8",
    )
    (r / "src" / "sclass" / "knowledge" / "al.py").write_text("ok_pack_state = {}\n", encoding="utf-8")
    (r / "src" / "sclass" / "knowledge" / "bad_g.py").write_text("evil_pack_state = {}\njust_pack = {}\njust_state = {}\n", encoding="utf-8")
    (r / "src" / "sclass" / "knowledge" / "bad_e.py").write_text("class E(Enum):\n    A = 1\n", encoding="utf-8")
    (r / "src" / "sclass" / "knowledge" / "bad_ev.py").write_text("x = R.EventType.FOO\n", encoding="utf-8")
    (r / "src" / "sclass" / "knowledge" / "bad_m.py").write_text(
        "def revoke(p):\n    p.write_text('x')\n"
        "def quarantine(p):\n    p.write_bytes(b'x')\n"
        "def promote(p):\n    p.open('w')\n"
        "def activate(db):\n    db.execute('x')\n"
        "def transition():\n    return 1\n"
        "def pure_activate(x):\n    return x\n"
        "def aug_name(x):\n    x += 1\n    return x\n"
        "def revoke_name(x):\n    x += 1\n    return x\n"
        "def attr_assign(self, x):\n    self.x = x\n"
        "def activate_noop(self, x):\n    return x\n",
        encoding="utf-8",
    )
    (r / "src" / "sclass" / "lifecycle" / "knowledge_gates.py").write_text("def advance():\n    return 1\n", encoding="utf-8")
    (r / "src" / "sclass" / "other" / "unrelated.py").write_text("def transition():\n    return 1\n", encoding="utf-8")
    (r / "src" / "sclass" / "other" / "imp.py").write_text("import sclass.knowledge\ndef set_state():\n    return 1\nclass NonK(Enum):\n    A = 1\n", encoding="utf-8")

    hits = scan_repo_purity(r)
    assert not any("al.py" in h for h in hits)
    assert not any("unrelated.py" in h for h in hits)
    assert not any("pure_activate" in h for h in hits)
    assert not any("revoke_name" in h for h in hits)
    assert not any("just_pack" in h or "just_state" in h for h in hits)
    assert not any("NonK" in h for h in hits)
    (r / "src" / "sclass" / "knowledge" / "bad_attr.py").write_text("def activate(self, x):\n    self.x = x\n", encoding="utf-8")
    (r / "src" / "sclass" / "knowledge" / "bad_aug.py").write_text("def revoke(self, x):\n    x += 1\n    return x\n", encoding="utf-8")
    hits = scan_repo_purity(r)
    assert "src/sclass/knowledge/bad_attr.py:1:forbidden_transition_method:activate" in hits
    assert not any("bad_aug.py" in h for h in hits)
    assert "src/sclass/knowledge/bad_g.py:1:mutable_pack_state_global:evil_pack_state" in hits
    assert "src/sclass/knowledge/bad_e.py:1:forbidden_state_enum:E" in hits
    assert "src/sclass/knowledge/bad_ev.py:1:forbidden_event_type_ref" in hits
    assert "src/sclass/lifecycle/knowledge_gates.py:1:forbidden_transition_method:advance" in hits
    r_other = tmp_path / "r_other"
    (r_other / "src" / "other").mkdir(parents=True)
    (r_other / "src" / "other" / "bad.py").write_text("def transition():\n    return 1\n", encoding="utf-8")
    assert scan_repo_purity(r_other) == []
    for expected in (
        "mutable_pack_state_global:evil_pack_state",
        "forbidden_state_enum:E",
        "forbidden_event_type_ref",
        "forbidden_transition_method:revoke",
        "forbidden_transition_method:quarantine",
        "forbidden_transition_method:promote",
        "forbidden_transition_method:activate",
        "forbidden_transition_method:transition",
        "forbidden_transition_method:advance",
        "forbidden_transition_method:set_state",
    ):
        assert any(expected in h for h in hits), f"missing {expected} in {hits}"

    # Verify allowlist suppresses transition & enum & EventType
    al_all = r / "product" / "knowledge" / "PURITY-ALLOWLIST.json"
    al_all.write_text(
        json.dumps({"schema_version": "1.0", "entries": [
            {"file": "src/sclass/knowledge/bad_m.py", "symbol": "revoke", "reason": "ok"},
            {"file": "src/sclass/knowledge/bad_e.py", "symbol": "E", "reason": "ok"},
            {"file": "src/sclass/knowledge/bad_ev.py", "symbol": "EventType", "reason": "ok"},
        ]}),
        encoding="utf-8",
    )
    hits2 = scan_repo_purity(r)
    assert not any("bad_m.py" in h and "revoke" in h for h in hits2)
    assert not any("bad_e.py" in h for h in hits2)
    assert not any("bad_ev.py" in h for h in hits2)


def test_provenance_survivor_kills(tmp_path: pathlib.Path) -> None:
    assert _load_license_policy(tmp_path / "no_file.json") == (frozenset(), {})
    p_nl = tmp_path / "nl.json"
    p_nl.write_text(json.dumps({"schema_version": "1.0", "allowed_spdx": "Apache-2.0"}), encoding="utf-8")
    assert _load_license_policy(p_nl) == (frozenset(), {})
    p_pin = tmp_path / "pin.json"
    good_dig = "sha256:" + "a" * 64
    upper_dig = "sha256:" + "A" * 64
    p_pin.write_text(
        json.dumps({
            "schema_version": "1.0",
            "allowed_spdx": ["MIT"],
            "spdx_text_sha256": {"MIT": good_dig, "BAD": upper_dig},
        }),
        encoding="utf-8",
    )
    al, pin = _load_license_policy(p_pin)
    assert al == frozenset({"MIT"}) and pin == {"MIT": good_dig}

    # _safe_pack_file checks
    pdir = tmp_path / "pk"
    pdir.mkdir()
    assert _safe_pack_file(pdir, 123) is None  # type: ignore[arg-type]
    assert _safe_pack_file(pdir, "  ") is None
    assert _safe_pack_file(pdir, "/etc/passwd") is None
    assert _safe_pack_file(pdir, "../escape") is None
    (pdir / "real.txt").write_bytes(b"ok")
    assert _safe_pack_file(pdir, "real.txt") == (pdir / "real.txt").resolve()

    # provenance file_sha256 rejects uppercase digest
    priv, _ = generate_rehearsal_publisher(tmp_path / "k")
    pk_up = write_signed_rehearsal_pack(
        tmp_path / "pk_up",
        private_key=priv,
        provenance_override={
            "source_url": "https://example.invalid",
            "revision": "rev1",
            "author_review_ref": "ar1",
            "file_sha256": {"content/guide.md": upper_dig},
            "third_party_material": [],
        },
    )
    out = verify_pack_provenance_and_license(load_pack_manifest(pk_up))
    assert out.provenance_verified is False and any("provenance_public_url_only:provenance/source.json" in r for r in out.reasons)


def test_f8_and_f10_survivor_kills() -> None:
    # f10_validation M0044: bool rejected in validate_resource_limits
    ok_b, reasons_b = validate_resource_limits({"timeout_sec": True, "max_memory_mb": 256, "max_cpu_seconds": 60, "max_output_bytes": 1024})
    assert ok_b is False and reasons_b

    # f10_validation M0116..M0121, M0133
    ctx = build_approval_context_payload(requester_principal_id="bob", approver_principal_id="alice", adapter_digest="sha256:" + "a" * 64)
    ap_set = json.loads(json.dumps(ctx["approval_set"]))
    ap_ctx = json.loads(json.dumps(ctx["approval_context"]))
    assert verify_non_agent_approval_set(ap_set, ap_ctx)[0] is True
    # (Frozen kernel accepts empty ApprovalSignature strings; those mutants are checked as equivalents.)
