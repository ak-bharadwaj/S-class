# ==============================================================================
# TEST-ONLY HELPER — NOT FOR PRODUCTION USE (L11)
# Ephemeral Ed25519 key generation is strictly confined to this test helper.
# Shipped code under src/ takes signing material strictly by injection.
# ==============================================================================
"""Ephemeral Ed25519 authority & signing bundle helpers for Block 6 tests."""
from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Dict, Mapping, Optional, Tuple

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

import sclass_runtime_v6_0_1 as R
import sclass_semantics_v6_0_1 as S
from sclass.lifecycle.authority import AuthorityBundle


@dataclass
class EphemeralKeyRing:
    """In-memory ephemeral test keys for Block 6 real-path tests."""

    trust_root: str
    human_id: str
    human_priv: Ed25519PrivateKey
    verifier_id: str
    verifier_priv: Ed25519PrivateKey
    assessor_id: str
    assessor_priv: Ed25519PrivateKey
    worker_id: str
    worker_priv: Ed25519PrivateKey
    extra_privs: Dict[str, Ed25519PrivateKey]
    now_ns: int

    def register_on(self, cp: R.SClassControlPlane, *, expired_ids: Tuple[str, ...] = ()) -> None:
        cp.keys.add_root(self.trust_root)
        all_keys = {
            self.human_id: self.human_priv,
            self.verifier_id: self.verifier_priv,
            self.assessor_id: self.assessor_priv,
            self.worker_id: self.worker_priv,
            **self.extra_privs,
        }
        for key_id, priv in all_keys.items():
            pub = priv.public_key().public_bytes_raw()
            not_after = self.now_ns - 1 if key_id in expired_ids else 2**63 - 1
            cp.keys.register(key_id, self.trust_root, pub, 0, not_after)

    def sign_command_with(self, priv: Ed25519PrivateKey, key_id: str, cmd: R.Command) -> R.SignatureBlock:
        sig = priv.sign(R.command_signature_message(cmd))
        return R.SignatureBlock("ed25519", key_id, self.trust_root, "c1", sig)

    def sign_approval_with(self, priv: Ed25519PrivateKey, key_id: str, rec: S.ApprovalRecord) -> S.SignatureBlock:
        sig = priv.sign(S.signature_preimage("sclass/approval-signed-payload/v1", S._object_without_signature(rec)))
        return S.SignatureBlock("ed25519", key_id, self.trust_root, "c1", sig)

    def make_bundle(
        self,
        *,
        trusted_keys_path: str = "tests-ephemeral-keys",
        principal_directory: Optional[Mapping[str, str]] = None,
        principal_authority_ids: Optional[Mapping[str, str]] = None,
        verifier_profiles: Optional[Mapping[str, S.IndependenceProfile]] = None,
    ) -> AuthorityBundle:
        ind = S.IndependenceProfile(
            S.IndependenceLevel.NONE,
            S.IndependenceLevel.NONE,
            S.IndependenceLevel.NONE,
            S.IndependenceLevel.NONE,
            S.IndependenceLevel.NONE,
        )
        pdir = dict(principal_directory) if principal_directory is not None else {
            self.human_id: "human",
            self.verifier_id: "verifier",
            self.assessor_id: "assessor",
        }
        paids = dict(principal_authority_ids) if principal_authority_ids is not None else {
            self.human_id: "auth-human",
            self.verifier_id: "auth-verifier",
            self.assessor_id: "auth-assessor",
        }
        vprof = dict(verifier_profiles) if verifier_profiles is not None else {
            self.verifier_id: ind,
        }
        return AuthorityBundle(
            trusted_keys_path=trusted_keys_path,
            actor_id=self.human_id,
            trust_root=self.trust_root,
            pinned_keys=(),
            principal_directory=pdir,
            principal_authority_ids=paids,
            verifier_profiles=vprof,
            sign_command=lambda cmd: self.sign_command_with(self.human_priv, self.human_id, cmd),
            sign_approval=lambda rec: self.sign_approval_with(self.human_priv, self.human_id, rec),
            now_ns=self.now_ns,
        )


def make_ephemeral_keyring(*, extra_ids: Tuple[str, ...] = (), now_ns: Optional[int] = None) -> EphemeralKeyRing:
    return EphemeralKeyRing(
        trust_root="root",
        human_id="human-1",
        human_priv=Ed25519PrivateKey.generate(),
        verifier_id="verifier-1",
        verifier_priv=Ed25519PrivateKey.generate(),
        assessor_id="assessor-1",
        assessor_priv=Ed25519PrivateKey.generate(),
        worker_id="worker-1",
        worker_priv=Ed25519PrivateKey.generate(),
        extra_privs={eid: Ed25519PrivateKey.generate() for eid in extra_ids},
        now_ns=time.time_ns() if now_ns is None else now_ns,
    )
