"""Block 6 PR 6e-2 / D-2: owner runner requires real Ed25519 keys & non-agent signed approvals."""
from __future__ import annotations

import json
import pathlib

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from sclass.lifecycle.collectors.digests import digest_bytes
from sclass.lifecycle.t0_authority import approval_signing_preimage
from tools.t0_owner_run import main as owner_main, validate_owner_inputs


def _write_keys_and_approvals(
    tmp_path: pathlib.Path,
    *,
    signer_actor_kind: str = "HUMAN",
    bad_sig: bool = False,
    authority_mode: str = "AUTHORITATIVE",
) -> tuple[pathlib.Path, pathlib.Path]:
    priv = Ed25519PrivateKey.generate()
    pub_hex = priv.public_key().public_bytes_raw().hex()
    dig = digest_bytes(b"owner-approval-scope")
    pre = approval_signing_preimage(
        approval_id="apr-owner-1",
        digest=dig,
        scope="t0-release",
        signer_actor_kind=signer_actor_kind,
        signer_key_id="human-1",
        signer_principal_id="ak",
    )
    sig = bytearray(priv.sign(pre))
    if bad_sig:
        sig[0] ^= 0xFF

    keys_p = tmp_path / "keys.json"
    keys_p.write_text(
        json.dumps({
            "schema_version": "1.0",
            "trusted_keys": [{
                "key_id": "human-1",
                "trust_root": "root",
                "principal_id": "ak",
                "actor_kind": "HUMAN",
                "status": "ACTIVE",
                "public_key_hex": pub_hex,
            }],
        }),
        encoding="utf-8",
    )
    apps_p = tmp_path / "approvals.json"
    apps_p.write_text(
        json.dumps({
            "schema_version": "1.0",
            "authority_mode": authority_mode,
            "approvals": [{
                "approval_id": "apr-owner-1",
                "signer_principal_id": "ak",
                "signer_key_id": "human-1",
                "signer_actor_kind": signer_actor_kind,
                "scope": "t0-release",
                "digest": dig,
                "signature_hex": bytes(sig).hex(),
            }],
        }),
        encoding="utf-8",
    )
    return keys_p, apps_p


def test_6e_owner_run_refuses_missing_empty_dummy_and_invalid(tmp_path: pathlib.Path) -> None:
    missing_k = tmp_path / "keys.json"
    missing_a = tmp_path / "approvals.json"
    assert owner_main(["--keys", str(missing_k), "--approvals", str(missing_a), "--workspace", str(tmp_path), "--db", str(tmp_path / "x.sqlite")]) == 2

    # Dummy placeholder JSON must be rejected (BLOCKED_ON_HUMAN)
    missing_k.write_text(json.dumps({"k1": "pub"}), encoding="utf-8")
    missing_a.write_text(json.dumps({"a1": "sig"}), encoding="utf-8")
    ok, msg = validate_owner_inputs(missing_k, missing_a)
    assert ok is False and "BLOCKED_ON_HUMAN" in msg
    assert owner_main(["--keys", str(missing_k), "--approvals", str(missing_a), "--workspace", str(tmp_path), "--db", str(tmp_path / "x.sqlite")]) == 2

    # Bad signature rejected
    k_bad, a_bad = _write_keys_and_approvals(tmp_path / "bad_sig" if (tmp_path / "bad_sig").mkdir() is None else tmp_path, bad_sig=True)
    ok, msg = validate_owner_inputs(k_bad, a_bad)
    assert ok is False and "BLOCKED_ON_HUMAN" in msg

    # Agent-signed approval rejected
    ag_dir = tmp_path / "agent"
    ag_dir.mkdir()
    k_ag, a_ag = _write_keys_and_approvals(ag_dir, signer_actor_kind="AGENT")
    ok, msg = validate_owner_inputs(k_ag, a_ag)
    assert ok is False and "BLOCKED_ON_HUMAN" in msg

    # REHEARSAL approvals bundle rejected in authoritative owner run
    rh_dir = tmp_path / "reh"
    rh_dir.mkdir()
    k_rh, a_rh = _write_keys_and_approvals(rh_dir, authority_mode="REHEARSAL")
    ok, msg = validate_owner_inputs(k_rh, a_rh)
    assert ok is False and "BLOCKED_ON_HUMAN" in msg

    # Valid Ed25519 owner keys + human-signed approval accepted
    ok_dir = tmp_path / "ok"
    ok_dir.mkdir()
    k_ok, a_ok = _write_keys_and_approvals(ok_dir)
    ok, msg = validate_owner_inputs(k_ok, a_ok)
    assert ok is True and msg == "OK"
    assert owner_main(["--keys", str(k_ok), "--approvals", str(a_ok), "--workspace", str(tmp_path), "--db", str(tmp_path / "x.sqlite")]) == 0
