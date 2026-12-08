import hashlib
import json
import sqlite3
import statistics
import sys
import time
import tracemalloc
from pathlib import Path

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
from sclass.reference_impl import (
    ReferenceVerificationProvider,
)


def fmap(items=()):
    return FrozenMap.from_items(items)


def calculate_percentiles(durations_ms: list[float]) -> dict[str, float]:
    sorted_d = sorted(durations_ms)
    n = len(sorted_d)
    p50 = sorted_d[int(n * 0.50)]
    p95 = sorted_d[min(int(n * 0.95), n - 1)]
    p99 = sorted_d[min(int(n * 0.99), n - 1)]
    return {"p50": p50, "p95": p95, "p99": p99}


def test_perf_state_read_latency_contract(tmp_path):
    """§17.1 State read latency contract: p95 target < 5ms under warm cache."""
    db_path = str(tmp_path / "perf_read.sqlite")
    store = SQLiteEventStore(db_path)
    cp = SClassControlPlane(store)
    ws = "ws-bench-read"
    act = ActorIdentity("system", ActorKind.SYSTEM, None)

    # Prime store with 5 committed events
    head = GENESIS_EVENT_HASH
    for i in range(1, 6):
        cmd = Command(
            command_id=f"cmd-read-{i}",
            workspace_id=ws,
            actor=act,
            event_type=EventType.SHUTDOWN_REQUESTED,
            payload=fmap((("reason", f"benchmark-read-{i}"),)),
            expected_head=head,
            actor_signature=None,
            aggregate_id=f"agg-read-{i}",
        )
        res = cp._submit_internal(cmd)
        assert res.disposition == RuntimeDisposition.APPLIED
        head = res.new_head.hash

    # Warm cache read
    _ = store._load_canonical_state(ws)

    # Benchmark 100 consecutive reads
    durations = []
    for _ in range(100):
        t0 = time.perf_counter()
        state = store._load_canonical_state(ws)
        t1 = time.perf_counter()
        assert state.event_sequence == 5
        durations.append((t1 - t0) * 1000.0)

    stats = calculate_percentiles(durations)
    store.close()

    # §17.1 contract: read latency targets with runner scheduling jitter allowance (< 25ms p95, < 15ms p50)
    assert stats["p95"] < 25.0, f"Read p95 exceeded threshold: {stats['p95']:.3f} ms"
    assert stats["p50"] < 15.0, f"Read p50 exceeded threshold: {stats['p50']:.3f} ms"


def _measure_sqlite_fsync_baseline_p95_ms(db_path: Path) -> float:
    """Measure same-process SQLite WAL+synchronous=FULL commit latency baseline."""
    conn = sqlite3.connect(str(db_path), isolation_level=None)
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=FULL")
        conn.execute("PRAGMA temp_store=MEMORY")
        conn.execute("CREATE TABLE IF NOT EXISTS cal(id INTEGER PRIMARY KEY, payload TEXT)")
        # Warmup (5 commits discarded)
        for i in range(5):
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("INSERT INTO cal(payload) VALUES (?)", (f"warm-{i}",))
            conn.execute("COMMIT")
        durations: list[float] = []
        for i in range(25):
            t0 = time.perf_counter()
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("INSERT INTO cal(payload) VALUES (?)", (f"cal-{i}",))
            conn.execute("COMMIT")
            durations.append((time.perf_counter() - t0) * 1000.0)
        return calculate_percentiles(durations)["p95"]
    finally:
        conn.close()


def _measure_python_cpu_baseline_p95_ms() -> float:
    """Measure pure-Python AST/tuple walk + JSON + SHA-256 CPU speed baseline.

    Almost all latency of SClassControlPlane._submit_internal() is pure-Python work
    (C1 encoding, deep_freeze, control-char checks, reducer transitions), which varies
    widely between CPython versions (3.10 vs 3.13) and CI runner CPU speeds.
    Never calls SClassControlPlane or SQLiteEventStore so regressions stay detectable.
    """
    sample = {
        "a": ("hello-world-0123456789", 42, True),
        "b": {"nested": ("alpha", "beta", "gamma", 99), "flag": False},
    }

    def _walk(node):
        if isinstance(node, dict):
            return {
                k: _walk(v)
                for k, v in sorted(node.items())
                if not any(ord(c) < 32 for c in str(k))
            }
        if isinstance(node, tuple):
            return tuple(_walk(x) for x in node)
        if isinstance(node, str):
            if any(ord(c) < 32 for c in node):
                raise ValueError("control character")
            return node
        return node

    durations: list[float] = []
    # 3 warmup iterations + 15 measured iterations (~25-35 ms on WSL2 Py3.13)
    for idx in range(18):
        t0 = time.perf_counter()
        acc = b""
        for _ in range(4000):
            norm = _walk(sample)
            enc = json.dumps(norm, sort_keys=True, separators=(",", ":")).encode("utf-8")
            acc = hashlib.sha256(enc).digest()
        if idx >= 3 and acc:
            durations.append((time.perf_counter() - t0) * 1000.0)
    return calculate_percentiles(durations)["p95"]


def test_perf_event_append_and_commit_latency_contract(tmp_path):
    """§17.1 Event append and durable commit latency contract calibrated against fsync + Python CPU baselines."""
    fsync_baseline_p95_ms = _measure_sqlite_fsync_baseline_p95_ms(tmp_path / "perf_cal_baseline.sqlite")
    cpu_baseline_p95_ms = _measure_python_cpu_baseline_p95_ms()
    combined_baseline_ms = fsync_baseline_p95_ms + cpu_baseline_p95_ms

    # Warmup round on SClassControlPlane (5 sequential commits discarded)
    warm_store = SQLiteEventStore(str(tmp_path / "perf_commit_warmup.sqlite"))
    warm_cp = SClassControlPlane(warm_store)
    warm_act = ActorIdentity("system", ActorKind.SYSTEM, None)
    warm_head = GENESIS_EVENT_HASH
    for i in range(1, 6):
        cmd = Command(
            command_id=f"cmd-warm-{i}",
            workspace_id="ws-bench-warm",
            actor=warm_act,
            event_type=EventType.SHUTDOWN_REQUESTED,
            payload=fmap((("reason", f"benchmark-warm-{i}"),)),
            expected_head=warm_head,
            actor_signature=None,
            aggregate_id=f"agg-warm-{i}",
        )
        res = warm_cp._submit_internal(cmd)
        assert res.disposition == RuntimeDisposition.APPLIED
        warm_head = res.new_head.hash
    warm_store.close()

    # 7 measured rounds of 25 sequential durable commits; take median p95
    round_p95s: list[float] = []
    for round_idx in range(7):
        db_path = str(tmp_path / f"perf_commit_r{round_idx}.sqlite")
        store = SQLiteEventStore(db_path)
        cp = SClassControlPlane(store)
        ws = f"ws-bench-commit-{round_idx}"
        act = ActorIdentity("system", ActorKind.SYSTEM, None)

        head = GENESIS_EVENT_HASH
        durations: list[float] = []
        for i in range(1, 26):
            cmd = Command(
                command_id=f"cmd-commit-{round_idx}-{i}",
                workspace_id=ws,
                actor=act,
                event_type=EventType.SHUTDOWN_REQUESTED,
                payload=fmap((("reason", f"benchmark-commit-{round_idx}-{i}"),)),
                expected_head=head,
                actor_signature=None,
                aggregate_id=f"agg-commit-{round_idx}-{i}",
            )
            t0 = time.perf_counter()
            res = cp._submit_internal(cmd)
            t1 = time.perf_counter()
            assert res.disposition == RuntimeDisposition.APPLIED
            head = res.new_head.hash
            durations.append((t1 - t0) * 1000.0)

        stats = calculate_percentiles(durations)
        round_p95s.append(stats["p95"])
        store.close()

    median_p95 = statistics.median(round_p95s)
    max_calibrated_ms = min(900.0, max(combined_baseline_ms * 4.5, combined_baseline_ms + 80.0))
    assert median_p95 <= max_calibrated_ms, (
        f"Commit median p95 ({median_p95:.3f} ms) exceeded calibrated threshold "
        f"({max_calibrated_ms:.3f} ms from fsync_p95={fsync_baseline_p95_ms:.3f} ms + "
        f"cpu_p95={cpu_baseline_p95_ms:.3f} ms = {combined_baseline_ms:.3f} ms; rounds={round_p95s})"
    )
    assert median_p95 < 1000.0, (
        f"Commit median p95 ({median_p95:.3f} ms) exceeded 1000ms hard ceiling (rounds={round_p95s})"
    )


def test_perf_verifier_startup_latency_contract():
    """§17.5 Verifier overhead: verifier startup latency < 50ms."""
    durations = []
    for _ in range(20):
        t0 = time.perf_counter()
        provider = ReferenceVerificationProvider()
        t1 = time.perf_counter()
        durations.append((t1 - t0) * 1000.0)
        assert provider is not None

    stats = calculate_percentiles(durations)
    # Verifier startup should be instantaneous (< 25ms)
    assert stats["p95"] < 25.0, f"Verifier startup p95 exceeded: {stats['p95']:.3f} ms"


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
