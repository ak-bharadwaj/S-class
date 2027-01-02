"""Test-only ephemeral cryptographic keys & rehearsal helpers for Block 8 (L11).

Never imported by src/. Never writes private keys inside the repository tree.
"""
from __future__ import annotations

from typing import Callable, Tuple

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat


def generate_ephemeral_ed25519(key_id: str = "b8-test-key-1") -> Tuple[str, Callable[[bytes], bytes], bytes]:
    """Return ``(key_id, sign_fn, raw_public_bytes)`` for an ephemeral in-memory Ed25519 keypair."""
    priv = Ed25519PrivateKey.generate()
    pub_raw = priv.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    return key_id, priv.sign, pub_raw
