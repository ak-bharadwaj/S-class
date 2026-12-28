"""Fast unit tests for src/sclass/lifecycle/t0_authority.py (every validation branch, zero bwrap)."""
from __future__ import annotations

import json
import pathlib

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import pytest

from sclass.lifecycle.collectors.digests import digest_bytes
from sclass.lifecycle.t0_authority import (
    T0AuthorityError,
    ValidatedApprovalRecord,
    ValidatedT0AuthorityBundle,
    ValidatedTrustedKey,
    approval_signing_preimage,
    validate_owner_key_and_approval_files,
    validate_t0_authority_bundle,
)


def _make_key(
    priv: Ed25519PrivateKey,
    *,
    key_id: str = "human-1",
    trust_root: str = "root",
    principal_id: str = "ak",
    actor_kind: str = "HUMAN",
    status: str = "ACTIVE",
    pub_hex: str | None = None,
) -> dict[str, object]:
    return {
        "key_id": key_id,
        "trust_root": trust_root,
        "principal_id": principal_id,
        "actor_kind": actor_kind,
        "status": status,
        "public_key_hex": pub_hex if pub_hex is not None else priv.public_key().public_bytes_raw().hex(),
    }


def _make_approval(
    priv: Ed25519PrivateKey,
    *,
    approval_id: str = "apr-1",
    signer_principal_id: str = "ak",
    signer_key_id: str = "human-1",
    signer_actor_kind: str = "HUMAN",
    scope: str = "t0-run",
    digest: str | None = None,
    sig_hex: str | None = None,
) -> dict[str, object]:
    dig = digest if digest is not None else digest_bytes(b"approval-target")
    pre = approval_signing_preimage(
        approval_id=approval_id,
        digest=dig,
        scope=scope,
        signer_actor_kind=signer_actor_kind,
        signer_key_id=signer_key_id,
        signer_principal_id=signer_principal_id,
    )
    return {
        "approval_id": approval_id,
        "signer_principal_id": signer_principal_id,
        "signer_key_id": signer_key_id,
        "signer_actor_kind": signer_actor_kind,
        "scope": scope,
        "digest": dig,
        "signature_hex": sig_hex if sig_hex is not None else priv.sign(pre).hex(),
    }


def _write_json(path: pathlib.Path, obj: object) -> pathlib.Path:
    path.write_text(json.dumps(obj), encoding="utf-8")
    return path


def test_t0_authority_happy_inline_and_path_signing_keys(tmp_path: pathlib.Path) -> None:
    priv = Ed25519PrivateKey.generate()
    seed_hex = priv.private_bytes_raw().hex()
    sk_file = _write_json(tmp_path / "sk.json", {"human": seed_hex})

    # Inline signing_keys
    b1 = _write_json(
        tmp_path / "b1.json",
        {
            "schema_version": "1.0",
            "authority_mode": "AUTHORITATIVE",
            "trusted_keys": [_make_key(priv)],
            "approvals": [_make_approval(priv)],
            "signing_keys": {"human": seed_hex},
        },
    )
    v1 = validate_t0_authority_bundle(b1, expected_mode="AUTHORITATIVE")
    assert isinstance(v1, ValidatedT0AuthorityBundle)
    assert v1.authority_mode == "AUTHORITATIVE"
    assert len(v1.trusted_keys) == 1 and isinstance(v1.trusted_keys[0], ValidatedTrustedKey)
    assert v1.trusted_keys[0].key_id == "human-1"
    assert v1.trusted_keys[0].trust_root == "root"
    assert v1.trusted_keys[0].principal_id == "ak"
    assert v1.trusted_keys[0].actor_kind == "HUMAN"
    assert v1.trusted_keys[0].status == "ACTIVE"
    assert len(v1.approvals) == 1 and isinstance(v1.approvals[0], ValidatedApprovalRecord)
    assert v1.approvals[0].approval_id == "apr-1"
    assert v1.approvals[0].signer_principal_id == "ak"
    assert v1.approvals[0].signer_key_id == "human-1"
    assert v1.approvals[0].signer_actor_kind == "HUMAN"
    assert v1.approvals[0].scope == "t0-run"
    assert v1.signing_keys == {"human": bytes.fromhex(seed_hex)}

    # Relative signing_keys_path
    b2 = _write_json(
        tmp_path / "b2.json",
        {
            "schema_version": "1.0",
            "authority_mode": "REHEARSAL",
            "trusted_keys": [_make_key(priv)],
            "approvals": [_make_approval(priv)],
            "signing_keys_path": "sk.json",
        },
    )
    v2 = validate_t0_authority_bundle(b2, expected_mode="REHEARSAL")
    assert v2.authority_mode == "REHEARSAL"
    assert v2.signing_keys == {"human": bytes.fromhex(seed_hex)}

    # Absolute signing_keys_path
    b3 = _write_json(
        tmp_path / "b3.json",
        {
            "schema_version": "1.0",
            "authority_mode": "AUTHORITATIVE",
            "trusted_keys": [_make_key(priv)],
            "approvals": [_make_approval(priv)],
            "signing_keys_path": str(sk_file),
        },
    )
    assert validate_t0_authority_bundle(b3, expected_mode="AUTHORITATIVE").signing_keys == {"human": bytes.fromhex(seed_hex)}

    # Omitted signing_keys -> {}
    b4 = _write_json(
        tmp_path / "b4.json",
        {
            "schema_version": "1.0",
            "authority_mode": "AUTHORITATIVE",
            "trusted_keys": [_make_key(priv)],
            "approvals": [_make_approval(priv)],
        },
    )
    assert validate_t0_authority_bundle(b4, expected_mode="AUTHORITATIVE").signing_keys == {}

    # signing_keys explicitly None -> {}
    b5 = _write_json(
        tmp_path / "b5.json",
        {
            "schema_version": "1.0",
            "authority_mode": "AUTHORITATIVE",
            "trusted_keys": [_make_key(priv)],
            "approvals": [_make_approval(priv)],
            "signing_keys": None,
        },
    )
    assert validate_t0_authority_bundle(b5, expected_mode="AUTHORITATIVE").signing_keys == {}


def test_t0_authority_file_and_json_errors(tmp_path: pathlib.Path) -> None:
    priv = Ed25519PrivateKey.generate()
    with pytest.raises(T0AuthorityError, match="BLOCKED_ON_HUMAN: invalid expected_mode"):
        validate_t0_authority_bundle(tmp_path / "x.json", expected_mode="BAD")

    with pytest.raises(T0AuthorityError, match="BLOCKED_ON_HUMAN: missing authority bundle"):
        validate_t0_authority_bundle(tmp_path / "absent.json", expected_mode="AUTHORITATIVE")

    # Symlink rejected
    real = _write_json(tmp_path / "real.json", {"schema_version": "1.0"})
    link = tmp_path / "link.json"
    link.symlink_to(real)
    with pytest.raises(T0AuthorityError, match="BLOCKED_ON_HUMAN: .*regular non-symlink"):
        validate_t0_authority_bundle(link, expected_mode="AUTHORITATIVE")

    # Directory rejected
    d = tmp_path / "adir"
    d.mkdir()
    with pytest.raises(T0AuthorityError, match="BLOCKED_ON_HUMAN: .*regular non-symlink"):
        validate_t0_authority_bundle(d, expected_mode="AUTHORITATIVE")

    # Invalid UTF-8 bytes rejected
    bin_f = tmp_path / "bin.json"
    bin_f.write_bytes(b"\xff\xfe")
    with pytest.raises(T0AuthorityError, match="BLOCKED_ON_HUMAN: unreadable"):
        validate_t0_authority_bundle(bin_f, expected_mode="AUTHORITATIVE")

    # Whitespace-only empty file
    ws_f = tmp_path / "ws.json"
    ws_f.write_text("   \n", encoding="utf-8")
    with pytest.raises(T0AuthorityError, match="BLOCKED_ON_HUMAN: .*empty"):
        validate_t0_authority_bundle(ws_f, expected_mode="AUTHORITATIVE")

    # Malformed JSON
    mal_f = tmp_path / "mal.json"
    mal_f.write_text("{bad", encoding="utf-8")
    with pytest.raises(T0AuthorityError, match="BLOCKED_ON_HUMAN: malformed JSON"):
        validate_t0_authority_bundle(mal_f, expected_mode="AUTHORITATIVE")

    # Non-mapping top level & empty {}
    arr_f = _write_json(tmp_path / "arr.json", [1, 2])
    with pytest.raises(T0AuthorityError, match="BLOCKED_ON_HUMAN: .*JSON object"):
        validate_t0_authority_bundle(arr_f, expected_mode="AUTHORITATIVE")
    emp_f = _write_json(tmp_path / "emp.json", {})
    with pytest.raises(T0AuthorityError, match="BLOCKED_ON_HUMAN: .*JSON object is empty"):
        validate_t0_authority_bundle(emp_f, expected_mode="AUTHORITATIVE")

    # Wrong schema_version & mode errors
    bad_sv = _write_json(tmp_path / "sv.json", {"schema_version": "2.0"})
    with pytest.raises(T0AuthorityError, match="schema_version must be '1.0'"):
        validate_t0_authority_bundle(bad_sv, expected_mode="AUTHORITATIVE")
    bad_m = _write_json(tmp_path / "bm.json", {"schema_version": "1.0", "authority_mode": "BOGUS"})
    with pytest.raises(T0AuthorityError, match="invalid authority_mode"):
        validate_t0_authority_bundle(bad_m, expected_mode="AUTHORITATIVE")
    mis_m = _write_json(
        tmp_path / "mm.json",
        {"schema_version": "1.0", "authority_mode": "REHEARSAL", "trusted_keys": [_make_key(priv)], "approvals": [_make_approval(priv)]},
    )
    with pytest.raises(T0AuthorityError, match="authority_mode mismatch"):
        validate_t0_authority_bundle(mis_m, expected_mode="AUTHORITATIVE")


def test_t0_authority_key_approval_and_signing_key_negatives(tmp_path: pathlib.Path) -> None:
    priv = Ed25519PrivateKey.generate()
    other = Ed25519PrivateKey.generate()

    def _expect_err(obj: dict[str, object], match: str) -> None:
        fp = _write_json(tmp_path / "case.json", obj)
        with pytest.raises(T0AuthorityError, match=match):
            validate_t0_authority_bundle(fp, expected_mode="AUTHORITATIVE")

    base = {
        "schema_version": "1.0",
        "authority_mode": "AUTHORITATIVE",
        "trusted_keys": [_make_key(priv)],
        "approvals": [_make_approval(priv)],
    }

    # trusted_keys checks
    _expect_err({**base, "trusted_keys": "bad"}, "trusted_keys must be a non-empty list")
    _expect_err({**base, "trusted_keys": []}, "trusted_keys must be a non-empty list")
    _expect_err({**base, "trusted_keys": ["bad"]}, "expected object")
    _expect_err({**base, "trusted_keys": [_make_key(priv, key_id="   ")]}, "non-empty exact str")
    _expect_err({**base, "trusted_keys": [_make_key(priv), _make_key(priv)]}, "duplicate key_id")
    _expect_err({**base, "trusted_keys": [_make_key(priv, actor_kind="AGENT")]}, "disallowed actor kind")
    _expect_err({**base, "trusted_keys": [_make_key(priv, actor_kind="VERIFIER")]}, "ACTIVE HUMAN")
    _expect_err({**base, "trusted_keys": [_make_key(priv, status="REVOKED")]}, "ACTIVE HUMAN")
    _expect_err({**base, "trusted_keys": [_make_key(priv, pub_hex="zz" * 32)]}, "64 hex chars")

    # approvals checks
    _expect_err({**base, "approvals": "bad"}, "approvals must be a non-empty list")
    _expect_err({**base, "approvals": []}, "approvals must be a non-empty list")
    _expect_err({**base, "approvals": ["bad"]}, "expected object")
    _expect_err({**base, "approvals": [_make_approval(priv), _make_approval(priv)]}, "duplicate approval_id")
    _expect_err({**base, "approvals": [_make_approval(priv, signer_actor_kind="AGENT")]}, "non-HUMAN signer")
    _expect_err({**base, "approvals": [_make_approval(priv, digest="sha256:" + "0" * 64)]}, "canonical non-zero sha256")
    _expect_err({**base, "approvals": [_make_approval(priv, digest="not-a-digest")]}, "canonical non-zero sha256")
    _expect_err({**base, "approvals": [_make_approval(priv, sig_hex="ab" * 10)]}, "128 hex chars")
    _expect_err({**base, "approvals": [_make_approval(priv, signer_key_id="unknown")]}, "unknown signer_key_id")
    _expect_err(
        {
            **base,
            "trusted_keys": [_make_key(priv), _make_key(other, key_id="rev-1", status="REVOKED")],
            "approvals": [_make_approval(other, signer_key_id="rev-1")],
        },
        "not ACTIVE",
    )
    _expect_err(
        {
            **base,
            "trusted_keys": [_make_key(priv), _make_key(other, key_id="ver-1", actor_kind="VERIFIER")],
            "approvals": [_make_approval(other, signer_key_id="ver-1")],
        },
        "is non-HUMAN",
    )
    _expect_err(
        {**base, "approvals": [_make_approval(priv, signer_principal_id="impostor")]},
        "does not match key owner",
    )
    bad_sig = bytearray(bytes.fromhex(str(_make_approval(priv)["signature_hex"])))
    bad_sig[0] ^= 0xFF
    _expect_err(
        {**base, "approvals": [_make_approval(priv, sig_hex=bytes(bad_sig).hex())]},
        "invalid Ed25519 signature",
    )

    # signing_keys checks
    _expect_err({**base, "signing_keys": [123]}, "signing_keys must be an object")
    _expect_err({**base, "signing_keys": {"human": "short"}}, "64 hex chars")

    # Separate owner keys + approvals schema_version + REHEARSAL checks
    kp = _write_json(tmp_path / "k_bad_sv.json", {"schema_version": "2.0", "trusted_keys": [_make_key(priv)]})
    ap = _write_json(tmp_path / "a_ok.json", {"schema_version": "1.0", "approvals": [_make_approval(priv)]})
    ok, msg = validate_owner_key_and_approval_files(kp, ap)
    assert ok is False and "schema_version must be '1.0'" in msg

    kp_ok = _write_json(tmp_path / "k_ok.json", {"schema_version": "1.0", "trusted_keys": [_make_key(priv)]})
    ap_bad_sv = _write_json(tmp_path / "a_bad_sv.json", {"schema_version": "2.0", "approvals": [_make_approval(priv)]})
    ok, msg = validate_owner_key_and_approval_files(kp_ok, ap_bad_sv)
    assert ok is False and "schema_version must be '1.0'" in msg

    ap_reh = _write_json(tmp_path / "a_reh.json", {"schema_version": "1.0", "authority_mode": "REHEARSAL", "approvals": [_make_approval(priv)]})
    ok, msg = validate_owner_key_and_approval_files(kp_ok, ap_reh)
    assert ok is False and "REHEARSAL ApprovalRecord bundle rejected" in msg

    # Ensure T0AuthorityError preserves existing prefix without doubling
    e = T0AuthorityError("BLOCKED_ON_HUMAN: already")
    assert str(e) == "BLOCKED_ON_HUMAN: already"
    e2 = T0AuthorityError("raw msg")
    assert str(e2) == "BLOCKED_ON_HUMAN: raw msg"

    # Non-str subclass rejected for exact str fields (direct boundary check before JSON roundtrip)
    from sclass.lifecycle.t0_authority import _require_exact_nonempty_str

    class SubStr(str):
        pass

    with pytest.raises(T0AuthorityError, match="non-empty exact str"):
        _require_exact_nonempty_str(SubStr("human-1"), "key_id")

    assert approval_signing_preimage(
        approval_id="a", digest="sha256:" + "1" * 64, scope="s",
        signer_actor_kind="HUMAN", signer_key_id="k", signer_principal_id="p",
    ) == b'{"approval_id":"a","digest":"sha256:1111111111111111111111111111111111111111111111111111111111111111","scope":"s","signer_actor_kind":"HUMAN","signer_key_id":"k","signer_principal_id":"p"}'


def test_t0_authority_exact_mutant_kills(tmp_path: pathlib.Path) -> None:
    from dataclasses import FrozenInstanceError

    priv = Ed25519PrivateKey.generate()
    other = Ed25519PrivateKey.generate()
    seed_hex = priv.private_bytes_raw().hex()

    # Frozen dataclasses (M0014, M0015, M0016)
    vk = ValidatedTrustedKey("k", "r", "p", "HUMAN", priv.public_key().public_bytes_raw(), "ACTIVE")
    with pytest.raises(FrozenInstanceError):
        vk.key_id = "x"  # type: ignore[misc]
    va = ValidatedApprovalRecord("a", "p", "k", "HUMAN", "s", digest_bytes(b"x"), b"0" * 64)
    with pytest.raises(FrozenInstanceError):
        va.scope = "y"  # type: ignore[misc]
    vb = ValidatedT0AuthorityBundle("AUTHORITATIVE", (vk,), (va,), {})
    with pytest.raises(FrozenInstanceError):
        vb.authority_mode = "REHEARSAL"  # type: ignore[misc]

    # AUTHORITY and ASSESSOR allowed in trusted_keys alongside HUMAN (M0009, M0011)
    b_roles = _write_json(
        tmp_path / "roles.json",
        {
            "schema_version": "1.0",
            "authority_mode": "AUTHORITATIVE",
            "trusted_keys": [
                _make_key(priv, key_id="h-1", actor_kind="HUMAN"),
                _make_key(other, key_id="auth-1", actor_kind="AUTHORITY"),
                _make_key(other, key_id="ass-1", actor_kind="ASSESSOR"),
            ],
            "approvals": [_make_approval(priv, signer_key_id="h-1")],
        },
    )
    vr = validate_t0_authority_bundle(b_roles, expected_mode="AUTHORITATIVE")
    assert [k.actor_kind for k in vr.trusted_keys] == ["HUMAN", "AUTHORITY", "ASSESSOR"]

    # Exact error context labels on bundle, keys, approvals, signing_keys
    base = {
        "schema_version": "1.0",
        "authority_mode": "AUTHORITATIVE",
        "trusted_keys": [_make_key(priv)],
        "approvals": [_make_approval(priv)],
    }

    def _chk(obj: dict[str, object], expected_sub: str) -> None:
        fp = _write_json(tmp_path / "err_case.json", obj)
        with pytest.raises(T0AuthorityError) as exc_info:
            validate_t0_authority_bundle(fp, expected_mode="AUTHORITATIVE")
        assert expected_sub in str(exc_info.value), f"{expected_sub!r} not in {exc_info.value!r}"

    _chk({**base, "trusted_keys": "bad"}, "authority bundle: trusted_keys must be a non-empty list")
    _chk({**base, "trusted_keys": [1]}, "authority bundle.trusted_keys[0]: expected object")
    _chk({**base, "trusted_keys": [_make_key(priv, key_id="")]}, "authority bundle.trusted_keys[0].key_id:")
    _chk({**base, "trusted_keys": [_make_key(priv, trust_root="")]}, "authority bundle.trusted_keys[0].trust_root:")
    _chk({**base, "trusted_keys": [_make_key(priv, principal_id="")]}, "authority bundle.trusted_keys[0].principal_id:")
    _chk({**base, "trusted_keys": [_make_key(priv, actor_kind="")]}, "authority bundle.trusted_keys[0].actor_kind:")
    _chk({**base, "trusted_keys": [_make_key(priv, actor_kind="BOT")]}, "authority bundle.trusted_keys[0].actor_kind: disallowed")
    _chk({**base, "trusted_keys": [_make_key(priv, status="")]}, "authority bundle.trusted_keys[0].status:")
    _chk({**base, "trusted_keys": [_make_key(priv, pub_hex="")]}, "authority bundle.trusted_keys[0].public_key_hex:")
    _chk({**base, "trusted_keys": [_make_key(priv, pub_hex="zz" * 32)]}, "authority bundle.trusted_keys[0].public_key_hex: expected 64 hex")

    _chk({**base, "approvals": "bad"}, "authority bundle: approvals must be a non-empty list")
    _chk({**base, "approvals": [1]}, "authority bundle.approvals[0]: expected object")
    _chk({**base, "approvals": [_make_approval(priv, approval_id="")]}, "authority bundle.approvals[0].approval_id:")
    _chk({**base, "approvals": [_make_approval(priv, signer_principal_id="")]}, "authority bundle.approvals[0].signer_principal_id:")
    _chk({**base, "approvals": [_make_approval(priv, signer_key_id="")]}, "authority bundle.approvals[0].signer_key_id:")
    _chk({**base, "approvals": [_make_approval(priv, signer_actor_kind="")]}, "authority bundle.approvals[0].signer_actor_kind:")
    _chk({**base, "approvals": [_make_approval(priv, signer_actor_kind="AGENT")]}, "authority bundle.approvals[0].signer_actor_kind: non-HUMAN")
    _chk({**base, "approvals": [_make_approval(priv, scope="")]}, "authority bundle.approvals[0].scope:")
    _chk({**base, "approvals": [_make_approval(priv, digest="")]}, "authority bundle.approvals[0].digest:")
    _chk({**base, "approvals": [_make_approval(priv, digest="sha256:00:extra")]}, "authority bundle.approvals[0].digest: expected canonical")
    _chk({**base, "approvals": [_make_approval(priv, sig_hex="")]}, "authority bundle.approvals[0].signature_hex:")
    _chk({**base, "approvals": [_make_approval(priv, sig_hex="ab")]}, "authority bundle.approvals[0].signature_hex: expected 128 hex")
    _chk({**base, "approvals": [_make_approval(priv, signer_key_id="nope")]}, "authority bundle.approvals[0]: unknown signer_key_id")
    _chk(
        {
            **base,
            "trusted_keys": [_make_key(priv), _make_key(other, key_id="rev-k", status="REVOKED")],
            "approvals": [_make_approval(other, signer_key_id="rev-k")],
        },
        "authority bundle.approvals[0]: signer key 'rev-k' is not ACTIVE",
    )
    _chk(
        {
            **base,
            "trusted_keys": [_make_key(priv), _make_key(other, key_id="ver-k", actor_kind="VERIFIER")],
            "approvals": [_make_approval(other, signer_key_id="ver-k")],
        },
        "authority bundle.approvals[0]: signer key 'ver-k' is non-HUMAN",
    )
    _chk({**base, "approvals": [_make_approval(priv, signer_principal_id="wrong")]}, "authority bundle.approvals[0]: signer_principal_id")
    bad_sig = bytearray(bytes.fromhex(str(_make_approval(priv)["signature_hex"])))
    bad_sig[0] ^= 0xFF
    _chk({**base, "approvals": [_make_approval(priv, sig_hex=bytes(bad_sig).hex())]}, "authority bundle.approvals[0]: invalid Ed25519")
    _chk({**base, "trusted_keys": [_make_key(priv, key_id="h1"), _make_key(priv, key_id="h1")]}, "authority bundle.trusted_keys[1]: duplicate")
    _chk({**base, "approvals": [_make_approval(priv, approval_id="a1"), _make_approval(priv, approval_id="a1")]}, "authority bundle.approvals[1]: duplicate")
    _chk({**base, "signing_keys": "missing_sk.json"}, "authority bundle.signing_keys_path:")
    _chk({**base, "signing_keys": []}, "authority bundle: signing_keys must be an object")
    _chk({**base, "signing_keys": {"": seed_hex}}, "authority bundle.signing_keys key:")
    _chk({**base, "signing_keys": {"human": ""}}, "authority bundle.signing_keys[human]:")
    _chk({**base, "signing_keys": {"human": "bad"}}, "authority bundle.signing_keys[human]: expected 64 hex")

    # Separate owner file exact error labels + valid happy path (M0236..M0259)
    miss_k = tmp_path / "mk.json"
    miss_a = tmp_path / "ma.json"
    ok, msg = validate_owner_key_and_approval_files(miss_k, miss_a)
    assert ok is False and "missing owner trusted keys file" in msg
    kp_ok = _write_json(tmp_path / "kp_ok.json", {"schema_version": "1.0", "trusted_keys": [_make_key(priv)]})
    ok, msg = validate_owner_key_and_approval_files(kp_ok, miss_a)
    assert ok is False and "missing owner ApprovalRecord bundle" in msg
    kp_bad = _write_json(tmp_path / "kp_bad.json", {"schema_version": "1.0", "trusted_keys": []})
    ap_ok = _write_json(tmp_path / "ap_ok.json", {"schema_version": "1.0", "authority_mode": "AUTHORITATIVE", "approvals": [_make_approval(priv)]})
    ok, msg = validate_owner_key_and_approval_files(kp_bad, ap_ok)
    assert ok is False and "owner trusted keys file: trusted_keys" in msg
    ap_bad = _write_json(tmp_path / "ap_bad.json", {"schema_version": "1.0", "authority_mode": "AUTHORITATIVE", "approvals": []})
    ok, msg = validate_owner_key_and_approval_files(kp_ok, ap_bad)
    assert ok is False and "owner ApprovalRecord bundle: approvals" in msg
    # Valid separate owner files return exact (True, "OK")
    ok, msg = validate_owner_key_and_approval_files(kp_ok, ap_ok)
    assert (ok, msg) == (True, "OK")
    # Missing/empty/malformed/non-dict/empty-dict exact labels
    with pytest.raises(T0AuthorityError, match="missing authority bundle"):
        validate_t0_authority_bundle(tmp_path / "nope.json", expected_mode="AUTHORITATIVE")
    ef = tmp_path / "ef.json"
    ef.write_text("", encoding="utf-8")
    with pytest.raises(T0AuthorityError, match="authority bundle is empty"):
        validate_t0_authority_bundle(ef, expected_mode="AUTHORITATIVE")
    mf = tmp_path / "mf.json"
    mf.write_text("{", encoding="utf-8")
    with pytest.raises(T0AuthorityError, match="malformed JSON in authority bundle"):
        validate_t0_authority_bundle(mf, expected_mode="AUTHORITATIVE")
    nf = _write_json(tmp_path / "nf.json", [])
    with pytest.raises(T0AuthorityError, match="authority bundle top-level value"):
        validate_t0_authority_bundle(nf, expected_mode="AUTHORITATIVE")
    of = _write_json(tmp_path / "of.json", {})
    with pytest.raises(T0AuthorityError, match="authority bundle JSON object is empty"):
        validate_t0_authority_bundle(of, expected_mode="AUTHORITATIVE")


def test_t0_authority_exact_tail_assertions(tmp_path: pathlib.Path) -> None:
    priv = Ed25519PrivateKey.generate()
    other = Ed25519PrivateKey.generate()

    # L113 unreadable trailing colon + exc
    bin_f = tmp_path / "bad_utf8.json"
    bin_f.write_bytes(b"\xff\xfe")
    with pytest.raises(T0AuthorityError) as e_unr:
        validate_t0_authority_bundle(bin_f, expected_mode="AUTHORITATIVE")
    assert "unreadable authority bundle: 'utf-8'" in str(e_unr.value)

    # L119 malformed JSON trailing colon + exc
    mal_f = tmp_path / "bad_json2.json"
    mal_f.write_text("{", encoding="utf-8")
    with pytest.raises(T0AuthorityError) as e_mal:
        validate_t0_authority_bundle(mal_f, expected_mode="AUTHORITATIVE")
    assert "malformed JSON in authority bundle: " in str(e_mal.value)

    # L145 default status="ACTIVE" when omitted
    k_no_status = _make_key(priv)
    del k_no_status["status"]
    b_def = _write_json(
        tmp_path / "def_status.json",
        {
            "schema_version": "1.0",
            "authority_mode": "AUTHORITATIVE",
            "trusted_keys": [k_no_status],
            "approvals": [_make_approval(priv)],
        },
    )
    assert validate_t0_authority_bundle(b_def, expected_mode="AUTHORITATIVE").trusted_keys[0].status == "ACTIVE"

    # L191, L201, L203 trailing words/parentheses
    base = {
        "schema_version": "1.0",
        "authority_mode": "AUTHORITATIVE",
        "trusted_keys": [_make_key(priv)],
        "approvals": [_make_approval(priv)],
    }
    p_ag = _write_json(tmp_path / "ag.json", {**base, "approvals": [_make_approval(priv, signer_actor_kind="AGENT")]})
    with pytest.raises(T0AuthorityError) as e_ag:
        validate_t0_authority_bundle(p_ag, expected_mode="AUTHORITATIVE")
    assert str(e_ag.value).endswith("rejected")

    p_rev = _write_json(
        tmp_path / "rev.json",
        {
            **base,
            "trusted_keys": [_make_key(priv), _make_key(other, key_id="rev-z", status="REVOKED")],
            "approvals": [_make_approval(other, signer_key_id="rev-z")],
        },
    )
    with pytest.raises(T0AuthorityError) as e_rev:
        validate_t0_authority_bundle(p_rev, expected_mode="AUTHORITATIVE")
    assert str(e_rev.value).endswith("('REVOKED')")

    p_ver = _write_json(
        tmp_path / "ver.json",
        {
            **base,
            "trusted_keys": [_make_key(priv), _make_key(other, key_id="ver-z", actor_kind="VERIFIER")],
            "approvals": [_make_approval(other, signer_key_id="ver-z")],
        },
    )
    with pytest.raises(T0AuthorityError) as e_ver:
        validate_t0_authority_bundle(p_ver, expected_mode="AUTHORITATIVE")
    assert str(e_ver.value).endswith("('VERIFIER')")

    # L265 exact field name 'authority_mode:' and L270 exact mismatch phrasing
    p_nom = _write_json(tmp_path / "nom.json", {"schema_version": "1.0"})
    with pytest.raises(T0AuthorityError) as e_nom:
        validate_t0_authority_bundle(p_nom, expected_mode="AUTHORITATIVE")
    assert "authority_mode: expected non-empty exact str" in str(e_nom.value)

    p_mm = _write_json(tmp_path / "mm2.json", {**base, "authority_mode": "REHEARSAL"})
    with pytest.raises(T0AuthorityError) as e_mm:
        validate_t0_authority_bundle(p_mm, expected_mode="AUTHORITATIVE")
    assert "command requires 'AUTHORITATIVE'" in str(e_mm.value)
