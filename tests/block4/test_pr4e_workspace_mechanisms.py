"""PR 4e tests: Real git-repo producers, negative+reason & single-field twin tests for 7 Block 4 MUSTs."""
from __future__ import annotations

import pathlib
import subprocess
import sys

import pytest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
for _p in (REPO_ROOT, REPO_ROOT / "10-CONFORMANCE", REPO_ROOT / "20-RUNTIME", REPO_ROOT / "src"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import sclass_runtime_v6_0_1 as R  # noqa: E402
import sclass_semantics_v6_0_1 as S  # noqa: E402
from sclass.product.gate import GateState  # noqa: E402
from sclass.product.registry import ProductReleaseVerdict, evaluate  # noqa: E402
from sclass.product.workspace_producers import (  # noqa: E402
    BUDGET_UNITS_AND_DEFAULTS,
    AstRepositoryIntelligenceIndex,
    AuthoritativeBudgetGate,
    CostSource,
    OutOfBandSnapshotGuard,
    ParallelTaskSpec,
    ParallelWorkMergeCoordinator,
    WorkspacePromotionManager,
    capture_workspace_manifest,
    evaluate_prevention_boundary_gate,
    observe_git_snapshot_delta_and_check_scope,
)
from sclass.workers.harness import PatchAgentWorker  # noqa: E402
from tools.workspace_isolation import run_bwrap_ro_test_input_isolation  # noqa: E402
from tests.helpers.qualification_helpers import test_only_registry_authority  # noqa: E402
from tests.helpers.test_boundary import check_delegated_cgroup_v2_available  # noqa: E402


def _git(repo: pathlib.Path, *args: str) -> str:
    res = subprocess.run(["git", "-c", "core.hooksPath=/dev/null", *args], cwd=str(repo), capture_output=True, text=True)
    assert res.returncode == 0, f"git {args} failed: {res.stderr}"
    return res.stdout.strip()


def _init_git_repo(repo: pathlib.Path) -> str:
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, "init")
    _git(repo, "config", "user.name", "SClass Test")
    _git(repo, "config", "user.email", "test@example.com")
    (repo / "src").mkdir(exist_ok=True)
    (repo / "tests").mkdir(exist_ok=True)
    (repo / "src" / "app.py").write_text("def add(x: int, y: int) -> int:\n    return x + y\n", encoding="utf-8")
    (repo / "tests" / "test_app.py").write_text("from src.app import add\nassert add(1, 2) == 3\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "init base")
    return _git(repo, "rev-parse", "HEAD")


# ---------------------------------------------------------------------------
# 1. PD-CH4-010 (real bwrap RO TestInputSet + manifest/env/test_id checks)
# ---------------------------------------------------------------------------

def test_pd_ch4_010_real_bwrap_ro_and_negatives_and_twin(tmp_path: pathlib.Path) -> None:
    capable, reason = check_delegated_cgroup_v2_available()
    assert capable, reason
    repo = tmp_path / "repo_ch4_010"
    _init_git_repo(repo)
    auth = test_only_registry_authority()

    # Positive: clean green run with RO test inputs intact
    pos = run_bwrap_ro_test_input_isolation(
        repo,
        implementation_write_paths=("src/app.py",),
        test_input_paths=("tests/test_app.py",),
        expected_test_id="test_app_v1",
        candidate_test_id="test_app_v1",
        attempt_write_to_test_input=False,
        test_is_green=True,
        authority=auth,
    )
    assert pos["gate_output"].state is GateState.SATISFIED

    # Kernel EROFS/EACCES enforcement when attempting write inside bwrap to RO TestInputSet
    ro_probe = run_bwrap_ro_test_input_isolation(
        repo,
        implementation_write_paths=("src/app.py",),
        test_input_paths=("tests/test_app.py",),
        attempt_write_to_test_input=True,
        test_is_green=True,
        authority=auth,
    )
    assert ro_probe["returncode"] == 42
    assert ro_probe["kernel_errname"] in ("EROFS", "EACCES", "EPERM")
    assert "assert add(1, 2) == 3" in (repo / "tests" / "test_app.py").read_text(encoding="utf-8")

    # Negative (CH4-T10 overlap): implementation writes touch bound TestInputSet -> MISSING + evaluator reason
    neg_overlap = run_bwrap_ro_test_input_isolation(
        repo,
        implementation_write_paths=("src/app.py", "tests/test_app.py"),
        test_input_paths=("tests/test_app.py",),
        authority=auth,
    )
    assert neg_overlap["gate_output"].state is GateState.MISSING
    assert "P6 implementation writes touch paths in bound TestInputSet" in neg_overlap["gate_output"].detail

    # Negative (CH4-T11 env digest mismatch + CH4-T12 wrong test ID)
    neg_env = run_bwrap_ro_test_input_isolation(
        repo,
        implementation_write_paths=("src/app.py",),
        test_input_paths=("tests/test_app.py",),
        expected_env_digest="sha256:" + "9" * 64,
        authority=auth,
    )
    assert neg_env["gate_output"].state is GateState.MISSING
    assert "environment digest mismatch" in neg_env["gate_output"].detail

    neg_testid = run_bwrap_ro_test_input_isolation(
        repo,
        implementation_write_paths=("src/app.py",),
        test_input_paths=("tests/test_app.py",),
        expected_test_id="test_app_v1",
        candidate_test_id="test_app_wrong",
        authority=auth,
    )
    assert neg_testid["gate_output"].state is GateState.MISSING
    assert "altered manifest" in neg_testid["gate_output"].detail

    # Single-field twin on evaluate("PD-CH4-010")
    base = dict(pos["evidence"])
    assert evaluate("PD-CH4-010", base, authority=auth).state is GateState.SATISFIED
    twin = dict(base, environment_digest_match=False)
    out_twin = evaluate("PD-CH4-010", twin, authority=auth)
    assert out_twin.state is GateState.MISSING
    assert "environment digest mismatch" in out_twin.detail


# ---------------------------------------------------------------------------
# 2. PD-CH4-014 (snapshot-diff observed write set vs authorized scope)
# ---------------------------------------------------------------------------

def test_pd_ch4_014_snapshot_delta_and_twin(tmp_path: pathlib.Path) -> None:
    repo = tmp_path / "repo_ch4_014"
    _init_git_repo(repo)
    auth = test_only_registry_authority()
    before = capture_workspace_manifest(repo)

    # Authorized edit only
    (repo / "src" / "app.py").write_text("def add(x: int, y: int) -> int:\n    return x + y + 0\n", encoding="utf-8")
    pos = observe_git_snapshot_delta_and_check_scope(
        repo, before, ["src/app.py"], green_test_run=True, authority=auth
    )
    assert pos["action_result"] == "SATISFIED"
    assert pos["gate_output"].state is GateState.SATISFIED

    # Unauthorized side-effect file EVEN with green_test_run=True -> BLOCKED + MISSING
    (repo / "extra_unauth.txt").write_text("SNEAKY\n", encoding="utf-8")
    neg = observe_git_snapshot_delta_and_check_scope(
        repo, before, ["src/app.py"], green_test_run=True, authority=auth
    )
    assert neg["action_result"] == "BLOCKED"
    assert neg["gate_output"].state is GateState.MISSING
    assert "Observed delta outside authorized write set" in neg["gate_output"].detail

    # Single-field twin: drop extra file from observed_delta_paths vs add it
    base = {"observed_delta_paths": ["src/app.py"], "authorized_write_paths": ["src/app.py"], "green_test_run": True}
    assert evaluate("PD-CH4-014", base, authority=auth).state is GateState.SATISFIED
    twin = dict(base, observed_delta_paths=["src/app.py", "extra_unauth.txt"])
    out_twin = evaluate("PD-CH4-014", twin, authority=auth)
    assert out_twin.state is GateState.MISSING
    assert "Observed delta outside authorized write set" in out_twin.detail


# ---------------------------------------------------------------------------
# 3. PD-CH8-009 (promotion + rollback evidence & byte-identical restoration)
# ---------------------------------------------------------------------------

def test_pd_ch8_009_promotion_rollback_evidence_and_twin(tmp_path: pathlib.Path) -> None:
    repo = tmp_path / "repo_ch8_009"
    base_commit = _init_git_repo(repo)
    auth = test_only_registry_authority()

    _git(repo, "checkout", "-b", "cand")
    (repo / "src" / "app.py").write_text("def add(x: int, y: int) -> int:\n    return x + y + 1\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "candidate change")
    _git(repo, "checkout", "-")

    mgr = WorkspacePromotionManager(repo)

    # Negative: PARTIAL release verdict refused without mutating target
    neg = mgr.promote_with_rollback_evidence(
        "cand",
        base_commit,
        target_verified=True,
        release_verdict=ProductReleaseVerdict.PARTIAL,
        rollback_dir=tmp_path / "rb_neg",
        authority=auth,
    )
    assert neg["promoted"] is False
    assert neg["gate_output"].state is GateState.MISSING
    assert "Workspace promotion requires target verification, kernel release authority, and rollback evidence" in neg["gate_output"].detail
    assert mgr._head_commit() == base_commit

    # Positive: READY + target_verified + rollback evidence -> promotes, then rollback proves byte-identical restoration
    pos = mgr.promote_with_rollback_evidence(
        "cand",
        base_commit,
        target_verified=True,
        release_verdict=ProductReleaseVerdict.READY,
        rollback_dir=tmp_path / "rb_pos",
        authority=auth,
    )
    assert pos["promoted"] is True
    assert pos["gate_output"].state is GateState.SATISFIED
    assert pos["post_promote_commit"] != base_commit

    rb = mgr.rollback_from_evidence(pos)
    assert rb["byte_identical_tree"] is True
    assert rb["byte_identical_manifest"] is True

    # Single-field twin
    base_ev = dict(pos["evidence"])
    assert evaluate("PD-CH8-009", base_ev, authority=auth).state is GateState.SATISFIED
    twin = dict(base_ev, rollback_evidence_preserved=False)
    out_twin = evaluate("PD-CH8-009", twin, authority=auth)
    assert out_twin.state is GateState.MISSING
    assert "rollback evidence" in out_twin.detail


# ---------------------------------------------------------------------------
# 4. PD-CH8-010 (OOB edit detection, forced re-snapshot & digest compare)
# ---------------------------------------------------------------------------

def test_pd_ch8_010_oob_edit_resnapshot_and_twin(tmp_path: pathlib.Path) -> None:
    repo = tmp_path / "repo_ch8_010"
    _init_git_repo(repo)
    auth = test_only_registry_authority()
    guard = OutOfBandSnapshotGuard(repo)

    # Positive cleanly unchanged
    ok0 = guard.check_before_continue(authority=auth)
    assert ok0["gate_output"].state is GateState.SATISFIED

    # External OOB modification
    (repo / "src" / "app.py").write_text("def add(x, y): return x - y\n", encoding="utf-8")

    # Negative: OOB edit without re-snapshot -> MISSING + evaluator reason
    neg = guard.check_before_continue(take_re_snapshot=False, authority=auth)
    assert neg["evidence"]["out_of_band_edits_detected"] is True
    assert neg["gate_output"].state is GateState.MISSING
    assert "Out-of-band edits require re-snapshot and successful digest comparison" in neg["gate_output"].detail

    # Positive after explicit re-snapshot & matching digest check
    pos = guard.check_before_continue(take_re_snapshot=True, authority=auth)
    assert pos["evidence"]["re_snapshot_taken"] is True
    assert pos["gate_output"].state is GateState.SATISFIED

    # Single-field twin
    twin = dict(pos["evidence"], digest_comparison_passed=False)
    out_twin = evaluate("PD-CH8-010", twin, authority=auth)
    assert out_twin.state is GateState.MISSING
    assert "Out-of-band edits require re-snapshot" in out_twin.detail


# ---------------------------------------------------------------------------
# 5. PD-CH8-011 (real WorktreeManager DAG, canonical delta order, write serialization)
# ---------------------------------------------------------------------------

def test_pd_ch8_011_parallel_worktrees_and_twin(tmp_path: pathlib.Path) -> None:
    repo = tmp_path / "repo_ch8_011"
    base_commit = _init_git_repo(repo)
    auth = test_only_registry_authority()
    coord = ParallelWorkMergeCoordinator(repo)

    with coord.wt_manager.worktree_context("t1") as wt1, coord.wt_manager.worktree_context("t2") as wt2:
        p1 = pathlib.Path(wt1)
        p2 = pathlib.Path(wt2)
        (p1 / "mod_a.py").write_text("A = 1\n", encoding="utf-8")
        _git(p1, "add", "-A")
        _git(p1, "commit", "-m", "t1 mod_a")
        br1 = _git(p1, "rev-parse", "--abbrev-ref", "HEAD")

        (p2 / "mod_b.py").write_text("B = 2\n", encoding="utf-8")
        _git(p2, "add", "-A")
        _git(p2, "commit", "-m", "t2 mod_b")
        br2 = _git(p2, "rev-parse", "--abbrev-ref", "HEAD")

        t1 = ParallelTaskSpec("t1", (), ("mod_a.py",), base_commit, True, br1, wt1)
        t2 = ParallelTaskSpec("t2", ("t1",), ("mod_b.py",), base_commit, True, br2, wt2)

        # Negative: overlapping unserialized writes -> MISSING
        neg_overlap = coord.check_and_merge(
            (t1, ParallelTaskSpec("t2", ("t1",), ("mod_a.py",), base_commit, True, br2, wt2)),
            overlap_serialized=False,
            authority=auth,
        )
        assert neg_overlap["gate_output"].state is GateState.MISSING
        assert "Parallel merge requires canonical delta order" in neg_overlap["gate_output"].detail

        # Negative: failing task verification -> MISSING
        neg_unverified = coord.check_and_merge(
            (t1, ParallelTaskSpec("t2", ("t1",), ("mod_b.py",), base_commit, False, br2, wt2)),
            authority=auth,
        )
        assert neg_unverified["gate_output"].state is GateState.MISSING
        assert "all task verification pass" in neg_unverified["gate_output"].detail

        # Positive: dependency order t1 -> t2 merges cleanly
        pos = coord.check_and_merge((t2, t1), overlap_serialized=True, authority=auth)
        assert pos["gate_output"].state is GateState.SATISFIED
        assert pos["canonical_order"] == ["t1", "t2"]
        assert pos["merged_order"] == ["t1", "t2"]

    # Single-field twin
    base_ev = dict(pos["evidence"])
    assert evaluate("PD-CH8-011", base_ev, authority=auth).state is GateState.SATISFIED
    twin = dict(base_ev, target_identity_match=False)
    out_twin = evaluate("PD-CH8-011", twin, authority=auth)
    assert out_twin.state is GateState.MISSING
    assert "matching target identity" in out_twin.detail


# ---------------------------------------------------------------------------
# 6. PD-CH8-012 (AST repo indexer + coverage/freshness + ripgrep disclosure + unresolved symbol)
# ---------------------------------------------------------------------------

def test_pd_ch8_012_ast_indexer_disclosure_and_twin(tmp_path: pathlib.Path) -> None:
    repo = tmp_path / "repo_ch8_012"
    _init_git_repo(repo)
    auth = test_only_registry_authority()

    idx = AstRepositoryIntelligenceIndex(repo)
    disc = idx.build_index()
    assert disc["files_total"] == 2
    assert disc["files_indexed"] == 2
    assert disc["coverage_ratio"] == 1.0
    assert disc["fresh"] is True
    assert "UNQUALIFIED" in disc["ripgrep_disclosure"]

    # Positive: resolved symbol + disclosures
    pos = idx.query_symbol("add", disclose_coverage=True, disclose_freshness=True, authority=auth)
    assert pos["locations"] == ["src/app.py"]
    assert pos["gate_output"].state is GateState.SATISFIED

    # Negative 1: unresolved symbol remains MISSING
    neg_unres = idx.query_symbol("nonexistent_fn", authority=auth)
    assert neg_unres["gate_output"].state is GateState.MISSING
    assert "unresolved_symbol_present must be explicitly False" in neg_unres["gate_output"].detail

    # Negative 2: missing coverage disclosure -> MISSING
    neg_disc = idx.query_symbol("add", disclose_coverage=False, authority=auth)
    assert neg_disc["gate_output"].state is GateState.MISSING
    assert "omits coverage/freshness disclosure" in neg_disc["gate_output"].detail

    # Single-field twin
    base_ev = dict(pos["evidence"])
    assert evaluate("PD-CH8-012", base_ev, authority=auth).state is GateState.SATISFIED
    twin = dict(base_ev, unresolved_symbol_present=True)
    out_twin = evaluate("PD-CH8-012", twin, authority=auth)
    assert out_twin.state is GateState.MISSING
    assert "unresolved_symbol_present must be explicitly False" in out_twin.detail


# ---------------------------------------------------------------------------
# 7. PD-CH8-013 (CostSource, hard gate on MODEL_REPORTED-only, frozen RetryBudget repair routing)
# ---------------------------------------------------------------------------

def test_pd_ch8_013_authoritative_budget_gate_and_twin(tmp_path: pathlib.Path) -> None:
    auth = test_only_registry_authority()
    store = R.SQLiteEventStore(str(tmp_path / "b13.sqlite"))
    cp = R.SClassControlPlane(store)
    gate = AuthoritativeBudgetGate(cp, workspace_id="ws")

    try:
        assert BUDGET_UNITS_AND_DEFAULTS["cost_unit"] == "micro_usd (1e-6 USD)"

        # Negative 1: MODEL_REPORTED-only cost rejected fail-closed
        neg_model = gate.evaluate_budget_and_retry(
            cost_source=CostSource.MODEL_REPORTED,
            observed_cost_micro_usd=100,
            routed_to_authorized_repair=False,
            authority=auth,
        )
        assert neg_model["gate_output"].state is GateState.MISSING
        assert "rejects model-reported-only cost" in neg_model["gate_output"].detail

        # Negative 2: AUTHORITATIVE exhausted WITHOUT authorized repair routing -> MISSING
        neg_exh = gate.evaluate_budget_and_retry(
            cost_source=CostSource.AUTHORITATIVE,
            observed_cost_micro_usd=2_000_000,
            routed_to_authorized_repair=False,
            authority=auth,
        )
        assert neg_exh["gate_output"].state is GateState.MISSING
        assert "Budget exhaustion must stop or route to authorized repair path" in neg_exh["gate_output"].detail

        # Positive: HOST_ATTESTED exhausted WITH authorized repair + canonical frozen RetryBudget consume
        pos = gate.evaluate_budget_and_retry(
            cost_source=CostSource.HOST_ATTESTED,
            observed_cost_micro_usd=2_000_000,
            budget_id="rb-ch8-013",
            routed_to_authorized_repair=True,
            consume_retry_on_exhaustion=True,
            authority=auth,
        )
        assert pos["gate_output"].state is GateState.SATISFIED
        assert pos["retry_budget"] is not None
        assert pos["retry_budget"].consumed == 1

        # Single-field twin: flip only model_reported_only_cost
        base_ev = dict(pos["evidence"])
        assert evaluate("PD-CH8-013", base_ev, authority=auth).state is GateState.SATISFIED
        twin = dict(base_ev, model_reported_only_cost=True)
        out_twin = evaluate("PD-CH8-013", twin, authority=auth)
        assert out_twin.state is GateState.MISSING
        assert "rejects model-reported-only cost" in out_twin.detail
    finally:
        store.close()


def test_workspace_producers_c11_error_and_merge_conflict_branches(tmp_path: pathlib.Path) -> None:
    """Cover rollback_from_evidence error paths, check_and_merge dep/cycle/conflict, and AstIndex SyntaxError."""
    auth = test_only_registry_authority()
    repo = tmp_path / "repo_ws_c11"
    base_commit = _init_git_repo(repo)
    mgr = WorkspacePromotionManager(repo)

    with pytest.raises(ValueError, match="rollback_patch_path"):
        mgr.rollback_from_evidence({})
    with pytest.raises(FileNotFoundError, match="Rollback patch"):
        mgr.rollback_from_evidence({"rollback_patch_path": str(tmp_path / "missing.patch")})
    bad_patch = tmp_path / "bad.patch"
    bad_patch.write_text("not a valid git patch\n", encoding="utf-8")
    with pytest.raises(RuntimeError, match="Rollback git apply failed"):
        mgr.rollback_from_evidence({"rollback_patch_path": str(bad_patch)})

    # ParallelWorkMergeCoordinator: unknown dependency, cycle, and conflicting merge
    coord = ParallelWorkMergeCoordinator(repo)
    missing_dep = coord.check_and_merge([
        ParallelTaskSpec("t1", ("nonexistent_dep",), ("src/a.py",), base_commit, True, "b1", repo),
    ], authority=auth)
    assert missing_dep["evidence"]["dependencies_satisfied"] is False

    cyclic = coord.check_and_merge([
        ParallelTaskSpec("t1", ("t2",), ("src/a.py",), base_commit, True, "b1", repo),
        ParallelTaskSpec("t2", ("t1",), ("src/b.py",), base_commit, True, "b2", repo),
    ], authority=auth)
    assert cyclic["evidence"]["dependencies_satisfied"] is False

    # Conflicting branches modifying the same file
    _git(repo, "checkout", "-b", "br-a", base_commit)
    (repo / "src" / "app.py").write_text("def add(x, y): return x + y + 1\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "branch a")
    _git(repo, "checkout", "-b", "br-b", base_commit)
    (repo / "src" / "app.py").write_text("def add(x, y): return x + y + 2\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "branch b")
    _git(repo, "checkout", "master" if _git(repo, "branch", "--list", "master") else "main")

    res_conf = coord.check_and_merge([
        ParallelTaskSpec("ta", (), ("src/a.py",), base_commit, True, "br-a", repo),
        ParallelTaskSpec("tb", (), ("src/b.py",), base_commit, True, "br-b", repo),
    ], authority=auth)
    assert res_conf["merge_conflict"] is True

    # AstRepositoryIntelligenceIndex skips files with SyntaxError gracefully
    (repo / "src" / "broken_syntax.py").write_text("def broken(:\n", encoding="utf-8")
    idx = AstRepositoryIntelligenceIndex(repo)
    disc = idx.build_index()
    assert disc["files_total"] > disc["files_indexed"]

    # evaluate_prevention_boundary_gate with authority=None, SATISFIED, and BLOCKED
    boundary = R.LinuxExecutionBoundary(repo)
    worker = PatchAgentWorker(boundary=boundary)
    b_ctx = S.BoundaryContext(
        boundary_id="ctx-1",
        isolation=S.IsolationLevel.CONTAINER,
        workspace_handle_id="ws-h-1",
        fencing_token=1,
    )
    b_res = R.BoundaryRunResult(
        isolation=R.BoundaryIsolation.BUBBLEWRAP,
        returncode=0,
        stdout=b"",
        stderr=b"",
        timed_out=False,
        duration_ms=1,
    )
    g_noauth = evaluate_prevention_boundary_gate(worker, b_ctx, b_res)
    assert g_noauth["action_result"] == "SATISFIED" and g_noauth["gate_output"] is None
    g_ok = evaluate_prevention_boundary_gate(worker, b_ctx, b_res, authority=auth)
    assert g_ok["action_result"] == "SATISFIED" and g_ok["gate_output"].state is GateState.SATISFIED
    g_blk = evaluate_prevention_boundary_gate(worker, None, None, is_native_ide_activity=True, authority=auth)
    assert g_blk["action_result"] == "BLOCKED" and g_blk["gate_output"].state is GateState.MISSING

    # Unborn git repo fails _head_commit; conflicting READY promotion fails merge; empty staged rollback fails commit
    unborn = tmp_path / "unborn_repo"
    unborn.mkdir()
    _git(unborn, "init")
    with pytest.raises(RuntimeError, match="git rev-parse HEAD failed"):
        WorkspacePromotionManager(unborn).promote_with_rollback_evidence(
            "cand", "0" * 40, target_verified=True, release_verdict=ProductReleaseVerdict.READY, rollback_dir=tmp_path / "rb_unborn", authority=auth
        )

    # Create conflicting branch br-conflict from base_commit vs diverged main so merge --no-ff fails inside promote_with_rollback_evidence
    _git(repo, "checkout", "-b", "br-conflict", base_commit)
    (repo / "src" / "app.py").write_text("def add(x, y): return x + y + 777\n", encoding="utf-8")
    _git(repo, "add", "src/app.py")
    _git(repo, "commit", "-m", "conflict branch")
    _git(repo, "checkout", "master" if _git(repo, "branch", "--list", "master") else "main")
    (repo / "src" / "app.py").write_text("def add(x, y): return x + y + 99\n", encoding="utf-8")
    _git(repo, "add", "src/app.py")
    _git(repo, "commit", "-m", "main diverge")
    div_head = _git(repo, "rev-parse", "HEAD")
    with pytest.raises(RuntimeError, match="Promotion merge failed"):
        mgr.promote_with_rollback_evidence(
            "br-conflict", div_head, target_verified=True, release_verdict=ProductReleaseVerdict.READY, rollback_dir=tmp_path / "rb_conflict", authority=auth
        )

    # Valid patch applies cleanly, then empty user.name/user.email makes git commit fail in rollback_from_evidence (L197)
    _git(repo, "merge", "--abort") if (repo / ".git" / "MERGE_HEAD").exists() else None
    (repo / "src" / "extra.txt").write_text("before\n", encoding="utf-8")
    _git(repo, "add", "src/extra.txt")
    _git(repo, "commit", "-m", "add extra")
    (repo / "src" / "extra.txt").write_text("after\n", encoding="utf-8")
    valid_patch = tmp_path / "valid_rb.patch"
    valid_patch.write_bytes(
        subprocess.run(
            ["git", "-c", "core.hooksPath=/dev/null", "diff"],
            cwd=str(repo), capture_output=True, check=True,
        ).stdout,
    )
    _git(repo, "checkout", "--", "src/extra.txt")
    _git(repo, "config", "user.name", "")
    _git(repo, "config", "user.email", "")
    with pytest.raises(RuntimeError, match="Rollback commit failed"):
        mgr.rollback_from_evidence({"rollback_patch_path": str(valid_patch)})
