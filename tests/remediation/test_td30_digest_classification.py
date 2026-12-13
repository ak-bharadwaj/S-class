"""C7 Regression Tests for TD-30 Canonical Digest Classification & Enforcement."""
from __future__ import annotations

import copy
import csv
import pathlib
import re
import sys

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
for _p in (REPO_ROOT, REPO_ROOT / "src", REPO_ROOT / "tools", REPO_ROOT / "tests/block2"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from sclass.product.gate import GateState  # noqa: E402
from sclass.product.registry import evaluate  # noqa: E402
from tests.helpers.qualification_helpers import (  # noqa: E402
    attach_test_adapter_ref,
    test_only_registry_authority,
    use_test_only_qualified_registry,
)
from tools.zero_digest_substitution_scan import (  # noqa: E402
    find_keyname_path_tuples,
    load_all_happy_inputs,
    set_value_by_tuple,
)

SHA256_OR_HEX_RE = re.compile(r"^(?:sha256:)?[0-9a-f]{64}$")
CSV_PATH = REPO_ROOT / "product" / "TD30-DIGEST-CLASSIFICATION.csv"

EXPECTED_32_MUSTS = frozenset({
    "PD-CH10-009", "PD-CH2-026", "PD-CH2-040", "PD-CH2-044", "PD-CH2-046", "PD-CH2-054",
    "PD-CH2-055", "PD-CH2-057", "PD-CH2-060", "PD-CH2-061", "PD-CH2-062", "PD-CH2-063",
    "PD-CH2-064", "PD-CH2-065", "PD-CH3-001", "PD-CH3-010", "PD-CH3-015", "PD-CH3-016",
    "PD-CH3-017", "PD-CH3-018", "PD-CH3-020", "PD-CH4-002", "PD-CH4-005", "PD-CH4-007",
    "PD-CH5-004", "PD-CH5-011", "PD-CH6-007", "PD-CH6-014", "PD-F10-007", "PD-F3-001",
    "PD-F3-002", "PD-F8-004",
})


def test_td30_classification_csv_covers_all_32_musts_and_matches_live_payloads() -> None:
    assert CSV_PATH.is_file()
    with CSV_PATH.open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == 48
    assert {r["must_id"] for r in rows} == EXPECTED_32_MUSTS

    all_happy = load_all_happy_inputs()
    auth = test_only_registry_authority()

    observed_opaque = set()
    for mid, payload in all_happy.items():
        for pt, val in find_keyname_path_tuples(payload):
            pstr = ".".join(map(str, pt))
            if isinstance(val, str) and not SHA256_OR_HEX_RE.fullmatch(val):
                observed_opaque.add((mid, pstr))
            elif isinstance(val, list):
                for idx, el in enumerate(val):
                    if isinstance(el, str) and not SHA256_OR_HEX_RE.fullmatch(el):
                        observed_opaque.add((mid, f"{pstr}[{idx}]"))
            elif isinstance(val, dict):
                for k, el in val.items():
                    if isinstance(el, str) and not SHA256_OR_HEX_RE.fullmatch(el):
                        observed_opaque.add((mid, f"{pstr}.{k}"))

    expected_remaining = {
        (r["must_id"], r["field"])
        for r in rows
        if r["master_text_requires_canonical_digest"] == "N"
    }
    assert observed_opaque == expected_remaining

    canonical_rows = [r for r in rows if r["master_text_requires_canonical_digest"] == "Y"]
    assert {r["must_id"] for r in canonical_rows} == {
        "PD-CH3-001",
        "PD-CH3-016",
        "PD-CH3-020",
        "PD-CH6-007",
    }

    # Verify each canonical-Y (must_id, field) fails closed when mutated back to an opaque token
    path_tuple_lookup = {
        ("PD-CH3-001", "expected_anchor_digests[0]"): ("expected_anchor_digests", 0),
        ("PD-CH3-001", "spec_anchor_digests[0]"): ("spec_anchor_digests", 0),
        ("PD-CH3-016", "anchor_digest"): ("anchor_digest",),
        ("PD-CH3-020", "spec_anchor_digest"): ("spec_anchor_digest",),
        ("PD-CH6-007", "package_metadata.content_digest"): ("package_metadata", "content_digest"),
    }
    with use_test_only_qualified_registry():
        for (mid, field), ptuple in path_tuple_lookup.items():
            base = copy.deepcopy(attach_test_adapter_ref(mid, all_happy[mid], needs_engine=False))
            assert evaluate(mid, base, authority=auth).state == GateState.SATISFIED
            mutated = set_value_by_tuple(base, ptuple, "sha256:opaque_bad")
            out = evaluate(mid, mutated, authority=auth)
            assert out.state == GateState.MISSING, f"{mid}.{field} accepted opaque token"
