"""C1 Hardening Tests for Central Zero-Digest Guard (registry.find_zero_digest_evidence_path & evaluate_phase_aggregate_gate).

Covers:
(a) str subclasses (including __str__-overriding subclasses) caught via isinstance(obj, str).
(b) Mapping keys (top-level, nested, str subclass, bytes/bytearray, tuple) scanned as well as values.
(c) bytes and bytearray equal to 32 zero bytes, 64 ASCII zeros, or 'sha256:' + 64 ASCII zeros.
(d) evaluate_phase_aggregate_gate enforces (a), (b), and (c) via find_zero_digest_evidence_path.
"""
from __future__ import annotations

import copy
from typing import Any, Dict

import pytest

from sclass.product.gate import GateOutput, GateState
from sclass.product.lifecycle_p0a import ELEVEN_DIMENSIONS, STANDARD_PHASES
from sclass.product.registry import (
    evaluate,
    evaluate_phase_aggregate_gate,
    find_zero_digest_evidence_path,
)
from tests.helpers.qualification_helpers import test_only_registry_authority

ZERO_PREFIXED = "sha256:" + "0" * 64
ZERO_BARE = "0" * 64
ZERO_BYTES_32 = b"\x00" * 32
ZERO_BYTES_32_REPR = repr(ZERO_BYTES_32)
ZERO_BYTES_64_REPR = repr(b"0" * 64)
ZERO_BYTES_PREFIXED_REPR = repr(b"sha256:" + b"0" * 64)
ZERO_TUPLE_REPR = repr((ZERO_PREFIXED, "tag"))


class _ZeroStrSubclass(str):
    """Plain str subclass wrapping a digest string."""


class _SpoofedStrSubclass(str):
    """Malicious str subclass overriding __str__ to disguise zero-digest payload."""

    def __str__(self) -> str:
        return "sha256:not_a_zero_digest_according_to_dunder_str"


def _happy_ch2_054() -> Dict[str, Any]:
    return {
        "authoritative_dependency_digest": "sha256:" + "a" * 64,
        "downstream_invalidated": True,
        "recomputation_key": {"dependency_digest": "sha256:" + "a" * 64},
        "digest_binding": "sha256:" + "b" * 64,
    }


def _happy_p0a_payload() -> Dict[str, Any]:
    return {
        "PD-CH2-001": {"work_type": "FEATURE", "phase_sequence": list(STANDARD_PHASES)},
        "PD-CH2-002": {
            "phase": "P0",
            "defined_dimensions": list(ELEVEN_DIMENSIONS),
            "missing_dimension": False,
        },
        "PD-CH2-003": {"earlier_phase_status": {"P0": "VALID"}},
        "PD-CH2-005": {
            "skipped_phases": ["P2"],
            "applicability_declarations": {
                "P2": {"evaluator_checkable": True, "skip_reason": "SPIKE_RESEARCH_NO_FORMAL_SPEC"}
            },
        },
        "PD-CH2-006": {
            "defect_found_in": "P6",
            "earliest_affected_phase": "P2",
            "routed_phase": "P2",
        },
        "PD-CH2-055": {
            "authoritative_dependency_digest": "sha256:" + "a" * 64,
            "recomputation_key": {"dependency_digest": "sha256:" + "a" * 64},
            "downstream_invalidated": True,
        },
    }


# ---------------------------------------------------------------------------
# (a) str subclasses
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "variant",
    [
        _ZeroStrSubclass(ZERO_BARE),
        _ZeroStrSubclass(ZERO_PREFIXED),
        _SpoofedStrSubclass(ZERO_BARE),
        _SpoofedStrSubclass(ZERO_PREFIXED),
    ],
)
def test_c1a_str_subclass_rejected_by_guard_and_evaluate(variant: str) -> None:
    assert find_zero_digest_evidence_path({"digest_binding": variant}) == "digest_binding"

    auth = test_only_registry_authority()
    ev = _happy_ch2_054()
    ev["digest_binding"] = variant
    out = evaluate("PD-CH2-054", ev, authority=auth)
    assert out.state is GateState.MISSING
    assert out.must_id == "PD-CH2-054"
    assert out.detail == "ZERO_DIGEST_EVIDENCE:digest_binding"


def test_c1a_non_zero_str_subclass_allowed() -> None:
    nz = _ZeroStrSubclass("sha256:" + "1" * 64)
    assert find_zero_digest_evidence_path({"digest_binding": nz}) is None


# ---------------------------------------------------------------------------
# (b) Mapping keys scanned as well as values
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "bad_key,expected_key_label",
    [
        (ZERO_BARE, f"{ZERO_BARE}#key"),
        (ZERO_PREFIXED, f"{ZERO_PREFIXED}#key"),
        (_ZeroStrSubclass(ZERO_PREFIXED), f"{ZERO_PREFIXED}#key"),
        (_SpoofedStrSubclass(ZERO_BARE), f"{ZERO_BARE}#key"),
        (ZERO_BYTES_32, f"{ZERO_BYTES_32_REPR}#key"),
        (b"0" * 64, f"{ZERO_BYTES_64_REPR}#key"),
        (b"sha256:" + b"0" * 64, f"{ZERO_BYTES_PREFIXED_REPR}#key"),
        ((ZERO_PREFIXED, "tag"), f"{ZERO_TUPLE_REPR}#key[0]"),
    ],
)
def test_c1b_mapping_keys_rejected_by_guard_and_evaluate(
    bad_key: Any,
    expected_key_label: str,
) -> None:
    assert find_zero_digest_evidence_path({bad_key: "ok"}) == expected_key_label
    assert (
        find_zero_digest_evidence_path({"digest_binding": {bad_key: "ok"}})
        == f"digest_binding.{expected_key_label}"
    )

    auth = test_only_registry_authority()
    ev = _happy_ch2_054()
    ev["digest_binding"] = {bad_key: "ok"}
    out = evaluate("PD-CH2-054", ev, authority=auth)
    assert out.state is GateState.MISSING
    assert out.must_id == "PD-CH2-054"
    assert out.detail == f"ZERO_DIGEST_EVIDENCE:digest_binding.{expected_key_label}"


def test_c1b_top_level_str_subclass_key_and_exemption_on_key() -> None:
    auth = test_only_registry_authority()
    ev = _happy_ch2_054()
    k = _SpoofedStrSubclass(ZERO_PREFIXED)
    ev[k] = "extra"
    out = evaluate("PD-CH2-054", ev, authority=auth)
    assert out.state is GateState.MISSING
    assert out.detail == f"ZERO_DIGEST_EVIDENCE:{ZERO_PREFIXED}#key"

    # Key exemption respected cleanly
    assert (
        find_zero_digest_evidence_path(
            {ZERO_BARE: "ok"},
            must_id="PD-CH2-054",
            exemptions=frozenset({("PD-CH2-054", f"{ZERO_BARE}#key")}),
        )
        is None
    )


# ---------------------------------------------------------------------------
# (c) bytes / bytearray forms
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "zero_bytes",
    [
        b"\x00" * 32,
        bytearray(32),
        b"0" * 64,
        bytearray(b"0" * 64),
        b"sha256:" + b"0" * 64,
        bytearray(b"sha256:" + b"0" * 64),
        b"SHA256:" + b"0" * 64,
    ],
)
def test_c1c_bytes_and_bytearray_zero_digests_rejected(zero_bytes: bytes | bytearray) -> None:
    assert find_zero_digest_evidence_path({"digest_binding": zero_bytes}) == "digest_binding"

    auth = test_only_registry_authority()
    ev = _happy_ch2_054()
    ev["digest_binding"] = zero_bytes
    out = evaluate("PD-CH2-054", ev, authority=auth)
    assert out.state is GateState.MISSING
    assert out.must_id == "PD-CH2-054"
    assert out.detail == "ZERO_DIGEST_EVIDENCE:digest_binding"


def test_c1c_non_zero_bytes_not_flagged() -> None:
    for ok_bytes in (
        b"\x00" * 31,
        b"\x00" * 33,
        b"\x00" * 31 + b"\x01",
        b"0" * 63 + b"1",
        b"sha256:" + b"0" * 63 + b"1",
        b"\xff" * 32,
        bytearray(b"1" * 64),
    ):
        assert find_zero_digest_evidence_path({"digest_binding": ok_bytes}) is None


# ---------------------------------------------------------------------------
# (d) evaluate_phase_aggregate_gate covers (a), (b), and (c)
# ---------------------------------------------------------------------------


def test_c1d_phase_aggregate_gate_positive_and_all_c1_variants() -> None:
    auth = test_only_registry_authority()
    base = _happy_p0a_payload()

    ok_res = evaluate_phase_aggregate_gate("P0A", copy.deepcopy(base), authority=auth)
    assert isinstance(ok_res, dict)
    assert len(ok_res) == 6
    assert all(isinstance(v, GateOutput) and v.state is GateState.SATISFIED for v in ok_res.values())

    # (a) str subclass inside aggregate payload
    p_sub = copy.deepcopy(base)
    p_sub["PD-CH2-055"]["note"] = _SpoofedStrSubclass(ZERO_PREFIXED)
    out_sub = evaluate_phase_aggregate_gate("P0A", p_sub, authority=auth)
    assert isinstance(out_sub, GateOutput)
    assert out_sub.state is GateState.MISSING
    assert out_sub.must_id == "P0A"
    assert out_sub.detail == "ZERO_DIGEST_EVIDENCE:PD-CH2-055.note"

    # (b) mapping key (top-level & nested bytes key) inside aggregate payload
    p_key = copy.deepcopy(base)
    p_key[ZERO_BARE] = "extra"
    out_key = evaluate_phase_aggregate_gate("P0A", p_key, authority=auth)
    assert isinstance(out_key, GateOutput)
    assert out_key.state is GateState.MISSING
    assert out_key.must_id == "P0A"
    assert out_key.detail == f"ZERO_DIGEST_EVIDENCE:{ZERO_BARE}#key"

    p_bkey = copy.deepcopy(base)
    p_bkey["PD-CH2-055"]["meta"] = {ZERO_BYTES_32: "v"}
    out_bkey = evaluate_phase_aggregate_gate("P0A", p_bkey, authority=auth)
    assert isinstance(out_bkey, GateOutput)
    assert out_bkey.state is GateState.MISSING
    assert out_bkey.must_id == "P0A"
    assert out_bkey.detail == f"ZERO_DIGEST_EVIDENCE:PD-CH2-055.meta.{ZERO_BYTES_32_REPR}#key"

    # (c) bytes and bytearray values inside aggregate payload
    for variant in (
        b"\x00" * 32,
        bytearray(32),
        b"0" * 64,
        bytearray(b"0" * 64),
        b"sha256:" + b"0" * 64,
        bytearray(b"sha256:" + b"0" * 64),
    ):
        p_bytes = copy.deepcopy(base)
        p_bytes["PD-CH2-055"]["raw_digest"] = variant
        out_bytes = evaluate_phase_aggregate_gate("P0A", p_bytes, authority=auth)
        assert isinstance(out_bytes, GateOutput)
        assert out_bytes.state is GateState.MISSING
        assert out_bytes.must_id == "P0A"
        assert out_bytes.detail == "ZERO_DIGEST_EVIDENCE:PD-CH2-055.raw_digest"
