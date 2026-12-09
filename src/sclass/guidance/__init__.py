"""S-Class Guidance Plane (S3) package: provenance, StepPack compiler, developer actions, and producers."""
from __future__ import annotations

from sclass.guidance.developer_actions import (
    CONSEQUENTIAL_ACTION_KINDS,
    IDE_FALLBACK_MATRIX_SPEC,
    DeveloperActionOutcome,
    DeveloperActionService,
    IDEFallbackMatrix,
    IDEFallbackResolution,
    IDEHostCapabilityDeclaration,
    NotificationProjector,
    PrincipalDirectory,
    PrincipalRecord,
)
from sclass.guidance.producers import BLOCK5_MUST_IDS, BLOCK5_MUST_PRODUCERS, Block5ProducerBinding
from sclass.guidance.provenance import (
    StateBindingProvenance,
    is_nonzero_canonical_digest,
    load_state_binding_provenance,
    resolve_state_binding_provenance,
)
from sclass.guidance.steppack import (
    CompiledStepPackResult,
    GuidanceResource,
    GuidanceResourceRegistry,
    QuestionBatchTracker,
    compile_canonical_step_pack,
    compile_step_pack_for_mcp,
    evaluate_clarification_authorized_outcome_from_state,
    evaluate_clarification_scope_from_state,
    evaluate_work_type_projection_from_state,
    project_proportional_ceremony,
    resume_canonical_step_pack,
)
from sclass.guidance.zero_digest_guard import (
    ZERO_DIGEST_ALLOWLIST,
    ZeroDigestFinding,
    scan_zero_digests,
    verify_zero_digest_guard,
)

__all__ = [
    "StateBindingProvenance",
    "ZERO_DIGEST_ALLOWLIST",
    "ZeroDigestFinding",
    "is_nonzero_canonical_digest",
    "load_state_binding_provenance",
    "resolve_state_binding_provenance",
    "scan_zero_digests",
    "verify_zero_digest_guard",
]
