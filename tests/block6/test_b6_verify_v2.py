"""Negative tests for tools/b6_verify.py V2 E-RUN-7 authorization gate (CL Ruling A)."""
from __future__ import annotations

import hashlib
import importlib.util
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[2]


def _load_b6_verify():
    spec = importlib.util.spec_from_file_location("b6_verify_mod", ROOT / "tools" / "b6_verify.py")
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_b6_verify_v2_rejects_semantics_file_touched(monkeypatch) -> None:
    mod = _load_b6_verify()
    mod.fails.clear()
    monkeypatch.setattr(mod, "changed", lambda _base: [
        "10-CONFORMANCE/sclass_semantics_v6_0_1.py",
        "20-RUNTIME/sclass_runtime_v6_0_1.py",
    ])
    mod.v2_protected("dummy-base")
    assert mod.fails == ["V2:unauthorized frozen files touched: ['10-CONFORMANCE/sclass_semantics_v6_0_1.py']"], mod.fails


def test_b6_verify_v2_rejects_mismatched_runtime_hash(tmp_path: pathlib.Path, monkeypatch) -> None:
    mod = _load_b6_verify()
    mod.fails.clear()
    fake_rt = tmp_path / "20-RUNTIME" / "sclass_runtime_v6_0_1.py"
    fake_rt.parent.mkdir(parents=True)
    fake_rt.write_text("# tampered runtime\n", encoding="utf-8")
    fake_kc = tmp_path / "docs" / "KERNEL-CHANGES.md"
    fake_kc.parent.mkdir(parents=True)
    fake_kc.write_text("## 25. E-RUN-7\n", encoding="utf-8")
    fake_hashes = tmp_path / "tools" / "b6_frozen_hashes.txt"
    fake_hashes.parent.mkdir(parents=True)
    wrong_sha = hashlib.sha256(b"# different bytes\n").hexdigest()
    fake_hashes.write_text(f"{wrong_sha}  20-RUNTIME/sclass_runtime_v6_0_1.py\n", encoding="utf-8")

    monkeypatch.setattr(mod, "ROOT", tmp_path)
    monkeypatch.setattr(mod, "FROZEN_LIST", fake_hashes)
    monkeypatch.setattr(mod, "changed", lambda _base: ["20-RUNTIME/sclass_runtime_v6_0_1.py"])
    mod.v2_protected("dummy-base")
    assert len(mod.fails) == 1 and "sha256 mismatch" in mod.fails[0], mod.fails


def test_b6_verify_v2_rejects_missing_erun7_entry_in_kernel_changes(tmp_path: pathlib.Path, monkeypatch) -> None:
    mod = _load_b6_verify()
    mod.fails.clear()
    fake_rt = tmp_path / "20-RUNTIME" / "sclass_runtime_v6_0_1.py"
    fake_rt.parent.mkdir(parents=True)
    content = b"# matching runtime\n"
    fake_rt.write_bytes(content)
    fake_kc = tmp_path / "docs" / "KERNEL-CHANGES.md"
    fake_kc.parent.mkdir(parents=True)
    fake_kc.write_text("## 24. E-RUN-6 only\n", encoding="utf-8")
    fake_hashes = tmp_path / "tools" / "b6_frozen_hashes.txt"
    fake_hashes.parent.mkdir(parents=True)
    fake_hashes.write_text(f"{hashlib.sha256(content).hexdigest()}  20-RUNTIME/sclass_runtime_v6_0_1.py\n", encoding="utf-8")

    monkeypatch.setattr(mod, "ROOT", tmp_path)
    monkeypatch.setattr(mod, "FROZEN_LIST", fake_hashes)
    monkeypatch.setattr(mod, "changed", lambda _base: ["20-RUNTIME/sclass_runtime_v6_0_1.py"])
    mod.v2_protected("dummy-base")
    assert mod.fails == ["V2:unauthorized frozen files touched: ['20-RUNTIME/sclass_runtime_v6_0_1.py (docs/KERNEL-CHANGES.md missing E-RUN-7 entry)']"], mod.fails


def test_b6_verify_v2_allows_authorized_erun7_runtime_only(monkeypatch) -> None:
    mod = _load_b6_verify()
    mod.fails.clear()
    monkeypatch.setattr(mod, "changed", lambda _base: ["20-RUNTIME/sclass_runtime_v6_0_1.py"])
    mod.v2_protected("dummy-base")
    assert mod.fails == [], mod.fails
