"""X3 Session S3: Import-time invariant test for sclass.qualification.contract_constants.

Do NOT import ``sclass.qualification.contract_constants`` at module top level so pytest
collection succeeds even when a mutant mutates a module-level constant.
"""
from __future__ import annotations

import importlib.util
import os
import pathlib
import subprocess
import sys

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
MOD_PATH = REPO_ROOT / "src" / "sclass" / "qualification" / "contract_constants.py"

EXPECTED_FROZEN_EVIDENCE_BINDING_FIELDS = frozenset({
    "obligation_id",
    "target_snapshot",
    "verification_step",
    "environment_identity",
    "raw_result_digest",
})
EXPECTED_FROZEN_ADAPTER_TESTS = frozenset({
    "capability_discovery",
    "identity_version_mismatch",
    "malformed_request",
    "malformed_response",
    "timeout",
    "crash",
    "partial_output",
    "duplicate_output",
    "unavailable_dependency",
    "unexpected_protocol_message",
    "resource_exhaustion",
    "security_boundary_failure",
    "recovery",
    "replacement",
})
EXPECTED_ADDITIONAL_PRODUCT_TESTS = frozenset({
    "A1_reference_fixture_conformance",
    "A2_differential_result_detection",
    "A3_stale_evidence_invalidation_after_adapter_change",
})
EXPECTED_DECLARED_ADAPTER_CATEGORIES = frozenset({
    "schema validators",
    "contract testers",
    "type checkers",
    "property-test adapters",
    "mutation adapters",
    "repository-intelligence / symbol resolution",
})
EXPECTED_EXTENSION_CATEGORIES = frozenset({
    "security/supply-chain",
})
EXPECTED_OSS_QUALIFICATION_FIELDS = frozenset({
    "upstream_repository",
    "immutable_ref",
    "license_obligations",
    "dependency_summary",
    "security_review",
    "test_ci_evidence",
    "install_digest",
    "os_runtime_assumptions",
    "consumed_api",
    "adapter_contract_version",
    "replacement_candidate",
    "fallback",
    "known_failure_modes",
    "qualification_status",
    "reviewer_reference",
    "record_digest",
})


def test_contract_constants_import_time_exact_values() -> None:
    env = dict(os.environ)
    src_path = str(REPO_ROOT / "src")
    env["PYTHONPATH"] = f"{src_path}{os.pathsep}{env['PYTHONPATH']}" if env.get("PYTHONPATH") else src_path
    code = (
        "import sclass.qualification.contract_constants as cc\n"
        f"assert cc.FROZEN_EVIDENCE_BINDING_FIELDS == {EXPECTED_FROZEN_EVIDENCE_BINDING_FIELDS!r}\n"
        f"assert cc.FROZEN_ADAPTER_TESTS == {EXPECTED_FROZEN_ADAPTER_TESTS!r}\n"
        f"assert cc.ADDITIONAL_PRODUCT_TESTS == {EXPECTED_ADDITIONAL_PRODUCT_TESTS!r}\n"
        f"assert cc.DECLARED_ADAPTER_CATEGORIES == {EXPECTED_DECLARED_ADAPTER_CATEGORIES!r}\n"
        f"assert cc.EXTENSION_CATEGORIES == {EXPECTED_EXTENSION_CATEGORIES!r}\n"
        f"assert cc.OSS_QUALIFICATION_FIELDS == {EXPECTED_OSS_QUALIFICATION_FIELDS!r}\n"
    )
    proc = subprocess.run(
        [sys.executable, "-B", "-c", code],
        cwd=str(REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"contract_constants subprocess check failed:\n{proc.stdout}\n{proc.stderr}"

    # Isolated exec_module probe so C11 records import-time lines under this test's nodeid.
    probe_name = "_sclass_contract_constants_cov_probe"
    spec = importlib.util.spec_from_file_location(probe_name, MOD_PATH)
    assert spec is not None and spec.loader is not None
    probe = importlib.util.module_from_spec(spec)
    sys.modules[probe_name] = probe
    try:
        spec.loader.exec_module(probe)
        assert probe.FROZEN_EVIDENCE_BINDING_FIELDS == EXPECTED_FROZEN_EVIDENCE_BINDING_FIELDS
        assert probe.FROZEN_ADAPTER_TESTS == EXPECTED_FROZEN_ADAPTER_TESTS
        assert probe.ADDITIONAL_PRODUCT_TESTS == EXPECTED_ADDITIONAL_PRODUCT_TESTS
        assert probe.DECLARED_ADAPTER_CATEGORIES == EXPECTED_DECLARED_ADAPTER_CATEGORIES
        assert probe.EXTENSION_CATEGORIES == EXPECTED_EXTENSION_CATEGORIES
        assert probe.OSS_QUALIFICATION_FIELDS == EXPECTED_OSS_QUALIFICATION_FIELDS
        assert len(probe.__all__) == 6
    finally:
        sys.modules.pop(probe_name, None)
