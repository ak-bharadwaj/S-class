"""X3 Session S3: Exact-outcome mutation-kill & branch-closure tests for sclass.qualification.trust_keys."""
from __future__ import annotations

import importlib.util
import json
import os
import pathlib
import subprocess
import sys

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from sclass.qualification import trust_keys as tk

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
MOD_PATH = REPO_ROOT / "src" / "sclass" / "qualification" / "trust_keys.py"


def _make_keypair() -> tuple[Ed25519PrivateKey, str]:
    priv = Ed25519PrivateKey.generate()
    pub_hex = priv.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    ).hex()
    return priv, pub_hex


def _write_keys_file(path: pathlib.Path, keys: list[dict[str, object]], *, schema_version: str = "1.0") -> pathlib.Path:
    path.write_text(
        json.dumps({"schema_version": schema_version, "trusted_keys": keys}),
        encoding="utf-8",
    )
    return path


def test_trust_keys_import_time_constants_and_probe() -> None:
    expected_default = REPO_ROOT / "governance" / "REGISTRY-TRUSTED-KEYS.json"
    assert tk.DEFAULT_TRUSTED_KEYS_PATH == expected_default
    assert tk._HEX_128_RE.match("a" * 128) is not None
    assert tk._HEX_128_RE.match("a" * 127) is None
    assert tk._HEX_128_RE.match("z" * 128) is None
    assert tk.TrustedRegistryKey.__dataclass_params__.frozen is True
    sample = tk.TrustedRegistryKey("k1", "r1", "p1", b"\x01" * 32)
    assert sample.status == "ACTIVE"

    # Subprocess check covering import-time sys.path setup (10-CONFORMANCE, 20-RUNTIME).
    env = dict(os.environ)
    src_path = str(REPO_ROOT / "src")
    env["PYTHONPATH"] = f"{src_path}{os.pathsep}{env['PYTHONPATH']}" if env.get("PYTHONPATH") else src_path
    code = (
        "import pathlib, sys\n"
        "import sclass.qualification.trust_keys as tk\n"
        "assert tk.DEFAULT_TRUSTED_KEYS_PATH == tk._REPO_ROOT / 'governance' / 'REGISTRY-TRUSTED-KEYS.json'\n"
        "assert str(tk._REPO_ROOT / '10-CONFORMANCE') in sys.path\n"
        "assert str(tk._REPO_ROOT / '20-RUNTIME') in sys.path\n"
        "assert tk.TrustedRegistryKey.__dataclass_params__.frozen is True\n"
        "assert tk.TrustedRegistryKey('k', 'r', 'p', b'x'*32).status == 'ACTIVE'\n"
    )
    proc = subprocess.run([sys.executable, "-B", "-c", code], cwd=str(REPO_ROOT), env=env, capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"{proc.stdout}\n{proc.stderr}"

    # Isolated exec_module probe with 10-CONFORMANCE & 20-RUNTIME absent from sys.path covers L23 in C11.
    probe_name = "_sclass_trust_keys_cov_probe"
    orig_path = list(sys.path)
    conf_str = str(REPO_ROOT / "10-CONFORMANCE")
    rt_str = str(REPO_ROOT / "20-RUNTIME")
    spec = importlib.util.spec_from_file_location(probe_name, MOD_PATH)
    assert spec is not None and spec.loader is not None
    probe = importlib.util.module_from_spec(spec)
    sys.modules[probe_name] = probe
    try:
        sys.path[:] = [p for p in sys.path if p not in (conf_str, rt_str)]
        spec.loader.exec_module(probe)
        assert probe.DEFAULT_TRUSTED_KEYS_PATH == expected_default
        assert conf_str in sys.path
        assert rt_str in sys.path
        assert sys.path.index(rt_str) == 0
        assert sys.path.index(conf_str) == 1
        # Re-exec with both already present must NOT insert duplicates.
        n_before = len(sys.path)
        spec.loader.exec_module(probe)
        assert len(sys.path) == n_before
    finally:
        sys.path[:] = orig_path
        sys.modules.pop(probe_name, None)


def test_load_trusted_registry_keys_fail_closed_matrix(tmp_path: pathlib.Path) -> None:
    # Default path (owner decision I empty list)
    assert tk.load_trusted_registry_keys() == ()
    assert tk.load_trusted_registry_keys(None) == ()

    # Missing file & directory (not regular file)
    assert tk.load_trusted_registry_keys(tmp_path / "does_not_exist.json") == ()
    assert tk.load_trusted_registry_keys(tmp_path) == ()

    # Invalid JSON
    bad_json = tmp_path / "bad.json"
    bad_json.write_text("{not-json", encoding="utf-8")
    assert tk.load_trusted_registry_keys(bad_json) == ()

    # Wrong top-level type & wrong schema_version
    arr_json = tmp_path / "arr.json"
    arr_json.write_text("[]", encoding="utf-8")
    assert tk.load_trusted_registry_keys(arr_json) == ()

    _, pub_hex = _make_keypair()
    valid_entry = {
        "key_id": "k1",
        "trust_root": "root-1",
        "principal_id": "sec-reviewer",
        "public_key_hex": pub_hex,
        "status": "ACTIVE",
    }
    assert tk.load_trusted_registry_keys(_write_keys_file(tmp_path / "sv.json", [valid_entry], schema_version="2.0")) == ()

    # Non-list / empty trusted_keys
    not_list = tmp_path / "not_list.json"
    not_list.write_text(json.dumps({"schema_version": "1.0", "trusted_keys": {}}), encoding="utf-8")
    assert tk.load_trusted_registry_keys(not_list) == ()
    non_iter = tmp_path / "non_iter.json"
    non_iter.write_text(json.dumps({"schema_version": "1.0", "trusted_keys": 123}), encoding="utf-8")
    assert tk.load_trusted_registry_keys(non_iter) == ()
    assert tk.load_trusted_registry_keys(_write_keys_file(tmp_path / "empty.json", [])) == ()

    # Non-mapping item
    assert tk.load_trusted_registry_keys(_write_keys_file(tmp_path / "bad_item.json", ["not-a-dict"])) == ()  # type: ignore[list-item]

    # Invalid individual fields (type/whitespace/status/hex)
    bad_variants = [
        {**valid_entry, "key_id": ""},
        {**valid_entry, "key_id": 123},
        {**valid_entry, "trust_root": "   "},
        {**valid_entry, "principal_id": ""},
        {**valid_entry, "public_key_hex": "zz" * 32},
        {**valid_entry, "status": "REVOKED"},
        {**valid_entry, "status": ""},
    ]
    for i, item in enumerate(bad_variants):
        assert tk.load_trusted_registry_keys(_write_keys_file(tmp_path / f"bad_{i}.json", [item])) == ()

    # Omitted status defaults to ACTIVE; allow_zero=True accepts 64 zeros (kills M0060)
    no_status = {k: v for k, v in valid_entry.items() if k != "status"}
    loaded = tk.load_trusted_registry_keys(_write_keys_file(tmp_path / "ok_default.json", [no_status]))
    assert len(loaded) == 1
    assert loaded[0].key_id == "k1"
    assert loaded[0].trust_root == "root-1"
    assert loaded[0].principal_id == "sec-reviewer"
    assert loaded[0].public_key_bytes == bytes.fromhex(pub_hex)
    assert loaded[0].status == "ACTIVE"
    zero_pub = {**valid_entry, "public_key_hex": "0" * 64}
    loaded_zero = tk.load_trusted_registry_keys(_write_keys_file(tmp_path / "ok_zero.json", [zero_pub]))
    assert len(loaded_zero) == 1 and loaded_zero[0].public_key_bytes == b"\x00" * 32


def test_parse_detached_signature_block_exact() -> None:
    assert tk.parse_detached_signature_block(None) is None
    assert tk.parse_detached_signature_block("bad") is None
    good = {
        "algorithm": "ed25519",
        "key_id": "k1",
        "trust_root": "root-1",
        "principal_id": "p1",
        "canonicalization_version": "c1",
        "signature_hex": "ab" * 64,
    }
    parsed = tk.parse_detached_signature_block(good)
    assert parsed is not None
    block, pid = parsed
    assert pid == "p1"
    assert block.algorithm == "ed25519"
    assert block.key_id == "k1"
    assert block.trust_root == "root-1"
    assert block.canonicalization_version == "c1"
    assert block.signature == bytes.fromhex("ab" * 64)

    for bad_field in (
        {"algorithm": "rsa"},
        {"key_id": "   "},
        {"key_id": 1},
        {"trust_root": ""},
        {"principal_id": ""},
        {"canonicalization_version": "c2"},
        {"signature_hex": "ab" * 63},
        {"signature_hex": "zz" * 64},
        {"signature_hex": 123},
    ):
        assert tk.parse_detached_signature_block({**good, **bad_field}) is None


def test_verify_ed25519_with_runtime_all_branches(tmp_path: pathlib.Path, monkeypatch) -> None:
    priv1, pub1 = _make_keypair()
    priv2, pub2 = _make_keypair()
    keys_file = _write_keys_file(
        tmp_path / "keys.json",
        [
            {"key_id": "k1", "trust_root": "root-a", "principal_id": "alice", "public_key_hex": pub1, "status": "ACTIVE"},
            {"key_id": "k2", "trust_root": "root-a", "principal_id": "bob", "public_key_hex": pub2, "status": "ACTIVE"},
        ],
    )
    msg = tk.signature_preimage_bytes("sclass/test/v1", ("alpha", 1))
    sig1 = priv1.sign(msg)
    parsed = tk.parse_detached_signature_block({
        "algorithm": "ed25519",
        "key_id": "k1",
        "trust_root": "root-a",
        "principal_id": "alice",
        "canonicalization_version": "c1",
        "signature_hex": sig1.hex(),
    })
    assert parsed is not None
    blk1, _ = parsed

    # Invalid types (both bad, block bad, message bad)
    assert tk.verify_ed25519_with_runtime("not-block", msg, trusted_keys_path=keys_file) == (False, "INVALID_SIGNATURE_TYPES")  # type: ignore[arg-type]
    assert tk.verify_ed25519_with_runtime(blk1, "not-bytes", trusted_keys_path=keys_file) == (False, "INVALID_SIGNATURE_TYPES")  # type: ignore[arg-type]

    # Empty / absent trusted keys
    assert tk.verify_ed25519_with_runtime(blk1, msg, trusted_keys_path=tmp_path / "missing.json") == (False, "NO_TRUSTED_KEYS_CONFIGURED")

    # Unknown key_id vs wrong trust_root (kills and -> or in matched_key)
    wrong_kid = tk.SignatureBlock("ed25519", "k9", "root-a", "c1", sig1)
    wrong_root = tk.SignatureBlock("ed25519", "k1", "root-b", "c1", sig1)
    assert tk.verify_ed25519_with_runtime(wrong_kid, msg, trusted_keys_path=keys_file) == (False, "UNKNOWN_OR_UNPINNED_KEY")
    assert tk.verify_ed25519_with_runtime(wrong_root, msg, trusted_keys_path=keys_file) == (False, "UNKNOWN_OR_UNPINNED_KEY")

    # Principal mismatch
    assert tk.verify_ed25519_with_runtime(blk1, msg, principal_id="mallory", trusted_keys_path=keys_file) == (False, "PRINCIPAL_KEY_MISMATCH")

    # Invalid signature (signed with wrong key)
    bad_sig_blk = tk.SignatureBlock("ed25519", "k1", "root-a", "c1", priv2.sign(msg))
    ok_bad, reason_bad = tk.verify_ed25519_with_runtime(bad_sig_blk, msg, principal_id="alice", trusted_keys_path=keys_file)
    assert ok_bad is False
    assert reason_bad.startswith("RUNTIME_VERIFY_")

    # Valid signature with shared trust_root across 2 keys (covers roots_added skip branch L174->177)
    assert tk.verify_ed25519_with_runtime(blk1, msg, principal_id="alice", trusted_keys_path=keys_file) == (True, "VALID")
    assert tk.verify_ed25519_with_runtime(blk1, msg, principal_id=None, trusted_keys_path=keys_file) == (True, "VALID")

    # Verify sqlite3.connect uses ":memory:" (kills M0124)
    import sqlite3 as _sq
    seen_db: list[object] = []
    orig_connect = _sq.connect

    def _spy_connect(db: object, *a: object, **kw: object) -> object:
        seen_db.append(db)
        return orig_connect(db, *a, **kw)  # type: ignore[arg-type]

    monkeypatch.setattr(tk.sqlite3, "connect", _spy_connect)
    assert tk.verify_ed25519_with_runtime(blk1, msg, principal_id="alice", trusted_keys_path=keys_file) == (True, "VALID")
    assert seen_db == [":memory:"]


def test_load_trusted_registry_keys_symlink_rejected(tmp_path: pathlib.Path, monkeypatch) -> None:
    import stat
    from types import SimpleNamespace

    _, pub_hex = _make_keypair()
    target = _write_keys_file(
        tmp_path / "target.json",
        [{"key_id": "k1", "trust_root": "r1", "principal_id": "p1", "public_key_hex": pub_hex, "status": "ACTIVE"}],
    )
    orig_lstat = os.lstat

    def _fake_lstat(p: object) -> object:
        if pathlib.Path(str(p)) == target:
            return SimpleNamespace(st_mode=stat.S_IFLNK | 0o777)
        return orig_lstat(p)  # type: ignore[arg-type]

    monkeypatch.setattr(os, "lstat", _fake_lstat)
    assert tk.load_trusted_registry_keys(target) == ()
