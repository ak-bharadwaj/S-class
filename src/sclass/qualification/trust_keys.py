"""Pinned Ed25519 trust-key loader and frozen-runtime verifier adapter (TD-15 / TD-20).

OWNER-DECISION I: The tracked production key list (`governance/REGISTRY-TRUSTED-KEYS.json`)
is intentionally empty until owner key custody is provisioned; an empty key list fails
closed so no RegistryAuthority can be issued and no qualified adapter entry verifies.
"""
from __future__ import annotations

import json
import os
import pathlib
import re
import sqlite3
import stat
import sys
import time
from dataclasses import dataclass
from typing import Any, Mapping, Optional, Tuple

_REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
for _p in (_REPO_ROOT / "10-CONFORMANCE", _REPO_ROOT / "20-RUNTIME"):
    if _p.is_dir() and str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from sclass.config.canonical import is_valid_sha256_hex, strict_json_loads
from sclass_runtime_v6_0_1 import (  # noqa: E402
    PinnedKey,
    SQLiteKeyDirectory,
    SignatureBlock,
    SignatureVerificationResult,
    UtcInstant,
    signature_preimage,
)

DEFAULT_TRUSTED_KEYS_PATH = _REPO_ROOT / "governance" / "REGISTRY-TRUSTED-KEYS.json"
_HEX_128_RE = re.compile(r"^[0-9a-fA-F]{128}$")


@dataclass(frozen=True)
class TrustedRegistryKey:
    key_id: str
    trust_root: str
    principal_id: str
    public_key_bytes: bytes
    status: str = "ACTIVE"


def _resolve_keys_path(keys_path: Optional[pathlib.Path | str] = None) -> pathlib.Path:
    if keys_path is None:
        return pathlib.Path(DEFAULT_TRUSTED_KEYS_PATH)
    return pathlib.Path(keys_path)


def load_trusted_registry_keys(
    keys_path: Optional[pathlib.Path | str] = None,
) -> Tuple[TrustedRegistryKey, ...]:
    """Load pinned Ed25519 registry keys fail-closed; absent/empty/invalid => ()."""
    p = _resolve_keys_path(keys_path)
    try:
        st = os.lstat(p)
        if stat.S_ISLNK(st.st_mode) or not stat.S_ISREG(st.st_mode):
            return ()
    except OSError:
        return ()

    try:
        data = strict_json_loads(p.read_text(encoding="utf-8"))
    except Exception:
        return ()

    if not isinstance(data, Mapping) or data.get("schema_version") != "1.0":
        return ()
    raw_keys = data.get("trusted_keys")
    if not isinstance(raw_keys, list) or not raw_keys:
        return ()

    parsed: list[TrustedRegistryKey] = []
    for item in raw_keys:
        if not isinstance(item, Mapping):
            return ()
        kid = item.get("key_id")
        root = item.get("trust_root")
        principal = item.get("principal_id")
        pub_hex = item.get("public_key_hex")
        status = item.get("status", "ACTIVE")
        if (
            type(kid) is not str
            or not kid.strip()
            or type(root) is not str
            or not root.strip()
            or type(principal) is not str
            or not principal.strip()
            or type(pub_hex) is not str
            or not is_valid_sha256_hex(pub_hex, allow_zero=False)
            or type(status) is not str
            or not status.strip()
        ):
            return ()
        if status != "ACTIVE":
            continue
        parsed.append(
            TrustedRegistryKey(
                key_id=kid,
                trust_root=root,
                principal_id=principal,
                public_key_bytes=bytes.fromhex(pub_hex.strip()),
                status="ACTIVE",
            )
        )
    return tuple(parsed)


def parse_detached_signature_block(sig_raw: Any) -> Optional[Tuple[SignatureBlock, str]]:
    """Parse detached JSON signature dict into (SignatureBlock, principal_id), or None."""
    if not isinstance(sig_raw, Mapping):
        return None
    alg = sig_raw.get("algorithm")
    kid = sig_raw.get("key_id")
    root = sig_raw.get("trust_root")
    principal = sig_raw.get("principal_id")
    cver = sig_raw.get("canonicalization_version")
    sig_hex = sig_raw.get("signature_hex")
    if (
        alg != "ed25519"
        or type(kid) is not str
        or not kid.strip()
        or type(root) is not str
        or not root.strip()
        or type(principal) is not str
        or not principal.strip()
        or cver != "c1"
        or type(sig_hex) is not str
        or not _HEX_128_RE.match(sig_hex.strip())
    ):
        return None
    block = SignatureBlock(
        algorithm="ed25519",
        key_id=kid,
        trust_root=root,
        canonicalization_version="c1",
        signature=bytes.fromhex(sig_hex.strip()),
    )
    return block, principal


def verify_ed25519_with_runtime(
    block: SignatureBlock,
    message: bytes,
    *,
    principal_id: Optional[str] = None,
    trusted_keys_path: Optional[pathlib.Path | str] = None,
) -> Tuple[bool, str]:
    """Verify Ed25519 signature using the frozen runtime SQLiteKeyDirectory against pinned keys."""
    if type(block) is not SignatureBlock or type(message) is not bytes:
        return False, "INVALID_SIGNATURE_TYPES"

    keys = load_trusted_registry_keys(trusted_keys_path)
    if not keys:
        return False, "NO_TRUSTED_KEYS_CONFIGURED"

    matched_key = next(
        (k for k in keys if k.key_id == block.key_id and k.trust_root == block.trust_root),
        None,
    )
    if matched_key is None:
        return False, "UNKNOWN_OR_UNPINNED_KEY"
    if principal_id is not None and matched_key.principal_id != principal_id:
        return False, "PRINCIPAL_KEY_MISMATCH"

    conn = sqlite3.connect(":memory:")
    try:
        pinned = {PinnedKey(k.trust_root, k.public_key_bytes) for k in keys}
        norm_pins = {(pk.trust_root, pk.public_key) for pk in pinned}
        kd = SQLiteKeyDirectory(conn, pinned_keys=norm_pins)
        roots_added: set[str] = set()
        for k in keys:
            if k.trust_root not in roots_added:
                kd.add_root(k.trust_root)
                roots_added.add(k.trust_root)
            kd.register(k.key_id, k.trust_root, k.public_key_bytes)
        res = kd.verify_current(block, message, UtcInstant(time.time_ns()))
        if res is not SignatureVerificationResult.VALID:
            return False, f"RUNTIME_VERIFY_{res.value}"
        return True, "VALID"
    finally:
        conn.close()


def signature_preimage_bytes(domain: str, payload: Any) -> bytes:
    """Expose frozen runtime signature_preimage cleanly."""
    return signature_preimage(domain, payload)
