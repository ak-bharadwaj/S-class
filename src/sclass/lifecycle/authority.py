"""Injected authority bundle and public-API policy activation (6a-1 / L3 / L11 / L12).

Zero key generation occurs in ``src/``. Every authority field defaults to ``None``
and fails closed with ``MissingAuthority``.
"""
from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from typing import Any, Optional, Tuple

import sclass_runtime_v6_0_1 as R
import sclass_semantics_v6_0_1 as S


class MissingAuthority(ValueError):
    """Raised when required injected authority material is missing or invalid."""


def _require_nonempty_str(value: object, field: str) -> str:
    if type(value) is not str or not value.strip():
        raise MissingAuthority(f"{field}: expected non-empty exact str, got {value!r}")
    return value


def _validate_str_map(value: object, field: str) -> R.FrozenMap:
    if value is None or not isinstance(value, Mapping):
        raise MissingAuthority(f"{field}: expected str->str mapping, got {type(value).__name__}")
    items: list[tuple[str, str]] = []
    for k, v in value.items():
        if type(k) is not str or not k.strip():
            raise MissingAuthority(f"{field}: invalid key {k!r}")
        if type(v) is not str or not v.strip():
            raise MissingAuthority(f"{field}: invalid value {v!r} for key {k!r}")
        items.append((k, v))
    return R.FrozenMap.from_items(tuple(sorted(items)))


def _validate_verifier_profiles(value: object) -> R.FrozenMap:
    if value is None or not isinstance(value, Mapping):
        raise MissingAuthority(f"verifier_profiles: expected mapping, got {type(value).__name__}")
    items: list[tuple[str, S.IndependenceProfile]] = []
    for k, v in value.items():
        if type(k) is not str or not k.strip():
            raise MissingAuthority(f"verifier_profiles: invalid verifier id {k!r}")
        if not isinstance(v, S.IndependenceProfile):
            raise MissingAuthority(f"verifier_profiles[{k!r}]: expected IndependenceProfile, got {type(v).__name__}")
        items.append((k, v))
    return R.FrozenMap.from_items(tuple(sorted(items, key=lambda kv: kv[0])))


@dataclass(frozen=True)
class AuthorityBundle:
    """Injected signing & directory material. Every field defaults to None (fail-closed)."""

    trusted_keys_path: Optional[str] = None
    actor_id: Optional[str] = None
    trust_root: Optional[str] = None
    pinned_keys: Optional[Tuple[Any, ...]] = None
    principal_directory: Optional[Mapping[str, str]] = None
    principal_authority_ids: Optional[Mapping[str, str]] = None
    verifier_profiles: Optional[Mapping[str, S.IndependenceProfile]] = None
    sign_command: Optional[Callable[[R.Command], R.SignatureBlock]] = None
    sign_approval: Optional[Callable[[S.ApprovalRecord], S.SignatureBlock]] = None
    now_ns: Optional[int] = None


def validate_authority_bundle(bundle: object) -> tuple[
    str,
    str,
    str,
    R.FrozenMap,
    R.FrozenMap,
    R.FrozenMap,
    Callable[[R.Command], R.SignatureBlock],
    Callable[[S.ApprovalRecord], S.SignatureBlock],
    int,
]:
    """Validate every required field of an AuthorityBundle strictly fail-closed."""
    if not isinstance(bundle, AuthorityBundle):
        raise MissingAuthority(f"bundle: expected AuthorityBundle, got {type(bundle).__name__}")
    actor_id = _require_nonempty_str(bundle.actor_id, "actor_id")
    trust_root = _require_nonempty_str(bundle.trust_root, "trust_root")
    keys_path = _require_nonempty_str(bundle.trusted_keys_path, "trusted_keys_path")
    if bundle.pinned_keys is None or not isinstance(bundle.pinned_keys, tuple):
        raise MissingAuthority("pinned_keys: expected tuple of PinnedKey")
    pdir = _validate_str_map(bundle.principal_directory, "principal_directory")
    paids = _validate_str_map(bundle.principal_authority_ids, "principal_authority_ids")
    vprof = _validate_verifier_profiles(bundle.verifier_profiles)
    if not callable(bundle.sign_command):
        raise MissingAuthority("sign_command: callable signer is required")
    if not callable(bundle.sign_approval):
        raise MissingAuthority("sign_approval: callable approval signer is required")
    if type(bundle.now_ns) is not int or bundle.now_ns <= 0:
        raise MissingAuthority(f"now_ns: expected positive exact int, got {bundle.now_ns!r}")
    return keys_path, actor_id, trust_root, pdir, paids, vprof, bundle.sign_command, bundle.sign_approval, bundle.now_ns


def make_policy_approval(
    bundle: AuthorityBundle,
    *,
    approval_id: str,
    workspace_id: str,
    policy: S.Policy,
    principal_role: str = "sec-admin",
    ttl_ns: int = 600_000_000_000,
) -> S.ApprovalRecord:
    """Build a signed POLICY_RELAXATION ApprovalRecord using the injected signer."""
    _, actor_id, trust_root, _, _, _, _, sign_approval, now_ns = validate_authority_bundle(bundle)
    aid = _require_nonempty_str(approval_id, "approval_id")
    ws = _require_nonempty_str(workspace_id, "workspace_id")
    role = _require_nonempty_str(principal_role, "principal_role")
    if type(ttl_ns) is not int or ttl_ns <= 0:
        raise MissingAuthority(f"ttl_ns: expected positive exact int, got {ttl_ns!r}")
    pol_dig = S.digest("sclass/policy/v1", policy)
    unsigned = S.ApprovalRecord(
        aid,
        S.ApprovalKind.POLICY_RELAXATION,
        actor_id,
        role,
        ws,
        pol_dig,
        policy.policy_version,
        pol_dig,
        R.UtcInstant(now_ns - 10_000_000_000),
        R.UtcInstant(now_ns + ttl_ns),
        R.SignatureBlock("ed25519", actor_id, trust_root, "c1", b""),
    )
    sig = sign_approval(unsigned)
    if not isinstance(sig, S.SignatureBlock) or not sig.signature:
        raise MissingAuthority("sign_approval returned empty or invalid SignatureBlock")
    return replace(unsigned, signature=sig)


def activate_policy(
    cp: R.SClassControlPlane,
    workspace_id: str,
    bundle: AuthorityBundle,
    policy: S.Policy,
    *,
    command_id: str,
    approval_id: str = "app-pol-init",
    activation_approvals: Optional[Tuple[S.ApprovalRecord, ...]] = None,
    expected_head: Optional[S.Digest] = None,
) -> R.CommandResult:
    """Submit a signed POLICY_ACTIVATED event (with directory & verifier maps) via public submit()."""
    _, actor_id, _, pdir, paids, vprof, sign_command, _, _ = validate_authority_bundle(bundle)
    ws = _require_nonempty_str(workspace_id, "workspace_id")
    cid = _require_nonempty_str(command_id, "command_id")
    if not isinstance(policy, S.Policy):
        raise MissingAuthority(f"policy: expected Policy, got {type(policy).__name__}")
    approvals = (
        (make_policy_approval(bundle, approval_id=approval_id, workspace_id=ws, policy=policy),)
        if activation_approvals is None
        else activation_approvals
    )
    pol_dig = S.digest("sclass/policy/v1", policy)
    payload = R.FrozenMap.from_items(
        (
            ("policy", policy),
            ("policy_digest", pol_dig),
            ("activation_approvals", tuple(approvals)),
            ("verifier_profiles", vprof),
            ("principal_directory", pdir),
            ("principal_authority_ids", paids),
        )
    )
    head = cp.store.head(ws).hash if expected_head is None else expected_head
    unsigned = R.Command(
        command_id=cid,
        workspace_id=ws,
        actor=R.ActorIdentity(actor_id, R.ActorKind.HUMAN, None),
        event_type=R.EventType.POLICY_ACTIVATED,
        aggregate_id=policy.policy_id,
        expected_head=head,
        payload=payload,
        actor_signature=None,
    )
    if actor_id not in bundle.principal_directory:  # type: ignore[operator]
        raise MissingAuthority(f"actor_id {actor_id!r} not in principal_directory")
    sig = sign_command(unsigned)
    if not isinstance(sig, S.SignatureBlock) or not sig.signature:
        raise MissingAuthority("sign_command returned empty or invalid SignatureBlock")
    if sig.key_id != actor_id:
        raise MissingAuthority(f"signer key_id {sig.key_id!r} does not match actor_id {actor_id!r}")
    cmd = replace(unsigned, actor_signature=sig)
    return cp.submit(cmd)


def record_approval(
    cp: R.SClassControlPlane,
    workspace_id: str,
    *,
    command_id: str,
    actor_id: str,
    sign_command: Callable[[R.Command], S.SignatureBlock],
    approval_record: S.ApprovalRecord,
    approval_set: Optional[S.ApprovalSet] = None,
    signature_verification: Optional[S.SignatureVerificationRecord] = None,
    expected_head: Optional[S.Digest] = None,
) -> R.CommandResult:
    """Submit a HUMAN-signed APPROVAL_RECORDED event via public submit()."""
    ws = _require_nonempty_str(workspace_id, "workspace_id")
    cid = _require_nonempty_str(command_id, "command_id")
    aid = _require_nonempty_str(actor_id, "actor_id")
    if not callable(sign_command):
        raise MissingAuthority("sign_command: callable signer is required")
    if not isinstance(approval_record, S.ApprovalRecord):
        raise MissingAuthority(f"approval_record: expected ApprovalRecord, got {type(approval_record).__name__}")
    entries: list[tuple[str, Any]] = [
        ("approval_record", approval_record),
        ("approval_id", approval_record.approval_id),
    ]
    if approval_set is not None:
        entries.append(("approval_set", approval_set))
    if signature_verification is not None:
        entries.append(("signature_verification", signature_verification))
    head = cp.store.head(ws).hash if expected_head is None else expected_head
    unsigned = R.Command(
        command_id=cid,
        workspace_id=ws,
        actor=R.ActorIdentity(aid, R.ActorKind.HUMAN, None),
        event_type=R.EventType.APPROVAL_RECORDED,
        aggregate_id=approval_record.approval_id,
        expected_head=head,
        payload=R.FrozenMap.from_items(tuple(entries)),
        actor_signature=None,
    )
    sig = sign_command(unsigned)
    if not isinstance(sig, S.SignatureBlock) or not sig.signature:
        raise MissingAuthority("sign_command returned empty or invalid SignatureBlock")
    if sig.key_id != aid:
        raise MissingAuthority(f"signer key_id {sig.key_id!r} does not match actor_id {aid!r}")
    return cp.submit(replace(unsigned, actor_signature=sig))
