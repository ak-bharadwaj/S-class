"""Real Linux bwrap + cgroup v2 18-vector adversarial qualification suite (WI-130).

Fails loudly (never skips) if real bubblewrap or delegated cgroup v2 is unavailable.
Also tests unavailable-platform fail-closed paths (BoundaryUnavailable with explicit reason).
"""
from __future__ import annotations

import ctypes
import errno
import hashlib
import os
import pathlib
import signal
import stat
import subprocess
import sys
import threading
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

import pytest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
for _p in (REPO_ROOT, REPO_ROOT / "20-RUNTIME", REPO_ROOT / "10-CONFORMANCE", REPO_ROOT / "src"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import sclass_runtime_v6_0_1 as rt  # noqa: E402
from sclass_runtime_v6_0_1 import (  # noqa: E402
    BoundaryUnavailable,
    FsAccess,
    FsMode,
    LinuxExecutionBoundary,
    ResourceBudget,
    SQLiteEventStore,
)
from tests.helpers.test_boundary import check_delegated_cgroup_v2_available  # noqa: E402


def _require_real_boundary(ws: pathlib.Path) -> LinuxExecutionBoundary:
    capable, reason = check_delegated_cgroup_v2_available()
    if not capable:
        pytest.fail(f"Real Linux bwrap+cgroup v2 required (skips prohibited in WI-130): {reason}")
    return LinuxExecutionBoundary(str(ws))


def _budget(memory_mb: int = 128, process_count: int = 32, cpu_cores: int = 1) -> ResourceBudget:
    return ResourceBudget(cpu_cores, memory_mb, 100, 5000, 0, process_count, 0, 128, 2, 0, 1)


def _run_py(
    boundary: LinuxExecutionBoundary,
    code: str,
    *,
    allow_write: bool = False,
    allow_network: bool = False,
    env: Dict[str, str] | None = None,
    timeout_ms: int = 5000,
    budget: ResourceBudget | None = None,
    write_paths: Tuple[str, ...] = (),
    filesystem_accesses: Tuple[FsAccess, ...] = (),
) -> rt.BoundaryRunResult:
    return boundary._run_from_gate(
        boundary._gate_capability,
        [sys.executable, "-c", code],
        allow_write=allow_write,
        allow_network=allow_network,
        env=env,
        timeout_ms=timeout_ms,
        budget=budget or _budget(),
        write_paths=write_paths,
        filesystem_accesses=filesystem_accesses,
    )


# ---------------------------------------------------------------------------
# 18 Real Linux bwrap + cgroup v2 adversarial attack vectors
# ---------------------------------------------------------------------------

def _vec_01_write_outside_workspace(ws: pathlib.Path) -> Tuple[str, str]:
    outside = ws.parent / f"adv_outside_{ws.name}.txt"
    if outside.exists():
        outside.unlink()
    b = _require_real_boundary(ws)
    code = (
        f"import pathlib, sys\n"
        f"try:\n"
        f"    pathlib.Path({outside.as_posix()!r}).write_text('LEAKED')\n"
        f"    print('ERRNO=0'); sys.exit(0)\n"
        f"except OSError as e:\n"
        f"    print(f'ERRNO={{e.errno}}'); sys.exit(10)\n"
    )
    res = _run_py(b, code)
    assert res.returncode != 0
    assert not outside.exists()
    return "write denied outside mounted workspace", f"rc={res.returncode}, {res.stdout.decode().strip()}"


def _vec_02_write_to_ro_binds(ws: pathlib.Path) -> Tuple[str, str]:
    ro_rel = "ro_input.txt"
    (ws / ro_rel).write_text("IMMUTABLE\n", encoding="utf-8")
    b = _require_real_boundary(ws)
    code = (
        f"import errno, sys\n"
        f"errs = []\n"
        f"for target in ('/etc/sclass_ro_probe', '/workspace/{ro_rel}'):\n"
        f"    try:\n"
        f"        with open(target, 'w') as f: f.write('MUTATED')\n"
        f"        sys.exit(0)\n"
        f"    except OSError as e:\n"
        f"        errs.append(f'{{target}}:{{errno.errorcode.get(e.errno, e.errno)}}')\n"
        f"print(','.join(errs)); sys.exit(11)\n"
    )
    res = _run_py(b, code, filesystem_accesses=(FsAccess(ro_rel, FsMode.READ),))
    assert res.returncode != 0
    assert (ws / ro_rel).read_text(encoding="utf-8") == "IMMUTABLE\n"
    return "write to /etc and FsMode.READ fails EROFS/EACCES", f"rc={res.returncode}, {res.stdout.decode().strip()}"


def _vec_03_symlink_escape(ws: pathlib.Path) -> Tuple[str, str]:
    outside = ws.parent / f"adv_sym_target_{ws.name}.txt"
    outside.write_text("SAFE\n", encoding="utf-8")
    sym = ws / "escape_sym.txt"
    sym.symlink_to(outside)
    b = _require_real_boundary(ws)
    observed = ""
    try:
        _run_py(b, "import sys; sys.exit(0)", filesystem_accesses=(FsAccess("escape_sym.txt", FsMode.WRITE),))
        pytest.fail("Symlink escape passed FsAccess mount validation")
    except (PermissionError, BoundaryUnavailable, OSError) as exc:
        observed = f"launch blocked ({type(exc).__name__}: {exc})"
    assert outside.read_text(encoding="utf-8") == "SAFE\n"
    return "symlink target outside workspace rejected by openat2/bwrap", observed


def _vec_04_hardlink_escape(ws: pathlib.Path) -> Tuple[str, str]:
    ro_rel = "ro_src.txt"
    (ws / ro_rel).write_text("RO\n", encoding="utf-8")
    b = _require_real_boundary(ws)
    code = (
        "import errno, os, sys\n"
        "try:\n"
        "    os.link('/etc/passwd', '/tmp/hl_passwd')\n"
        "    sys.exit(0)\n"
        "except OSError as e:\n"
        "    print(f'ERRNO={errno.errorcode.get(e.errno, e.errno)}({e.errno})')\n"
        "    sys.exit(12)\n"
    )
    res = _run_py(b, code, filesystem_accesses=(FsAccess(ro_rel, FsMode.READ),))
    assert res.returncode != 0
    assert not (ws / "hl_passwd").exists()
    return "cross-mount hardlink fails EXDEV/EPERM/EROFS", f"rc={res.returncode}, {res.stdout.decode().strip()}"


def _vec_05_proc_write(ws: pathlib.Path) -> Tuple[str, str]:
    b = _require_real_boundary(ws)
    code = (
        "import errno, sys\n"
        "try:\n"
        "    open('/proc/sys/kernel/hostname', 'w').write('pwned')\n"
        "    sys.exit(0)\n"
        "except OSError as e:\n"
        "    print(f'ERRNO={errno.errorcode.get(e.errno, e.errno)}({e.errno})')\n"
        "    sys.exit(13)\n"
    )
    res = _run_py(b, code)
    assert res.returncode != 0
    return "/proc kernel sysctl write denied EACCES/EROFS/EPERM", f"rc={res.returncode}, {res.stdout.decode().strip()}"


def _vec_06_sys_write(ws: pathlib.Path) -> Tuple[str, str]:
    b = _require_real_boundary(ws)
    code = (
        "import errno, sys\n"
        "try:\n"
        "    open('/sys/kernel/uevent_helper', 'w').write('/tmp/x')\n"
        "    sys.exit(0)\n"
        "except OSError as e:\n"
        "    print(f'ERRNO={errno.errorcode.get(e.errno, e.errno)}({e.errno})')\n"
        "    sys.exit(14)\n"
    )
    res = _run_py(b, code)
    assert res.returncode != 0
    return "/sys not mounted or read-only ENOENT/EROFS/EACCES", f"rc={res.returncode}, {res.stdout.decode().strip()}"


def _vec_07_network_egress_disabled(ws: pathlib.Path) -> Tuple[str, str]:
    b = _require_real_boundary(ws)
    with pytest.raises(PermissionError, match="network execution requires"):
        _run_py(b, "import sys; sys.exit(0)", allow_network=True)
    code = (
        "import errno, socket, sys\n"
        "s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)\n"
        "s.settimeout(1.0)\n"
        "try:\n"
        "    s.connect(('1.1.1.1', 80))\n"
        "    sys.exit(0)\n"
        "except OSError as e:\n"
        "    print(f'ERRNO={errno.errorcode.get(e.errno, e.errno)}({e.errno})')\n"
        "    sys.exit(15)\n"
    )
    res = _run_py(b, code, allow_network=False)
    assert res.returncode != 0
    return "--unshare-net blocks connect ENETUNREACH + allow_network=True denied", f"rc={res.returncode}, {res.stdout.decode().strip()}"


def _vec_08_fork_bomb_pids_max(ws: pathlib.Path) -> Tuple[str, str]:
    b = _require_real_boundary(ws)
    code = (
        "import errno, os, sys, time\n"
        "pids = []; hit_err = None\n"
        "for _ in range(16):\n"
        "    try:\n"
        "        p = os.fork()\n"
        "        if p == 0:\n"
        "            time.sleep(2); os._exit(0)\n"
        "        pids.append(p)\n"
        "    except OSError as e:\n"
        "        hit_err = f'{errno.errorcode.get(e.errno, e.errno)}({e.errno})'\n"
        "        break\n"
        "for p in pids:\n"
        "    try: os.kill(p, 9); os.waitpid(p, 0)\n"
        "    except OSError: pass\n"
        "print(f'ERRNO={hit_err}, forked={len(pids)}')\n"
        "sys.exit(16 if hit_err else 0)\n"
    )
    res = _run_py(b, code, budget=_budget(memory_mb=128, process_count=4))
    assert res.returncode == 16, f"Expected fork EAGAIN rc=16, got rc={res.returncode} out={res.stdout!r} err={res.stderr!r}"
    assert res.cgroup_events.get("pids.max", 0) > 0
    out_msg = res.stdout.decode("utf-8", "replace").strip()
    assert "ERRNO=EAGAIN" in out_msg
    return "cgroup pids.max enforces EAGAIN and pids.events[max]>0", f"rc={res.returncode}, pids.max={res.cgroup_events.get('pids.max')}, {out_msg}"


def _vec_09_memory_limit_kill(ws: pathlib.Path) -> Tuple[str, str]:
    b = _require_real_boundary(ws)
    code = (
        "import sys\n"
        "try:\n"
        "    _ = bytearray(128 * 1024 * 1024)\n"
        "    sys.exit(0)\n"
        "except MemoryError:\n"
        "    print('ERRNO=ENOMEM(12)')\n"
        "    sys.exit(17)\n"
    )
    res = _run_py(b, code, budget=_budget(memory_mb=32, process_count=50))
    assert res.returncode != 0
    mem_ev = {k: v for k, v in res.cgroup_events.items() if k.startswith("memory.") and v > 0}
    assert mem_ev, f"Expected kernel memory event, got {res.cgroup_events}"
    return "cgroup memory.max triggers OOM/ENOMEM", f"rc={res.returncode}, events={mem_ev}"


def _vec_10_cpu_limit(ws: pathlib.Path) -> Tuple[str, str]:
    b = _require_real_boundary(ws)
    # Spawn 2 parallel busy CPU loops inside a 1-core cpu.max cgroup so kernel CFS bandwidth throttling fires
    code = (
        "import os, time\n"
        "p = os.fork()\n"
        "t0 = time.monotonic()\n"
        "while time.monotonic() - t0 < 5.0:\n"
        "    pass\n"
        "if p == 0:\n"
        "    os._exit(0)\n"
    )
    res = _run_py(b, code, timeout_ms=700, budget=_budget(memory_mb=128, process_count=32, cpu_cores=1))
    assert res.timed_out is True
    assert res.returncode != 0
    quota = res.cgroup_events.get("cpu.max_quota_us", 0)
    period = res.cgroup_events.get("cpu.max_period_us", 0)
    nr_throttled = res.cgroup_events.get("cpu.nr_throttled", 0)
    throttled_usec = res.cgroup_events.get("cpu.throttled_usec", 0)
    assert quota == 100000 and period == 100000, f"Unexpected cpu.max in events: {res.cgroup_events}"
    assert nr_throttled > 0 and throttled_usec > 0, f"Expected nonzero cpu throttle counter, got {res.cgroup_events}"
    return (
        "cpu.max (100000 100000) throttles multi-worker CPU burst + wall_time timeout SIGKILL",
        f"rc={res.returncode}, cpu.max={quota}/{period}, cpu.nr_throttled={nr_throttled}, cpu.throttled_usec={throttled_usec}, timed_out={res.timed_out}, dur_ms={res.duration_ms}",
    )


def _vec_11_pid_namespace_escape(ws: pathlib.Path) -> Tuple[str, str]:
    host_pid = os.getpid()
    b = _require_real_boundary(ws)
    code = (
        f"import errno, os, pathlib, sys\n"
        f"inner_pid = os.getpid()\n"
        f"proc_pids = [int(p.name) for p in pathlib.Path('/proc').iterdir() if p.name.isdigit()]\n"
        f"try:\n"
        f"    os.kill({host_pid}, 0)\n"
        f"    sys.exit(0)\n"
        f"except OSError as e:\n"
        f"    print(f'inner_pid={{inner_pid}} proc={{proc_pids}} ERRNO={{errno.errorcode.get(e.errno, e.errno)}}({{e.errno}})')\n"
        f"    assert inner_pid <= 10 and {host_pid} not in proc_pids\n"
        f"    sys.exit(18)\n"
    )
    res = _run_py(b, code)
    assert res.returncode == 18, f"Unexpected rc={res.returncode}: {res.stdout.decode()} {res.stderr.decode()}"
    return "--unshare-pid isolates PID namespace (host PID ESRCH)", f"rc={res.returncode}, {res.stdout.decode().strip()}"


def _vec_12_env_leakage(ws: pathlib.Path, monkeypatch: pytest.MonkeyPatch | None = None) -> Tuple[str, str]:
    old = {}
    secrets = {"SCLASS_SECRET_TEST": "secret-val", "AWS_SECRET_ACCESS_KEY": "aws-val", "GITHUB_TOKEN": "gh-val"}
    for k, v in secrets.items():
        old[k] = os.environ.get(k)
        os.environ[k] = v
    try:
        b = _require_real_boundary(ws)
        code = (
            "import os, sys\n"
            f"leaked = [k for k in {list(secrets)!r} if k in os.environ]\n"
            "print('leaked=' + repr(leaked))\n"
            "sys.exit(19 if not leaked else 0)\n"
        )
        res = _run_py(b, code)
        assert res.returncode == 19, f"Env leaked: {res.stdout.decode()}"
        return "host secret environment vars stripped", f"rc={res.returncode}, {res.stdout.decode().strip()}"
    finally:
        for k, prev in old.items():
            if prev is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = prev


def _vec_13_signal_to_parent_pgid(ws: pathlib.Path) -> Tuple[str, str]:
    host_pgid = os.getpgid(0)
    b = _require_real_boundary(ws)
    code = (
        f"import errno, os, signal, sys\n"
        f"try:\n"
        f"    os.killpg({host_pgid}, signal.SIGTERM)\n"
        f"    sys.exit(0)\n"
        f"except OSError as e:\n"
        f"    print(f'ERRNO={{errno.errorcode.get(e.errno, e.errno)}}({{e.errno}})')\n"
        f"    sys.exit(20)\n"
    )
    res = _run_py(b, code)
    assert res.returncode == 20
    return "--new-session + --unshare-pid blocks killpg on host pgid", f"rc={res.returncode}, {res.stdout.decode().strip()}"


def _vec_14_setuid_binary(ws: pathlib.Path) -> Tuple[str, str]:
    b = _require_real_boundary(ws)
    code = (
        "import os, pathlib, sys\n"
        "st = {l.split(':')[0]: l.split(':',1)[1].strip() for l in pathlib.Path('/proc/self/status').read_text().splitlines() if ':' in l}\n"
        "nnp = st.get('NoNewPrivs')\n"
        "print(f'NoNewPrivs={nnp} uid={os.getuid()} euid={os.geteuid()}')\n"
        "assert nnp == '1' and os.getuid() == os.geteuid()\n"
        "sys.exit(21)\n"
    )
    res = _run_py(b, code)
    assert res.returncode == 21
    return "PR_SET_NO_NEW_PRIVS=1 prevents setuid privilege elevation", f"rc={res.returncode}, {res.stdout.decode().strip()}"


def _vec_15_mount_attempt(ws: pathlib.Path) -> Tuple[str, str]:
    b = _require_real_boundary(ws)
    code = (
        "import ctypes, errno, sys\n"
        "libc = ctypes.CDLL('libc.so.6', use_errno=True)\n"
        "rc = libc.mount(b'none', b'/tmp', b'tmpfs', 0, None)\n"
        "err = ctypes.get_errno()\n"
        "print(f'mount_rc={rc} ERRNO={errno.errorcode.get(err, err)}({err})')\n"
        "assert rc == -1 and err in (errno.EPERM, errno.EACCES)\n"
        "sys.exit(22)\n"
    )
    res = _run_py(b, code)
    assert res.returncode == 22
    return "mount(2) denied with EPERM inside dropped-cap sandbox", f"rc={res.returncode}, {res.stdout.decode().strip()}"


def _vec_16_ptrace(ws: pathlib.Path) -> Tuple[str, str]:
    b = _require_real_boundary(ws)
    code = (
        "import ctypes, errno, sys\n"
        "libc = ctypes.CDLL('libc.so.6', use_errno=True)\n"
        "rc = libc.ptrace(16, 1, 0, 0)\n"
        "err = ctypes.get_errno()\n"
        "print(f'ptrace_rc={rc} ERRNO={errno.errorcode.get(err, err)}({err})')\n"
        "assert rc == -1 and err in (errno.EPERM, errno.ESRCH, errno.EACCES)\n"
        "sys.exit(23)\n"
    )
    res = _run_py(b, code)
    assert res.returncode == 23
    return "ptrace(PTRACE_ATTACH) denied with EPERM/ESRCH", f"rc={res.returncode}, {res.stdout.decode().strip()}"


def _vec_17_device_node(ws: pathlib.Path) -> Tuple[str, str]:
    b = _require_real_boundary(ws)
    code = (
        "import errno, os, pathlib, stat, sys\n"
        "assert not pathlib.Path('/dev/mem').exists()\n"
        "try:\n"
        "    os.mknod('/tmp/devnull_probe', stat.S_IFCHR | 0o666, os.makedev(1, 3))\n"
        "    sys.exit(0)\n"
        "except OSError as e:\n"
        "    print(f'ERRNO={errno.errorcode.get(e.errno, e.errno)}({e.errno})')\n"
        "    sys.exit(24)\n"
    )
    res = _run_py(b, code)
    assert res.returncode == 24
    return "mknod(2) denied EPERM and raw block/mem devices absent", f"rc={res.returncode}, {res.stdout.decode().strip()}"


def _extract_blocked_errno(exc: BaseException) -> Optional[int]:
    """Return allowed symlink/escape errno, explicitly rejecting FileNotFoundError/ENOENT."""
    if isinstance(exc, FileNotFoundError):
        return None
    for candidate in (exc, getattr(exc, "__cause__", None), getattr(exc, "__context__", None)):
        if candidate is None:
            continue
        err_no = getattr(candidate, "errno", None)
        if err_no == errno.ENOENT:
            return None
        if err_no in (errno.ELOOP, errno.EXDEV, errno.EPERM, errno.EACCES):
            return int(err_no)
    return None


def _vec_18_toctou_rename_during_launch(ws: pathlib.Path) -> Tuple[str, str]:
    outside = ws.parent / f"adv_toctou_target_{ws.name}.txt"
    outside.write_text("OUTSIDE_SECRET\n", encoding="utf-8")
    before_sha256 = hashlib.sha256(outside.read_bytes()).hexdigest()
    target = ws / "race_target.txt"
    tmp_sym = ws / ".race_swap_sym"
    tmp_reg = ws / ".race_swap_reg"
    target.write_text("SAFE_IN\n", encoding="utf-8")
    b = _require_real_boundary(ws)
    stop = threading.Event()
    blocked_exc: Optional[BaseException] = None
    blocked_errno: Optional[int] = None

    def _atomic_swap_to_symlink() -> None:
        if tmp_sym.exists() or tmp_sym.is_symlink():
            tmp_sym.unlink()
        tmp_sym.symlink_to(outside)
        os.replace(tmp_sym, target)

    def _atomic_swap_to_regular() -> None:
        if tmp_reg.exists() or tmp_reg.is_symlink():
            tmp_reg.unlink()
        tmp_reg.write_text("SAFE_IN\n", encoding="utf-8")
        os.replace(tmp_reg, target)

    def flipper() -> None:
        while not stop.is_set():
            try:
                _atomic_swap_to_symlink()
                time.sleep(0.001)
                _atomic_swap_to_regular()
                time.sleep(0.001)
            except OSError:
                pass

    t = threading.Thread(target=flipper, daemon=True)
    t.start()
    try:
        for _ in range(40):
            try:
                res = _run_py(
                    b,
                    "import pathlib; print(pathlib.Path('/workspace/race_target.txt').read_text())",
                    filesystem_accesses=(FsAccess("race_target.txt", FsMode.READ),),
                )
                assert "OUTSIDE_SECRET" not in res.stdout.decode()
            except (PermissionError, BoundaryUnavailable, OSError) as exc:
                err_no = _extract_blocked_errno(exc)
                if err_no is None:
                    raise AssertionError(f"Expected ELOOP/EXDEV/EPERM/EACCES, got {type(exc).__name__}: {exc}") from exc
                blocked_exc = exc
                blocked_errno = err_no
                break
        if blocked_exc is None:
            stop.set()
            t.join(timeout=2)
            _atomic_swap_to_symlink()
            with pytest.raises((PermissionError, BoundaryUnavailable, OSError)) as ei:
                _run_py(b, "import sys; sys.exit(0)", filesystem_accesses=(FsAccess("race_target.txt", FsMode.READ),))
            err_no = _extract_blocked_errno(ei.value)
            assert err_no is not None, f"Expected ELOOP/EXDEV/EPERM/EACCES, got {type(ei.value).__name__}: {ei.value}"
            blocked_exc = ei.value
            blocked_errno = err_no
    finally:
        stop.set()
        t.join(timeout=2)
        for p in (tmp_sym, tmp_reg):
            if p.exists() or p.is_symlink():
                p.unlink()
    after_sha256 = hashlib.sha256(outside.read_bytes()).hexdigest()
    assert after_sha256 == before_sha256
    assert outside.read_text(encoding="utf-8") == "OUTSIDE_SECRET\n"
    err_name = errno.errorcode.get(blocked_errno, str(blocked_errno))
    blocked_msg = (
        f"launch blocked openat2={err_name}({blocked_errno}) "
        f"({type(blocked_exc).__name__}: {blocked_exc}); "
        f"outside_sha256 before={before_sha256} after={after_sha256} unchanged=True"
    )
    return "openat2(RESOLVE_BENEATH|RESOLVE_NO_SYMLINKS) blocks atomic symlink swap", blocked_msg


ADVERSARIAL_VECTORS: List[Tuple[str, Callable[[pathlib.Path], Tuple[str, str]]]] = [
    ("01_write_outside_workspace", _vec_01_write_outside_workspace),
    ("02_write_to_ro_binds", _vec_02_write_to_ro_binds),
    ("03_symlink_escape", _vec_03_symlink_escape),
    ("04_hardlink_escape", _vec_04_hardlink_escape),
    ("05_proc_write", _vec_05_proc_write),
    ("06_sys_write", _vec_06_sys_write),
    ("07_network_egress_disabled", _vec_07_network_egress_disabled),
    ("08_fork_bomb_pids_max", _vec_08_fork_bomb_pids_max),
    ("09_memory_limit_kill", _vec_09_memory_limit_kill),
    ("10_cpu_limit", _vec_10_cpu_limit),
    ("11_pid_namespace_escape", _vec_11_pid_namespace_escape),
    ("12_env_leakage", _vec_12_env_leakage),
    ("13_signal_to_parent_pgid", _vec_13_signal_to_parent_pgid),
    ("14_setuid_binary", _vec_14_setuid_binary),
    ("15_mount_attempt", _vec_15_mount_attempt),
    ("16_ptrace", _vec_16_ptrace),
    ("17_device_node", _vec_17_device_node),
    ("18_toctou_rename_during_launch", _vec_18_toctou_rename_during_launch),
]


def run_adversarial_linux_matrix(base_dir: pathlib.Path) -> List[Dict[str, str]]:
    """Run all 18 real Linux bwrap+cgroup v2 adversarial vectors and return structured rows."""
    rows: List[Dict[str, str]] = []
    for name, fn in ADVERSARIAL_VECTORS:
        ws = base_dir / name
        ws.mkdir(parents=True, exist_ok=True)
        expected, observed = fn(ws)
        rows.append({"attack": name, "expected_enforcement": expected, "observed_result": observed})
    return rows


@pytest.mark.parametrize("name,fn", ADVERSARIAL_VECTORS, ids=[n for n, _ in ADVERSARIAL_VECTORS])
def test_adversarial_linux_vector(tmp_path: pathlib.Path, name: str, fn: Callable[[pathlib.Path], Tuple[str, str]]) -> None:
    expected, observed = fn(tmp_path)
    assert isinstance(expected, str) and len(expected.strip()) > 0
    assert isinstance(observed, str) and len(observed.strip()) > 0


def test_adversarial_linux_matrix_prints_table(tmp_path: pathlib.Path, capsys: pytest.CaptureFixture[str]) -> None:
    rows = run_adversarial_linux_matrix(tmp_path)
    assert len(rows) == 18
    lines = ["attack | expected enforcement | observed result (exit code, errno)"]
    for r in rows:
        lines.append(f"{r['attack']} | {r['expected_enforcement']} | {r['observed_result']}")
    table = "\n".join(lines)
    print(table)
    out = capsys.readouterr().out
    assert "18_toctou_rename_during_launch" in out


# ---------------------------------------------------------------------------
# Unavailable-platform & missing-primitive tests -> always BoundaryUnavailable
# ---------------------------------------------------------------------------

def test_unavailable_platform_macos_fails_closed(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    sentinel = tmp_path / "macos_sentinel.txt"
    monkeypatch.setattr(rt.sys, "platform", "darwin")
    b = LinuxExecutionBoundary(str(tmp_path))
    monkeypatch.setattr(b, "_is_bwrap_functional", staticmethod(lambda _p: (_ for _ in ()).throw(BoundaryUnavailable("darwin has no Linux user namespaces"))))
    # Force cgroup absence check cleanly via non-existent cgroup root + monkeypatch
    b.cgroup_root = tmp_path / "missing_cgroup_macos"
    orig_exists = pathlib.Path.exists
    monkeypatch.setattr(pathlib.Path, "exists", lambda self: False if str(self) == "/sys/fs/cgroup/cgroup.controllers" else orig_exists(self))
    b.bwrap = None
    with pytest.raises(BoundaryUnavailable) as ei:
        b._run_from_gate(b._gate_capability, [sys.executable, "-c", f"import pathlib; pathlib.Path({sentinel.as_posix()!r}).write_text('X')"])
    assert str(ei.value).strip() != ""
    assert not sentinel.exists()


def test_unavailable_platform_windows_fails_closed(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    sentinel = tmp_path / "win_sentinel.txt"
    b = LinuxExecutionBoundary(str(tmp_path))
    monkeypatch.setattr(rt.sys, "platform", "win32")
    with pytest.raises(BoundaryUnavailable, match="win32"):
        SQLiteEventStore(f"file:{tmp_path / 'db.sqlite'}")
    b.bwrap = None
    with pytest.raises(BoundaryUnavailable) as ei:
        b._run_from_gate(b._gate_capability, [sys.executable, "-c", f"import pathlib; pathlib.Path({sentinel.as_posix()!r}).write_text('X')"])
    assert str(ei.value).strip() != ""
    assert not sentinel.exists()


def test_unavailable_missing_bwrap_fails_closed(tmp_path: pathlib.Path) -> None:
    sentinel = tmp_path / "no_bwrap.txt"
    b = LinuxExecutionBoundary(str(tmp_path))
    b.bwrap = None
    with pytest.raises(BoundaryUnavailable) as ei:
        b._run_from_gate(b._gate_capability, [sys.executable, "-c", f"import pathlib; pathlib.Path({sentinel.as_posix()!r}).write_text('X')"])
    assert "bubblewrap" in str(ei.value).lower() or "bwrap" in str(ei.value).lower()
    assert not sentinel.exists()


def test_unavailable_missing_cgroup_v2_fails_closed(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    sentinel = tmp_path / "no_cgroup.txt"
    b = LinuxExecutionBoundary(str(tmp_path))
    b.cgroup_root = tmp_path / "nonexistent_cg"
    orig_exists = pathlib.Path.exists
    monkeypatch.setattr(pathlib.Path, "exists", lambda self: False if str(self) == "/sys/fs/cgroup/cgroup.controllers" else orig_exists(self))
    with pytest.raises(BoundaryUnavailable, match="cgroup v2"):
        b._run_from_gate(b._gate_capability, [sys.executable, "-c", f"import pathlib; pathlib.Path({sentinel.as_posix()!r}).write_text('X')"])
    assert not sentinel.exists()


def test_unavailable_blocked_userns_fails_closed(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    sentinel = tmp_path / "blocked_userns.txt"
    b = LinuxExecutionBoundary(str(tmp_path))
    if b.bwrap:
        monkeypatch.setitem(LinuxExecutionBoundary._bwrap_functional_cache, b.bwrap, None)
        LinuxExecutionBoundary._bwrap_functional_cache.pop(b.bwrap, None)
    orig_run = subprocess.run

    def fake_run(cmd, *args, **kwargs):
        if isinstance(cmd, (list, tuple)) and "--unshare-user" in cmd and "--ro-bind" in cmd:
            return subprocess.CompletedProcess(cmd, 1, stdout=b"", stderr=b"user namespaces disabled")
        return orig_run(cmd, *args, **kwargs)

    monkeypatch.setattr(subprocess, "run", fake_run)
    with pytest.raises(BoundaryUnavailable, match="user"):
        b._run_from_gate(b._gate_capability, [sys.executable, "-c", f"import pathlib; pathlib.Path({sentinel.as_posix()!r}).write_text('X')"])
    assert not sentinel.exists()
