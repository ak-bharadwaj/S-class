"""§17 Deterministic performance complexity and resource-bound contracts (TD-9)."""
import cProfile
import pstats
import sys
import tracemalloc
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[2] / "20-RUNTIME"))
sys.path.insert(0, str(Path(__file__).parents[2] / "10-CONFORMANCE"))

from sclass_runtime_v6_0_1 import (
    GENESIS_EVENT_HASH,
    ActorIdentity,
    ActorKind,
    Command,
    EventType,
    FrozenMap,
    RuntimeDisposition,
    SClassControlPlane,
    SQLiteEventStore,
)
from sclass_semantics_v6_0_1 import digest
from sclass.reference_impl import ReferenceVerificationProvider


def fmap(items=()):
    return FrozenMap.from_items(items)


def _profile_ops(fn) -> dict[str, int]:
    """Deterministically count total, S-Class module, and reducer calls via cProfile."""
    profiler = cProfile.Profile()
    profiler.enable()
    try:
        fn()
    finally:
        profiler.disable()
    stats = pstats.Stats(profiler)
    total_calls = 0
    sclass_calls = 0
    reduce_calls = 0
    for (filename, _line, funcname), (_cc, nc, _tt, _ct, _callers) in stats.stats.items():
        total_calls += nc
        norm_name = filename.replace("\\", "/")
        if "sclass_semantics_v6_0_1.py" in norm_name and funcname == "reduce":
            reduce_calls += nc
        if any(
            tok in norm_name
            for tok in ("sclass_runtime_v6_0_1", "sclass_semantics_v6_0_1", "sclass_kernel_v6_0_1", "/sclass/")
        ):
            sclass_calls += nc
    return {
        "total_calls": total_calls,
        "sclass_calls": sclass_calls,
        "reduce_calls": reduce_calls,
    }


def _commit_n_events(store: SQLiteEventStore, plane_cls, ws: str, count: int) -> None:
    cp = plane_cls(store)
    act = ActorIdentity("system", ActorKind.SYSTEM, None)
    head = GENESIS_EVENT_HASH
    for i in range(1, count + 1):
        cmd = Command(
            command_id=f"cmd-{ws}-{i}",
            workspace_id=ws,
            actor=act,
            event_type=EventType.SHUTDOWN_REQUESTED,
            payload=fmap((("reason", f"benchmark-{ws}-{i}"),)),
            expected_head=head,
            actor_signature=None,
            aggregate_id=f"agg-{ws}-{i}",
        )
        res = cp._submit_internal(cmd)
        assert res.disposition == RuntimeDisposition.APPLIED
        head = res.new_head.hash


def test_perf_state_read_complexity_contract(tmp_path, store_cls=SQLiteEventStore):
    """§17.1 Deterministic O(N) read complexity & constant per-read cost across history scales."""
    n_small, n_large = 8, 32

    store_small = store_cls(str(tmp_path / "perf_read_small.sqlite"))
    store_large = store_cls(str(tmp_path / "perf_read_large.sqlite"))
    try:
        _commit_n_events(store_small, SClassControlPlane, "ws-read-small", n_small)
        _commit_n_events(store_large, SClassControlPlane, "ws-read-large", n_large)

        ops_small = _profile_ops(lambda: store_small._load_canonical_state("ws-read-small"))
        ops_large = _profile_ops(lambda: store_large._load_canonical_state("ws-read-large"))
        ops_repeat10 = _profile_ops(
            lambda: [store_large._load_canonical_state("ws-read-large") for _ in range(10)]
        )
    finally:
        store_small.close()
        store_large.close()

    # Exact linear kernel replay count: _read_all_committed (N) + _derive_state_from_history (N) == 2*N
    assert ops_small["reduce_calls"] == 2 * n_small
    assert ops_large["reduce_calls"] == 2 * n_large

    # Linear O(N) growth (4x history must stay <= 4.2x operations, catching O(N^2) blowups)
    sclass_growth = ops_large["sclass_calls"] / ops_small["sclass_calls"]
    total_growth = ops_large["total_calls"] / ops_small["total_calls"]
    assert sclass_growth <= 4.2, (
        f"State read S-Class op growth exceeded linear bound: {sclass_growth:.3f}x "
        f"(small={ops_small}, large={ops_large})"
    )
    assert total_growth <= 4.2, (
        f"State read total op growth exceeded linear bound: {total_growth:.3f}x "
        f"(small={ops_small}, large={ops_large})"
    )

    # Repeated consecutive reads must scale strictly linearly in repeat count (no quadratic drift)
    repeat_ratio = ops_repeat10["total_calls"] / ops_large["total_calls"]
    assert repeat_ratio <= 10.2, (
        f"Repeated reads superlinear factor: {repeat_ratio:.3f}x for 10 reads"
    )


def test_perf_event_append_and_commit_complexity_contract(tmp_path, plane_cls=SClassControlPlane):
    """§17.1 Deterministic commit operation budget and asymptotic complexity bound."""
    n_small, n_large = 6, 24

    store_small = SQLiteEventStore(str(tmp_path / "perf_commit_small.sqlite"))
    store_large = SQLiteEventStore(str(tmp_path / "perf_commit_large.sqlite"))
    try:
        ops_small = _profile_ops(
            lambda: _commit_n_events(store_small, plane_cls, "ws-commit-small", n_small)
        )
        ops_large = _profile_ops(
            lambda: _commit_n_events(store_large, plane_cls, "ws-commit-large", n_large)
        )
    finally:
        store_small.close()
        store_large.close()

    # Exact reducer work across sequential durable commits in frozen kernel: (5*N^2 - N)/2
    assert ops_small["reduce_calls"] == (5 * n_small * n_small - n_small) // 2
    assert ops_large["reduce_calls"] == (5 * n_large * n_large - n_large) // 2

    # Sequential full-chain verified commits scale at <= (n_large/n_small)^2 = 16.0x;
    # any injected per-commit O(k^2) regression raises batch complexity to O(N^3) (~64x) -> fails.
    sclass_growth = ops_large["sclass_calls"] / ops_small["sclass_calls"]
    total_growth = ops_large["total_calls"] / ops_small["total_calls"]
    assert sclass_growth <= 16.0, (
        f"Commit S-Class op growth exceeded complexity contract: {sclass_growth:.3f}x "
        f"(small={ops_small}, large={ops_large})"
    )
    assert total_growth <= 16.0, (
        f"Commit total op growth exceeded complexity contract: {total_growth:.3f}x "
        f"(small={ops_small}, large={ops_large})"
    )

    # Absolute deterministic op ceilings for N=24 (baseline sclass=4,560,497 / total=~13,967,000)
    assert ops_large["sclass_calls"] <= 5_500_000, (
        f"Commit S-Class op count exceeded budget: {ops_large['sclass_calls']}"
    )
    assert ops_large["total_calls"] <= 18_000_000, (
        f"Commit total op count exceeded budget: {ops_large['total_calls']}"
    )


def test_perf_verifier_startup_ops_contract():
    """§17.5 Verifier overhead: O(1) startup with deterministic operation count."""
    ops_1 = _profile_ops(ReferenceVerificationProvider)
    ops_50 = _profile_ops(lambda: [ReferenceVerificationProvider() for _ in range(50)])

    assert ops_1["total_calls"] <= 50, f"Verifier single startup ops exceeded ceiling: {ops_1}"
    assert ops_50["total_calls"] <= 50 * max(ops_1["total_calls"], 1) + 5, (
        f"Verifier batch startup superlinear ops: single={ops_1}, batch50={ops_50}"
    )


def test_perf_orchestrator_memory_ceiling_contract(tmp_path):
    """§17.1 Orchestrator memory ceiling contract: <= 1GB RSS."""
    tracemalloc.start()
    db_path = str(tmp_path / "perf_mem.sqlite")
    store = SQLiteEventStore(db_path)
    cp = SClassControlPlane(store)
    ws = "ws-bench-mem"
    act = ActorIdentity("system", ActorKind.SYSTEM, None)

    head = GENESIS_EVENT_HASH
    for i in range(1, 30):
        cmd = Command(
            command_id=f"cmd-mem-{i}",
            workspace_id=ws,
            actor=act,
            event_type=EventType.SHUTDOWN_REQUESTED,
            payload=fmap((("reason", f"benchmark-mem-{i}"),)),
            expected_head=head,
            actor_signature=None,
            aggregate_id=f"agg-mem-{i}",
        )
        res = cp._submit_internal(cmd)
        assert res.disposition == RuntimeDisposition.APPLIED
        head = res.new_head.hash

    _current_bytes, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    store.close()

    peak_mb = peak_bytes / (1024 * 1024)
    # Target is <= 1024 MB; Python test process should use less than 200 MB
    assert peak_mb < 200.0, f"Peak memory usage exceeded 200MB ceiling: {peak_mb:.2f} MB"


def test_perf_contracts_fail_on_injected_quadratic_read_regression(tmp_path):
    """Injected O(N^2) regression on state reads must fail the read complexity contract."""

    class QuadraticReadStore(SQLiteEventStore):
        def _load_canonical_state(self, workspace_id: str):
            state = super()._load_canonical_state(workspace_id)
            seq = state.event_sequence
            for i in range(seq * seq * 30):
                digest("sclass/quadratic-probe/v1", i)
            return state

    baseline_dir = tmp_path / "read_ok"
    baseline_dir.mkdir(parents=True, exist_ok=True)
    test_perf_state_read_complexity_contract(baseline_dir)

    reg_dir = tmp_path / "read_quad"
    reg_dir.mkdir(parents=True, exist_ok=True)
    with pytest.raises(AssertionError, match="exceeded linear bound"):
        test_perf_state_read_complexity_contract(reg_dir, store_cls=QuadraticReadStore)


def test_perf_contracts_fail_on_injected_quadratic_commit_regression(tmp_path):
    """Injected O(k^2) regression inside _submit_internal must fail the commit complexity contract."""

    class QuadraticCommitPlane(SClassControlPlane):
        def _submit_internal(self, command: Command):
            res = super()._submit_internal(command)
            if res.new_head is not None:
                seq = res.new_head.sequence
                for i in range(seq * seq * 250):
                    digest("sclass/quadratic-commit-probe/v1", i)
            return res

    baseline_dir = tmp_path / "commit_ok"
    baseline_dir.mkdir(parents=True, exist_ok=True)
    test_perf_event_append_and_commit_complexity_contract(baseline_dir)

    reg_dir = tmp_path / "commit_quad"
    reg_dir.mkdir(parents=True, exist_ok=True)
    with pytest.raises(AssertionError, match="exceeded complexity contract"):
        test_perf_event_append_and_commit_complexity_contract(reg_dir, plane_cls=QuadraticCommitPlane)
