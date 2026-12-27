"""S-Class Block 6 lifecycle package (producers, phases, T0 orchestrator)."""

from sclass.lifecycle.authority import (
    AuthorityBundle,
    MissingAuthority,
    activate_policy,
    record_approval,
    validate_authority_bundle,
)

__all__ = [
    "AuthorityBundle",
    "MissingAuthority",
    "activate_policy",
    "record_approval",
    "validate_authority_bundle",
]
