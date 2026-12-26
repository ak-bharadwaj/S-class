"""Unit tests for X3-T speed-up invariants in tools/mutation_sweep.py."""
from __future__ import annotations

import csv
import pathlib
import sys
from unittest import mock

import pytest

from tools import mutation_sweep as ms


def test_resolve_workers_auto_and_explicit() -> None:
    assert ms._resolve_workers(0) >= 1
    assert ms._resolve_workers(-2) >= 1
    assert ms._resolve_workers(3) == 3


def test_collapse_targets_fastest_first_and_superset() -> None:
    durations = {
        "tests/a.py::test_slow": 5.0,
        "tests/a.py::test_fast": 0.1,
        "tests/b.py::test_mid": 1.2,
        "tests/a.py": 5.1,
        "tests/b.py": 1.2,
    }
    small = ["tests/a.py::test_slow", "tests/b.py::test_mid", "tests/a.py::test_fast", "tests/c.py::test_unk"]
    ordered = ms._collapse_targets(small, max_nodeids=40, durations=durations)
    assert ordered == [
        "tests/a.py::test_fast",
        "tests/b.py::test_mid",
        "tests/a.py::test_slow",
        "tests/c.py::test_unk",
    ]

    # >40 nodeids must collapse to unique test files (strict superset), sorted fastest-first
    many = [f"tests/a.py::test_{i}" for i in range(25)] + [f"tests/b.py::test_{i}" for i in range(25)]
    collapsed = ms._collapse_targets(many, max_nodeids=40, durations=durations)
    assert collapsed == ["tests/b.py", "tests/a.py"]


def test_cov_map_nodeid_outside_fallback_tests_is_preserved_and_run(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    mod_file = tmp_path / "src" / "sclass" / "product" / "demo.py"
    mod_file.parent.mkdir(parents=True)
    mod_file.write_text("VALUE = 1\n", encoding="utf-8")
    monkeypatch.setattr(ms, "REPO_ROOT", tmp_path)

    dynamic_nodeid = "tests/block2/test_omission_matrix.py::test_dynamic_kill"
    cov_map = {"src/sclass/product/demo.py": {"1": [dynamic_nodeid]}}
    seen_targets: list[tuple[str, ...]] = []

    def _fake_run(scratch, test_targets, timeout_s, *, fail_fast=False, durations=None, max_output_bytes=65536):
        seen_targets.append(tuple(test_targets))
        if not fail_fast:
            # Baseline on fallback_tests passes
            return 0, 1, 0, 0, "1 passed in 0.01s", ""
        # Mutant run must include the dynamic cov_map nodeid outside fallback_tests
        assert dynamic_nodeid in test_targets
        return 1, 0, 1, 0, "1 failed in 0.01s", dynamic_nodeid

    with (
        mock.patch.object(ms, "select_tests_for_module", return_value=["tests/product/test_unit.py"]),
        mock.patch.object(ms, "_make_scratch_repo", return_value=tmp_path),
        mock.patch.object(ms, "_run_pytest_with_timeout", side_effect=_fake_run),
        mock.patch.object(ms, "_prewarm_collected_nodeids", return_value={"tests/product/test_unit.py::test_only"}),
    ):
        summary, rows, _, _ = ms.run_module_sweep(
            mod_file,
            workers=1,
            timeout_s=30,
            cov_map=cov_map,
            fallback_for_uncovered=False,
        )

    assert summary["total"] >= 1
    assert summary["killed"] == summary["total"]
    assert all(r["killing_test"] == dynamic_nodeid for r in rows)
    assert any(dynamic_nodeid in t for t in seen_targets)


def test_run_subprocess_capped_preserves_head_and_tail_and_handles_timeout() -> None:
    code = (
        "print('FAILED tests/x.py::test_boom'); "
        "print('X' * 200000); "
        "print('1 failed, 2 passed in 0.12s')"
    )
    rc, out, timed_out = ms._run_subprocess_capped(
        [sys.executable, "-c", code],
        cwd=pathlib.Path("."),
        env=ms._scratch_env(pathlib.Path(".")),
        timeout_s=30,
        max_output_bytes=8192,
    )
    assert timed_out is False
    assert rc == 0
    assert len(out.encode("utf-8")) < 10000
    assert "output truncated to cap" in out
    assert ms._parse_first_killing_test(out) == "tests/x.py::test_boom"
    assert ms._parse_pytest_counts(out) == (2, 1, 0)

    rc_t, out_t, timed_out_t = ms._run_subprocess_capped(
        [sys.executable, "-c", "import time; time.sleep(10)"],
        cwd=pathlib.Path("."),
        env=ms._scratch_env(pathlib.Path(".")),
        timeout_s=1,
        max_output_bytes=4096,
    )
    assert timed_out_t is True
    assert rc_t == -1
    assert out_t == "TIMEOUT"


def test_build_stage_a_ranking_uses_prior_killed_only(tmp_path: pathlib.Path) -> None:
    csv_path = tmp_path / "prior.csv"
    with csv_path.open("w", encoding="utf-8", newline="\n") as fh:
        w = csv.DictWriter(
            fh,
            fieldnames=["mutant_id", "module", "line", "operator", "status", "killing_test", "description"],
        )
        w.writeheader()
        w.writerow({"mutant_id": "m1", "module": "src/m.py", "line": "1", "operator": "eq", "status": "KILLED", "killing_test": "tests/a.py::t1", "description": ""})
        w.writerow({"mutant_id": "m2", "module": "src/m.py", "line": "2", "operator": "eq", "status": "KILLED", "killing_test": "tests/b.py::t2", "description": ""})
        w.writerow({"mutant_id": "m3", "module": "src/m.py", "line": "3", "operator": "eq", "status": "KILLED", "killing_test": "tests/b.py::t2", "description": ""})
        # Outside fallback_tests -> must be excluded
        w.writerow({"mutant_id": "m4", "module": "src/m.py", "line": "4", "operator": "eq", "status": "KILLED", "killing_test": "tests/unlisted.py::t9", "description": ""})
        # Non-KILLED -> must be excluded
        w.writerow({"mutant_id": "m5", "module": "src/m.py", "line": "5", "operator": "eq", "status": "SURVIVED", "killing_test": "tests/a.py::t9", "description": ""})
        # Other module -> must be excluded
        w.writerow({"mutant_id": "m6", "module": "src/other.py", "line": "1", "operator": "eq", "status": "KILLED", "killing_test": "tests/a.py::t9", "description": ""})

    ranked = ms._build_stage_a_ranking(
        csv_path,
        "src/m.py",
        fallback_tests=("tests/a.py", "tests/b.py"),
        durations={"tests/a.py::t1": 0.1, "tests/b.py::t2": 0.2},
        top_k=5,
    )
    assert ranked == ("tests/b.py::t2", "tests/a.py::t1")


def test_worker_stage_a_never_reports_survived_without_stage_b(tmp_path: pathlib.Path) -> None:
    fake_mod = tmp_path / "repo" / "src" / "m.py"
    fake_mod.parent.mkdir(parents=True)
    fake_mod.write_text("X = 1\n", encoding="utf-8")
    mutant = ms.AstMutant(
        mutant_id="m-M0001",
        rel_path="src/m.py",
        line=1,
        operator="int_delta",
        description="1 -> 2",
        mutated_source="X = 2\n",
    )

    with (
        mock.patch.object(ms, "_make_scratch_repo", return_value=tmp_path / "repo"),
        mock.patch.object(
            ms,
            "_run_pytest_with_timeout",
            side_effect=[
                # Stage A returns SURVIVED -> must escalate to Stage B
                (0, 1, 0, 0, "1 passed in 0.05s", ""),
                # Stage B kills it
                (1, 0, 1, 0, "1 failed in 0.05s", "tests/full.py::test_full"),
            ],
        ) as run_mock,
    ):
        res = ms._worker_run_chunk(
            ("src/m.py", [(mutant, ("tests/full.py",), ("tests/fast.py::t1",))], 30, {}, 65536)
        )
    assert run_mock.call_count == 2
    assert res[0][1] == "KILLED"
    assert res[0][6].startswith("[stage-b]")
    assert res[0][7] == "tests/full.py::test_full"

    # When Stage A returns KILLED, Stage B is skipped (early kill)
    with (
        mock.patch.object(ms, "_make_scratch_repo", return_value=tmp_path / "repo"),
        mock.patch.object(
            ms,
            "_run_pytest_with_timeout",
            side_effect=[
                (1, 0, 1, 0, "1 failed in 0.02s", "tests/fast.py::t1"),
            ],
        ) as run_mock,
    ):
        res2 = ms._worker_run_chunk(
            ("src/m.py", [(mutant, ("tests/full.py",), ("tests/fast.py::t1",))], 30, {}, 65536)
        )
    assert run_mock.call_count == 1
    assert res2[0][1] == "KILLED"
    assert res2[0][6].startswith("[stage-a]")


def test_cost_weighted_lpt_sharding_deterministic(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("a.py", "b.py", "c.py"):
        p = tmp_path / name
        p.write_text("x = 1\ny = 2\n", encoding="utf-8")
    monkeypatch.setattr(ms, "REPO_ROOT", tmp_path)
    mods = [tmp_path / "a.py", tmp_path / "b.py", tmp_path / "c.py"]
    cost_map = {"a.py": 10.0, "b.py": 4.0, "c.py": 4.0}
    plan1 = ms._plan_balanced_shards(mods, 2, cost_map=cost_map)
    plan2 = ms._plan_balanced_shards(mods, 2, cost_map=cost_map)
    assert plan1 == plan2
    # Heavy module a.py should sit alone opposite b.py + c.py
    shard_sets = [set(rels) for _, _, _, rels in plan1]
    assert {"a.py"} in shard_sets
    assert {"b.py", "c.py"} in shard_sets


def test_parse_junit_durations(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    test_file = tmp_path / "tests" / "product" / "test_demo.py"
    test_file.parent.mkdir(parents=True)
    test_file.write_text("def test_one(): pass\n", encoding="utf-8")
    xml = tmp_path / "junit.xml"
    xml.write_text(
        '<testsuite><testcase classname="tests.product.test_demo" name="test_one" time="0.25"/>'
        '<testcase classname="tests.product.test_demo" name="test_two" time="1.75"/></testsuite>',
        encoding="utf-8",
    )
    monkeypatch.setattr(ms, "REPO_ROOT", tmp_path)
    durs = ms._parse_junit_durations(xml, repo_root=tmp_path)
    assert durs["tests/product/test_demo.py::test_one"] == pytest.approx(0.25)
    assert durs["tests/product/test_demo.py::test_two"] == pytest.approx(1.75)
    assert durs["tests/product/test_demo.py"] == pytest.approx(2.0)


def test_changed_src_since_raises_on_git_error() -> None:
    with pytest.raises(RuntimeError, match="git diff --name-only"):
        ms._changed_src_since("nonexistent-commit-sha-0000000")


def test_structural_guards_excluded_from_selection_and_deselected(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    g_pe = "tests/remediation/test_x3_f1_enum_depth_fix.py::test_str_enum_ast_audit_has_all_dispositions"
    g_ra = "tests/block2/test_registry_completeness.py::test_registry_table_reproducible_byte_for_byte"
    g_prg = "tests/remediation/test_pr_g_state_truth_and_gate.py::test_prg_ast_bypass_guard_and_state_truth_audit"
    assert ms.is_structural_guard(g_pe) is True
    assert ms.is_structural_guard(f"{g_pe}[param-1]") is True
    assert ms.is_structural_guard(g_ra) is True
    assert ms.is_structural_guard(g_prg) is True
    assert ms.is_structural_guard("tests/guards/test_mutation_sweep_results_guard.py::test_any") is True
    assert ms.is_structural_guard("tests/remediation/test_x3_s3_src_undefined_names.py") is True
    assert ms.is_structural_guard("tests/block2/test_registry_completeness.py::test_release_verdict_semantics") is False

    # File-level targets produce --deselect flags for structural guards in that file.
    g_ra2 = "tests/block2/test_registry_completeness.py::test_no_constant_lambda_and_no_except_satisfied"
    deselect = ms._structural_deselect_args(["tests/block2/test_registry_completeness.py"])
    assert deselect == ["--deselect", g_ra2, "--deselect", g_ra]

    # Cov-map structural guard nodeids are stripped before running workers.
    mod_file = tmp_path / "src" / "sclass" / "product" / "demo.py"
    mod_file.parent.mkdir(parents=True)
    mod_file.write_text("VALUE = 1\n", encoding="utf-8")
    monkeypatch.setattr(ms, "REPO_ROOT", tmp_path)

    beh_nodeid = "tests/block2/test_registry_completeness.py::test_release_verdict_semantics"
    cov_map = {"src/sclass/product/demo.py": {"1": [g_ra, beh_nodeid]}}
    seen_targets: list[tuple[str, ...]] = []

    def _fake_run(scratch, test_targets, timeout_s, *, fail_fast=False, durations=None, max_output_bytes=65536):
        seen_targets.append(tuple(test_targets))
        if not fail_fast:
            return 0, 1, 0, 0, "1 passed in 0.01s", ""
        assert g_ra not in test_targets
        assert beh_nodeid in test_targets
        return 1, 0, 1, 0, "1 failed in 0.01s", beh_nodeid

    with (
        mock.patch.object(ms, "select_tests_for_module", return_value=["tests/block2/test_registry_completeness.py"]),
        mock.patch.object(ms, "_make_scratch_repo", return_value=tmp_path),
        mock.patch.object(ms, "_run_pytest_with_timeout", side_effect=_fake_run),
        mock.patch.object(ms, "_prewarm_collected_nodeids", return_value={beh_nodeid}),
    ):
        summary, rows, _, _ = ms.run_module_sweep(
            mod_file,
            workers=1,
            timeout_s=30,
            cov_map=cov_map,
            fallback_for_uncovered=False,
        )
    assert summary["killed"] == summary["total"]
    assert all(not ms.is_structural_guard(r["killing_test"]) for r in rows)

    # Only-structural-guard line returns UNCOVERED without calling pytest on the guard.
    cov_map_only = {"src/sclass/product/demo.py": {"1": [g_ra]}}
    with (
        mock.patch.object(ms, "select_tests_for_module", return_value=["tests/block2/test_registry_completeness.py"]),
        mock.patch.object(ms, "_make_scratch_repo", return_value=tmp_path),
        mock.patch.object(ms, "_run_pytest_with_timeout", side_effect=lambda *a, **k: (0, 1, 0, 0, "1 passed", "")),
        mock.patch.object(ms, "_prewarm_collected_nodeids", return_value={beh_nodeid}),
    ):
        s2, r2, _, _ = ms.run_module_sweep(
            mod_file,
            workers=1,
            timeout_s=30,
            cov_map=cov_map_only,
            fallback_for_uncovered=False,
        )
    assert s2["uncovered"] == s2["total"]
    assert all(r["status"] == "UNCOVERED" for r in r2)

    # _build_stage_a_ranking drops structural guard killing_test rows.
    prior = tmp_path / "prior.csv"
    with prior.open("w", encoding="utf-8", newline="\n") as fh:
        w = csv.DictWriter(fh, fieldnames=["mutant_id", "module", "line", "operator", "status", "killing_test", "description"])
        w.writeheader()
        w.writerow({"mutant_id": "m1", "module": "src/m.py", "line": "1", "operator": "eq", "status": "KILLED", "killing_test": g_ra, "description": ""})
        w.writerow({"mutant_id": "m2", "module": "src/m.py", "line": "2", "operator": "eq", "status": "KILLED", "killing_test": beh_nodeid, "description": ""})
    assert ms._build_stage_a_ranking(prior, "src/m.py", fallback_tests=("tests/block2/test_registry_completeness.py",)) == (beh_nodeid,)
