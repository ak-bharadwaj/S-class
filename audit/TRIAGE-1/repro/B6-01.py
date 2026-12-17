#!/usr/bin/env python3
from __future__ import annotations
import sys
from pathlib import Path
REPO = Path(__file__).resolve().parents[3]
for _p in reversed((REPO / "src", REPO / "10-CONFORMANCE", REPO / "20-RUNTIME", REPO, REPO / "tools", REPO / "tests/block2")):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import tempfile, shutil
import sclass_runtime_v6_0_1 as R
import sclass_semantics_v6_0_1 as S
from sclass.workers.harness import PatchAgentWorker, WorkerLifecycleState
from sclass.client import SClassClient
from tests.helpers.client_helpers import submit_signed_test_intent
from tests.workers.test_worker_harness import _make_sample_authorized_request

ws = Path(tempfile.mkdtemp(prefix="repro_b601_"))
try:
    # Check 1: direct PatchAgentWorker bypass via boundary._gate_capability
    b = R.LinuxExecutionBoundary(ws)
    w = PatchAgentWorker(boundary=b)
    req = _make_sample_authorized_request(fencing_token=100, filesystem_accesses=(S.FsAccess("d.py", S.FsMode.WRITE),))
    ctx = S.BoundaryContext("b1", S.IsolationLevel.PROCESS, "h1", 100)
    h = R.LocalWorkspaceSnapshotHandle(ws, "ws1", "snap-1", 100)
    work, rec = w.execute_with_lifecycle(req, ctx, h, argv=[sys.executable, "-c", "print('DIRECT_BYPASS_OK')"], allow_write=True, write_paths=("d.py",))
    direct_bypass = (rec.state == WorkerLifecycleState.COMPLETED and work is not None and w._last_result is not None and w._last_result.returncode == 0)

    # Check 2: public SClassClient.run_autonomous_cycle -> ReferenceExecutionGate.execute_worker_with_gate skips ExecutionGate.execute()
    client = SClassClient.connect(str(ws / "sc.sqlite"))
    try:
        submit_signed_test_intent(client, "implement app.py", workspace_id="ws1")
        awr = _make_sample_authorized_request(fencing_token=100, filesystem_accesses=(S.FsAccess("app.py", S.FsMode.WRITE),))
        client.run_autonomous_cycle(
            workspace_id="ws1", workspace_dir=str(ws), boundary=b,
            state_binding=awr.proposal.state_binding, request_content_digest=awr.state_binding_digest,
            context_digest=awr.state_binding_digest, authorized_request=awr,
            patch_generator=lambda _1, _2: {"app.py": "x = 42\n"},
        )
        client_bypass = (ws / "app.py").exists()
    finally:
        client.close()

    print(f"B6-01 direct_patch_worker_bypass={direct_bypass} client_run_autonomous_bypass={client_bypass}")
    sys.exit(1 if (direct_bypass or client_bypass) else 0)
finally:
    shutil.rmtree(ws, ignore_errors=True)
