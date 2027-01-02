"""S-Class Knowledge Plane (Block 7, WI-300..302, rank 7 — no sclass.product imports)."""
from sclass.knowledge.decisions import (
    DecisionLogState,
    GENESIS_DECISION_DIGEST,
    append_decision_record,
    default_decision_log_path,
    derive_pack_decision_state,
    load_decision_log,
)
from sclass.knowledge.migration import (
    PHASE_ORDER,
    PackMigrationError,
    compute_migration_projection_digest,
    project_pack_migration,
    project_revocation_invalidation,
)
from sclass.knowledge.pinning import pinnable_digests, pinning_descriptor
from sclass.knowledge.verify import VerifiedPackVerdict, verify_and_resolve_pack
from sclass.knowledge.digest import (
    MAX_ARTIFACT_BYTES,
    MAX_REFERENCE_COUNT,
    compute_manifest_signing_bytes,
    compute_pack_content_digest,
    compute_pack_content_entries,
    compute_pack_evidence_digest,
    compute_pack_evidence_entries,
    compute_pack_transformation_digest,
)
from sclass.knowledge.lint import (
    LintOutcome,
    is_kernel_version_compatible,
    lint_knowledge_pack,
    parse_kernel_version_range,
)
from sclass.knowledge.manifest import LoadedPack, TRUST_TIERS, load_pack_manifest
from sclass.knowledge.projection import project_pack_lifecycle, verify_projection_purity
from sclass.knowledge.provenance import ProvenanceLicenseOutcome, verify_pack_provenance_and_license
from sclass.knowledge.qualification import (
    REQUIRED_16_FIELDS,
    build_pack_qualification_record,
    derive_activation_facts,
)
from sclass.knowledge.resolve import (
    PRECEDENCE_ORDER,
    ResolutionOutcome,
    load_overlay_file,
    resolve_knowledge_packs,
)
from sclass.knowledge.trust import SignatureVerificationOutcome, verify_pack_signature
from sclass.knowledge.work_types import MASTER_WORK_TYPES, is_valid_work_type, normalize_work_type

__all__ = [
    "LoadedPack",
    "LintOutcome",
    "MASTER_WORK_TYPES",
    "MAX_ARTIFACT_BYTES",
    "MAX_REFERENCE_COUNT",
    "PRECEDENCE_ORDER",
    "ProvenanceLicenseOutcome",
    "REQUIRED_16_FIELDS",
    "ResolutionOutcome",
    "SignatureVerificationOutcome",
    "TRUST_TIERS",
    "build_pack_qualification_record",
    "compute_manifest_signing_bytes",
    "compute_pack_content_digest",
    "compute_pack_content_entries",
    "compute_pack_evidence_digest",
    "compute_pack_evidence_entries",
    "compute_pack_transformation_digest",
    "PHASE_ORDER",
    "PackMigrationError",
    "compute_migration_projection_digest",
    "pinnable_digests",
    "pinning_descriptor",
    "project_pack_migration",
    "project_revocation_invalidation",
    "derive_activation_facts",
    "is_kernel_version_compatible",
    "is_valid_work_type",
    "lint_knowledge_pack",
    "load_overlay_file",
    "load_pack_manifest",
    "normalize_work_type",
    "project_pack_lifecycle",
    "parse_kernel_version_range",
    "resolve_knowledge_packs",
    "verify_pack_provenance_and_license",
    "verify_pack_signature",
    "DecisionLogState",
    "GENESIS_DECISION_DIGEST",
    "append_decision_record",
    "default_decision_log_path",
    "derive_pack_decision_state",
    "load_decision_log",
    "VerifiedPackVerdict",
    "verify_and_resolve_pack",
    "verify_projection_purity",
]
