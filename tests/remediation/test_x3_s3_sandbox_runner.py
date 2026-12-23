"""X3 Session S3: Exact-outcome mutation-kill & branch-closure tests for sclass.qualification.sandbox_runner."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import pathlib
import subprocess
import sys

import pytest

from sclass.qualification import sandbox_runner as sr

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
MOD_PATH = REPO_ROOT / "src" / "sclass" / "qualification" / "sandbox_runner.py"
SHA_A = "a" * 64
SHA_B = "b" * 64


def test_sandbox_runner_import_time_constants_and_probe() -> None:
    assert sr._PINNED_REQ_RE.match("pkg_a==1.2.3") is not None
    assert sr._PINNED_REQ_RE.match("pkg_a>=1.2.3") is None
    assert sr._HASH_OPT_RE.match(f"--hash=sha256:{SHA_A}") is not None
    assert sr._HASH_OPT_RE.match("--hash=sha256:short") is None
    assert sr.SandboxVerdict.VERIFIED.value == "VERIFIED"
    assert sr.SandboxVerdict.UNVERIFIED.value == "UNVERIFIED"
    assert sr.SandboxVerdict.BLOCKED.value == "BLOCKED"
    assert sr.LockValidationResult.__dataclass_params__.frozen is True
    assert sr.SandboxInstallResult.__dataclass_params__.frozen is True
    assert sr.AdvisoryLicenseResult.__dataclass_params__.frozen is True

    env = dict(os.environ)
    src_path = str(REPO_ROOT / "src")
    env["PYTHONPATH"] = f"{src_path}{os.pathsep}{env['PYTHONPATH']}" if env.get("PYTHONPATH") else src_path
    code = (
        "import sclass.qualification.sandbox_runner as sr\n"
        f"assert sr._PINNED_REQ_RE.match('pkg==1.0').groups() == ('pkg', '1.0')\n"
        f"assert sr._HASH_OPT_RE.match('--hash=sha256:{SHA_A}').group(1) == '{SHA_A}'\n"
        "assert sr.SandboxVerdict.VERIFIED.value == 'VERIFIED'\n"
        "assert sr.SandboxVerdict.UNVERIFIED.value == 'UNVERIFIED'\n"
        "assert sr.SandboxVerdict.BLOCKED.value == 'BLOCKED'\n"
    )
    proc = subprocess.run([sys.executable, "-B", "-c", code], cwd=str(REPO_ROOT), env=env, capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"{proc.stdout}\n{proc.stderr}"

    probe_name = "_sclass_sandbox_runner_cov_probe"
    spec = importlib.util.spec_from_file_location(probe_name, MOD_PATH)
    assert spec is not None and spec.loader is not None
    probe = importlib.util.module_from_spec(spec)
    sys.modules[probe_name] = probe
    try:
        import inspect
        spec.loader.exec_module(probe)
        assert probe.SandboxVerdict.BLOCKED.value == "BLOCKED"
        sig_inst = inspect.signature(probe.run_sandbox_install)
        assert sig_inst.parameters["no_index"].default is True
        assert sig_inst.parameters["timeout_s"].default == 120
        assert inspect.signature(probe.check_advisories_and_licenses).parameters["isolated"].default is False
    finally:
        sys.modules.pop(probe_name, None)


def test_validate_lock_file_all_branches(tmp_path: pathlib.Path) -> None:
    assert sr.validate_lock_file(tmp_path / "missing.txt") == sr.LockValidationResult(False, ("LOCK_FILE_NOT_FOUND",), ())

    bad_utf8 = tmp_path / "bad_utf8.txt"
    bad_utf8.write_bytes(b"\xff\xfe\xfd")
    assert sr.validate_lock_file(bad_utf8) == sr.LockValidationResult(False, ("LOCK_FILE_UNREADABLE",), ())

    empty = tmp_path / "empty.txt"
    empty.write_text("# comment only\n   \n", encoding="utf-8")
    assert sr.validate_lock_file(empty) == sr.LockValidationResult(False, ("EMPTY_LOCK_FILE",), ())

    # Line continuation with NO space before backslash + comment continuation (NO blank line, kills M0012, M0015) + trailing flush + inline comment
    cont = tmp_path / "cont.txt"
    cont.write_text(f"# ignored \\\ndemo==1.0.0\\\n  --hash=sha256:{SHA_A} # pinned\n", encoding="utf-8")
    res_ok = sr.validate_lock_file(cont)
    assert res_ok == sr.LockValidationResult(True, (), (("demo", "1.0.0", (SHA_A,)),))
    # Mixed valid + invalid requirement must be invalid (kills M0094)
    mixed = tmp_path / "mixed.txt"
    mixed.write_text(f"demo==1.0.0 --hash=sha256:{SHA_A}\nbad>=1.0\n", encoding="utf-8")
    assert sr.validate_lock_file(mixed) == sr.LockValidationResult(False, ("UNPINNED_REQUIREMENT",), (("demo", "1.0.0", (SHA_A,)),))

    # Trailing empty file
    blank = tmp_path / "blank.txt"
    blank.write_text("", encoding="utf-8")
    assert sr.validate_lock_file(blank) == sr.LockValidationResult(False, ("EMPTY_LOCK_FILE",), ())
    # Double inline comment splits on first " #"
    dc = tmp_path / "dc.txt"
    dc.write_text(f"demo==1.0.0 --hash=sha256:{SHA_A} # c1 # c2\n", encoding="utf-8")
    assert sr.validate_lock_file(dc) == sr.LockValidationResult(True, (), (("demo", "1.0.0", (SHA_A,)),))
    trail = tmp_path / "trail.txt"
    trail.write_text(f"demo==1.0.0 \\\n  --hash=sha256:{SHA_A} \\\n", encoding="utf-8")
    assert sr.validate_lock_file(trail).valid is True

    # Comment-only continuation hits tokens empty guard + empty line after continuation (L80->71, L109)
    c_only = tmp_path / "c_only.txt"
    c_only.write_text(" # inline\n#c\n", encoding="utf-8")
    assert sr.validate_lock_file(c_only) == sr.LockValidationResult(False, ("EMPTY_LOCK_FILE",), ())
    # Backslash followed by comment line hits L80->71
    bc = tmp_path / "bc.txt"
    bc.write_text("\\\n# only comment\n", encoding="utf-8")
    assert sr.validate_lock_file(bc) == sr.LockValidationResult(False, ("EMPTY_LOCK_FILE",), ())

    # Every rejection branch
    cases = [
        ("--index-url https://example.com\n", "UNPINNED_REQUIREMENT"),
        ("git+https://example.com/pkg.git\n", "UNPINNED_REQUIREMENT"),
        ("pkg @ https://example.com/pkg.whl\n", "UNPINNED_REQUIREMENT"),
        ("pkg==1.0 @ https://example.com/pkg.whl\n", "UNPINNED_REQUIREMENT"),
        ("pkg>=1.0\n", "UNPINNED_REQUIREMENT"),
        ("pkg==1.0 --trusted-host evil\n", "DISALLOWED_LOCK_OPTION"),
        (f"pkg==1.0 --hash=sha256:{'0' * 64}\n", "INVALID_HASH_PLACEHOLDER"),
        ("pkg==1.0\n", "MISSING_REQUIREMENT_HASH"),
    ]
    for i, (txt, expected_reason) in enumerate(cases):
        f = tmp_path / f"case_{i}.txt"
        f.write_text(txt, encoding="utf-8")
        r = sr.validate_lock_file(f)
        assert r.valid is False
        assert r.reasons == (expected_reason,)


def test_verify_transcript_digest_and_helpers(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    tx = tmp_path / "tx.log"
    tx.write_bytes(b"hello")
    h = hashlib.sha256(b"hello").hexdigest()
    assert sr.verify_transcript_digest(tx, h.upper()) is True
    assert sr.verify_transcript_digest(tx, "0" * 64) is False
    assert sr.verify_transcript_digest(tx, "not-sha") is False
    assert sr.verify_transcript_digest(tx, 123) is False  # type: ignore[arg-type]
    assert sr.verify_transcript_digest(tmp_path / "missing.log", h) is False
    # Zero digest rejected even if underlying sha256 returned all zeros (kills M0111/M0113/M0114/M0116)
    monkeypatch.setattr(sr.hashlib, "sha256", lambda b: type("_H", (), {"hexdigest": lambda self: "0" * 64})())
    assert sr.verify_transcript_digest(tx, "0" * 64) is False
    monkeypatch.undo()

    # _find_site_packages & _compute_install_digest (windows + posix layouts, pycache + .pyc skip, deterministic order)
    fake_venv = tmp_path / "v"
    sp1 = fake_venv / "Lib/site-packages"
    sp2 = fake_venv / "lib/python3.12/site-packages"
    sp1.mkdir(parents=True)
    sp2.mkdir(parents=True)
    assert sr._compute_install_digest([sp1]) == (None, 0)
    (sp1 / "mod.py").write_bytes(b"x = 1")
    (sp1 / "sub").mkdir()
    (sp1 / "stray.pyc").write_bytes(b"pyc-outside-pycache")
    (sp1 / "__pycache__").mkdir()
    (sp1 / "__pycache__" / "mod.cpython-312.pyc").write_bytes(b"pyc")
    (sp1 / "__pycache__" / "note.txt").write_bytes(b"skip-by-dir-name")
    (sp2 / "b.py").write_bytes(b"y = 2")
    found = sr._find_site_packages(fake_venv)
    assert sp1 in found and sp2 in found
    dig, cnt = sr._compute_install_digest(found)
    expected_entries = [
        ("b.py", hashlib.sha256(b"y = 2").hexdigest()),
        ("mod.py", hashlib.sha256(b"x = 1").hexdigest()),
    ]
    expected_dig = hashlib.sha256(json.dumps(expected_entries, separators=(",", ":")).encode("utf-8")).hexdigest()
    assert dig == expected_dig and cnt == 2

    # _find_venv_python checks all 3 candidates
    assert sr._find_venv_python(fake_venv) is None
    bin_py3 = fake_venv / "bin/python3"
    bin_py3.parent.mkdir(parents=True, exist_ok=True)
    bin_py3.write_bytes(b"")
    assert sr._find_venv_python(fake_venv) == bin_py3
    bin_py = fake_venv / "bin/python"
    bin_py.write_bytes(b"")
    assert sr._find_venv_python(fake_venv) == bin_py
    win_py = fake_venv / "Scripts/python.exe"
    win_py.parent.mkdir(parents=True, exist_ok=True)
    win_py.write_bytes(b"")
    assert sr._find_venv_python(fake_venv) == win_py


def test_run_sandbox_install_all_branches_mocked(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    lock = tmp_path / "req.txt"
    tx = tmp_path / "nested" / "out" / "tx.log"

    # Invalid lock file (2 reasons verify exact ', ' join, kills M0164)
    lock.write_text("bad>=1\nbad2==1.0 --trusted-host evil\n", encoding="utf-8")
    r_bad = sr.run_sandbox_install(lock, tx)
    assert r_bad.verdict == sr.SandboxVerdict.BLOCKED
    assert r_bad.install_succeeded is False
    assert r_bad.isolation_mode == "UNISOLATED"
    assert r_bad.reasons == ("UNPINNED_REQUIREMENT", "DISALLOWED_LOCK_OPTION")
    assert r_bad.installed_files_count == 0
    assert r_bad.returncode == 2
    assert tx.read_bytes() == b"LOCK_VALIDATION_FAILED: UNPINNED_REQUIREMENT, DISALLOWED_LOCK_OPTION\n"
    assert sr.verify_transcript_digest(tx, r_bad.transcript_sha256) is True

    # Valid lock
    lock.write_text(f"demo==1.0.0 --hash=sha256:{SHA_A}\n", encoding="utf-8")

    # bwrap requested explicitly but missing
    monkeypatch.setattr(sr.shutil, "which", lambda name: None)
    r_nobwrap = sr.run_sandbox_install(lock, tx, use_bwrap=True)
    assert r_nobwrap.verdict == sr.SandboxVerdict.BLOCKED
    assert r_nobwrap.install_succeeded is False
    assert r_nobwrap.isolation_mode == "UNISOLATED"
    assert r_nobwrap.reasons == ("BWRAP_UNAVAILABLE",)
    assert r_nobwrap.installed_files_count == 0
    assert r_nobwrap.returncode == 2

    # Fake venv.create so tests run instantaneously with no real venv creation
    def _fake_venv_create(venv_dir: pathlib.Path, with_pip: bool = True, clear: bool = True) -> None:
        assert with_pip is True and clear is True
        py = venv_dir / "bin/python"
        py.parent.mkdir(parents=True, exist_ok=True)
        py.write_bytes(b"")
        sp = venv_dir / "lib/python3.12/site-packages"
        sp.mkdir(parents=True, exist_ok=True)
        (sp / "existing.py").write_bytes(b"e=1")

    # Missing venv python -> VENV_CREATION_FAILED
    monkeypatch.setattr(sr.venv, "create", lambda d, with_pip=True, clear=True: None)
    r_novenv = sr.run_sandbox_install(lock, tx)
    assert r_novenv.verdict == sr.SandboxVerdict.BLOCKED
    assert r_novenv.install_succeeded is False
    assert r_novenv.installed_files_count == 0
    assert r_novenv.returncode == 2
    assert r_novenv.reasons == ("VENV_CREATION_FAILED",)

    # Install timeout (with stdout=None, stderr=None)
    monkeypatch.setattr(sr.venv, "create", _fake_venv_create)
    def _raise_timeout(cmd: list[str], **kw: object) -> object:
        assert kw.get("capture_output") is True
        raise subprocess.TimeoutExpired(cmd=cmd, timeout=1, output=None, stderr=None)
    monkeypatch.setattr(sr.subprocess, "run", _raise_timeout)
    r_tmo = sr.run_sandbox_install(lock, tx, timeout_s=5)
    assert r_tmo.verdict == sr.SandboxVerdict.BLOCKED
    assert r_tmo.install_succeeded is False
    assert r_tmo.installed_files_count == 0
    assert r_tmo.reasons == ("INSTALL_TIMEOUT",)
    assert r_tmo.returncode == 124
    assert tx.read_bytes().startswith(b"[sclass-sandbox] isolation_mode=UNISOLATED\n[sclass-sandbox] cmd=")
    assert tx.read_bytes().endswith(b"\n[sclass-sandbox] TIMEOUT\n")

    # Non-zero pip rc (with stdout=None, stderr=None)
    monkeypatch.setattr(
        sr.subprocess,
        "run",
        lambda cmd, **kw: subprocess.CompletedProcess(cmd, 1, None, None),
    )
    r_fail = sr.run_sandbox_install(lock, tx)
    assert r_fail.verdict == sr.SandboxVerdict.BLOCKED
    assert r_fail.install_succeeded is False
    assert r_fail.installed_files_count == 0
    assert r_fail.reasons == ("PIP_INSTALL_FAILED",)
    assert r_fail.returncode == 1

    # Success with bwrap + find_links + no_index (captures exact bwrap flags and values!)
    seen_cmds: list[list[str]] = []
    def _fake_ok_bwrap(cmd: list[str], **kw: object) -> subprocess.CompletedProcess[bytes]:
        assert kw.get("capture_output") is True
        seen_cmds.append(list(cmd))
        sp_root = pathlib.Path(cmd[cmd.index("--bind") + 1]) / "venv/lib/python3.12/site-packages"
        # Contents chosen so sha256(b"a") > sha256(b"b"), reversing filename order (kills M0303)
        (sp_root / "new_pkg.py").write_bytes(b"a")
        (sp_root / "z_pkg.py").write_bytes(b"b")
        (sp_root / "skip.pyc").write_bytes(b"pyc")
        (sp_root / "__pycache__").mkdir(exist_ok=True)
        (sp_root / "__pycache__" / "new_pkg.pyc").write_bytes(b"pyc")
        (sp_root / "__pycache__" / "skip.txt").write_bytes(b"skip-by-dir")
        return subprocess.CompletedProcess(cmd, 0, b"installed", b"")

    fl_dir = tmp_path / "wheels"
    fl_dir.mkdir()
    monkeypatch.setattr(sr.shutil, "which", lambda name: "/usr/bin/bwrap" if name == "bwrap" else None)
    monkeypatch.setattr(sr.subprocess, "run", _fake_ok_bwrap)
    r_bw = sr.run_sandbox_install(lock, tx, find_links=fl_dir, no_index=True, use_bwrap=True)
    assert r_bw.verdict == sr.SandboxVerdict.VERIFIED
    assert r_bw.install_succeeded is True
    assert r_bw.isolation_mode == "BUBBLEWRAP"
    assert r_bw.reasons == ()
    assert r_bw.installed_files_count == 2
    expected_new_entries = [
        ("new_pkg.py", hashlib.sha256(b"a").hexdigest()),
        ("z_pkg.py", hashlib.sha256(b"b").hexdigest()),
    ]
    assert r_bw.install_digest == hashlib.sha256(json.dumps(expected_new_entries, separators=(",", ":")).encode("utf-8")).hexdigest()
    c0 = seen_cmds[0]
    tmp_dir_str = c0[c0.index("--bind") + 1]
    pip_tmp_str = str(pathlib.Path(tmp_dir_str) / "pip-tmp")
    assert c0[:14] == [
        "/usr/bin/bwrap", "--ro-bind", "/", "/", "--tmpfs", "/tmp", "--dev", "/dev", "--proc", "/proc",
        "--bind", tmp_dir_str, tmp_dir_str, "--setenv",
    ]
    for env_k in ("TMPDIR", "TEMP", "TMP", "HOME"):
        idx = c0.index(env_k)
        assert c0[idx - 1] == "--setenv" and c0[idx + 1] == pip_tmp_str
    assert ["--ro-bind", str(fl_dir.resolve()), str(fl_dir.resolve())] == c0[c0.index(str(fl_dir.resolve())) - 1 : c0.index(str(fl_dir.resolve())) + 2]
    assert ["--ro-bind", str(lock.resolve()), str(lock.resolve())] == c0[c0.index(str(lock.resolve())) - 1 : c0.index(str(lock.resolve())) + 2]
    assert "--unshare-pid" in c0 and "--die-with-parent" in c0 and "--unshare-net" in c0
    assert "--no-index" in c0 and "--" in c0
    assert f"[sclass-sandbox] isolation_mode=BUBBLEWRAP\n[sclass-sandbox] cmd={' '.join(c0)}\n".encode("utf-8") in tx.read_bytes()
    # no_index=False with bwrap omits --no-index (kills M0260/M0261)
    r_bw_idx = sr.run_sandbox_install(lock, tx, no_index=False, use_bwrap=True)
    assert r_bw_idx.verdict == sr.SandboxVerdict.VERIFIED
    assert "--no-index" not in seen_cmds[-1]
    assert "--unshare-net" not in seen_cmds[-1]

    # Success UNISOLATED + no new files fallback to full site-packages
    monkeypatch.setattr(
        sr.subprocess,
        "run",
        lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0, b"ok", b""),
    )
    r_uniso = sr.run_sandbox_install(lock, tx, no_index=False, use_bwrap=False)
    assert r_uniso.verdict == sr.SandboxVerdict.UNVERIFIED
    assert r_uniso.isolation_mode == "UNISOLATED"
    assert r_uniso.reasons == ("UNISOLATED_NO_BWRAP",)
    assert r_uniso.installed_files_count == 1  # existing.py fallback


def test_check_advisories_and_licenses_all_branches() -> None:
    locks = {"My_Pkg==1.0.0": f"sha256:{SHA_A}"}
    good_audit = {"dependencies": [{"name": "my-pkg", "vulns": []}]}
    good_sbom = {
        "bomFormat": "CycloneDX",
        "components": [{
            "name": "my_pkg",
            "hashes": [{"alg": "SHA-256", "content": SHA_A}],
            "licenses": [{"license": {"id": "MIT"}}],
        }],
    }

    assert sr.check_advisories_and_licenses({}, good_audit, good_sbom).reasons == ("EMPTY_LOCK_HASHES",)
    assert sr.check_advisories_and_licenses({"bad": 123}, good_audit, good_sbom).reasons == ("INVALID_LOCK_HASHES",)  # type: ignore[dict-item]
    assert sr.check_advisories_and_licenses({"p": "0" * 64}, good_audit, good_sbom).reasons == ("INVALID_LOCK_HASHES",)

    # JSON string payload + list audit payload
    r_ok = sr.check_advisories_and_licenses(locks, json.dumps([{"name": "my.pkg", "vulns": []}]), json.dumps(good_sbom))
    assert r_ok.verdict == sr.SandboxVerdict.VERIFIED
    assert r_ok.license_classes == {"my-pkg": "PERMISSIVE"}

    # Unparsable audit / sbom variants
    assert sr.check_advisories_and_licenses(locks, "{bad", good_sbom).reasons == ("UNPARSABLE_PIP_AUDIT",)
    assert sr.check_advisories_and_licenses(locks, "42", good_sbom).reasons == ("UNPARSABLE_PIP_AUDIT",)
    assert sr.check_advisories_and_licenses(locks, 123, good_sbom).reasons == ("UNPARSABLE_PIP_AUDIT",)
    assert sr.check_advisories_and_licenses(locks, {"dependencies": "bad"}, good_sbom).reasons == ("UNPARSABLE_PIP_AUDIT",)
    assert sr.check_advisories_and_licenses(locks, {"dependencies": ""}, good_sbom).reasons == ("UNPARSABLE_PIP_AUDIT",)
    assert sr.check_advisories_and_licenses(locks, {"dependencies": [{}]}, good_sbom).reasons == ("UNPARSABLE_PIP_AUDIT",)
    assert sr.check_advisories_and_licenses(locks, {"dependencies": [{"name": "x", "vulns": ["bad"]}]}, good_sbom).reasons == ("UNPARSABLE_PIP_AUDIT",)

    assert sr.check_advisories_and_licenses(locks, good_audit, "{bad").reasons == ("UNPARSABLE_SBOM",)
    assert sr.check_advisories_and_licenses(locks, good_audit, "[]").reasons == ("UNPARSABLE_SBOM",)
    assert sr.check_advisories_and_licenses(locks, good_audit, {"bomFormat": "SPDX", "components": []}).reasons == ("UNPARSABLE_SBOM",)
    assert sr.check_advisories_and_licenses(locks, good_audit, {"bomFormat": "CycloneDX", "components": ["bad"]}).reasons == ("UNPARSABLE_SBOM",)
    assert sr.check_advisories_and_licenses(locks, good_audit, {"bomFormat": "CycloneDX", "components": [{"name": "x", "hashes": "bad"}]}).reasons == ("UNPARSABLE_SBOM",)

    # Vulns + lock mismatch
    vuln_audit = {"dependencies": [{"name": "other", "vulns": [{"id": "GHSA-1"}]}]}
    r_v = sr.check_advisories_and_licenses(locks, vuln_audit, good_sbom)
    assert r_v.verdict == sr.SandboxVerdict.BLOCKED
    assert "VULNERABILITIES_DETECTED" in r_v.reasons
    assert "PIP_AUDIT_LOCK_MISMATCH" in r_v.reasons
    assert r_v.vulnerabilities == ("other:GHSA-1",)

    # SBOM hash mismatch, missing licenses, expression license, unparseable license, missing component
    # Separate exact UNKNOWN_SPDX, SHA256, non-dict hash, non-str hash content, extra component checks (kills M0431-M0486)
    sbom_sha256_only = {
        "bomFormat": "CycloneDX",
        "components": [
            {"name": "my-pkg", "hashes": ["not-dict", {"alg": "SHA-256", "content": 123}, {"alg": "SHA256", "content": SHA_A}], "licenses": [{"license": {"id": "MIT"}}]},
            {"name": "extra-pkg", "hashes": [], "licenses": [{"license": {"id": "MIT"}}]},
        ],
    }
    assert sr.check_advisories_and_licenses(locks, good_audit, sbom_sha256_only).verdict == sr.SandboxVerdict.VERIFIED
    for bad_lic in ([], "MIT", [{"foo": "bar"}], [{"expression": "WEIRD-9.9"}]):
        sbom_one = {
            "bomFormat": "CycloneDX",
            "components": [{"name": "my-pkg", "hashes": [{"alg": "SHA-256", "content": SHA_A}], "licenses": bad_lic}],
        }
        r_one = sr.check_advisories_and_licenses(locks, good_audit, sbom_one)
        assert r_one.verdict == sr.SandboxVerdict.BLOCKED and r_one.reasons == ("UNKNOWN_SPDX",)
        assert r_one.license_classes == {"my-pkg": "UNKNOWN"}

    # SBOM hash entry with non-SHA-256 alg & non-dict license entry (L569->568, L571->568, L585->584)
    sbom_bad = {
        "bomFormat": "CycloneDX",
        "components": [
            {"name": "my-pkg", "hashes": [{"alg": "MD5", "content": "x"}, {"alg": "SHA-256", "content": "bad"}, {"alg": "SHA256", "content": SHA_B}], "licenses": []},
            {"name": "expr-pkg", "licenses": ["not-a-dict", {"foo": "bar"}]},
            {"name": "unk-pkg", "licenses": [{"expression": "WEIRD-9.9"}]},
        ],
    }
    r_sb = sr.check_advisories_and_licenses(locks, good_audit, sbom_bad)
    assert r_sb.verdict == sr.SandboxVerdict.BLOCKED
    assert "SBOM_HASH_MISMATCH" in r_sb.reasons
    assert "UNKNOWN_SPDX" in r_sb.reasons
    assert r_sb.license_classes["my-pkg"] == "UNKNOWN"
    assert r_sb.license_classes["expr-pkg"] == "UNKNOWN"
    assert r_sb.license_classes["unk-pkg"] == "UNKNOWN"
    # Multi-license AND expression (kills M0481)
    sbom_and = {
        "bomFormat": "CycloneDX",
        "components": [{
            "name": "my-pkg",
            "hashes": [{"alg": "SHA-256", "content": SHA_A}],
            "licenses": [{"license": {"id": "MIT"}}, {"license": {"id": "MPL-2.0"}}],
        }],
    }
    r_and = sr.check_advisories_and_licenses(locks, good_audit, sbom_and)
    assert r_and.license_classes == {"my-pkg": "WEAK_COPYLEFT"}
    assert r_and.reasons == ("COPYLEFT_OBLIGATIONS",)

    sbom_missing = {"bomFormat": "CycloneDX", "components": []}
    assert "SBOM_LOCK_MISMATCH" in sr.check_advisories_and_licenses(locks, good_audit, sbom_missing).reasons

    # STRONG_COPYLEFT unisolated -> BLOCKED, isolated -> UNVERIFIED
    sbom_gpl = {
        "bomFormat": "CycloneDX",
        "components": [{
            "name": "my-pkg",
            "hashes": [{"alg": "SHA-256", "content": SHA_A}],
            "licenses": [{"expression": "GPL-3.0"}],
        }],
    }
    r_gpl_uniso = sr.check_advisories_and_licenses(locks, good_audit, sbom_gpl, isolated=False)
    assert r_gpl_uniso.verdict == sr.SandboxVerdict.BLOCKED
    assert r_gpl_uniso.reasons == ("STRONG_COPYLEFT_UNISOLATED",)

    r_gpl_iso = sr.check_advisories_and_licenses(locks, good_audit, sbom_gpl, isolated=True)
    assert r_gpl_iso.verdict == sr.SandboxVerdict.UNVERIFIED
    assert r_gpl_iso.reasons == ("COPYLEFT_OBLIGATIONS",)


def test_sandbox_runner_diff_harness_kills(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Kill tests for sandbox_runner mutants caught by differential harness (M0028, M0125, M0128, M0190, M0318, M0454, M0455)."""
    from types import SimpleNamespace

    # M0028: trailing whitespace continuation must not emit empty logical line
    assert sr._parse_logical_lock_lines("") == []
    assert sr._parse_logical_lock_lines("  \\\n  \\\n") == []

    # M0125 & M0128: non-existent or non-dir site-packages paths must be excluded
    empty_venv = tmp_path / "empty_venv"
    empty_venv.mkdir()
    assert sr._find_site_packages(empty_venv) == []
    file_posix = tmp_path / "posix_venv"
    (file_posix / "lib" / "python3.12").mkdir(parents=True)
    (file_posix / "lib" / "python3.12" / "site-packages").write_text("not a dir", encoding="utf-8")
    assert sr._find_site_packages(file_posix) == []

    # M0190: TemporaryDirectory prefix must start with 'sclass_s2_venv_'
    lock_p = tmp_path / "req_p.lock"
    lock_p.write_text(f"demo==1.0.0 --hash=sha256:{SHA_A}\n", encoding="utf-8")
    tr_p = tmp_path / "tr_p.log"
    seen_prefixes: list[str] = []

    def _fake_create(venv_dir: pathlib.Path, **kwargs: object) -> None:
        seen_prefixes.append(venv_dir.parent.name)
        (venv_dir / "Lib" / "site-packages").mkdir(parents=True)
        (venv_dir / "Scripts").mkdir(parents=True)
        (venv_dir / "Scripts" / "python.exe").write_text("", encoding="utf-8")

    monkeypatch.setattr(sr.shutil, "which", lambda _name: None)
    monkeypatch.setattr(sr.venv, "create", _fake_create)
    monkeypatch.setattr(sr.subprocess, "run", lambda _cmd, **_kw: SimpleNamespace(returncode=0, stdout=b"ok\n", stderr=b""))
    sr.run_sandbox_install(lock_p, tr_p, use_bwrap=False)
    assert any(name.startswith("sclass_s2_venv_") for name in seen_prefixes)

    # M0318: bytes JSON payload must be rejected by _parse_json_payload (only dict/list/non-blank str allowed)
    assert sr._parse_json_payload(b'{"dependencies": []}', "ERR_CODE") == (None, "ERR_CODE")

    # M0454 & M0455: non-list licenses field (e.g. int) fails closed with UNKNOWN_SPDX, not TypeError
    locks = {"demo==1.0.0": SHA_A}
    good_audit = {"dependencies": [{"name": "demo", "vulns": []}]}
    sbom_int_lic = {
        "bomFormat": "CycloneDX",
        "components": [{
            "name": "demo",
            "hashes": [{"alg": "SHA-256", "content": SHA_A}],
            "licenses": 123,
        }],
    }
    res_int = sr.check_advisories_and_licenses(locks, good_audit, sbom_int_lic)
    assert res_int.verdict == sr.SandboxVerdict.BLOCKED
    assert res_int.reasons == ("UNKNOWN_SPDX",)
    assert res_int.license_classes == {"demo": "UNKNOWN"}
