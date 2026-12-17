#!/usr/bin/env python3
from __future__ import annotations
import sys
from pathlib import Path
REPO = Path(__file__).resolve().parents[3]
for _p in reversed((REPO / "src", REPO / "10-CONFORMANCE", REPO / "20-RUNTIME", REPO, REPO / "tools", REPO / "tests/block2")):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import os, signal, subprocess
import sclass_semantics_v6_0_1 as S
from sclass.reference_impl.worker import ReferenceWorker

p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(10)"], start_new_session=False)
try:
    prof = S.WorkerProfile("ref", S.WorkerKind.SUBPROCESS, (), None, S.IsolationLevel.PROCESS)
    rw = ReferenceWorker(prof)
    rw.register_pid("r2", p.pid)
    rw.cancel("r2", "test")
    hb = rw.heartbeat("r2")
    alive = (p.poll() is None)
    rw.cancel("r-nopid", "test")
    hb_nopid = rw.heartbeat("r-nopid")
    print(f"MF-03b ReferenceWorker killpg_nonleader_hb={hb.value} os_alive={alive} nopid_hb={hb_nopid.value}")
    sys.exit(1 if (hb_nopid == S.WorkerHealth.EXITED or (hb == S.WorkerHealth.EXITED and alive)) else 0)
finally:
    os.kill(p.pid, signal.SIGKILL)
    p.wait()
