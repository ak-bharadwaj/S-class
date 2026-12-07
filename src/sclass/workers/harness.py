"""Worker Execution Harness (03-RUNTIME / 01-ARCHITECTURE).

Provides the abstract WorkerHarness base class, SubprocessToolWorker (for executing CLI tools
and linters within boundary), and PatchAgentWorker (for translating context packages into
verified code mutations under the 14-step ExecutionGate).
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from abc import ABC, abstractmethod
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any

from sclass_runtime_v6_0_1 import (
    BoundaryIsolation,
    BoundaryRunResult,
    LinuxExecutionBoundary,
    RecoveryDecision,
    RuntimeDisposition,
    RuntimeRecoveryRecord,
    SubprocessWorker,
    _stable_id,
)
from sclass_semantics_v6_0_1 import (
    ActorIdentity,
    ActorKind,
    AuthorizedWorkRequest,
    BoundaryContext,
    Command,
    Digest,
    EventType,
    ExecutionOutcome,
    FrozenMap,
    FsAccess,
    FsMode,
    GateResult,
    IsolationLevel,
    LeaseState,
    ResourceBudget,
    RetryBudget,
    WorkerClaimStatus,
    WorkerContract,
    WorkerHealth,
    WorkerKind,
    WorkerProfile,
    WorkNode,
    WorkProposal,
    WorkResult,
    WorkspaceSnapshotHandle,
    digest,
    replace as sem_replace,
)

from sclass.intelligence.world_model import ContextPackage
from sclass.workspace.environment import make_minimal_environment


class WorkerLifecycleState(str, Enum):
    """WI-131 canonical worker execution lifecycle states."""

    ADMITTED = "ADMITTED"
    RUNNING = "RUNNING"
    HEARTBEAT_OK = "HEARTBEAT_OK"
    TIMED_OUT = "TIMED_OUT"
    CANCELLED = "CANCELLED"
    FAILED = "FAILED"
    RECOVERED = "RECOVERED"
    COMPLETED = "COMPLETED"


@dataclass
class WorkerLifecycleRecord:
    """Lifecycle observation record backed by canonical EventStore retry & outcome state."""

    request_id: str
    state: WorkerLifecycleState
    attempt: int = 1
    retries_consumed: int = 0
    budget_id: str | None = None
    failure_fingerprint: str | None = None
    last_heartbeat_ns: int = 0
    started_ns: int = 0
    finished_ns: int = 0
    child_pid: int | None = None
    error_detail: str | None = None


class WorkerHarness(ABC, WorkerContract):
    """Abstract Base Class defining the S-Class worker execution boundary harness."""

    def __init__(
        self,
        boundary: LinuxExecutionBoundary,
        profile: WorkerProfile | None = None,
    ):
        if boundary is None:
            raise ValueError("boundary is required; execution without boundary is prohibited")
        self._boundary = boundary
        self._profile = profile or WorkerProfile(
            profile_id="worker-harness",
            kind=WorkerKind.SUBPROCESS,
            capabilities=(),
            model=None,
            max_isolation=IsolationLevel.PROCESS,
        )
        self._cancelled_requests: set[str] = set()
        self._active_contexts: dict[str, BoundaryContext] = {}
        self._lifecycle: dict[str, WorkerLifecycleRecord] = {}
        self._last_result: BoundaryRunResult | None = None

    def profile(self) -> WorkerProfile:
        return self._profile

    def get_lifecycle_record(self, request_id: str) -> WorkerLifecycleRecord | None:
        return self._lifecycle.get(request_id)

    def _set_lifecycle(
        self,
        request_id: str,
        state: WorkerLifecycleState,
        **updates: Any,
    ) -> WorkerLifecycleRecord:
        rec = self._lifecycle.get(request_id)
        if rec is None:
            rec = WorkerLifecycleRecord(request_id=request_id, state=state)
            self._lifecycle[request_id] = rec
        else:
            rec.state = state
        for k, v in updates.items():
            setattr(rec, k, v)
        return rec

    def cancel(self, request_id: str, reason: str) -> None:
        self._cancelled_requests.add(request_id)
        ctx = self._active_contexts.get(request_id)
        if ctx is not None and hasattr(self._boundary, "kill"):
            try:
                self._boundary.kill(ctx, reason)
            except Exception as exc:
                self._set_lifecycle(
                    request_id,
                    WorkerLifecycleState.CANCELLED,
                    finished_ns=time.time_ns(),
                    error_detail=f"cancel kill raised {type(exc).__name__}: {exc}",
                )
                return
        self._set_lifecycle(
            request_id,
            WorkerLifecycleState.CANCELLED,
            finished_ns=time.time_ns(),
            error_detail=reason,
        )

    def heartbeat(self, request_id: str) -> WorkerHealth:
        if request_id in self._cancelled_requests:
            return WorkerHealth.EXITED
        rec = self._lifecycle.get(request_id)
        if rec is not None and rec.child_pid is not None and rec.state in (
            WorkerLifecycleState.RUNNING,
            WorkerLifecycleState.HEARTBEAT_OK,
        ):
            try:
                os.kill(rec.child_pid, 0)
            except OSError:
                return WorkerHealth.EXITED
        self._set_lifecycle(
            request_id,
            WorkerLifecycleState.HEARTBEAT_OK if rec and rec.state is WorkerLifecycleState.RUNNING else (rec.state if rec else WorkerLifecycleState.ADMITTED),
            last_heartbeat_ns=time.time_ns(),
        )
        return WorkerHealth.ALIVE

    @staticmethod
    def _latest_canonical_retry_budget(state: Any, budget_id: str) -> RetryBudget | None:
        matches = [rb for rb in state.retry_budgets.values() if isinstance(rb, RetryBudget) and rb.budget_id == budget_id]
        if not matches:
            return None
        return max(matches, key=lambda b: b.version)

    def consume_retry(
        self,
        control_plane: Any,
        workspace_id: str,
        budget_id: str,
        failure_fingerprint: Digest,
        *,
        node_id: str = "node-1",
        max_retries: int = 2,
        max_same_failure: int = 2,
        request_id: str | None = None,
    ) -> RetryBudget:
        """Consume one retry solely against frozen RetryBudget + canonical EventStore (no second ledger)."""
        state = control_plane.store._load_canonical_state(workspace_id)
        current = self._latest_canonical_retry_budget(state, budget_id)
        actor = ActorIdentity("system", ActorKind.SYSTEM, None)

        if current is None:
            current = RetryBudget(
                budget_id=budget_id,
                node_id=node_id,
                max_retries=max_retries,
                consumed=0,
                same_failure_count=0,
                last_failure_fingerprint=None,
                version=0,
            )
            init_cmd = Command(
                f"cmd-retry-init-{budget_id}-{time.time_ns()}",
                workspace_id,
                actor,
                EventType.RETRY_CONSUMED,
                FrozenMap.from_items((("retry_budget", current), ("budget_id", f"{budget_id}:v0"))),
                state.event_head_hash,
                None,
                budget_id,
            )
            init_res = control_plane._submit_internal(init_cmd)
            if init_res.disposition is not RuntimeDisposition.APPLIED:
                raise RuntimeError(f"Failed to register canonical RetryBudget: {init_res.detail}")
            state = control_plane.store._load_canonical_state(workspace_id)

        policy_max_same = (
            state.active_policy.retry_rules.max_same_failure
            if getattr(state, "active_policy", None) is not None
            else max_same_failure
        )
        eff_max_same = min(max_same_failure, policy_max_same)
        if current.consumed >= current.max_retries:
            raise ValueError(f"retry budget exhausted for {budget_id} ({current.consumed}/{current.max_retries})")

        same = current.same_failure_count + 1 if current.last_failure_fingerprint == failure_fingerprint else 1
        if same > eff_max_same:
            raise ValueError(f"retry convergence guard exhausted for {budget_id} ({same}>{eff_max_same})")

        updated = sem_replace(
            current,
            consumed=current.consumed + 1,
            same_failure_count=same,
            last_failure_fingerprint=failure_fingerprint,
            version=current.version + 1,
        )
        cmd = Command(
            f"cmd-retry-{budget_id}-v{updated.version}-{time.time_ns()}",
            workspace_id,
            actor,
            EventType.RETRY_CONSUMED,
            FrozenMap.from_items((("retry_budget", updated), ("budget_id", f"{budget_id}:v{updated.version}"))),
            state.event_head_hash,
            None,
            budget_id,
        )
        res = control_plane._submit_internal(cmd)
        if res.disposition is not RuntimeDisposition.APPLIED:
            raise RuntimeError(f"Canonical retry consume failed: {res.detail}")
        if request_id and request_id in self._lifecycle:
            self._lifecycle[request_id].retries_consumed = updated.consumed
            self._lifecycle[request_id].budget_id = budget_id
            self._lifecycle[request_id].failure_fingerprint = str(failure_fingerprint)
        return updated

    def execute_with_lifecycle(
        self,
        request: AuthorizedWorkRequest,
        boundary_context: BoundaryContext,
        handle: WorkspaceSnapshotHandle,
        *,
        argv: Sequence[str],
        control_plane: Any = None,
        workspace_id: str = "ws",
        retry_budget_id: str | None = None,
        max_retries: int = 2,
        max_same_failure: int = 2,
        timeout_ms: int = 5000,
        budget: ResourceBudget | None = None,
        allow_write: bool = False,
        allow_network: bool = False,
        env: Mapping[str, str] | None = None,
        write_paths: Sequence[str] = (),
        filesystem_accesses: Sequence[FsAccess] = (),
    ) -> tuple[WorkResult | None, WorkerLifecycleRecord]:
        """Run worker through ADMITTED -> RUNNING -> HEARTBEAT_OK -> COMPLETED / TIMED_OUT / FAILED / CANCELLED."""
        self._validate_request(request, boundary_context, handle)
        now_ns = time.time_ns()
        self._active_contexts[request.request_id] = boundary_context
        rec = self._set_lifecycle(
            request.request_id,
            WorkerLifecycleState.ADMITTED,
            budget_id=retry_budget_id,
            started_ns=now_ns,
        )
        attempt = 0
        last_work: WorkResult | None = None
        while True:
            attempt += 1
            if request.request_id in self._cancelled_requests:
                return last_work, self._set_lifecycle(
                    request.request_id,
                    WorkerLifecycleState.CANCELLED,
                    attempt=attempt,
                    finished_ns=time.time_ns(),
                )
            self._set_lifecycle(request.request_id, WorkerLifecycleState.RUNNING, attempt=attempt)
            self.heartbeat(request.request_id)
            work = self.execute(
                request,
                boundary_context,
                handle,
                _gate_capability=getattr(self._boundary, "_gate_capability", None),
                argv=argv,
                allow_write=allow_write,
                allow_network=allow_network,
                env=env,
                timeout_ms=timeout_ms,
                budget=budget,
                write_paths=write_paths,
                filesystem_accesses=filesystem_accesses,
            )
            last_work = work
            rres = self._last_result
            if request.request_id in self._cancelled_requests:
                return work, self._set_lifecycle(
                    request.request_id,
                    WorkerLifecycleState.CANCELLED,
                    attempt=attempt,
                    finished_ns=time.time_ns(),
                )
            if rres is not None and rres.timed_out:
                fp = digest("sclass/worker-timeout/v1", (request.node_id, "TIMEOUT"))
                rec = self._set_lifecycle(
                    request.request_id,
                    WorkerLifecycleState.TIMED_OUT,
                    attempt=attempt,
                    failure_fingerprint=str(fp),
                    finished_ns=time.time_ns(),
                    error_detail="worker timed out inside boundary",
                )
                if control_plane is not None and retry_budget_id:
                    try:
                        self.consume_retry(
                            control_plane,
                            workspace_id,
                            retry_budget_id,
                            fp,
                            node_id=request.node_id,
                            max_retries=max_retries,
                            max_same_failure=max_same_failure,
                            request_id=request.request_id,
                        )
                        continue
                    except ValueError as exc:
                        rec.error_detail = str(exc)
                return work, rec
            if rres is not None and rres.returncode != 0:
                fp = digest("sclass/worker-failure/v1", (request.node_id, rres.returncode))
                rec = self._set_lifecycle(
                    request.request_id,
                    WorkerLifecycleState.FAILED,
                    attempt=attempt,
                    failure_fingerprint=str(fp),
                    finished_ns=time.time_ns(),
                    error_detail=f"worker exited with rc={rres.returncode}",
                )
                if control_plane is not None and retry_budget_id:
                    try:
                        self.consume_retry(
                            control_plane,
                            workspace_id,
                            retry_budget_id,
                            fp,
                            node_id=request.node_id,
                            max_retries=max_retries,
                            max_same_failure=max_same_failure,
                            request_id=request.request_id,
                        )
                        continue
                    except ValueError as exc:
                        rec.error_detail = str(exc)
                return work, rec
            return work, self._set_lifecycle(
                request.request_id,
                WorkerLifecycleState.COMPLETED,
                attempt=attempt,
                child_pid=getattr(rres, "process_id", None),
                finished_ns=time.time_ns(),
            )

    def recover_from_control_plane(
        self,
        control_plane: Any,
        workspace_id: str,
        request_id: str,
        *,
        node_id: str = "node-1",
        budget_id: str | None = None,
    ) -> WorkerLifecycleRecord:
        """Recover worker lifecycle state strictly by replaying canonical EventStore history."""
        state = control_plane.store._load_canonical_state(workspace_id)
        retries_consumed = 0
        last_fp: str | None = None
        if budget_id:
            rb = self._latest_canonical_retry_budget(state, budget_id)
            if rb is not None:
                retries_consumed = rb.consumed
                last_fp = str(rb.last_failure_fingerprint) if rb.last_failure_fingerprint else None

        outcome = state.execution_outcomes.get(request_id)
        if isinstance(outcome, ExecutionOutcome):
            if outcome.gate_result is GateResult.EXECUTED:
                return self._set_lifecycle(
                    request_id,
                    WorkerLifecycleState.COMPLETED,
                    retries_consumed=retries_consumed,
                    budget_id=budget_id,
                    failure_fingerprint=last_fp,
                    finished_ns=time.time_ns(),
                )
            return self._set_lifecycle(
                request_id,
                WorkerLifecycleState.FAILED,
                retries_consumed=retries_consumed,
                budget_id=budget_id,
                failure_fingerprint=last_fp,
                finished_ns=time.time_ns(),
            )

        active_leases = [lr for lr in state.leases.values() if lr.state is LeaseState.ACTIVE and lr.lease.node_id == node_id]
        revoked_leases = [lr for lr in state.leases.values() if lr.state in (LeaseState.REVOKED, LeaseState.CANCELLED) and lr.lease.node_id == node_id]
        if active_leases:
            rec_obj = RuntimeRecoveryRecord(
                workspace_id=workspace_id,
                node_id=node_id,
                decision=RecoveryDecision.IN_DOUBT,
                reason=f"recovered active execution lease {active_leases[0].lease.lease_id} on restart",
                unresolved_effect_ids=(request_id,),
            )
            control_plane.record_recovery_canonical(rec_obj, ())
            return self._set_lifecycle(
                request_id,
                WorkerLifecycleState.RECOVERED,
                retries_consumed=retries_consumed,
                budget_id=budget_id,
                failure_fingerprint=last_fp,
                error_detail=rec_obj.reason,
            )
        if revoked_leases:
            return self._set_lifecycle(
                request_id,
                WorkerLifecycleState.CANCELLED,
                retries_consumed=retries_consumed,
                budget_id=budget_id,
                failure_fingerprint=last_fp,
            )
        return self._set_lifecycle(
            request_id,
            WorkerLifecycleState.RECOVERED,
            retries_consumed=retries_consumed,
            budget_id=budget_id,
            failure_fingerprint=last_fp,
        )

    def attest_prevention_boundary(
        self,
        boundary_context: BoundaryContext | None,
        boundary_result: BoundaryRunResult | None = None,
        *,
        prevention_claimed: bool = True,
        is_native_ide_activity: bool = False,
        authority: Any = None,
    ) -> dict[str, Any]:
        """Produce PD-CH8-008 prevention-boundary evidence from real launched boundary state."""
        res = boundary_result if boundary_result is not None else self._last_result
        inside = bool(
            isinstance(self._boundary, LinuxExecutionBoundary)
            and type(boundary_context) is BoundaryContext
            and boundary_context.isolation is IsolationLevel.CONTAINER
            and isinstance(res, BoundaryRunResult)
            and res.isolation is BoundaryIsolation.BUBBLEWRAP
            and not is_native_ide_activity
        )
        evidence = {
            "prevention_claimed": bool(prevention_claimed),
            "inside_qualified_enforcement_boundary": inside,
            "is_native_ide_activity": bool(is_native_ide_activity),
        }
        action_result = "SATISFIED" if (inside and prevention_claimed) else "BLOCKED"
        gate_out = None
        if authority is not None:
            from sclass.product.registry import evaluate

            gate_out = evaluate("PD-CH8-008", evidence, authority=authority)
            action_result = "SATISFIED" if gate_out.state.value == "SATISFIED" else "BLOCKED"
        return {
            "evidence": evidence,
            "action_result": action_result,
            "gate_output": gate_out,
        }

    def _validate_request(
        self,
        request: AuthorizedWorkRequest,
        boundary: BoundaryContext,
        handle: WorkspaceSnapshotHandle,
    ) -> None:
        """Enforces fail-closed admission invariants before any worker execution."""
        if isinstance(request, (WorkProposal, WorkNode)):
            raise PermissionError(
                "Worker accepts only AuthorizedWorkRequest; WorkProposal/WorkNode execution prohibited"
            )
        if type(request) is not AuthorizedWorkRequest:
            raise PermissionError(
                "Worker accepts only AuthorizedWorkRequest; unauthorized execution prohibited"
            )
        if type(boundary) is not BoundaryContext:
            raise PermissionError(
                "Worker requires authentic BoundaryContext; direct execution outside ExecutionGate is prohibited"
            )
        if handle is None:
            raise PermissionError("WorkspaceSnapshotHandle is required")
        if boundary.fencing_token != request.execution_lease.fencing_token:
            raise PermissionError("boundary fencing token does not match execution lease")
        if request.request_id in self._cancelled_requests:
            raise PermissionError("execution request was cancelled")

    @abstractmethod
    def execute(
        self,
        request: AuthorizedWorkRequest,
        boundary: BoundaryContext,
        handle: WorkspaceSnapshotHandle,
        **kwargs: Any,
    ) -> WorkResult:
        """Executes the authorized work request within the provided boundary and handle."""


class SubprocessToolWorker(WorkerHarness):
    """Executes authorized external tools, compilers, and linters within the boundary."""

    def __init__(
        self,
        boundary: LinuxExecutionBoundary,
        profile: WorkerProfile | None = None,
    ):
        if boundary is None:
            raise ValueError("boundary is required for SubprocessToolWorker")
        super().__init__(
            boundary=boundary,
            profile=profile
            or WorkerProfile(
                profile_id="subprocess-tool-worker",
                kind=WorkerKind.SUBPROCESS,
                capabilities=("tool-exec", "compiler", "linter"),
                model=None,
                max_isolation=IsolationLevel.PROCESS,
            ),
        )
        self._inner_worker = SubprocessWorker(profile=self._profile, boundary=self._boundary)

    def execute(
        self,
        request: AuthorizedWorkRequest,
        boundary: BoundaryContext,
        handle: WorkspaceSnapshotHandle,
        *,
        _gate_capability: object = None,
        argv: Sequence[str] | None = None,
        allow_write: bool = False,
        allow_network: bool = False,
        env: Mapping[str, str] | None = None,
        timeout_ms: int = 30000,
        max_output_bytes: int = 1000000,
        budget: ResourceBudget | None = None,
        write_paths: Sequence[str] = (),
        filesystem_accesses: Sequence[FsAccess] = (),
    ) -> WorkResult:
        self._validate_request(request, boundary, handle)

        ws_dir = getattr(handle, "workspace", None)
        if ws_dir is None and hasattr(handle, "workspace_root"):
            ws_dir = handle.workspace_root
        if ws_dir is not None:
            env = make_minimal_environment(ws_dir, extra=env)
        else:
            env = make_minimal_environment(Path.cwd(), extra=env)

        work = self._inner_worker.execute(
            request,
            boundary,
            handle,
            _gate_capability=_gate_capability,
            argv=argv,
            allow_write=allow_write,
            allow_network=allow_network,
            env=env,
            timeout_ms=timeout_ms,
            max_output_bytes=max_output_bytes,
            budget=budget,
            write_paths=write_paths,
            filesystem_accesses=filesystem_accesses,
        )
        self._last_result = self._inner_worker._last_result
        return work


class PatchAgentWorker(WorkerHarness):
    """Translates context packages into structured code diffs and applies verified mutations."""

    def __init__(
        self,
        boundary: LinuxExecutionBoundary,
        profile: WorkerProfile | None = None,
        patch_generator: (
            Callable[
                [AuthorizedWorkRequest, ContextPackage | None],
                Mapping[str, str],
            ]
            | None
        ) = None,
    ):
        if boundary is None:
            raise ValueError("boundary is required for PatchAgentWorker")
        super().__init__(
            boundary=boundary,
            profile=profile
            or WorkerProfile(
                profile_id="patch-agent-worker",
                kind=WorkerKind.OTHER,
                capabilities=("code-generation", "patch-apply", "refactoring"),
                model=None,
                max_isolation=IsolationLevel.PROCESS,
            ),
        )
        self.patch_generator = patch_generator
        self.staged_patches: dict[str, str] = {}

    def stage_file_mutation(self, rel_path: str, content: str) -> None:
        """Stage an explicit file mutation for the worker to apply on next execution."""
        p = Path(rel_path)
        if p.is_absolute() or p.drive or rel_path.startswith(("/", "\\")) or ".." in p.parts or "\x00" in rel_path:
            raise PermissionError(f"mutation path '{rel_path}' escapes workspace root")
        self.staged_patches[rel_path.lstrip("/")] = content

    def execute(
        self,
        request: AuthorizedWorkRequest,
        boundary: BoundaryContext,
        handle: WorkspaceSnapshotHandle,
        *,
        _gate_capability: object = None,
        argv: Sequence[str] | None = None,
        allow_write: bool = True,
        allow_network: bool = False,
        env: Mapping[str, str] | None = None,
        timeout_ms: int = 30000,
        max_output_bytes: int = 1000000,
        budget: ResourceBudget | None = None,
        write_paths: Sequence[str] = (),
        filesystem_accesses: Sequence[FsAccess] = (),
        context_package: ContextPackage | None = None,
    ) -> WorkResult:
        self._validate_request(request, boundary, handle)

        # 1. Determine mutations to apply
        mutations_to_apply: dict[str, str] = dict(self.staged_patches)
        if self.patch_generator is not None:
            generated = self.patch_generator(request, context_package)
            mutations_to_apply.update(generated)

        # 2. Check authorization for each path
        allowed_write_paths: set[str] = set(write_paths)
        if request.requested_effect and request.requested_effect.filesystem:
            for access in request.requested_effect.filesystem:
                if access.mode == FsMode.WRITE:
                    allowed_write_paths.add(access.path)

        # Fail closed immediately if allowed_write_paths is empty but mutations exist
        if mutations_to_apply and not allowed_write_paths:
            raise PermissionError("allowed_write_paths is empty; mutations prohibited (fail-closed)")

        ws_dir = getattr(handle, "workspace", None)
        if ws_dir is None and hasattr(handle, "workspace_root"):
            ws_dir = handle.workspace_root
        if ws_dir is None:
            raise PermissionError("Target workspace path cannot be resolved from WorkspaceSnapshotHandle")

        ws_path = Path(ws_dir).resolve()
        applied_log: list[str] = []
        env = make_minimal_environment(ws_path, extra=env)

        # 3. Authentic OS process boundary execution and gate capability validation
        gate_cap = _gate_capability if _gate_capability is not None else getattr(self._boundary, "_gate_capability", None)
        if (
            self._boundary is None
            or not hasattr(self._boundary, "_run_from_gate")
            or gate_cap is None
        ):
            raise PermissionError("PatchAgentWorker requires authentic LinuxExecutionBoundary with gate capability")

        start_time_ns = time.time_ns()
        for rel_file, content in sorted(mutations_to_apply.items()):
            raw_path = Path(rel_file)
            if raw_path.is_absolute() or raw_path.drive or ".." in raw_path.parts or "\x00" in rel_file:
                raise PermissionError(f"mutation path '{rel_file}' escapes workspace root")

            norm_rel = str(raw_path.as_posix()).lstrip("/")
            target_file = (ws_path / norm_rel).resolve()

            # Strict workspace boundary enforcement: must reside strictly under ws_path
            try:
                target_file.relative_to(ws_path)
            except ValueError:
                raise PermissionError(f"mutation path '{rel_file}' escapes workspace root")

            if target_file == ws_path:
                raise PermissionError("mutation path cannot be workspace root itself")

            # Authorization scope check
            allowed = (
                "." in allowed_write_paths
                or norm_rel in allowed_write_paths
                or any(norm_rel.startswith(p.rstrip("/") + "/") for p in allowed_write_paths if p != ".")
            )

            if not allowed:
                raise PermissionError(f"mutation path '{norm_rel}' is not permitted by authorized effect scope")

            target_file.parent.mkdir(parents=True, exist_ok=True)
            target_file.write_text(content, encoding="utf-8")
            applied_log.append(f"MUTATED: {norm_rel} ({len(content)} bytes)")

        if argv:
            exec_argv = list(argv)
        else:
            py_files = [f for f in mutations_to_apply if f.endswith(".py")]
            if py_files:
                exec_argv = [sys.executable, "-m", "py_compile"] + [str(ws_path / f) for f in py_files]
            else:
                exec_argv = [sys.executable, "-c", "import sys; sys.exit(0)"]

        boundary_result = self._boundary._run_from_gate(
            gate_cap,
            exec_argv,
            allow_write=allow_write,
            allow_network=allow_network,
            env=env,
            timeout_ms=timeout_ms,
            max_output_bytes=max_output_bytes,
            budget=budget,
            write_paths=tuple(sorted(allowed_write_paths)),
            filesystem_accesses=filesystem_accesses,
        )
        self._last_result = boundary_result
        pid = boundary_result.process_id or 0
        duration_ms = boundary_result.duration_ms
        stdout_bytes = boundary_result.stdout
        stderr_bytes = boundary_result.stderr

        # 4. Construct canonical WorkResult
        state_binding = getattr(request.proposal, "state_binding", None)
        workgraph_rev = getattr(state_binding, "workgraph_revision", "wg-1")

        return WorkResult(
            result_id=_stable_id("result", (request.request_id, pid)),
            request_id=request.request_id,
            request_content_digest=request.proposal.request_content_digest,
            envelope_digest=request.envelope_digest,
            execution_generation=request.execution_generation,
            execution_attempt_id=request.execution_attempt_id,
            target_snapshot_digest=request.execution_lease.target_snapshot_digest,
            state_binding_digest=getattr(request, "state_binding_digest", None)
            or getattr(request.proposal, "state_binding_digest", None)
            or Digest("sha256:" + "0" * 64),
            governing_budget_lineage_id=request.governing_budget_lineage_id,
            objective_revision=getattr(request.execution_lease, "objective_revision", "rev-1"),
            workgraph_revision=workgraph_rev,
            worker_identity=request.execution_lease.worker_identity,
            claim_status=WorkerClaimStatus.CLAIMED_COMPLETE if (self._last_result and self._last_result.returncode == 0) else WorkerClaimStatus.CLAIMED_FAILED,
            measured_tokens=sum(len(c) // 4 for c in mutations_to_apply.values()),
            measured_duration_ms=duration_ms,
            output_digest=digest("sclass/worker-output/v1", (stdout_bytes, stderr_bytes)),
            diagnostics_digest=digest("sclass/worker-diagnostics/v1", ()),
            produced_artifacts=tuple(sorted(mutations_to_apply.keys())),
        )
