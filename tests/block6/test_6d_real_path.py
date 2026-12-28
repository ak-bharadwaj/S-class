"""Block 6 PR 6d real-path closure: P5 -> P11 on a real fixture repo, zero kernel mocks (L1, L2, L23).

Uses real SQLiteEventStore, real Ed25519 keys, real SClassControlPlane public API
(including E-RUN-7 record_release_evaluation and register/consume_retry_canonical),
real ExecutionGate + bubblewrap when invoked, and real stdlib-ast import graph.
"""
from __future__ import annotations

from dataclasses import replace
import pathlib
import os
import subprocess
import sys

import pytest

_ROOT = pathlib.Path(__file__).resolve().parents[2]
for _p in (str(_ROOT / "10-CONFORMANCE"), str(_ROOT / "20-RUNTIME")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import sclass_runtime_v6_0_1 as R
import sclass_semantics_v6_0_1 as S
from tests.e2e import helpers as H
from tests.helpers.qualification_helpers import (
    test_adapter_ref_for as _adapter_ref,
    test_only_qualified_registry,
    test_only_registry_authority,
)
from tests.remediation.test_e_sem_6_e_run_6_public_api import (
    _public_bootstrap,
    _sign_cmd,
    _state_digest,
)

from sclass.lifecycle.collectors.digests import digest_bytes
from sclass.lifecycle.import_graph import build_import_graph
from sclass.lifecycle.phases.p5 import is_valid_junit_red, run_p5
from sclass.lifecycle.phases.p6 import run_p6
from sclass.lifecycle.phases.p7 import run_p7
from sclass.lifecycle.phases.p8 import latest_retry_budget, run_p8
from sclass.lifecycle.phases.p9 import run_p9
from sclass.lifecycle.phases.p10 import run_p10
from sclass.lifecycle.phases.p11 import run_p11
from sclass.product.gate import GateState


def test_6d_p5_to_p11_real_path_and_invalidation(tmp_path: pathlib.Path) -> None:
    repo = tmp_path / "fixture_repo"
    (repo / "app").mkdir(parents=True)
    (repo / "app" / "__init__.py").write_text("", encoding="utf-8")
    target_py = repo / "app" / "calc.py"
    target_py.write_text("def add(a, b):\n    return a - b\n", encoding="utf-8")
    (repo / "app" / "service.py").write_text("from app.calc import add\ndef run():\n    return add(1, 2)\n", encoding="utf-8")
    test_py = repo / "test_calc.py"
    test_py.write_text("from app.calc import add\ndef test_add():\n    assert add(1, 2) == 3\n", encoding="utf-8")

    # Real P5 red run via pytest (expected failure: add returns -1 != 3)
    red_proc = subprocess.run([sys.executable, "-B", "-m", "pytest", "-q", "-p", "no:cacheprovider", str(test_py)], cwd=repo, env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}, capture_output=True, text=True)
    assert red_proc.returncode == 1
    assert is_valid_junit_red({"errors": 0, "timeout": False, "skipped": 0, "failed_test_ids": ["test_calc.py::test_add"]}, expected_test_id="test_calc.py::test_add")
    test_input_digest = digest_bytes(test_py.read_bytes())

    auth = test_only_registry_authority()
    refs = {m: _adapter_ref(m) for m in ("PD-CH2-034", "PD-CH2-036", "PD-CH2-047", "PD-CH2-039", "PD-CH2-042", "PD-CH4-002")}

    with test_only_qualified_registry():
        r5 = run_p5(
            test_delta_seq=1, impl_delta_seq=2,
            adapter_qualified=True, run_failed_designed_test=True,
            failure_class="AssertionError", designed_class="AssertionError",
            harness_error=False, skipped_or_xfail=False, timeout=False, unstable_flaky=False,
            is_executable_f1_f2=True, finite_domain=True, is_prose_only=False,
            adapter_name=refs["PD-CH2-036"]["adapter_id"], qualified_adapters=None, adapter_digest=refs["PD-CH2-036"]["adapter_digest"], category=refs["PD-CH2-036"]["category"], is_f10_qualified=True,
            primary_test_digest=test_input_digest, bound_test_input_set={"test_calc.py": test_input_digest},
            adapter_structured_result={"failed_test": "test_calc.py::test_add", "failure_reason": "AssertionError"},
            designed_test_tuple=("test_calc.py::test_add", "AssertionError"),
            agent_assertion_used=False, adapter_refs=refs, authority=auth,
        )
        assert r5.all_satisfied()

        # P6: apply scoped fix to app/calc.py (test_calc.py untouched)
        target_py.write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
        code_digest_v1 = digest_bytes(target_py.read_bytes())
        r6 = run_p6(
            has_execution_gate_auth=True, task_id="t-add", scope="app/calc.py", target="app/calc.py",
            is_out_of_scope=False, delta_files=["app/calc.py"], declared_scope={"app/calc.py"},
            claimed_symbols=["add"], post_delta_symbols={"add"},
            has_kernel_receipt=True, kernel_receipt_digest=code_digest_v1, kernel_denied=False,
            p6_tests_frozen_invoked=True, p6_modifies_test_input_set=False,
            adapter_refs=refs, authority=auth,
        )
        assert r6.all_satisfied()

        # Real P7 green run binding EXACT SAME test_input_digest
        green_proc = subprocess.run([sys.executable, "-B", "-m", "pytest", "-q", "-p", "no:cacheprovider", str(test_py)], cwd=repo, env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}, capture_output=True, text=True)
        assert green_proc.returncode == 0
        assert digest_bytes(test_py.read_bytes()) == test_input_digest
        raw_digest = digest_bytes(green_proc.stdout.encode("utf-8"))
        r7 = run_p7(
            evidence_identity_bound=True, current_target_bound=True, current_step_bound=True,
            adapter_name=refs["PD-CH2-042"]["adapter_id"], is_f10_qualified=True, qualified_adapters=None, adapter_digest=refs["PD-CH2-042"]["adapter_digest"], category=refs["PD-CH2-042"]["category"],
            independence_level=2, required_floor=1,
            evidence_digest=code_digest_v1, current_code_digest=code_digest_v1, is_stale=False,
            kernel_closure_result="CLOSED", agent_asserts_closure=False,
            rerun_results=["PASS", "PASS"],
            has_execution_claim=True, has_structured_results=True, raw_result_digest=raw_digest,
            red_test_input_set_digest=test_input_digest, green_test_input_set_digest=test_input_digest,
            depth="D1", adapter_refs=refs, authority=auth,
        )
        assert r7.all_satisfied()

        # Real ControlPlane for P8 RetryBudget + P10 E-RUN-7 record_release_evaluation
        env = _public_bootstrap(tmp_path, "p6d_real.sqlite", [sys.executable, "-c", "print('ok')"], request_id="req-6d")
        cp, store, ws, priv = env["cp"], env["store"], env["ws"], env["human_priv"]

        rb0 = cp.register_retry_budget_canonical(ws, S.RetryBudget("rb-6d", "n-1", 1, 0, 0, None, 0))
        assert rb0.consumed == 0
        rb1 = cp.consume_retry_canonical(ws, "rb-6d", digest_bytes(b"fail-1"))
        assert rb1.consumed == 1
        with pytest.raises(ValueError, match="retry budget exhausted"):
            cp.consume_retry_canonical(ws, "rb-6d", digest_bytes(b"fail-2"))
        st_rb = store._load_canonical_state(ws)
        latest = latest_retry_budget(st_rb, "rb-6d")
        assert latest is not None and latest.consumed == 1
        assert run_p8(retry_budget_remaining=latest.max_retries - latest.consumed, earliest_affected_phase="P6", routed_phase="P6", authority=auth).state is GateState.BLOCKED_ON_HUMAN

        # P9: Bandit/category-7 available + closed findings
        r9 = run_p9(required_p7_tasks=["t-add"], aggregated_p7_tasks=["t-add"], open_mandatory_findings=[], category7_adapter_available=True, advisory_notes=("egm-advisory",), authority=auth)
        assert r9.all_satisfied()

        # P10: real ACCEPTANCE_SNAPSHOT_RECORDED + E-RUN-7 record_release_evaluation
        asnap = S.canonical_acceptance_snapshot(st_rb, "asnap-6d")
        res_as = cp.submit(_sign_cmd(priv, "human-1", R.ActorKind.HUMAN, ws, "c-as-6d", R.EventType.ACCEPTANCE_SNAPSHOT_RECORDED, "asnap-6d", store.head(ws).hash, {"acceptance_snapshot": asnap, "snapshot_id": "asnap-6d"}))
        assert res_as.disposition is R.RuntimeDisposition.APPLIED
        st_as = store._load_canonical_state(ws)
        rel_base = H.sample_release("rel-6d")
        rel = replace(
            rel_base,
            release_id="rel-6d",
            acceptance_snapshot_id="asnap-6d",
            acceptance_snapshot_digest=S.acceptance_snapshot_digest(st_as.acceptance_snapshots["asnap-6d"]),
            engineering_snapshot=replace(rel_base.engineering_snapshot, baseline_state_hash=S.canonical_state_digest(st_as)),
            release_policy_version=st_as.policy_version,
            target_environment="unapproved-env",
            blocking_obligations=tuple(sorted(S._release_scope_obligations(st_as))),
            provenance=(),
        )
        res_rel = cp.record_release_evaluation(_sign_cmd(priv, "human-1", R.ActorKind.HUMAN, ws, "c-rel-6d", R.EventType.RELEASE_EVALUATED, "rel-6d", store.head(ws).hash, {"release": rel}))
        assert res_rel.disposition is R.RuntimeDisposition.APPLIED
        st_end = store._load_canonical_state(ws)
        assert st_end.release_evaluations["rel-6d"].verdict is S.ReleaseVerdict.BLOCKED
        # Kernel non-ALLOW maps to DENIED -> GateState.MISSING (R34-05/06)
        r10 = run_p10(kernel_release_evaluation="DENIED", product_checks_pass=True, provenance=(), authority=auth)
        assert r10.state is GateState.MISSING and r10.artifacts["explain"]["combined"] == "DENIED"

        # P11: real import graph + invalidation after editing tracked file
        target_py.write_text("def add(a, b):\n    return a + b + 0\n", encoding="utf-8")
        code_digest_v2 = digest_bytes(target_py.read_bytes())
        assert code_digest_v2 != code_digest_v1
        graph = build_import_graph(repo)
        r11 = run_p11(digest_binding=code_digest_v2, source_event_ref="evt-edit-1", terminal_state="PROPOSED_P0", import_graph=graph, changed_modules=["app.calc"], authority=auth)
        assert r11.all_satisfied()
        assert r11.artifacts["impacted_modules"] == ("app.calc", "app.service", "test_calc")

        # After tracked edit, P7 evidence digest v1 != current code digest v2 -> MISSING until re-verified
        r7_stale = run_p7(
            evidence_identity_bound=True, current_target_bound=True, current_step_bound=True,
            adapter_name=refs["PD-CH2-042"]["adapter_id"], is_f10_qualified=True, qualified_adapters=None, adapter_digest=refs["PD-CH2-042"]["adapter_digest"], category=refs["PD-CH2-042"]["category"],
            independence_level=2, required_floor=1,
            evidence_digest=code_digest_v1, current_code_digest=code_digest_v2, is_stale=True,
            kernel_closure_result="CLOSED", agent_asserts_closure=False,
            rerun_results=["PASS", "PASS"],
            has_execution_claim=True, has_structured_results=True, raw_result_digest=raw_digest,
            red_test_input_set_digest=test_input_digest, green_test_input_set_digest=test_input_digest,
            depth="D1", adapter_refs=refs, authority=auth,
        )
        assert r7_stale.state is GateState.MISSING and r7_stale.by_must()["PD-CH2-044"].state is GateState.MISSING

        # Replay digest equals live state digest
        assert _state_digest(st_end) == _state_digest(store.replay(ws))
