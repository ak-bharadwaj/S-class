#!/usr/bin/env python3
"""Repro for MF-03a (E-RUN-2) & Addendum D (E-RUN-3): cancel without PID never reports EXITED; on_spawn supported.
Exit codes: 0 = fixed, 1 = defect reproduced, 2 = unexpected error.
"""
from __future__ import annotations

import inspect
import pathlib
import sys

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
for _p in (REPO_ROOT, REPO_ROOT / "10-CONFORMANCE", REPO_ROOT / "20-RUNTIME", REPO_ROOT / "src"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))


def main() -> int:
    try:
        import sclass_runtime_v6_0_1 as R
        import sclass_semantics_v6_0_1 as S

        w = R.SubprocessWorker()
        w.cancel("req-nopid", "test")
        hb = w.heartbeat("req-nopid")
        if hb is S.WorkerHealth.EXITED:
            print("DEFECT MF-03a: heartbeat reported EXITED for cancel with no registered PID")
            return 1
        if "req-nopid" in w._cancelled_requests:
            print("DEFECT MF-03a: unconfirmed cancel entered _cancelled_requests")
            return 1
        sig = inspect.signature(R.LinuxExecutionBoundary._run_from_gate)
        if "on_spawn" not in sig.parameters:
            print("DEFECT E-RUN-3: LinuxExecutionBoundary._run_from_gate lacks on_spawn parameter")
            return 1
        print(f"FIXED MF-03a/E-RUN-3: no-PID heartbeat={hb.value}, on_spawn present")
        return 0
    except Exception as exc:
        print(f"ERROR MF-03a/E-RUN-3: {type(exc).__name__}: {exc}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
