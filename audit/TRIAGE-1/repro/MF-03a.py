#!/usr/bin/env python3
from __future__ import annotations
import sys
from pathlib import Path
REPO = Path(__file__).resolve().parents[3]
for _p in reversed((REPO / "src", REPO / "10-CONFORMANCE", REPO / "20-RUNTIME", REPO, REPO / "tools", REPO / "tests/block2")):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import os, signal, subprocess, tempfile, shutil
import sclass_runtime_v6_0_1 as R
import sclass_semantics_v6_0_1 as S

ws = Path(tempfile.mkdtemp(prefix="repro_mf03a_"))
try:
    b = R.LinuxExecutionBoundary(ws)
    w = R.SubprocessWorker(b)
    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(10)"])
    try:
        w._running_pids["r1"] = (p.pid, None)
        try:
            w.cancel("r1", "test")
        except PermissionError as exc:
            err = exc
        hb = w.heartbeat("r1")
        alive = (p.poll() is None)
        print(f"MF-03a SubprocessWorker heartbeat={hb.value} os_alive={alive} err={err}")
        sys.exit(1 if (hb == S.WorkerHealth.EXITED and alive) else 0)
    finally:
        os.kill(p.pid, signal.SIGKILL)
        p.wait()
finally:
    shutil.rmtree(ws, ignore_errors=True)
