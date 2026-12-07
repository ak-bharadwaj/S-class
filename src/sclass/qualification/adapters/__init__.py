"""Real F10 protocol-v1 adapter wrappers for S2 qualification."""
from __future__ import annotations

from sclass.qualification.adapters.jsonschema_adapter_v1 import (
    ADAPTER_CATEGORY,
    ADAPTER_ID,
    compute_jsonschema_adapter_digest,
    get_jsonschema_version,
)
from sclass.qualification.adapters.jsonschema_reference import (
    INDEPENDENT_SECOND_REFERENCE_ID,
    JSONSCHEMA_A1_REFERENCE_FIXTURES,
    evaluate_jsonschema_independent_ref,
)

__all__ = [
    "ADAPTER_CATEGORY",
    "ADAPTER_ID",
    "INDEPENDENT_SECOND_REFERENCE_ID",
    "JSONSCHEMA_A1_REFERENCE_FIXTURES",
    "compute_jsonschema_adapter_digest",
    "evaluate_jsonschema_independent_ref",
    "get_jsonschema_version",
]
