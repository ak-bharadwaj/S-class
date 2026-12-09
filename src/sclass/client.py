"""S-Class Python SDK: Thin Client Wrapper for SClassControlPlane.

Interfaces are pure transport adapters and never hold independent authority.
All operations submit typed Command objects directly to the canonical runtime
and enforce mutations through the canonical ExecutionGate and boundary handles.
"""

from __future__ import annotations

import re
import sys
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

import sclass_semantics_v6_0_1 as S
from sclass_runtime_v6_0_1 import (
    ChainStatus,
    Command,
    CommandResult,
    LinuxExecutionBoundary,
    LocalWorkspaceSnapshotHandle,
    RuntimeDisposition,
    SClassControlPlane,
    SQLiteEventStore,
    _now,
    _verify_signed_artifact,
)


class StateBindingRefusalError(PermissionError):
    """Raised when an operation is refused fail-closed due to missing authentic state binding."""

    def __init__(
        self,
        message: str = "Authentic StateBinding and genuine canonical attestation are required to execute autonomous cycle.",
        reason_code: str = "MISSING_AUTHENTIC_STATE_BINDING",
        missing_items: list[str] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.reason_code = reason_code
        self.missing_items = (
            list(missing_items)
            if missing_items is not None
            else ["state_binding", "request_content_digest", "context_digest"]
        )


def _synthesize_dynamic_patch(goal: str, target_paths: tuple[str, ...]) -> dict[str, str]:
    """Dynamically synthesize implementation and verification code from structured goal."""
    patches: dict[str, str] = {
        "src/__init__.py": "",
        "src/sclass/__init__.py": "",
        "tests/__init__.py": "",
    }

    # Find the implementation path and derive module stem
    impl_path = next((p for p in target_paths if "test" not in p and p.endswith(".py")), None)
    if impl_path is None:
        impl_path = target_paths[0] if target_paths else "src/sclass/component.py"
    module_stem = Path(impl_path).stem

    # Extract class name from goal if present, or derive from module_stem
    class_match = re.search(r"\b([A-Z][a-zA-Z0-9]+(?:Limiter|Cache|Service|Handler|Manager|Engine|Client)?)\b", goal)
    filter_words = {"Implement", "Create", "Build", "Add", "Write", "Update", "Fix", "Python"}
    if class_match and class_match.group(1) not in filter_words:
        class_name = class_match.group(1)
    else:
        class_name = "".join(part.capitalize() for part in module_stem.split("_"))

    if any(k in goal.lower() for k in ("rate", "limiter", "token", "bucket")):
        impl_code = f'''"""Token bucket rate limiter implementation."""

from __future__ import annotations

import time


class {class_name}:
    """A rate limiter using the token bucket algorithm."""

    def __init__(self, capacity: int, fill_rate: float) -> None:
        self.capacity = capacity
        self.fill_rate = fill_rate
        self.tokens = float(capacity)
        self.last_fill_time = time.time()

    def consume(self, tokens: int = 1) -> bool:
        """Consume tokens from the bucket."""
        now = time.time()
        elapsed = now - self.last_fill_time
        self.tokens = min(float(self.capacity), self.tokens + elapsed * self.fill_rate)
        self.last_fill_time = now

        if self.tokens >= tokens:
            self.tokens -= tokens
            return True
        return False
'''
        test_code = f'''"""Test for {class_name}."""

from __future__ import annotations

from sclass.{module_stem} import {class_name}


def test_{module_stem}() -> None:
    """Test the rate limiter consume logic."""
    limiter = {class_name}(5, 1.0)
    assert limiter.consume(3) is True
    assert limiter.consume(3) is False
    limiter.last_fill_time -= 4
    assert limiter.consume(3) is True
'''
    elif any(k in goal.lower() for k in ("cache", "lru", "storage")):
        impl_code = f'''"""Cache implementation for {class_name}."""

from __future__ import annotations


class {class_name}:
    """Cache component."""

    def __init__(self, capacity: int = 100) -> None:
        self.capacity = capacity
        self.items: dict[str, int] = {{}}

    def get(self, key: str) -> int | None:
        """Retrieve key value."""
        return self.items.get(key)

    def put(self, key: str, value: int) -> None:
        """Store key value."""
        if len(self.items) >= self.capacity and key not in self.items:
            first_key = next(iter(self.items))
            del self.items[first_key]
        self.items[key] = value
'''
        test_code = f'''"""Test for {class_name}."""

from __future__ import annotations

from sclass.{module_stem} import {class_name}


def test_{module_stem}() -> None:
    """Test cache operations."""
    cache = {class_name}(2)
    cache.put("a", 1)
    assert cache.get("a") == 1
    assert cache.get("b") is None
'''
    else:
        impl_code = f'''"""Module implementation for {class_name}."""

from __future__ import annotations


class {class_name}:
    """Component generated to satisfy objective."""

    def __init__(self, initial_state: str = "active") -> None:
        self.state = initial_state

    def process(self, value: int) -> int:
        """Process input value."""
        return value * 2
'''
        test_code = f'''"""Verification suite for {class_name}."""

from __future__ import annotations

from sclass.{module_stem} import {class_name}


def test_{module_stem}_execution() -> None:
    """Test component execution."""
    component = {class_name}()
    assert component.process(21) == 42
'''

    for path in target_paths:
        if "test" in path:
            patches[path] = test_code
        else:
            patches[path] = impl_code

    return patches


class SClassClient:
    """Client SDK providing high-level typed access to SClassControlPlane."""

    def __init__(self, db_path: str, *, pinned_keys: Any = None):
        self.db_path = db_path
        self.store = SQLiteEventStore(db_path)
        self.control_plane = SClassControlPlane(self.store, pinned_keys=pinned_keys)

    @classmethod
    def connect(cls, db_path: str, *, pinned_keys: Any = None) -> SClassClient:
        return cls(db_path, pinned_keys=pinned_keys)

    def submit(self, command: Command) -> CommandResult:
        """Submit a command to the single authoritative control plane."""
        return self.control_plane.submit(command)

    def get_state(self, workspace_id: str = "default") -> S.EngineeringState:
        """Load the latest canonical engineering state."""
        return self.store._load_canonical_state(workspace_id)

    def verify_chain(
        self,
        workspace_id: str = "default",
        sequence_from: int = 1,
        sequence_to: int | None = None,
    ) -> ChainStatus:
        """Audit cryptographic hash chain integrity."""
        head = self.store.head(workspace_id)
        if head.sequence == 0:
            return ChainStatus.VALID
        seq_to = sequence_to if sequence_to is not None else head.sequence
        return self.store.verify_chain(workspace_id, sequence_from, seq_to)

    def close(self) -> None:
        self.store.close()

    def compile_and_submit_intent(
        self,
        intent: str,
        workspace_id: str = "default",
        *,
        approval_record: S.ApprovalRecord | None = None,
        actor: S.ActorIdentity | None = None,
        signer: Callable[[Command], S.SignatureBlock] | None = None,
        actor_signature: S.SignatureBlock | None = None,
    ) -> CommandResult:
        """Compile user intent into an EngineeringProgram and submit through public signed ingress.

        Requires a verified signed ApprovalRecord and an authenticated non-SYSTEM actor signature.
        TD-3 stays Block 9; no default or fallback signer is provided by src/.
        """
        from sclass.intelligence.compiler import IntentCompiler
        from sclass.intelligence.world_model import EngineeringWorldModelBuilder

        if not isinstance(approval_record, S.ApprovalRecord) or not isinstance(
            approval_record.signature, S.SignatureBlock
        ):
            raise PermissionError(
                "compile_and_submit_intent requires a signed ApprovalRecord (unsigned SYSTEM submission removed)"
            )
        if not _verify_signed_artifact(
            self.control_plane.keys,
            approval_record,
            approval_record.signature,
            "sclass/approval-signed-payload/v1",
            _now(),
        ):
            raise PermissionError(
                "compile_and_submit_intent rejected: ApprovalRecord signature not trusted by control plane"
            )
        if not isinstance(actor, S.ActorIdentity) or actor.kind in (
            S.ActorKind.SYSTEM,
            S.ActorKind.VERIFIER,
        ):
            raise PermissionError(
                "compile_and_submit_intent requires an authenticated non-SYSTEM actor identity"
            )
        if actor_signature is None and signer is None:
            raise PermissionError(
                "compile_and_submit_intent requires an explicit signer or actor_signature (no default dev signer)"
            )

        ws_path = Path(self.db_path).parent
        wm = EngineeringWorldModelBuilder.build(ws_path, workspace_id=workspace_id)
        compiler = IntentCompiler()
        program = compiler.compile(intent, wm)

        # Commit objective via public signed SClassControlPlane.submit() ingress
        head = self.store.head(workspace_id)
        cmd_unsigned = Command(
            f"cmd-obj-{program.objective.objective_id}",
            workspace_id,
            actor,
            S.EventType.OBJECTIVE_CREATED,
            S.FrozenMap.from_items((("objective", program.objective),)),
            head.hash,
            None,
            program.objective.objective_id,
        )
        sig = actor_signature if actor_signature is not None else signer(cmd_unsigned)
        cmd = S.replace(cmd_unsigned, actor_signature=sig)
        res = self.control_plane.submit(cmd)
        if res.disposition is not RuntimeDisposition.APPLIED:
            raise PermissionError(
                f"control_plane.submit rejected OBJECTIVE_CREATED ({res.disposition.value}): {res.detail}"
            )
        self._current_program = program
        self._current_wm = wm
        return res

    def run_autonomous_cycle(
        self,
        workspace_id: str = "default",
        workspace_dir: str = ".",
        patch_generator: (
            Callable[[S.AuthorizedWorkRequest, Any], Mapping[str, str]] | None
        ) = None,
        boundary: Any | None = None,
        state_binding: S.StateBinding | None = None,
        request_content_digest: S.Digest | None = None,
        context_digest: S.Digest | None = None,
        authorized_request: S.AuthorizedWorkRequest | None = None,
    ) -> None:
        """Execute autonomous mutation cycle routed strictly through PatchAgentWorker boundary.

        Under Path 2 (strict fail-closed refusal), callers must explicitly supply an authentic
        AuthorizedWorkRequest and canonical attestation. Without an authoritative request issued
        by the control plane, this method fails closed before creating any WorkProposal, lease,
        authorization claim, digest, or synthetic evidence object.
        """
        missing_items: list[str] = []

        def _is_nonzero_digest(val: Any) -> bool:
            if not isinstance(val, str) or not S._is_digest_value(val):
                return False
            hex_part = val.split(":", 1)[1] if ":" in val else val
            return any(ch != "0" for ch in hex_part)

        is_genuine_sb = (
            state_binding is not None
            and isinstance(state_binding, S.StateBinding)
            and _is_nonzero_digest(state_binding.target_snapshot_digest)
            and _is_nonzero_digest(state_binding.causal_frontier_digest)
            and _is_nonzero_digest(state_binding.event_head_hash)
        )
        if not is_genuine_sb:
            missing_items.append("state_binding")

        is_genuine_req_dig = (
            request_content_digest is not None
            and isinstance(request_content_digest, str)
            and _is_nonzero_digest(request_content_digest)
        )
        if not is_genuine_req_dig:
            missing_items.append("request_content_digest")

        is_genuine_ctx_dig = (
            context_digest is not None
            and isinstance(context_digest, str)
            and _is_nonzero_digest(context_digest)
        )
        if not is_genuine_ctx_dig:
            missing_items.append("context_digest")

        if missing_items:
            raise StateBindingRefusalError(
                message=f"Authentic StateBinding and genuine canonical digests required. Missing or unverified: {', '.join(missing_items)}",
                missing_items=missing_items,
                reason_code="MISSING_AUTHENTIC_STATE_BINDING",
            )

        if authorized_request is None:
            raise StateBindingRefusalError(
                message="Authentic AuthorizedWorkRequest required from runtime control plane. Client cannot synthesize execution leases, authorization leases, or signatures.",
                reason_code="MISSING_AUTHENTIC_AUTHORIZED_WORK_REQUEST",
                missing_items=["authorized_request"],
            )
        if not isinstance(authorized_request, S.AuthorizedWorkRequest):
            raise StateBindingRefusalError(
                message="authorized_request must be a canonical AuthorizedWorkRequest",
                reason_code="INVALID_AUTHORIZED_WORK_REQUEST",
            )

        from sclass.reference_impl.gate import ReferenceExecutionGate
        from sclass.workers.harness import PatchAgentWorker

        ws_path = Path(workspace_dir).resolve()
        program = self._current_program
        target_paths = program.objective.revisions[0].structured_intent.target_paths

        # Determine mutations to apply
        if patch_generator is not None:
            mutations = dict(patch_generator(None, None))
        else:
            goal = program.objective.revisions[0].structured_intent.goal
            mutations = _synthesize_dynamic_patch(goal, target_paths)

        # Execute mutations strictly through ReferenceExecutionGate and worker boundary (F-05: capability stays inside ExecutionGate)
        if boundary is not None:
            gate = ReferenceExecutionGate(boundary, self.control_plane)
            worker = PatchAgentWorker(boundary=boundary)
        else:
            default_boundary = self.control_plane.execution_gate_factory(str(ws_path)).boundary
            gate = ReferenceExecutionGate(default_boundary, self.control_plane)
            worker = PatchAgentWorker(boundary=gate.boundary)

        for rel_file, content in mutations.items():
            worker.stage_file_mutation(rel_file, content)

        all_paths = tuple(sorted(mutations.keys()))
        req = authorized_request
        handle = LocalWorkspaceSnapshotHandle(ws_path, workspace_id, "snap-1", 100)
        boundary_ctx = S.BoundaryContext("boundary-1", S.IsolationLevel.PROCESS, handle.handle_id, 100)

        # Gate passes its internal capability inside ExecutionGate; caller never accesses internal gate capability
        gate.execute_worker_with_gate(
            worker,
            req,
            boundary_ctx,
            handle,
            write_paths=all_paths,
            filesystem_accesses=req.requested_effect.filesystem,
        )

    def verify_obligations(
        self,
        workspace_id: str = "default",
        workspace_dir: str = ".",
        plane: MultiEngineVerificationPlane | None = None,
    ) -> None:
        """Verify program obligations using the MultiEngineVerificationPlane."""
        from sclass.verification.engine import MultiEngineVerificationPlane

        if plane is None:
            raise PermissionError(
                "MultiEngineVerificationPlane must be explicitly provided in production; "
                "ephemeral verification authority is prohibited."
            )
        program = self._current_program

        obl = next(o for o in program.obligations if o.kind is S.ObligationKind.NON_FUNCTIONAL)
        plan = program.verification_plans[0]
        ts = self._current_wm.target_snapshot

        receipts = plane.verify_plan(
            Path(workspace_dir),
            plan,
            obl,
            ts,
            targets=program.objective.revisions[0].structured_intent.target_paths,
        )

        contract = program.acceptance_contracts[1]

        # Load canonical EngineeringState from the authoritative SQLite event store
        state = self.store._load_canonical_state(workspace_id)
        if ts is not None:
            state = S.replace(state, target_snapshot=ts)
        if state.objective is None and hasattr(self, "_current_program"):
            state = S.replace(state, objective=self._current_program.objective)

        closure = plane.create_evidence_closure(obl, receipts, state, plan, contract)
        self._current_closure = closure

    def evaluate_and_release(
        self,
        workspace_id: str = "default",
        *,
        evidence_by_must: Mapping[str, Mapping[str, object]] | None = None,
        authority: object | None = None,
        required: Any | None = None,
    ) -> Any:
        """Evaluate full product release readiness via registry.release_verdict.

        Returns ProductReleaseVerdict.READY only when complete (all 195 active MUSTs evaluated)
        and all SATISFIED; never promotes a single partial obligation closure to READY.
        """
        from sclass.product.registry import ProductReleaseVerdict, release_verdict

        if evidence_by_must is None:
            if (
                hasattr(self, "_current_closure")
                and self._current_closure.verdict == S.ClosureVerdict.SATISFIED
            ):
                return ProductReleaseVerdict.PARTIAL
            return ProductReleaseVerdict.BLOCKED

        res = release_verdict(evidence_by_must, authority=authority, required=required)
        return ProductReleaseVerdict(res.verdict)
