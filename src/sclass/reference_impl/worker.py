"""Non-authoritative reference scaffold worker implementation satisfying WorkerContract.

Cannot manufacture authority or write directly to canonical storage.
Provided for development, testing, and reference execution; not an authoritative
production execution runtime.
"""
from __future__ import annotations

import os
import signal
import time
from pathlib import Path
from typing import Callable, Optional, Sequence

from sclass_semantics_v6_0_1 import (
    AuthorizedWorkRequest,
    BoundaryContext,
    Digest,
    UtcInstant,
    WorkerClaimStatus,
    WorkerContract,
    WorkerHealth,
    WorkerProfile,
    WorkResult,
    WorkspaceSnapshotHandle,
    digest,
    target_snapshot_digest,
)


class ReferenceWorker(WorkerContract):
    """Non-authoritative reference scaffold worker implementation satisfying WorkerContract.

    Cannot manufacture authority or write directly to canonical storage.
    Enforces fail-closed cancellation, heartbeat verification, and honest claim status.
    """

    def __init__(self, profile: WorkerProfile, execution_callback: Optional[Callable] = None):
        self._profile = profile
        self._callback = execution_callback
        self._cancelled_requests: set[str] = set()
        self._cancel_requested: set[str] = set()
        self._running_pids: dict[str, int] = {}
        self._last_result = None
        self._last_kill_error: Optional[Exception] = None

    @staticmethod
    def _is_pid_terminated(pid: int) -> bool:
        """Return True only when OS proves pid is absent or zombie/dead (never on PermissionError)."""
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        except (PermissionError, OSError):
            return False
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

    def register_pid(self, request_id: str, pid: int) -> None:
        """Register a real operating system PID executing on behalf of request_id."""
        self._running_pids[request_id] = pid

    def cancel(self, request_id: str, reason: str) -> None:
        """A6-R1 / MF-03b: Cancellation marks intent; termination requires confirmed OS absence."""
        self._cancel_requested.add(request_id)
        pid = self._running_pids.get(request_id)
        if pid is None:
            # No OS PID registered: cannot confirm termination; do not add to _cancelled_requests.
            return
        try:
            if hasattr(os, "killpg") and hasattr(os, "getpgid"):
                try:
                    is_leader = os.getpgid(pid) == pid
                except ProcessLookupError:
                    self._last_kill_error = None
                    self._cancelled_requests.add(request_id)
                    return
                if is_leader:
                    try:
                        os.killpg(pid, signal.SIGKILL)
                    except ProcessLookupError:
                        if not self._is_pid_terminated(pid):
                            os.kill(pid, signal.SIGKILL)
                else:
                    os.kill(pid, signal.SIGKILL)
            else:
                os.kill(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        except Exception as e:
            self._last_kill_error = e
            return
        for _ in range(20):
            if self._is_pid_terminated(pid):
                self._last_kill_error = None
                self._cancelled_requests.add(request_id)
                return
            time.sleep(0.01)
        self._last_kill_error = RuntimeError(f"PID {pid} still alive after SIGKILL")

    def heartbeat(self, request_id: str) -> WorkerHealth:
        """A6-R1 / MF-03b: Heartbeat verification.

        Only verified process absence for the gate-owned PID identity can establish EXITED.
        PermissionError, unverified OS errors, and no-PID cancellations must not report EXITED.
        """
        pid = self._running_pids.get(request_id)
        if pid is not None:
            try:
                if hasattr(os, "killpg"):
                    os.killpg(pid, 0)
                else:
                    os.kill(pid, 0)
                # Process or group still visible: check whether the specific pid is zombie/dead.
                if self._is_pid_terminated(pid):
                    return WorkerHealth.EXITED
                return WorkerHealth.ALIVE
            except ProcessLookupError:
                # killpg raises ESRCH if pid is not a group leader; verify the pid directly.
                if self._is_pid_terminated(pid):
                    return WorkerHealth.EXITED
                return WorkerHealth.ALIVE
            except (PermissionError, OSError):
                # PermissionError or unverified OS error: CANNOT prove process absence.
                return WorkerHealth.ALIVE

        # No PID was registered: cannot prove process absence -> never report EXITED (MF-03b).
        return WorkerHealth.ALIVE

    def execute(
        self,
        request: AuthorizedWorkRequest,
        boundary: Optional[BoundaryContext] = None,
        handle: Optional[WorkspaceSnapshotHandle] = None,
    ) -> WorkResult:
        """A6.2: Execute work request fail-closed.

        Never fabricates synthetic successful results or default-pass claims.
        Missing execution or capability produces CLAIMED_FAILED.
        Requires authentic digests and state revisions; never falls back to zero digests.
        """
        measured_tokens: Optional[int] = None
        measured_duration_ms: Optional[int] = None

        if request.request_id in self._cancelled_requests or request.request_id in self._cancel_requested:
            claim_status = WorkerClaimStatus.CANCELLED
        elif self._callback:
            cb_out = self._callback(request, boundary, handle)
            if request.request_id in self._cancel_requested:
                # Cancel arrived during callback execution: confirm kill if PID registered.
                if request.request_id in self._running_pids and request.request_id not in self._cancelled_requests:
                    self.cancel(request.request_id, "cancelled during execution")
                claim_status = (
                    WorkerClaimStatus.CANCELLED
                    if request.request_id in self._cancelled_requests
                    else WorkerClaimStatus.CLAIMED_FAILED
                )
            elif isinstance(cb_out, WorkerClaimStatus):
                claim_status = cb_out
            elif isinstance(cb_out, tuple) and len(cb_out) == 3:
                claim_status, measured_tokens, measured_duration_ms = cb_out
            elif isinstance(cb_out, dict):
                claim_status = cb_out.get("claim_status", WorkerClaimStatus.CLAIMED_FAILED)
                measured_tokens = cb_out.get("measured_tokens")
                measured_duration_ms = cb_out.get("measured_duration_ms")
            elif hasattr(cb_out, "claim_status"):
                claim_status = cb_out.claim_status
                measured_tokens = getattr(cb_out, "measured_tokens", None)
                measured_duration_ms = getattr(cb_out, "measured_duration_ms", None)
            else:
                claim_status = WorkerClaimStatus.CLAIMED_FAILED
        else:
            claim_status = WorkerClaimStatus.CLAIMED_FAILED

        out_digest = digest("sclass/worker-out/v1", (request.request_id, claim_status.value))
        diag_digest = digest("sclass/worker-diag/v1", (request.request_id, claim_status.value))
        binding_digest = getattr(request, "state_binding_digest", None)
        if not binding_digest:
            raise ValueError("ReferenceWorker.execute requires authentic state_binding_digest")

        if hasattr(request, "proposal") and hasattr(request.proposal, "request_content_digest"):
            req_content_digest = request.proposal.request_content_digest
        else:
            req_content_digest = getattr(request, "request_content_digest", None)

        if not req_content_digest or req_content_digest == Digest("sha256:" + "0" * 64):
            raise ValueError("ReferenceWorker.execute requires authentic request_content_digest")

        target_digest = getattr(request, "target_snapshot_digest", None)
        if target_digest is None:
            if hasattr(request, "target_snapshot") and request.target_snapshot is not None:
                target_digest = target_snapshot_digest(request.target_snapshot)
            elif hasattr(request, "execution_lease") and hasattr(request.execution_lease, "target_snapshot_digest"):
                target_digest = request.execution_lease.target_snapshot_digest

        if not target_digest or target_digest == Digest("sha256:" + "0" * 64):
            raise ValueError("ReferenceWorker.execute requires authentic target_snapshot_digest")

        state_binding = None
        if hasattr(request, "proposal") and hasattr(request.proposal, "state_binding"):
            state_binding = request.proposal.state_binding
        elif hasattr(request, "state_binding"):
            state_binding = request.state_binding

        if state_binding is None:
            raise ValueError("ReferenceWorker.execute requires authentic StateBinding")

        obj_rev = getattr(state_binding, "objective_revision", None)
        wg_rev = getattr(state_binding, "workgraph_revision", None)
        if not obj_rev or not wg_rev:
            raise ValueError("ReferenceWorker.execute requires authentic objective and workgraph revisions")

        return WorkResult(
            result_id=f"work-result-{request.request_id}",
            request_id=request.request_id,
            request_content_digest=req_content_digest,
            envelope_digest=request.envelope_digest,
            execution_generation=request.execution_generation,
            execution_attempt_id=request.execution_attempt_id,
            target_snapshot_digest=target_digest,
            state_binding_digest=binding_digest,
            governing_budget_lineage_id=request.governing_budget_lineage_id,
            objective_revision=obj_rev,
            workgraph_revision=wg_rev,
            worker_identity=self._profile.profile_id,
            claim_status=claim_status,
            measured_tokens=measured_tokens,
            measured_duration_ms=measured_duration_ms,
            output_digest=out_digest,
            diagnostics_digest=diag_digest,
            produced_artifacts=(),
        )

    @staticmethod
    def is_admissible(result: WorkResult) -> bool:
        """Determines whether a WorkResult is admissible.

        Results with absent measurements (None) are inadmissible.
        """
        if result is None:
            return False
        if getattr(result, "measured_tokens", None) is None:
            return False
        if getattr(result, "measured_duration_ms", None) is None:
            return False
        return True


def is_work_result_admissible(result: WorkResult) -> bool:
    """Convenience helper to check admissibility of a WorkResult."""
    return ReferenceWorker.is_admissible(result)


