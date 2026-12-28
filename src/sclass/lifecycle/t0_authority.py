"""Strict owner/rehearsal authority bundle validator for Block 6 T0 (D-2).

Zero key generation occurs in ``src/``. Every missing, empty, malformed, wrong-type,
unsigned, bad-signature, agent-signed, or mode-mismatched bundle fails closed with
``T0AuthorityError("BLOCKED_ON_HUMAN: ...")``.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import json
import os
import pathlib
import re
import stat
from typing import Any, Tuple

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from sclass.config.canonical import strict_json_loads

_HEX_64_RE = re.compile(r"^[0-9a-fA-F]{64}$")
_HEX_128_RE = re.compile(r"^[0-9a-fA-F]{128}$")
_DIGEST_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
_ZERO_DIGEST = "sha256:" + ("00" * 32)
_ALLOWED_MODES = frozenset({"AUTHORITATIVE", "REHEARSAL"})
_ALLOWED_KEY_ACTOR_KINDS = frozenset({"HUMAN", "AUTHORITY", "VERIFIER", "ASSESSOR"})


class T0AuthorityError(ValueError):
    """Raised when T0 authority inputs are missing, malformed, untrusted, or mode-mismatched."""

    def __init__(self, reason: str) -> None:
        msg = reason if reason.startswith("BLOCKED_ON_HUMAN:") else f"BLOCKED_ON_HUMAN: {reason}"
        super().__init__(msg)


@dataclass(frozen=True)
class ValidatedTrustedKey:
    key_id: str
    trust_root: str
    principal_id: str
    actor_kind: str
    public_key_bytes: bytes
    status: str


@dataclass(frozen=True)
class ValidatedApprovalRecord:
    approval_id: str
    signer_principal_id: str
    signer_key_id: str
    signer_actor_kind: str
    scope: str
    digest: str
    signature_bytes: bytes


@dataclass(frozen=True)
class ValidatedT0AuthorityBundle:
    authority_mode: str
    trusted_keys: Tuple[ValidatedTrustedKey, ...]
    approvals: Tuple[ValidatedApprovalRecord, ...]
    signing_keys: Mapping[str, bytes]


def _require_exact_nonempty_str(value: object, field: str) -> str:
    if type(value) is not str or not value.strip():
        raise T0AuthorityError(f"{field}: expected non-empty exact str")
    return value


def _require_digest(value: object, field: str) -> str:
    s = _require_exact_nonempty_str(value, field)
    if not _DIGEST_RE.match(s) or s == _ZERO_DIGEST:
        raise T0AuthorityError(f"{field}: expected canonical non-zero sha256 digest")
    return s


def approval_signing_preimage(
    *,
    approval_id: str,
    digest: str,
    scope: str,
    signer_actor_kind: str,
    signer_key_id: str,
    signer_principal_id: str,
) -> bytes:
    """Canonical deterministic JSON bytes signed by the human owner for an ApprovalRecord."""
    payload = {
        "signer_principal_id": signer_principal_id,
        "approval_id": approval_id,
        "digest": digest,
        "scope": scope,
        "signer_actor_kind": signer_actor_kind,
        "signer_key_id": signer_key_id,
    }
    return json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _read_regular_json(path: pathlib.Path | str, label: str) -> Mapping[str, Any]:
    p = pathlib.Path(path)
    try:
        st = os.lstat(p)
    except OSError as exc:
        raise T0AuthorityError(f"missing {label}: {p}") from exc
    if stat.S_ISLNK(st.st_mode) or not stat.S_ISREG(st.st_mode):
        raise T0AuthorityError(f"{label} must be a regular non-symlink file: {p}")
    try:
        raw = p.read_text(encoding="utf-8")
    except Exception as exc:
        raise T0AuthorityError(f"unreadable {label}: {exc}") from exc
    if not raw.strip():
        raise T0AuthorityError(f"{label} is empty: {p}")
    try:
        data = strict_json_loads(raw)
    except Exception as exc:
        raise T0AuthorityError(f"malformed JSON in {label}: {exc}") from exc
    if not isinstance(data, Mapping):
        raise T0AuthorityError(f"{label} top-level value must be a JSON object")
    if not data:
        raise T0AuthorityError(f"{label} JSON object is empty")
    return data


def _parse_trusted_keys(raw_keys: object, label: str) -> Tuple[ValidatedTrustedKey, ...]:
    if not isinstance(raw_keys, list) or not raw_keys:
        raise T0AuthorityError(f"{label}: trusted_keys must be a non-empty list")
    parsed: list[ValidatedTrustedKey] = []
    seen_ids: set[str] = set()
    for idx, item in enumerate(raw_keys):
        pfx = f"{label}.trusted_keys[{idx}]"
        if not isinstance(item, Mapping):
            raise T0AuthorityError(f"{pfx}: expected object")
        key_id = _require_exact_nonempty_str(item.get("key_id"), f"{pfx}.key_id")
        if key_id in seen_ids:
            raise T0AuthorityError(f"{pfx}: duplicate key_id {key_id!r}")
        seen_ids.add(key_id)
        trust_root = _require_exact_nonempty_str(item.get("trust_root"), f"{pfx}.trust_root")
        principal_id = _require_exact_nonempty_str(item.get("principal_id"), f"{pfx}.principal_id")
        actor_kind = _require_exact_nonempty_str(item.get("actor_kind"), f"{pfx}.actor_kind")
        if actor_kind not in _ALLOWED_KEY_ACTOR_KINDS:
            raise T0AuthorityError(f"{pfx}.actor_kind: disallowed actor kind {actor_kind!r}")
        status = _require_exact_nonempty_str(item.get("status", "ACTIVE"), f"{pfx}.status")
        pub_hex = _require_exact_nonempty_str(item.get("public_key_hex"), f"{pfx}.public_key_hex")
        if not _HEX_64_RE.match(pub_hex):
            raise T0AuthorityError(f"{pfx}.public_key_hex: expected 64 hex chars (32-byte Ed25519 key)")
        pub_bytes = bytes.fromhex(pub_hex)
        Ed25519PublicKey.from_public_bytes(pub_bytes)
        parsed.append(
            ValidatedTrustedKey(
                key_id=key_id,
                trust_root=trust_root,
                principal_id=principal_id,
                actor_kind=actor_kind,
                public_key_bytes=pub_bytes,
                status=status,
            )
        )
    if not any(k.actor_kind == "HUMAN" and k.status == "ACTIVE" for k in parsed):
        raise T0AuthorityError(f"{label}: at least one ACTIVE HUMAN trusted key is required")
    return tuple(parsed)


def _parse_and_verify_approvals(
    raw_approvals: object,
    trusted_keys: Tuple[ValidatedTrustedKey, ...],
    label: str,
) -> Tuple[ValidatedApprovalRecord, ...]:
    if not isinstance(raw_approvals, list) or not raw_approvals:
        raise T0AuthorityError(f"{label}: approvals must be a non-empty list")
    key_by_id = {k.key_id: k for k in trusted_keys}
    parsed: list[ValidatedApprovalRecord] = []
    seen_ids: set[str] = set()
    for idx, item in enumerate(raw_approvals):
        pfx = f"{label}.approvals[{idx}]"
        if not isinstance(item, Mapping):
            raise T0AuthorityError(f"{pfx}: expected object")
        approval_id = _require_exact_nonempty_str(item.get("approval_id"), f"{pfx}.approval_id")
        if approval_id in seen_ids:
            raise T0AuthorityError(f"{pfx}: duplicate approval_id {approval_id!r}")
        seen_ids.add(approval_id)
        principal_id = _require_exact_nonempty_str(item.get("signer_principal_id"), f"{pfx}.signer_principal_id")
        key_id = _require_exact_nonempty_str(item.get("signer_key_id"), f"{pfx}.signer_key_id")
        actor_kind = _require_exact_nonempty_str(item.get("signer_actor_kind"), f"{pfx}.signer_actor_kind")
        if actor_kind != "HUMAN":
            raise T0AuthorityError(f"{pfx}.signer_actor_kind: non-HUMAN signer {actor_kind!r} rejected")
        scope = _require_exact_nonempty_str(item.get("scope"), f"{pfx}.scope")
        digest = _require_digest(item.get("digest"), f"{pfx}.digest")
        sig_hex = _require_exact_nonempty_str(item.get("signature_hex"), f"{pfx}.signature_hex")
        if not _HEX_128_RE.match(sig_hex):
            raise T0AuthorityError(f"{pfx}.signature_hex: expected 128 hex chars (64-byte Ed25519 signature)")
        key = key_by_id.get(key_id)
        if key is None:
            raise T0AuthorityError(f"{pfx}: unknown signer_key_id {key_id!r}")
        if key.status != "ACTIVE":
            raise T0AuthorityError(f"{pfx}: signer key {key_id!r} is not ACTIVE ({key.status!r})")
        if key.actor_kind != "HUMAN":
            raise T0AuthorityError(f"{pfx}: signer key {key_id!r} is non-HUMAN ({key.actor_kind!r})")
        if key.principal_id != principal_id:
            raise T0AuthorityError(f"{pfx}: signer_principal_id {principal_id!r} does not match key owner {key.principal_id!r}")
        sig_bytes = bytes.fromhex(sig_hex)
        preimage = approval_signing_preimage(
            approval_id=approval_id,
            digest=digest,
            scope=scope,
            signer_actor_kind=actor_kind,
            signer_key_id=key_id,
            signer_principal_id=principal_id,
        )
        try:
            Ed25519PublicKey.from_public_bytes(key.public_key_bytes).verify(sig_bytes, preimage)
        except InvalidSignature as exc:
            raise T0AuthorityError(f"{pfx}: invalid Ed25519 signature for approval {approval_id!r}") from exc
        parsed.append(
            ValidatedApprovalRecord(
                approval_id=approval_id,
                signer_principal_id=principal_id,
                signer_key_id=key_id,
                signer_actor_kind=actor_kind,
                scope=scope,
                digest=digest,
                signature_bytes=sig_bytes,
            )
        )
    return tuple(parsed)


def _parse_signing_keys(raw: object, base_dir: pathlib.Path, label: str) -> dict[str, bytes]:
    if raw is None:
        return {}
    if type(raw) is str:
        raw_path = base_dir / pathlib.Path(raw)
        mapping = _read_regular_json(raw_path, f"{label}.signing_keys_path")
    elif isinstance(raw, Mapping):
        mapping = raw
    else:
        raise T0AuthorityError(f"{label}: signing_keys must be an object mapping role->hex seed")
    out: dict[str, bytes] = {}
    for role, seed_hex in mapping.items():
        r = _require_exact_nonempty_str(role, f"{label}.signing_keys key")
        s = _require_exact_nonempty_str(seed_hex, f"{label}.signing_keys[{r}]")
        if not _HEX_64_RE.match(s):
            raise T0AuthorityError(f"{label}.signing_keys[{r}]: expected 64 hex chars (32-byte Ed25519 seed)")
        out[r] = bytes.fromhex(s)
    return out


def validate_t0_authority_bundle(
    bundle_path: pathlib.Path | str,
    *,
    expected_mode: str,
) -> ValidatedT0AuthorityBundle:
    """Strictly parse and cryptographically verify a T0 authority bundle JSON file."""
    if expected_mode not in _ALLOWED_MODES:
        raise T0AuthorityError(f"invalid expected_mode: {expected_mode!r}")
    p = pathlib.Path(bundle_path)
    data = _read_regular_json(p, "authority bundle")
    if data.get("schema_version") != "1.0":
        raise T0AuthorityError("authority bundle schema_version must be '1.0'")
    mode = _require_exact_nonempty_str(data.get("authority_mode"), "authority_mode")
    if mode not in _ALLOWED_MODES:
        raise T0AuthorityError(f"invalid authority_mode in bundle: {mode!r}")
    if mode != expected_mode:
        raise T0AuthorityError(
            f"authority_mode mismatch: bundle declares {mode!r}, command requires {expected_mode!r}"
        )
    trusted_keys = _parse_trusted_keys(data.get("trusted_keys"), "authority bundle")
    approvals = _parse_and_verify_approvals(data.get("approvals"), trusted_keys, "authority bundle")
    sk_raw = data["signing_keys"] if "signing_keys" in data else data.get("signing_keys_path")
    signing_keys = _parse_signing_keys(sk_raw, p.parent, "authority bundle")
    return ValidatedT0AuthorityBundle(
        authority_mode=mode,
        trusted_keys=trusted_keys,
        approvals=approvals,
        signing_keys=signing_keys,
    )


def validate_owner_key_and_approval_files(
    keys_path: pathlib.Path | str,
    approvals_path: pathlib.Path | str,
) -> Tuple[bool, str]:
    """Validate separate owner trusted-keys and ApprovalRecord JSON files (used by tools/t0_owner_run.py)."""
    try:
        keys_data = _read_regular_json(keys_path, "owner trusted keys file")
        if keys_data.get("schema_version") != "1.0":
            raise T0AuthorityError("owner trusted keys file schema_version must be '1.0'")
        trusted_keys = _parse_trusted_keys(keys_data.get("trusted_keys"), "owner trusted keys file")

        approvals_data = _read_regular_json(approvals_path, "owner ApprovalRecord bundle")
        if approvals_data.get("schema_version") != "1.0":
            raise T0AuthorityError("owner ApprovalRecord bundle schema_version must be '1.0'")
        if approvals_data.get("authority_mode") == "REHEARSAL":
            raise T0AuthorityError("REHEARSAL ApprovalRecord bundle rejected in AUTHORITATIVE owner run")
        _parse_and_verify_approvals(approvals_data.get("approvals"), trusted_keys, "owner ApprovalRecord bundle")
    except T0AuthorityError as exc:
        return False, str(exc)
    return True, "OK"
