"""TEST-ONLY Qualification Registry & Ed25519 Authority Helper (NEVER IMPORTED BY src/).

Provides:
- Deterministic TEST-ONLY Ed25519 signing/verification keys confined to tests/helpers/ (TD-15/TD-20).
- test_only_registry_authority(): creates a verified RegistryAuthority using TEST-ONLY keys.
- test_only_trusted_keys(): context manager patching DEFAULT_TRUSTED_KEYS_PATH to TEST-ONLY keys.
- use_test_only_qualified_registry(): digest- and Ed25519-signed temp store for 195-MUST fixture/detector suites.
"""
from __future__ import annotations

import contextlib
import json
import pathlib
import tempfile
import time
import uuid
from typing import Any, Dict, Iterator, Mapping, Optional
from unittest.mock import patch

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from sclass.product.adapter_qualification_contract import DECLARED_ADAPTER_CATEGORIES
from sclass.product.registry import (
    REGISTRY_AUTHORITY_DOMAIN,
    REGISTRY_AUTHORITY_SCOPE,
    RegistryAuthority,
    RegistryAuthorityAttestation,
)
from sclass.product.registry_table import REGISTRY_TABLE_ROWS
from sclass.qualification import adapter_registry, trust_keys
from sclass.qualification.f10_validation import compute_sha256_json
from sclass_runtime_v6_0_1 import SignatureBlock, signature_preimage

_NEEDS_ENGINE_BY_MUST: Dict[str, bool] = {
    row["must_id"]: bool(row["needs_engine"]) for row in REGISTRY_TABLE_ROWS
}

_FALLBACK_TEST_CATEGORY = "schema validators"

# Deterministic TEST-ONLY Ed25519 key material confined to tests/helpers/
_TEST_ONLY_SEED = b"SCLASS-TEST-ONLY-REGISTRY-KEY-01"
assert len(_TEST_ONLY_SEED) == 32
_TEST_ONLY_PRIVATE_KEY = Ed25519PrivateKey.from_private_bytes(_TEST_ONLY_SEED)
_TEST_ONLY_PUBLIC_BYTES = _TEST_ONLY_PRIVATE_KEY.public_key().public_bytes(
    serialization.Encoding.Raw, serialization.PublicFormat.Raw
)
TEST_ONLY_KEY_ID = "TEST-ONLY-registry-key-1"
TEST_ONLY_TRUST_ROOT = "TEST-ONLY-root"
TEST_ONLY_PRINCIPAL_ID = "TEST-ONLY-human-maintainer"

_CACHED_TEST_AUTHORITY: Optional[RegistryAuthority] = None


def write_test_only_trusted_keys_file(path: pathlib.Path) -> pathlib.Path:
    """Write labelled TEST-ONLY trusted keys JSON to path."""
    payload = {
        "schema_version": "1.0",
        "label": "TEST_ONLY_UNTRUSTED_IN_PRODUCTION",
        "trusted_keys": [
            {
                "key_id": TEST_ONLY_KEY_ID,
                "trust_root": TEST_ONLY_TRUST_ROOT,
                "principal_id": TEST_ONLY_PRINCIPAL_ID,
                "public_key_hex": _TEST_ONLY_PUBLIC_BYTES.hex(),
                "status": "ACTIVE",
            }
        ],
    }
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8", newline="\n")
    return path


def _sign_entry_dict(entry: Mapping[str, Any]) -> Dict[str, Any]:
    out = dict(entry)
    out.setdefault("adapter_version", "0.0.0-test")
    out.setdefault("qualification_record_ref", f"records/{out['adapter_id']}.json")
    out.setdefault("approval_set_digest", "c" * 64)
    out.setdefault("status", "QUALIFIED")
    preimage = signature_preimage(
        adapter_registry.ADAPTER_ENTRY_SIGNING_DOMAIN,
        adapter_registry._canonical_entry_tuple(out),
    )
    sig = _TEST_ONLY_PRIVATE_KEY.sign(preimage)
    out["entry_signature"] = {
        "algorithm": "ed25519",
        "key_id": TEST_ONLY_KEY_ID,
        "trust_root": TEST_ONLY_TRUST_ROOT,
        "principal_id": TEST_ONLY_PRINCIPAL_ID,
        "canonicalization_version": "c1",
        "signature_hex": sig.hex(),
    }
    return out


def make_test_registry_authority(
    attestation: RegistryAuthorityAttestation,
    *,
    trusted_keys_path: pathlib.Path | str,
) -> RegistryAuthority:
    """Test-only seam to instantiate RegistryAuthority with a test trusted-keys file."""
    with patch.object(trust_keys, "DEFAULT_TRUSTED_KEYS_PATH", pathlib.Path(trusted_keys_path)):
        return RegistryAuthority(attestation)


def test_only_registry_authority() -> RegistryAuthority:
    """Issue a verified RegistryAuthority backed by TEST-ONLY keys (never production custody)."""
    global _CACHED_TEST_AUTHORITY
    if _CACHED_TEST_AUTHORITY is not None:
        return _CACHED_TEST_AUTHORITY

    now_ns = time.time_ns()
    exp_ns = now_ns + 86_400 * 1_000_000_000
    nonce = f"test-only-{uuid.uuid4().hex}"
    msg = signature_preimage(
        REGISTRY_AUTHORITY_DOMAIN,
        (TEST_ONLY_KEY_ID, TEST_ONLY_TRUST_ROOT, REGISTRY_AUTHORITY_SCOPE, nonce, now_ns, exp_ns),
    )
    sig_bytes = _TEST_ONLY_PRIVATE_KEY.sign(msg)
    att = RegistryAuthorityAttestation(
        issuer_key_id=TEST_ONLY_KEY_ID,
        trust_root=TEST_ONLY_TRUST_ROOT,
        scope=REGISTRY_AUTHORITY_SCOPE,
        nonce=nonce,
        issued_at_ns=now_ns,
        expires_at_ns=exp_ns,
        signature=SignatureBlock("ed25519", TEST_ONLY_KEY_ID, TEST_ONLY_TRUST_ROOT, "c1", sig_bytes),
    )
    with tempfile.TemporaryDirectory() as td:
        keys_file = write_test_only_trusted_keys_file(pathlib.Path(td) / "test_only_trusted_keys.json")
        auth = make_test_registry_authority(att, trusted_keys_path=keys_file)
    _CACHED_TEST_AUTHORITY = auth
    return auth


@contextlib.contextmanager
def test_only_trusted_keys() -> Iterator[Dict[str, Any]]:
    """Temporarily point DEFAULT_TRUSTED_KEYS_PATH to labelled TEST-ONLY key file."""
    with tempfile.TemporaryDirectory() as tmp_dir:
        keys_file = write_test_only_trusted_keys_file(pathlib.Path(tmp_dir) / "test_only_trusted_keys.json")
        with patch.object(trust_keys, "DEFAULT_TRUSTED_KEYS_PATH", keys_file):
            yield {
                "trusted_keys_path": keys_file,
                "signing_private_key": _TEST_ONLY_PRIVATE_KEY,
                "signer_key_id": TEST_ONLY_KEY_ID,
                "signer_trust_root": TEST_ONLY_TRUST_ROOT,
                "signer_principal_id": TEST_ONLY_PRINCIPAL_ID,
            }


def build_test_only_fixture_adapters() -> Dict[str, Dict[str, Any]]:
    """Build labelled, Ed25519-signed TEST-ONLY fixture adapter entries for each F10 category + legacy IDs."""
    entries: Dict[str, Dict[str, Any]] = {}
    for idx, cat in enumerate(sorted(DECLARED_ADAPTER_CATEGORIES), 1):
        aid = f"test-only-adapter-{idx}"
        dig = f"{idx:064x}"
        entries[aid] = _sign_entry_dict(
            {
                "adapter_id": aid,
                "adapter_version": "0.0.0-test",
                "adapter_digest": dig,
                "category": cat,
                "qualification_record_ref": f"records/{aid}.json",
                "record_digest": f"{idx + 100:064x}",
                "approval_set_digest": f"{idx + 200:064x}",
                "status": "QUALIFIED",
                "test_only": True,
                "label": "TEST_ONLY_REGISTRY_FIXTURE",
            }
        )
    for legacy_name in ("pytest-sclass", "junit-sclass", "cargo-test-sclass", "go-test-sclass"):
        entries[legacy_name] = _sign_entry_dict(
            {
                "adapter_id": legacy_name,
                "adapter_version": "0.0.0-test",
                "adapter_digest": "a" * 64,
                "category": "contract testers",
                "qualification_record_ref": f"records/{legacy_name}.json",
                "record_digest": "b" * 64,
                "approval_set_digest": "c" * 64,
                "status": "QUALIFIED",
                "test_only": True,
                "label": "TEST_ONLY_REGISTRY_FIXTURE",
            }
        )
    return entries


def test_adapter_ref_for(must_id: str) -> Dict[str, str]:
    """Return a valid TEST-ONLY adapter_ref matching build_test_only_fixture_adapters()."""
    raw_cat = adapter_registry._extract_f10_category_for_must(must_id)
    target_cat = raw_cat if raw_cat not in (None, "ANY_DECLARED") else _FALLBACK_TEST_CATEGORY
    for entry in build_test_only_fixture_adapters().values():
        if entry["category"] == target_cat:
            return {
                "adapter_id": str(entry["adapter_id"]),
                "adapter_digest": str(entry["adapter_digest"]),
                "category": str(entry["category"]),
            }
    raise RuntimeError(f"No test fixture adapter for category {target_cat!r}")


def attach_test_adapter_ref(
    must_id: str,
    payload: Mapping[str, Any],
    *,
    needs_engine: Optional[bool] = None,
) -> Dict[str, Any]:
    """Attach TEST-ONLY adapter_ref when must_id requires an engine and payload omits adapter_ref."""
    out = dict(payload)
    requires_eng = _NEEDS_ENGINE_BY_MUST.get(must_id, False) if needs_engine is None else bool(needs_engine)
    if requires_eng and "adapter_ref" not in out:
        out["adapter_ref"] = test_adapter_ref_for(must_id)
    return out


@contextlib.contextmanager
def test_only_qualified_registry(
    extra_adapters: Optional[Mapping[str, Mapping[str, Any]]] = None,
) -> Iterator[Dict[str, Any]]:
    """Write a digest- and Ed25519-signed temp store and point registry defaults at it via explicit patching."""
    adapters = build_test_only_fixture_adapters()
    if extra_adapters:
        for k, v in extra_adapters.items():
            d = _sign_entry_dict(v)
            d.setdefault("test_only", True)
            d.setdefault("label", "TEST_ONLY_REGISTRY_FIXTURE")
            adapters[str(k)] = d

    body = {"schema_version": "1.0", "adapters": adapters}
    reg_digest = compute_sha256_json(body)
    full = {"schema_version": "1.0", "adapters": adapters, "registry_digest": reg_digest}

    orig_extract = adapter_registry._extract_f10_category_for_must

    def _test_category_resolver(mid: str) -> str:
        cat = orig_extract(mid)
        return cat if cat is not None else _FALLBACK_TEST_CATEGORY

    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_dir_p = pathlib.Path(tmp_dir)
        tmp_store = tmp_dir_p / "test_only_qualified_adapters.json"
        tmp_store.write_text(json.dumps(full, sort_keys=True, indent=2) + "\n", encoding="utf-8", newline="\n")
        tmp_keys = write_test_only_trusted_keys_file(tmp_dir_p / "test_only_trusted_keys.json")
        with (
            patch.object(trust_keys, "DEFAULT_TRUSTED_KEYS_PATH", tmp_keys),
            patch.object(adapter_registry, "DEFAULT_REGISTRY_PATH", tmp_store),
            patch.object(adapter_registry, "_extract_f10_category_for_must", _test_category_resolver),
            patch.object(adapter_registry, "_is_extension_must", lambda mid: False),
        ):
            yield {"store_path": tmp_store, "trusted_keys_path": tmp_keys, "adapters": adapters}


use_test_only_qualified_registry = test_only_qualified_registry
test_only_registry_authority.__test__ = False
test_only_trusted_keys.__test__ = False
test_only_qualified_registry.__test__ = False
