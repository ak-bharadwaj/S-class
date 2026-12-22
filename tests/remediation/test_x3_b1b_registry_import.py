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
        "import dataclasses, importlib, pathlib\n"
        "import sclass.product.registry as r\n"
        "assert r.MAX_EVIDENCE_KEYS == 10000\n"
        "assert r.REGISTRY_AUTHORITY_DOMAIN == 'sclass/registry-authority/v1'\n"
        "assert r.REGISTRY_AUTHORITY_SCOPE == 'sclass.product.registry'\n"
        "assert r.ProductReleaseVerdict.READY.value == 'READY'\n"
        "assert r.ProductReleaseVerdict.PARTIAL.value == 'PARTIAL'\n"
        "assert r.ProductReleaseVerdict.BLOCKED.value == 'BLOCKED'\n"
        "assert r.ProductReleaseVerdict.BLOCKED_ON_HUMAN.value == 'BLOCKED_ON_HUMAN'\n"
        "assert r.RegistryAuthorityAttestation.__dataclass_params__.frozen is True\n"
        "assert r.MustEntry.__dataclass_params__.frozen is True\n"
        "assert r.ReleaseVerdictResult.__dataclass_params__.frozen is True\n"
        "me = r.MustEntry('PD-X-1', 'B1', 'W1', 'WI-1', 'm', 'f', 1, ('evidence',), 'IMPLEMENTED')\n"
        "assert me.needs_engine is False and me.class_kind == 'M'\n"
        "rv = r.ReleaseVerdictResult(verdict='BLOCKED')\n"
        "assert rv.complete is False\n"
        "assert r._DEFAULT_ZERO_DIGEST_EXEMPTIONS_PATH == pathlib.Path(r.__file__).resolve().parents[3] / 'product' / 'ZERO-DIGEST-EXEMPTIONS.csv'\n"
        "expected_map = {\n"
        "    'P0A': ('sclass.product.lifecycle_p0a', 'evaluate_p0a_gate'),\n"
        "    'P0B': ('sclass.product.lifecycle_p0b', 'evaluate_p0b_gate'),\n"
        "    'P1_P4': ('sclass.product.lifecycle_p1_p4', 'evaluate_p1_p4_gate'),\n"
        "    'P3A': ('sclass.product.lifecycle_p3a', 'evaluate_p3a_gate'),\n"
        "    'P3B': ('sclass.product.lifecycle_p3b', 'evaluate_p3b_gate'),\n"
        "    'P3C_P8_P10': ('sclass.product.lifecycle_p3c_p8_p10', 'evaluate_p3c_p8_p10_gate'),\n"
        "    'P5': ('sclass.product.lifecycle_p5', 'evaluate_p5_gate'),\n"
        "    'P6': ('sclass.product.lifecycle_p6', 'evaluate_p6_gate'),\n"
        "    'P7': ('sclass.product.lifecycle_p7', 'evaluate_p7_gate'),\n"
        "    'P11': ('sclass.product.lifecycle_p11', 'evaluate_p11_gate'),\n"
        "    'B4_C': ('sclass.product.lifecycle_phase_admission', 'evaluate_b4_c_gate'),\n"
        "}\n"
        "assert dict(r.PHASE_AGGREGATE_GATE_MAP) == expected_map\n"
        "for phase, (mod_name, fn_name) in expected_map.items():\n"
        "    assert callable(getattr(importlib.import_module(mod_name), fn_name)), f'{phase}: {mod_name}.{fn_name}'\n"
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
