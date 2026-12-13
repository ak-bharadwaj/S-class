"""TEST-ONLY Client Submission Helpers (NEVER IMPORTED BY src/).

TD-3 stays Block 9: production src/ provides no default or fallback signer.
Tests needing a lawful signed OBJECTIVE_CREATED via public SClassControlPlane.submit()
use these explicit TEST-ONLY signing helpers.
"""
from __future__ import annotations

import dataclasses
import uuid

import sclass_semantics_v6_0_1 as S
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from sclass_runtime_v6_0_1 import (
    CommandResult,
    command_signature_message,
    sign_claims,
)

from sclass.client import SClassClient

_TEST_ONLY_CLIENT_SEED = b"SCLASS-TEST-ONLY-CLIENT-SIGN-01!"
assert len(_TEST_ONLY_CLIENT_SEED) == 32
_TEST_ONLY_CLIENT_KEY = Ed25519PrivateKey.from_private_bytes(_TEST_ONLY_CLIENT_SEED)
TEST_CLIENT_KEY_ID = "test-only-client-key"
TEST_CLIENT_TRUST_ROOT = "test-only-client-root"
TEST_CLIENT_PRINCIPAL_ID = "test-human-developer"


def provision_test_client_authority(
    client: SClassClient, workspace_id: str = "default"
) -> tuple[Ed25519PrivateKey, S.ActorIdentity, S.ApprovalRecord]:
    """Register TEST-ONLY key in client.control_plane.keys and mint a signed ApprovalRecord."""
    priv = _TEST_ONLY_CLIENT_KEY
    pub_bytes = priv.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    cp = client.control_plane
    cp.keys.add_root(TEST_CLIENT_TRUST_ROOT)
    cp.keys.register(
        TEST_CLIENT_KEY_ID,
        TEST_CLIENT_TRUST_ROOT,
        pub_bytes,
        1,
        2**62,
    )
    actor = S.ActorIdentity(TEST_CLIENT_PRINCIPAL_ID, S.ActorKind.HUMAN, None)
    apr_unsigned = S.ApprovalRecord(
        approval_id=f"APR-TEST-{uuid.uuid4().hex[:8]}",
        kind=S.ApprovalKind.RELEASE,
        principal_id=TEST_CLIENT_PRINCIPAL_ID,
        principal_role="developer",
        workspace_id=workspace_id,
        target_digest=S.Digest("sha256:" + "a" * 64),
        policy_version="1.0",
        scope_digest=S.Digest("sha256:" + "b" * 64),
        issued_at=S.UtcInstant(1),
        expires_at=S.UtcInstant(2**62),
        signature=S.SignatureBlock("ed25519", TEST_CLIENT_KEY_ID, TEST_CLIENT_TRUST_ROOT, "c1", b"\x00" * 64),
    )
    sig = sign_claims(
        priv,
        TEST_CLIENT_KEY_ID,
        TEST_CLIENT_TRUST_ROOT,
        "sclass/approval-signed-payload/v1",
        tuple(getattr(apr_unsigned, f.name) for f in dataclasses.fields(type(apr_unsigned)) if f.name != "signature"),
    )
    apr = S.replace(apr_unsigned, signature=sig)
    return priv, actor, apr


def submit_signed_test_intent(
    client: SClassClient,
    intent: str,
    workspace_id: str = "default",
) -> CommandResult:
    """Provision TEST-ONLY key and invoke client.compile_and_submit_intent lawfully."""
    priv, actor, apr = provision_test_client_authority(client, workspace_id=workspace_id)
    return client.compile_and_submit_intent(
        intent,
        workspace_id,
        approval_record=apr,
        actor=actor,
        signer=lambda cmd: S.SignatureBlock(
            "ed25519",
            TEST_CLIENT_KEY_ID,
            TEST_CLIENT_TRUST_ROOT,
            "c1",
            priv.sign(command_signature_message(cmd)),
        ),
    )
