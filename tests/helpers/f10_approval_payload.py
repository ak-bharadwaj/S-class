"""Test-only ApprovalSet/ApprovalRecord payload helper (relocated from src/ for DEBT-31)."""
from __future__ import annotations

import hashlib
from typing import Any, Dict, Optional

from sclass_semantics_v6_0_1 import ApprovalKind


def build_approval_context_payload(
    *,
    requester_principal_id: str,
    approver_principal_id: str,
    approver_role: str = "security-reviewer",
    adapter_digest: str,
    approval_id: str = "APR-S2-1",
    set_id: str = "ASET-S2-1",
    workspace_id: str = "ws-s2",
    policy_version: str = "1.0",
    target_digest: Optional[str] = None,
    scope_digest: Optional[str] = None,
    issued_epoch_ns: int = 1_700_000_000_000_000_000,
    expires_epoch_ns: int = 1_900_000_000_000_000_000,
    at_epoch_ns: int = 1_750_000_000_000_000_000,
) -> Dict[str, Any]:
    """Construct canonical ApprovalSet + verification context for non-agent adapter registration."""
    t_dig = target_digest or (adapter_digest if adapter_digest.startswith("sha256:") else f"sha256:{'a'*64}")
    s_dig = scope_digest or f"sha256:{hashlib.sha256(b'adapter-registration').hexdigest()}"
    approval_set = {
        "set_id": set_id,
        "kind": ApprovalKind.RELEASE.value,
        "workspace_id": workspace_id,
        "target_digest": t_dig,
        "policy_version": policy_version,
        "scope_digest": s_dig,
        "required_principals": 1,
        "requester_principal_id": requester_principal_id,
        "approvals": [
            {
                "approval_id": approval_id,
                "kind": ApprovalKind.RELEASE.value,
                "principal_id": approver_principal_id,
                "principal_role": approver_role,
                "workspace_id": workspace_id,
                "target_digest": t_dig,
                "policy_version": policy_version,
                "scope_digest": s_dig,
                "issued_at_ns": issued_epoch_ns,
                "expires_at_ns": expires_epoch_ns,
                "signature": {
                    "algorithm": "ed25519",
                    "key_id": f"key-{approver_principal_id}",
                    "trust_root": "sclass-root",
                    "canonicalization_version": "c1",
                    "signature_hex": "ab" * 64,
                },
            }
        ],
    }
    approval_context = {
        "valid_signature_ids": [approval_id],
        "principal_directory": {approver_principal_id: approver_role},
        "at_epoch_ns": at_epoch_ns,
        "required_principals": 1,
    }
    return {"approval_set": approval_set, "approval_context": approval_context}
