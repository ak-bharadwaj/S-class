"""TEST-ONLY Qualification Registry Helper (NEVER IMPORTED BY src/).

Provides a digest-valid temporary adapter store and explicit adapter_ref
builders for multi-MUST unit/integration tests and detector scripts.
"""
from __future__ import annotations

import contextlib
import json
import pathlib
import tempfile
from typing import Any, Dict, Iterator, Mapping, Optional
from unittest.mock import patch

from sclass.product.adapter_qualification_contract import DECLARED_ADAPTER_CATEGORIES
from sclass.product.registry_table import REGISTRY_TABLE_ROWS
from sclass.qualification import adapter_registry
from sclass.qualification.f10_validation import compute_sha256_json

_NEEDS_ENGINE_BY_MUST: Dict[str, bool] = {
    row["must_id"]: bool(row["needs_engine"]) for row in REGISTRY_TABLE_ROWS
}

_FALLBACK_TEST_CATEGORY = "schema validators"


def build_test_only_fixture_adapters() -> Dict[str, Dict[str, Any]]:
    """Build labelled TEST-ONLY fixture adapter entries for each F10 category + legacy IDs."""
    entries: Dict[str, Dict[str, Any]] = {}
    for idx, cat in enumerate(sorted(DECLARED_ADAPTER_CATEGORIES), 1):
        aid = f"test-only-adapter-{idx}"
        dig = f"{idx:064x}"
        entries[aid] = {
            "adapter_id": aid,
            "adapter_version": "0.0.0-test",
            "adapter_digest": dig,
            "category": cat,
            "status": "QUALIFIED",
            "record_digest": f"{idx + 100:064x}",
            "test_only": True,
            "label": "TEST_ONLY_REGISTRY_FIXTURE",
        }
    for legacy_name in ("pytest-sclass", "junit-sclass", "cargo-test-sclass", "go-test-sclass"):
        entries[legacy_name] = {
            "adapter_id": legacy_name,
            "adapter_version": "0.0.0-test",
            "adapter_digest": "a" * 64,
            "category": "contract testers",
            "status": "QUALIFIED",
            "record_digest": "b" * 64,
            "test_only": True,
            "label": "TEST_ONLY_REGISTRY_FIXTURE",
        }
    return entries


def test_adapter_ref_for(must_id: str) -> Dict[str, str]:
    """Return a valid TEST-ONLY adapter_ref matching build_test_only_fixture_adapters()."""
    raw_cat = adapter_registry._extract_f10_category_for_must(must_id)
    target_cat = raw_cat if raw_cat is not None else _FALLBACK_TEST_CATEGORY
    for entry in build_test_only_fixture_adapters().values():
        if entry["category"] == target_cat:
            return {
                "adapter_id": str(entry["adapter_id"]),
                "adapter_digest": str(entry["adapter_digest"]),
                "category": str(entry["category"]),
            }
    raise RuntimeError(f"No test fixture adapter for category {target_cat!r}")


def attach_test_adapter_ref(
    must_id: str,
    payload: Mapping[str, Any],
    *,
    needs_engine: Optional[bool] = None,
) -> Dict[str, Any]:
    """Attach TEST-ONLY adapter_ref when must_id requires an engine and payload omits adapter_ref."""
    out = dict(payload)
    requires_eng = _NEEDS_ENGINE_BY_MUST.get(must_id, False) if needs_engine is None else bool(needs_engine)
    if requires_eng and "adapter_ref" not in out:
        out["adapter_ref"] = test_adapter_ref_for(must_id)
    return out


@contextlib.contextmanager
def test_only_qualified_registry(
    extra_adapters: Optional[Mapping[str, Mapping[str, Any]]] = None,
) -> Iterator[Dict[str, Any]]:
    """Write a digest-valid temp store and point registry defaults at it via explicit patching."""
    adapters = build_test_only_fixture_adapters()
    if extra_adapters:
        for k, v in extra_adapters.items():
            d = dict(v)
            d.setdefault("test_only", True)
            d.setdefault("label", "TEST_ONLY_REGISTRY_FIXTURE")
            adapters[str(k)] = d

    body = {"schema_version": "1.0", "adapters": adapters}
    reg_digest = compute_sha256_json(body)
    full = {"schema_version": "1.0", "adapters": adapters, "registry_digest": reg_digest}

    orig_extract = adapter_registry._extract_f10_category_for_must

    def _test_category_resolver(mid: str) -> str:
        cat = orig_extract(mid)
        return cat if cat is not None else _FALLBACK_TEST_CATEGORY

    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_store = pathlib.Path(tmp_dir) / "test_only_qualified_adapters.json"
        tmp_store.write_text(json.dumps(full, sort_keys=True, indent=2) + "\n", encoding="utf-8", newline="\n")
        with (
            patch.object(adapter_registry, "DEFAULT_REGISTRY_PATH", tmp_store),
            patch.object(adapter_registry, "_extract_f10_category_for_must", _test_category_resolver),
        ):
            yield {"store_path": tmp_store, "adapters": adapters}


use_test_only_qualified_registry = test_only_qualified_registry
