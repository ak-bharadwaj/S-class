#!/usr/bin/env python3
from __future__ import annotations
import sys
from pathlib import Path
REPO = Path(__file__).resolve().parents[3]
for _p in reversed((REPO / "src", REPO / "10-CONFORMANCE", REPO / "20-RUNTIME", REPO, REPO / "tools", REPO / "tests/block2")):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import tempfile, shutil
from sclass.workspace.worktrees import WorktreeManager

tmp = Path(tempfile.mkdtemp(prefix="repro_mf03c_"))
try:
    repo = tmp / "repo"
    wt_dir = repo / ".agents" / "worktrees" / "t1"
    wt_dir.mkdir(parents=True)
    (wt_dir / "locked.txt").write_text("hi", encoding="utf-8")
    wt_dir.chmod(0o555)
    try:
        mgr = WorktreeManager(repo)
        ret = mgr.remove_worktree("t1")
        still_there = wt_dir.exists()
        print(f"MF-03c WorktreeManager.remove_worktree_returned={ret} dir_still_exists={still_there}")
        sys.exit(1 if (ret is True and still_there) else 0)
    finally:
        wt_dir.chmod(0o755)
finally:
    shutil.rmtree(tmp, ignore_errors=True)
