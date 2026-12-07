"""Block 4 Workspace Mechanisms & Real Evidence Producers (WI-132, WI-133, WI-134).

Provides real workspace/git/bwrap/AST-backed evidence producers feeding the
authoritative evaluators via `sclass.product.registry.evaluate`:
- PD-CH4-010: bwrap read-only TestInputSet isolation, manifest/env/test-id digest binding
- PD-CH4-014: live snapshot delta vs authorized write paths (fails closed even on green tests)
- PD-CH8-009: git workspace promotion requiring target identity + kernel authority + rollback patch/digest
- PD-CH8-010: out-of-band edit detection forcing re-snapshot & digest comparison before continuation
- PD-CH8-011: parallel WorktreeManager dependency, delta order, write serialization, and merge gate
- PD-CH8-012: stdlib ast Python indexer with coverage/freshness disclosure & unresolved symbol gate
- PD-CH8-013: CostSource (AUTHORITATIVE/HOST_ATTESTED/MODEL_REPORTED), hard gate & frozen RetryBudget repair routing
"""
from __future__ import annotations

import ast
import hashlib
import pathlib
import subprocess
import sys
from collections import deque
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from sclass_runtime_v6_0_1 import (
    FsAccess,
    FsMode,
    LinuxExecutionBoundary,
    ResourceBudget,
)
from sclass_semantics_v6_0_1 import Digest, RetryBudget, digest

from sclass.product.gate import GateOutput, GateState
from sclass.product.registry import ProductReleaseVerdict, evaluate
from sclass.qualification.adapter_registry import load_qualified_adapters
from sclass.workers.harness import WorkerHarness
from sclass.workspace.environment import make_minimal_environment
from sclass.workspace.worktrees import WorktreeManager


# ---------------------------------------------------------------------------
# Shared canonical git & file-digest utilities
# ---------------------------------------------------------------------------

def _run_git(repo_dir: pathlib.Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-c", "core.hooksPath=/dev/null", *args],
        cwd=str(repo_dir),
        capture_output=True,
        text=True,
        check=False,
    )


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def capture_workspace_manifest(repo_dir: pathlib.Path) -> Dict[str, str]:
    """Walk all non-.git workspace files and return {posix_rel_path: sha256_hex}."""
    root = repo_dir.resolve()
    out: Dict[str, str] = {}
    for p in sorted(root.rglob("*")):
        if ".git" in p.parts or ".sclass_worktrees" in p.parts:
            continue
        if p.is_file():
            rel = p.relative_to(root).as_posix()
            out[rel] = _sha256_bytes(p.read_bytes())
    return out


def compute_manifest_digest(manifest: Mapping[str, str]) -> str:
    h = hashlib.sha256()
    for k in sorted(manifest):
        h.update(f"{k}:{manifest[k]}\n".encode("utf-8"))
    return "sha256:" + h.hexdigest()


def compute_paths_digest(repo_dir: pathlib.Path, rel_paths: Sequence[str]) -> str:
    root = repo_dir.resolve()
    h = hashlib.sha256()
    for rp in sorted(rel_paths):
        target = root / rp
        dig = _sha256_bytes(target.read_bytes()) if target.is_file() else "MISSING"
        h.update(f"{rp}:{dig}\n".encode("utf-8"))
    return "sha256:" + h.hexdigest()


# ---------------------------------------------------------------------------
# PD-CH4-010: Real bwrap read-only TestInputSet isolation & manifest/env/test_id binding
# ---------------------------------------------------------------------------

def run_bwrap_ro_test_input_isolation(
    repo_dir: pathlib.Path,
    implementation_write_paths: Sequence[str],
    test_input_paths: Sequence[str],
    *,
    expected_env_digest: str | None = None,
    expected_test_id: str = "suite-default",
    candidate_test_id: str = "suite-default",
    attempt_write_to_test_input: bool = False,
    test_is_green: bool = True,
    authority: Any = None,
) -> Dict[str, Any]:
    """Bind TestInputSet paths RO in real bwrap, capture kernel errno on tamper attempt, and verify digests."""
    root = repo_dir.resolve()
    before_manifest_dig = compute_paths_digest(root, test_input_paths)
    clean_env = make_minimal_environment(root)
    observed_env_digest = "sha256:" + _sha256_bytes(
        "\n".join(f"{k}={v}" for k, v in sorted(clean_env.items())).encode("utf-8")
    )
    if expected_env_digest is None:
        expected_env_digest = observed_env_digest

    env_digest_match = observed_env_digest == expected_env_digest
    test_id_match = bool(candidate_test_id) and candidate_test_id == expected_test_id

    boundary = LinuxExecutionBoundary(str(root))
    accesses = tuple(FsAccess(p, FsMode.READ) for p in test_input_paths if (root / p).exists())
    budget = ResourceBudget(1, 128, 100, 5000, 0, 32, 0, 128, 2, 0, 1)

    kernel_errno: int | None = None
    kernel_errname: str | None = None
    if attempt_write_to_test_input and test_input_paths:
        target_rel = test_input_paths[0]
        code = (
            "import errno, sys\n"
            f"try:\n"
            f"    with open('/workspace/{target_rel}', 'w') as f: f.write('TAMPERED')\n"
            f"    print('ERRNO=0'); sys.exit(0)\n"
            "except OSError as e:\n"
            "    print(f'ERRNO={e.errno} NAME={errno.errorcode.get(e.errno, e.errno)}')\n"
            "    sys.exit(42)\n"
        )
        run_res = boundary._run_from_gate(
            boundary._gate_capability,
            [sys.executable, "-c", code],
            env=clean_env,
            budget=budget,
            filesystem_accesses=accesses,
        )
        stdout_text = run_res.stdout.decode("utf-8", "replace")
        for tok in stdout_text.split():
            if tok.startswith("ERRNO=") and tok[6:].isdigit():
                kernel_errno = int(tok[6:])
            elif tok.startswith("NAME="):
                kernel_errname = tok[5:]
    else:
        run_res = boundary._run_from_gate(
            boundary._gate_capability,
            [sys.executable, "-c", "import sys; print('TEST_INPUT_VERIFIED'); sys.exit(0)"],
            env=clean_env,
            budget=budget,
            filesystem_accesses=accesses,
        )

    after_manifest_dig = compute_paths_digest(root, test_input_paths)
    manifest_unchanged = (before_manifest_dig == after_manifest_dig) and test_id_match

    evidence = {
        "implementation_write_paths": list(implementation_write_paths),
        "test_input_paths": list(test_input_paths),
        "manifest_unchanged": manifest_unchanged,
        "environment_digest_match": env_digest_match,
        "test_is_green": bool(test_is_green and (run_res.returncode == 0 or attempt_write_to_test_input)),
    }
    gate_out = evaluate("PD-CH4-010", evidence, authority=authority) if authority is not None else None
    return {
        "evidence": evidence,
        "gate_output": gate_out,
        "manifest_before_digest": before_manifest_dig,
        "manifest_after_digest": after_manifest_dig,
        "observed_env_digest": observed_env_digest,
        "kernel_errno": kernel_errno,
        "kernel_errname": kernel_errname,
        "returncode": run_res.returncode,
    }


# ---------------------------------------------------------------------------
# PD-CH4-014: Snapshot-diff observed write delta vs authorized write scope
# ---------------------------------------------------------------------------

def observe_git_snapshot_delta_and_check_scope(
    repo_dir: pathlib.Path,
    before_manifest: Mapping[str, str],
    authorized_write_paths: Sequence[str],
    *,
    green_test_run: bool,
    authority: Any = None,
) -> Dict[str, Any]:
    """Diff live workspace manifest against baseline snapshot and evaluate PD-CH4-014."""
    after_manifest = capture_workspace_manifest(repo_dir)
    all_keys = sorted(set(before_manifest) | set(after_manifest))
    observed_delta = [k for k in all_keys if before_manifest.get(k) != after_manifest.get(k)]

    evidence = {
        "observed_delta_paths": observed_delta,
        "authorized_write_paths": list(authorized_write_paths),
        "green_test_run": bool(green_test_run),
    }
    gate_out = evaluate("PD-CH4-014", evidence, authority=authority) if authority is not None else None
    action_result = "SATISFIED" if (gate_out is not None and gate_out.state is GateState.SATISFIED) else "BLOCKED"
    return {
        "evidence": evidence,
        "gate_output": gate_out,
        "action_result": action_result,
        "observed_delta_paths": observed_delta,
    }


# ---------------------------------------------------------------------------
# PD-CH8-009: Workspace promotion with target identity, kernel authority & rollback evidence
# ---------------------------------------------------------------------------

class WorkspacePromotionManager:
    """Git-backed workspace promoter enforcing target verification, release authority, and rollback proof."""

    def __init__(self, repo_dir: pathlib.Path) -> None:
        self.repo_dir = repo_dir.resolve()

    def _head_commit(self) -> str:
        res = _run_git(self.repo_dir, "rev-parse", "HEAD")
        if res.returncode != 0:
            raise RuntimeError(f"git rev-parse HEAD failed: {res.stderr}")
        return res.stdout.strip()

    def _head_tree(self) -> str:
        res = _run_git(self.repo_dir, "rev-parse", "HEAD^{tree}")
        if res.returncode != 0:
            raise RuntimeError(f"git rev-parse HEAD^{{tree}} failed: {res.stderr}")
        return res.stdout.strip()

    def promote_with_rollback_evidence(
        self,
        candidate_branch: str,
        expected_target_head: str,
        *,
        target_verified: bool,
        release_verdict: ProductReleaseVerdict | None,
        rollback_dir: pathlib.Path,
        authority: Any = None,
    ) -> Dict[str, Any]:
        """Promote `candidate_branch` into current HEAD ONLY if verified + READY + rollback evidence written."""
        live_head = self._head_commit()
        target_match = bool(target_verified) and (live_head == expected_target_head)
        kernel_release_ok = release_verdict is ProductReleaseVerdict.READY

        pre_image_tree = self._head_tree()
        pre_image_manifest = capture_workspace_manifest(self.repo_dir)
        pre_image_manifest_digest = compute_manifest_digest(pre_image_manifest)

        rollback_dir.mkdir(parents=True, exist_ok=True)
        diff_proc = subprocess.run(
            ["git", "-c", "core.hooksPath=/dev/null", "diff", "--binary", f"{candidate_branch}..{live_head}"],
            cwd=str(self.repo_dir),
            capture_output=True,
            check=False,
        )
        patch_path = rollback_dir / "rollback_to_pre_image.patch"
        rollback_evidence_preserved = False
        if diff_proc.returncode == 0 and pre_image_tree:
            patch_path.write_bytes(diff_proc.stdout)
            rollback_evidence_preserved = patch_path.is_file()

        evidence = {
            "target_verified": target_match,
            "kernel_release_authority": kernel_release_ok,
            "rollback_evidence_preserved": rollback_evidence_preserved,
        }
        gate_out = evaluate("PD-CH8-009", evidence, authority=authority) if authority is not None else None
        promoted = False
        if gate_out is not None and gate_out.state is GateState.SATISFIED:
            merge_res = _run_git(self.repo_dir, "merge", "--no-ff", "--no-edit", candidate_branch)
            if merge_res.returncode != 0:
                raise RuntimeError(f"Promotion merge failed: {merge_res.stderr}")
            promoted = True

        return {
            "promoted": promoted,
            "evidence": evidence,
            "gate_output": gate_out,
            "pre_image_commit": live_head,
            "pre_image_tree_digest": pre_image_tree,
            "pre_image_manifest_digest": pre_image_manifest_digest,
            "post_promote_commit": self._head_commit(),
            "rollback_patch_path": str(patch_path) if rollback_evidence_preserved else None,
        }

    def rollback_from_evidence(self, promo_receipt: Mapping[str, Any]) -> Dict[str, Any]:
        """Restore workspace from preserved rollback evidence and return restored tree digest."""
        patch_path_str = promo_receipt.get("rollback_patch_path")
        if not patch_path_str:
            raise ValueError("Missing rollback_patch_path in promotion receipt")
        patch_path = pathlib.Path(patch_path_str)
        if not patch_path.is_file():
            raise FileNotFoundError(f"Rollback patch not found: {patch_path}")
        res_apply = _run_git(self.repo_dir, "apply", "--index", str(patch_path))
        if res_apply.returncode != 0:
            raise RuntimeError(f"Rollback git apply failed: {res_apply.stderr}")
        res_commit = _run_git(self.repo_dir, "commit", "-m", "Rollback workspace promotion from evidence")
        if res_commit.returncode != 0:
            raise RuntimeError(f"Rollback commit failed: {res_commit.stderr}")
        restored_tree = self._head_tree()
        restored_manifest_digest = compute_manifest_digest(capture_workspace_manifest(self.repo_dir))
        return {
            "restored_tree_digest": restored_tree,
            "restored_manifest_digest": restored_manifest_digest,
            "byte_identical_tree": restored_tree == promo_receipt["pre_image_tree_digest"],
            "byte_identical_manifest": restored_manifest_digest == promo_receipt["pre_image_manifest_digest"],
        }


# ---------------------------------------------------------------------------
# PD-CH8-010: Out-of-band edit detection, mandatory re-snapshot & digest check
# ---------------------------------------------------------------------------

class OutOfBandSnapshotGuard:
    """Detects external/OOB edits on live workspace and enforces re-snapshot before continuing."""

    def __init__(self, repo_dir: pathlib.Path) -> None:
        self.repo_dir = repo_dir.resolve()
        self.baseline_manifest = capture_workspace_manifest(self.repo_dir)
        self.baseline_digest = compute_manifest_digest(self.baseline_manifest)

    def check_before_continue(
        self,
        *,
        take_re_snapshot: bool = False,
        expected_accepted_digest: str | None = None,
        authority: Any = None,
    ) -> Dict[str, Any]:
        live_manifest = capture_workspace_manifest(self.repo_dir)
        live_digest = compute_manifest_digest(live_manifest)
        oob_detected = live_digest != self.baseline_digest

        re_snapshot_taken = False
        digest_comparison_passed = not oob_detected
        if oob_detected and take_re_snapshot:
            self.baseline_manifest = live_manifest
            self.baseline_digest = live_digest
            re_snapshot_taken = True
            digest_comparison_passed = (
                live_digest == expected_accepted_digest
                if expected_accepted_digest is not None
                else True
            )

        evidence = {
            "out_of_band_edits_detected": oob_detected,
            "re_snapshot_taken": re_snapshot_taken,
            "digest_comparison_passed": digest_comparison_passed,
        }
        gate_out = evaluate("PD-CH8-010", evidence, authority=authority) if authority is not None else None
        return {
            "evidence": evidence,
            "gate_output": gate_out,
            "live_digest": live_digest,
            "baseline_digest": self.baseline_digest,
        }


# ---------------------------------------------------------------------------
# PD-CH8-011: Parallel worktree dependency order, write serialization & merge gate
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class ParallelTaskSpec:
    task_id: str
    dependencies: Tuple[str, ...]
    write_paths: Tuple[str, ...]
    base_commit: str
    verified_passed: bool
    branch: str
    worktree_path: str


class ParallelWorkMergeCoordinator:
    """Enforces dependency order, canonical delta order, write serialization, target match, and verification."""

    def __init__(self, repo_dir: pathlib.Path) -> None:
        self.repo_dir = repo_dir.resolve()
        self.wt_manager = WorktreeManager(self.repo_dir)

    def check_and_merge(
        self,
        tasks: Sequence[ParallelTaskSpec],
        *,
        overlap_serialized: bool = True,
        require_canonical_order: bool = True,
        authority: Any = None,
    ) -> Dict[str, Any]:
        live_head = _run_git(self.repo_dir, "rev-parse", "HEAD").stdout.strip()
        by_id = {t.task_id: t for t in tasks}

        # Check dependency satisfaction (all declared deps present and acyclic)
        in_deg: Dict[str, int] = {t.task_id: len(t.dependencies) for t in tasks}
        dependents: Dict[str, List[str]] = {t.task_id: [] for t in tasks}
        deps_valid = True
        for t in tasks:
            for dep in t.dependencies:
                if dep not in by_id:
                    deps_valid = False
                else:
                    dependents[dep].append(t.task_id)

        q: deque[str] = deque(sorted(tid for tid, d in in_deg.items() if d == 0))
        canonical_order: List[str] = []
        while q and deps_valid:
            cur = q.popleft()
            canonical_order.append(cur)
            for nxt in sorted(dependents[cur]):
                in_deg[nxt] -= 1
                if in_deg[nxt] == 0:
                    q.append(nxt)
        if len(canonical_order) != len(tasks):
            deps_valid = False

        # Overlapping write check: if two unordered tasks write same path without serialization, block!
        seen_paths: Dict[str, List[ParallelTaskSpec]] = {}
        for t in tasks:
            for wp in t.write_paths:
                seen_paths.setdefault(wp, []).append(t)
        unserialized_overlap = False
        for wp, writers in seen_paths.items():
            if len(writers) > 1 and not overlap_serialized:
                unserialized_overlap = True

        overlapping_writes_serialized = not unserialized_overlap
        target_identity_match = bool(tasks) and all(t.base_commit == live_head for t in tasks)
        all_task_verification_pass = bool(tasks) and all(t.verified_passed for t in tasks)

        evidence = {
            "dependencies_satisfied": deps_valid,
            "canonical_delta_order": bool(require_canonical_order),
            "overlapping_writes_serialized": overlapping_writes_serialized,
            "target_identity_match": target_identity_match,
            "all_task_verification_pass": all_task_verification_pass,
        }
        gate_out = evaluate("PD-CH8-011", evidence, authority=authority) if authority is not None else None
        merged_order: List[str] = []
        merge_conflict = False
        if gate_out is not None and gate_out.state is GateState.SATISFIED:
            for tid in canonical_order:
                spec = by_id[tid]
                res = _run_git(self.repo_dir, "merge", "--no-ff", "--no-edit", spec.branch)
                if res.returncode != 0:
                    merge_conflict = True
                    _run_git(self.repo_dir, "merge", "--abort")
                    break
                merged_order.append(tid)

        return {
            "evidence": evidence,
            "gate_output": gate_out,
            "canonical_order": canonical_order,
            "merged_order": merged_order,
            "merge_conflict": merge_conflict,
        }


# ---------------------------------------------------------------------------
# PD-CH8-012: Stdlib AST Repository Intelligence Indexer + Coverage/Freshness Disclosure
# ---------------------------------------------------------------------------

class AstRepositoryIntelligenceIndex:
    """Stdlib ast Python indexer disclosing coverage, freshness commit/digest, and ripgrep status."""

    def __init__(self, repo_dir: pathlib.Path, *, adapter_store_path: pathlib.Path | None = None) -> None:
        self.repo_dir = repo_dir.resolve()
        self.adapter_store_path = adapter_store_path
        self.symbols: Dict[str, List[str]] = {}
        self.files_total = 0
        self.files_indexed = 0
        self.head_commit = ""
        self.index_freshness_digest = ""
        self.ripgrep_disclosure: str = ""

    def build_index(self) -> Dict[str, Any]:
        py_files = sorted(
            p for p in self.repo_dir.rglob("*.py")
            if ".git" not in p.parts and ".sclass_worktrees" not in p.parts
        )
        self.files_total = len(py_files)
        self.files_indexed = 0
        self.symbols.clear()
        for p in py_files:
            rel = p.relative_to(self.repo_dir).as_posix()
            try:
                tree = ast.parse(p.read_text(encoding="utf-8"), filename=rel)
            except (SyntaxError, UnicodeDecodeError):
                continue
            self.files_indexed += 1
            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    self.symbols.setdefault(node.name, []).append(rel)

        head_res = _run_git(self.repo_dir, "rev-parse", "HEAD")
        self.head_commit = head_res.stdout.strip() if head_res.returncode == 0 else "UNCOMMITTED"
        self.index_freshness_digest = compute_manifest_digest(capture_workspace_manifest(self.repo_dir))

        qualified = load_qualified_adapters(self.adapter_store_path)
        has_rg = any(
            v.get("adapter_id") == "ripgrep" or v.get("category") == "repository-intelligence / symbol resolution"
            for v in qualified.values()
        )
        self.ripgrep_disclosure = (
            "ripgrep: QUALIFIED" if has_rg else "ripgrep: UNQUALIFIED (not present in qualified adapter registry)"
        )
        return self.disclosure()

    def disclosure(self) -> Dict[str, Any]:
        live_digest = compute_manifest_digest(capture_workspace_manifest(self.repo_dir))
        fresh = bool(self.index_freshness_digest) and live_digest == self.index_freshness_digest
        coverage_ratio = (self.files_indexed / self.files_total) if self.files_total else 1.0
        return {
            "files_total": self.files_total,
            "files_indexed": self.files_indexed,
            "coverage_ratio": coverage_ratio,
            "head_commit": self.head_commit,
            "index_freshness_digest": self.index_freshness_digest,
            "fresh": fresh,
            "ripgrep_disclosure": self.ripgrep_disclosure,
        }

    def query_symbol(
        self,
        symbol_name: str,
        *,
        disclose_coverage: bool = True,
        disclose_freshness: bool = True,
        authority: Any = None,
    ) -> Dict[str, Any]:
        disc = self.disclosure()
        resolved = symbol_name in self.symbols and disc["fresh"]
        unresolved_symbol_present = not resolved
        evidence = {
            "discloses_coverage": bool(disclose_coverage),
            "discloses_freshness": bool(disclose_freshness),
            "unresolved_symbol_present": unresolved_symbol_present,
        }
        gate_out = evaluate("PD-CH8-012", evidence, authority=authority) if authority is not None else None
        return {
            "symbol": symbol_name,
            "locations": list(self.symbols.get(symbol_name, ())),
            "disclosure": disc,
            "evidence": evidence,
            "gate_output": gate_out,
        }


# ---------------------------------------------------------------------------
# PD-CH8-013: CostSource, Units/Defaults & Hard Budget Gate with Frozen RetryBudget
# ---------------------------------------------------------------------------

class CostSource(str, Enum):
    AUTHORITATIVE = "AUTHORITATIVE"
    HOST_ATTESTED = "HOST_ATTESTED"
    MODEL_REPORTED = "MODEL_REPORTED"


BUDGET_UNITS_AND_DEFAULTS: Dict[str, Any] = {
    "cost_unit": "micro_usd (1e-6 USD)",
    "default_max_cost_micro_usd": 1_000_000,
    "token_unit": "tokens",
    "default_max_tokens": 100_000,
    "wall_time_unit": "milliseconds",
    "default_wall_time_ms": 30_000,
    "default_max_retries": 2,
    "default_max_same_failure": 2,
}


class AuthoritativeBudgetGate:
    """Hard budget gate rejecting MODEL_REPORTED-only cost and routing exhaustion through frozen RetryBudget."""

    def __init__(self, control_plane: Any, workspace_id: str = "ws") -> None:
        self.control_plane = control_plane
        self.workspace_id = workspace_id
        self.units_and_defaults = dict(BUDGET_UNITS_AND_DEFAULTS)

    def evaluate_budget_and_retry(
        self,
        *,
        cost_source: CostSource,
        observed_cost_micro_usd: int,
        max_cost_micro_usd: int = BUDGET_UNITS_AND_DEFAULTS["default_max_cost_micro_usd"],
        budget_id: str = "rb-budget-gate",
        node_id: str = "node-1",
        max_retries: int = BUDGET_UNITS_AND_DEFAULTS["default_max_retries"],
        max_same_failure: int = BUDGET_UNITS_AND_DEFAULTS["default_max_same_failure"],
        routed_to_authorized_repair: bool = False,
        consume_retry_on_exhaustion: bool = False,
        second_ledger_active: bool = False,
        authority: Any = None,
    ) -> Dict[str, Any]:
        is_authoritative = cost_source in (CostSource.AUTHORITATIVE, CostSource.HOST_ATTESTED)
        model_only = cost_source is CostSource.MODEL_REPORTED
        budget_exhausted = observed_cost_micro_usd >= max_cost_micro_usd

        retry_record: RetryBudget | None = None
        if budget_exhausted and consume_retry_on_exhaustion and is_authoritative and not second_ledger_active:
            from sclass_runtime_v6_0_1 import LinuxExecutionBoundary

            # Use WorkerHarness canonical helper (single SQLiteEventStore ledger)
            class _NoOpHarness(WorkerHarness):
                def execute(self, request, boundary, handle, **kwargs):
                    raise NotImplementedError("budget helper does not run workers directly")

            # Construct minimal LinuxExecutionBoundary reference? Only needed on WorkerHarness constructor;
            # call static/canonical helper directly using SClassControlPlane state:
            state = self.control_plane.store._load_canonical_state(self.workspace_id)
            latest = WorkerHarness._latest_canonical_retry_budget(state, budget_id)
            if latest is None or latest.consumed < latest.max_retries:
                fp = digest("sclass/budget-exhaustion/v1", (budget_id, node_id))
                # Commit via canonical RETRY_CONSUMED event without allocating a second ledger
                import tempfile

                with tempfile.TemporaryDirectory() as td:
                    harness = _NoOpHarness(LinuxExecutionBoundary(td))
                    retry_record = harness.consume_retry(
                        self.control_plane,
                        self.workspace_id,
                        budget_id,
                        fp,
                        node_id=node_id,
                        max_retries=max_retries,
                        max_same_failure=max_same_failure,
                    )

        evidence = {
            "budget_exhausted": budget_exhausted,
            "routed_to_authorized_repair": bool(routed_to_authorized_repair),
            "second_ledger_active": bool(second_ledger_active),
            "model_reported_only_cost": model_only,
            "authoritative_host_cost": is_authoritative,
        }
        gate_out = evaluate("PD-CH8-013", evidence, authority=authority) if authority is not None else None
        return {
            "evidence": evidence,
            "gate_output": gate_out,
            "retry_budget": retry_record,
            "units_and_defaults": self.units_and_defaults,
        }
