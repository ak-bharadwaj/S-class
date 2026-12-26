"""Behavioural kill tests added in X3 Final Closure."""
from __future__ import annotations

import hashlib
import pathlib

import pytest

from sclass.config.canonical import QUALIFIED_EVALUATOR_BOUNDARY
from sclass.guidance import zero_digest_guard as zdg
from sclass.product.gate import GateState
from sclass.product.gate_evaluator import _evaluate_f5_gate_impl


def test_evaluate_f5_gate_impl_default_budget_exhausted_is_false() -> None:
    """Kill gate_evaluator-M0061 directly without relying on caller precondition."""
    res = _evaluate_f5_gate_impl(
        phase="P1",
        canonical_state_binding={"target": "t1", "policy_version": "p1"},
        pinned_guidance={"skill": "s1"},
        policy_version="p1",
        evaluator_version="ev1",
        evaluation_instant="2026-12-21T00:00:00Z",
        kernel_decision="ALLOW",
        caller_authority=QUALIFIED_EVALUATOR_BOUNDARY,
    )
    # Default budget_exhausted=False must yield SATISFIED (True yields BLOCKED_ON_HUMAN/MISSING).
    assert res.state is GateState.SATISFIED, f"Unexpected state: {res.state} ({res.product_gate})"
    assert res.combined == "SATISFIED"
    assert res.action_result == "ALLOWED"


def test_zero_digest_guard_self_skip_and_allowlist_ok(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Behaviourally kill zero_digest_guard M0070, M0094, M0101, M0103."""
    # M0070: scanning a dir containing zero_digest_guard.py itself excludes __file__.
    zdg_path = pathlib.Path(zdg.__file__).resolve()
    self_findings = zdg.scan_zero_digests(zdg_path.parent, repo_root=zdg.REPO_ROOT)
    assert [f for f in self_findings if pathlib.Path(zdg.REPO_ROOT / f.rel_path).resolve() == zdg_path] == []

    # M0094, M0101, M0103: valid allowlisted file returns status="ALLOWLISTED" and verify returns ok=True.
    sample = tmp_path / "src" / "sclass" / "allowed_sample.py"
    sample.parent.mkdir(parents=True, exist_ok=True)
    code_line = 'SENTINEL = "0" * 64\n'
    sample.write_text(code_line, encoding="utf-8")
    digest = hashlib.sha256(code_line.encode("utf-8")).hexdigest()
    monkeypatch.setattr(
        zdg,
        "ZERO_DIGEST_ALLOWLIST",
        (
            zdg.AllowlistEntry(
                rel_path="src/sclass/allowed_sample.py",
                quoted_code='SENTINEL = "0" * 64',
                classification="TEST_FIXTURE",
                justification="synthetic behavioural test entry",
                file_sha256=digest,
            ),
        ),
    )
    ok, findings = zdg.verify_zero_digest_guard(tmp_path / "src" / "sclass", repo_root=tmp_path)
    assert ok is True
    assert len(findings) == 1
    assert findings[0].status == "ALLOWLISTED"
    assert findings[0].reason == "synthetic behavioural test entry"
    # Clean directory also returns ok=True (kills M0103 on zero findings).
    empty_dir = tmp_path / "empty"
    empty_dir.mkdir()
    ok_empty, empty_findings = zdg.verify_zero_digest_guard(empty_dir, repo_root=tmp_path)
    assert ok_empty is True
    assert empty_findings == []
