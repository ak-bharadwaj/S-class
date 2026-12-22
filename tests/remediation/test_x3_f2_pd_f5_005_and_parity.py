"""X3-F2: PD-F5-005 / PD-CH2-053 kernel composition fail-closed & registry fixture parity tests."""
from __future__ import annotations

import enum
import pathlib
import subprocess
import sys

import pytest

from sclass.product.gate import GateState
from sclass.product.registry import evaluate
from sclass_semantics_v6_0_1 import AuthorizationState
from tests.helpers.qualification_helpers import test_only_registry_authority

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]

_F5_HAPPY = {
    "phase": "P7",
    "canonical_state_binding": {"id": "SB-2"},
    "pinned_guidance": {"id": "G-4"},
    "policy_version": "P-7",
    "evaluator_version": "EV-3",
    "evaluation_instant": "2026-11-07T00:00:00Z",
}


class _StrAllowSubclass(str):
    pass


class _AuthSubclass(enum.Enum):
    ALLOW = "ALLOW"


def test_f5_t5a_t5b_t5c_through_registry_evaluate() -> None:
    auth = test_only_registry_authority()

    # F5-T5a (Master L684, L9561): kernel DENIED + product SATISFIED => fail-closed with exact explain
    t5a = evaluate("PD-F5-005", {**_F5_HAPPY, "kernel_execution_gate": "DENIED"}, authority=auth)
    assert t5a.state is GateState.MISSING
    assert t5a.must_id == "PD-F5-005"
    assert t5a.failures == ["MISSING[PD-F5-005]"]
    assert t5a.detail == "F5 kernel composition blocked: DENIED"
    assert t5a.explain == {"combined": "DENIED", "action_result": "BLOCKED"}

    # F5-T5b (Master L685, L9568): kernel ALLOWED + product MISSING => MISSING[PD-F5-005]
    t5b = evaluate(
        "PD-F5-005",
        {
            **_F5_HAPPY,
            "kernel_execution_gate": "ALLOWED",
            "checks": [{"check_id": "CHK_FAIL", "status": "MISSING", "must_id": "PD-F5-005"}],
        },
        authority=auth,
    )
    assert t5b.state is GateState.MISSING
    assert t5b.must_id == "PD-F5-005"
    assert str(t5b) == "MISSING[PD-F5-005]"
    assert t5b.failures == ["PD-F5-005"]
    assert t5b.explain == {
        "blocked": [],
        "failure_entries": [{"check_id": "CHK_FAIL", "inputs_digest": "D_DEFAULT", "must_id": "PD-F5-005"}],
    }

    # F5-T5c (Master L686, L9575): kernel ALLOWED + product BLOCKED_ON_HUMAN + skill SATISFIED => BLOCKED_ON_HUMAN[PD-F5-005]
    t5c = evaluate(
        "PD-F5-005",
        {
            **_F5_HAPPY,
            "kernel_execution_gate": "ALLOWED",
            "checks": [{"check_id": "CHK_BLOCK", "status": "BLOCKED_ON_HUMAN", "must_id": "PD-F5-005"}],
            "skill_added_checks": [{"check_id": "SKILL_1", "status": "SATISFIED", "must_id": "PD-F5-005"}],
        },
        authority=auth,
    )
    assert t5c.state is GateState.BLOCKED_ON_HUMAN
    assert t5c.must_id == "PD-F5-005"
    assert str(t5c) == "BLOCKED_ON_HUMAN[PD-F5-005]"
    assert t5c.failures == ["BLOCKED_ON_HUMAN[PD-F5-005]"]
    assert t5c.explain == {"blocked": ["CHK_BLOCK"], "failure_entries": []}


def test_ch2_t53_kernel_release_denial_preserves_combined_denied_explain() -> None:
    auth = test_only_registry_authority()
    out = evaluate(
        "PD-CH2-053",
        {"kernel_release_evaluation": "DENIED", "product_checks_pass": True},
        authority=auth,
    )
    assert out.state is GateState.MISSING
    assert out.must_id == "PD-CH2-053"
    assert out.failures == ["MISSING[PD-CH2-053]"]
    assert out.explain == {"combined": "DENIED", "action_result": "BLOCKED"}


@pytest.mark.parametrize("key", ["kernel_execution_gate", "kernel_decision"])
@pytest.mark.parametrize(
    "bad_value",
    [
        "DENY",
        "DENIED",
        "UNKNOWN_STATUS",
        "garbage",
        "",
        "allow",
        "allowed",
        "deny",
        "denied",
        " ALLOW ",
        None,
        True,
        False,
        1,
        b"ALLOW",
        _StrAllowSubclass("ALLOW"),
        _AuthSubclass.ALLOW,
    ],
)
def test_pd_f5_005_rejects_every_non_allow_value_and_subclass(key: str, bad_value: object) -> None:
    auth = test_only_registry_authority()
    out = evaluate("PD-F5-005", {**_F5_HAPPY, key: bad_value}, authority=auth)
    assert out.state is GateState.MISSING
    assert out.must_id == "PD-F5-005"
    assert out.failures == ["MISSING[PD-F5-005]"]
    if bad_value in ("DENY", "DENIED"):
        assert out.detail == "F5 kernel composition blocked: DENIED"
        assert out.explain == {"combined": "DENIED", "action_result": "BLOCKED"}
    else:
        assert out.detail == "F5 kernel composition blocked: MISSING[PD-F5-005]"
        assert out.explain == {
            "combined": "MISSING[PD-F5-005]",
            "action_result": "BLOCKED",
            "reason": "unreadable_kernel_decision",
        }


@pytest.mark.parametrize(
    ("key", "allow_value"),
    [
        ("kernel_execution_gate", "ALLOW"),
        ("kernel_execution_gate", "ALLOWED"),
        ("kernel_execution_gate", AuthorizationState.ALLOW),
        ("kernel_decision", "ALLOW"),
        ("kernel_decision", "ALLOWED"),
        ("kernel_decision", AuthorizationState.ALLOW),
    ],
)
def test_pd_f5_005_allows_only_exact_closed_set_allow(key: str, allow_value: object) -> None:
    auth = test_only_registry_authority()
    out = evaluate("PD-F5-005", {**_F5_HAPPY, key: allow_value}, authority=auth)
    assert out.state is GateState.SATISFIED
    assert out.must_id is None
    assert out.explain == {"blocked": [], "failure_entries": []}


def test_pd_f5_005_both_keys_agreement_disagreement_and_missing_both() -> None:
    auth = test_only_registry_authority()

    ok = evaluate(
        "PD-F5-005",
        {**_F5_HAPPY, "kernel_decision": AuthorizationState.ALLOW, "kernel_execution_gate": "ALLOWED"},
        authority=auth,
    )
    assert ok.state is GateState.SATISFIED
    assert ok.explain == {"blocked": [], "failure_entries": []}

    for kd, kg, exp_reason in (
        (AuthorizationState.ALLOW, "DENY", "conflicting_kernel_decisions"),
        ("DENY", "ALLOW", "conflicting_kernel_decisions"),
        ("ALLOW", "garbage", "unreadable_kernel_decision"),
        (None, "ALLOW", "unreadable_kernel_decision"),
        ("ALLOW", None, "unreadable_kernel_decision"),
    ):
        bad = evaluate(
            "PD-F5-005",
            {**_F5_HAPPY, "kernel_decision": kd, "kernel_execution_gate": kg},
            authority=auth,
        )
        assert bad.state is GateState.MISSING
        assert bad.must_id == "PD-F5-005"
        assert bad.explain == {
            "combined": "MISSING[PD-F5-005]",
            "action_result": "BLOCKED",
            "reason": exp_reason,
        }

    missing = evaluate(
        "PD-F5-005",
        {**_F5_HAPPY, "skill_added_checks": [{"check_id": "SK-1", "status": "SATISFIED", "must_id": "PD-F5-005"}]},
        authority=auth,
    )
    assert missing.state is GateState.MISSING
    assert missing.must_id == "PD-F5-005"
    assert missing.explain == {
        "combined": "MISSING[PD-F5-005]",
        "action_result": "BLOCKED",
        "reason": "missing_kernel_decision",
    }


def test_fixture_parity_scan_zero_mismatches() -> None:
    proc = subprocess.run(
        [sys.executable, str(REPO_ROOT / "tools" / "fixture_parity_scan.py"), "--quiet"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, f"fixture_parity_scan failed:\n{proc.stdout}\n{proc.stderr}"
    assert "mismatches=0" in proc.stdout
    assert "unexplained=0" in proc.stdout
