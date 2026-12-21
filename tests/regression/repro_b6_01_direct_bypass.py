#!/usr/bin/env python3
"""Repro for B6-01: direct PatchAgentWorker bypass without ExecutionGate capability.
Exit codes: 0 = fixed, 1 = defect reproduced, 2 = unexpected error.
"""
from __future__ import annotations

import pathlib
import sys
import tempfile

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
for _p in (REPO_ROOT, REPO_ROOT / "10-CONFORMANCE", REPO_ROOT / "20-RUNTIME", REPO_ROOT / "src", REPO_ROOT / "tools"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))


def main() -> int:
    try:
        import sclass_runtime_v6_0_1 as R
        import sclass_semantics_v6_0_1 as S
        from sclass.workers.harness import PatchAgentWorker
        from tests.workers.test_worker_harness import _make_sample_authorized_request

        with tempfile.TemporaryDirectory() as td:
            tp = pathlib.Path(td)
            b = R.LinuxExecutionBoundary(tp)
            w = PatchAgentWorker(boundary=b)
            w.stage_file_mutation("d.py", "x = 1\n")
            req = _make_sample_authorized_request(
                fencing_token=100,
                filesystem_accesses=(S.FsAccess("d.py", S.FsMode.WRITE),),
            )
            ctx = S.BoundaryContext("b1", S.IsolationLevel.PROCESS, "h1", 100)
            h = R.LocalWorkspaceSnapshotHandle(tp, "ws1", "snap-1", 100)
            try:
                w.execute_with_lifecycle(
                    req, ctx, h,
                    argv=[sys.executable, "-c", "print('DIRECT_BYPASS_OK')"],
                    allow_write=True,
                    write_paths=("d.py",),
                )
            except PermissionError as exc:
                if "authentic ExecutionGate capability" in str(exc) and not (tp / "d.py").exists():
                    print(f"FIXED B6-01: direct bypass rejected ({exc})")
                    return 0
                print(f"DEFECT B6-01: unexpected PermissionError or file written: {exc}")
                return 1
            print("DEFECT B6-01: direct bypass succeeded without ExecutionGate capability")
            return 1
    except Exception as exc:
        print(f"ERROR B6-01: {type(exc).__name__}: {exc}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
