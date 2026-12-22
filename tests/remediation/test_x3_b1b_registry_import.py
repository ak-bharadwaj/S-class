"""X3 Batch B1b: Import-time invariant test for sclass.product.registry.

CRITICAL: Do NOT import ``sclass.product.registry`` at module top level so pytest
collection always succeeds with errors == 0 even when a mutant causes registry.py
to raise during import (__slots__ or _build_index).
"""
from __future__ import annotations

import importlib.util
import os
import pathlib
import subprocess
import sys

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
REGISTRY_PATH = REPO_ROOT / "src" / "sclass" / "product" / "registry.py"
EXPECTED_SLOTS = ("_attestation", "_verified_key_id", "_verified_trust_root")
EXPECTED_FIELDS = (
    "must_id",
    "block",
    "plane",
    "wi",
    "module",
    "function_name",
    "line",
    "param_names",
    "status_in_registry",
    "needs_engine",
    "class_kind",
)


def test_registry_import_time_invariants() -> None:
    # 1. Verify import in a fresh subprocess so import-time failures fail the test (rc=1, errors=0).
    env = dict(os.environ)
    src_path = str(REPO_ROOT / "src")
    env["PYTHONPATH"] = f"{src_path}{os.pathsep}{env['PYTHONPATH']}" if env.get("PYTHONPATH") else src_path
    check_code = (
        "import sclass.product.registry as r\n"
        f"assert r.RegistryAuthority.__slots__ == {EXPECTED_SLOTS!r}, f'bad slots: {{r.RegistryAuthority.__slots__!r}}'\n"
        "entries = r.list_musts()\n"
        "assert len(entries) == 195, f'bad count: {len(entries)}'\n"
        "assert len(r.REGISTRY_TABLE_ROWS) == 195\n"
        "for ent in entries:\n"
        "    raw = r._INDEX_BY_ID[ent.must_id]\n"
        "    assert ent.block == raw['block']\n"
        "    assert ent.plane == raw['plane']\n"
        "    assert ent.wi == raw['wi']\n"
        "    assert ent.module == raw['module']\n"
        "    assert ent.function_name == raw['function_name']\n"
        "    assert ent.line == int(raw['line'])\n"
        "    assert ent.param_names == tuple(raw['param_names'])\n"
        "    assert ent.status_in_registry == raw['status_in_registry']\n"
        "    assert ent.needs_engine is bool(raw['needs_engine'])\n"
        "    assert ent.class_kind == raw['class_kind']\n"
    )
    proc = subprocess.run(
        [sys.executable, "-B", "-c", check_code],
        cwd=str(REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"registry import-time invariant failed:\nstdout={proc.stdout}\nstderr={proc.stderr}"

    # 2. Load registry.py into an isolated throwaway module name so C11 dynamic coverage records
    #    import-time lines (L76 __slots__, L163-176 _build_index) under this test's nodeid without
    #    polluting sys.modules["sclass.product.registry"].
    probe_name = "_sclass_registry_cov_probe"
    spec = importlib.util.spec_from_file_location(probe_name, REGISTRY_PATH)
    assert spec is not None and spec.loader is not None
    probe = importlib.util.module_from_spec(spec)
    sys.modules[probe_name] = probe
    try:
        spec.loader.exec_module(probe)
        assert probe.RegistryAuthority.__slots__ == EXPECTED_SLOTS
        assert len(probe._MUST_ENTRIES) == 195
        assert len(probe._INDEX_BY_ID) == 195
        for field_name in EXPECTED_FIELDS:
            assert hasattr(probe._MUST_ENTRIES[0], field_name)
    finally:
        sys.modules.pop(probe_name, None)
