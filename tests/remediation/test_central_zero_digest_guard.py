"""N3 Regression Suite for N1 Central Zero-Digest Guard in registry.evaluate.

Verifies:
(a) All 35 CL-listed cases (29 zero-digest cases rejected with ZERO_DIGEST_EVIDENCE:<path>,
    plus 6 empty/None inert-key cases verified in the inert key audit while zero-digest on
    those exact paths is rejected centrally).
(b) Positive control for all 23 unique MUSTs (unchanged happy inputs yield SATISFIED).
(d) Structural edge cases: nested depth 5, list-of-dict, tuple, bare-64, uppercase zero,
    near-zero accepted, and ZERO-DIGEST-EXEMPTIONS.csv handling (0 committed rows).
"""
from __future__ import annotations

import copy
import csv
import pathlib
import sys
from typing import Any, Dict, Tuple

import pytest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
for _p in (REPO_ROOT, REPO_ROOT / "src", REPO_ROOT / "tools", REPO_ROOT / "tests/block2"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from omission_matrix import load_all_happy_inputs, run_omission_matrix  # noqa: E402
from sclass.product.gate import GateState  # noqa: E402
from sclass.product.registry import (  # noqa: E402
    evaluate,
    find_zero_digest_evidence_path,
)
from sclass.product.registry_table import REGISTRY_TABLE_ROWS  # noqa: E402
from tests.helpers.qualification_helpers import (  # noqa: E402
    attach_test_adapter_ref,
    test_only_registry_authority,
    use_test_only_qualified_registry,
)
from tools.zero_digest_substitution_scan import set_value_by_tuple, zero_like_value  # noqa: E402

ZERO_PREFIXED = "sha256:" + "0" * 64
ZERO_BARE = "0" * 64
ROWS_BY_ID = {r["must_id"]: r for r in REGISTRY_TABLE_ROWS}

# Exact 29 zero-digest cases from CL reference scan on b3becc64
CL_ZERO_CASES: Tuple[Tuple[str, Tuple[Any, ...], str], ...] = (
    ("PD-CH10-009", ("audit_export", "digests"), "audit_export.digests"),
    ("PD-CH2-026", ("adr_sources", 0, "digest"), "adr_sources[0].digest"),
    ("PD-CH2-040", ("kernel_receipt_digest",), "kernel_receipt_digest"),
    ("PD-CH2-054", ("digest_binding",), "digest_binding"),
    ("PD-CH2-057", ("pinned_skill_digests",), "pinned_skill_digests[0]"),
    ("PD-CH2-060", ("flow_definition_digest",), "flow_definition_digest"),
    ("PD-CH2-061", ("entry_predicate_digest",), "entry_predicate_digest"),
    ("PD-CH2-061", ("gate_output_digests",), "gate_output_digests[0]"),
    ("PD-CH2-061", ("rollback_condition_digest",), "rollback_condition_digest"),
    ("PD-CH2-062", ("fit_evidence_digest",), "fit_evidence_digest"),
    ("PD-CH2-062", ("qualification_record_digest",), "qualification_record_digest"),
    ("PD-CH2-063", ("open_blockers_digest",), "open_blockers_digest"),
    ("PD-CH2-064", ("dependency_set_digest",), "dependency_set_digest"),
    ("PD-CH2-065", ("payload", "bound_input_digests"), "payload.bound_input_digests[0]"),
    ("PD-CH3-010", ("baseline_digest",), "baseline_digest"),
    ("PD-CH3-015", ("source_digest",), "source_digest"),
    ("PD-CH3-016", ("anchor_digest",), "anchor_digest"),
    ("PD-CH3-017", ("policy_digest",), "policy_digest"),
    ("PD-CH3-018", ("authorized_outcome_digest",), "authorized_outcome_digest"),
    ("PD-CH3-020", ("affected_evidence_digests",), "affected_evidence_digests[0]"),
    ("PD-CH3-020", ("spec_anchor_digest",), "spec_anchor_digest"),
    ("PD-CH4-002", ("raw_result_digest",), "raw_result_digest"),
    ("PD-CH4-007", ("pinned_guidance_digests",), "pinned_guidance_digests[0]"),
    ("PD-CH4-007", ("step_pack_digest",), "step_pack_digest"),
    ("PD-CH5-004", ("corpus_digest",), "corpus_digest"),
    ("PD-CH5-011", ("payload", "corpus_digest"), "payload.corpus_digest"),
    ("PD-CH6-007", ("package_metadata", "content_digest"), "package_metadata.content_digest"),
    ("PD-CH6-014", ("record", "install_digest"), "record.install_digest"),
    ("PD-CH6-014", ("record", "record_digest"), "record.record_digest"),
)

# Exact 6 "" / None cases from CL reference scan on b3becc64 (all inert)
CL_EMPTY_NONE_INERT_CASES: Tuple[Tuple[str, Tuple[Any, ...], Any], ...] = (
    ("PD-CH2-054", ("digest_binding",), ""),
    ("PD-CH2-054", ("digest_binding",), None),
    ("PD-CH2-060", ("flow_definition_digest",), ""),
    ("PD-CH2-060", ("flow_definition_digest",), None),
    ("PD-CH2-063", ("open_blockers_digest",), ""),
    ("PD-CH2-063", ("open_blockers_digest",), None),
)

CL_UNIQUE_MUSTS: Tuple[str, ...] = tuple(dict.fromkeys(mid for mid, _, _ in CL_ZERO_CASES))


def _happy_for(must_id: str) -> Dict[str, Any]:
    raw = load_all_happy_inputs()[must_id]
    needs_eng = bool(ROWS_BY_ID.get(must_id, {}).get("needs_engine"))
    return copy.deepcopy(attach_test_adapter_ref(must_id, raw, needs_engine=needs_eng))


def _get_by_tuple(obj: Any, path_tuple: Tuple[Any, ...]) -> Any:
    cur = obj
    for part in path_tuple:
        cur = cur[part]
    return cur


@pytest.mark.parametrize(
    "must_id,path_tuple,expected_detail_path",
    CL_ZERO_CASES,
    ids=[f"{m}:{'/'.join(map(str, p))}" for m, p, _ in CL_ZERO_CASES],
)
def test_n3a_all_29_cl_zero_cases_rejected_by_central_guard(
    must_id: str,
    path_tuple: Tuple[Any, ...],
    expected_detail_path: str,
) -> None:
    auth = test_only_registry_authority()
    base = _happy_for(must_id)
    orig_val = _get_by_tuple(base, path_tuple)
    mut = set_value_by_tuple(base, path_tuple, zero_like_value(orig_val))
    with use_test_only_qualified_registry():
        out = evaluate(must_id, mut, authority=auth)
    assert out.state is GateState.MISSING
    assert out.detail == f"ZERO_DIGEST_EVIDENCE:{expected_detail_path}"


@pytest.mark.parametrize(
    "must_id,path_tuple,variant",
    CL_EMPTY_NONE_INERT_CASES,
    ids=[f"{m}:{p[0]}:{'empty' if v == '' else 'none'}" for m, p, v in CL_EMPTY_NONE_INERT_CASES],
)
def test_n3a_cl_empty_none_cases_are_inert_while_zero_rejected(
    must_id: str,
    path_tuple: Tuple[Any, ...],
    variant: Any,
) -> None:
    _, _, _, _, _, inert_rows = run_omission_matrix()
    inert_set = {(m, k) for m, k, _ in inert_rows}
    assert (must_id, str(path_tuple[0])) in inert_set

    auth = test_only_registry_authority()
    base = _happy_for(must_id)
    with use_test_only_qualified_registry():
        out_en = evaluate(must_id, set_value_by_tuple(base, path_tuple, variant), authority=auth)
        assert out_en.state is GateState.SATISFIED
        out_z = evaluate(must_id, set_value_by_tuple(base, path_tuple, ZERO_PREFIXED), authority=auth)
        assert out_z.state is GateState.MISSING
        assert out_z.detail == f"ZERO_DIGEST_EVIDENCE:{path_tuple[0]}"


@pytest.mark.parametrize("must_id", CL_UNIQUE_MUSTS, ids=CL_UNIQUE_MUSTS)
def test_n3b_positive_control_for_each_cl_must(must_id: str) -> None:
    auth = test_only_registry_authority()
    base = _happy_for(must_id)
    with use_test_only_qualified_registry():
        out = evaluate(must_id, base, authority=auth)
    assert out.state is GateState.SATISFIED, f"Positive control failed for {must_id}: {out.detail}"


def test_n3d_nested_depth5_tuple_list_of_dict_bare_uppercase_and_near_zero() -> None:
    auth = test_only_registry_authority()

    # Nested depth-5 dict inside PD-CH2-054 contextual metadata
    b_ch2_054 = _happy_for("PD-CH2-054")
    b_ch2_054["digest_binding"] = {"d1": {"d2": {"d3": {"d4": {"d5": ZERO_PREFIXED}}}}}
    out_d5 = evaluate("PD-CH2-054", b_ch2_054, authority=auth)
    assert out_d5.state is GateState.MISSING
    assert out_d5.detail == "ZERO_DIGEST_EVIDENCE:digest_binding.d1.d2.d3.d4.d5"

    # List-of-dict item (PD-CH2-026 adr_sources[0].digest)
    b_ch2_026 = _happy_for("PD-CH2-026")
    b_ch2_026["adr_sources"][0]["digest"] = ZERO_BARE
    out_lod = evaluate("PD-CH2-026", b_ch2_026, authority=auth)
    assert out_lod.state is GateState.MISSING
    assert out_lod.detail == "ZERO_DIGEST_EVIDENCE:adr_sources[0].digest"

    # Tuple containing zero digest at index 1
    b_ch4_007 = _happy_for("PD-CH4-007")
    b_ch4_007["pinned_guidance_digests"] = ("sha256:g1", ZERO_PREFIXED)
    out_tup = evaluate("PD-CH4-007", b_ch4_007, authority=auth)
    assert out_tup.state is GateState.MISSING
    assert out_tup.detail == "ZERO_DIGEST_EVIDENCE:pinned_guidance_digests[1]"

    # Bare-64 and uppercase zero variants rejected cleanly
    for z_var in (ZERO_BARE, ZERO_PREFIXED.upper(), f"SHA256:{ZERO_BARE}"):
        b_ch2_040 = _happy_for("PD-CH2-040")
        b_ch2_040["kernel_receipt_digest"] = z_var
        out_z = evaluate("PD-CH2-040", b_ch2_040, authority=auth)
        assert out_z.state is GateState.MISSING
        assert out_z.detail == "ZERO_DIGEST_EVIDENCE:kernel_receipt_digest"

    # Near-zero ("0"*63 + "1") is NOT a zero digest and passes central guard
    for nz_var in ("0" * 63 + "1", "sha256:" + "0" * 63 + "1"):
        b_nz = _happy_for("PD-CH2-040")
        b_nz["kernel_receipt_digest"] = nz_var
        out_nz = evaluate("PD-CH2-040", b_nz, authority=auth)
        assert out_nz.state is GateState.SATISFIED


def test_n3d_zero_digest_exemptions_csv_empty_and_helper_respects_exemption() -> None:
    exemptions_csv = REPO_ROOT / "product" / "ZERO-DIGEST-EXEMPTIONS.csv"
    with exemptions_csv.open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    assert rows == [], f"Expected 0 committed zero-digest exemptions, found {rows}"

    payload = {"digest_binding": ZERO_PREFIXED}
    assert find_zero_digest_evidence_path(payload, must_id="PD-CH2-054") == "digest_binding"
    assert (
        find_zero_digest_evidence_path(
            payload,
            must_id="PD-CH2-054",
            exemptions=frozenset({("PD-CH2-054", "digest_binding")}),
        )
        is None
    )
