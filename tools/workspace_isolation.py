"""Test-only bwrap read-only TestInputSet isolation harness (moved from src/ for R2 F-02).

Uses direct LinuxExecutionBoundary._run_from_gate for kernel errno / manifest verification
probes, so it belongs in tools/ rather than src/sclass/.
"""
from __future__ import annotations

import pathlib
import sys
from typing import Any, Dict, Sequence

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
for _p in (REPO_ROOT / "src", REPO_ROOT / "10-CONFORMANCE", REPO_ROOT / "20-RUNTIME"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from sclass_runtime_v6_0_1 import (  # noqa: E402
    FsAccess,
    FsMode,
    LinuxExecutionBoundary,
    ResourceBudget,
)

from sclass.product.gate import GateState  # noqa: E402
from sclass.product.registry import evaluate  # noqa: E402
from sclass.workspace.environment import make_minimal_environment  # noqa: E402
from sclass.workspace.mechanisms import _sha256_bytes, compute_paths_digest  # noqa: E402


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
            "try:\n"
            f"    with open('/workspace/{target_rel}', 'w') as f: f.write('TAMPERED')\n"
            "    print('ERRNO=0'); sys.exit(0)\n"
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
