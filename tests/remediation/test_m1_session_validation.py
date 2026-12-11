"""M1 (F2-01) Regression & Branch-Killer Suite for PD-CH7-012 & wire_producers.

Covers every branch in `evaluate_pd_ch7_012_session_identity_bindings` and
`evaluate_wire_session_bindings_must`:
- zero-digest rejection on target_snapshot, pinned_skill_digests, pinned_pack_digests
- one-good-one-zero element rejection
- wrong types (int, bytes, None, nested list, str/dict instead of collection)
- uppercase hex, 63-hex, bare 64-hex in pinned digest collections
- empty / whitespace-only strings and empty collections
- valid canonical bindings accepted (both non-digest snapshot id and canonical sha256 digest)
"""
from __future__ import annotations

from typing import Any, Dict

import pytest

from sclass.guidance.wire_producers import evaluate_wire_session_bindings_must
from sclass.product.gate import GateState
from sclass.product.registry import evaluate
from tests.helpers.qualification_helpers import test_only_registry_authority

_GOOD_DIG_1 = "sha256:" + "1" * 64
_GOOD_DIG_2 = "sha256:" + "2" * 64
_ZERO_DIG = "sha256:" + "0" * 64
_ZERO_HEX = "0" * 64


def _valid_bindings() -> Dict[str, Any]:
    return {
        "task_id": "TASK-M1-001",
        "target_snapshot": "snap-valid-001",
        "canonical_revision": "1@wg-1",
        "pinned_skill_digests": [_GOOD_DIG_1],
        "pinned_pack_digests": [_GOOD_DIG_2],
    }


def _eval_both(bindings: Any, *, transport_claims: bool = False):
    auth = test_only_registry_authority()
    out_eval = evaluate(
        "PD-CH7-012",
        {
            "session_bindings": bindings,
            "transport_claims_canonical_authority": transport_claims,
        },
        authority=auth,
    )
    out_prod = evaluate_wire_session_bindings_must(
        session_bindings=bindings,
        transport_claims_canonical_authority=transport_claims,
        registry_authority=auth,
    )
    return out_eval, out_prod


@pytest.mark.parametrize(
    "snapshot_val",
    ["snap-valid-001", "sha256:" + "a" * 64, "1" * 64],
    ids=["snapshot-id", "canonical-digest", "bare-64hex-snapshot"],
)
def test_m1_valid_session_binding_satisfied(snapshot_val: str) -> None:
    b = _valid_bindings()
    b["target_snapshot"] = snapshot_val
    out_eval, out_prod = _eval_both(b)
    assert out_eval.state is GateState.SATISFIED
    assert out_prod.state is GateState.SATISFIED


@pytest.mark.parametrize(
    "bad_bindings,expected_substr",
    [
        (["not-a-mapping"], "must be a Mapping"),
        (123, "must be a Mapping"),
    ],
    ids=["list-not-mapping", "int-not-mapping"],
)
def test_m1_non_mapping_session_bindings_rejected(bad_bindings: Any, expected_substr: str) -> None:
    out_eval, out_prod = _eval_both(bad_bindings)
    assert out_eval.state is GateState.MISSING
    assert expected_substr in (out_eval.detail or "")
    assert out_prod.state is GateState.MISSING
    assert expected_substr in (out_prod.detail or "")


@pytest.mark.parametrize("field", ["task_id", "target_snapshot", "canonical_revision"])
@pytest.mark.parametrize(
    "bad_val",
    [None, "", "   ", 123, b"bytes-val", ["nested"]],
    ids=["none", "empty", "whitespace", "int", "bytes", "nested-list"],
)
def test_m1_string_fields_reject_wrong_types_and_empty(field: str, bad_val: Any) -> None:
    b = _valid_bindings()
    b[field] = bad_val
    out_eval, out_prod = _eval_both(b)
    assert out_eval.state is GateState.MISSING
    assert field in (out_eval.detail or "")
    assert out_prod.state is GateState.MISSING
    assert field in (out_prod.detail or "")


@pytest.mark.parametrize(
    "bad_snapshot",
    [
        _ZERO_DIG,
        _ZERO_HEX,
        "sha256:" + "0" * 63,
        "sha256:" + "1" * 63,
        "sha256:" + "A" * 64,
        "A" * 64,
        f" sha256:{'a' * 64}",
    ],
    ids=["zero-prefixed", "zero-bare", "short-63zero", "short-63hex", "upper-prefixed", "upper-bare", "leading-space"],
)
def test_m1_target_snapshot_rejects_zero_and_malformed_digests(bad_snapshot: str) -> None:
    b = _valid_bindings()
    b["target_snapshot"] = bad_snapshot
    out_eval, out_prod = _eval_both(b)
    assert out_eval.state is GateState.MISSING
    assert "target_snapshot" in (out_eval.detail or "")
    assert out_prod.state is GateState.MISSING
    assert "target_snapshot" in (out_prod.detail or "")


@pytest.mark.parametrize("field", ["pinned_skill_digests", "pinned_pack_digests"])
@pytest.mark.parametrize(
    "bad_collection",
    [None, [], (), set(), _GOOD_DIG_1, {_GOOD_DIG_1: 1}, 0, b"dig", ""],
    ids=["none", "empty-list", "empty-tuple", "empty-set", "bare-str-not-collection", "dict", "int", "bytes", "empty-str"],
)
def test_m1_pinned_collections_reject_empty_and_wrong_container(field: str, bad_collection: Any) -> None:
    b = _valid_bindings()
    b[field] = bad_collection
    out_eval, out_prod = _eval_both(b)
    assert out_eval.state is GateState.MISSING
    assert field in (out_eval.detail or "")
    assert out_prod.state is GateState.MISSING
    assert field in (out_prod.detail or "")


@pytest.mark.parametrize("field", ["pinned_skill_digests", "pinned_pack_digests"])
@pytest.mark.parametrize(
    "bad_elems",
    [
        [_ZERO_DIG],
        [_GOOD_DIG_1, _ZERO_DIG],
        [_ZERO_HEX],
        ["1" * 64],
        ["sha256:" + "a" * 63],
        ["sha256:" + "A" * 64],
        [f" {_GOOD_DIG_1}"],
        [0],
        [b""],
        [None],
        [[_GOOD_DIG_1]],
    ],
    ids=[
        "all-zero",
        "one-good-one-zero",
        "bare-zero",
        "bare-64hex",
        "short-63hex",
        "uppercase-hex",
        "leading-whitespace",
        "int-elem",
        "bytes-elem",
        "none-elem",
        "nested-list-elem",
    ],
)
def test_m1_pinned_elements_reject_zero_and_noncanonical(field: str, bad_elems: Any) -> None:
    b = _valid_bindings()
    b[field] = bad_elems
    out_eval, out_prod = _eval_both(b)
    assert out_eval.state is GateState.MISSING
    assert field in (out_eval.detail or "")
    assert out_prod.state is GateState.MISSING
    assert field in (out_prod.detail or "")
