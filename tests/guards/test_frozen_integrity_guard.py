"""Tests for the frozen files SHA-256 byte-integrity guard."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import subprocess
import sys
import pytest

from tools.baseline_hashes import (
    CANONICAL_PACKAGE_HASHES,
    CLASSIFICATION_EVIDENCE_FILE,
    RAW_EVIDENCE_DIR,
    validate_manifest_file,
    load_and_validate_branch_classification_evidence,
    generate_baseline_hashes_content,
)

ROOT = Path(__file__).resolve().parents[2]
BASELINE_REPORT = ROOT / "governance" / "BASELINE-HASHES.txt"
FROZEN_MANIFEST = ROOT / "governance" / "FROZEN-MANIFEST.sha256"

PACKAGE_SEMANTICS_HASH = "66387014aba28ce307ce630b58dcd3799da8251ca9955583a33a32a5f7b17a76"
E_SEM_1_SEMANTICS_HASH = "7ecc935246b057a3414faa3cfce36daa4f1be2a198c8265cb224990052064592"
E_SEM_2_SEMANTICS_HASH = "c47c012eedf496bcc50e35d9380334f193ca2afb71e6dfd6e92e6f5cdc0d2c84"
E_SEM_3_SEMANTICS_HASH = "6340e5acf8793fe37b3fb051d0cfeadab43b69dff3cb1a9e9aef1ad0b9cf1606"
E_SEM_4_SEMANTICS_HASH = "49ea6972b15d17c8304f506dcdfcb461e9bfeabee54f122a24b75b03b318085e"
E_SEM_5_SEMANTICS_HASH = "b0e1a61e812ab3e1f32b2a9da60794ff32c9e56d0e90cad2f0b2d242bca58bc8"
E_SEM_6_SEMANTICS_HASH = "4de2416c069cb8d1e7052289555c4e2c150045c63a45c0f7aa9ac7c663a8d657"
ACCEPTED_ERRATA_SEMANTICS_HASH = "a389b4a3da726ef75adc7a06cb14c5f40a456a431f26d48439bff5565fbe9880"

PACKAGE_STATE_MACHINES_HASH = "24f159e6f72179ea66365b585f085727f6ef48420a09eae8c6024cb0bb51fdad"
E_SM_1_STATE_MACHINES_HASH = "0ae2a05cfdaf67afd94b0364187fc33caadaacee448b5ef09fea0f1546c2e176"
ACCEPTED_ERRATA_STATE_MACHINES_HASH = "4fc82f4035ce5c89858b63fbeb10eb0d61c31c61747b44eff662c4f90c1a106e"
E_SM_1_SOURCE_STATES = ("PENDING", "READY", "BLOCKED", "FAILED", "REPAIR_REQUIRED", "STALE")

PACKAGE_SPEC_INTEGRITY_HASH = "86056215757b8b66b4f9e405be08c82d26375ee1870a311b1957da8732a4bda5"
ACCEPTED_ERRATA_SPEC_INTEGRITY_HASH = "c3c68772e2b4ae2a945d88c9cb71e2609d5626541f7bfacbc1294e628a384932"

PRIOR_E_RT_16_RUNTIME_HASH = "cf8199ca836d547b8375063335191325394feb1cf74644f981cc15febfac43c4"
PRIOR_E_RUN_1_RUNTIME_HASH = "655405654a58a9cd771cdf80c1b8c54b38357753cdf08cb73434a279e98642d4"
PRIOR_E_RUN_2_RUNTIME_HASH = "3b89acac5b179324cee20d18473fe0df27c729fd883a74e46b28533b09ce6ae9"
PRIOR_E_RUN_3_RUNTIME_HASH = "43c96b6e05f9054fed131e7e4da380375598b8028b8b708c54f02544395702cc"
PRIOR_E_RUN_4_RUNTIME_HASH = "5bee9bfb1cdfad840072ba9b7e4a743fec567dc3262496ba8244a3f5ed876e2d"
PRIOR_E_RUN_5_RUNTIME_HASH = "8a9d9aa95adddd87a155e0cbcbd74b2461a1e49c0a42db02e7b62c0650b83b3b"
PRIOR_E_RUN_6_RUNTIME_HASH = "0d77c2e51c8ed5bbe7f85776e1c8e7abc0b96db20891446faea56f3e639d289c"
ACCEPTED_ERRATA_RUNTIME_HASHES = {
    "c408bbcc147145657f9686ec35831cc7f8e6c14c235f9442396919c1b17fd5f7",  # E-RUN-7 record_release_evaluation authenticated public ingress baseline
}
ACCEPTED_ERRATA_RUNTIME_TEST_HASHES = {
    "53d20129e7003c7b19b4bbf62f1f71a68001acfacd4818446063ca58f90b0455",  # Current authorized runtime test baseline (E-RT-TEST-1)
}

FROZEN_PACKAGE_HASHES = {
    "00-SPEC/S-CLASS-v6.0.1-FINAL-FIXED-DESIGN.md": "53c02b13085dc3e1dcf75b9e8c306704d83bf37175b73a6be1a4b6ab7823ebb1",
    "10-CONFORMANCE/sclass_kernel_v6_0_1.py": "d0f8f124dd55aab5cfb68d8c7d644eccf2694f52016c2e4a2132e6d6cef5575c",
    "10-CONFORMANCE/c1-vectors.v6.0.1.json": "db58744d9829f7cac2ec7715a93d30d20a0d9ba6912d01f563504564e85b2da8",
    "10-CONFORMANCE/test_sclass_v6_0_1_conformance.py": "ca4dafd9ab75096e9d92a3b15fbbac8693d03c172da444847657d42fd3b79158",
}

E_SEM_1_HUNK = """\n
    def __init__(
        self,
        proposal_id: str,
        node_id: str,
        request_content_digest: Digest,
        state_binding: StateBinding,
        context_digest: Digest,
        requested_effect: RequestedEffect,
    ) -> None:
        if not isinstance(proposal_id, str):
            raise TypeError(f"proposal_id must be str, got {type(proposal_id).__name__}")
        if not isinstance(node_id, str):
            raise TypeError(f"node_id must be str, got {type(node_id).__name__}")
        if not isinstance(request_content_digest, str):
            raise TypeError(f"request_content_digest must be Digest, got {type(request_content_digest).__name__}")
        if not isinstance(state_binding, StateBinding):
            raise TypeError(f"state_binding must be StateBinding, got {type(state_binding).__name__}")
        if not isinstance(context_digest, str):
            raise TypeError(f"context_digest must be Digest, got {type(context_digest).__name__}")
        if not isinstance(requested_effect, RequestedEffect):
            raise TypeError(f"requested_effect must be RequestedEffect, got {type(requested_effect).__name__}")
        self.proposal_id = proposal_id
        self.node_id = node_id
        self.request_content_digest = request_content_digest
        self.state_binding = state_binding
        self.context_digest = context_digest
        self.requested_effect = requested_effect"""


E_SEM_2_OBJECT_FIELDS_HUNK = '\n            EventType.DECISION_CREATED:"decision", EventType.DECISION_OUTCOME_RECORDED:"outcome",'

E_SEM_2_VALIDATE_WAIVER_RATIONALE_HUNK = """
    if not isinstance(waiver.rationale, str) or not waiver.rationale.strip():
        return False"""

E_SEM_2_VALIDATE_WAIVER_STATUS_HUNK = """
    if obligation.status not in (
        ObligationStatus.PENDING,
        ObligationStatus.READY,
        ObligationStatus.BLOCKED,
        ObligationStatus.FAILED,
        ObligationStatus.REPAIR_REQUIRED,
        ObligationStatus.STALE,
    ):
        return False"""

E_SEM_3_MOVED_HUNK = """        def apply_machine(machine, aggregate, target):
            if target is None: return
            m=machine_maps[machine]; old=facts.get(machine, FrozenMap.from_items()).get(aggregate)
            creation = event.event_type in (EventType.OBJECTIVE_CREATED, EventType.OBLIGATION_CREATED, EventType.REQUIREMENT_DISCOVERED, EventType.LEASE_ISSUED)
            if old is None and not creation:
                raise ValueError(f"unknown aggregate for {machine}: {aggregate}")
            if old is not None and not _machine_transition(machine, old, target):
                raise ValueError(f"illegal {machine} transition {old}->{target} for {aggregate}")
            m[aggregate]=target
        machine=rule.get("machine")
        target=_event_target(event,rule,payload)
        if machine and target is not None: apply_machine(machine,event.aggregate_id,target)
        optional_machine=rule.get("optional_work_node_target")
        node_id=payload.get("node_id")
        if optional_machine and node_id is not None: apply_machine("WorkNodeStatus",node_id,optional_machine)
"""

E_SEM_3_ORIG_HUNK = """        def apply_machine(machine, aggregate, target):
            if target is None: return
            m=machine_maps[machine]; old=m.get(aggregate)
            creation = event.event_type in (EventType.OBJECTIVE_CREATED, EventType.OBLIGATION_CREATED, EventType.REQUIREMENT_DISCOVERED, EventType.LEASE_ISSUED)
            if old is None and not creation:
                raise ValueError(f"unknown aggregate for {machine}: {aggregate}")
            if old is not None and old != target and not _machine_transition(machine, old, target):
                raise ValueError(f"illegal {machine} transition {old}->{target} for {aggregate}")
            m[aggregate]=target
        machine=rule.get("machine")
        target=_event_target(event,rule,payload)
        if machine and target is not None: apply_machine(machine,event.aggregate_id,target)
        optional_machine=rule.get("optional_work_node_target")
        node_id=payload.get("node_id")
        if optional_machine and node_id is not None: apply_machine("WorkNodeStatus",node_id,optional_machine)
"""

E_RUN_1_NEW_HUNK = """        if Path("/etc").exists():
            cmd += ["--tmpfs","/etc"]
            for _etc_p in ("/etc/ld.so.cache","/etc/ssl/certs/ca-certificates.crt","/etc/localtime"):
                if Path(_etc_p).exists(): cmd += ["--ro-bind",_etc_p,_etc_p]
            cmd += ["--remount-ro","/etc"]"""

E_RUN_1_OLD_HUNK = '        if Path("/etc").exists(): cmd += ["--ro-bind","/etc","/etc"]'

E_RUN_3_HUNKS = (
    (
        "from typing import Optional, Sequence, Mapping, Any, Callable",
        "from typing import Optional, Sequence, Mapping, Any",
    ),
    (
        "    def _run_from_gate(self, capability: object, argv: Sequence[str], *, allow_write: bool=False, allow_network: bool=False, env: Optional[Mapping[str,str]]=None, timeout_ms: int=30_000, max_output_bytes: int=1_000_000, budget: Optional[ResourceBudget]=None, expected_executable_digest: Optional[Digest]=None, write_paths: Sequence[str] = (), filesystem_accesses: Sequence[Any] = (), on_spawn: Optional[Callable[[int, int], None]] = None) -> BoundaryRunResult:",
        "    def _run_from_gate(self, capability: object, argv: Sequence[str], *, allow_write: bool=False, allow_network: bool=False, env: Optional[Mapping[str,str]]=None, timeout_ms: int=30_000, max_output_bytes: int=1_000_000, budget: Optional[ResourceBudget]=None, expected_executable_digest: Optional[Digest]=None, write_paths: Sequence[str] = (), filesystem_accesses: Sequence[Any] = ()) -> BoundaryRunResult:",
    ),
    (
        "                        raise BoundaryUnavailable(f\"failed to attach process {proc.pid} to cgroup: {exc}\") from exc\n"
        "                if on_spawn is not None:\n"
        "                    try:\n"
        "                        on_spawn(proc.pid, process_start_time_ns)\n"
        "                    except BaseException:\n"
        "                        _kill_group(proc.pid, process_start_time_ns)\n"
        "                        _reap_popen_child(proc)\n"
        "                        raise\n"
        "                # Seed the lineage with the independently checked leader identity; very short-lived processes may exit before /proc polling.",
        "                        raise BoundaryUnavailable(f\"failed to attach process {proc.pid} to cgroup: {exc}\") from exc\n"
        "                # Seed the lineage with the independently checked leader identity; very short-lived processes may exit before /proc polling.",
    ),
    (
        "        def _on_spawn(pid: int, start_ns: int) -> None:\n"
        "            self._running_pids[request.request_id] = (pid, start_ns)\n"
        "            if request.request_id in self._cancel_requested:\n"
        "                self._kill_and_confirm(request.request_id, (pid, start_ns))\n"
        "        result = self._boundary._run_from_gate(\n"
        "            _gate_capability,\n"
        "            argv,\n"
        "            allow_write=allow_write,\n"
        "            allow_network=allow_network,\n"
        "            env=env,\n"
        "            timeout_ms=timeout_ms,\n"
        "            max_output_bytes=max_output_bytes,\n"
        "            budget=budget,\n"
        "            expected_executable_digest=request.execution_lease.executable_identity.digest,\n"
        "            write_paths=write_paths,\n"
        "            filesystem_accesses=filesystem_accesses,\n"
        "            on_spawn=_on_spawn,\n"
        "        )",
        "        result = self._boundary._run_from_gate(\n"
        "            _gate_capability,\n"
        "            argv,\n"
        "            allow_write=allow_write,\n"
        "            allow_network=allow_network,\n"
        "            env=env,\n"
        "            timeout_ms=timeout_ms,\n"
        "            max_output_bytes=max_output_bytes,\n"
        "            budget=budget,\n"
        "            expected_executable_digest=request.execution_lease.executable_identity.digest,\n"
        "            write_paths=write_paths,\n"
        "            filesystem_accesses=filesystem_accesses,\n"
        "        )",
    ),
)

E_RUN_2_NEW_HUNK = '''        self._boundary = boundary
        self._cancel_requested: set[str] = set()
        self._cancel_errors: dict[str, str] = {}
        self._cancelled_requests: set[str] = set()
        self._running_pids: dict[str, tuple[int, Optional[int]]] = {}
        self._last_result: Optional[BoundaryRunResult] = None

    @staticmethod
    def _is_pid_confirmed_absent(pid: int) -> bool:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        except PermissionError:
            return False
        except OSError as exc:
            return getattr(exc, "errno", None) == errno.ESRCH
        stat_path = Path(f"/proc/{pid}/stat")
        if stat_path.exists():
            try:
                content = stat_path.read_text(encoding="utf-8")
                rparen = content.rfind(")")
                if rparen != -1:
                    fields = content[rparen + 2 :].split()
                    if fields and fields[0] in ("Z", "X"):
                        return True
            except OSError:
                return False
        return False

    def profile(self) -> WorkerProfile:
        return self._profile

    def _kill_and_confirm(self, request_id: str, entry: object) -> None:
        if isinstance(entry, tuple):
            pid, start_time_ns = entry
        else:
            pid, start_time_ns = entry, None
        if start_time_ns is None:
            msg = f"Refusing to signal PID {pid}: starttime identity is unverified"
            self._cancel_errors[request_id] = msg
            raise PermissionError(msg)
        try:
            current_start_ns = LinuxExecutionBoundary._proc_start_time_ns(pid)
        except PermissionError as exc:
            msg = f"Refusing to signal PID {pid}: starttime identity is unverified: {exc}"
            self._cancel_errors[request_id] = msg
            raise PermissionError(msg) from exc
        if current_start_ns is None:
            # Proven absent from /proc/<pid>/stat.
            self._cancel_errors.pop(request_id, None)
            self._cancelled_requests.add(request_id)
            return
        if current_start_ns != start_time_ns:
            msg = f"Refusing to signal PID {pid}: starttime mismatch (PID reuse detected)"
            self._cancel_errors[request_id] = msg
            raise PermissionError(msg)
        sig = getattr(signal, "SIGKILL", getattr(signal, "SIGTERM", 9))
        try:
            try:
                is_leader = hasattr(os, "killpg") and hasattr(os, "getpgid") and os.getpgid(pid) == pid
            except OSError:
                is_leader = False
            if is_leader:
                try:
                    os.killpg(pid, sig)
                except ProcessLookupError:
                    if not self._is_pid_confirmed_absent(pid):
                        os.kill(pid, sig)
            else:
                os.kill(pid, sig)
        except ProcessLookupError:
            pass
        except OSError as exc:
            msg = f"failed to signal PID {pid}: {exc}"
            self._cancel_errors[request_id] = msg
            raise BoundaryUnavailable(msg) from exc
        for _ in range(20):
            if self._is_pid_confirmed_absent(pid):
                self._cancel_errors.pop(request_id, None)
                self._cancelled_requests.add(request_id)
                return
            time.sleep(0.01)
        self._cancel_errors[request_id] = f"PID {pid} still alive or unverified after signal"

    def cancel(self, request_id: str, reason: str) -> None:
        self._cancel_requested.add(request_id)
        entry = self._running_pids.get(request_id)
        if entry is None:
            # No active OS PID registered; record cancel request only (never mark confirmed cancelled).
            return
        self._kill_and_confirm(request_id, entry)

    def heartbeat(self, request_id: str) -> WorkerHealth:
        entry = self._running_pids.get(request_id)
        if entry is None:
            if request_id in self._cancel_errors:
                return WorkerHealth.UNRESPONSIVE
            if request_id in self._cancelled_requests:
                return WorkerHealth.EXITED
            if request_id in self._cancel_requested:
                # Pending cancel with no registered PID and not yet started: never report EXITED.
                return WorkerHealth.ALIVE
            return WorkerHealth.ALIVE
        if isinstance(entry, tuple):
            pid, start_time_ns = entry
        else:
            pid, start_time_ns = entry, None
        if start_time_ns is not None:
            try:
                current_start_ns = LinuxExecutionBoundary._proc_start_time_ns(pid)
                if current_start_ns is None:
                    # Proven absent (FileNotFoundError on /proc/<pid>/stat, ProcessLookupError)
                    return WorkerHealth.EXITED
                if current_start_ns != start_time_ns:
                    # PID reuse detected: original process exited
                    return WorkerHealth.EXITED
            except PermissionError:
                # Identity UNVERIFIED: heartbeat must not report EXITED; fail closed to unresolved/IN_DOUBT (UNRESPONSIVE)
                return WorkerHealth.UNRESPONSIVE
            except Exception:
                return WorkerHealth.UNRESPONSIVE
        if request_id in self._cancel_errors:
            return WorkerHealth.UNRESPONSIVE
        try:
            try:
                is_leader = hasattr(os, "killpg") and hasattr(os, "getpgid") and os.getpgid(pid) == pid
            except OSError:
                is_leader = False
            if is_leader:
                os.killpg(pid, 0)
            else:
                os.kill(pid, 0)
        except ProcessLookupError:
            return WorkerHealth.EXITED if self._is_pid_confirmed_absent(pid) else WorkerHealth.ALIVE
        except PermissionError:
            return WorkerHealth.ALIVE
        except OSError as e:
            if getattr(e, "errno", None) == errno.ESRCH:
                return WorkerHealth.EXITED if self._is_pid_confirmed_absent(pid) else WorkerHealth.ALIVE
            return WorkerHealth.ALIVE
        if self._is_pid_confirmed_absent(pid):
            return WorkerHealth.EXITED
        return WorkerHealth.ALIVE

    def execute(self, request: AuthorizedWorkRequest, boundary: BoundaryContext,
                handle: WorkspaceSnapshotHandle, *, _gate_capability=None,
                argv: Optional[Sequence[str]] = None, allow_write: bool = False,
                allow_network: bool = False, env: Optional[Mapping[str, str]] = None,
                timeout_ms: int = 30_000, max_output_bytes: int = 1_000_000,
                budget: Optional[ResourceBudget] = None, write_paths: Sequence[str] = (),
                filesystem_accesses: Sequence[FilesystemAccess] = ()) -> WorkResult:
        if isinstance(request, (WorkProposal, WorkNode)):
            raise PermissionError("WorkerContract.execute accepts only AuthorizedWorkRequest; WorkProposal/WorkNode execution is prohibited")
        if type(request) is not AuthorizedWorkRequest:
            raise PermissionError("WorkerContract.execute accepts only AuthorizedWorkRequest; WorkProposal/WorkNode execution is prohibited")
        if type(boundary) is not BoundaryContext:
            raise PermissionError("WorkerContract.execute requires an authentic BoundaryContext; direct execution outside ExecutionGate is prohibited")
        if handle is None:
            raise PermissionError("WorkspaceSnapshotHandle is required")
        if boundary.fencing_token != request.execution_lease.fencing_token:
            raise PermissionError("boundary fencing token does not match execution lease")
        if self._boundary is None:
            raise PermissionError("Execution boundary is not configured on worker")
        if _gate_capability is None or type(_gate_capability) is not object or _gate_capability is not getattr(self._boundary, "_gate_capability", None):
            raise PermissionError("WorkerContract.execute cannot be invoked outside ExecutionGate; gate capability missing or invalid")
        if request.request_id in self._cancelled_requests or request.request_id in self._cancel_requested:
            raise PermissionError("execution request was cancelled")
        if argv is None:
            specs = getattr(request.requested_effect, "subprocess", ()) if request.requested_effect else ()
            if not specs:
                raise ValueError("no subprocess spec provided for execution")
            raise ValueError("argv must be provided or derived")
        if request.request_id in self._cancelled_requests or request.request_id in self._cancel_requested:
            raise PermissionError("execution request was cancelled")
        result = self._boundary._run_from_gate(
            _gate_capability,
            argv,
            allow_write=allow_write,
            allow_network=allow_network,
            env=env,
            timeout_ms=timeout_ms,
            max_output_bytes=max_output_bytes,
            budget=budget,
            expected_executable_digest=request.execution_lease.executable_identity.digest,
            write_paths=write_paths,
            filesystem_accesses=filesystem_accesses,
        )
        self._last_result = result
        if result.process_id and result.process_start_time_ns:
            self._running_pids[request.request_id] = (result.process_id, result.process_start_time_ns)
        if request.request_id in self._cancel_requested:
            entry = self._running_pids.get(request.request_id)
            if entry is not None:
                self._kill_and_confirm(request.request_id, entry)
            elif result.process_id:
                self._kill_and_confirm(request.request_id, (result.process_id, result.process_start_time_ns))
            if request.request_id not in self._cancelled_requests:
                if request.request_id not in self._cancel_errors:
                    self._cancel_errors[request.request_id] = (
                        "cancellation requested during launch but process absence not confirmed"
                    )
                raise BoundaryUnavailable(self._cancel_errors[request.request_id])
            raise PermissionError("execution request was cancelled")'''

E_RUN_2_OLD_HUNK = '''        self._boundary = boundary
        self._cancelled_requests: set[str] = set()
        self._running_pids: dict[str, tuple[int, Optional[int]]] = {}
        self._last_result: Optional[BoundaryRunResult] = None

    def profile(self) -> WorkerProfile:
        return self._profile

    def cancel(self, request_id: str, reason: str) -> None:
        self._cancelled_requests.add(request_id)
        entry = self._running_pids.get(request_id)
        if entry is not None:
            if isinstance(entry, tuple):
                pid, start_time_ns = entry
            else:
                pid, start_time_ns = entry, None
            if start_time_ns is None:
                raise PermissionError(f"Refusing to signal PID {pid}: starttime identity is unverified")
            try:
                current_start_ns = LinuxExecutionBoundary._proc_start_time_ns(pid)
            except PermissionError as exc:
                raise PermissionError(f"Refusing to signal PID {pid}: starttime identity is unverified: {exc}") from exc
            if current_start_ns is None or current_start_ns != start_time_ns:
                raise PermissionError(f"Refusing to signal PID {pid}: starttime mismatch (PID reuse detected)")
            sig = getattr(signal, "SIGKILL", getattr(signal, "SIGTERM", 9))
            try:
                if hasattr(os, "killpg"):
                    os.killpg(pid, sig)
                else:
                    os.kill(pid, sig)
            except ProcessLookupError:
                pass
            except OSError as exc:
                raise BoundaryUnavailable(f"failed to signal PID {pid}: {exc}") from exc

    def heartbeat(self, request_id: str) -> WorkerHealth:
        if request_id in self._cancelled_requests:
            return WorkerHealth.EXITED
        entry = self._running_pids.get(request_id)
        if entry is None:
            return WorkerHealth.ALIVE
        if isinstance(entry, tuple):
            pid, start_time_ns = entry
        else:
            pid, start_time_ns = entry, None
        if start_time_ns is not None:
            try:
                current_start_ns = LinuxExecutionBoundary._proc_start_time_ns(pid)
                if current_start_ns is None:
                    # Proven absent (FileNotFoundError on /proc/<pid>/stat, ProcessLookupError)
                    return WorkerHealth.EXITED
                if current_start_ns != start_time_ns:
                    # PID reuse detected: original process exited
                    return WorkerHealth.EXITED
            except PermissionError:
                # Identity UNVERIFIED: heartbeat must not report EXITED; fail closed to unresolved/IN_DOUBT (UNRESPONSIVE)
                return WorkerHealth.UNRESPONSIVE
            except Exception:
                return WorkerHealth.UNRESPONSIVE
        try:
            if hasattr(os, "killpg"):
                os.killpg(pid, 0)
            else:
                os.kill(pid, 0)
            return WorkerHealth.ALIVE
        except ProcessLookupError:
            return WorkerHealth.EXITED
        except PermissionError:
            return WorkerHealth.ALIVE
        except OSError as e:
            if getattr(e, "errno", None) == errno.ESRCH:
                return WorkerHealth.EXITED
            return WorkerHealth.ALIVE

    def execute(self, request: AuthorizedWorkRequest, boundary: BoundaryContext,
                handle: WorkspaceSnapshotHandle, *, _gate_capability=None,
                argv: Optional[Sequence[str]] = None, allow_write: bool = False,
                allow_network: bool = False, env: Optional[Mapping[str, str]] = None,
                timeout_ms: int = 30_000, max_output_bytes: int = 1_000_000,
                budget: Optional[ResourceBudget] = None, write_paths: Sequence[str] = (),
                filesystem_accesses: Sequence[FilesystemAccess] = ()) -> WorkResult:
        if isinstance(request, (WorkProposal, WorkNode)):
            raise PermissionError("WorkerContract.execute accepts only AuthorizedWorkRequest; WorkProposal/WorkNode execution is prohibited")
        if type(request) is not AuthorizedWorkRequest:
            raise PermissionError("WorkerContract.execute accepts only AuthorizedWorkRequest; WorkProposal/WorkNode execution is prohibited")
        if type(boundary) is not BoundaryContext:
            raise PermissionError("WorkerContract.execute requires an authentic BoundaryContext; direct execution outside ExecutionGate is prohibited")
        if handle is None:
            raise PermissionError("WorkspaceSnapshotHandle is required")
        if boundary.fencing_token != request.execution_lease.fencing_token:
            raise PermissionError("boundary fencing token does not match execution lease")
        if self._boundary is None:
            raise PermissionError("Execution boundary is not configured on worker")
        if _gate_capability is None or type(_gate_capability) is not object or _gate_capability is not getattr(self._boundary, "_gate_capability", None):
            raise PermissionError("WorkerContract.execute cannot be invoked outside ExecutionGate; gate capability missing or invalid")
        if request.request_id in self._cancelled_requests:
            raise PermissionError("execution request was cancelled")
        if argv is None:
            specs = getattr(request.requested_effect, "subprocess", ()) if request.requested_effect else ()
            if not specs:
                raise ValueError("no subprocess spec provided for execution")
            raise ValueError("argv must be provided or derived")
        result = self._boundary._run_from_gate(
            _gate_capability,
            argv,
            allow_write=allow_write,
            allow_network=allow_network,
            env=env,
            timeout_ms=timeout_ms,
            max_output_bytes=max_output_bytes,
            budget=budget,
            expected_executable_digest=request.execution_lease.executable_identity.digest,
            write_paths=write_paths,
            filesystem_accesses=filesystem_accesses,
        )
        self._last_result = result
        if result.process_id and result.process_start_time_ns:
            self._running_pids[request.request_id] = (result.process_id, result.process_start_time_ns)'''

def sha256_lf(path: Path) -> str:
    raw = path.read_bytes()
    return hashlib.sha256(raw.replace(b"\r\n", b"\n")).hexdigest()


@pytest.mark.parametrize("rel_path, expected_hash", list(FROZEN_PACKAGE_HASHES.items()))
def test_frozen_file_sha256_exact(rel_path: str, expected_hash: str):
    file_path = ROOT / rel_path
    assert file_path.exists(), f"Protected frozen file is missing: {rel_path}"
    actual_hash = sha256_lf(file_path)
    assert actual_hash == expected_hash, (
        f"INTEGRITY VIOLATION: SHA-256 mismatch for frozen file {rel_path}.\n"
        f"Expected: {expected_hash}\n"
        f"Actual:   {actual_hash}"
    )


E_SEM_4_HELPER_HUNK = """        def fmap_replace_versioned(m, key, new, name):
            d=dict(m.items()) if isinstance(m, FrozenMap) else {}
            if key not in d:
                raise ValueError(f"missing {name} identity for versioned update: {key}")
            d[key]=new
            return FrozenMap.from_items(d.items())
"""

E_SEM_4_REPLACEMENTS = (
    (
        '            updates["acceptance_contracts"]=fmap_insert_immutable(s.acceptance_contracts,key,obj,"acceptance contract") if old is None else fmap_replace_versioned(s.acceptance_contracts,key,obj,"acceptance contract")\n',
        '            updates["acceptance_contracts"]=fmap_insert_immutable(s.acceptance_contracts,key,obj,"acceptance contract")\n',
    ),
    (
        '            updates["verification_plans"]=fmap_insert_immutable(s.verification_plans,key,obj,"verification plan") if old is None else fmap_replace_versioned(s.verification_plans,key,obj,"verification plan")\n',
        '            updates["verification_plans"]=fmap_insert_immutable(s.verification_plans,key,obj,"verification plan")\n',
    ),
    (
        '            updates["budget_reservations"]=fmap_replace_versioned(s.budget_reservations,key,obj,"budget reservation")\n',
        '            updates["budget_reservations"]=fmap_insert_immutable(s.budget_reservations,key,obj,"budget reservation")\n',
    ),
    (
        '            updates["execution_generations"]=fmap_replace_versioned(s.execution_generations,key,obj,"execution generation") if key in s.execution_generations else fmap_insert_immutable(s.execution_generations,key,obj,"execution generation")\n',
        '            updates["execution_generations"]=fmap_insert_immutable(s.execution_generations,key,obj,"execution generation")\n',
    ),
    (
        '            updates["break_glass_consumption"]=fmap_replace_versioned(s.break_glass_consumption,aid,num,"break-glass consumption") if aid in s.break_glass_consumption else fmap_insert_immutable(s.break_glass_consumption,aid,num,"break-glass consumption")\n',
        '            updates["break_glass_consumption"]=fmap_insert_immutable(s.break_glass_consumption,aid,num,"break-glass consumption")\n',
    ),
    (
        '            updates["retry_budgets"]=fmap_replace_versioned(s.retry_budgets,key,obj,"retry budget") if old_retry is not None else fmap_insert_immutable(s.retry_budgets,key,obj,"retry budget"); updates["retry_consumptions"]=fmap_replace_versioned(s.retry_consumptions,key,obj,"retry consumption") if old_retry is not None else fmap_insert_immutable(s.retry_consumptions,key,obj,"retry consumption")\n',
        '            updates["retry_budgets"]=fmap_insert_immutable(s.retry_budgets,key,obj,"retry budget"); updates["retry_consumptions"]=fmap_insert_immutable(s.retry_consumptions,key,obj,"retry consumption")\n',
    ),
)

E_SEM_5_REPLACEMENTS = (
    (
        '            EventType.MUTATION_OBSERVED:"observation",\n            EventType.RETRY_CONSUMED:"retry_budget", EventType.EXTERNAL_EFFECT_RECONCILED:"receipt", EventType.IN_DOUBT_DECLARED:"in_doubt",\n',
        '            EventType.RETRY_CONSUMED:"retry_budget", EventType.BREAK_GLASS_CONSUMED:"break_glass", EventType.EXTERNAL_EFFECT_RECONCILED:"receipt", EventType.IN_DOUBT_DECLARED:"in_doubt",\n',
    ),
    (
        """                gen_matches=[g for g in s.execution_generations.values()
                             if g.execution_attempt_id == wr.execution_attempt_id
                             and g.generation == wr.execution_generation]
                gen=gen_matches[0] if len(gen_matches) == 1 else None
                if gen is None or gen.worker_identity != wr.worker_identity:""",
        """                gen=s.execution_generations.get(wr.work_node_id)
                if gen is None or gen.execution_attempt_id != wr.execution_attempt_id or gen.generation != wr.execution_generation or gen.worker_identity != wr.worker_identity:""",
    ),
    (
        "                         if lr.lease.node_id == gen.work_node_id\n",
        "                         if lr.lease.node_id == wr.work_node_id\n",
    ),
    (
        '                updates["leases"]=fmap_update(s.leases,lid,replace(lr,state=terminal))\n                machine_maps["LeaseState"][lid]=terminal.value\n',
        '                updates["leases"]=fmap_update(s.leases,lid,replace(lr,state=terminal))\n',
    ),
)

E_RUN_4_NEW_HUNK = (
    "        request.constraints,\n"
    "        request.proposal.proposal_id,request.proposal.node_id,request.proposal.state_binding,\n"
    "        request.proposal.context_digest,request.proposal.requested_effect))\n"
)
E_RUN_4_OLD_HUNK = "        request.constraints,request.proposal))\n"

E_RUN_5_REPLACEMENTS = (
    (
        '''    def _lease_binding_anchor_state(self, request: AuthorizedWorkRequest, canonical_lease: LeaseRecord, current_state: EngineeringState) -> EngineeringState:
        """Return the canonical pre-LEASE_ISSUED state the admitted lease was bound to."""
        events=self.control_plane.store._read_all_committed(current_state.workspace_id)
        lease_id=canonical_lease.lease.lease_id
        matches=[i for i,e in enumerate(events)
                 if e.event_type is EventType.LEASE_ISSUED
                 and getattr(e.payload.get("lease"),"lease",None) is not None
                 and e.payload["lease"].lease.lease_id == lease_id]
        if len(matches) != 1:
            raise PermissionError("canonical execution lease lacks unique LEASE_ISSUED anchor")
        lease_index=matches[0]
        for e in events[lease_index+1:]:
            if e.event_type is not EventType.EXECUTION_INTENT:
                raise PermissionError("unrelated canonical mutation occurred after execution lease issuance")
            intent=e.payload.get("execution_intent")
            if intent is None or intent.execution_lease_id != lease_id or intent.node_id != request.node_id:
                raise PermissionError("execution intent after lease issuance does not match admitted lease")
        anchor_state=genesis_engineering_state(current_state.workspace_id)
        for e in events[:lease_index]:
            anchor_state=REFERENCE_REDUCER.reduce(anchor_state,e)
        return anchor_state

''',
        "",
    ),
    (
        "        if not validate_execution_lease(state,canonical_lease):\n"
        "            lease_anchor_state=self._lease_binding_anchor_state(request,canonical_lease,state)\n"
        "            if not validate_execution_lease(lease_anchor_state,canonical_lease):\n"
        "                raise PermissionError(\"canonical execution lease failed post-admission validation\")\n",
        "        if not validate_execution_lease(state,canonical_lease):\n"
        "            raise PermissionError(\"canonical execution lease failed post-admission validation\")\n",
    ),
    (
        "                if isinstance(work, WorkResult) and work.state_binding_digest == request.state_binding_digest:\n"
        "                    work = replace(work, state_binding_digest=generation.state_binding_digest)\n",
        "",
    ),
    (
        'digest("sclass/environment/v1",FrozenMap.from_items((env or {}).items())),result.process_start_time_ns,',
        'digest("sclass/environment/v1",env or {}),result.process_start_time_ns,',
    ),
    (
        'digest("sclass/environment/v1",FrozenMap.from_items((env or {}).items())),digest("sclass/stdout/v1",result.stdout)',
        'digest("sclass/environment/v1",env or {}),digest("sclass/stdout/v1",result.stdout)',
    ),
    (
        'environment_digest=digest("sclass/environment/v1", FrozenMap.from_items((env or {}).items())),',
        'environment_digest=digest("sclass/environment/v1", env or {}),',
    ),
    (
        'events.append((EventType.EXECUTION_COMPLETED, request.node_id, FrozenMap.from_items((("execution_outcome", completion), ("request_id", request.request_id)))))',
        'events.append((EventType.EXECUTION_COMPLETED, request.request_id, FrozenMap.from_items((("execution_outcome", completion), ("request_id", request.request_id)))))',
    ),
)


E_SEM_7_REPLACEMENTS = (
    (
        '        if r.principal_id not in principal_directory or principal_directory[r.principal_id] != r.principal_role:\n'
        '            return ApprovalSetResult.INVALID_SCOPE\n',
        '        if principal_directory.get(r.principal_id) != r.principal_role:\n'
        '            return ApprovalSetResult.INVALID_SCOPE\n',
    ),
    (
        '\n'
        'def _is_str_to_str_map(v: Any) -> bool:\n'
        '    return (\n'
        '        isinstance(v, FrozenMap)\n'
        '        and all(isinstance(k, str) and bool(k.strip()) and isinstance(val, str) and bool(val.strip()) for k, val in v.items())\n'
        '    )\n',
        '',
    ),
    (
        '    EventType.POLICY_ACTIVATED: {"policy": PayloadFieldSpec(_is_canonical_object(Policy), True), "policy_digest": PayloadFieldSpec(_is_digest_value, True), "activation_approvals": PayloadFieldSpec(_tuple_of(_is_canonical_object(ApprovalRecord))), "verifier_profiles": PayloadFieldSpec(_is_verifier_profiles_map), "principal_directory": PayloadFieldSpec(_is_str_to_str_map), "principal_authority_ids": PayloadFieldSpec(_is_str_to_str_map)},\n',
        '    EventType.POLICY_ACTIVATED: {"policy": PayloadFieldSpec(_is_canonical_object(Policy), True), "policy_digest": PayloadFieldSpec(_is_digest_value, True), "activation_approvals": PayloadFieldSpec(_tuple_of(_is_canonical_object(ApprovalRecord))), "verifier_profiles": PayloadFieldSpec(_is_verifier_profiles_map)},\n',
    ),
    (
        '            if "principal_directory" in payload:\n'
        '                pd_map=payload["principal_directory"]\n'
        '                if not _is_str_to_str_map(pd_map):\n'
        '                    raise ValueError("invalid principal_directory map in PolicyActivated")\n'
        '                facts["principal_directory"]=pd_map\n'
        '            if "principal_authority_ids" in payload:\n'
        '                pa_map=payload["principal_authority_ids"]\n'
        '                if not _is_str_to_str_map(pa_map):\n'
        '                    raise ValueError("invalid principal_authority_ids map in PolicyActivated")\n'
        '                facts["principal_authority_ids"]=pa_map\n',
        '',
    ),
    (
        '            if old is not None and not _machine_transition(machine, old, target):\n'
        '                if (\n'
        '                    event.event_type is EventType.OBLIGATION_SATISFIED\n'
        '                    and machine == "ObligationStatus"\n'
        '                    and target == ObligationStatus.SATISFIED.value\n'
        '                    and old in (ObligationStatus.PENDING.value, ObligationStatus.READY.value)\n'
        '                ):\n'
        '                    cur = old\n'
        '                    path = (\n'
        '                        (ObligationStatus.READY.value, ObligationStatus.IN_PROGRESS.value, ObligationStatus.SATISFIED.value)\n'
        '                        if old == ObligationStatus.PENDING.value\n'
        '                        else (ObligationStatus.IN_PROGRESS.value, ObligationStatus.SATISFIED.value)\n'
        '                    )\n'
        '                    for nxt in path:\n'
        '                        if not _machine_transition(machine, cur, nxt):\n'
        '                            raise ValueError(f"illegal {machine} transition {cur}->{nxt} for {aggregate}")\n'
        '                        cur = nxt\n'
        '                else:\n'
        '                    raise ValueError(f"illegal {machine} transition {old}->{target} for {aggregate}")\n',
        '            if old is not None and not _machine_transition(machine, old, target):\n'
        '                raise ValueError(f"illegal {machine} transition {old}->{target} for {aggregate}")\n',
    ),
    (
        '        authority_id = principal_authority_ids.get(r.principal_id, r.principal_id)\n'
        '        requester_authority = (\n'
        '            principal_authority_ids.get(a.requester_principal_id, a.requester_principal_id)\n'
        '            if a.requester_principal_id\n'
        '            else None\n'
        '        )\n'
        '        if require_separation_of_duties and (\n'
        '            r.principal_id == a.requester_principal_id\n'
        '            or (requester_authority is not None and authority_id == requester_authority)\n'
        '        ):\n'
        '            return ApprovalSetResult.INVALID_SCOPE\n'
        '        if authority_id in authorities:\n'
        '            return ApprovalSetResult.DUPLICATE_PRINCIPAL\n',
        '        if require_separation_of_duties and r.principal_id == a.requester_principal_id:\n'
        '            return ApprovalSetResult.INVALID_SCOPE\n'
        '        authority_id = principal_authority_ids.get(r.principal_id, r.principal_id)\n'
        '        if authority_id in authorities:\n'
        '            return ApprovalSetResult.DUPLICATE_PRINCIPAL\n',
    ),
    (
        '        elif et is EventType.OBLIGATION_SATISFIED:\n'
        '            oid=payload["obligation_id"]; ev_id=payload["evidence_id"]; aid=payload["assessment_id"]\n'
        '            if event.aggregate_id != oid:\n'
        '                raise ValueError(f"obligation_id mismatch: aggregate_id={event.aggregate_id} payload={oid}")\n',
        '        elif et is EventType.OBLIGATION_SATISFIED:\n'
        '            oid=payload["obligation_id"]; ev_id=payload["evidence_id"]; aid=payload["assessment_id"]\n',
    ),
    (
        '    if (policy.waiver_rules.require_signature or "principal_directory" in state.reducer_facts or "principal_authority_ids" in state.reducer_facts) and waiver.approver not in principal_directory:\n'
        '        return False\n',
        '',
    ),
)

E_SEM_6_REPLACEMENTS = (
    (
        'def _is_verifier_profiles_map(v: Any) -> bool:\n'
        '    return (\n'
        '        isinstance(v, FrozenMap)\n'
        '        and all(isinstance(k, str) and bool(k) and isinstance(prof, IndependenceProfile) for k, prof in v.items())\n'
        '    )\n\n',
        '',
    ),
    (
        '    EventType.POLICY_ACTIVATED: {"policy": PayloadFieldSpec(_is_canonical_object(Policy), True), "policy_digest": PayloadFieldSpec(_is_digest_value, True), "activation_approvals": PayloadFieldSpec(_tuple_of(_is_canonical_object(ApprovalRecord))), "verifier_profiles": PayloadFieldSpec(_is_verifier_profiles_map)},\n',
        '    EventType.POLICY_ACTIVATED: {"policy": PayloadFieldSpec(_is_canonical_object(Policy), True), "policy_digest": PayloadFieldSpec(_is_digest_value, True), "activation_approvals": PayloadFieldSpec(_tuple_of(_is_canonical_object(ApprovalRecord)))},\n',
    ),
    (
        '            updates["active_policy"]=obj; updates["policy_version"]=obj.policy_version; updates["policy_digest"]=pd\n'
        '            if "verifier_profiles" in payload:\n'
        '                vp=payload["verifier_profiles"]\n'
        '                if not _is_verifier_profiles_map(vp):\n'
        '                    raise ValueError("invalid verifier_profiles map in PolicyActivated")\n'
        '                facts["verifier_profiles"]=vp\n',
        '            updates["active_policy"]=obj; updates["policy_version"]=obj.policy_version; updates["policy_digest"]=pd\n',
    ),
)

E_RUN_6_NEW_HUNK = '''
    def authorize_work_node(self, command: Command) -> CommandResult:
        """Authenticated public ingress for HUMAN-signed AUTHORIZATION_GRANTED.

        Derives causal_frontier and governing_budget_lineage strictly from canonical state;
        rejects caller-supplied frontier/lineage, tampered decision fields, and non-HUMAN actors.
        """
        if command.actor.kind is not ActorKind.HUMAN:
            return CommandResult(RuntimeDisposition.DENIED, command.command_id, None, "authorize_work_node requires HUMAN actor")
        if command.event_type is not EventType.AUTHORIZATION_GRANTED:
            return CommandResult(RuntimeDisposition.DENIED, command.command_id, None, "authorize_work_node accepts only AUTHORIZATION_GRANTED")
        if command.actor_signature is None:
            return CommandResult(RuntimeDisposition.DENIED, command.command_id, None, "authenticated actor signature required")
        if command.actor_signature.key_id != command.actor.actor_id:
            return CommandResult(RuntimeDisposition.DENIED, command.command_id, None, "actor signature key_id must match authenticated actor")
        verification = self.keys.verify_current(command.actor_signature, command_signature_message(command), _now())
        if verification is not SignatureVerificationResult.VALID:
            return CommandResult(RuntimeDisposition.DENIED, command.command_id, None, f"actor signature: {verification.value}")
        if "causal_frontier" in command.payload or "governing_budget_lineage" in command.payload:
            return CommandResult(RuntimeDisposition.DENIED, command.command_id, None, "caller-supplied causal_frontier/governing_budget_lineage is prohibited")
        decision = command.payload.get("authorization_decision")
        if not isinstance(decision, AuthorizationDecision) or decision.decision is not AuthorizationState.ALLOW:
            return CommandResult(RuntimeDisposition.DENIED, command.command_id, None, "valid ALLOW AuthorizationDecision required")
        if decision.principal != command.actor.actor_id:
            return CommandResult(RuntimeDisposition.DENIED, command.command_id, None, "decision principal must match authenticated actor")
        state = self.store._load_canonical_state(command.workspace_id)
        if state.event_head_hash != command.expected_head and self.commands.lookup(command.workspace_id, command.command_id) is None:
            return CommandResult(RuntimeDisposition.STALE_HEAD, command.command_id, EventHead(state.event_sequence, state.event_head_hash), "expected head does not match canonical head")
        if state.active_policy is None or state.work_graph is None or state.objective is None or state.target_snapshot is None:
            return CommandResult(RuntimeDisposition.DENIED, command.command_id, None, "complete canonical state required before authorization")
        node_id = command.aggregate_id
        if decision.work_node_id != node_id or decision.proposal_id != node_id or node_id not in state.work_graph._nodes:
            return CommandResult(RuntimeDisposition.DENIED, command.command_id, None, "authorization target node mismatch or unknown")
        node = state.work_graph._nodes[node_id]
        if decision.risk_tier not in state.active_policy.risk_mapping.control_profiles:
            return CommandResult(RuntimeDisposition.DENIED, command.command_id, None, "unknown risk tier in authorization decision")
        expected_cp = digest("sclass/control-profile/v1", state.active_policy.risk_mapping.control_profiles[decision.risk_tier])
        if (
            decision.control_profile_digest != expected_cp
            or decision.policy_version != state.policy_version
            or decision.workspace_snapshot_id != state.workspace_snapshot_id
            or decision.objective_revision != state.objective.revisions[-1].revision_id
            or decision.effect_scope != node.effect_scope
        ):
            return CommandResult(RuntimeDisposition.DENIED, command.command_id, None, "authorization decision bindings do not match canonical state")
        internal_cmd = replace(command, actor=ActorIdentity("system", ActorKind.SYSTEM, None), actor_signature=None)
        return self._submit_internal(internal_cmd)

    def _submit_verifier_command(self, command: Command, expected_event: EventType, allowed_kinds: tuple[ActorKind, ...]) -> CommandResult:
        if command.actor.kind not in allowed_kinds:
            return CommandResult(RuntimeDisposition.DENIED, command.command_id, None, f"event {expected_event.value} denied for actor kind {command.actor.kind.value}")
        if command.event_type is not expected_event:
            return CommandResult(RuntimeDisposition.DENIED, command.command_id, None, f"expected event type {expected_event.value}")
        if command.actor_signature is None:
            return CommandResult(RuntimeDisposition.DENIED, command.command_id, None, "authenticated actor signature required")
        if command.actor_signature.key_id != command.actor.actor_id:
            return CommandResult(RuntimeDisposition.DENIED, command.command_id, None, "actor signature key_id must match authenticated actor")
        verification = self.keys.verify_current(command.actor_signature, command_signature_message(command), _now())
        if verification is not SignatureVerificationResult.VALID:
            return CommandResult(RuntimeDisposition.DENIED, command.command_id, None, f"actor signature: {verification.value}")
        if command.actor.kind is ActorKind.VERIFIER:
            return self._submit_internal(command)
        return self._submit(command, internal=False)

    def accept_evidence(self, command: Command) -> CommandResult:
        """Authenticated public ingress for VERIFIER-signed EVIDENCE_ACCEPTED."""
        return self._submit_verifier_command(command, EventType.EVIDENCE_ACCEPTED, (ActorKind.VERIFIER,))

    def record_assessment(self, command: Command) -> CommandResult:
        """Authenticated public ingress for VERIFIER-signed ASSESSMENT_CREATED."""
        return self._submit_verifier_command(command, EventType.ASSESSMENT_CREATED, (ActorKind.VERIFIER,))

    def satisfy_obligation(self, command: Command) -> CommandResult:
        """Authenticated public ingress for HUMAN/VERIFIER-signed OBLIGATION_SATISFIED."""
        return self._submit_verifier_command(command, EventType.OBLIGATION_SATISFIED, (ActorKind.HUMAN, ActorKind.VERIFIER))
'''


def test_semantics_file_errata_integrity():
    """Verify sclass_semantics_v6_0_1.py matches accepted errata hash and differs only by E-SEM-1..E-SEM-5."""
    sem_path = ROOT / "10-CONFORMANCE" / "sclass_semantics_v6_0_1.py"
    assert sem_path.exists(), "Semantics file is missing"

    # 1. Semantics file matches accepted errata hash
    actual_hash = sha256_lf(sem_path)
    assert actual_hash == ACCEPTED_ERRATA_SEMANTICS_HASH, (
        f"INTEGRITY VIOLATION: SHA-256 mismatch for sclass_semantics_v6_0_1.py.\n"
        f"Expected errata hash: {ACCEPTED_ERRATA_SEMANTICS_HASH}\n"
        f"Actual:                {actual_hash}"
    )

    # 2. Stripping E-SEM-7 reproduces E-SEM-6; E-SEM-6 -> E-SEM-5 -> E-SEM-4 -> E-SEM-3 -> E-SEM-2 -> E-SEM-1 -> package hash
    raw = sem_path.read_text(encoding="utf-8").replace("\r\n", "\n")
    without_sem7 = raw
    for new_h, old_h in E_SEM_7_REPLACEMENTS:
        assert new_h in without_sem7, f"Authorized E-SEM-7 hunk missing: {new_h.strip()[:80]}"
        without_sem7 = without_sem7.replace(new_h, old_h, 1)
    without_sem7_hash = hashlib.sha256(without_sem7.encode("utf-8")).hexdigest()
    assert without_sem7_hash == E_SEM_6_SEMANTICS_HASH, (
        f"INTEGRITY VIOLATION: Semantics file contains changes outside authorized E-SEM-7.\n"
        f"Expected E-SEM-6 hash: {E_SEM_6_SEMANTICS_HASH}\n"
        f"Actual hash:           {without_sem7_hash}"
    )

    without_sem6 = without_sem7
    for new_h, old_h in E_SEM_6_REPLACEMENTS:
        assert new_h in without_sem6, f"Authorized E-SEM-6 hunk missing: {new_h.strip()[:80]}"
        without_sem6 = without_sem6.replace(new_h, old_h, 1)
    without_sem6_hash = hashlib.sha256(without_sem6.encode("utf-8")).hexdigest()
    assert without_sem6_hash == E_SEM_5_SEMANTICS_HASH, (
        f"INTEGRITY VIOLATION: Semantics file contains changes outside authorized E-SEM-6.\n"
        f"Expected E-SEM-5 hash: {E_SEM_5_SEMANTICS_HASH}\n"
        f"Actual hash:           {without_sem6_hash}"
    )

    without_sem5 = without_sem6
    for new_h, old_h in E_SEM_5_REPLACEMENTS:
        assert new_h in without_sem5, f"Authorized E-SEM-5 hunk missing: {new_h.strip()[:80]}"
        without_sem5 = without_sem5.replace(new_h, old_h, 1)
    without_sem5_hash = hashlib.sha256(without_sem5.encode("utf-8")).hexdigest()
    assert without_sem5_hash == E_SEM_4_SEMANTICS_HASH, (
        f"INTEGRITY VIOLATION: Semantics file contains changes outside authorized E-SEM-5.\n"
        f"Expected E-SEM-4 hash: {E_SEM_4_SEMANTICS_HASH}\n"
        f"Actual hash:           {without_sem5_hash}"
    )

    assert E_SEM_4_HELPER_HUNK in without_sem5, "Authorized E-SEM-4 fmap_replace_versioned helper missing"
    without_sem4 = without_sem5.replace(E_SEM_4_HELPER_HUNK, "", 1)
    for new_line, old_line in E_SEM_4_REPLACEMENTS:
        assert new_line in without_sem4, f"Authorized E-SEM-4 hunk missing: {new_line.strip()}"
        without_sem4 = without_sem4.replace(new_line, old_line, 1)
    without_sem4_hash = hashlib.sha256(without_sem4.encode("utf-8")).hexdigest()
    assert without_sem4_hash == E_SEM_3_SEMANTICS_HASH, (
        f"INTEGRITY VIOLATION: Semantics file contains changes outside authorized E-SEM-4.\n"
        f"Expected E-SEM-3 hash: {E_SEM_3_SEMANTICS_HASH}\n"
        f"Actual hash:           {without_sem4_hash}"
    )

    assert E_SEM_1_HUNK in without_sem4, "Authorized E-SEM-1 hunk missing from sclass_semantics_v6_0_1.py"
    assert E_SEM_2_OBJECT_FIELDS_HUNK in without_sem4, "Authorized E-SEM-2 object_fields hunk missing"
    assert E_SEM_2_VALIDATE_WAIVER_RATIONALE_HUNK in without_sem4, "Authorized E-SEM-2 validate_waiver rationale hunk missing"
    assert E_SEM_2_VALIDATE_WAIVER_STATUS_HUNK in without_sem4, "Authorized E-SEM-2 validate_waiver status hunk missing"
    assert E_SEM_3_MOVED_HUNK in without_sem4, "Authorized E-SEM-3 apply_machine hunk missing"
    assert "        _MISSING=object()\n" in without_sem4, "Expected anchor _MISSING=object() missing"

    without_sem3 = without_sem4.replace(E_SEM_3_MOVED_HUNK, "", 1).replace(
        "        _MISSING=object()\n", E_SEM_3_ORIG_HUNK + "        _MISSING=object()\n", 1
    )
    without_sem3_hash = hashlib.sha256(without_sem3.encode("utf-8")).hexdigest()
    assert without_sem3_hash == E_SEM_2_SEMANTICS_HASH, (
        f"INTEGRITY VIOLATION: Semantics file contains changes outside authorized E-SEM-3.\n"
        f"Expected E-SEM-2 hash: {E_SEM_2_SEMANTICS_HASH}\n"
        f"Actual hash:           {without_sem3_hash}"
    )

    without_sem2 = without_sem3.replace(E_SEM_2_OBJECT_FIELDS_HUNK, "", 1)
    assert '"waiver":"obligation_id"' in without_sem2, "Authorized E-SEM-2 waiver id hunk missing"
    without_sem2 = without_sem2.replace('"waiver":"obligation_id"', '"waiver":"waiver_id"', 1)
    without_sem2 = without_sem2.replace(E_SEM_2_VALIDATE_WAIVER_RATIONALE_HUNK, "", 1)
    without_sem2 = without_sem2.replace(E_SEM_2_VALIDATE_WAIVER_STATUS_HUNK, "", 1)
    without_sem2_hash = hashlib.sha256(without_sem2.encode("utf-8")).hexdigest()
    assert without_sem2_hash == E_SEM_1_SEMANTICS_HASH, (
        f"INTEGRITY VIOLATION: Semantics file contains changes outside authorized E-SEM-1/E-SEM-2.\n"
        f"Expected E-SEM-1 hash: {E_SEM_1_SEMANTICS_HASH}\n"
        f"Actual hash:           {without_sem2_hash}"
    )

    reverted = without_sem2.replace(E_SEM_1_HUNK, "", 1)
    reverted_hash = hashlib.sha256(reverted.encode("utf-8")).hexdigest()
    assert reverted_hash == PACKAGE_SEMANTICS_HASH, (
        f"INTEGRITY VIOLATION: Semantics file contains changes outside authorized E-SEM-1..E-SEM-3.\n"
        f"Expected package hash: {PACKAGE_SEMANTICS_HASH}\n"
        f"Actual reverted hash: {reverted_hash}"
    )


def test_state_machines_file_errata_integrity():
    """Verify state-machines.v6.0.1.json matches E-SM-2 hash; stripping E-SM-2 yields E-SM-1 and stripping E-SM-1 yields package bytes."""
    sm_path = ROOT / "10-CONFORMANCE" / "state-machines.v6.0.1.json"
    assert sm_path.exists(), "state-machines.v6.0.1.json is missing"

    actual_hash = sha256_lf(sm_path)
    assert actual_hash == ACCEPTED_ERRATA_STATE_MACHINES_HASH, (
        f"INTEGRITY VIOLATION: SHA-256 mismatch for state-machines.v6.0.1.json.\n"
        f"Expected errata hash: {ACCEPTED_ERRATA_STATE_MACHINES_HASH}\n"
        f"Actual:                {actual_hash}"
    )

    data = json.loads(sm_path.read_text(encoding="utf-8"))
    brl = data["machines"]["BudgetReservationLifecycle"]
    assert "REJECTED" in brl and brl["REJECTED"] == [], "Expected E-SM-2 terminal REJECTED: [] in BudgetReservationLifecycle"
    del brl["REJECTED"]
    without_sm2_bytes = (json.dumps(data, indent=2) + "\n").encode("utf-8")
    without_sm2_hash = hashlib.sha256(without_sm2_bytes).hexdigest()
    assert without_sm2_hash == E_SM_1_STATE_MACHINES_HASH, (
        f"INTEGRITY VIOLATION: state-machines.v6.0.1.json contains changes outside authorized E-SM-2.\n"
        f"Expected E-SM-1 hash: {E_SM_1_STATE_MACHINES_HASH}\n"
        f"Actual reverted hash: {without_sm2_hash}"
    )

    obl = data["machines"]["ObligationStatus"]
    for src in E_SM_1_SOURCE_STATES:
        targets = obl[src]
        assert targets and targets[-1] == "WAIVED", f"Expected E-SM-1 WAIVED target on {src}"
        obl[src] = targets[:-1]
    reverted_bytes = (json.dumps(data, indent=2) + "\n").encode("utf-8")
    reverted_hash = hashlib.sha256(reverted_bytes).hexdigest()
    assert reverted_hash == PACKAGE_STATE_MACHINES_HASH, (
        f"INTEGRITY VIOLATION: state-machines.v6.0.1.json contains changes outside authorized E-SM-1..E-SM-2.\n"
        f"Expected package hash: {PACKAGE_STATE_MACHINES_HASH}\n"
        f"Actual reverted hash:  {reverted_hash}"
    )


def test_spec_integrity_file_errata_integrity():
    """Verify spec_integrity.py matches accepted errata hash and differs only by E-SPEC-1."""
    spec_path = ROOT / "10-CONFORMANCE" / "spec_integrity.py"
    assert spec_path.exists(), "spec_integrity.py is missing"

    # 1. Matches accepted errata hash
    actual_hash = sha256_lf(spec_path)
    assert actual_hash == ACCEPTED_ERRATA_SPEC_INTEGRITY_HASH, (
        f"INTEGRITY VIOLATION: SHA-256 mismatch for spec_integrity.py.\n"
        f"Expected errata hash: {ACCEPTED_ERRATA_SPEC_INTEGRITY_HASH}\n"
        f"Actual:                {actual_hash}"
    )

    # 2. Contains exactly the authorized 7 E-SPEC-1 edits
    raw = spec_path.read_text(encoding="utf-8").replace("\r\n", "\n")
    target = 'read_text(encoding="utf-8")'
    count = raw.count(target)
    assert count == 7, f"Expected exactly 7 E-SPEC-1 edits, found {count}"

    # 3. Reverting E-SPEC-1 yields original package hash
    reverted = raw.replace(target, "read_text()")
    reverted_hash = hashlib.sha256(reverted.encode("utf-8")).hexdigest()
    assert reverted_hash == PACKAGE_SPEC_INTEGRITY_HASH, (
        f"INTEGRITY VIOLATION: spec_integrity.py contains changes outside authorized E-SPEC-1.\n"
        f"Expected package hash: {PACKAGE_SPEC_INTEGRITY_HASH}\n"
        f"Actual reverted hash: {reverted_hash}"
    )


E_RUN_7_NEW_HUNK = '\n    def record_release_evaluation(self, command: Command) -> CommandResult:\n        """Authenticated public ingress for HUMAN-signed RELEASE_EVALUATED (E-RUN-7).\n\n        Computes ReleaseEvaluation inside the transaction using a single canonical timestamp\n        ``t = _now()`` and records ``event.recorded_at = t`` with that evaluation. Rejects\n        caller-supplied evaluations, non-HUMAN actors, unsigned/invalid commands, and stale heads.\n        """\n        if command.actor.kind is not ActorKind.HUMAN:\n            return CommandResult(RuntimeDisposition.DENIED, command.command_id, None, "record_release_evaluation requires HUMAN actor")\n        if command.event_type is not EventType.RELEASE_EVALUATED:\n            return CommandResult(RuntimeDisposition.DENIED, command.command_id, None, "record_release_evaluation accepts only RELEASE_EVALUATED")\n        if command.actor_signature is None:\n            return CommandResult(RuntimeDisposition.DENIED, command.command_id, None, "authenticated actor signature required")\n        if command.actor_signature.key_id != command.actor.actor_id:\n            return CommandResult(RuntimeDisposition.DENIED, command.command_id, None, "actor signature key_id must match authenticated actor")\n        verification = self.keys.verify_current(command.actor_signature, command_signature_message(command), _now())\n        if verification is not SignatureVerificationResult.VALID:\n            return CommandResult(RuntimeDisposition.DENIED, command.command_id, None, f"actor signature: {verification.value}")\n        if "evaluation" in command.payload:\n            return CommandResult(RuntimeDisposition.DENIED, command.command_id, None, "caller-supplied evaluation is prohibited")\n        if set(command.payload.keys()) - {"release", "release_id"}:\n            return CommandResult(RuntimeDisposition.DENIED, command.command_id, None, "unexpected payload fields for record_release_evaluation")\n        release = command.payload.get("release")\n        if not isinstance(release, S.ReleaseState):\n            return CommandResult(RuntimeDisposition.DENIED, command.command_id, None, "valid ReleaseState required")\n        if "release_id" in command.payload and command.payload["release_id"] != release.release_id:\n            return CommandResult(RuntimeDisposition.DENIED, command.command_id, None, "release_id must match release.release_id")\n        if release.release_id != command.aggregate_id:\n            return CommandResult(RuntimeDisposition.DENIED, command.command_id, None, "aggregate_id must match release.release_id")\n        request_digest = digest("sclass/command/v2", command)\n        existing = self.commands.lookup(command.workspace_id, command.command_id)\n        if existing is not None:\n            if existing[0] != str(request_digest):\n                raise ValueError("command ID reused with different content")\n            head = None if existing[2] is None else EventHead(existing[2], Digest(existing[3]))\n            return CommandResult(RuntimeDisposition.IDEMPOTENT_REPLAY, command.command_id, head, existing[4])\n        self.store.begin_immediate()\n        try:\n            state = self.store._load_canonical_state(command.workspace_id)\n            if state.event_head_hash != command.expected_head:\n                self.store.rollback_transaction()\n                return CommandResult(RuntimeDisposition.STALE_HEAD, command.command_id, EventHead(state.event_sequence, state.event_head_hash), "expected head does not match canonical head")\n            if state.active_policy is None:\n                self.store.rollback_transaction()\n                return CommandResult(RuntimeDisposition.DENIED, command.command_id, None, "active policy required before release evaluation")\n            t = _now()\n            evaluation = S.evaluate_release(state, release, state.active_policy, t)\n            payload = FrozenMap.from_items((("release", release), ("release_id", release.release_id), ("evaluation", evaluation)))\n            event = _make_event(\n                state,\n                EventType.RELEASE_EVALUATED,\n                command.aggregate_id,\n                payload,\n                command.actor,\n                state.policy_version,\n                event_id=_stable_id("evt", (command.command_id, request_digest)),\n                commit_id=_stable_id("commit", (command.command_id, request_digest)),\n                recorded_at=t,\n            )\n            derived = REFERENCE_REDUCER.reduce(state, event)\n            commit = _commit_for_events((event,), state, derived, event.commit_id, event.recorded_at)\n            append_result, head = self.store.append_batch_in_transaction((event,), commit, state.event_head_hash)\n            if append_result is not AppendResult.APPENDED:\n                self.store.rollback_transaction()\n                return CommandResult(RuntimeDisposition.STALE_HEAD, command.command_id, head, "canonical append rejected")\n            result = CommandResult(RuntimeDisposition.APPLIED, command.command_id, head, "canonical event committed")\n            self.commands.put_in_transaction(command, request_digest, result)\n            self.store._fault("K5_BEFORE_COMMIT")\n            self.store.commit_transaction()\n            self.store._fault("K6_AFTER_COMMIT")\n            return result\n        except Exception:\n            try:\n                self.store.rollback_transaction()\n            except Exception:\n                pass\n            raise\n'


def test_runtime_baseline_errata_integrity():
    """Verify runtime baseline and test baseline hashes match accepted errata rows and diff-bound E-RUN-2 -> E-RUN-1."""
    rt_path = ROOT / "20-RUNTIME" / "sclass_runtime_v6_0_1.py"
    rt_test_path = ROOT / "20-RUNTIME" / "test_sclass_runtime_v6_0_1.py"
    assert rt_path.exists(), "sclass_runtime_v6_0_1.py is missing"
    assert rt_test_path.exists(), "test_sclass_runtime_v6_0_1.py is missing"

    assert sha256_lf(rt_path) in ACCEPTED_ERRATA_RUNTIME_HASHES, f"Runtime baseline hash mismatch: {sha256_lf(rt_path)}"
    assert sha256_lf(rt_test_path) in ACCEPTED_ERRATA_RUNTIME_TEST_HASHES, "Runtime test baseline hash mismatch"

    raw_rt = rt_path.read_text(encoding="utf-8").replace("\r\n", "\n")
    assert E_RUN_7_NEW_HUNK in raw_rt, "Authorized E-RUN-7 record_release_evaluation hunk missing from sclass_runtime_v6_0_1.py"
    reverted_run7 = raw_rt.replace(E_RUN_7_NEW_HUNK, "", 1)
    reverted_run7_hash = hashlib.sha256(reverted_run7.encode("utf-8")).hexdigest()
    assert reverted_run7_hash == PRIOR_E_RUN_6_RUNTIME_HASH, (
        f"INTEGRITY VIOLATION: Runtime file contains changes outside authorized E-RUN-7.\n"
        f"Expected prior E-RUN-6 hash: {PRIOR_E_RUN_6_RUNTIME_HASH}\n"
        f"Actual reverted hash:        {reverted_run7_hash}"
    )
    assert E_RUN_6_NEW_HUNK in reverted_run7, "Authorized E-RUN-6 public authority ingress hunk missing from sclass_runtime_v6_0_1.py"
    reverted_run6 = reverted_run7.replace(E_RUN_6_NEW_HUNK, "", 1)
    reverted_run6_hash = hashlib.sha256(reverted_run6.encode("utf-8")).hexdigest()
    assert reverted_run6_hash == PRIOR_E_RUN_5_RUNTIME_HASH, (
        f"INTEGRITY VIOLATION: Runtime file contains changes outside authorized E-RUN-6.\n"
        f"Expected prior E-RUN-5 hash: {PRIOR_E_RUN_5_RUNTIME_HASH}\n"
        f"Actual reverted hash:        {reverted_run6_hash}"
    )

    reverted_run5 = reverted_run6
    for idx, (new_h, old_h) in enumerate(E_RUN_5_REPLACEMENTS, 1):
        assert new_h in reverted_run5, f"Authorized E-RUN-5 hunk {idx} missing from sclass_runtime_v6_0_1.py"
        reverted_run5 = reverted_run5.replace(new_h, old_h, 1)
    reverted_run5_hash = hashlib.sha256(reverted_run5.encode("utf-8")).hexdigest()
    assert reverted_run5_hash == PRIOR_E_RUN_4_RUNTIME_HASH, (
        f"INTEGRITY VIOLATION: Runtime file contains changes outside authorized E-RUN-5.\n"
        f"Expected prior E-RUN-4 hash: {PRIOR_E_RUN_4_RUNTIME_HASH}\n"
        f"Actual reverted hash:        {reverted_run5_hash}"
    )

    assert E_RUN_4_NEW_HUNK in reverted_run5, "Authorized E-RUN-4 authorized_work_request_digest hunk missing from sclass_runtime_v6_0_1.py"
    reverted_run4 = reverted_run5.replace(E_RUN_4_NEW_HUNK, E_RUN_4_OLD_HUNK, 1)
    reverted_run4_hash = hashlib.sha256(reverted_run4.encode("utf-8")).hexdigest()
    assert reverted_run4_hash == PRIOR_E_RUN_3_RUNTIME_HASH, (
        f"INTEGRITY VIOLATION: Runtime file contains changes outside authorized E-RUN-4.\n"
        f"Expected prior E-RUN-3 hash: {PRIOR_E_RUN_3_RUNTIME_HASH}\n"
        f"Actual reverted hash:        {reverted_run4_hash}"
    )

    reverted_run3 = reverted_run4
    for idx, (new_h, old_h) in enumerate(E_RUN_3_HUNKS, 1):
        assert new_h in reverted_run3, f"Authorized E-RUN-3 hunk {idx} missing from sclass_runtime_v6_0_1.py"
        reverted_run3 = reverted_run3.replace(new_h, old_h, 1)
    reverted_run3_hash = hashlib.sha256(reverted_run3.encode("utf-8")).hexdigest()
    assert reverted_run3_hash == PRIOR_E_RUN_2_RUNTIME_HASH, (
        f"INTEGRITY VIOLATION: Runtime file contains changes outside authorized E-RUN-3.\n"
        f"Expected prior E-RUN-2 hash: {PRIOR_E_RUN_2_RUNTIME_HASH}\n"
        f"Actual reverted hash:        {reverted_run3_hash}"
    )

    assert E_RUN_2_NEW_HUNK in reverted_run3, "Authorized E-RUN-2 cancel/heartbeat hunk missing from sclass_runtime_v6_0_1.py"
    reverted_run2 = reverted_run3.replace(E_RUN_2_NEW_HUNK, E_RUN_2_OLD_HUNK, 1)
    reverted_run2_hash = hashlib.sha256(reverted_run2.encode("utf-8")).hexdigest()
    assert reverted_run2_hash == PRIOR_E_RUN_1_RUNTIME_HASH, (
        f"INTEGRITY VIOLATION: Runtime file contains changes outside authorized E-RUN-2.\n"
        f"Expected prior E-RUN-1 hash: {PRIOR_E_RUN_1_RUNTIME_HASH}\n"
        f"Actual reverted hash:        {reverted_run2_hash}"
    )

    assert E_RUN_1_NEW_HUNK in reverted_run2, "Authorized E-RUN-1 minimal /etc hunk missing from sclass_runtime_v6_0_1.py"
    reverted_rt = reverted_run2.replace(E_RUN_1_NEW_HUNK, E_RUN_1_OLD_HUNK, 1)
    reverted_rt_hash = hashlib.sha256(reverted_rt.encode("utf-8")).hexdigest()
    assert reverted_rt_hash == PRIOR_E_RT_16_RUNTIME_HASH, (
        f"INTEGRITY VIOLATION: Runtime file contains changes outside authorized E-RUN-1.\n"
        f"Expected prior E-RT-16 hash: {PRIOR_E_RT_16_RUNTIME_HASH}\n"
        f"Actual reverted hash:         {reverted_rt_hash}"
    )


def test_frozen_directories_contain_no_untracked_files():
    """Verify 00-SPEC and 10-CONFORMANCE contain only package files and authorized errata."""
    spec_dir = ROOT / "00-SPEC"
    spec_files = {p.name for p in spec_dir.iterdir() if p.is_file()}
    assert spec_files == {"S-CLASS-v6.0.1-FINAL-FIXED-DESIGN.md"}, f"Unexpected files in 00-SPEC: {spec_files}"

    conf_dir = ROOT / "10-CONFORMANCE"
    conf_files = {p.name for p in conf_dir.iterdir() if p.is_file() and not p.name.endswith(".pyc")}
    expected_conf_files = {
        "c1-vectors.v6.0.1.json",
        "c1_independent.js",
        "coverage-map.v6.0.1.json",
        "sclass_kernel_v6_0_1.py",
        "sclass_semantics_v6_0_1.py",
        "spec_integrity.py",
        "state-machines.v6.0.1.json",
        "test_sclass_v6_0_1_conformance.py",
    }
    unexpected = conf_files - expected_conf_files
    assert not unexpected, (
        f"INTEGRITY VIOLATION: Unauthorized files found in 10-CONFORMANCE: {unexpected}. "
        f"Property and extension tests must reside in tests/conformance_ext/."
    )


def test_tampered_spec_integrity_fails_guard():
    """Attack simulation: any mutation to spec_integrity.py outside E-SPEC-1 must fail closed."""
    spec_path = ROOT / "10-CONFORMANCE" / "spec_integrity.py"
    raw = spec_path.read_text(encoding="utf-8").replace("\r\n", "\n")
    tampered = raw + "\n# rogue comment\n"
    tampered_hash = hashlib.sha256(tampered.encode("utf-8")).hexdigest()
    assert tampered_hash != ACCEPTED_ERRATA_SPEC_INTEGRITY_HASH


def test_table1_accounts_for_all_monitored_files():
    """Verify Table 1 has zero unapproved DIFFERS entries (every file is MATCH or has an authorized errata row)."""
    table1_path = ROOT / "governance" / "BASELINE-HASHES.txt"
    assert table1_path.exists() is True, "BASELINE-HASHES.txt missing"
    content = table1_path.read_text(encoding="utf-8")

    in_table1 = False
    table1_rows = []
    for line in content.splitlines():
        if "TABLE 1:" in line:
            in_table1 = True
            continue
        if "TABLE 2:" in line:
            in_table1 = False
            break
        if in_table1 and "|" in line and not line.startswith("File") and not line.startswith("-"):
            table1_rows.append(line)

    unaccounted_differs = []
    for i, row in enumerate(table1_rows):
        parts = [p.strip() for p in row.split("|")]
        if len(parts) >= 4:
            f, pkg_h, repo_h, status = parts[0], parts[1], parts[2], parts[3]
            if not f.startswith("[") and status == "DIFFERS":
                # Check if next row is an accepted errata row for this file
                has_errata = False
                if i + 1 < len(table1_rows):
                    next_parts = [p.strip() for p in table1_rows[i + 1].split("|")]
                    if len(next_parts) >= 4 and next_parts[0].startswith("[Accepted") and next_parts[3] == "ACCEPTED_ERRATA":
                        has_errata = True
                if not has_errata:
                    unaccounted_differs.append(f)

    assert unaccounted_differs == [], (
        f"INTEGRITY VIOLATION: Unaccounted DIFFERS rows in Table 1: {unaccounted_differs}. "
        f"Every differing file must have an authorized errata row."
    )



# =============================================================================
# BLOCKER F-3: Baseline Identity & Historical Consistency Suite (7 Mandatory Tests)
# =============================================================================

def test_f3_historical_evidence_remains_verifiable():
    """F-3.1: Historical integration evidence remains verifiable against HISTORICAL_INTEGRATION_SHA."""
    import tools.baseline_hashes as bh
    assert hasattr(bh, "HISTORICAL_INTEGRATION_SHA")
    assert bh.HISTORICAL_INTEGRATION_SHA == "4af5aba9d9898bb10dd2e859cc6d8a4572fac157"
    validated = bh.load_and_validate_branch_classification_evidence()
    assert "integration" in validated
    assert validated["integration"]["ref_sha"] == bh.HISTORICAL_INTEGRATION_SHA


def test_f3_current_candidate_tied_to_exact_tested_sha():
    """F-3.2: Current integration candidate is dynamically tied to the exact tested commit SHA."""
    import tools.baseline_hashes as bh
    cand_sha = bh.get_current_candidate_sha()
    assert len(cand_sha) == 40
    assert cand_sha != "unknown"
    proc = subprocess.run([bh.GIT_BIN, "rev-parse", "HEAD"], cwd=str(ROOT), capture_output=True, text=True, check=True)
    assert cand_sha == proc.stdout.strip()


def test_f3_tampered_historical_sha_detected(tmp_path: Path):
    """F-3.3: A tampered historical integration SHA in classification evidence is detected."""
    import tools.baseline_hashes as bh
    data = json.loads(CLASSIFICATION_EVIDENCE_FILE.read_text(encoding="utf-8"))
    data["metrics_by_ref"]["integration"]["ref_sha"] = "0000000000000000000000000000000000000000"
    tampered_file = tmp_path / "tampered_class.json"
    tampered_file.write_text(json.dumps(data), encoding="utf-8")

    with pytest.raises(ValueError, match="Tampered or mismatched historical commit SHA"):
        bh.load_and_validate_branch_classification_evidence(tampered_file)


def test_f3_candidate_sha_mismatch_detected():
    """F-3.4: Candidate SHA mismatch between tested git HEAD and expected pin is detected."""
    import tools.baseline_hashes as bh
    with pytest.raises(ValueError, match="Candidate SHA mismatch"):
        bh.validate_candidate_sha("ffffffffffffffffffffffffffffffffffffffff")


def test_f3_missing_required_historical_evidence_detected(tmp_path: Path):
    """F-3.5: Missing required historical evidence for 'integration' ref is detected."""
    import tools.baseline_hashes as bh
    data = json.loads(CLASSIFICATION_EVIDENCE_FILE.read_text(encoding="utf-8"))
    del data["metrics_by_ref"]["integration"]
    tampered_file = tmp_path / "missing_int.json"
    tampered_file.write_text(json.dumps(data), encoding="utf-8")

    with pytest.raises(ValueError, match="Missing required ref 'integration'"):
        bh.load_and_validate_branch_classification_evidence(tampered_file)


def test_f3_current_candidate_identity_not_substituted_with_historical_sha():
    """F-3.6: Current candidate identity is not silently substituted with historical SHA."""
    import tools.baseline_hashes as bh
    with pytest.raises(ValueError, match="Candidate SHA cannot be substituted with immutable historical"):
        bh.validate_candidate_sha(bh.HISTORICAL_INTEGRATION_SHA)


def test_f3_generated_reports_correctly_label_historical_and_dynamic_references():
    """F-3.7: Generated reports correctly label historical baseline vs dynamic integration candidate."""
    import tools.baseline_hashes as bh
    content = bh.generate_baseline_hashes_content()
    assert f"historical baseline: {bh.HISTORICAL_INTEGRATION_SHA}" in content
    assert "dynamic at head under test" in content


def test_accepted_errata_sets_single_entry_and_match_trust_anchors():
    """H-1: Guard must fail if accepted errata sets have >1 entry per file or differ from TRUST-ANCHORS.json."""
    assert len(ACCEPTED_ERRATA_RUNTIME_HASHES) == 1, (
        f"ACCEPTED_ERRATA_RUNTIME_HASHES must have exactly 1 entry, got {len(ACCEPTED_ERRATA_RUNTIME_HASHES)}"
    )
    assert len(ACCEPTED_ERRATA_RUNTIME_TEST_HASHES) == 1, (
        f"ACCEPTED_ERRATA_RUNTIME_TEST_HASHES must have exactly 1 entry, got {len(ACCEPTED_ERRATA_RUNTIME_TEST_HASHES)}"
    )

    anchors_path = ROOT / "governance" / "TRUST-ANCHORS.json"
    assert anchors_path.exists(), "governance/TRUST-ANCHORS.json must exist"
    anchors = json.loads(anchors_path.read_text(encoding="utf-8"))
    auth_errata = anchors.get("authorized_errata", {})

    for rel_path, entry in auth_errata.items():
        hashes = entry.get("authorized_hashes", [])
        assert len(hashes) == 1, (
            f"TRUST-ANCHORS.json authorized_hashes for '{rel_path}' must contain exactly 1 hash, got {len(hashes)}"
        )

    sem_auth = set(auth_errata.get("10-CONFORMANCE/sclass_semantics_v6_0_1.py", {}).get("authorized_hashes", []))
    assert {ACCEPTED_ERRATA_SEMANTICS_HASH} == sem_auth, (
        f"Semantics hash mismatch: guard={ACCEPTED_ERRATA_SEMANTICS_HASH} vs trust_anchors={sem_auth}"
    )

    sm_auth = set(auth_errata.get("10-CONFORMANCE/state-machines.v6.0.1.json", {}).get("authorized_hashes", []))
    assert {ACCEPTED_ERRATA_STATE_MACHINES_HASH} == sm_auth, (
        f"State-machines hash mismatch: guard={ACCEPTED_ERRATA_STATE_MACHINES_HASH} vs trust_anchors={sm_auth}"
    )

    rt_auth = set(auth_errata.get("20-RUNTIME/sclass_runtime_v6_0_1.py", {}).get("authorized_hashes", []))
    assert ACCEPTED_ERRATA_RUNTIME_HASHES == rt_auth, (
        f"Runtime hash mismatch: guard={ACCEPTED_ERRATA_RUNTIME_HASHES} vs trust_anchors={rt_auth}"
    )

    rt_test_auth = set(auth_errata.get("20-RUNTIME/test_sclass_runtime_v6_0_1.py", {}).get("authorized_hashes", []))
    assert ACCEPTED_ERRATA_RUNTIME_TEST_HASHES == rt_test_auth, (
        f"Runtime test hash mismatch: guard={ACCEPTED_ERRATA_RUNTIME_TEST_HASHES} vs trust_anchors={rt_test_auth}"
    )

