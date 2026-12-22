#!/usr/bin/env python3
"""PR-G Revert-Mutant Verification Tool (sound baseline + rc==1 failed>0 rule)."""
from __future__ import annotations

import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from typing import Tuple

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
COPY_DIRS = ("src", "tests", "tools", "10-CONFORMANCE", "20-RUNTIME", "product", "governance", "docs")
EXPECTED_REVERT_MUTANTS = 15


@dataclass(frozen=True)
class RevertMutant:
    mutant_id: str
    rel_path: str
    old_text: str
    new_text: str
    test_target: str
    description: str


MUTANTS: Tuple[RevertMutant, ...] = (
    RevertMutant(
        "PRG-RM01",
        "src/sclass/workers/harness.py",
        "        if _gate_capability is None or self._boundary is None:\n"
        '            raise PermissionError("PatchAgentWorker requires authentic ExecutionGate capability; direct boundary execution is prohibited")',
        "        _gate_capability = _gate_capability if _gate_capability is not None else getattr(self._boundary, '_gate_capability', None)",
        "tests/remediation/test_pr_g_state_truth_and_gate.py::test_b601_direct_patch_agent_worker_bypass_rejected",
        "Re-introduce direct boundary._gate_capability bypass in PatchAgentWorker.execute",
    ),
    RevertMutant(
        "PRG-RM02",
        "src/sclass/client.py",
        "        gate.execute(\n"
        "            req,\n"
        "            worker=worker,\n"
        "            argv=exec_argv,\n"
        "            allow_write=bool(all_paths),\n"
        "            allow_network=False,\n"
        "        )",
        "        from sclass.reference_impl.gate import ReferenceExecutionGate\n"
        "        handle = LocalWorkspaceSnapshotHandle(ws_path, workspace_id, 'snap-1', 100)\n"
        "        bctx = S.BoundaryContext('boundary-1', S.IsolationLevel.PROCESS, handle.handle_id, 100)\n"
        "        rg = ReferenceExecutionGate(gate.boundary, self.control_plane)\n"
        "        rg.execute_worker_without_retry(worker, req, bctx, handle, _gate_capability=gate._gate_capability, write_paths=all_paths, filesystem_accesses=req.requested_effect.filesystem)",
        "tests/remediation/test_pr_g_state_truth_and_gate.py::test_b601_client_run_autonomous_cycle_rejects_forged_request",
        "Re-introduce ReferenceExecutionGate bypass in SClassClient.run_autonomous_cycle",
    ),
    RevertMutant(
        "PRG-RM03",
        "src/sclass/reference_impl/gate.py",
        "        return self.execute(\n"
        "            request,\n"
        "            worker=worker_instance,\n"
        "            argv=argv,\n"
        "            allow_write=allow_write,\n"
        "            allow_network=allow_network,\n"
        "            env=env,\n"
        "            timeout_ms=timeout_ms,\n"
        "            max_output_bytes=max_output_bytes,\n"
        "        )",
        "        return self.execute_worker_without_retry(worker_instance, request, ctx, handle, _gate_capability=self._gate_capability, **kwargs)",
        "tests/remediation/test_pr_g_state_truth_and_gate.py::test_b601_reference_gate_execute_worker_with_gate_enforces_preflight",
        "Re-introduce preflight bypass in ReferenceExecutionGate.execute_worker_with_gate",
    ),
    RevertMutant(
        "PRG-RM04",
        "src/sclass/workers/harness.py",
        "                # Do NOT mark CANCELLED or add to _cancelled_requests when kill failed (G1).\n"
        "                prev_state = rec.state if rec is not None else WorkerLifecycleState.RUNNING\n"
        "                self._set_lifecycle(\n"
        "                    request_id,\n"
        "                    prev_state,\n"
        "                    error_detail=err_msg,\n"
        "                )\n"
        "                return",
        "                self._cancelled_requests.add(request_id)\n"
        "                self._set_lifecycle(request_id, WorkerLifecycleState.CANCELLED, error_detail=err_msg)\n"
        "                return",
        "tests/remediation/test_pr_g_state_truth_and_gate.py::test_g1_harness_cancel_kill_failure_stays_non_terminal_and_unresponsive",
        "Re-introduce G1 false CANCELLED/EXITED on boundary.kill exception",
    ),
    RevertMutant(
        "PRG-RM05",
        "20-RUNTIME/sclass_runtime_v6_0_1.py",
        "    def cancel(self, request_id: str, reason: str) -> None:\n"
        "        self._cancel_requested.add(request_id)\n"
        "        entry = self._running_pids.get(request_id)",
        "    def cancel(self, request_id: str, reason: str) -> None:\n"
        "        self._cancelled_requests.add(request_id)\n"
        "        entry = self._running_pids.get(request_id)",
        "tests/remediation/test_pr_g_state_truth_and_gate.py::test_g1_guarded_subprocess_worker_unverified_starttime_not_exited",
        "Re-introduce premature _cancelled_requests mutation in SubprocessWorker.cancel (E-RUN-2)",
    ),
    RevertMutant(
        "PRG-RM06",
        "src/sclass/reference_impl/worker.py",
        "        # No PID was registered: cannot prove process absence -> never report EXITED (MF-03b).\n"
        "        return WorkerHealth.ALIVE",
        "        if request_id in self._cancel_requested:\n"
        "            return WorkerHealth.EXITED\n"
        "        return WorkerHealth.ALIVE",
        "tests/remediation/test_pr_g_state_truth_and_gate.py::test_mf03b_reference_worker_nonleader_kill_and_nopid_not_exited",
        "Re-introduce MF-03b no-PID EXITED short-circuit in ReferenceWorker.heartbeat",
    ),
    RevertMutant(
        "PRG-RM07",
        "src/sclass/workspace/worktrees.py",
        "        if not self.is_git_repo():\n"
        "            _try_rmtree()\n"
        "            return not target_path.exists()",
        "        if not self.is_git_repo():\n"
        "            shutil.rmtree(target_path, ignore_errors=True)\n"
        "            return True",
        "tests/remediation/test_pr_g_state_truth_and_gate.py::test_mf03c_worktree_remove_returns_false_when_dir_still_exists",
        "Re-introduce MF-03c ignore_errors=True return True in WorktreeManager.remove_worktree",
    ),
    RevertMutant(
        "X1-RM01",
        "20-RUNTIME/sclass_runtime_v6_0_1.py",
        "        if request.request_id in self._cancelled_requests or request.request_id in self._cancel_requested:\n"
        '            raise PermissionError("execution request was cancelled")\n'
        "        if argv is None:\n"
        '            specs = getattr(request.requested_effect, "subprocess", ()) if request.requested_effect else ()\n'
        "            if not specs:\n"
        '                raise ValueError("no subprocess spec provided for execution")\n'
        '            raise ValueError("argv must be provided or derived")\n'
        "        if request.request_id in self._cancelled_requests or request.request_id in self._cancel_requested:\n"
        '            raise PermissionError("execution request was cancelled")',
        "        if request.request_id in self._cancelled_requests:\n"
        '            raise PermissionError("execution request was cancelled")\n'
        "        if argv is None:\n"
        '            specs = getattr(request.requested_effect, "subprocess", ()) if request.requested_effect else ()\n'
        "            if not specs:\n"
        '                raise ValueError("no subprocess spec provided for execution")\n'
        '            raise ValueError("argv must be provided or derived")',
        "tests/remediation/test_x1_kernel_erun2_esem3.py::test_erun2_cancel_before_start_refuses_execute_and_never_invokes_boundary",
        "Drop _cancel_requested check in SubprocessWorker.execute (E-RUN-2)",
    ),
    RevertMutant(
        "X1-RM02",
        "20-RUNTIME/sclass_runtime_v6_0_1.py",
        "        if request.request_id in self._cancel_requested:\n"
        "            entry = self._running_pids.get(request.request_id)\n"
        "            if entry is not None:\n"
        "                self._kill_and_confirm(request.request_id, entry)\n"
        "            elif result.process_id:\n"
        "                self._kill_and_confirm(request.request_id, (result.process_id, result.process_start_time_ns))\n"
        "            if request.request_id not in self._cancelled_requests:\n"
        "                if request.request_id not in self._cancel_errors:\n"
        "                    self._cancel_errors[request.request_id] = (\n"
        '                        "cancellation requested during launch but process absence not confirmed"\n'
        "                    )\n"
        "                raise BoundaryUnavailable(self._cancel_errors[request.request_id])\n"
        '            raise PermissionError("execution request was cancelled")',
        "        pass",
        "tests/remediation/test_x1_kernel_erun2_esem3.py::test_erun2_cancel_during_launch_kills_process_and_confirms_absence",
        "Drop post-launch _cancel_requested confirmed kill check in SubprocessWorker.execute (E-RUN-2)",
    ),
    RevertMutant(
        "X1-RM03",
        "20-RUNTIME/sclass_runtime_v6_0_1.py",
        "            if request_id in self._cancel_requested:\n"
        "                # Pending cancel with no registered PID and not yet started: never report EXITED.\n"
        "                return WorkerHealth.ALIVE",
        "            if request_id in self._cancel_requested:\n"
        "                return WorkerHealth.EXITED",
        "tests/remediation/test_x1_kernel_erun2_esem3.py::test_erun2_cancel_before_start_refuses_execute_and_never_invokes_boundary",
        "Return EXITED for _cancel_requested without confirmation in SubprocessWorker.heartbeat (E-RUN-2)",
    ),
    RevertMutant(
        "X1-RM04",
        "20-RUNTIME/sclass_runtime_v6_0_1.py",
        "        for _ in range(20):\n"
        "            if self._is_pid_confirmed_absent(pid):\n"
        "                self._cancel_errors.pop(request_id, None)\n"
        "                self._cancelled_requests.add(request_id)\n"
        "                return\n"
        "            time.sleep(0.01)",
        "        self._cancel_errors.pop(request_id, None)\n"
        "        self._cancelled_requests.add(request_id)\n"
        "        return",
        "tests/remediation/test_x1_kernel_erun2_esem3.py::test_erun2_cancel_during_launch_kills_process_and_confirms_absence",
        "Mark _cancelled_requests confirmed after signal without polling OS absence (E-RUN-2)",
    ),
    RevertMutant(
        "X4-RM01",
        "20-RUNTIME/sclass_runtime_v6_0_1.py",
        "                if on_spawn is not None:\n"
        "                    try:\n"
        "                        on_spawn(proc.pid, process_start_time_ns)\n"
        "                    except BaseException:\n"
        "                        _kill_group(proc.pid, process_start_time_ns)\n"
        "                        _reap_popen_child(proc)\n"
        "                        raise",
        "                if on_spawn is not None:\n"
        "                    on_spawn(proc.pid, process_start_time_ns)",
        "tests/remediation/test_x4_midrun_cancel.py::test_erun3_on_spawn_exception_kills_and_reaps_child",
        "Drop try/except kill+reap around on_spawn in LinuxExecutionBoundary._run_from_gate (E-RUN-3)",
    ),
    RevertMutant(
        "X3F2-RM01",
        "src/sclass/product/registry_adapters.py",
        "        if kernel_err_reason is not None or res.combined != \"SATISFIED\":",
        "        if False:",
        "tests/remediation/test_x3_f2_pd_f5_005_and_parity.py::test_f5_t5a_t5b_t5c_through_registry_evaluate",
        "Return res.product_gate unconditionally in PD-F5-005 (discard kernel composition result)",
    ),
    RevertMutant(
        "X3F2-RM02",
        "src/sclass/product/registry_adapters.py",
        "        has_kd = \"kernel_decision\" in evidence",
        "        has_kd = False",
        "tests/remediation/test_x3_f2_pd_f5_005_and_parity.py::test_pd_f5_005_both_keys_agreement_disagreement_and_missing_both",
        "Ignore kernel_decision key when checking PD-F5-005 agreement/readability",
    ),
    RevertMutant(
        "X3F2-RM03",
        "src/sclass/product/gate_evaluator.py",
        "    if type(value) is str:\n"
        "        if value in _KERNEL_ALLOW_STRINGS:\n"
        "            return \"ALLOW\"\n"
        "        if value in _KERNEL_DENY_STRINGS:\n"
        "            return \"DENY\"",
        "    if type(value) is str:\n"
        "        up = value.upper()\n"
        "        if up in _KERNEL_ALLOW_STRINGS:\n"
        "            return \"ALLOW\"\n"
        "        if up in _KERNEL_DENY_STRINGS:\n"
        "            return \"DENY\"",
        "tests/remediation/test_x3_f2_pd_f5_005_and_parity.py::test_pd_f5_005_rejects_every_non_allow_value_and_subclass",
        "Accept lowercase kernel decision strings via value.upper() in _classify_kernel_value",
    ),
)


def _parse_counts(output: str) -> Tuple[int, int, int]:
    passed = failed = errors = 0
    for m in re.finditer(r"(\d+)\s+passed", output):
        passed = int(m.group(1))
    for m in re.finditer(r"(\d+)\s+failed", output):
        failed = int(m.group(1))
    for m in re.finditer(r"(\d+)\s+errors?", output):
        errors = int(m.group(1))
    return passed, failed, errors


def _run_pytest(cwd: pathlib.Path, target: str) -> Tuple[int, int, int, int]:
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join(
        str(cwd / p) for p in ("src", "10-CONFORMANCE", "20-RUNTIME", "tools", "tests/block2", ".")
    )
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", target],
        cwd=str(cwd),
        env=env,
        capture_output=True,
        text=True,
    )
    passed, failed, errors = _parse_counts(proc.stdout + "\n" + proc.stderr)
    return proc.returncode, passed, failed, errors


def main() -> int:
    assert len(MUTANTS) == EXPECTED_REVERT_MUTANTS
    print(f"EXPECTED_REVERT_MUTANTS={EXPECTED_REVERT_MUTANTS}")

    targets = sorted({m.test_target for m in MUTANTS})
    for t in targets:
        rc, p, f, e = _run_pytest(REPO_ROOT, t)
        print(f"BASELINE {t}: rc={rc} passed={p} failed={f} errors={e}")
        if rc != 0 or p < 1:
            print(f"INVALID_BASELINE for {t}")
            return 2

    killed = survived = invalid = 0
    with tempfile.TemporaryDirectory(prefix="prg_mut_") as td:
        work = pathlib.Path(td) / "repo"
        work.mkdir()
        for d in COPY_DIRS:
            src_d = REPO_ROOT / d
            if src_d.exists():
                shutil.copytree(src_d, work / d)

        for m in MUTANTS:
            fpath = work / m.rel_path
            orig = fpath.read_text(encoding="utf-8")
            occ = orig.count(m.old_text)
            if occ != 1:
                print(f"{m.mutant_id} | INVALID | occurrences={occ} in {m.rel_path}")
                invalid += 1
                continue
            fpath.write_text(orig.replace(m.old_text, m.new_text, 1), encoding="utf-8")
            try:
                rc, p, f, e = _run_pytest(work, m.test_target)
            finally:
                fpath.write_text(orig, encoding="utf-8")
            if rc == 1 and f > 0 and e == 0:
                status = "KILLED"
                killed += 1
            elif rc == 0:
                status = "SURVIVED"
                survived += 1
            else:
                status = "INVALID"
                invalid += 1
            print(f"{m.mutant_id} | {status} | rc={rc} passed={p} failed={f} errors={e}")

    print(f"SUMMARY | Total={len(MUTANTS)} | Killed={killed} | Survived={survived} | Invalid={invalid}")
    return 0 if (killed == EXPECTED_REVERT_MUTANTS and survived == 0 and invalid == 0) else 1


if __name__ == "__main__":
    raise SystemExit(main())
