"""Shared Qualification Contract Constants (Layer 6 `qualification`).

Defined below `sclass.product` so `sclass.qualification.*` never imports from `sclass.product.*`.
Re-exported by `sclass.product.adapter_qualification_contract` and
`sclass.product.oss_qualification_playbook`.
"""
from __future__ import annotations

from typing import FrozenSet

__all__ = [
    "FROZEN_EVIDENCE_BINDING_FIELDS",
    "FROZEN_ADAPTER_TESTS",
    "ADDITIONAL_PRODUCT_TESTS",
    "DECLARED_ADAPTER_CATEGORIES",
    "EXTENSION_CATEGORIES",
    "OSS_QUALIFICATION_FIELDS",
]

FROZEN_EVIDENCE_BINDING_FIELDS: FrozenSet[str] = frozenset({
    "obligation_id",
    "target_snapshot",
    "verification_step",
    "environment_identity",
    "raw_result_digest",
})

FROZEN_ADAPTER_TESTS: FrozenSet[str] = frozenset({
    "capability_discovery",
    "identity_version_mismatch",
    "malformed_request",
    "malformed_response",
    "timeout",
    "crash",
    "partial_output",
    "duplicate_output",
    "unavailable_dependency",
    "unexpected_protocol_message",
    "resource_exhaustion",
    "security_boundary_failure",
    "recovery",
    "replacement",
})

ADDITIONAL_PRODUCT_TESTS: FrozenSet[str] = frozenset({
    "A1_reference_fixture_conformance",
    "A2_differential_result_detection",
    "A3_stale_evidence_invalidation_after_adapter_change",
})

DECLARED_ADAPTER_CATEGORIES: FrozenSet[str] = frozenset({
    "schema validators",
    "contract testers",
    "type checkers",
    "property-test adapters",
    "mutation adapters",
    "repository-intelligence / symbol resolution",
})

EXTENSION_CATEGORIES: FrozenSet[str] = frozenset({
    "security/supply-chain",
})

OSS_QUALIFICATION_FIELDS: FrozenSet[str] = frozenset({
    "upstream_repository",
    "immutable_ref",
    "license_obligations",
    "dependency_summary",
    "security_review",
    "test_ci_evidence",
    "install_digest",
    "os_runtime_assumptions",
    "consumed_api",
    "adapter_contract_version",
    "replacement_candidate",
    "fallback",
    "known_failure_modes",
    "qualification_status",
    "reviewer_reference",
    "record_digest",
})
